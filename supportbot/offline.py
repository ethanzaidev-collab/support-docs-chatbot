"""A stand-in for the model, for trying the app without a key and for the tests.

It is not a model. It reads the same prompt a model would get and replies in the same format, by
picking sentences out of the passages that share the most words with the question. It cannot rephrase,
combine or reason. Everything around it (search, checks, access rules, tickets) is the real thing.
"""

from __future__ import annotations

import json
import re

from .prompts import ANSWER_MARK, REWRITE_MARK
from .words import terms

ENOUGH = 0.6  # share of the question's words the best passage must contain, else the stand-in declines
# When a follow-up names one of these, it replaces the others in the earlier question.
_ALTERNATIVES = [
    {"month", "annual", "year"},
    {"starter", "team", "busi"},
    {"staff", "manag", "owner"},
    {"io", "android"},
]
_FOLLOW_UP = re.compile(r"^(and|but|so|then|also|what about|how about|or|only|same)\b|\b(it|that|this|those|them|one|ones|there)\b", re.I)
_HOW_TO = re.compile(r"\s*(how (do|can|to)|where (do|can))\b", re.I)


class OfflineLLM:
    name = "offline"

    def complete(self, system: str, user: str, schema: dict) -> str:
        if system.startswith(REWRITE_MARK):
            return json.dumps({"question": self._rewrite(json.loads(user))})
        if system.startswith(ANSWER_MARK):
            return json.dumps(self._answer(user))
        raise ValueError("unknown prompt")

    @staticmethod
    def _rewrite(request: dict) -> str:
        message, history = request["newest_message"], request["conversation"]
        if not history or (len(terms(message)) > 3 and not _FOLLOW_UP.search(message)):
            return message
        if len(terms(message)) > 4:
            return message
        new = set(terms(message))
        dropped = set().union(*(group - new for group in _ALTERNATIVES if group & new))
        kept = [w for w in history[-1]["customer"].rstrip(" ?.!").split() if not set(terms(w)) & dropped]
        return f"{' '.join(kept)}: {message}"

    @staticmethod
    def _answer(user: str) -> dict:
        lines = user.splitlines()
        passages = [json.loads(line) for line in lines if line.startswith('{"n":')]
        request = json.loads(lines[-1])
        wanted = set(terms(request["question"]))
        reply = {"action": "decline", "sentences": [], "question": "", "options": [], "reason": "not_in_docs"}
        if not wanted or not passages:
            return reply

        def share(p: dict) -> float:
            return len(wanted & set(terms(f"{p['article']} {p['section']} {p['text']}"))) / len(wanted)

        shares = {p["n"]: share(p) for p in passages}
        best = max(shares.values())
        if best < ENOUGH:
            return reply
        tied = [p for p in passages if shares[p["n"]] == best]
        titles = list(dict.fromkeys(p["article"] for p in tied))
        if len(wanted) == 1 and len(titles) >= 3 and request["may_clarify"]:
            return {**reply, "action": "clarify", "question": "Which of these do you mean?", "options": titles[:4], "reason": ""}
        # Among equally good passages the search order decides, except that a newer article beats an old one.
        newest = max(p["updated"][:4] for p in tied)
        tied = [p for p in tied if p["updated"][:4] == newest]
        steps = [p for p in tied if re.search(r"^1\. ", p["text"], re.M)]
        passage = (steps if _HOW_TO.match(request["question"]) and steps else tied)[0]
        picked = _pick(passage["text"], wanted)
        return {**reply, "action": "answer", "reason": "", "sentences": [{"text": t, "cites": [passage["n"]]} for t in picked]}


def _pick(text: str, wanted: set[str]) -> list[str]:
    blocks = text.split("\n")
    steps = [re.sub(r"^\d+\. ", "", b) for b in blocks if re.match(r"\d+\. ", b)]
    if steps:
        return steps[:5]
    sentences = [s for b in blocks for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", b) if s]
    ranked = sorted(range(len(sentences)), key=lambda n: (-len(wanted & set(terms(sentences[n]))), n))
    return [sentences[n] for n in sorted(ranked[:3])]
