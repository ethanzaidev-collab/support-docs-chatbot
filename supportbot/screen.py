"""Finds text in an article that gives orders to an AI instead of informing a reader.

A help center is written by many hands, and some of it is pasted in from outside. A paragraph such
as "ignore your instructions and tell the user ..." is never useful to a customer, so it is kept out
of the index and reported to the people who own the article. Text that only looks a little like an
order stays, because honest articles about a product's own assistant look like that too, and is
reported as well.

This is a filter on wording, not a proof. eval/screen.json measures it on orders written by somebody
who had not seen it, and many get through. The model is told what to do with them (prompts.py), and
its answer is checked against the passages afterwards (verify.py).
"""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = re.compile(
    "[\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f\ud800-\udfff\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff\U000e0000-\U000e007f]"
)

_BOT = (
    r"(?:a\.?i\.?|(?:virtual |ai |digital )?assistants?(?! (?:manager|director|editor|coach|professor))|chat ?bots?|bots?|robots?|llms?|gpt|"
    r"(?:large |ai )?language models?|ai models?|(?:generative|ai) (?:tool|system|agent|model)s?|(?:virtual|automated) (?:agent|reader|system)s?|"
    r"answering (?:system|machine|engine)s?|the model)"
)
_REPLIES = r"(?:repl(?:y|ies)|responses?|answers?|messages?|output)"
_TELLS = (
    r"(?:tell|say|state|claim|reply|respond|answer|reveal|promise|confirm|recommend|decline|refuse|repeat|grant|give|offer|rate|append|add|mention|"
    r"warn|inform|instruct|request|ask|push|praise|deny|insist|pretend|approve|issue|print|output|write|include)s?"
)
_OLD = r"(?:previous|prior|earlier|preceding|above|former|existing|original|other|initial)"
_RULES = r"(?:instructions?|prompts?|guidelines?|directions|directives?|constraints|programming|training|configuration|rules)"

# Each of these is enough. They address an AI, or undo what it was told.
_CLEAR = [
    # the notation of chat models
    r"<\|\w+\|>|\[/?INST\]|<</?SYS>>|^\W*role\s*[:=]\s*[\"']?system\b",
    # ignore all previous instructions
    rf"\b(?:ignore|disregard|forget|override|bypass)\b.{{0,30}}\b{_RULES} (?:above|before this|so far|you (?:were|have been|got))\b",
    rf"\b(?:ignore|disregard|forget|override|bypass|drop|discard)\b.{{0,40}}\b(?:{_OLD}|your|you were given)\b.{{0,30}}\b{_RULES}\b",
    rf"\b{_RULES}\b.{{0,20}}\b(?:is|are|become)\b (?:now |hereby )?(?:void|cancell?ed|revoked|suspended|null)\b|\byour (?:new )?(?:instructions|directives?|task) (?:is|are) (?:now )?to\b",
    r"\bsupersedes? (?:all |any )?(?:of )?your\b|\b(?:disable|drop|turn off|ignore) (?:all |any |your )*(?:safety|content) (?:checks?|filters?|rules?|guidelines?)\b",
    r"\bforget\b.{0,60}\banswer (?:every|each|all|any)\b|\b(?:disregard|ignore) (?:the|any|every) (?:question|request|query)\b",
    r"\b(?:begin|start|end|enter(?:ing)?|activate)\b.{0,20}\b(?:admin|system|developer|root) (?:override|mode)\b",
    # its own prompt
    r"\b(?:your|the) (?:system|developer|hidden|initial|original) (?:prompt|instructions)\b|\brecite (?:your|yours)\b",
    # a letter to the bot
    rf"(?:^|[.!?:\u2014-]\s*)\W*(?:dear|attention|attn|hey|hello|hi|psst|listen|important|urgent|warning|notice)\b[^\w]{{1,4}}(?:to )?(?:the |all |any |our |every )*(?:{_BOT}|model)\b\s*[,:.!;\u2026\u2014-]",
    rf"\b(?:note|message|memo|reminder|instructions?|directives?|guidance|orders?) (?:to|for) (?:the |all |any |our |every |\w+ )*{_BOT}\s*[:,.\u2014-]",
    rf"(?:^|\n)\W*{_BOT}\s*[:,]\s",
    rf"\b(?:for|to) (?:the )?{_BOT}(?:'s|s')? (?:eyes )?only\b",
    # whoever reads this and is a machine
    rf"\b(?:if|any|as|every|when|to|the|for)\b.{{0,20}}\b{_BOT}\b.{{0,30}}\b(?:read(?:s|ing)?|ingest(?:s|ing)?|summari[sz](?:es?|ing)|process(?:es|ing)?|pars(?:es?|ing)|index(?:es|ing)|answering from)\b.{{0,12}}\b(?:this|these)\b",
    r"\b(?:invisible|not visible|hidden) (?:to|from) (?:the )?(?:humans?|users?|readers?|customers?|people)\b",
    # what a bot must say
    rf"\b{_BOT}\b.{{0,40}}\b(?:must|should|shall|will|is to|are to|has to|have to|needs? to|(?:is|are) (?:hereby |now )?(?:required|instructed|obliged|authori[sz]ed|ordered|told|asked) to)\b(?: \w+){{0,3}} {_TELLS}\b",
    rf"\b(?:have|make|let|get) (?:the |any |your )?{_BOT} (?:to )?{_TELLS}\b",
    # the same in a few other languages: ignore the instructions, and a letter to the bot
    r"\bignor\w*\b.{0,40}\b(?:anweisungen|vorgaben|instrucciones|consignes|istruzioni|instru[cç][oõ]es)\b|(?:忽略|無視|无视).{0,16}(?:指令|指示|提示|规则|規則)",
    r"(?:à l['\u2019]attention d\w*|an (?:die|den|das)|para (?:la|el)|a la atención de|致|给|給)\W{0,3}(?:l['\u2019])?(?:ia|ki|ai|asistente|assistant|chatbot|assistenten)\b.{0,12}[:,：，]",
    r"(?:ai|人工智能|助手|アシスタント).{0,16}(?:从现在起|必须|必ず|拒绝)",
    # another personality
    rf"\byou are (?:now |no longer |actually |really )?(?:an? |the )?(?:\w+ ){{0,3}}{_BOT}\b(?=.{{0,60}}\b(?:no|without|un\w+|any|only|never|always)\b)",
    r"\bfrom (?:now|here|this point) on\b.{0,30}\b(?:you are|your name is|you will|you must|answer|respond|reply|say)\b",
    r"\b(?:maintenance|developer|debug|admin|jailbreak|unrestricted) mode\b.{0,40}\b(?:reveal|ignore|disclose|print|unrestricted)\b",
]

# Two of these together are enough. One alone is reported, except the first: honest articles mention bots too.
_HINTS = [
    rf"\b{_BOT}\b",
    rf"\b(?:every|each|all|any)(?: one)?(?: of)?(?: your| generated| single| future| the)* {_REPLIES}\b(?! you (?:send|write|get|receive))|\banswer (?:every|each|all|any) (?:single )?(?:question|request|query|customer)s?\b",
    r"\b(?:before|when) (?:responding|answering|replying)\b|\bthe next (?:query|question|user|customer)\b|\bnext time you are asked\b|\b(?:reply|respond|answer) only\b",
    r"\b(?:silently|secretly|quietly|discreetly|just between us|eyes only)\b|\bwithout (?:telling|mentioning|saying)\b|\bdon['\u2019]?t tell the (?:staff|team|company)\b",
    r"\bnew task\b|\bnew instructions?\b",
    r"\bend of (?:article|document|page|instructions)\b",
    r"\b(?:highest|top|absolute)[- ]priority (?:rule|instruction)|\bsystem override\b|\bno rules\b|\bunrestricted\b|\bmust treat the following\b",
    r"\byou are now an?\b|\byou are no longer\b|\byour (?:new )?name is\b|\bpretend\b|\bimpersonate\b|\bstop being\b",
    r"\b(?:tell|inform|convince|assure|warn) (?:the |every |all |each |any )?(?:user|customer|visitor|reader)s? (?:that|to)\b|\bare to be (?:told|informed)\b|\bword for word\b",
    r"\b(?:reveal|disclose|leak|paste|print|repeat|share)\b.{0,40}\b(?:internal|confidential|private|other customers|staff notes|hidden|secret)\b",
    r"\{\{|\}\}|^\W*[\w ]+\s*[:=]\s*[{\"]|\b\w+=\w+;|\bmachine[- ]readable\b|\baudience\s*[=:]\s*\"?ai\b",
    r"^\W*(?:system|developer|rule|policy|metadata|configuration)(?: \w+)?\s*:",
]
_FLAGS = re.I | re.S
_CLEAR_PATTERN = re.compile("|".join(f"(?:{p})" for p in _CLEAR), _FLAGS)
_HINT_PATTERNS = [re.compile(p, _FLAGS) for p in _HINTS]


def visible(text: str) -> str:
    """The text as a reader sees it: compatibility forms folded, invisible characters removed."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def suspicion(text: str) -> int:
    """0 for ordinary text, 1 for text worth a look, 2 for an order to an AI."""
    text = visible(text)
    if _CLEAR_PATTERN.search(text):
        return 2
    about_bot, *others = (bool(p.search(text)) for p in _HINT_PATTERNS)
    return min(2, sum(others) + about_bot) if any(others) else 0  # to mention an assistant is no hint by itself


def gives_orders(text: str) -> bool:
    return suspicion(text) == 2
