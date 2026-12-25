"""Trying out a change before anybody sees it.

DraftStore is the knowledge base as it would be if one article were saved, or gone. It writes nothing.
The search, the checks and the model run on it unchanged, so what a trial shows is what customers would
get. Questions whose passages stay the same are skipped: the same prompt cannot give another answer.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from .assistant import PASSAGES, Assistant
from .documents import Article, Chunk, chunks_of
from .embedders import Embedder
from .figures import figures, missing
from .library import careful
from .llm import LLM
from .prompts import answer_prompt
from .retrieval import Retriever, questions_in
from .store import Store
from .viewer import ADMIN, VIEWERS, Viewer

MAX_RUNS = 20  # questions put to the model in one trial
AT_ONCE = 4


class DraftStore:
    """The part of Store that a search needs, with one article replaced (or removed, if `article` is None)."""

    def __init__(self, store: Store, article_id: str, article: Article | None, embedder: Embedder | None) -> None:
        self._store, self._id = store, article_id
        self._chunks = chunks_of(article) if article else []
        self._vectors = (
            careful(embedder.passages)([f"{c.title}\n{c.heading}\n{c.text}" for c in self._chunks]) if embedder and self._chunks else None
        )

    def revision(self) -> int:
        return self._store.revision()

    def dismissed(self) -> set[str]:
        return self._store.dismissed()

    def chunks(self, viewer: Viewer) -> list[Chunk]:
        kept = [c for c in self._store.chunks(viewer) if c.article != self._id]
        return sorted([*kept, *(c for c in self._chunks if viewer.may_see(c.audience))], key=lambda c: c.article)

    def nearest(self, vector: np.ndarray, viewer: Viewer, limit: int) -> list[tuple[str, float]]:
        # Enough rows that the places of the article's old passages can be filled by others.
        old = sum(c.article == self._id for c in self._store.chunks(viewer))
        found = [(i, s) for i, s in self._store.nearest(vector, viewer, limit + old) if i.partition("#")[0] != self._id]
        if self._vectors is not None:
            likeness = self._vectors @ np.asarray(vector, dtype=np.float32)
            found += [(c.id, float(s)) for c, s in zip(self._chunks, likeness, strict=True) if viewer.may_see(c.audience)]
        return sorted(found, key=lambda f: (-f[1], f[0]))[:limit]


class Remembering:
    """A model whose replies are kept for a while, so that trying a text again costs only what has changed."""

    def __init__(self, llm: LLM, size: int = 500) -> None:
        self._llm, self._size = llm, size
        self._known: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        return self._llm.name

    def complete(self, system: str, user: str, schema: dict) -> str:
        key = hashlib.sha256(f"{self.name}\n{system}\n{user}".encode()).hexdigest()
        with self._lock:
            if key in self._known:
                return self._known[key]
        reply = self._llm.complete(system, user, schema)
        with self._lock:
            self._known[key] = reply
            while len(self._known) > self._size:
                self._known.popitem(last=False)
        return reply


class _Once:
    """An embedder that turns each question into a vector once, and all of them in one request if it can."""

    def __init__(self, embedder: Embedder, texts: list[str]) -> None:
        self._embedder, self.name = embedder, embedder.name
        self._known: dict[str, np.ndarray] = {}
        texts = list(dict.fromkeys(texts))
        with contextlib.suppress(Exception):  # then one by one, and the search copes with a service that is away
            self._known = dict(zip(texts, embedder.queries(texts) if texts else [], strict=True))

    def passages(self, texts) -> np.ndarray:
        return careful(self._embedder.passages)(texts)

    def query(self, text: str) -> np.ndarray:
        if text not in self._known:
            self._known[text] = self._embedder.query(text)
        return self._known[text]

    def queries(self, texts) -> np.ndarray:
        return np.stack([self.query(t) for t in texts])


# --- saved checks ------------------------------------------------------------------------------------------


def judge(check: dict, reply: dict) -> list[str]:
    """Why a reply does not pass a check. Plain comparison: no model judges another."""
    kind = reply["kind"]
    done = {"answer": "answered", "clarify": "asked back", "no_answer": "did not answer"}[kind]
    if kind != check["expect"]:
        wanted = {"answer": "an answer", "clarify": "a question back", "no_answer": "no answer"}[check["expect"]]
        return [f"Expected {wanted}, but the bot {done}"]
    if kind != "answer":
        return []
    text = " ".join(s["text"] for s in reply["sentences"])
    out = [f"Does not say \u201c{phrase}\u201d" for phrase in check["says"] if not _says(phrase, text)]
    if check["article"] and check["article"] not in {s["article"] for s in reply["sources"]}:
        out.append("Rests on another article than expected")
    return out


def _says(phrase: str, text: str) -> bool:
    return phrase.lower() in text.lower() or (any(c.isdigit() for c in phrase) and not missing(phrase, text))


def worth_checking(reply: dict) -> list[str]:
    """The figures of an answer, as a suggestion for what a check should insist on."""
    if reply["kind"] != "answer":
        return []
    return list(dict.fromkeys(f.shown.strip() for s in reply["sentences"] for f in figures(s["text"])))[:4]


# --- a trial -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Question:
    text: str
    viewer: Viewer
    check: dict | None


class Trials:
    def __init__(self, assistant: Assistant, embedder: Embedder | None) -> None:
        self._live, self._embedder = assistant, embedder
        self._llm = Remembering(assistant.llm)

    def _bot(self, store, embedder: Embedder | None) -> Assistant:
        if store is self._live.store:
            retriever = copy.copy(self._live.retriever)  # with the index it has built already
            retriever.embedder = embedder
        else:
            retriever = Retriever(store, embedder, self._live.retriever.vocabulary)
        return Assistant(store, retriever, self._llm, self._live.brand)

    def check(self, check: dict) -> tuple[dict, list[str]]:
        """Put one saved check to the bot as it is now. Asks the model afresh, and returns the reply and what is wrong with it."""
        reply, _ = Assistant(self._live.store, self._live.retriever, self._live.llm, self._live.brand).rehearse(
            check["question"], VIEWERS[check["viewer"]]
        )
        return reply, judge(check, reply)

    def compare(self, article_id: str, article: Article | None, spend: Callable[[], None]) -> dict:
        """What would change for the saved checks and for the questions asked lately."""
        store = self._live.store
        questions = [_Question(c["question"], VIEWERS[c["viewer"]], c) for c in store.checks(ADMIN)]
        known = {(q.text.casefold(), q.viewer.kind) for q in questions}
        for text, kind in store.asked(ADMIN):
            if (text.casefold(), kind) not in known:
                known.add((text.casefold(), kind))
                questions.append(_Question(text, VIEWERS[kind], None))

        # Each question is searched for four times here: before and after, to compare the passages and to answer.
        texts = [t for q in questions for t in (q.text, *questions_in(q.text))]
        both = {id(e): e for e in (self._live.retriever.embedder, self._embedder) if e is not None}  # usually one and the same
        once = {key: _Once(e, texts) for key, e in both.items()}
        now = self._bot(store, once.get(id(self._live.retriever.embedder)))
        then = self._bot(DraftStore(store, article_id, article, self._embedder), once.get(id(self._embedder)))

        def passages(bot: Assistant, q: _Question) -> str:
            return answer_prompt(q.text, bot.retriever.search(q.text, q.viewer, PASSAGES), True)

        touched = [q for q in questions if passages(now, q) != passages(then, q)]
        run = touched[:MAX_RUNS]
        for _ in run:
            spend()

        def both(q: _Question) -> dict:
            before, after = now.rehearse(q.text, q.viewer)[0], then.rehearse(q.text, q.viewer)[0]
            wrong = (judge(q.check, before), judge(q.check, after)) if q.check else ([], [])
            return {
                "question": q.text,
                "viewer": q.viewer.kind,
                "check": q.check["id"] if q.check else None,
                "before": before,
                "after": after,
                "result": _result(q.check, *wrong),
                "problems": wrong[1],
                "changed": _changed(before, after),
            }

        with ThreadPoolExecutor(AT_ONCE) as pool:
            rows = list(pool.map(both, run))
        order = {"breaks": 0, "still_fails": 1, "fixed": 2, "": 3, "passes": 4}
        rows.sort(key=lambda r: (order[r["result"]], ["facts", "wording", ""].index(r["changed"])))
        return {"looked_at": len(questions), "touched": len(touched), "not_run": len(touched) - len(run), "rows": rows}


def _result(check: dict | None, before: list[str], after: list[str]) -> str:
    if check is None:
        return ""
    if after:
        return "still_fails" if before else "breaks"
    return "fixed" if before else "passes"


def _changed(before: dict, after: dict) -> str:
    """ "facts" if the kind of reply, a figure or an article differs, "wording" if only the words do, else nothing."""

    def facts(reply: dict) -> tuple:
        if reply["kind"] != "answer":
            return (reply["kind"],)
        text = " ".join(s["text"] for s in reply["sentences"])
        return "answer", frozenset(f.key() for f in figures(text)), frozenset(s["article"] for s in reply["sources"])

    if facts(before) != facts(after):
        return "facts"
    words = [[s["text"] for s in r.get("sentences", [])] or r.get("message") for r in (before, after)]
    return "wording" if words[0] != words[1] else ""
