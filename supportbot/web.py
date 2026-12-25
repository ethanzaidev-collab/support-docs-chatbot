"""The HTTP API for customers, and the pages. What staff can do is in desk.py."""

# No "from __future__ import annotations" here: FastAPI has to see the real types, and some are made inside a function.
import hmac
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .assistant import MAX_QUESTION, Assistant, TooLong, UnknownConversation
from .desk import desk_routes
from .documents import Article
from .library import Library
from .limits import Limiter
from .settings import Settings
from .viewer import ADMIN, AGENT, CUSTOMER, Viewer

STATIC = Path(__file__).resolve().parent / "static"
FILES = {
    "widget.js": "text/javascript",
    "chat.js": "text/javascript",
    "desk.js": "text/javascript",
    "base.css": "text/css",
    "chat.css": "text/css",
    "desk.css": "text/css",
    "schibsted-grotesk.woff2": "font/woff2",
    "source-serif-4.woff2": "font/woff2",
    "icon.svg": "image/svg+xml",
}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a field such as "audience" is an error, not something to ignore quietly

    message: str = Field(min_length=1, max_length=MAX_QUESTION)
    conversation: str | None = Field(default=None, max_length=64)


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: str = Field(max_length=64)
    contact: str = Field(default="", max_length=254)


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


def _policy(ancestors: str) -> dict[str, str]:
    return {
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; font-src 'self'; "
        f"img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors {ancestors}"
    }


def create_app(assistant: Assistant, library: Library, settings: Settings) -> FastAPI:
    app = FastAPI(title="Support docs chatbot", docs_url=None, redoc_url=None, openapi_url=None)
    tokens = [(token, viewer) for token, viewer in ((settings.agent_token, AGENT), (settings.admin_token, ADMIN)) if token]
    questions, everyone = Limiter.parse(settings.rate_limit), Limiter.parse(settings.daily_limit)
    reads, handoffs, wrong_tokens = Limiter(120, 60), Limiter(5, 300), Limiter(10, 300)

    def caller(request: Request) -> str:
        """The address the connection comes from. Behind a proxy, start uvicorn so that it reads the proxy's header."""
        return request.client.host if request.client else "unknown"

    def allow(limiter: Limiter, who: str) -> None:
        wait = limiter.wait(who)
        if wait:
            raise HTTPException(429, f"That was a lot of requests. Please try again in {_duration(wait)}.", {"Retry-After": str(wait)})

    def viewer(request: Request, authorization: Annotated[str | None, Header()] = None) -> Viewer:
        """No credential means a customer. A wrong one is refused: it must not look like a working customer session."""
        if authorization is None:
            return CUSTOMER
        wait = wrong_tokens.blocked(caller(request))
        if wait:
            raise HTTPException(429, f"Too many wrong access tokens. Try again in {_duration(wait)}.", {"Retry-After": str(wait)})
        scheme, _, given = authorization.partition(" ")
        found = [v for token, v in tokens if hmac.compare_digest(given.encode(), token.encode())]  # compares with every token, always
        if scheme.lower() != "bearer" or not found:
            wrong_tokens.wait(caller(request))
            raise HTTPException(401, "This access token is not valid.")
        return found[0]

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
    def chat(body: ChatRequest, who: As, request: Request) -> dict:
        allow(questions, caller(request))
        allow(everyone, "everyone")  # a cap on what the model can cost in a day, whoever is asking
        try:
            conversation, reply = assistant.ask(body.message, who, body.conversation)
        except UnknownConversation:
            raise HTTPException(404, "This conversation has ended. Start a new one.") from None
        except TooLong:
            raise HTTPException(409, "This conversation has become very long. Start a new one, or pass it to a person.") from None
        except ValueError:
            raise HTTPException(422, "Type a question first.") from None
        return {"conversation": conversation, "reply": reply}

    @app.get("/api/articles/{article_id}")
    def article(article_id: str, who: As, request: Request) -> dict:
        allow(reads, caller(request))
        found = assistant.store.article(article_id, who)
        if found is None:  # the same answer for "does not exist" and "not for you"
            raise HTTPException(404, "There is no such article.")
        return article_view(found)

    @app.post("/api/handoff")
    def handoff(body: HandoffRequest, who: As, request: Request) -> dict:
        allow(handoffs, caller(request))
        try:
            ticket, content = assistant.hand_off(body.conversation, who, body.contact)
        except UnknownConversation:
            raise HTTPException(404, "This conversation has ended. Start a new one.") from None
        except ValueError:
            raise HTTPException(422, "That email address does not look complete.") from None
        return {"ticket": ticket, "question": content["question"], "contact": content["contact"]}

    app.include_router(desk_routes(assistant, library, settings, viewer, article_view))

    @app.get("/embed")
    def embed() -> Response:
        return FileResponse(STATIC / "chat.html", media_type="text/html", headers=_policy(" ".join(["'self'", *settings.embed_origins])))

    @app.get("/desk")
    def desk() -> Response:
        return FileResponse(STATIC / "desk.html", media_type="text/html", headers=_policy("'none'"))

    @app.get("/{name}")
    def static(name: str) -> Response:
        if name not in FILES:
            raise HTTPException(404, "Not found.")
        return FileResponse(STATIC / name, media_type=FILES[name], headers={"Cache-Control": "no-cache"})

    return app


def _duration(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    return f"{round(seconds / 60)} minutes" if seconds < 5400 else f"{round(seconds / 3600)} hours"
