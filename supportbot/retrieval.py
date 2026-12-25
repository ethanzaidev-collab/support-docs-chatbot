"""Finding the passages that may answer a question: keywords, vectors, or both together."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from .conflicts import Conflict, find, without
from .documents import Chunk
from .embedders import Embedder
from .store import Store
from .viewer import Viewer
from .vocabulary import Concept, Vocabulary
from .words import BM25, terms

log = logging.getLogger(__name__)
MODES = ("keyword", "vector", "hybrid")
REST = 30.0  # seconds without vectors after the embedding service failed
POOL = 30  # how many candidates each kind of search contributes
RRF = 60  # the usual constant of reciprocal rank fusion: it keeps one first place from deciding alone
TITLE_WEIGHT = 2  # a word in the title or heading counts as if it stood in the text twice more
SYNONYM = 0.85  # a synonym counts a little less than the word that was typed
SIBLING = 0.2  # share of its article's best score that a section gets: the steps often stand next to the explanation
MAX_PARTS = 3  # of one message, that are searched for on their own
_ASKS = r"(?:where|how|what|when|why|who|which|can|could|do|does|did|is|are|will|would|should|may)\b"
_NEXT_QUESTION = re.compile(rf"(?<=[.?!;])\s+|,?\s+(?:and|also|plus)\s+(?={_ASKS})", re.I)


@dataclass(frozen=True)
class Hit:
    """A passage as it is given to the model. Its text is the section, minus statements known to be outdated."""

    chunk: Chunk
    score: float
    keyword_rank: int | None = None
    vector_rank: int | None = None
    conflicts: tuple[Conflict, ...] = ()  # contradictions this passage is part of and has not lost


@dataclass
class _Index:
    revision: int
    chunks: list[Chunk]
    by_id: dict[str, int]
    heads: list[set[str]]
    bm25: BM25
    conflicts: list[Conflict] = field(default_factory=list)


def questions_in(message: str) -> list[str]:
    """The questions in a message that asks more than one thing, or that says something else as well.

    Searched as one text, "Where do I set up X, and does Y work offline?" can fill every place with
    passages about Y. Returns nothing for a plain single question.
    """
    parts = [p.strip() for p in _NEXT_QUESTION.split(message)]
    asked = [p for p in parts if (p.endswith("?") or re.match(_ASKS, p, re.I)) and len(set(terms(p))) > 1]
    return asked[:MAX_PARTS] if len(parts) > 1 else []


class Retriever:
    def __init__(self, store: Store, embedder: Embedder | None, vocabulary: Vocabulary | None = None) -> None:
        self.store, self.embedder, self.vocabulary = store, embedder, vocabulary or Vocabulary()
        self._indexes: dict[tuple[str, ...], _Index] = {}
        self._lock = threading.Lock()
        self._resting_until = 0.0

    @property
    def mode(self) -> str:
        return "hybrid" if self.embedder else "keyword"

    def _index(self, viewer: Viewer) -> _Index:
        """An index holding only what this viewer may see. Internal text is not filtered out of a
        customer's results: it was never in the index the customer's question is put to. The same goes
        for contradictions, which are looked for among the viewer's own articles."""
        revision = self.store.revision()
        with self._lock:
            index = self._indexes.get(viewer.audiences)
            if index and index.revision == revision:
                return index
        chunks = self.store.chunks(viewer)
        heads = [terms(f"{c.title} {c.heading}") for c in chunks]
        dismissed = self.store.dismissed()
        index = _Index(
            revision=revision,
            chunks=chunks,
            by_id={c.id: n for n, c in enumerate(chunks)},
            heads=[set(h) for h in heads],
            bm25=BM25([h * TITLE_WEIGHT + terms(c.text) for h, c in zip(heads, chunks, strict=True)]),
            conflicts=[c for c in find(chunks, self.vocabulary) if c.key not in dismissed],
        )
        with self._lock:
            self._indexes[viewer.audiences] = index
        return index

    def conflicts(self, viewer: Viewer) -> list[Conflict]:
        return self._index(viewer).conflicts

    def weights(self, viewer: Viewer) -> Callable[[str], float]:
        """How telling each word is in the articles this viewer sees: rare words weigh more."""
        return self._index(viewer).bm25.idf

    def _concepts(self, index: _Index, question: str) -> list[Concept]:
        words = [w if self.vocabulary.knows(w) else index.bm25.correct(w) for w in terms(question)]
        return self.vocabulary.concepts(words)

    def search(self, question: str, viewer: Viewer, limit: int = 6, mode: str | None = None) -> list[Hit]:
        mode = mode or self.mode
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        index = self._index(viewer)
        lists = [self._ranked(index, text, viewer, mode) for text in (question, *questions_in(question))]
        hits: dict[str, Hit] = {}
        for rank in range(POOL):  # the message as a whole and each question in it take turns
            for hit in (ranked[rank] for ranked in lists if rank < len(ranked)):
                if hit.chunk.id not in hits and len(hits) < limit:
                    below = min((h.score for h in hits.values()), default=hit.score)
                    hits[hit.chunk.id] = replace(hit, score=min(hit.score, below))
        found = self._settle(index, list(hits.values()))
        if not all(viewer.may_see(h.chunk.audience) for h in found):  # cannot happen; if it ever does, say nothing
            raise PermissionError("A passage outside this viewer's audience reached the results")
        return found

    def _ranked(self, index: _Index, question: str, viewer: Viewer, mode: str) -> list[Hit]:
        concepts = self._concepts(index, question)
        found = [self._matches(index, concept) for concept in concepts]
        keyword: dict[int, int] = {}
        vector: dict[int, int] = {}
        if mode != "vector":
            scores: dict[int, float] = defaultdict(float)
            for matches in found:
                for n, (score, _) in matches.items():
                    scores[n] += score
            keyword = {n: rank for rank, n in enumerate(sorted(scores, key=lambda n: (-scores[n], n))[:POOL], 1)}
        if mode != "keyword" and self.embedder and question.strip():
            near = self._near(question, viewer)
            # A chunk can be newer than this index if an article was saved a moment ago. Skip it, do not crash.
            vector = {index.by_id[i]: rank for rank, (i, _) in enumerate(near, 1) if i in index.by_id}
        fused = {n: sum(1 / (RRF + ranks[n]) for ranks in (keyword, vector) if n in ranks) for n in {*keyword, *vector}}
        scored = self._rerank(index, concepts, found, fused)
        article: dict[str, float] = defaultdict(float)
        for n, score in scored.items():
            article[index.chunks[n].article] = max(article[index.chunks[n].article], score)
        scored = {n: score + SIBLING * article[index.chunks[n].article] for n, score in scored.items()}
        best = sorted(scored, key=lambda n: (-scored[n], index.chunks[n].id))
        return [Hit(index.chunks[n], scored[n], keyword.get(n), vector.get(n)) for n in best]

    def _near(self, question: str, viewer: Viewer) -> list[tuple[str, float]]:
        """Nothing if the embedding service does not answer: the search then goes on with keywords, and
        leaves the service alone for a while, so that not every question has to wait for it."""
        if time.monotonic() < self._resting_until:
            return []
        try:
            vector = self.embedder.query(question)
        except Exception as error:
            log.warning("No vector for a question, searching by keywords only: %s", type(error).__name__)
            self._resting_until = time.monotonic() + REST
            return []
        return self.store.nearest(vector, viewer, POOL)

    @staticmethod
    def _matches(index: _Index, concept: Concept) -> dict[int, tuple[float, float]]:
        """{section: (BM25 score, share of the concept it covers)}, by the words typed or by a synonym."""
        size = len(concept.typed)
        out = {}
        for n, score in index.bm25.scores(concept.typed).items():
            out[n] = (score, 0.0)
        for word in concept.typed:
            for n in index.bm25.holding([word]):
                out[n] = (out[n][0], out[n][1] + 1 / size)
        for other in concept.others:
            whole, scores = index.bm25.holding(other), index.bm25.scores(other)
            for n in whole:
                score, share = out.get(n, (0.0, 0.0))
                out[n] = (max(score, SYNONYM * scores[n]), max(share, SYNONYM))
        return out

    @staticmethod
    def _rerank(
        index: _Index, concepts: list[Concept], found: list[dict[int, tuple[float, float]]], fused: dict[int, float]
    ) -> dict[int, float]:
        """Second look at the pooled candidates: how much of the question does this section cover?

        Rare words weigh more. The fused rank is scaled to 0..1, so both halves count about equally.
        """

        def telling(concept: Concept) -> float:
            known = [p for p in (concept.typed, *concept.others) if index.bm25.holding(p)]
            return max(index.bm25.idf(w) for w in (known[0] if known else concept.typed))

        weights = [telling(c) for c in concepts]
        total = sum(weights)
        out = {}
        for n, value in fused.items():
            out[n] = value * RRF / 2
            if total:
                out[n] += 0.7 * sum(w * m[n][1] for w, m in zip(weights, found, strict=True) if n in m) / total
                headed = (any(set(p) <= index.heads[n] for p in (c.typed, *c.others)) for c in concepts)
                out[n] += 0.3 * sum(w for w, h in zip(weights, headed, strict=True) if h) / total
        return out

    @staticmethod
    def _settle(index: _Index, hits: list[Hit]) -> list[Hit]:
        """Take outdated statements out of the passages and make sure the current ones are there.

        The model never sees the figure that lost, so it cannot repeat it by mistake: a sentence with
        that figure would fail the check. The customer is still told about the contradiction, by code.
        """
        lost: dict[str, list[Conflict]] = defaultdict(list)
        won: dict[str, list[Conflict]] = defaultdict(list)
        for conflict in index.conflicts:
            (lost if conflict.settled else won)[conflict.older.chunk.id].append(conflict)
            won[conflict.newer.chunk.id].append(conflict)
        out: dict[str, Hit] = {}
        found = {hit.chunk.id: hit for hit in hits}

        def add(hit: Hit) -> float:
            """Put a passage in without what it lost, and before it the passages it lost to. Its place in the order."""
            if hit.chunk.id in out:
                return out[hit.chunk.id].score
            text, score = hit.chunk.text, hit.score
            for conflict in lost[hit.chunk.id]:
                text = without(text, conflict.older)
                winner = conflict.newer.chunk  # it may have lost to a third article in its turn
                score = min(score, add(found.get(winner.id, Hit(winner, hit.score))) - 0.001)  # the current passage comes first
            if text:
                out[hit.chunk.id] = replace(hit, score=score, chunk=replace(hit.chunk, text=text))
            return score

        for hit in hits:
            add(hit)
        kept = sorted(out.values(), key=lambda h: -h.score)
        return [replace(h, conflicts=tuple(won[h.chunk.id])) for h in kept]
