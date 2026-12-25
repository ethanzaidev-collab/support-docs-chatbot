"""Finds articles that state different figures for the same thing.

Help centers rot: a new article is written and the old one stays online. Both are then "in the
documentation", and a bot that quotes either looks right. This compares every statement that holds a
figure with those of all other articles and reports pairs that are about the same thing and disagree.

It sees figures only. Two articles that contradict each other in words ("can be undone" and "cannot
be undone") are not found here.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import defaultdict
from dataclasses import dataclass

from .documents import Chunk
from .figures import Figure, figures
from .vocabulary import Vocabulary
from .words import BM25, stem, terms

ALIKE = 0.55  # how much two statements must be about the same thing, from 0 to 1
SHARED = 2  # and how many words they must share besides the thing that is counted


@dataclass(frozen=True)
class Claim:
    chunk: Chunk
    text: str  # as it stands in the passage
    says: str  # the figure as written


@dataclass(frozen=True)
class Conflict:
    key: str
    newer: Claim
    older: Claim
    settled: bool  # False when both articles have the same date, so that neither can be preferred


@dataclass(frozen=True)
class _Statement:
    chunk: Chunk
    text: str
    context: str
    words: frozenset[str]
    values: dict[str, dict[str, str]]  # {what is measured: {value: as written}}
    nouns: frozenset[str]


def statements(text: str) -> list[str]:
    """The sentences of a passage. A table row gives one statement per column: "Team. Texts per month: 1,000"."""
    out = []
    for block in text.split("\n"):
        subject, dot, rest = block.partition(". ")
        cells = rest.rstrip(".").split("; ")
        if dot and rest.endswith(".") and all(": " in c for c in cells):
            out += [f"{subject}. {cell}" for cell in cells]
        else:
            out += [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"^\d+\. ", "", block)) if s]
    return out


_SMALL = frozenset(
    stem(w)
    for w in "within after before until each every per above below up more least most than again also only over include number total".split()
)


def _measures(text: str) -> tuple[dict[str, dict[str, str]], set[str]]:
    """What the figures of a statement measure. A bare number is described by the word after it, or by its column."""
    out: dict[str, dict[str, str]] = defaultdict(dict)
    nouns: set[str] = set()
    low = text.lower()
    for figure in figures(text):
        if figure.kind in ("code", "date"):
            continue
        if figure.kind == "number":
            after = re.match(r"[\s-]*([a-z]+)", low.split(figure.shown.strip(), 1)[-1])
            if after:
                nouns.add(stem(after[1]))
            elif ": " in low:
                nouns |= set(terms(low.rsplit(": ", 1)[0].split(". ", 1)[-1])) - _SMALL
        measure = figure.unit if figure.kind == "amount" else figure.kind
        out[measure][figure.value] = figure.shown.strip()
    return dict(out), nouns


def _bare(text: str, found: list[Figure]) -> str:
    """The statement without its figures: what it is about."""
    low = text
    for figure in found:
        low = re.sub(re.escape(figure.shown.strip()), " ", low, count=1, flags=re.I)
    return low


def find(chunks: list[Chunk], vocabulary: Vocabulary) -> list[Conflict]:
    """Every contradiction among these chunks, the newer side first. Pass only what the viewer may see."""
    items: list[_Statement] = []
    for chunk in chunks:
        for text in statements(chunk.text):
            values, nouns = _measures(text)
            if values:
                words = frozenset(vocabulary.meaning(_bare(text, figures(text))) - _SMALL)
                items.append(_Statement(chunk, text, f"{chunk.title}. {chunk.heading}. {text}", words, values, frozenset(nouns)))
    index = BM25([list(vocabulary.meaning(f"{c.title} {c.heading} {c.text}")) for c in chunks])

    def weight(words: set[str] | frozenset[str]) -> float:
        return sum(index.idf(w) for w in words)

    out: dict[str, Conflict] = {}
    for n, a in enumerate(items):
        for b in items[n + 1 :]:
            if a.chunk.article == b.chunk.article:
                continue
            clash = _clash(a, b)
            if not clash or likeness(a.words, b.words, weight) < ALIKE or len((a.words & b.words) - (a.nouns & b.nouns)) < SHARED:
                continue
            if vocabulary.exclusive(a.context, b.context):
                continue
            newer, older = (a, b) if (a.chunk.updated, a.chunk.id) >= (b.chunk.updated, b.chunk.id) else (b, a)
            key = hashlib.sha256("\n".join([newer.chunk.article, newer.text, older.chunk.article, older.text]).encode()).hexdigest()[:16]
            says = clash if newer is a else (clash[1], clash[0])
            out[key] = Conflict(
                key,
                Claim(newer.chunk, newer.text, says[0]),
                Claim(older.chunk, older.text, says[1]),
                newer.chunk.updated != older.chunk.updated,
            )
    return sorted(out.values(), key=lambda c: (c.older.chunk.id, c.newer.chunk.id, c.key))


def likeness(a: frozenset[str], b: frozenset[str], weight) -> float:
    """0 to 1. Both sides count, so a short table entry is not "about the same" as every long sentence that contains it."""
    size = math.sqrt(weight(a) * weight(b))
    return weight(a & b) / size if size else 0.0


def _clash(a: _Statement, b: _Statement) -> tuple[str, str] | None:
    """The two figures, if both statements measure the same thing and no value of one is in the other."""
    for measure in a.values.keys() & b.values.keys():
        if measure == "number" and not a.nouns & b.nouns:
            continue
        if not a.values[measure].keys() & b.values[measure].keys():
            return next(iter(a.values[measure].values())), next(iter(b.values[measure].values()))
    return None


def without(passage: str, claim: Claim) -> str:
    """The passage minus the claim that lost, and minus every other statement in it that repeats the same figure.

    A table row loses the one column, and goes when none is left.
    """
    wrong = {f.key() for f in figures(claim.says)}
    about = set(terms(_bare(claim.text, figures(claim.text)))) - _SMALL
    kept = []
    for block in passage.split("\n"):
        every = statements(block)
        # "The free trial lasts 14 days" stays when "a refund within 14 days" goes: it shares the figure and nothing else.
        parts = [
            p for p in every if p != claim.text and not (wrong & {f.key() for f in figures(p)} and about & set(terms(_bare(p, figures(p)))))
        ]
        if parts == every:
            kept.append(block)
            continue
        subject, _, rest = block.partition(". ")
        if parts and all(p.startswith(f"{subject}. ") for p in parts) and all(": " in p for p in parts) and rest:
            kept.append(f"{subject}. " + "; ".join(p.removeprefix(f"{subject}. ") for p in parts) + ".")
        elif parts:
            kept.append(" ".join(parts))
    return "\n".join(kept)
