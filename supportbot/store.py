"""Where articles, vectors, conversations and tickets are kept.

One set of SQL runs on two databases: SQLite (the default, nothing to install) and PostgreSQL with
pgvector. Only the vector column, the vector search and the connection differ.

Every method that reads the knowledge base takes a Viewer and puts the audience into the WHERE clause.
There is no method that returns "everything" to the answering path.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from .documents import Article, Block, Chunk, Section, chunks_of
from .viewer import VIEWERS, Viewer

_CHUNK_FIELDS = ("id", "article", "title", "heading", "anchor", "category", "audience", "updated", "version", "text")


@dataclass(frozen=True)
class Turn:
    question: str
    standalone: str  # the question as it was searched, with what "that" and "and for ..." refer to
    reply: dict


@dataclass(frozen=True)
class Conversation:
    id: str
    viewer: Viewer
    turns: tuple[Turn, ...]


def _sections_json(article: Article) -> str:
    return json.dumps([asdict(s) for s in article.sections], ensure_ascii=False)


def _sections(text: str) -> tuple[Section, ...]:
    return tuple(
        Section(s["heading"], s["anchor"], tuple(Block(b["kind"], b["text"], tuple(b["cells"])) for b in s["blocks"]))
        for s in json.loads(text)
    )


class Store:
    """The SQL both databases share. `?` marks a parameter; subclasses translate it if they must."""

    vector_type = ""
    serial = ""

    # --- what a subclass provides ---------------------------------------------------------------------

    def _connect(self):
        raise NotImplementedError

    def _sql(self, text: str) -> str:
        return text

    def _pack(self, vector: np.ndarray) -> object:
        raise NotImplementedError

    def nearest(self, vector: np.ndarray, viewer: Viewer, limit: int) -> list[tuple[str, float]]:
        """The closest chunks this viewer may see, as (chunk id, cosine similarity), best first."""
        raise NotImplementedError

    # --- plumbing -------------------------------------------------------------------------------------

    def _open(self) -> None:
        self._local = threading.local()
        with self._transaction(write=True) as run:
            self._prepare(run)
            for statement in self._tables():
                run(statement)
            run("INSERT INTO meta (key, value) VALUES ('revision', '0') ON CONFLICT (key) DO NOTHING")

    def _prepare(self, run) -> None:
        pass

    def _tables(self) -> list[str]:
        return [
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
            """CREATE TABLE IF NOT EXISTS articles (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
                audience TEXT NOT NULL CHECK (audience IN ('public', 'internal')),
                updated TEXT NOT NULL, version INTEGER NOT NULL, format TEXT NOT NULL, source TEXT NOT NULL,
                origin_hash TEXT NOT NULL, flags TEXT NOT NULL, sections TEXT NOT NULL)""",
            f"""CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY, article TEXT NOT NULL REFERENCES articles (id) ON DELETE CASCADE,
                position INTEGER NOT NULL, title TEXT NOT NULL, heading TEXT NOT NULL, anchor TEXT NOT NULL,
                category TEXT NOT NULL, audience TEXT NOT NULL CHECK (audience IN ('public', 'internal')),
                updated TEXT NOT NULL, version INTEGER NOT NULL, text TEXT NOT NULL, embedding {self.vector_type})""",
            "CREATE INDEX IF NOT EXISTS chunks_by_audience ON chunks (audience)",
            "CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, viewer TEXT NOT NULL, started TEXT NOT NULL)",
            f"""CREATE TABLE IF NOT EXISTS turns (
                id {self.serial}, conversation TEXT NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
                question TEXT NOT NULL, standalone TEXT NOT NULL, reply TEXT NOT NULL, trace TEXT NOT NULL, asked TEXT NOT NULL)""",
            "CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, conversation TEXT NOT NULL UNIQUE, opened TEXT NOT NULL, body TEXT NOT NULL)",
        ]

    def _connection(self):
        con = getattr(self._local, "con", None)
        if con is None:
            con = self._local.con = self._connect()
        return con

    @contextmanager
    def _transaction(self, write: bool = False) -> Iterator:
        """Yields run(sql, params) -> rows. Everything inside happens, or nothing does."""
        con = self._connection()

        def run(sql: str, params: Sequence = ()) -> list[tuple]:
            cursor = con.execute(self._sql(sql), tuple(params))
            return cursor.fetchall() if cursor.description else []

        try:
            self._begin(con, write)
            yield run
        except BaseException:
            con.rollback()
            raise
        else:
            con.commit()

    def _begin(self, con, write: bool) -> None:
        pass

    def close(self) -> None:
        con = getattr(self._local, "con", None)
        if con is not None:
            con.close()
            self._local.con = None

    # --- knowledge base: writing ----------------------------------------------------------------------

    def meta(self, key: str) -> str | None:
        with self._transaction() as run:
            rows = run("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._transaction(write=True) as run:
            run("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))

    def revision(self) -> int:
        """Grows with every change to the articles, so a cached index knows when it is out of date."""
        return int(self.meta("revision") or 0)

    def origins(self) -> dict[str, tuple[str, str]]:
        """{article id: (hash of the file it was imported from, format)}, for the import. No content."""
        with self._transaction() as run:
            return {r[0]: (r[1], r[2]) for r in run("SELECT id, origin_hash, format FROM articles")}

    def save(self, article: Article, origin_hash: str | None, embed) -> Article:
        """Replace an article and all its chunks in one step, so no old passage outlives the edit.

        `embed` turns a list of texts into vectors, or is None. With origin_hash None the hash of the
        last import is kept: an edit made here is not undone by the next import of an unchanged file.
        """
        chunks = chunks_of(article)
        texts = [f"{c.title}\n{c.heading}\n{c.text}" for c in chunks]
        vectors = embed(texts) if embed and texts else [None] * len(texts)
        with self._transaction(write=True) as run:
            known = run("SELECT version, origin_hash FROM articles WHERE id = ?", (article.id,))
            version = known[0][0] + 1 if known else 1
            origin = origin_hash if origin_hash is not None else (known[0][1] if known else "")
            run("DELETE FROM chunks WHERE article = ?", (article.id,))
            run(
                """INSERT INTO articles (id, title, category, audience, updated, version, format, source, origin_hash, flags, sections)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (id) DO UPDATE SET title = excluded.title, category = excluded.category, audience = excluded.audience,
                     updated = excluded.updated, version = excluded.version, format = excluded.format, source = excluded.source,
                     origin_hash = excluded.origin_hash, flags = excluded.flags, sections = excluded.sections""",
                (article.id, article.title, article.category, article.audience, article.updated, version, article.format,
                 article.source, origin, json.dumps(article.flags), _sections_json(article)),
            )  # fmt: skip
            for position, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
                run(
                    """INSERT INTO chunks (id, article, title, heading, anchor, category, audience, updated, version, text, position, embedding)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (*(getattr(replace(chunk, version=version), f) for f in _CHUNK_FIELDS), position,
                     None if vector is None else self._pack(vector)),
                )  # fmt: skip
            self._bump(run)
        return replace(article, version=version)

    def remove(self, article_id: str) -> None:
        with self._transaction(write=True) as run:
            run("DELETE FROM chunks WHERE article = ?", (article_id,))
            run("DELETE FROM articles WHERE id = ?", (article_id,))
            self._bump(run)

    def embed_all(self, embed) -> int:
        """Give every chunk a new vector, after the embedding model changed. Returns how many."""
        with self._transaction() as run:
            rows = run("SELECT id, title, heading, text FROM chunks ORDER BY id")
        vectors = embed([f"{r[1]}\n{r[2]}\n{r[3]}" for r in rows]) if embed and rows else [None] * len(rows)
        with self._transaction(write=True) as run:
            for row, vector in zip(rows, vectors, strict=True):
                run("UPDATE chunks SET embedding = ? WHERE id = ?", (None if vector is None else self._pack(vector), row[0]))
            self._bump(run)
        return len(rows)

    def _bump(self, run) -> None:
        run("UPDATE meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) WHERE key = 'revision'")

    # --- knowledge base: reading, always as somebody --------------------------------------------------

    @staticmethod
    def _seen_by(viewer: Viewer) -> tuple[str, tuple[str, ...]]:
        if not viewer.audiences:
            return "1 = 0", ()
        return f"audience IN ({', '.join('?' * len(viewer.audiences))})", viewer.audiences

    def chunks(self, viewer: Viewer) -> list[Chunk]:
        where, params = self._seen_by(viewer)
        with self._transaction() as run:
            rows = run(f"SELECT {', '.join(_CHUNK_FIELDS)} FROM chunks WHERE {where} ORDER BY article, position", params)
        # Sorted here, not only there: databases order "app-x" and "approve" differently, and a tie in the ranking falls back on this order.
        return sorted((Chunk(*row) for row in rows), key=lambda c: c.article)

    def article(self, article_id: str, viewer: Viewer) -> Article | None:
        """None both for an article that does not exist and for one this viewer may not see."""
        where, params = self._seen_by(viewer)
        with self._transaction() as run:
            rows = run(
                f"SELECT id, title, category, audience, updated, format, source, sections, flags, version FROM articles WHERE id = ? AND {where}",
                (article_id, *params),
            )
        if not rows:
            return None
        *plain, sections, flags, version = rows[0]
        return Article(*plain, sections=_sections(sections), flags=tuple(json.loads(flags)), version=version)

    # --- conversations --------------------------------------------------------------------------------

    def start(self, conversation_id: str, viewer: Viewer, now: str) -> None:
        with self._transaction(write=True) as run:
            run("INSERT INTO conversations (id, viewer, started) VALUES (?, ?, ?)", (conversation_id, viewer.kind, now))

    def conversation(self, conversation_id: str, viewer: Viewer) -> Conversation | None:
        """A conversation belongs to the kind of viewer who started it. Anyone else gets None."""
        with self._transaction() as run:
            found = run("SELECT viewer FROM conversations WHERE id = ? AND viewer = ?", (conversation_id, viewer.kind))
            rows = (
                run("SELECT question, standalone, reply FROM turns WHERE conversation = ? ORDER BY id", (conversation_id,)) if found else []
            )
        if not found:
            return None
        return Conversation(conversation_id, VIEWERS[found[0][0]], tuple(Turn(q, s, json.loads(r)) for q, s, r in rows))

    def add_turn(self, conversation_id: str, turn: Turn, trace: dict, now: str) -> None:
        with self._transaction(write=True) as run:
            run(
                "INSERT INTO turns (conversation, question, standalone, reply, trace, asked) VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, turn.question, turn.standalone, json.dumps(turn.reply), json.dumps(trace), now),
            )

    def open_ticket(self, ticket_id: str, conversation_id: str, body: dict, now: str) -> tuple[str, dict]:
        """Save a ticket. A conversation has one: asking again returns the first, unchanged."""
        with self._transaction(write=True) as run:
            run(
                "INSERT INTO tickets (id, conversation, opened, body) VALUES (?, ?, ?, ?) ON CONFLICT (conversation) DO NOTHING",
                (ticket_id, conversation_id, now, json.dumps(body)),
            )
            row = run("SELECT id, body FROM tickets WHERE conversation = ?", (conversation_id,))[0]
        return row[0], json.loads(row[1])


class SQLiteStore(Store):
    vector_type = "BLOB"
    serial = "INTEGER PRIMARY KEY AUTOINCREMENT"

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._matrix_lock = threading.Lock()
        self._matrices: dict[tuple[str, ...], tuple[int, list[str], np.ndarray]] = {}
        self._open()

    def _connect(self):
        con = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def _begin(self, con, write: bool) -> None:
        # A writer takes the lock at once. Two that read first and write later could block each other.
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")

    def _pack(self, vector: np.ndarray) -> bytes:
        return np.asarray(vector, dtype="<f4").tobytes()

    def nearest(self, vector: np.ndarray, viewer: Viewer, limit: int) -> list[tuple[str, float]]:
        """Compares with every vector the viewer may see. For a few thousand sections that takes about a millisecond."""
        ids, matrix = self._matrix(viewer)
        if not ids or matrix.shape[1] != len(vector):
            return []
        scores = matrix @ np.asarray(vector, dtype=np.float32)
        best = np.argsort(-scores, kind="stable")[:limit]
        return [(ids[i], float(scores[i])) for i in best]

    def _matrix(self, viewer: Viewer) -> tuple[list[str], np.ndarray]:
        revision = self.revision()
        with self._matrix_lock:
            cached = self._matrices.get(viewer.audiences)
            if cached and cached[0] == revision:
                return cached[1], cached[2]
        where, params = self._seen_by(viewer)
        with self._transaction() as run:
            rows = run(f"SELECT id, embedding FROM chunks WHERE embedding IS NOT NULL AND {where} ORDER BY id", params)
        ids = [r[0] for r in rows]
        matrix = np.stack([np.frombuffer(r[1], dtype="<f4") for r in rows]) if rows else np.zeros((0, 0), np.float32)
        with self._matrix_lock:
            self._matrices[viewer.audiences] = (revision, ids, matrix)
        return ids, matrix


class PostgresStore(Store):
    vector_type = "vector"
    serial = "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY"

    def __init__(self, dsn: str, schema: str = "supportbot") -> None:
        if not schema.replace("_", "").isalnum() or not schema[0].isalpha():
            raise ValueError("The schema name may hold only letters, digits and underscores")
        self.dsn, self.schema = dsn, schema
        self._open()

    def _connect(self):
        import psycopg

        # "public" stays on the path because that is where the vector type usually lives.
        return psycopg.connect(self.dsn, options=f"-c search_path={self.schema},public")

    def _prepare(self, run) -> None:
        run("CREATE EXTENSION IF NOT EXISTS vector")
        run(f"CREATE SCHEMA IF NOT EXISTS {self.schema}")

    def _sql(self, text: str) -> str:
        return text.replace("?", "%s")

    def _pack(self, vector: np.ndarray) -> str:
        return "[" + ",".join(f"{x:.8g}" for x in np.asarray(vector, dtype=np.float32)) + "]"

    def nearest(self, vector: np.ndarray, viewer: Viewer, limit: int) -> list[tuple[str, float]]:
        """An exact scan of the rows the viewer may see. There is no approximate index on purpose: one
        would pick its candidates before the audience filter and could return too few of them."""
        where, params = self._seen_by(viewer)
        packed = self._pack(vector)
        with self._transaction() as run:
            rows = run(
                f"""SELECT id, 1 - (embedding <=> ?::vector) FROM chunks
                    WHERE embedding IS NOT NULL AND vector_dims(embedding) = ? AND {where}
                    ORDER BY embedding <=> ?::vector, id COLLATE "C" LIMIT ?""",
                (packed, len(vector), *params, packed, limit),
            )
        return [(r[0], float(r[1])) for r in rows]


def open_store(database_url: str, data_dir: Path) -> Store:
    if database_url:
        return PostgresStore(database_url)
    return SQLiteStore(data_dir / "supportbot.sqlite3")
