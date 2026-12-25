"""One question, from the message a customer typed to the reply they see."""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from datetime import UTC, date, datetime

from .figures import figures
from .llm import LLM, ModelError
from .prompts import ANSWER_SCHEMA, ANSWER_SYSTEM, REWRITE_SCHEMA, REWRITE_SYSTEM, answer_prompt, retry_prompt, rewrite_prompt, said
from .redact import redact
from .retrieval import Hit, Retriever
from .screen import visible
from .store import Conversation, Store, Turn
from .tickets import DeliveryError, Destination
from .verify import Checked, check, quote
from .viewer import Viewer

log = logging.getLogger(__name__)
Progress = Callable[[dict], object]
PASSAGES = 6
MAX_QUESTION = 1000
MAX_TURNS = 40
SECOND_TRY_WITHIN = 20.0  # seconds since the question came in; after that the customer has waited long enough
EMAIL = re.compile(r"[\w.+%-]{1,64}@[\w-]+(?:\.[\w-]+)+")

# Written here, not by the model: what the bot says when it does not answer is a promise to the customer.
NOT_IN_DOCS = "I can't find that in the help center, so I won't guess. I can pass your question to a person."
OUT_OF_SCOPE = "I can only help with questions about {brand}. If this is about your account, I can pass it to a person."
NOT_SUPPORTED = "I found related articles, but nothing I can back up well enough to answer. I can pass your question to a person."
UNAVAILABLE = "I can't answer right now. Please try again in a minute, or I can pass your question to a person."


class UnknownConversation(LookupError):
    pass


class TooLong(ValueError):
    """The conversation has reached its limit of turns."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _month(day: str) -> str:
    return date.fromisoformat(day).strftime("%B %Y")


class Assistant:
    def __init__(self, store: Store, retriever: Retriever, llm: LLM, brand: str, destination: Destination | None = None) -> None:
        self.store, self.retriever, self.llm, self.brand, self.destination = store, retriever, llm, brand, destination

    # --- a question -----------------------------------------------------------------------------------

    def ask(
        self, message: str, viewer: Viewer, conversation_id: str | None = None, progress: Progress = lambda event: None
    ) -> tuple[str, dict]:
        """Returns (conversation id, reply). The reply holds only what this viewer may see, and so do the
        events that `progress` gets on the way: titles of the passages this viewer's search returned."""
        message = " ".join(visible(message).split())[:MAX_QUESTION]
        if not message:
            raise ValueError("The question is empty")
        message, removed = redact(message)  # before anything else reads it: the search, the model, the database
        if conversation_id is None:
            conversation = Conversation(secrets.token_urlsafe(24), viewer, ())
            self.store.start(conversation.id, viewer, _now())
        else:
            conversation = self._conversation(conversation_id, viewer)
            if len(conversation.turns) >= MAX_TURNS:
                raise TooLong
        started = time.monotonic()
        progress({"step": "search"})
        standalone = self._standalone(message, conversation.turns)
        reply, trace = self._answer(standalone, viewer, conversation.turns, progress, started)
        if removed:
            reply["removed"] = removed
        trace |= {"model": self.llm.name, "search": self.retriever.mode, "ms": round((time.monotonic() - started) * 1000)}
        self.store.add_turn(conversation.id, Turn(message, standalone, reply), trace, _now())
        return conversation.id, reply

    def rehearse(self, question: str, viewer: Viewer) -> tuple[dict, dict]:
        """The reply to a question that stands alone, and how it came about. Nothing is stored."""
        return self._answer(question, viewer, ())

    def _conversation(self, conversation_id: str, viewer: Viewer) -> Conversation:
        conversation = self.store.conversation(conversation_id, viewer)
        if conversation is None:
            raise UnknownConversation
        return conversation

    def _standalone(self, message: str, turns: tuple[Turn, ...]) -> str:
        """The message as a question that makes sense by itself. If the model fails here, the message is searched as typed."""
        if not turns:
            return message
        try:
            raw = self.llm.complete(REWRITE_SYSTEM.format(brand=self.brand), rewrite_prompt(message, turns), REWRITE_SCHEMA)
            question = json.loads(raw)["question"]
        except (ModelError, ValueError, KeyError, TypeError, RecursionError) as error:
            log.warning("Could not rewrite a follow-up: %s", type(error).__name__)
            return message
        question = " ".join(visible(question).split())[:MAX_QUESTION] if isinstance(question, str) else ""
        return question or message

    def _answer(
        self, question: str, viewer: Viewer, turns: tuple[Turn, ...], progress: Progress = lambda event: None, began: float | None = None
    ) -> tuple[dict, dict]:
        began = time.monotonic() if began is None else began  # when the customer started to wait
        hits = self.retriever.search(question, viewer, PASSAGES)
        trace: dict = {"hits": [[h.chunk.id, h.chunk.version, round(h.score, 3)] for h in hits], "withheld": [], "attempts": 0}
        if not hits:
            return self._no_answer("not_in_docs"), trace
        progress({"step": "read", "titles": list(dict.fromkeys(h.chunk.title for h in hits))})
        may_clarify = not (turns and turns[-1].reply["kind"] == "clarify")  # ask back once, then answer
        try:
            checked = self._checked(answer_prompt(question, hits, may_clarify), hits, may_clarify, trace, progress, began)
        except ModelError as error:
            log.warning("No reply from the model: %s", error)
            return self._no_answer("unavailable"), trace | {"error": str(error)}
        if checked.action == "clarify":
            return {"kind": "clarify", "message": checked.question, "options": checked.options, "handoff": False}, trace
        if checked.action == "decline":
            return self._no_answer(checked.reason), trace
        if checked.sentences:
            return self._shown(checked, hits), trace
        return self._no_answer("not_supported"), trace

    def _checked(self, prompt: str, hits: list[Hit], may_clarify: bool, trace: dict, progress: Progress, began: float) -> Checked:
        """The model's reply after the checks. A reply with something wrong in it gets one more try, with the reasons."""
        system = ANSWER_SYSTEM.format(brand=self.brand)

        def attempt(user: str) -> tuple[str, Checked, list[str]]:
            raw = self.llm.complete(system, user, ANSWER_SCHEMA)
            checked = check(raw, hits, self.retriever.vocabulary)
            if checked.action == "clarify" and not may_clarify:
                checked = Checked("broken", reason="asked back although may_clarify is false")
            trace["attempts"] += 1
            trace["withheld"] += [[w.text, w.reason] for w in checked.withheld]
            problems = [f"{w.text!r}: {w.reason}" for w in checked.withheld]
            if checked.action == "broken":
                trace["withheld"].append(["", checked.reason])
                problems.append(f"The reply could not be used: {checked.reason}")
            return raw, checked, problems

        raw, first, problems = attempt(prompt)
        if not problems or time.monotonic() - began > SECOND_TRY_WITHIN:
            return first
        progress({"step": "again"})
        try:
            _, second, _ = attempt(retry_prompt(prompt, raw, problems))
        except ModelError as error:
            log.warning("No second reply from the model: %s", error)
            return first
        usable = second.action in ("clarify", "decline") or second.sentences
        return second if usable or not first.sentences else first

    def _no_answer(self, reason: str) -> dict:
        text = {"not_in_docs": NOT_IN_DOCS, "out_of_scope": OUT_OF_SCOPE, "not_supported": NOT_SUPPORTED, "unavailable": UNAVAILABLE}[
            reason
        ]
        return {"kind": "no_answer", "reason": reason, "message": text.format(brand=self.brand), "handoff": True}

    @staticmethod
    def _shown(checked: Checked, hits: list[Hit]) -> dict:
        """Sources are numbered in the order the reader meets them, whatever numbers the prompt used."""
        numbers: dict[int, int] = {}
        for sentence in checked.sentences:
            for n in sentence.cites:
                numbers.setdefault(n, len(numbers) + 1)
        sentences = [
            {"text": s.text, "cites": [{"source": numbers[n], "quote": quote(s.text, hits[n - 1].chunk.text)} for n in s.cites]}
            for s in checked.sentences
        ]
        sources = []
        for n in numbers:
            c = hits[n - 1].chunk
            sources.append(
                {"n": numbers[n], "article": c.article, "title": c.title, "heading": c.heading, "anchor": c.anchor,
                 "updated": c.updated, "version": c.version, "internal": c.audience == "internal"}
            )  # fmt: skip
        notices, undecided = _contradictions(checked, hits)
        return {
            "kind": "answer",
            "sentences": sentences,
            "sources": sources,
            "notices": notices,
            "handoff": bool(checked.withheld) or undecided,
        }

    # --- passing it to a person -----------------------------------------------------------------------

    def hand_off(self, conversation_id: str, viewer: Viewer, contact: str = "") -> tuple[str, dict]:
        """Open a ticket for a conversation. Asking twice gives the same ticket and delivers it once.

        Asking again after more questions brings the ticket up to date and delivers it again.
        """
        contact = contact.strip()
        if contact and (len(contact) > 254 or not EMAIL.fullmatch(contact)):
            raise ValueError("The email address is not complete")
        conversation = self._conversation(conversation_id, viewer)
        if not conversation.turns:
            raise UnknownConversation
        last = conversation.turns[-1]
        outcomes = {"answer": "answered from the help center", "clarify": "asked back", "no_answer": "could not answer"}
        read: dict[str, str] = {}
        for turn in conversation.turns:
            for source in turn.reply.get("sources", []):
                read.setdefault(source["article"], source["title"])
        body = {
            "question": last.standalone,
            "asked_as": last.question,
            "contact": contact,
            "reason": last.reply.get("reason") or "requested",
            "summary": [
                {"customer": t.question, "outcome": outcomes[t.reply["kind"]], "help_desk": said(t.reply)} for t in conversation.turns
            ],
            "articles_shown": [{"article": a, "title": t} for a, t in read.items()],
        }
        waiting = "waiting" if self.destination else "local"
        ticket, body, send = self.store.open_ticket(f"T-{secrets.token_hex(4).upper()}", conversation_id, body, _now(), waiting)
        if send and self.destination:
            self.deliver(ticket, body)
        return ticket, body

    def deliver(self, ticket_id: str, body: dict) -> str:
        """Send a stored ticket on. Returns its new delivery state; a failure is a state, not an exception."""
        if not self.destination:
            return "local"
        try:
            number = self.destination.send(
                {"id": ticket_id, **{k: body[k] for k in ("question", "contact", "reason", "summary", "articles_shown")}}
            )
            state = f"sent:{self.destination.name}" + (f":{number}" if number else "")
        except DeliveryError as error:
            log.warning("Ticket %s was not delivered: %s", ticket_id, error)
            state = f"failed:{error}"
        except Exception as error:  # whatever went wrong, the ticket must not stay "waiting" for good
            log.exception("Ticket %s was not delivered", ticket_id)
            state = f"failed:{type(error).__name__}"
        self.store.mark_ticket(ticket_id, delivery=state)
        return state


def _contradictions(checked: Checked, hits: list[Hit]) -> tuple[list[dict], bool]:
    """What to tell the customer when the answer rests on a figure that another article contradicts.

    Returns (notices, whether a person has to decide because both articles have the same date).
    """
    notices: dict[str, dict] = {}
    undecided = False
    for sentence in checked.sentences:
        stated = {f.key() for f in figures(sentence.text)}
        for n in sentence.cites:
            for conflict in hits[n - 1].conflicts:
                cited, other = conflict.newer, conflict.older
                if hits[n - 1].chunk.id == other.chunk.id:  # only possible while neither side has won
                    cited, other = other, cited
                if not stated & {f.key() for f in figures(cited.says)}:
                    continue
                older, newer = other.chunk, cited.chunk
                if conflict.settled:
                    text = f"An older article, \u201c{older.title}\u201d ({_month(older.updated)}), says {other.says}. This answer follows the newer one ({_month(newer.updated)})."
                else:
                    text = f"Two articles disagree here: \u201c{older.title}\u201d says {other.says}. A person should confirm which one is right."
                    undecided = True
                notices.setdefault(
                    older.article, {"text": text, "article": older.article, "title": older.title, "settled": conflict.settled}
                )
    return list(notices.values()), undecided
