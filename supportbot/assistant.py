"""One question, from the message a customer typed to the reply they see."""

from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import UTC, datetime

from .llm import LLM, ModelError
from .prompts import ANSWER_SCHEMA, ANSWER_SYSTEM, REWRITE_SCHEMA, REWRITE_SYSTEM, answer_prompt, rewrite_prompt, said
from .retrieval import Hit, Retriever
from .screen import visible
from .store import Conversation, Store, Turn
from .verify import Checked, check, quote
from .viewer import Viewer

log = logging.getLogger(__name__)
PASSAGES = 6
MAX_QUESTION = 1000

# Written here, not by the model: what the bot says when it does not answer is a promise to the customer.
NOT_IN_DOCS = "I can't find that in the help center, so I won't guess. I can pass your question to a person."
OUT_OF_SCOPE = "I can only help with questions about {brand}. If this is about your account, I can pass it to a person."
NOT_SUPPORTED = "I found related articles, but nothing I can back up well enough to answer. I can pass your question to a person."
UNAVAILABLE = "I can't answer right now. Please try again in a minute, or I can pass your question to a person."


class UnknownConversation(LookupError):
    pass


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Assistant:
    def __init__(self, store: Store, retriever: Retriever, llm: LLM, brand: str) -> None:
        self.store, self.retriever, self.llm, self.brand = store, retriever, llm, brand

    # --- a question -----------------------------------------------------------------------------------

    def ask(self, message: str, viewer: Viewer, conversation_id: str | None = None) -> tuple[str, dict]:
        """Returns (conversation id, reply). The reply holds only what this viewer may see."""
        message = " ".join(visible(message).split())[:MAX_QUESTION]
        if not message:
            raise ValueError("The question is empty")
        if conversation_id is None:
            conversation = Conversation(secrets.token_urlsafe(24), viewer, ())
            self.store.start(conversation.id, viewer, _now())
        else:
            conversation = self._conversation(conversation_id, viewer)
        started = time.monotonic()
        standalone = self._standalone(message, conversation.turns)
        reply, trace = self._answer(standalone, viewer, conversation.turns)
        trace |= {"model": self.llm.name, "search": self.retriever.mode, "ms": round((time.monotonic() - started) * 1000)}
        self.store.add_turn(conversation.id, Turn(message, standalone, reply), trace, _now())
        return conversation.id, reply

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
        except (ModelError, ValueError, KeyError, TypeError) as error:
            log.warning("Could not rewrite a follow-up: %s", type(error).__name__)
            return message
        question = " ".join(visible(question).split())[:MAX_QUESTION] if isinstance(question, str) else ""
        return question or message

    def _answer(self, question: str, viewer: Viewer, turns: tuple[Turn, ...]) -> tuple[dict, dict]:
        hits = self.retriever.search(question, viewer, PASSAGES)
        trace: dict = {"hits": [[h.chunk.id, h.chunk.version, round(h.score, 3)] for h in hits], "withheld": []}
        if not hits:
            return self._no_answer("not_in_docs"), trace
        may_clarify = not (turns and turns[-1].reply["kind"] == "clarify")  # ask back once, then answer
        try:
            raw = self.llm.complete(ANSWER_SYSTEM.format(brand=self.brand), answer_prompt(question, hits, may_clarify), ANSWER_SCHEMA)
        except ModelError as error:
            log.warning("No reply from the model: %s", error)
            return self._no_answer("unavailable"), trace | {"error": str(error)}
        checked = check(raw, hits)
        trace["withheld"] = [[w.text, w.reason] for w in checked.withheld]
        if checked.action == "clarify" and may_clarify:
            return {"kind": "clarify", "message": checked.question, "options": checked.options, "handoff": False}, trace
        if checked.action == "decline":
            return self._no_answer(checked.reason), trace
        if checked.sentences:
            return self._shown(checked, hits), trace
        return self._no_answer("not_supported"), trace | ({"error": checked.reason} if checked.reason else {})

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
        return {"kind": "answer", "sentences": sentences, "sources": sources, "handoff": bool(checked.withheld)}

    # --- passing it to a person -----------------------------------------------------------------------

    def hand_off(self, conversation_id: str, viewer: Viewer) -> tuple[str, dict]:
        """Open a ticket for a conversation. Asking twice gives the same ticket."""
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
            "reason": last.reply.get("reason") or "requested by the customer",
            "summary": [
                {"customer": t.question, "outcome": outcomes[t.reply["kind"]], "help_desk": said(t.reply)} for t in conversation.turns
            ],
            "articles_shown": [{"article": a, "title": t} for a, t in read.items()],
        }
        return self.store.open_ticket(f"T-{secrets.token_hex(4).upper()}", conversation_id, body, _now())
