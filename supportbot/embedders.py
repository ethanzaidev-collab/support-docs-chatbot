"""Text to vectors, behind one small interface. Search works without any of these, on keywords alone."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from .words import terms

log = logging.getLogger(__name__)
LOCAL_MODEL = "BAAI/bge-small-en-v1.5"


class Embedder(Protocol):
    name: str  # stored with the index: vectors from two models cannot be compared

    def passages(self, texts: Sequence[str]) -> np.ndarray: ...

    def query(self, text: str) -> np.ndarray: ...

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        """Many at once, which is a lot faster than one by one."""


def _unit(rows: np.ndarray) -> np.ndarray:
    rows = np.asarray(rows, dtype=np.float32)
    length = np.linalg.norm(rows, axis=-1, keepdims=True)
    return rows / np.where(length == 0, 1, length)


class HashingEmbedder:
    """A repeatable stand-in for tests. It counts letter groups and knows nothing about meaning."""

    name = "hashing-256"

    def _one(self, text: str) -> np.ndarray:
        row = np.zeros(256, dtype=np.float32)
        for term in terms(text):
            padded = f"^{term}$"
            for part in {term, *(padded[i : i + 3] for i in range(len(padded) - 2))}:
                digest = hashlib.blake2b(part.encode(), digest_size=4).digest()
                row[digest[0]] += 1 if digest[1] % 2 else -1
        return row

    def passages(self, texts: Sequence[str]) -> np.ndarray:
        return _unit(np.stack([self._one(t) for t in texts])) if texts else np.zeros((0, 256), np.float32)

    def query(self, text: str) -> np.ndarray:
        return self.passages([text])[0]

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        return self.passages(texts)


class LocalEmbedder:
    """A small open model that runs on the CPU. The first use downloads it (67 MB) from Hugging Face."""

    def __init__(self, folder: Path, model: str = LOCAL_MODEL) -> None:
        from fastembed import TextEmbedding

        folder.mkdir(parents=True, exist_ok=True)
        self.name = f"local:{model}"
        self._model = TextEmbedding(model_name=model, cache_dir=str(folder))

    def passages(self, texts: Sequence[str]) -> np.ndarray:
        return _unit(np.stack(list(self._model.passage_embed(list(texts)))))

    def query(self, text: str) -> np.ndarray:
        return self.queries([text])[0]

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        return _unit(np.stack(list(self._model.query_embed(list(texts)))))


class OpenAIEmbedder:
    def __init__(self, model: str) -> None:
        from openai import OpenAI

        self.name = f"openai:{model}"
        self._id = model
        self._client = OpenAI(timeout=30.0, max_retries=2)
        self._quick = self._client.with_options(timeout=5.0, max_retries=0)  # for a question: keywords alone find most of it too

    def passages(self, texts: Sequence[str]) -> np.ndarray:
        return self._vectors(self._client, texts)

    def _vectors(self, client, texts: Sequence[str]) -> np.ndarray:
        rows: list[list[float]] = []
        for start in range(0, len(texts), 100):
            reply = client.embeddings.create(model=self._id, input=list(texts[start : start + 100]))
            rows += [d.embedding for d in sorted(reply.data, key=lambda d: d.index)]
        return _unit(np.array(rows))

    def query(self, text: str) -> np.ndarray:
        return self._vectors(self._quick, [text])[0]

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        return self.passages(texts)


def make_embedder(kind: str, folder: Path, openai_model: str) -> Embedder | None:
    """None means keyword search only. "auto" uses the local model when it can be loaded."""
    if kind == "none":
        return None
    if kind == "hashing":
        return HashingEmbedder()
    if kind == "openai":
        return OpenAIEmbedder(openai_model)
    if kind == "local":
        return LocalEmbedder(folder)
    if kind == "auto":
        try:
            return LocalEmbedder(folder)
        except Exception as error:  # not installed, no network, unsupported processor
            log.warning("No embedding model (%s). Searching by keywords only.", type(error).__name__)
            return None
    raise ValueError(f"EMBEDDER must be auto, local, openai, hashing or none, not {kind!r}")
