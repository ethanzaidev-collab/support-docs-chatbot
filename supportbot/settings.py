"""Every setting, read from the environment once. See .env.example for what each one does."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .limits import Limiter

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
    vocabulary: Path = ROOT / "content" / "vocabulary.yml"
    agent_token: str = field(default="", repr=False)
    admin_token: str = field(default="", repr=False)
    rate_limit: str = "20/60"
    daily_limit: str = "2000/86400"
    keep_days: int = 90
    tickets: str = "none"
    ticket_webhook_url: str = field(default="", repr=False)
    ticket_webhook_secret: str = field(default="", repr=False)
    zendesk_subdomain: str = ""
    zendesk_token: str = field(default="", repr=False)
    read_private_sites: bool = False
    embed_origins: tuple[str, ...] = ("http://127.0.0.1:8211", "http://localhost:8211")
    host: str = "127.0.0.1"
    port: int = 8210
    demo_site_port: int = 8211

    def __post_init__(self) -> None:
        for name, token in (("AGENT_TOKEN", self.agent_token), ("ADMIN_TOKEN", self.admin_token)):
            if token and len(token) < 24:
                raise ValueError(f"{name} must have at least 24 characters")
        if self.agent_token and self.agent_token == self.admin_token:
            raise ValueError("AGENT_TOKEN and ADMIN_TOKEN must differ")
        if self.keep_days < 1:
            raise ValueError("KEEP_DAYS must be at least 1")
        Limiter.parse(self.rate_limit), Limiter.parse(self.daily_limit)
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
        vocabulary=Path(text("VOCABULARY", str(base.vocabulary))),
        agent_token=text("AGENT_TOKEN", ""),
        admin_token=text("ADMIN_TOKEN", ""),
        rate_limit=text("RATE_LIMIT", base.rate_limit),
        daily_limit=text("DAILY_LIMIT", base.daily_limit),
        keep_days=int(text("KEEP_DAYS", str(base.keep_days))),
        tickets=text("TICKETS", base.tickets).lower(),
        ticket_webhook_url=text("TICKET_WEBHOOK_URL", ""),
        ticket_webhook_secret=text("TICKET_WEBHOOK_SECRET", ""),
        zendesk_subdomain=text("ZENDESK_SUBDOMAIN", "").lower(),
        zendesk_token=text("ZENDESK_TOKEN", ""),
        read_private_sites=text("READ_PRIVATE_SITES", "off").lower() in ("on", "true", "yes", "1"),
        embed_origins=tuple(text("EMBED_ORIGINS", " ".join(base.embed_origins)).replace(",", " ").split()),
        host=text("HOST", base.host),
        port=int(text("PORT", str(base.port))),
        demo_site_port=int(text("DEMO_SITE_PORT", str(base.demo_site_port))),
    )
