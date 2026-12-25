"""Bringing articles into the knowledge base and keeping the index in step with them."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .documents import Article, ArticleError, parse
from .embedders import Embedder
from .store import Store

FORMATS = {".md": "md", ".html": "html", ".htm": "html"}


@dataclass
class ImportReport:
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: int = 0
    failed: dict[str, str] = field(default_factory=dict)
    embedded: int = 0

    def summary(self) -> str:
        text = f"{len(self.added)} added, {len(self.changed)} changed, {len(self.removed)} removed, {self.unchanged} unchanged"
        return text + (f", {len(self.failed)} could not be read" if self.failed else "")


class SearchModelDown(RuntimeError):
    """The search model could not be asked for the vectors of an article, so the article was not saved."""


def careful(embed):
    """The same function, with one kind of error for whatever the model or the service behind it raises."""

    def passages(texts):
        try:
            return embed(texts)
        except Exception as error:
            raise SearchModelDown(type(error).__name__) from error

    return passages


class Library:
    def __init__(self, store: Store, embedder: Embedder | None) -> None:
        self.store, self.embedder = store, embedder
        self._embed = careful(embedder.passages) if embedder else None

    def match_embedder(self) -> int:
        """Recompute every vector if the index was built with another model. Returns how many."""
        name = self.embedder.name if self.embedder else "none"
        if self.store.meta("embedder") == name:
            return 0
        count = self.store.embed_all(self._embed)
        self.store.set_meta("embedder", name)
        return count

    def import_folder(self, folder: Path) -> ImportReport:
        """Bring the index in line with a folder of articles. Only files that changed are read again.

        An article edited in the admin page keeps the edit until its file changes too. An article whose
        file cannot be read any more keeps its last good version, and the report says so.
        """
        report = ImportReport(embedded=self.match_embedder())
        known, retired = self.store.origins(), self.store.retired()
        from_files = [name for name, (digest, _) in known.items() if digest]
        files = sorted(p for p in folder.rglob("*") if p.suffix.lower() in FORMATS and p.is_file()) if folder.is_dir() else []
        if not files and from_files:
            # A folder that is not there, or empty, is far more often a mistake in a setting than a wish to delete everything.
            why = "has no articles in it" if folder.is_dir() else "does not exist"
            report.failed[str(folder)] = f"This folder {why}. The {len(from_files)} articles that came from files were kept"
            report.unchanged = len(from_files)
            return report
        seen: dict[str, Path] = {}
        for path in files:
            name = path.stem
            if name in seen:
                report.failed[str(path.relative_to(folder))] = f"There is already an article called {name}"
                continue
            seen[name] = path
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if name in known and known[name][0] == digest:
                report.unchanged += 1
                continue
            if retired.get(name) == digest:
                continue
            try:
                article = parse(name, data.decode("utf-8-sig"), FORMATS[path.suffix.lower()])
            except (ArticleError, UnicodeDecodeError) as error:
                report.failed[name] = str(error)
                continue
            self.store.save(article, digest, self._embed)
            (report.changed if name in known else report.added).append(name)
        for name, (digest, _) in known.items():
            if name not in seen and digest:  # an article written in the admin page has no file to miss
                self.store.remove(name)
                report.removed.append(name)
        return report

    def edit(self, article_id: str, source: str, format: str, expected: int | None = None) -> Article:
        """Save a new text for an article. Its old passages are gone from the index when this returns."""
        return self.store.save(parse(article_id, source, format), None, self._embed, expected)


def stamp(source: str, format: str, before: str | None) -> str:
    """The text with today as its date, if the text changed and the writer left the old date in place.

    Between two articles that disagree the newer one is believed, so a forgotten date would make a
    correction lose against the mistake it corrects.
    """
    today = datetime.now(UTC).date().isoformat()
    if format == "md":  # wherever parse() finds the date, this has to find it too
        line = re.search(r"^updated[ \t]*:[ \t]*(.*)$", source, re.M | re.I)
        place = (line.start(1), line.end(1)) if line else None
    else:
        line = re.search(r"<meta\b[^>]*\bname\s*=\s*[\"']?updated\b[^>]*>", source, re.I)
        value = re.search(r"\bcontent\s*=\s*[\"']?([^\"'\s>]*)", line[0], re.I) if line else None
        place = (line.start() + value.start(1), line.start() + value.end(1)) if line and value else None
    if before is None or source == before or not line or not place or line[0] not in before:
        return source
    return source[: place[0]] + today + source[place[1] :]
