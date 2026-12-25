"""A stand-in for the model, for trying the app without a key and for the tests.

It is not a model. It reads the same prompt a model would get and replies in the same format, by
picking sentences out of the passages that share the most words with the question. It cannot rephrase,
combine or reason. Everything around it (search, checks, access rules, tickets) is the real thing.
"""

from __future__ import annotations

import json
import re

from .conflicts import statements
from .prompts import ANSWER_MARK, REWRITE_MARK
from .vocabulary import Vocabulary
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

    def __init__(self, vocabulary: Vocabulary | None = None) -> None:
        self._vocabulary = vocabulary or Vocabulary()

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

    def _answer(self, user: str) -> dict:
        meaning = self._vocabulary.meaning
        lines = user.splitlines()
        passages = [json.loads(line) for line in lines if line.startswith('{"n":')]
        request = next(json.loads(line) for line in lines if line.startswith('{"question":'))
        wanted = meaning(request["question"])
        reply = {"action": "decline", "sentences": [], "question": "", "options": [], "reason": "not_in_docs"}
        if not wanted or not passages:
            return reply

        def share(p: dict) -> float:
            return len(wanted & meaning(f"{p['article']} {p['section']} {p['text']}")) / len(wanted)

        shares = {p["n"]: share(p) for p in passages}
        best = max(shares.values())
        if best < ENOUGH:
            return reply
        tied = [p for p in passages if shares[p["n"]] == best]
        titles = list(dict.fromkeys(p["article"] for p in tied))
        if len(wanted) == 1 and len(titles) >= 2 and request["may_clarify"]:
            return {**reply, "action": "clarify", "question": "Which of these do you mean?", "options": titles[:4], "reason": ""}
        # Among equally good passages the search order decides, except that a newer article beats an old one.
        newest = max(p["updated"][:4] for p in tied)
        tied = [p for p in tied if p["updated"][:4] == newest]
        steps = [p for p in tied if re.search(r"^1\. ", p["text"], re.M)]
        passage = (steps if _HOW_TO.match(request["question"]) and steps else tied)[0]
        in_order = [m for t in terms(request["question"]) for m in meaning(t)]
        picked = _pick(passage["text"], in_order, meaning)
        return {**reply, "action": "answer", "reason": "", "sentences": [{"text": t, "cites": [passage["n"]]} for t in picked]}


def _pick(text: str, in_order: list[str], meaning) -> list[str]:
    blocks = text.split("\n")
    steps = [re.sub(r"^\d+\. ", "", b) for b in blocks if re.match(r"\d+\. ", b)]
    if steps:
        return steps[:5]
    sentences = statements(text)
    means = [meaning(s) for s in sentences]
    subject = next((w for w in in_order if any(w in m for m in means)), "")  # "How many texts does the Team ...": texts
    shares = [len(set(in_order) & m) + 0.5 * (subject in m) for m in means]
    if any(": " in s for s in sentences):  # a table: the one cell that fits, not its neighbours
        return [sentences[shares.index(max(shares))]]
    ranked = sorted(range(len(sentences)), key=lambda n: (-shares[n], n))
    return [sentences[n] for n in sorted(ranked[:3])]
