"""Turns the questions the articles could not answer into a list of what to write next."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .vocabulary import Vocabulary

ALIKE_WORDS = 0.38  # shared, weighted words between two questions, from 0 to 1
ALIKE_BOTH = 0.52  # the same, averaged with the likeness of their vectors
MOST = 500  # the latest questions that are looked at


@dataclass(frozen=True)
class Asked:
    text: str
    conversation: str
    when: str


@dataclass(frozen=True)
class Gap:
    topic: str  # the most typical question of the group, as a customer asked it
    questions: tuple[str, ...]
    times: int
    conversations: int
    last: str


def group(asked: Sequence[Asked], vocabulary: Vocabulary, weight: Callable[[str], float], vectors: np.ndarray | None = None) -> list[Gap]:
    """Questions about the same thing, together. The most asked first."""
    asked = asked[-MOST:]
    if vectors is not None:
        vectors = vectors[-MOST:]
    if not asked:
        return []
    meanings = [vocabulary.meaning(a.text) for a in asked]
    likeness = np.array([[_alike(a, b, weight) for b in meanings] for a in meanings])
    least = ALIKE_WORDS
    if vectors is not None:
        close = np.clip((vectors @ vectors.T - 0.5) / 0.5, 0, 1)  # unrelated questions of this model sit around 0.5
        likeness, least = (likeness + close) / 2, ALIKE_BOTH
    groups = _join(likeness, least)
    out = []
    for members in groups:
        middle = max(members, key=lambda n: (float(likeness[n, members].sum()), -len(asked[n].text), -n))
        texts = dict.fromkeys(asked[n].text for n in sorted(members, key=lambda n: n != middle))
        out.append(
            Gap(
                topic=asked[middle].text,
                questions=tuple(texts),
                times=len(members),
                conversations=len({asked[n].conversation for n in members}),
                last=max(asked[n].when for n in members),
            )
        )
    return sorted(out, key=lambda g: (-g.conversations, -g.times, g.topic))


def _join(likeness: np.ndarray, least: float) -> list[list[int]]:
    """Joins the two closest groups, measured by their average likeness, until none are close enough."""
    close = likeness.astype(float).copy()
    np.fill_diagonal(close, -1)
    groups: list[list[int]] = [[n] for n in range(len(close))]
    while True:
        i, j = sorted(int(x) for x in np.unravel_index(np.argmax(close), close.shape))
        if close[i, j] <= least:
            return [g for g in groups if g]
        a, b = len(groups[i]), len(groups[j])
        close[i] = close[:, i] = (a * close[i] + b * close[j]) / (a + b)
        close[i, i] = close[j] = -1
        close[:, j] = -1
        groups[i] += groups[j]
        groups[j] = []


def _alike(a: set[str], b: set[str], weight: Callable[[str], float]) -> float:
    def size(words: set[str]) -> float:
        return sum(weight(w) ** 2 for w in words)

    both = math.sqrt(size(a) * size(b))
    return size(a & b) / both if both else 0.0
