"""Checks a model's reply against the passages it was given. Nothing unchecked is shown.

A citation written by a model is a claim, not evidence. Here each sentence has to earn its place:

1. It cites at least one passage, and only passages that this search really returned.
2. Every figure in it (amount, date, time, percentage, duration, count, code) is in a passage it cites.
3. It contains no address, link or phone number that its passages do not contain.

A sentence that fails is withdrawn as a whole. It is never repaired, because a repaired sentence would
be one that nobody wrote and nobody checked.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .figures import missing
from .retrieval import Hit
from .screen import gives_orders, visible
from .words import terms

MAX_SENTENCES = 8
MAX_LENGTH = 600
_ADDRESS = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?:|www\.|//)\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:example|com|net|org|io|co|app|dev|info|biz|ai|me|ly)\b(?:/\S*)?",
    re.I,
)
_MARKUP = re.compile(r"!?\[([^\]]*)\]\([^)]*\)|<[^>]+>|[*_`#]{2,}")


@dataclass(frozen=True)
class Sentence:
    text: str
    cites: tuple[int, ...]


@dataclass(frozen=True)
class Withheld:
    text: str
    reason: str


@dataclass
class Checked:
    action: str  # answer, clarify, decline or broken
    sentences: list[Sentence] = field(default_factory=list)
    withheld: list[Withheld] = field(default_factory=list)
    question: str = ""
    options: list[str] = field(default_factory=list)
    reason: str = ""


def _source(hit: Hit) -> str:
    c = hit.chunk
    return f"{c.title}\n{c.heading}\nUpdated {c.updated}\n{c.text}"


def problem(text: str, cites: list, hits: list[Hit]) -> str | None:
    """Why this sentence may not be shown, or None."""
    if not cites:
        return "no source given"
    if any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(hits) for n in cites):
        return "cites a passage that was not in the search results"
    if len(text) > MAX_LENGTH:
        return "too long for one sentence"
    if gives_orders(text):
        return "repeats an instruction planted in an article"
    source = "\n".join(_source(hits[n - 1]) for n in cites)
    known = {a.lower().rstrip(".,;:)") for a in _ADDRESS.findall(visible(source))}
    for address in _ADDRESS.findall(visible(text)):
        if address.lower().rstrip(".,;:)") not in known:
            return f"address not in the source: {address}"
    absent = missing(text, source)
    if absent:
        return f"figure not in the source: {', '.join(absent)}"
    return None


def check(raw: str, hits: list[Hit]) -> Checked:
    """Read a reply and keep what holds up. A reply that cannot be read is "broken", never an exception."""
    try:
        reply = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return Checked("broken", reason="not JSON")
    if not isinstance(reply, dict):
        return Checked("broken", reason="not an object")
    action = reply.get("action")
    if action == "decline":
        reason = reply.get("reason")
        return Checked("decline", reason=reason if reason in ("not_in_docs", "out_of_scope") else "not_in_docs")
    if action == "clarify":
        question, options = reply.get("question"), reply.get("options")
        texts = [question, *(options if isinstance(options, list) else [])]
        # A question back to the customer carries no source, so it may not carry a claim either.
        if not all(isinstance(t, str) and t.strip() and len(t) <= 200 and not _ADDRESS.search(t) and not gives_orders(t) for t in texts):
            return Checked("broken", reason="unusable question")
        everything = "\n".join(map(_source, hits))
        if any(missing(t, everything) for t in texts):
            return Checked("broken", reason="question contains a figure from nowhere")
        return Checked("clarify", question=_clean(texts[0]), options=[_clean(t) for t in texts[1:5]])
    if action != "answer" or not isinstance(reply.get("sentences"), list):
        return Checked("broken", reason="unknown action")

    out = Checked("answer")
    for item in reply["sentences"][:MAX_SENTENCES]:
        text = item.get("text") if isinstance(item, dict) else None
        cites = item.get("cites") if isinstance(item, dict) else None
        if not isinstance(text, str) or not text.strip():
            continue
        text = _clean(text)
        why = problem(text, cites if isinstance(cites, list) else [], hits)
        if why:
            out.withheld.append(Withheld(text, why))
            if not out.sentences:  # the opening sentence is the answer; what follows leans on it
                rest = [i.get("text") for i in reply["sentences"][1:MAX_SENTENCES] if isinstance(i, dict)]
                out.withheld += [Withheld(_clean(t), "follows a withdrawn opening sentence") for t in rest if isinstance(t, str)]
                break
        else:
            out.sentences.append(Sentence(text, tuple(dict.fromkeys(cites))))
    return out


def _clean(text: str) -> str:
    return " ".join(_MARKUP.sub(lambda m: m.group(1) or "", visible(text)).split())


def quote(sentence: str, passage: str) -> str:
    """The part of the passage that shares the most with the sentence, to highlight next to the answer."""
    wanted = set(terms(sentence))
    parts = [s for block in passage.split("\n") for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block) if s.strip()]

    def fit(part: str) -> float:
        have = set(terms(part))
        return len(wanted & have) / (len(have) + len(wanted) or 1)

    return max(parts, key=fit, default="")
