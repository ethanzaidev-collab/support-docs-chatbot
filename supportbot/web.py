"""The HTTP API, and the page inside the chat window."""

# No "from __future__ import annotations" here: FastAPI has to see the real types, and one is made inside a function.
import hmac
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .assistant import MAX_QUESTION, Assistant, UnknownConversation
from .documents import Article
from .settings import Settings
from .viewer import AGENT, CUSTOMER, Viewer

STATIC = Path(__file__).resolve().parent / "static"
FILES = {"widget.js": "text/javascript", "chat.js": "text/javascript", "chat.css": "text/css"}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a field such as "audience" is an error, not something to ignore quietly

    message: str = Field(min_length=1, max_length=MAX_QUESTION)
    conversation: str | None = Field(default=None, max_length=64)


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: str = Field(max_length=64)


def article_view(article: Article) -> dict:
    """An article as data. The page builds its own elements from this and never inserts it as HTML."""
    return {
        "id": article.id,
        "title": article.title,
        "updated": article.updated,
        "version": article.version,
        "internal": article.audience == "internal",
        "sections": [
            {"heading": s.heading, "anchor": s.anchor, "blocks": [{"kind": b.kind, "text": b.text, "cells": b.cells} for b in s.blocks]}
            for s in article.sections
        ],
    }


def create_app(assistant: Assistant, settings: Settings) -> FastAPI:
    app = FastAPI(title="Support docs chatbot", docs_url=None, redoc_url=None, openapi_url=None)
    ancestors = " ".join(["'self'", *settings.embed_origins])
    page_policy = (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'; img-src 'self'; "
        f"base-uri 'none'; form-action 'none'; frame-ancestors {ancestors}"
    )

    def viewer(authorization: Annotated[str | None, Header()] = None) -> Viewer:
        """No credential means a customer. A wrong one is refused: it must not look like a working customer session."""
        if authorization is None:
            return CUSTOMER
        scheme, _, token = authorization.partition(" ")
        if settings.agent_token and scheme.lower() == "bearer" and hmac.compare_digest(token.encode(), settings.agent_token.encode()):
            return AGENT
        raise HTTPException(401, "This access token is not valid.")

    As = Annotated[Viewer, Depends(viewer)]

    @app.middleware("http")
    async def headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/healthz")
    def health() -> dict:
        return {"ok": True}

    @app.get("/api/about")
    def about() -> dict:
        return {"brand": settings.brand, "offline": assistant.llm.name == "offline"}

    @app.post("/api/chat")
    def chat(body: ChatRequest, who: As) -> dict:
        try:
            conversation, reply = assistant.ask(body.message, who, body.conversation)
        except UnknownConversation:
            raise HTTPException(404, "This conversation has ended. Start a new one.") from None
        except ValueError:
            raise HTTPException(422, "Type a question first.") from None
        return {"conversation": conversation, "reply": reply}

    @app.get("/api/articles/{article_id}")
    def article(article_id: str, who: As) -> dict:
        found = assistant.store.article(article_id, who)
        if found is None:  # the same answer for "does not exist" and "not for you"
            raise HTTPException(404, "There is no such article.")
        return article_view(found)

    @app.post("/api/handoff")
    def handoff(body: HandoffRequest, who: As) -> dict:
        try:
            ticket, content = assistant.hand_off(body.conversation, who)
        except UnknownConversation:
            raise HTTPException(404, "This conversation has ended. Start a new one.") from None
        return {"ticket": ticket, "question": content["question"], "summary": content["summary"]}

    @app.get("/embed")
    def embed() -> Response:
        return FileResponse(STATIC / "chat.html", media_type="text/html", headers={"Content-Security-Policy": page_policy})

    @app.get("/{name}")
    def static(name: str) -> Response:
        if name not in FILES:
            raise HTTPException(404, "Not found.")
        return FileResponse(STATIC / name, media_type=FILES[name], headers={"Cache-Control": "no-cache"})

    return app
