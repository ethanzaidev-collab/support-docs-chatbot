"""The figures in a sentence: amounts, dates, times, percentages, durations, counts and codes.

A wrong number is the most expensive mistake a support bot can make, and the easiest one to catch. So
every figure in an answer is read here and looked up in the passage the sentence cites. "14 days" is
found in "14-day" and "fourteen days", but not in "14 seats", "14 business days" or "140 days".

What this does not know is which thing a figure belongs to: "8 minutes after 30 wrong passwords" holds the
same figures as "30 minutes after 8 wrong passwords".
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
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_SPELLED = (  # "seventy-nine", "two hundred", "fourteen"
    rf"(?:(?:{_TENS})[\s-](?:{'|'.join(_NAMES[:9])})|{'|'.join(sorted(_WORDS, key=len, reverse=True))})(?:\s(?:hundred|thousand))?"
)
_COUNT = rf"(?:{_NUMBER}|{_SPELLED})"
_FREE = re.compile(
    r"\b(?:is|are|was|were|be|it's|costs?|comes?|stays?|remains?|for) free\b(?! (?:to|from)\b)|\bfree of charge\b|\bcosts? nothing\b|"
    r"\b(?:at|with|without) (?:no )?(?:extra |additional )?(?:cost|charge)\b|\bno (?:extra |additional )?(?:charge|fee)\b",
    re.I,
)
_IS_FREE = re.compile(
    r"\bfree\b|\$\s?0\b|\bno (?:extra |additional )?(?:charge|fee|cost)\b|\bnothing\b|\bwithout (?:extra |additional )?(?:charge|cost)",
    re.I,
)
_CURRENCY = {
    "\u20ac": "eur",
    "euro": "eur",
    "euros": "eur",
    "eur": "eur",
    "\u00a3": "gbp",
    "gbp": "gbp",
    "pounds sterling": "gbp",
    "pound sterling": "gbp",
}


@dataclass(frozen=True)
class Figure:
    kind: str  # money, percent, date, time, code, amount (with a unit) or number
    value: str
    unit: str = ""
    shown: str = ""  # as written, for messages; two figures are equal without it

    def key(self) -> tuple[str, str, str]:
        return self.kind, self.value, self.unit


def _plain(number: str) -> str:
    if number[:1].isdigit():
        value = Decimal(number.replace(",", ""))
    else:
        value = Decimal(0)
        for word in re.split(r"[\s-]+", number):
            value = (value or 1) * _WORDS[word] if word in ("hundred", "thousand") else value + _WORDS[word]
    return format(value.normalize(), "f")


def _unit(word: str, qualifier: str | None) -> str:
    word = word.lower()
    for name, spellings in _UNITS.items():
        if re.fullmatch(f"(?:{spellings})s?", word):
            return f"{qualifier.lower()} {name}" if qualifier else name
    return word


def figures(text: str) -> list[Figure]:
    """Every figure in the text, each read once by the most specific rule that fits it."""
    rest = re.sub(r"(?<=\d )may(?= [a-z])", "might", visible(text))  # "up to 10 may join" names no month
    rest = rest.lower().replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", " - ")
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
    take(rf"\b({_SPELLED})\s+(?:us )?(?:dollars?|usd)\b", lambda m: Figure("money", _plain(m[1]), "", m[0]))
    take(rf"([\u20ac\u00a3])\s*({_NUMBER})|\b({_NUMBER})\s*([\u20ac\u00a3]|(?:euros?|eur|pounds? sterling|gbp)\b)|\b(eur|gbp)\s*({_NUMBER})",
         lambda m: Figure("money", _plain(m[2] or m[3] or m[6]), _CURRENCY[m[1] or m[4] or m[5]], m[0]))  # fmt: skip
    take(rf"\b({_NUMBER})\s*(?:cents?)\b", lambda m: Figure("money", _plain(str(Decimal(m[1].replace(",", "")) / 100)), "", m[0]))
    take(rf"\b({_COUNT})\s*(?:%|percent\b|per cent\b)", lambda m: Figure("percent", _plain(m[1]), "", m[0]))
    take(rf"\b((?:{_TENS})[\s-](?:{'|'.join(_NAMES[:9])}))[\s-]+(?:{_KIND_OF_DAY}\s+)?({_UNIT})\b",
         lambda m: Figure("amount", _plain(m[1]), _unit(m[3], m[2]), m[0]))  # "twenty-one days" is no range  # fmt: skip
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


def _under_a_heading(figure: Figure, source: str) -> bool:
    """A table may keep the unit in its heading: "Requests per minute: 120" holds 120 minutes for nobody, but 120 a minute."""
    for part in re.split(r"[;\n]", visible(source).lower()):
        heading, colon, value = part.rpartition(":")
        if colon and re.search(rf"\b{re.escape(figure.unit)}s?\b", heading) and any(f.value == figure.value for f in figures(value)):
            return True
    return False


def _same_day(said: Figure, written: Figure) -> bool:
    """ "March 3" is in "March 3, 2027", and so is "March 2027"."""
    return all(not mine or mine == theirs for mine, theirs in zip(said.value.split("-"), written.value.split("-"), strict=True))


def missing(sentence: str, source: str) -> list[str]:
    """The figures of a sentence that its source does not contain, as the sentence wrote them."""
    found = figures(source)
    have = {f.key() for f in found}
    steps = re.sub(r"(?m)^\s*\d+\.\s", "", source)  # the number of a step measures nothing
    bare = {f.value for f in figures(steps) if f.kind in ("number", "amount")}
    out = []
    for figure in figures(sentence):
        if figure.key() in have:
            continue
        if figure.kind == "amount" and _under_a_heading(figure, source):
            continue
        if figure.kind == "number" and figure.value in bare:
            continue  # "the limit is 30" about a passage that says "30 days"
        if figure.kind == "date" and any(f.kind == "date" and _same_day(figure, f) for f in found):
            continue
        out.append(figure.shown.strip())
    if (free := _FREE.search(sentence)) and not _IS_FREE.search(source):
        out.append(free[0])
    if (twice := re.search(r"\btwice\b", sentence, re.I)) and not re.search(r"\btwice\b|\btwo\b|\b2\b", source, re.I):
        out.append(twice[0])
    return out
