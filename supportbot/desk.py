"""What staff can do over HTTP. Agents see tickets; admins also see conversations and change articles.

Every route names the right it needs. The test suite walks over all routes and calls each one as every
kind of caller, so a new route without a right does not go unnoticed.
"""

import json
import logging
import re
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from functools import partial
from itertools import zip_longest
from typing import Annotated, Literal
from urllib.parse import urlsplit

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from .assistant import Assistant
from .conflicts import Conflict
from .crawl import fetch, name_for, visit
from .documents import Article, ArticleError, Chunk, as_markdown, parse
from .drafts import DraftStore, Trials, worth_checking
from .figures import figures
from .files import Found, read_file
from .gaps import Asked, group
from .library import Library, stamp
from .redact import redact
from .retrieval import Retriever
from .screen import visible
from .settings import ROOT, Settings
from .store import Outdated
from .viewer import ADMIN, CUSTOMER, Viewer

log = logging.getLogger(__name__)
RESULTS = ROOT / "eval" / "results.json"
MAX_SOURCE = 200_000
CHANGED_MEANWHILE = "Someone else changed this article in the meantime. Open it again to see their version."
NAME_TAKEN = "There is already an article with this short name. Choose another one, or open that article to change it."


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


class Address(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=4, max_length=2000)


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str | None = Field(default=None, max_length=MAX_SOURCE)  # None: what if the article were retired?
    format: Literal["md", "html"] = "md"
    version: int = Field(ge=0)


class NewCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=1000)
    viewer: Literal["customer", "agent"] = "customer"
    expect: Literal["answer", "clarify", "no_answer"] = "answer"
    article: str = Field(default="", pattern="^[a-z0-9-]{0,100}$")
    says: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default=[], max_length=5)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def differences(before: str, after: str) -> list[dict]:
    """The lines that differ, each as pieces of text with a mark on what changed: {"old": [[text, changed]], "new": ...}."""

    def pieces(old: str, new: str) -> tuple[list, list]:
        a, b = re.findall(r"\w+|\W", old), re.findall(r"\w+|\W", new)
        left, right = [], []
        for op, i, j, m, n in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if i < j:
                left.append(["".join(a[i:j]), op != "equal"])
            if m < n:
                right.append(["".join(b[m:n]), op != "equal"])
        return left, right

    a, b, out = before.splitlines(), after.splitlines(), []
    for op, i, j, m, n in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        for old, new in zip_longest(a[i:j], b[m:n]):
            if old is None or new is None:
                out.append({"old": [[old, True]] if old else [], "new": [[new, True]] if new else []})
            else:
                left, right = pieces(old[:2000], new[:2000])
                out.append({"old": left, "new": right})
    return [row for row in out if row["old"] or row["new"]][:200]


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


def _why(turn: dict, known: dict[str, Chunk]) -> dict:
    """How an answer came about: what the search handed to the model, and what the check found in each sentence."""
    reply, trace = turn["reply"], turn["trace"]
    used = {(s["article"], s["anchor"]) for s in reply.get("sources", [])}
    passages = []
    for chunk_id, version, score in trace.get("hits", []):
        article, _, anchor = chunk_id.partition("#")
        chunk = known.get(chunk_id)
        passages.append(
            {"article": article, "title": chunk.title if chunk else article, "heading": chunk.heading if chunk else "", "score": score,
             "internal": bool(chunk) and chunk.audience == "internal", "used": (article, anchor.partition("~")[0]) in used,
             "state": "gone" if chunk is None else "changed" if chunk.version != version else ""}
        )  # fmt: skip
    return {
        "passages": passages,
        "sentences": [
            {"text": s["text"], "sources": [c["source"] for c in s["cites"]], "figures": [f.shown.strip() for f in figures(s["text"])]}
            for s in reply.get("sentences", [])
        ],
        "suggested": worth_checking(reply),
    }


def _pair(conflict: Conflict) -> dict:
    return {"key": conflict.key, "settled": conflict.settled, "newer": _side(conflict.newer), "older": _side(conflict.older)}


def desk_routes(
    assistant: Assistant, library: Library, settings: Settings, viewer: Callable, article_view: Callable, spend: Callable[[], None]
) -> APIRouter:
    routes = APIRouter(prefix="/api/desk")
    store, retriever, trials = assistant.store, assistant.retriever, Trials(assistant, library.embedder)

    def staff(who: Annotated[Viewer, Depends(viewer)]) -> Viewer:
        if not who.staff:
            raise HTTPException(401, "Sign in with an access token.")
        return who

    def manager(who: Annotated[Viewer, Depends(staff)]) -> Viewer:
        if not who.manages:
            raise HTTPException(403, "Only an administrator can do this.")
        return who

    reading = threading.Lock()
    known_vectors: dict[str, np.ndarray] = {}  # of the open questions, which are looked at again each time a page needs their number

    def vectors_of(texts: list[str]) -> np.ndarray | None:
        nonlocal known_vectors
        if not texts or not library.embedder:
            return None
        known = known_vectors
        new = [t for t in dict.fromkeys(texts) if t not in known]
        try:
            known = {t: known[t] for t in texts if t in known} | dict(zip(new, library.embedder.queries(new) if new else [], strict=True))
        except Exception as error:  # the questions are then grouped by their words
            log.warning("No vectors for the open questions: %s", type(error).__name__)
            return None
        known_vectors = known
        return np.stack([known[t] for t in texts])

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
        now = datetime.now(UTC)
        if not store.claim_ticket(
            ticket_id, now.isoformat(timespec="seconds"), (now - timedelta(seconds=60)).isoformat(timespec="seconds")
        ):
            raise HTTPException(409, "Somebody else is sending this ticket right now.")
        assistant.deliver(ticket_id, found[0])
        return store.tickets(who, ticket_id)[0]

    # --- administrators -------------------------------------------------------------------------------

    @routes.get("/conversations")
    def conversations(who: Manager, unanswered: bool = False) -> dict:
        return {"totals": store.totals(who), "endings": store.endings(who), "conversations": store.list_conversations(who, unanswered)}

    @routes.get("/conversations/{ref}")
    def conversation(ref: str, who: Manager) -> list[dict]:
        turns = store.read_conversation(who, ref)
        if turns is None:
            raise HTTPException(404, "There is no such conversation.")
        known = {c.id: c for c in store.chunks(who)}
        return [{**turn, "why": _why(turn, known)} for turn in turns]

    @routes.get("/gaps")
    def gaps(who: Manager) -> list[dict]:
        asked = [Asked(*row) for row in store.unanswered(who)]
        out = []
        for gap in group(asked, retriever.vocabulary, retriever.weights(CUSTOMER), vectors_of([a.text for a in asked])):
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
        store.dismiss(body.key, body.undo, _now())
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

    @routes.post("/articles/{article_id}/trial")
    def trial(article_id: str, body: Trial, who: Manager) -> dict:
        """What this text would change, before anybody sees it. Nothing is saved."""
        before = store.article(article_id, who)
        if body.version != (before.version if before else 0) or (body.source is None and before is None):
            raise HTTPException(409, NAME_TAKEN if before and not body.version else CHANGED_MEANWHILE)
        article = None
        if body.source is not None:
            source = stamp(body.source, body.format, before.source if before else None)
            article = read(article_id, ArticleText(source=source, format=body.format, version=body.version))
        found = trials.compare(article_id, article, spend)
        now = {c.key: c for c in retriever.conflicts(ADMIN)}
        then = {c.key: c for c in Retriever(DraftStore(store, article_id, article, None), None, retriever.vocabulary).conflicts(ADMIN)}
        return {
            **found,
            "flags": article.flags if article else (),
            "lines": differences(before.source if before else "", body.source) if body.source is not None else [],
            "conflicts": [_pair(c) for k, c in then.items() if k not in now],
            "settled": [_pair(c) for k, c in now.items() if k not in then],
        }

    @routes.get("/articles/{article_id}/versions")
    def versions(article_id: str, who: Manager) -> list[dict]:
        return [{k: v for k, v in row.items() if k != "source"} for row in store.versions(article_id, who)]

    @routes.get("/articles/{article_id}/versions/{version}")
    def one_version(article_id: str, version: int, who: Manager) -> dict:
        for row in store.versions(article_id, who):
            if row["version"] == version:
                return row
        raise HTTPException(404, "This version is not kept any more.")

    @routes.get("/checks")
    def checks(who: Manager) -> list[dict]:
        return store.checks(who)

    @routes.post("/checks")
    def add_check(body: NewCheck, who: Manager) -> list[dict]:
        made = datetime.now(UTC).isoformat(timespec="microseconds")  # the list is in this order, also for two in one second
        question, _ = redact(" ".join(visible(body.question).split()))  # as it is for a customer's question
        store.add_check({"id": f"c-{secrets.token_hex(4)}", **body.model_dump(), "question": question}, made)
        return store.checks(who)

    @routes.delete("/checks/{check_id}")
    def remove_check(check_id: str, who: Manager) -> list[dict]:
        if not store.remove_check(check_id):
            raise HTTPException(404, "There is no such test.")
        return store.checks(who)

    @routes.post("/checks/{check_id}/run")
    def run_check(check_id: str, who: Manager) -> dict:
        """One at a time, so that a page can show how far it has come."""
        check = next((c for c in store.checks(who) if c["id"] == check_id), None)
        if check is None:
            raise HTTPException(404, "There is no such test.")
        spend()
        reply, problems = trials.check(check)
        ran = _now()
        store.mark_check(check_id, problems, ran)
        return {**check, "ran": ran, "problems": problems, "reply": reply}

    @routes.put("/articles/{article_id}")
    def save(article_id: str, body: ArticleText, who: Manager) -> dict:
        read(article_id, body)
        before = store.article(article_id, who)
        source = stamp(body.source, body.format, before.source if before else None)
        try:
            return saved(library.edit(article_id, source, body.format, body.version))
        except Outdated:
            raise HTTPException(409, NAME_TAKEN if before and not body.version else CHANGED_MEANWHILE) from None

    @routes.delete("/articles/{article_id}")
    def retire(article_id: str, who: Manager) -> dict:
        if not store.remove(article_id, retire=True):
            raise HTTPException(404, "There is no such article.")
        return {"retired": article_id}

    def candidate(name: str, found: Found, updated: str, audience: str, category: str, place: str) -> dict:
        """What was read from a page or a file, as an article that somebody can look at before it goes in."""
        day = updated or _now()[:10]
        source = as_markdown(found.title, found.sections, category=category, audience=audience, updated=day)
        if len(source) > MAX_SOURCE:
            raise ArticleError(f"{place}: this is too long for one article. Split it by subject")
        shown, before = parse(name, source, "md"), store.article(name, ADMIN)
        same = before is not None and (before.title, before.sections) == (shown.title, shown.sections)
        return {
            "id": name, "title": shown.title, "place": place, "source": source, "version": before.version if before else 0,
            "state": "same" if same else "changed" if before else "new", "updated": day, "audience": audience,
            "words": sum(len((b.text or " ".join(b.cells)).split()) for s in shown.sections for b in s.blocks),
            "sections": len(shown.sections), "flags": [*found.flags, *shown.flags],
        }  # fmt: skip

    @routes.post("/read/site")
    def read_site(body: Address, who: Manager) -> dict:
        """Read the help pages of a website. Nothing is saved: the page shows what was found, and a person chooses."""
        if not reading.acquire(blocking=False):
            raise HTTPException(409, "A website is being read already. Wait until that is done.")
        address = body.url.strip()
        try:
            seen = visit(address, partial(fetch, private=settings.read_private_sites))
        except ArticleError as error:
            raise HTTPException(422, str(error)) from None
        finally:
            reading.release()
        out, start = [], address if "://" in address else f"https://{address}"
        for url, found, day in seen.pages:
            folder = urlsplit(url).path.strip("/").split("/")[-2:-1]
            category = re.sub(r"[^a-z0-9]+", "-", (folder or ["general"])[0].lower()).strip("-") or "general"
            name, taken, n = name_for(url, start), {c["id"] for c in out}, 2
            while name in taken:  # two addresses that differ only in their case or ending
                name, n = f"{name_for(url, start)[:96]}-{n}", n + 1
            try:
                out.append(candidate(name, found, day, "public", category, url))
            except ArticleError as error:
                seen.skipped[url] = str(error)
        return {"articles": out, "skipped": seen.skipped, "stopped": seen.stopped}

    @routes.post("/read/file")
    async def read_one_file(request: Request, who: Manager, name: str = Query(min_length=1, max_length=200)) -> dict:
        """One file as the body of the request. Files are taken for internal until somebody says otherwise."""
        data = await request.body()
        try:
            found = await run_in_threadpool(read_file, name, data)
            slug = re.sub(r"[^a-z0-9]+", "-", name.rpartition(".")[0].lower()).strip("-")[:100].strip("-") or "file"
            return await run_in_threadpool(candidate, slug, found, "", "internal", "general", name)
        except ArticleError as error:
            raise HTTPException(422, str(error)) from None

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
