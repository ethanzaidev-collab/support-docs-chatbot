"""Finding the passages that may answer a question: keywords, vectors, or both together."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from .documents import Chunk
from .embedders import Embedder
from .store import Store
from .viewer import Viewer
from .words import BM25, terms

MODES = ("keyword", "vector", "hybrid")
POOL = 30  # how many candidates each kind of search contributes
RRF = 60  # the usual constant of reciprocal rank fusion: it keeps one first place from deciding alone
TITLE_WEIGHT = 2  # a word in the title or heading counts as if it stood in the text twice more


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    keyword_rank: int | None
    vector_rank: int | None


@dataclass
class _Index:
    revision: int
    chunks: list[Chunk]
    by_id: dict[str, int]
    terms: list[set[str]]
    heads: list[set[str]]
    bm25: BM25


class Retriever:
    def __init__(self, store: Store, embedder: Embedder | None) -> None:
        self.store, self.embedder = store, embedder
        self._indexes: dict[tuple[str, ...], _Index] = {}
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        return "hybrid" if self.embedder else "keyword"

    def _index(self, viewer: Viewer) -> _Index:
        """An index holding only what this viewer may see. Internal text is not filtered out of a
        customer's results: it was never in the index the customer's question is put to."""
        revision = self.store.revision()
        with self._lock:
            index = self._indexes.get(viewer.audiences)
            if index and index.revision == revision:
                return index
        chunks = self.store.chunks(viewer)
        heads = [terms(f"{c.title} {c.heading}") for c in chunks]
        bodies = [terms(c.text) for c in chunks]
        index = _Index(
            revision=revision,
            chunks=chunks,
            by_id={c.id: n for n, c in enumerate(chunks)},
            terms=[{*h, *b} for h, b in zip(heads, bodies, strict=True)],
            heads=[set(h) for h in heads],
            bm25=BM25([h * TITLE_WEIGHT + b for h, b in zip(heads, bodies, strict=True)]),
        )
        with self._lock:
            self._indexes[viewer.audiences] = index
        return index

    def search(self, question: str, viewer: Viewer, limit: int = 6, mode: str | None = None) -> list[Hit]:
        mode = mode or self.mode
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        index = self._index(viewer)
        query = [index.bm25.correct(t) for t in terms(question)]
        keyword: dict[int, int] = {}
        vector: dict[int, int] = {}
        if mode != "vector" and query:
            scores = index.bm25.scores(query)
            keyword = {n: rank for rank, n in enumerate(sorted(scores, key=lambda n: (-scores[n], n))[:POOL], 1)}
        if mode != "keyword" and self.embedder and question.strip():
            near = self.store.nearest(self.embedder.query(question), viewer, POOL)
            # A chunk can be newer than this index if an article was saved a moment ago. Skip it, do not crash.
            vector = {index.by_id[i]: rank for rank, (i, _) in enumerate(near, 1) if i in index.by_id}
        fused = {n: sum(1 / (RRF + ranks[n]) for ranks in (keyword, vector) if n in ranks) for n in {*keyword, *vector}}
        scored = {n: self._rerank(index, query, n, value) for n, value in fused.items()}
        best = sorted(scored, key=lambda n: (-scored[n], index.chunks[n].id))[:limit]
        hits = [Hit(index.chunks[n], scored[n], keyword.get(n), vector.get(n)) for n in best]
        if not all(viewer.may_see(h.chunk.audience) for h in hits):  # cannot happen; if it ever does, say nothing
            raise PermissionError("A passage outside this viewer's audience reached the results")
        return hits

    @staticmethod
    def _rerank(index: _Index, query: list[str], n: int, fused: float) -> float:
        """Second look at the pooled candidates: how much of the question does this section cover?

        Rare words weigh more. The fused rank is scaled to 0..1, so both halves count about equally.
        """
        wanted = set(query)
        total = sum(index.bm25.idf(t) for t in wanted)
        if not total:
            return fused * RRF / 2
        covered = sum(index.bm25.idf(t) for t in wanted & index.terms[n]) / total
        headed = sum(index.bm25.idf(t) for t in wanted & index.heads[n]) / total
        return fused * RRF / 2 + 0.7 * covered + 0.3 * headed
