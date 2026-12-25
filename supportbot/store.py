"""Where articles, vectors, conversations and tickets are kept.

One set of SQL runs on two databases: SQLite (the default, nothing to install) and PostgreSQL with
pgvector. Only the vector column, the vector search and the connection differ.

Every method that reads the knowledge base takes a Viewer and puts the audience into the WHERE clause.
There is no method that returns "everything" to the answering path.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import queue
import re
import sqlite3
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .documents import Article, Block, Chunk, Section, chunks_of
from .viewer import VIEWERS, Viewer

SCHEMA = "3"
UPGRADES = {"2"}  # versions that differ only by tables that _tables() adds
KEEP_VERSIONS = 50
CONNECTIONS = 10  # to PostgreSQL, for each copy of the app
BUSY = 30.0  # seconds to wait for one of them
_CHUNK_FIELDS = ("id", "article", "title", "heading", "anchor", "category", "audience", "updated", "version", "text")


@dataclass(frozen=True)
class Turn:
    question: str
    standalone: str  # the question as it was searched, with what "that" and "and for ..." refer to
    reply: dict


class StoreError(RuntimeError):
    pass


class Outdated(StoreError):
    """Somebody else saved the article first."""


@dataclass(frozen=True)
class Conversation:
    id: str
    viewer: Viewer
    turns: tuple[Turn, ...]


_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")


def reference(conversation_id: str) -> str:
    """A name for a conversation that is safe to show to staff: the id itself would let its holder continue it."""
    return hashlib.sha256(conversation_id.encode()).hexdigest()[:12]


def _storable(value: object) -> object:
    """Neither database takes every string: no NUL in one, no half of a surrogate pair in the other."""
    return _UNSTORABLE.sub("\ufffd", value) if isinstance(value, str) else value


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
            found = run("SELECT value FROM meta WHERE key = 'schema'")
            if not found and run("SELECT 1 FROM articles LIMIT 1"):
                found = [("1",)]
            if found and found[0][0] in UPGRADES:
                run("UPDATE meta SET value = ? WHERE key = 'schema'", (SCHEMA,))
            elif found and found[0][0] != SCHEMA:
                raise StoreError("This database was made by another version of the app. Use an empty DATA_DIR or DATABASE_URL.")
            run("INSERT INTO meta (key, value) VALUES ('schema', ?) ON CONFLICT (key) DO NOTHING", (SCHEMA,))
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
            """CREATE TABLE IF NOT EXISTS versions (
                article TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, format TEXT NOT NULL, source TEXT NOT NULL,
                saved TEXT NOT NULL, PRIMARY KEY (article, version))""",
            """CREATE TABLE IF NOT EXISTS checks (
                id TEXT PRIMARY KEY, question TEXT NOT NULL, viewer TEXT NOT NULL, expect TEXT NOT NULL, article TEXT NOT NULL,
                says TEXT NOT NULL, made TEXT NOT NULL, ran TEXT NOT NULL, problems TEXT NOT NULL)""",
            "CREATE TABLE IF NOT EXISTS retired (id TEXT PRIMARY KEY, origin_hash TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS dismissed (key TEXT PRIMARY KEY, noted TEXT NOT NULL)",
            """CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY, ref TEXT NOT NULL UNIQUE, viewer TEXT NOT NULL, started TEXT NOT NULL)""",
            f"""CREATE TABLE IF NOT EXISTS turns (
                id {self.serial}, conversation TEXT NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
                question TEXT NOT NULL, standalone TEXT NOT NULL, outcome TEXT NOT NULL,
                reply TEXT NOT NULL, trace TEXT NOT NULL, asked TEXT NOT NULL)""",
            "CREATE INDEX IF NOT EXISTS turns_by_conversation ON turns (conversation, id)",
            """CREATE TABLE IF NOT EXISTS feedback (
                turn BIGINT PRIMARY KEY REFERENCES turns (id) ON DELETE CASCADE, helpful INTEGER NOT NULL, noted TEXT NOT NULL)""",
            "CREATE TABLE IF NOT EXISTS cited (article TEXT NOT NULL, conversation TEXT NOT NULL REFERENCES conversations (id) ON DELETE CASCADE)",
            """CREATE TABLE IF NOT EXISTS tickets (
                id TEXT PRIMARY KEY, conversation TEXT NOT NULL UNIQUE REFERENCES conversations (id) ON DELETE CASCADE,
                opened TEXT NOT NULL, status TEXT NOT NULL, delivery TEXT NOT NULL, body TEXT NOT NULL)""",
        ]

    def _take(self):
        """A connection for one transaction. Here every thread has its own and keeps it."""
        con = getattr(self._local, "con", None)
        if con is None:
            con = self._local.con = self._connect()
        return con

    def _give(self, con) -> None:
        """Called after the transaction, however it ended."""

    def _broken(self, con) -> None:
        self.close()

    @contextmanager
    def _transaction(self, write: bool = False) -> Iterator:
        """Yields run(sql, params) -> rows. Everything inside happens, or nothing does."""
        con = self._take()

        def run(sql: str, params: Sequence = ()) -> list[tuple]:
            cursor = con.execute(self._sql(sql), tuple(map(_storable, params)))
            return cursor.fetchall() if cursor.description else []

        try:
            self._begin(con, write)
            yield run
        except BaseException:
            try:
                con.rollback()
            except Exception:  # the connection itself is gone: the next call gets a new one
                self._broken(con)
            raise
        else:
            con.commit()
        finally:
            self._give(con)

    def _begin(self, con, write: bool) -> None:
        pass

    def close(self) -> None:
        con = getattr(self._local, "con", None)
        self._local.con = None
        if con is not None:
            con.close()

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

    def save(self, article: Article, origin_hash: str | None, embed, expected: int | None = None) -> Article:
        """Replace an article and all its chunks in one step, so no old passage outlives the edit.

        `embed` turns a list of texts into vectors, or is None. With origin_hash None the hash of the
        last import is kept: an edit made here is not undone by the next import of an unchanged file.
        With `expected`, the save fails unless that is still the current version (0: no such article yet).
        """
        chunks = chunks_of(article)
        texts = [f"{c.title}\n{c.heading}\n{c.text}" for c in chunks]
        vectors = embed(texts) if embed and texts else [None] * len(texts)
        with self._transaction(write=True) as run:
            self._bump(run)
            known = run("SELECT version, origin_hash FROM articles WHERE id = ?", (article.id,))
            if expected is not None and expected != (known[0][0] if known else 0):
                raise Outdated
            # A name that was used before goes on counting, so that a version number never means two texts.
            last = (
                known[0][0] if known else int(run("SELECT COALESCE(MAX(version), 0) FROM versions WHERE article = ?", (article.id,))[0][0])
            )
            version = last + 1
            now = datetime.now(UTC).isoformat(timespec="seconds")
            if known:
                self._keep(run, article.id)
            run(
                "INSERT INTO versions (article, version, title, format, source, saved) VALUES (?, ?, ?, ?, ?, ?)",
                (article.id, version, article.title, article.format, article.source, now),
            )
            run("DELETE FROM versions WHERE article = ? AND version <= ?", (article.id, version - KEEP_VERSIONS))
            # A retired article that comes back is still the one from that file. Else the next import would undo its edits.
            came_from = (
                known[0][1] if known else next((r[0] for r in run("SELECT origin_hash FROM retired WHERE id = ?", (article.id,))), "")
            )
            run("DELETE FROM retired WHERE id = ?", (article.id,))
            origin = origin_hash if origin_hash is not None else came_from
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
        return replace(article, version=version)

    def remove(self, article_id: str, retire: bool = False) -> bool:
        """Delete an article and its passages. A retired one stays away until its file changes."""
        with self._transaction(write=True) as run:
            self._bump(run)
            known = run("SELECT origin_hash FROM articles WHERE id = ?", (article_id,))
            if known:
                self._keep(run, article_id)
            if known and retire:
                run(
                    "INSERT INTO retired (id, origin_hash) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET origin_hash = excluded.origin_hash",
                    (article_id, known[0][0]),
                )
            run("DELETE FROM chunks WHERE article = ?", (article_id,))
            run("DELETE FROM articles WHERE id = ?", (article_id,))
        return bool(known)

    @staticmethod
    def _keep(run, article_id: str) -> None:
        """Put the current text into the history, if it is from before there was one."""
        run(
            """INSERT INTO versions (article, version, title, format, source, saved)
               SELECT id, version, title, format, source, updated FROM articles WHERE id = ? ON CONFLICT (article, version) DO NOTHING""",
            (article_id,),
        )

    def versions(self, article_id: str, viewer: Viewer) -> list[dict]:
        """Every text an article has had, the latest first, with the source of each."""
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                "SELECT version, title, format, source, saved FROM versions WHERE article = ? ORDER BY version DESC",
                (article_id,),
            )
        return [dict(zip(("version", "title", "format", "source", "saved"), r, strict=True)) for r in rows]

    def retired(self) -> dict[str, str]:
        with self._transaction() as run:
            return dict(run("SELECT id, origin_hash FROM retired"))

    def dismissed(self) -> set[str]:
        """Contradictions a person has looked at and found to be none."""
        with self._transaction() as run:
            return {r[0] for r in run("SELECT key FROM dismissed")}

    def dismiss(self, key: str, undo: bool, now: str) -> None:
        with self._transaction(write=True) as run:
            self._bump(run)
            if undo:
                run("DELETE FROM dismissed WHERE key = ?", (key,))
            else:
                run("INSERT INTO dismissed (key, noted) VALUES (?, ?) ON CONFLICT (key) DO NOTHING", (key, now))

    def embed_all(self, embed) -> int:
        """Give every chunk a new vector, after the embedding model changed. Returns how many."""
        with self._transaction() as run:
            rows = run("SELECT id, title, heading, text FROM chunks ORDER BY id")
        vectors = embed([f"{r[1]}\n{r[2]}\n{r[3]}" for r in rows]) if embed and rows else [None] * len(rows)
        with self._transaction(write=True) as run:
            self._bump(run)
            for row, vector in zip(rows, vectors, strict=True):
                run("UPDATE chunks SET embedding = ? WHERE id = ?", (None if vector is None else self._pack(vector), row[0]))
        return len(rows)

    def _bump(self, run) -> None:
        """First in every transaction that changes articles: the row stays locked until it ends, so changes queue up.
        Without that, two people who save one article at the same moment end in a deadlock on PostgreSQL."""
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
            run(
                "INSERT INTO conversations (id, ref, viewer, started) VALUES (?, ?, ?, ?)",
                (conversation_id, reference(conversation_id), viewer.kind, now),
            )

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
                "INSERT INTO turns (conversation, question, standalone, outcome, reply, trace, asked) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (conversation_id, turn.question, turn.standalone, turn.reply.get("reason") or turn.reply["kind"],
                 json.dumps(turn.reply), json.dumps(trace), now),
            )  # fmt: skip
            for article in dict.fromkeys(s["article"] for s in turn.reply.get("sources", [])):
                run("INSERT INTO cited (article, conversation) VALUES (?, ?)", (article, conversation_id))

    def rate(self, conversation_id: str, viewer: Viewer, helpful: bool, now: str) -> bool:
        """What the customer says about the last answer. Said again, it replaces what was said before."""
        with self._transaction(write=True) as run:
            last = run(
                """SELECT t.id, t.outcome FROM turns t JOIN conversations c ON c.id = t.conversation
                   WHERE c.id = ? AND c.viewer = ? ORDER BY t.id DESC LIMIT 1""",
                (conversation_id, viewer.kind),
            )
            if not last or last[0][1] != "answer":
                return False
            run(
                """INSERT INTO feedback (turn, helpful, noted) VALUES (?, ?, ?)
                   ON CONFLICT (turn) DO UPDATE SET helpful = excluded.helpful, noted = excluded.noted""",
                (last[0][0], int(helpful), now),
            )
        return True

    def forget_before(self, moment: str) -> int:
        """Delete conversations that started before a moment, with their turns and tickets.

        One stays while somebody still waits for a person: its ticket is open, and exists only here. A ticket
        that went to another system is worked on there, and nobody closes the copy.
        """
        old = """started < ? AND NOT EXISTS (SELECT 1 FROM tickets k WHERE k.conversation = conversations.id
                 AND k.status = 'open' AND substr(k.delivery, 1, 5) <> 'sent:')"""
        with self._transaction(write=True) as run:
            gone = run(f"SELECT COUNT(*) FROM conversations WHERE {old}", (moment,))[0][0]
            run(f"DELETE FROM conversations WHERE {old}", (moment,))
        return gone

    # --- tickets --------------------------------------------------------------------------------------

    def open_ticket(self, ticket_id: str, conversation_id: str, body: dict, now: str, delivery: str = "local") -> tuple[str, dict, bool]:
        """(id, body, whether it has to be sent on). A conversation has one ticket.

        Asking again with nothing new returns it unchanged. After more questions, or with an address where there
        was none, the ticket is brought up to date and is open again, also if it had been solved.
        """
        with self._transaction(write=True) as run:
            run(
                """INSERT INTO tickets (id, conversation, opened, status, delivery, body) VALUES (?, ?, ?, 'open', ?, ?)
                   ON CONFLICT (conversation) DO NOTHING""",
                (ticket_id, conversation_id, now, delivery, json.dumps(body)),
            )
            found, before = run("SELECT id, body FROM tickets WHERE conversation = ?", (conversation_id,))[0]
            before = json.loads(before)
            if found == ticket_id:
                return found, body, True
            if before.get("contact") and not body.get("contact"):
                body = {**body, "contact": before["contact"]}  # an address given earlier stays
            if body == before:
                return found, before, False
            run("UPDATE tickets SET body = ?, status = 'open', delivery = ? WHERE id = ?", (json.dumps(body), delivery, found))
        return found, body, True

    def claim_ticket(self, ticket_id: str, now: str, stale: str) -> bool:
        """Whether the caller may send this ticket on: it was not delivered, and nobody else is sending it.

        A claim from before `stale` belonged to a sender that never finished.
        """
        with self._transaction(write=True) as run:
            return bool(
                run(
                    """UPDATE tickets SET delivery = ? WHERE id = ? AND delivery NOT LIKE ?
                       AND (delivery NOT LIKE ? OR delivery < ?) RETURNING id""",
                    (f"sending:{now}", ticket_id, "sent%", "sending:%", f"sending:{stale}"),
                )
            )

    def tickets(self, viewer: Viewer, ticket_id: str | None = None) -> list[dict]:
        self._only(viewer.staff)
        where, params = ("WHERE t.id = ?", (ticket_id,)) if ticket_id else ("", ())
        with self._transaction() as run:
            rows = run(
                f"""SELECT t.id, t.opened, t.status, t.delivery, t.body, c.ref FROM tickets t JOIN conversations c ON c.id = t.conversation
                    {where} ORDER BY CASE WHEN t.status = 'open' THEN 0 ELSE 1 END, t.opened DESC, t.id LIMIT 500""",
                params,
            )
        return [{"id": r[0], "opened": r[1], "status": r[2], "delivery": r[3], "conversation": r[5], **json.loads(r[4])} for r in rows]

    def mark_ticket(self, ticket_id: str, *, status: str | None = None, delivery: str | None = None) -> bool:
        with self._transaction(write=True) as run:
            if not run("SELECT 1 FROM tickets WHERE id = ?", (ticket_id,)):
                return False
            if status:
                run("UPDATE tickets SET status = ? WHERE id = ?", (status, ticket_id))
            if delivery:
                run("UPDATE tickets SET delivery = ? WHERE id = ?", (delivery, ticket_id))
        return True

    # --- for the people who run the help desk ---------------------------------------------------------

    @staticmethod
    def _only(allowed: bool) -> None:
        if not allowed:
            raise PermissionError("This viewer may not read that")

    def list_conversations(self, viewer: Viewer, unanswered: bool = False, limit: int = 100) -> list[dict]:
        self._only(viewer.manages)
        having = "HAVING SUM(CASE WHEN t.outcome IN ('not_in_docs', 'not_supported') THEN 1 ELSE 0 END) > 0" if unanswered else ""
        with self._transaction() as run:
            rows = run(
                f"""SELECT c.ref, c.viewer, c.started, COUNT(t.id), MAX(t.asked), MIN(t.id),
                           SUM(CASE WHEN t.outcome = 'answer' THEN 1 ELSE 0 END),
                           SUM(CASE WHEN t.outcome IN ('not_in_docs', 'not_supported', 'out_of_scope', 'unavailable') THEN 1 ELSE 0 END)
                    FROM conversations c JOIN turns t ON t.conversation = c.id
                    GROUP BY c.id, c.ref, c.viewer, c.started {having} ORDER BY MAX(t.id) DESC LIMIT ?""",
                (limit,),
            )
            first = (
                {
                    r[0]: r[1]
                    for r in run(f"SELECT id, question FROM turns WHERE id IN ({', '.join('?' * len(rows))})", [r[5] for r in rows])
                }
                if rows
                else {}
            )
        return [
            {"ref": r[0], "viewer": r[1], "started": r[2], "turns": int(r[3]), "last": r[4], "first_question": first[r[5]], "answered": int(r[6]), "unanswered": int(r[7])}
            for r in rows
        ]  # fmt: skip

    def read_conversation(self, viewer: Viewer, ref: str) -> list[dict] | None:
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                """SELECT t.question, t.standalone, t.reply, t.trace, t.asked, f.helpful, c.viewer
                   FROM turns t JOIN conversations c ON c.id = t.conversation LEFT JOIN feedback f ON f.turn = t.id
                   WHERE c.ref = ? ORDER BY t.id""",
                (ref,),
            )
        return [
            {"question": r[0], "standalone": r[1], "reply": json.loads(r[2]), "trace": json.loads(r[3]), "asked": r[4],
             "helpful": None if r[5] is None else bool(r[5]), "viewer": r[6]}
            for r in rows
        ] or None  # fmt: skip

    def endings(self, viewer: Viewer) -> dict[str, int]:
        """How the conversations of customers ended. Only what somebody said or did counts as such: a customer
        who leaves after an answer may be helped or may have given up, and is counted as neither."""
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                """SELECT (SELECT t.outcome FROM turns t WHERE t.conversation = c.id ORDER BY t.id DESC LIMIT 1),
                          (SELECT f.helpful FROM turns t LEFT JOIN feedback f ON f.turn = t.id WHERE t.conversation = c.id ORDER BY t.id DESC LIMIT 1),
                          (SELECT COUNT(*) FROM tickets k WHERE k.conversation = c.id)
                   FROM conversations c WHERE c.viewer = 'customer'"""
            )
        out: dict[str, int] = {}
        for outcome, helpful, tickets in rows:
            if outcome is None:
                continue
            if tickets:
                end = "passed_on"
            elif outcome != "answer":
                end = "left_without_answer"
            else:
                end = {None: "left_after_answer", 0: "said_no", 1: "said_yes"}[helpful]
            out[end] = out.get(end, 0) + 1
        return out

    def asked(self, viewer: Viewer, limit: int = 300) -> list[tuple[str, str]]:
        """(question, kind of viewer): what was asked lately, each question once, the latest first."""
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                "SELECT t.standalone, c.viewer FROM turns t JOIN conversations c ON c.id = t.conversation ORDER BY t.id DESC LIMIT ?",
                (limit,),
            )
        return list(dict.fromkeys((r[0], r[1]) for r in rows))

    # --- questions that are asked again after every change --------------------------------------------

    def checks(self, viewer: Viewer) -> list[dict]:
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run("SELECT id, question, viewer, expect, article, says, made, ran, problems FROM checks ORDER BY made, id")
        names = ("id", "question", "viewer", "expect", "article", "says", "made", "ran", "problems")
        return [{**dict(zip(names, r, strict=True)), "says": json.loads(r[5]), "problems": json.loads(r[8])} for r in rows]

    def add_check(self, check: dict, now: str) -> None:
        with self._transaction(write=True) as run:
            run(
                "INSERT INTO checks (id, question, viewer, expect, article, says, made, ran, problems) VALUES (?, ?, ?, ?, ?, ?, ?, '', '[]')",
                (check["id"], check["question"], check["viewer"], check["expect"], check["article"], json.dumps(check["says"]), now),
            )

    def mark_check(self, check_id: str, problems: list[str], now: str) -> bool:
        with self._transaction(write=True) as run:
            run("UPDATE checks SET ran = ?, problems = ? WHERE id = ?", (now, json.dumps(problems), check_id))
            return bool(run("SELECT 1 FROM checks WHERE id = ?", (check_id,)))

    def remove_check(self, check_id: str) -> bool:
        with self._transaction(write=True) as run:
            known = bool(run("SELECT 1 FROM checks WHERE id = ?", (check_id,)))
            run("DELETE FROM checks WHERE id = ?", (check_id,))
        return known

    def unanswered(self, viewer: Viewer, limit: int = 500) -> list[tuple[str, str, str]]:
        """(question, conversation ref, when) for what customers asked and the articles do not cover, oldest first."""
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                """SELECT t.standalone, c.ref, t.asked FROM turns t JOIN conversations c ON c.id = t.conversation
                   WHERE c.viewer = 'customer' AND t.outcome IN ('not_in_docs', 'not_supported') ORDER BY t.id DESC LIMIT ?""",
                (limit,),
            )
        return [tuple(r) for r in reversed(rows)]

    def list_articles(self, viewer: Viewer) -> list[dict]:
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                """SELECT a.id, a.title, a.category, a.audience, a.updated, a.version, a.flags, COALESCE(c.times, 0)
                   FROM articles a LEFT JOIN (SELECT article, COUNT(*) AS times FROM cited GROUP BY article) c ON c.article = a.id"""
            )
        names = ("id", "title", "category", "audience", "updated", "version")
        return sorted(
            ({**dict(zip(names, r[:6], strict=True)), "flags": json.loads(r[6]), "cited": int(r[7])} for r in rows),
            key=lambda a: (a["title"].lower(), a["id"]),
        )

    def totals(self, viewer: Viewer) -> dict[str, int]:
        """How often each outcome occurred for customers."""
        self._only(viewer.manages)
        with self._transaction() as run:
            rows = run(
                "SELECT t.outcome, COUNT(*) FROM turns t JOIN conversations c ON c.id = t.conversation WHERE c.viewer = 'customer' GROUP BY t.outcome"
            )
        return {r[0]: int(r[1]) for r in rows}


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

    def __init__(self, dsn: str, schema: str = "supportbot", connections: int = CONNECTIONS) -> None:
        if not schema.replace("_", "").isalnum() or not schema[0].isalpha():
            raise ValueError("The schema name may hold only letters, digits and underscores")
        self.dsn, self.schema = dsn, schema
        self._idle: queue.LifoQueue = queue.LifoQueue()
        self._room = threading.BoundedSemaphore(connections)
        self._open()

    def _connect(self):
        import psycopg

        # "public" stays on the path because that is where the vector type usually lives.
        return psycopg.connect(self.dsn, options=f"-c search_path={self.schema},public", application_name=f"supportbot {self.schema}")

    def _take(self):
        """One of a few connections that all threads share. A server allows only so many, and it has to
        be enough for several copies of this app."""
        if not self._room.acquire(timeout=BUSY):
            raise StoreError("The database has been busy for too long")
        try:
            while True:
                try:
                    con, used = self._idle.get_nowait()
                except queue.Empty:
                    return self._connect()
                # Databases are restarted, and firewalls drop quiet connections. One that was idle is asked first.
                if not con.closed and (time.monotonic() - used < 0.2 or self._answers(con)):
                    return con
                self._broken(con)
        except BaseException:
            self._room.release()
            raise

    def _give(self, con) -> None:
        if not con.closed:
            self._idle.put((con, time.monotonic()))
        self._room.release()

    def _broken(self, con) -> None:
        with contextlib.suppress(Exception):
            con.close()

    @staticmethod
    def _answers(con) -> bool:
        try:
            con.execute("SELECT 1")
            con.rollback()
        except Exception:
            return False
        return True

    def close(self) -> None:
        """Close the connections that nobody is using."""
        with contextlib.suppress(queue.Empty):
            while True:
                self._broken(self._idle.get_nowait()[0])

    def _prepare(self, run) -> None:
        run("SELECT pg_advisory_xact_lock(726240117)")  # several copies of the app may start on a new database at once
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
