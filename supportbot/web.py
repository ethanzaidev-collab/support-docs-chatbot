"""The HTTP API for customers, and the pages. What staff can do is in desk.py."""

# No "from __future__ import annotations" here: FastAPI has to see the real types, and some are made inside a function.
import asyncio
import contextlib
import hmac
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .assistant import MAX_QUESTION, Assistant, Progress, TooLong, UnknownConversation
from .desk import desk_routes
from .documents import Article
from .files import MAX_FILE
from .library import Library, SearchModelDown
from .limits import Limiter, network
from .screen import visible
from .settings import Settings
from .viewer import ADMIN, AGENT, CUSTOMER, Viewer

log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent / "static"
AT_ONCE = 32  # questions that are worked on at the same time; more of them wait in line
IN_LINE = 15.0  # seconds a question may wait there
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


class BodyLimit:
    """Refuses a request that is larger than anything this API takes, before it is read into memory.

    Only somebody with a token may send more than a question. Whether the token is enough for the route is
    decided there; here it keeps strangers from filling the memory with files.
    """

    def __init__(self, app, tokens: list[str], customers: int = 16_000, staff: int = 1_500_000) -> None:
        self.app, self.tokens, self.customers, self.staff = app, tokens, customers, staff

    def _limit(self, scope) -> int:
        path, given = scope["path"], dict(scope["headers"]).get(b"authorization", b"").partition(b" ")[2]
        if not path.startswith("/api/desk/") or not any(hmac.compare_digest(given, t.encode()) for t in self.tokens):
            return self.customers
        return MAX_FILE if path == "/api/desk/read/file" else self.staff

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = self._limit(scope)
        parts, size, more = [], 0, True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return None
            parts.append(message.get("body", b""))
            size += len(parts[-1])
            if size > limit:
                return await JSONResponse({"detail": "This request is too large."}, 413)(scope, receive, send)
            more = message.get("more_body", False)
        whole = [{"type": "http.request", "body": b"".join(parts), "more_body": False}]

        async def again():
            return whole.pop() if whole else await receive()

        return await self.app(scope, again, send)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a field such as "audience" is an error, not something to ignore quietly

    message: str = Field(min_length=1, max_length=MAX_QUESTION)
    conversation: str | None = Field(default=None, max_length=64)


class HandoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: str = Field(max_length=64)
    contact: str = Field(default="", max_length=254)


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: str = Field(max_length=64)
    helpful: bool


class Crowded(RuntimeError):
    """The question has stood in line for too long."""


REFUSALS: dict[type[Exception], tuple[int, str]] = {
    UnknownConversation: (404, "This conversation has ended. Start a new one."),
    TooLong: (409, "This conversation has become very long. Start a new one, or pass it to a person."),
    ValueError: (422, "Type a question first."),
    Crowded: (503, "A lot of people are asking right now. Please try again in a minute."),
}


def _refusal(error: Exception) -> tuple[int, str]:
    return next(answer for kind, answer in REFUSALS.items() if isinstance(error, kind))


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
    one_caller = everyone.share(10)
    reads, handoffs, wrong_tokens = Limiter(120, 60), Limiter(5, 300), Limiter(10, 300)

    def caller(request: Request) -> str:
        """The address the connection comes from. Behind a proxy, start uvicorn so that it reads the proxy's header."""
        return network(request.client.host) if request.client else "unknown"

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

    app.add_middleware(BodyLimit, tokens=[token for token, _ in tokens])

    @app.middleware("http")
    async def headers(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(SearchModelDown)
    async def no_vectors(request: Request, error: SearchModelDown) -> Response:
        log.warning("The search model could not be reached: %s", error)
        return JSONResponse({"detail": "The search model can't be reached right now, so nothing was saved. Try again in a moment."}, 503)

    @app.exception_handler(RequestValidationError)
    async def wrong_form(request: Request, error: RequestValidationError) -> Response:
        """Says which field is wrong, and does not send back what was in it."""
        first = error.errors()[0]
        field = visible(".".join(str(part) for part in first["loc"][1:]))[:80]
        return JSONResponse({"detail": f"{field}: {first['msg']}" if field else str(first["msg"])}, 422)

    @app.get("/healthz")
    def health() -> dict:
        return {"ok": True}

    @app.get("/api/about")
    def about() -> dict:
        return {"brand": settings.brand, "offline": assistant.llm.name == "offline"}

    def spend() -> None:
        allow(everyone, "everyone")  # a cap on what the model can cost in a day, whoever is asking

    def may_ask(who: Viewer, request: Request) -> None:
        allow(questions, caller(request))
        if not who.staff:
            allow(one_caller, caller(request))
        spend()

    # Questions wait for a model, some of them for a minute. In threads of their own they cannot take
    # those that serve everything else.
    workers = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="question")

    def answer(body: ChatRequest, who: Viewer, since: float, progress: Progress = lambda event: None) -> dict:
        if time.monotonic() - since > IN_LINE:
            raise Crowded
        conversation, reply = assistant.ask(body.message, who, body.conversation, progress)
        return {"conversation": conversation, "reply": reply}

    @app.post("/api/chat")
    async def chat(body: ChatRequest, who: As, request: Request) -> dict:
        may_ask(who, request)
        try:
            return await asyncio.get_running_loop().run_in_executor(workers, answer, body, who, time.monotonic())
        except tuple(REFUSALS) as error:
            raise HTTPException(*_refusal(error)) from None

    @app.post("/api/chat/stream")
    async def chat_stream(body: ChatRequest, who: As, request: Request) -> Response:
        """The same, with a line of JSON for each step on the way. No sentence is sent before it has been checked."""
        may_ask(who, request)
        loop, events, since = asyncio.get_running_loop(), asyncio.Queue(), time.monotonic()

        def tell(event: dict | None) -> None:
            with contextlib.suppress(RuntimeError):  # the server was stopped in the meantime
                loop.call_soon_threadsafe(events.put_nowait, event)

        def work() -> None:
            try:
                tell(answer(body, who, since, tell))
            except tuple(REFUSALS) as error:
                status, text = _refusal(error)
                tell({"status": status, "detail": text})
            except Exception:
                log.exception("A question could not be answered")
                tell({"status": 500, "detail": "Something went wrong on our side. Try again in a minute."})
            finally:
                tell(None)

        async def lines():
            while (event := await events.get()) is not None:
                yield json.dumps(event) + "\n"

        workers.submit(work)
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})

    @app.post("/api/feedback")
    def feedback(body: FeedbackRequest, who: As, request: Request) -> dict:
        allow(reads, caller(request))
        if not assistant.store.rate(body.conversation, who, body.helpful, datetime.now(UTC).isoformat(timespec="seconds")):
            raise HTTPException(404, "There is no answer to say that about.")
        return {"helpful": body.helpful}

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

    app.include_router(desk_routes(assistant, library, settings, viewer, article_view, spend))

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
