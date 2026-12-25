"""Turning text into search terms, and a small BM25 index over them."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from functools import lru_cache

import snowballstemmer

from .screen import visible

_WORD = re.compile(r"[^\W_]+(?:[.,]\d+)*")
_STEMMER = snowballstemmer.stemmer("english")
STOPWORDS = frozenset(
    """a about am an and any are as at be been being but by can could did do does doing done for from get gets getting
    give had has have having he her him his how i if in into is it its just let me my no not of on or our out please
    she should so some than that the their them then there these they this those to too up us was we were what when
    where which who whom why will with would you your yours im ive id dont cant wont doesnt isnt whats hi hello hey
    thanks thank""".split()
)


@lru_cache(maxsize=50_000)
def stem(word: str) -> str:
    return _STEMMER.stemWord(word)


def words(text: str) -> list[str]:
    """Lower-case words. "clock-in" gives two, "1,500" and "99.9" stay whole, "don't" loses its apostrophe."""
    text = visible(text).lower().replace("'", "").replace("\u2019", "")
    return [w.replace(",", "") for w in _WORD.findall(text)]


def terms(text: str) -> list[str]:
    return [stem(w) for w in words(text) if w not in STOPWORDS]


def _within(a: str, b: str, limit: int) -> bool:
    """Whether two words differ by at most `limit` edits (a swap of neighbouring letters is one edit)."""
    if abs(len(a) - len(b)) > limit:
        return False
    older: list[int] = []
    last = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, older[j - 2] + 1)
            row.append(cost)
        if min(row) > limit:
            return False
        older, last = last, row
    return last[-1] <= limit


class BM25:
    """Okapi BM25 over lists of terms. Built once per audience, so scores for customers are computed
    from public text alone and carry no trace of what the internal articles contain."""

    def __init__(self, documents: Sequence[Sequence[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.size = len(documents)
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        average = (sum(map(len, documents)) / self.size) if self.size else 0.0
        for n, document in enumerate(documents):
            norm = k1 * (1 - b + b * len(document) / average) if average else k1
            for term, count in Counter(document).items():
                self.postings[term].append((n, count * (k1 + 1) / (count + norm)))

    def idf(self, term: str) -> float:
        found = len(self.postings.get(term, ()))
        return math.log(1 + (self.size - found + 0.5) / (found + 0.5))

    def correct(self, term: str) -> str:
        """The indexed term a misspelt one most likely stands for, or the term itself."""
        if term in self.postings or len(term) < 5 or any(c.isdigit() for c in term):
            return term
        limit = 1 if len(term) < 8 else 2
        near = [t for t in self.postings if t[0] == term[0] and _within(term, t, limit)]
        return max(near, key=lambda t: (len(self.postings[t]), t), default=term)

    def scores(self, query: Iterable[str]) -> dict[int, float]:
        out: dict[int, float] = defaultdict(float)
        for term in dict.fromkeys(query):
            weight = self.idf(term)
            for n, value in self.postings.get(term, ()):
                out[n] += weight * value
        return dict(out)

    def holding(self, phrase: Sequence[str]) -> set[int]:
        """The documents that contain every word of a phrase."""
        found = [{n for n, _ in self.postings.get(term, ())} for term in phrase]
        return set.intersection(*found) if found else set()
