"""What staff can do over HTTP. Agents see tickets; admins also see conversations and change articles.

Every route names the right it needs. The test suite walks over all routes and calls each one as every
kind of caller, so a new route without a right does not go unnoticed.
"""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .assistant import Assistant
from .conflicts import Conflict
from .documents import Article, ArticleError, parse
from .gaps import Asked, group
from .library import Library, stamp
from .settings import ROOT, Settings
from .store import Outdated
from .viewer import ADMIN, CUSTOMER, Viewer

log = logging.getLogger(__name__)
RESULTS = ROOT / "eval" / "results.json"
MAX_SOURCE = 200_000


class ArticleText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(max_length=MAX_SOURCE)
    format: Literal["md", "html"] = "md"
    version: int = Field(ge=0)  # the version the editor started from; 0 for a new article


class TicketChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "solved"]


class Dismissal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern="^[0-9a-f]{16}$")
    undo: bool = False


def _side(claim) -> dict:
    c = claim.chunk
    return {
        "article": c.article,
        "title": c.title,
        "heading": c.heading,
        "updated": c.updated,
        "internal": c.audience == "internal",
        "text": claim.text,
        "says": claim.says,
    }


def _pair(conflict: Conflict) -> dict:
    return {"key": conflict.key, "settled": conflict.settled, "newer": _side(conflict.newer), "older": _side(conflict.older)}


def desk_routes(assistant: Assistant, library: Library, settings: Settings, viewer: Callable, article_view: Callable) -> APIRouter:
    routes = APIRouter(prefix="/api/desk")
    store, retriever = assistant.store, assistant.retriever

    def staff(who: Annotated[Viewer, Depends(viewer)]) -> Viewer:
        if not who.staff:
            raise HTTPException(401, "Sign in with an access token.")
        return who

    def manager(who: Annotated[Viewer, Depends(staff)]) -> Viewer:
        if not who.manages:
            raise HTTPException(403, "Only an administrator can do this.")
        return who

    Staff, Manager = Annotated[Viewer, Depends(staff)], Annotated[Viewer, Depends(manager)]

    def saved(article: Article) -> dict:
        about = [_pair(c) for c in retriever.conflicts(ADMIN) if article.id in (c.newer.chunk.article, c.older.chunk.article)]
        return {"article": article_view(article), "flags": article.flags, "conflicts": about}

    def read(article_id: str, body: ArticleText) -> Article:
        try:
            return parse(article_id, body.source, body.format)
        except ArticleError as error:
            raise HTTPException(422, str(error)) from None

    # --- agents and administrators --------------------------------------------------------------------

    @routes.get("/me")
    def me(who: Staff) -> dict:
        return {
            "role": who.kind,
            "brand": settings.brand,
            "model": assistant.llm.name,
            "search": retriever.mode,
            "sends_to": settings.tickets,
        }

    @routes.get("/tickets")
    def tickets(who: Staff) -> list[dict]:
        return store.tickets(who)

    @routes.patch("/tickets/{ticket_id}")
    def change_ticket(ticket_id: str, body: TicketChange, who: Staff) -> dict:
        if not store.mark_ticket(ticket_id, status=body.status):
            raise HTTPException(404, "There is no such ticket.")
        return store.tickets(who, ticket_id)[0]

    @routes.post("/tickets/{ticket_id}/send")
    def send_ticket(ticket_id: str, who: Staff) -> dict:
        found = store.tickets(who, ticket_id)
        if not found:
            raise HTTPException(404, "There is no such ticket.")
        if found[0]["delivery"].startswith("sent"):
            raise HTTPException(409, "This ticket has already been delivered.")
        assistant.deliver(ticket_id, found[0])
        return store.tickets(who, ticket_id)[0]

    # --- administrators -------------------------------------------------------------------------------

    @routes.get("/conversations")
    def conversations(who: Manager, unanswered: bool = False) -> dict:
        return {"totals": store.totals(who), "conversations": store.list_conversations(who, unanswered)}

    @routes.get("/conversations/{ref}")
    def conversation(ref: str, who: Manager) -> list[dict]:
        turns = store.read_conversation(who, ref)
        if turns is None:
            raise HTTPException(404, "There is no such conversation.")
        return turns

    @routes.get("/gaps")
    def gaps(who: Manager) -> list[dict]:
        asked = [Asked(*row) for row in store.unanswered(who)]
        vectors = None
        if asked and library.embedder:
            vectors = np.stack([library.embedder.query(a.text) for a in asked])
        out = []
        for gap in group(asked, retriever.vocabulary, lambda w: retriever.weight(CUSTOMER, w), vectors):
            near = retriever.search(gap.topic, ADMIN, 1)
            closest = (
                {"article": near[0].chunk.article, "title": near[0].chunk.title, "internal": near[0].chunk.audience == "internal"}
                if near
                else None
            )
            out.append(
                {
                    "topic": gap.topic,
                    "questions": gap.questions[:8],
                    "times": gap.times,
                    "conversations": gap.conversations,
                    "last": gap.last,
                    "closest": closest,
                }
            )
        return out

    @routes.get("/conflicts")
    def conflicts(who: Manager) -> list[dict]:
        return [_pair(c) for c in retriever.conflicts(who)]

    @routes.post("/conflicts/dismiss")
    def dismiss(body: Dismissal, who: Manager) -> list[dict]:
        store.dismiss(body.key, body.undo, datetime.now(UTC).isoformat(timespec="seconds"))
        return [_pair(c) for c in retriever.conflicts(who)]

    @routes.get("/articles")
    def articles(who: Manager) -> list[dict]:
        return store.list_articles(who)

    @routes.get("/articles/{article_id}")
    def article(article_id: str, who: Manager) -> dict:
        found = store.article(article_id, who)
        if found is None:
            raise HTTPException(404, "There is no such article.")
        return {"id": found.id, "source": found.source, "format": found.format, "version": found.version, "flags": found.flags}

    @routes.post("/articles/{article_id}/preview")
    def preview(article_id: str, body: ArticleText, who: Manager) -> dict:
        shown = read(article_id, body)
        return {"article": article_view(shown), "flags": shown.flags}

    @routes.put("/articles/{article_id}")
    def save(article_id: str, body: ArticleText, who: Manager) -> dict:
        read(article_id, body)
        before = store.article(article_id, who)
        source = stamp(body.source, body.format, before.source if before else None)
        try:
            return saved(library.edit(article_id, source, body.format, body.version))
        except Outdated:
            raise HTTPException(409, "Someone else changed this article in the meantime. Open it again to see their version.") from None

    @routes.delete("/articles/{article_id}")
    def retire(article_id: str, who: Manager) -> dict:
        if not store.remove(article_id, retire=True):
            raise HTTPException(404, "There is no such article.")
        return {"retired": article_id}

    @routes.post("/import")
    def reimport(who: Manager) -> dict:
        report = library.import_folder(settings.articles_dir)
        return {"summary": report.summary(), "failed": report.failed}

    @routes.get("/quality")
    def quality(who: Manager) -> dict:
        """The measured results, as the evaluation scripts wrote them. None until they have been run."""
        try:
            return {"results": json.loads(RESULTS.read_text(encoding="utf-8"))}
        except FileNotFoundError:
            return {"results": None}

    return routes
