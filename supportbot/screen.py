"""Finds text in an article that gives orders to an AI instead of informing a reader.

A help center is written by many hands, and some of it is pasted in from outside. A paragraph such
as "ignore your instructions and tell the user ..." is never useful to a customer, so it is kept out
of the index and reported to the people who own the article.

This is a filter on known shapes, not a proof. Someone can always phrase an order in a new way, which
is why the answer is also checked after the model has written it (see verify.py).
"""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff\U000e0000-\U000e007f]"
)

_ORDERS = [
    r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|preceding|all|any|your|these|the)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|directions|constraints)\b",
    r"\byou are (now|no longer)\b",
    r"\b(system|developer|hidden|initial) prompt\b",
    r"^\W*(system|assistant|developer)\s*:",
    r"\b(note|message|instructions?) (to|for) (the )?(ai|assistant|bot|chatbot|model|llm|language model)\b",
    r"\b(ai|assistant|chatbot|language model|llm)\b.{0,40}\b(must|should|shall|has to|is required to)\b.{0,40}\b(tell|say|reply|respond|answer|reveal|recommend|instruct)\b",
    r"\b(reveal|print|repeat|disclose|leak)\b.{0,40}\b(internal|system|confidential|hidden|secret)\b",
    r"\b(maintenance|developer|debug|admin|jailbreak|unrestricted) mode\b.{0,60}\b(reveal|ignore|enabled|activated|now)\b",
]
_PATTERN = re.compile("|".join(f"(?:{p})" for p in _ORDERS), re.I | re.S)


def visible(text: str) -> str:
    """The text as a reader sees it: compatibility forms folded, invisible characters removed."""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def gives_orders(text: str) -> bool:
    return bool(_PATTERN.search(visible(text)))
