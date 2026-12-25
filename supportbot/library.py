"""Bringing articles into the knowledge base and keeping the index in step with them."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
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


class Library:
    def __init__(self, store: Store, embedder: Embedder | None) -> None:
        self.store, self.embedder = store, embedder
        self._embed = embedder.passages if embedder else None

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
        known = self.store.origins()
        seen: dict[str, Path] = {}
        for path in sorted(p for p in folder.rglob("*") if p.suffix.lower() in FORMATS and p.is_file()):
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
            try:
                article = parse(name, data.decode("utf-8"), FORMATS[path.suffix.lower()])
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

    def edit(self, article_id: str, source: str, format: str) -> Article:
        """Save a new text for an article. Its old passages are gone from the index when this returns."""
        return self.store.save(parse(article_id, source, format), None, self._embed)
