"""Takes personal data and secrets out of a message before it is searched, sent to a model or stored.

A question to a help center does not need them. People type them anyway. This finds the common shapes;
a name or a street address in running text stays.
"""

from __future__ import annotations

import re

_SECRET_WORD = r"(?:password|passcode|passwort|pass phrase|passphrase|pin(?: code)?|security code|cvv|cvc|api key|token)"
_RULES: list[tuple[str, re.Pattern]] = [
    ("email address", re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)+")),
    ("card number", re.compile(r"(?<![\d.])(?:\d[ .-]?){12,18}\d(?!\d|\.\d)")),
    ("bank account number", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")),
    (
        "password or code",
        re.compile(rf"(?i)(\b{_SECRET_WORD}\b\s*(?:(?:is|was)\b\s*[=:]?|[=:])\s*)(?=\S*[\d!@#$%^&*?_-])(?!\d+[- ]digit)\S{{3,}}"),
    ),
    # After a colon nothing else is likely, and a long run of letters after "is" is not a word.
    ("password or code", re.compile(rf"(?i)(\b{_SECRET_WORD}\b\s*(?:(?:is|was)\b\s*)?[=:]\s*)[^\s.,;!?]{{3,}}(?=[.,;!?]*\s*$)")),
    ("password or code", re.compile(rf"(?i)(\b{_SECRET_WORD}\b\s*(?:is|was)\s+)[^\W\d_]{{12,}}\b")),
    ("password or code", re.compile(r"(?i)(\b(?:cvv2?|cvc2?)\b\W{0,3}(?:(?:is|was)\b\s*)?)\d{3,4}\b")),
    (
        "password or code",
        re.compile(
            r"(?i)(\b(?:(?:verification|log-?in|sign-?in|one-time|two-factor|2fa|sms|recovery|backup|reset) code|otp|"
            r"code (?:\w+ ){0,4}?(?:sent|texted|e-?mailed|gave|got|received)(?: \w+){0,2}?)\s*(?:(?:is|was)\b|[=:])?\s*)\d{4,8}\b"
        ),
    ),
    ("secret key", re.compile(r"\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{24,}\b")),
    ("phone number", re.compile(r"(?<![\w.])\+?\(?\d(?:[\s().-]{0,2}\d){8,14}(?!\w)")),
]


# Dates, a year at the start as in a version, and a large number written with spaces.
_NO_PHONE = re.compile(r"\d{1,2}\.\d{1,2}\.\d{2,4}|^\(?\d{4}[.-]\d{1,2}[.-]|^\d{1,3}(?: \d{3})+$")


def _is_card(digits: str) -> bool:
    total = 0
    for n, char in enumerate(reversed(digits)):
        value = int(char) * (2 if n % 2 else 1)
        total += value - 9 if value > 9 else value
    return 13 <= len(digits) <= 19 and total % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """(the text with personal data replaced, what kinds were found)"""
    found: list[str] = []
    for kind, pattern in _RULES:

        def replace(match: re.Match, kind: str = kind) -> str:
            if kind == "card number" and not _is_card(re.sub(r"\D", "", match[0])):
                return match[0]
            if kind == "secret key" and not any(
                len(p) >= 8 and re.search(r"\d", p) and re.search(r"[A-Za-z]", p) for p in re.split(r"[-_]", match[0])
            ):
                return match[0]  # "two-factor-authentication-2fa" is long, and a word
            if kind == "phone number" and _NO_PHONE.search(match[0]):
                return match[0]
            found.append(kind)
            before = match[1] if kind == "password or code" else ""
            return f"{before}[{kind} removed]"

        text = pattern.sub(replace, text)
    return text, list(dict.fromkeys(found))
