"""Shared setup. Tests use no API key, no download and no network. With SUPPORTBOT_TEST_PG_DSN set,
everything that touches the store runs a second time on PostgreSQL with pgvector."""

from __future__ import annotations

import os
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from supportbot.assistant import Assistant
from supportbot.embedders import HashingEmbedder
from supportbot.library import Library
from supportbot.offline import OfflineLLM
from supportbot.retrieval import Retriever
from supportbot.settings import ROOT, Settings
from supportbot.store import PostgresStore, SQLiteStore
from supportbot.vocabulary import Vocabulary

ARTICLES = ROOT / "content" / "help_center"
PG_DSN = os.environ.get("SUPPORTBOT_TEST_PG_DSN", "")
BACKENDS = ["sqlite", pytest.param("postgres", marks=pytest.mark.skipif(not PG_DSN, reason="SUPPORTBOT_TEST_PG_DSN is not set"))]
TOKEN = "test-token-that-is-long-enough"
ADMIN_TOKEN = "admin-token-that-is-long-enough"
VOCABULARY = Vocabulary.load(ROOT / "content" / "vocabulary.yml")


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LLM_PROVIDER", "DATABASE_URL", "AGENT_TOKEN", "ADMIN_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def open_backend(kind: str, folder: Path):
    if kind == "sqlite":
        return SQLiteStore(folder / "test.sqlite3")
    return PostgresStore(PG_DSN, schema=f"t_{uuid.uuid4().hex[:12]}")


def drop(store) -> None:
    if isinstance(store, PostgresStore):
        with store._transaction(write=True) as run:
            run(f"DROP SCHEMA {store.schema} CASCADE")
    store.close()


@pytest.fixture(params=BACKENDS)
def store(request, tmp_path):
    """An empty store."""
    made = open_backend(request.param, tmp_path)
    yield made
    drop(made)


@pytest.fixture(scope="session", params=BACKENDS)
def full_library(request, tmp_path_factory):
    """The whole sample help center, indexed once. Tests must not change it."""
    made = open_backend(request.param, tmp_path_factory.mktemp("full"))
    library = Library(made, HashingEmbedder())
    report = library.import_folder(ARTICLES)
    assert not report.failed
    yield library
    drop(made)


@pytest.fixture
def make_assistant():
    def make(library: Library, llm=None, embedder: object = "same", destination=None) -> Assistant:
        embedder = library.embedder if embedder == "same" else embedder
        retriever = Retriever(library.store, embedder, VOCABULARY)
        return Assistant(library.store, retriever, llm or OfflineLLM(VOCABULARY), "Rosterwren", destination)

    return make


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(
        Settings(),
        data_dir=tmp_path,
        embedder="none",
        llm_provider="offline",
        agent_token=TOKEN,
        admin_token=ADMIN_TOKEN,
        rate_limit="off",
        daily_limit="off",
    )


class ScriptedLLM:
    """Replies with what the test wrote, the last reply again and again, and keeps the prompts it was sent."""

    name = "scripted"

    def __init__(self, *replies) -> None:
        self.replies, self.prompts = list(replies), []

    def complete(self, system: str, user: str, schema: dict) -> str:
        self.prompts.append((system, user))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply
