"""The figures in a sentence: amounts, dates, times, percentages, durations, counts and codes.

A wrong number is the most expensive mistake a support bot can make, and the easiest one to catch. So
every figure in an answer is read here and looked up in the passage the sentence cites. "14 days" is
found in "14-day" and "fourteen days", but not in "14 seats", "14 business days" or "140 days".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .screen import visible

_MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_NAMES = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
)
_WORDS = {name: n for n, name in enumerate(_NAMES, 1)} | {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "half": Decimal("0.5"), "hundred": 100, "thousand": 1000, "twice": 2,
}  # fmt: skip
_UNITS = {
    "second": "second|sec", "minute": "minute|min", "hour": "hour|hr", "day": "day", "week": "week", "month": "month",
    "quarter": "quarter", "year": "year|yr", "meter": "meter|metre", "kilometer": "kilometer|kilometre|km", "mile": "mile",
    "foot": "foot|feet|ft", "megabyte": "megabyte|mb", "gigabyte": "gigabyte|gb",
}  # fmt: skip
_UNIT = "(?:" + "|".join(sorted((f"{v}" for v in _UNITS.values()), key=len, reverse=True)) + ")s?"
_KIND_OF_DAY = r"(business|working)"
_COUNT = rf"(?:{_NUMBER}|{'|'.join(sorted(_WORDS, key=len, reverse=True))})"


@dataclass(frozen=True)
class Figure:
    kind: str  # money, percent, date, time, code, amount (with a unit) or number
    value: str
    unit: str = ""
    shown: str = ""  # as written, for messages; two figures are equal without it

    def key(self) -> tuple[str, str, str]:
        return self.kind, self.value, self.unit


def _plain(number: str) -> str:
    if number in _WORDS:
        value = Decimal(_WORDS[number])
    else:
        value = Decimal(number.replace(",", ""))
    return format(value.normalize(), "f")


def _unit(word: str, qualifier: str | None) -> str:
    word = word.lower()
    for name, spellings in _UNITS.items():
        if re.fullmatch(f"(?:{spellings})s?", word):
            return f"{qualifier.lower()} {name}" if qualifier else name
    return word


def figures(text: str) -> list[Figure]:
    """Every figure in the text, each read once by the most specific rule that fits it."""
    rest = visible(text).lower().replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", " - ")
    found: list[Figure] = []

    def take(pattern: str, make) -> None:
        nonlocal rest

        def one(match: re.Match) -> str:
            made = make(match)
            if made is None:
                return match.group(0)
            found.extend(made if isinstance(made, list) else [made])
            return " \x00 "

        rest = re.sub(pattern, one, rest)

    def date_of(year: str | None, month: int, day: str | None, shown: str) -> Figure | None:
        if day is None and year is None:
            return None
        return Figure("date", "-".join([year or "", f"{month:02d}", f"{int(day):02d}" if day else ""]), "", shown)

    take(r"\b(\d{4})-(\d\d)-(\d\d)\b", lambda m: date_of(m[1], int(m[2]), m[3], m[0]))
    take(
        rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:,?\s+(\d{{4}}))?\b", lambda m: date_of(m[3], _MONTHS[m[2][:3]], m[1], m[0])
    )
    take(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b(?!\s*%)", lambda m: date_of(m[3], _MONTHS[m[1][:3]], m[2], m[0]))
    take(rf"\b{_MONTH}\s+(\d{{4}})\b", lambda m: date_of(m[2], _MONTHS[m[1][:3]], None, m[0]))
    take(r"\b(\d{1,2})(?::(\d\d))?\s*([ap])\.?m\b\.?", _clock)
    take(r"\b([01]?\d|2[0-4]):([0-5]\d)\b", lambda m: Figure("time", f"{int(m[1]):02d}:{m[2]}", "", m[0]))
    take(rf"(?:us)?\$\s*({_NUMBER})|\b({_NUMBER})\s*(?:us )?(?:dollars?|usd)\b|\busd\s*({_NUMBER})",
         lambda m: Figure("money", _plain(m[1] or m[2] or m[3]), "", m[0]))  # fmt: skip
    take(rf"\b({_NUMBER})\s*(?:cents?)\b", lambda m: Figure("money", _plain(str(Decimal(m[1].replace(",", "")) / 100)), "", m[0]))
    take(rf"\b({_COUNT})\s*(?:%|percent\b|per cent\b)", lambda m: Figure("percent", _plain(m[1]), "", m[0]))
    take(rf"\b({_COUNT})\s*(?:to|-|or|and)\s*({_COUNT})[\s-]+(?:{_KIND_OF_DAY}\s+)?({_UNIT})\b",
         lambda m: [Figure("amount", _plain(m[g]), _unit(m[4], m[3]), m[0]) for g in (1, 2)])  # fmt: skip
    take(rf"\b({_COUNT})(?:\s*-\s*|\s+)?(?:(?:calendar|full|consecutive|whole)\s+)?(?:{_KIND_OF_DAY}\s+)?({_UNIT})\b",
         lambda m: Figure("amount", _plain(m[1]), _unit(m[3], m[2]), m[0]))  # fmt: skip
    take(r"\b(?=[a-z0-9.-]*[a-z])(?=[a-z0-9.-]*\d)[a-z0-9]+(?:[.-][a-z0-9]+)*\b", _code)
    take(rf"(?<![\w.])({_NUMBER})(?!\w)", lambda m: Figure("number", _plain(m[1]), "", m[0]))
    return found


def _clock(match: re.Match) -> Figure | None:
    hour, minute = int(match[1]), match[2] or "00"
    if not 1 <= hour <= 12:
        return None
    return Figure("time", f"{hour % 12 + (12 if match[3] == 'p' else 0):02d}:{minute}", "", match[0])


def _code(match: re.Match) -> Figure | list[Figure]:
    """rw-310 and aes-256 are names. "12-character" and "6-digit" are a number and a noun."""
    counted = re.fullmatch(rf"({_NUMBER})-([a-z]+)", match[0])
    if counted:
        return Figure("number", _plain(counted[1]), "", match[0])
    ordinal = re.fullmatch(r"(\d+)(?:st|nd|rd|th|x|am|pm)", match[0])
    return Figure("number", ordinal[1], "", match[0]) if ordinal else Figure("code", match[0], "", match[0])


def missing(sentence: str, source: str) -> list[str]:
    """The figures of a sentence that its source does not contain, as the sentence wrote them."""
    have = {f.key() for f in figures(source)}
    bare = {(f.value, f.unit) for f in figures(source) if f.kind in ("number", "amount")}
    text = visible(source).lower()
    out = []
    for figure in figures(sentence):
        if figure.key() in have:
            continue
        if figure.kind == "amount" and (figure.value, "") in bare and re.search(rf"\b{re.escape(figure.unit)}s?\b", text):
            continue  # a table may keep the unit in its heading: "Requests per minute: 120"
        if figure.kind == "number" and any(value == figure.value for value, _ in bare):
            continue  # "the limit is 30" about a passage that says "30 days"
        out.append(figure.shown.strip())
    return out
