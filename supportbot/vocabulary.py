"""The words of one business: which phrases mean the same, and which exclude each other."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .words import terms

Phrase = tuple[str, ...]


@dataclass(frozen=True)
class Concept:
    """One thing a question asks about: the words as typed, and other phrases for the same thing."""

    typed: Phrase
    others: tuple[Phrase, ...] = ()


class Vocabulary:
    def __init__(self, same: list[list[str]] | None = None, different: list[list[str]] | None = None) -> None:
        self._groups: list[tuple[Phrase, ...]] = []
        self._starts: dict[str, list[tuple[Phrase, int]]] = {}
        for group in same or []:
            phrases = tuple(dict.fromkeys(p for p in (tuple(terms(str(x))) for x in group) if p))
            for phrase in phrases:
                self._starts.setdefault(phrase[0], []).append((phrase, len(self._groups)))
            self._groups.append(phrases)
        for options in self._starts.values():
            options.sort(key=lambda o: -len(o[0]))  # the longest phrase that fits wins
        self._words = {word for phrases in self._groups for phrase in phrases for word in phrase}
        alike = {str(x).lower(): [str(y) for y in group] for group in same or [] for x in group}
        self._different: list[list[tuple[str, re.Pattern]]] = []
        for group in different or []:
            patterns = []
            for name in map(str, group):
                cased = bool(re.search(r"[A-Z]", name))
                spellings = [name] if cased else {name, *alike.get(name.lower(), [])}  # "a month" says monthly too
                either = "|".join(re.escape(s) for s in sorted(spellings, key=len, reverse=True))
                patterns.append((name, re.compile(rf"\b(?:{either})(?:s|['\u2019]s)?\b", 0 if cased else re.I)))
            self._different.append(patterns)

    @classmethod
    def load(cls, path: Path) -> Vocabulary:
        """An absent file is an empty vocabulary. A malformed one is an error that names the file."""
        if not path.exists():
            return cls()
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name in ("same", "different"):
            groups = data.get(name) or [] if isinstance(data, dict) else None
            if not isinstance(groups, list) or not all(isinstance(g, list) for g in groups):
                raise ValueError(f"{path}: '{name}' must be a list of lists of phrases")
        return cls(data.get("same"), data.get("different"))

    def knows(self, word: str) -> bool:
        return word in self._words

    def _read(self, words: list[str]) -> list[tuple[Phrase, int | None]]:
        """Stemmed words as phrases of the vocabulary (with their group) and single words (without)."""
        at, out = 0, []
        while at < len(words):
            for phrase, group in self._starts.get(words[at], ()):
                if tuple(words[at : at + len(phrase)]) == phrase:
                    out.append((phrase, group))
                    at += len(phrase)
                    break
            else:
                out.append(((words[at],), None))
                at += 1
        return out

    def concepts(self, words: list[str]) -> list[Concept]:
        found: dict[Phrase, Concept] = {}
        for phrase, group in self._read(words):
            others = () if group is None else tuple(p for p in self._groups[group] if p != phrase)
            found.setdefault(phrase, Concept(phrase, others))
        return list(found.values())

    def meaning(self, text: str) -> set[str]:
        """The words of a text, with phrases that mean the same reduced to one mark. For comparing texts."""
        return {f"={group}" if group is not None else phrase[0] for phrase, group in self._read(terms(text))}

    def named(self, text: str) -> list[set[str]]:
        """For each group of names that exclude each other, the ones that a text contains."""
        return [{name for name, pattern in group if pattern.search(text)} for group in self._different]

    def exclusive(self, a: str, b: str) -> bool:
        """Whether two texts are about different members of one group, such as monthly and annual."""
        return any(x and y and not x & y for x, y in zip(self.named(a), self.named(b), strict=True))
