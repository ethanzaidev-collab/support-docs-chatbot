"""Every setting, read from the environment once. See .env.example for what each one does."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_ORIGIN = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?")


@dataclass(frozen=True)
class Settings:
    brand: str = "Rosterwren"
    articles_dir: Path = ROOT / "content" / "help_center"
    data_dir: Path = ROOT / "data"
    models_dir: Path = ROOT / ".models"
    database_url: str = ""
    llm_provider: str = ""
    anthropic_model: str = "claude-sonnet-5-6"
    openai_model: str = ""
    embedder: str = "auto"
    openai_embedding_model: str = "text-embedding-3-small"
    agent_token: str = field(default="", repr=False)
    embed_origins: tuple[str, ...] = ("http://127.0.0.1:8211", "http://localhost:8211")
    host: str = "127.0.0.1"
    port: int = 8210
    demo_site_port: int = 8211

    def __post_init__(self) -> None:
        if self.agent_token and len(self.agent_token) < 24:
            raise ValueError("AGENT_TOKEN must have at least 24 characters")
        for origin in self.embed_origins:
            if not _ORIGIN.fullmatch(origin):
                raise ValueError(f"EMBED_ORIGINS holds origins such as https://www.shop.example, not {origin!r}")


def from_env() -> Settings:
    env, base = os.environ, Settings()

    def text(name: str, default: str) -> str:
        return env.get(name, "").strip() or default

    return Settings(
        brand=text("BRAND", base.brand),
        articles_dir=Path(text("ARTICLES_DIR", str(base.articles_dir))),
        data_dir=Path(text("DATA_DIR", str(base.data_dir))),
        models_dir=Path(text("MODELS_DIR", str(base.models_dir))),
        database_url=text("DATABASE_URL", ""),
        llm_provider=text("LLM_PROVIDER", "").lower(),
        anthropic_model=text("ANTHROPIC_MODEL", base.anthropic_model),
        openai_model=text("OPENAI_MODEL", ""),
        embedder=text("EMBEDDER", base.embedder).lower(),
        openai_embedding_model=text("OPENAI_EMBEDDING_MODEL", base.openai_embedding_model),
        agent_token=text("AGENT_TOKEN", ""),
        embed_origins=tuple(text("EMBED_ORIGINS", " ".join(base.embed_origins)).replace(",", " ").split()),
        host=text("HOST", base.host),
        port=int(text("PORT", str(base.port))),
        demo_site_port=int(text("DEMO_SITE_PORT", str(base.demo_site_port))),
    )
