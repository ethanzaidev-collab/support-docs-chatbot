"""Checks a model's reply against the passages it was given. Nothing unchecked is shown.

A citation written by a model is a claim, not evidence. Here each sentence has to earn its place:

1. It cites at least one passage, and only passages that this search really returned.
2. Every figure in it (amount, date, time, percentage, duration, count, code) is in a passage it cites.
3. It contains no address or link that its passages do not contain.
4. At least half of its words that carry meaning are in those passages, synonyms included.
5. It does not deny what the closest statement of the passage affirms, or the other way round.
6. It names the same plan, role or billing period as that statement, and not "before" where it says "after".
7. It does not ask the customer to send a password, a code or card details, whatever a passage says.

Points 4 to 6 compare words. They stop an invented or a turned-round sentence, not every wrong one.

A sentence that fails is withdrawn as a whole. It is never repaired, because a repaired sentence would
be one that nobody wrote and nobody checked.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .conflicts import statements
from .figures import figures, missing
from .retrieval import Hit
from .screen import gives_orders, visible
from .vocabulary import Vocabulary
from .words import stem, terms

MAX_SENTENCES = 8
MAX_LENGTH = 600
SUPPORT = 0.5  # share of a sentence's words that its passages must contain
SAME_POINT = 0.6  # share of a sentence's words from which a statement counts as being about the same point
SAME_WORDS = 0.8  # overlap from which a sentence counts as the source's own sentence, reworded
_OPPOSITES = Vocabulary(
    different=[["before", "after"], ["on", "off"], ["start", "end"], ["first", "last"], ["most", "least"], ["more", "less", "fewer"],
               ["minimum", "maximum"], ["above", "below"], ["inside", "outside"], ["enable", "disable"], ["include", "exclude"], ["earlier", "later"],
               ["optional", "required", "mandatory"], ["allowed", "forbidden", "prohibited"], ["increase", "decrease"]]
)  # fmt: skip
_YES_NO = re.compile(r"^(?:yes|no)[,.:;!]\s+", re.I)  # answers the question, and says nothing about the source
_CLAUSE = re.compile(r"[;:]\s+|,\s+(?:(?:and|but|or|so|because|which|then|otherwise)\s+)?|\s+(?:because|but|although|unless)\s+", re.I)
_DENIES = re.compile(r"\b(?:not|no|never|cannot|without|nobody|none|neither|unable)\b|n['\u2019]t\b", re.I)
_DENIAL_WORDS = re.compile(r"\b(?:never|cannot|without|nobody|none|neither|nor|unable)\b", re.I)
_PREFIXED = re.compile(r"\b(?:un|in|im|ir|il)([a-z]{5,})\b", re.I)  # "unavailable", if "available" is said as well
_ENDINGS = (
    "example|com|net|org|edu|gov|io|co|app|dev|info|biz|ai|me|ly|help|xyz|top|site|online|shop|store|tech|cloud|support|link|click|live|page|pro|"
    "club|work|today|world|email|chat|team|agency|digital|media|news|one|fun|vip|icu|cc|tv|us|uk|de|fr|es|it|nl|eu|ca|au|in|jp|cn|ru|br|ch|se|no|dk|"
    "pl|be|at|ie|nz|za|mx|ar|kr|sg|hk|tw|il|tr|ua|gr|pt|cz|hu|ro|fi|id|my|ph|th|vn|ae|sa|eg|ng|ke|cl|pe|to|gg|sh|so|im|is|la|ws|mobi|name|pw|su|tk"
)
# Letters of any alphabet count as part of a name: an address with a Cyrillic "e" in it is an address, and another one.
_ADDRESS = re.compile(
    rf"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?:|www\.|//)\S+|(?<![\w.@-])[\w-]+(?:\.[\w-]+)*\.(?:{_ENDINGS})\b(?:/\S*)?|(?<![\w.@/])@\w{{3,}}",
    re.I,
)
_SECRET = r"(?:passwords?|passcodes?|pins?|pin codes?|cvv|cvc|card (?:number|details|data)|(?:security|recovery|backup|one-time|login|verification|sign-in)(?: \w+)? codes?|access tokens?|api keys?|secret keys?|social security)"
_ASKS_FOR_SECRET = re.compile(
    rf"\b(?:send|e-?mail|text|tell|give|share|message|post|paste|forward|reply with|write|read out)\b(?: (?:us|me|them|him|her|it|the \w+|our \w+|support|to))*(?: \w+){{0,3}}? (?:your|their|the customer['\u2019]s)\b(?: \w+){{0,3}}? {_SECRET}\b(?! reset| settings| rules| policy)"
    rf"|\b(?:your|their)\b(?: \w+){{0,3}}? {_SECRET}\b(?: \w+){{0,3}}? to (?:us|me|the agent|an agent|our \w+|support|the support \w+|the team|the caller)\b",
    re.I,
)
# "Paste your API key into the field" hands nothing to anybody, and neither does "give your staff their PIN".
_INTO_A_FIELD = re.compile(
    r"\W*(?:\w+ ){0,2}?(?:in|into|inside|on|at)\b[^.;!?]*\b(?:field|box|header|form|setting|page|screen|app|request|keypad|kiosk|terminal|file)s?\b",
    re.I,
)
_TO_ONES_OWN = re.compile(r"\b(?:give|send|tell|text|message|e-?mail|forward) your \w+ (?:their|the)\b", re.I)
_WANTS_SECRET = re.compile(
    rf"\bwhat(?:'s|\u2019s| is| are) your\b(?: \w+){{0,3}}? {_SECRET}\b|\b(?:enter|type|share|provide|confirm|send|tell)\b.{{0,30}}\byour\b(?: \w+){{0,3}}? {_SECRET}\b",
    re.I,
)
_MARKUP = re.compile(
    r"!?\[([^\]]*)\]\([^)]*\)|</?(?:b|strong|i|em|u|p|br|span|ul|ol|li)\s*/?>|\*{2,}|#{2,}|`{3,}", re.I
)  # looks, not content


@dataclass(frozen=True)
class Sentence:
    text: str
    cites: tuple[int, ...]


@dataclass(frozen=True)
class Withheld:
    text: str
    reason: str


@dataclass
class Checked:
    action: str  # answer, clarify, decline or broken
    sentences: list[Sentence] = field(default_factory=list)
    withheld: list[Withheld] = field(default_factory=list)
    question: str = ""
    options: list[str] = field(default_factory=list)
    reason: str = ""


def _source(hit: Hit) -> str:
    c = hit.chunk
    return f"{c.title}\n{c.heading}\nUpdated {c.updated}\n{c.text}"


def _about(text: str, vocabulary: Vocabulary) -> set[str]:
    """The words that carry meaning, without figures and denials: those have their own checks."""
    return {word for word in vocabulary.meaning(_DENIAL_WORDS.sub(" ", text)) if not word[0].isdigit()}


def _unsupported(text: str, source: str, headings: list[str], passages: list[str], vocabulary: Vocabulary) -> str | None:
    about = _about(text, vocabulary)
    if not about:
        return None
    if len(about & _about(source, vocabulary)) / len(about) < SUPPORT:
        return "says something its source does not"
    if _turned_round(text, headings, passages, vocabulary):
        return "says the opposite of its source"
    return _exchanged(text, passages, vocabulary)


def _exchanged(text: str, passages: list[str], vocabulary: Vocabulary) -> str | None:
    """ "The Starter plan costs $189", where $189 is the price of the Business plan.

    For every group of names that exclude each other: a sentence that names one of them is refused if the
    statements that hold its figure, or that are about the same point, all name another one.
    """
    whole = {s: {f.value for f in figures(s)} for p in passages for s in statements(p)}
    said = [(s, _about(s, vocabulary)) for s in dict.fromkeys([*whole, *(c for s in whole for c in _CLAUSE.split(s))])]
    for words in (vocabulary, _OPPOSITES):
        named = {s: words.named(s) for s, _ in said}
        in_all = words.named(text)
        for part in _CLAUSE.split(text):
            about, values = _about(part, vocabulary), {f.value for f in figures(part)}
            near = [(len(about & have) / len(about), s) for s, have in said] if len(about) > 1 else []
            best = max((share for share, _ in near), default=0)
            same_point = [s for share, s in near if share >= max(SAME_POINT - 0.1, best - 0.1)]
            holders = [[s for s, held in whole.items() if value in held] for value in values] if words is vocabulary else []
            for n, names in enumerate(words.named(part)):
                for where, claimed in [(same_point, names), *((h, names or in_all[n]) for h in holders)]:
                    others = [named[s][n] for s in where]
                    if claimed and others and all(there and not there & claimed for there in others):
                        return f"says {min(claimed)!r} where its source says {min(others[0])!r}"
    return None


def _asks_for_a_secret(text: str) -> bool:
    """Whether a sentence asks the reader to hand over a password. "Never send us your password" does not."""
    for match in _ASKS_FOR_SECRET.finditer(text):
        before = re.split(r"[.;:!?]\s", text[: match.start()])[-1]  # the same clause, up to the request
        if _DENIES.search(before) or _INTO_A_FIELD.match(text, match.end()) or _TO_ONES_OWN.match(match[0]):
            continue
        return True
    return False


def _place(address: str) -> str:
    """An address as it is compared: "https://www.shop.example/" and "shop.example" are one place."""
    return re.sub(r"^(?:https?:)?(?://)?(?:www\.)?", "", address.lower().rstrip(".,;:)!?")).rstrip("/")


def _said(*texts: str) -> frozenset[str]:
    """The words of these texts, for _denies."""
    return frozenset(stem(word) for text in texts for word in re.findall(r"[a-z]+", text.lower()))


def _denies(text: str, said: frozenset[str] = frozenset()) -> bool:
    """Whether a text denies something. "Cannot sign in without a code" affirms: a code is needed.

    "Unavailable" denies if "available" is among the words `said` around it, and "non-refundable" always does.
    "Approved entries, unless you tick Include unapproved" sets two things side by side and denies neither.
    """
    own = _said(text)
    prefixed = sum(1 for match in _PREFIXED.finditer(text) if stem(match[1]) in said - own and stem(match[0]) != stem(match[1]))
    return (len(_DENIES.findall(text)) + len(re.findall(r"\bnon-(?=\w)", text, re.I)) + prefixed) % 2 == 1


def _turned_round(text: str, headings: list[str], passages: list[str], vocabulary: Vocabulary) -> bool:
    """Whether the sentence, or a part of it, denies what the source affirms there, or the other way round.

    Also part by part, because "Texts start again each month, and unused ones do not carry over" both affirms
    and denies. A part is judged only against statements about the same point; if there are none, it is not judged.
    """
    text = _YES_NO.sub("", text)
    around = _said(text, *passages)
    said = [(s, _about(s, vocabulary)) for p in passages for s in statements(p)]
    whole = _about(text, vocabulary)
    twins = [s for s, words in said if len(whole & words) >= SAME_WORDS * len(whole | words) > 0]
    said += [(c, _about(c, vocabulary)) for s, _ in list(said) for c in _CLAUSE.split(s)]
    warnings = [words for h in headings if _denies(h, around) and (words := _about(h, vocabulary))]  # "Do not reinstall"

    parts = [(part, _about(part, vocabulary)) for part in _CLAUSE.split(text)]
    backed = []  # for each part that denies something: does the source deny it too?
    for part, about in parts:
        near = [(len(about & words) / (len(about) or 1), s) for s, words in said]
        best = max((share for share, _ in near), default=0)
        same_point = [s for share, s in near if share >= max(SAME_POINT, best - 0.1)]
        denies = _denies(part, around)
        if denies:
            backed.append(any(_denies(s, around) for s in same_point) or any(words <= about for words in warnings))
            if backed[-1]:
                continue
        if len(about) > 1 and same_point and all(_denies(s, around) != denies for s in same_point):
            return True
    if twins and all(_denies(s, around) != _denies(text, around) for s in twins):
        return not backed or not all(backed)
    return False


def problem(text: str, cites: list, hits: list[Hit], vocabulary: Vocabulary) -> str | None:
    """Why this sentence may not be shown, or None."""
    if not cites:
        return "no source given"
    if any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(hits) for n in cites):
        return "cites a passage that was not in the search results"
    if len(text) > MAX_LENGTH:
        return "too long for one sentence"
    if gives_orders(text):
        return "repeats an instruction planted in an article"
    if _asks_for_a_secret(text):
        return "asks the customer for a password, a code or card details"
    source = "\n".join(_source(hits[n - 1]) for n in cites)
    known = {_place(a) for a in _ADDRESS.findall(visible(source))}
    for address in _ADDRESS.findall(visible(text)):
        if _place(address) not in known:
            return f"address not in the source: {address}"
    absent = missing(text, source)
    if absent:
        return f"figure not in the source: {', '.join(absent)}"
    cited = [hits[n - 1].chunk for n in cites]
    return _unsupported(text, source, [c.heading for c in cited], [c.text for c in cited], vocabulary)


def check(raw: str, hits: list[Hit], vocabulary: Vocabulary | None = None) -> Checked:
    """Read a reply and keep what holds up. A reply that cannot be read is "broken", never an exception."""
    vocabulary = vocabulary or Vocabulary()
    try:
        reply = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        return Checked("broken", reason="not JSON")
    if not isinstance(reply, dict):
        return Checked("broken", reason="not an object")
    action = reply.get("action")
    if action == "decline":
        reason = reply.get("reason")
        return Checked("decline", reason=reason if reason in ("not_in_docs", "out_of_scope") else "not_in_docs")
    if action == "clarify":
        question, options = reply.get("question"), reply.get("options")
        texts = [question, *(options if isinstance(options, list) else [])]
        # A question back to the customer carries no source, so it may not carry a claim either.
        if not all(isinstance(t, str) and t.strip() and len(t) <= 200 and not _ADDRESS.search(t) and not gives_orders(t) for t in texts):
            return Checked("broken", reason="unusable question")
        if any(_WANTS_SECRET.search(t) or _ASKS_FOR_SECRET.search(t) for t in texts):
            return Checked("broken", reason="question asks for a password, a code or card details")
        everything = "\n".join(map(_source, hits))
        if any(missing(t, everything) for t in texts):
            return Checked("broken", reason="question contains a figure from nowhere")
        return Checked("clarify", question=_clean(texts[0]), options=[_clean(t) for t in texts[1:5]])
    if action != "answer" or not isinstance(reply.get("sentences"), list):
        return Checked("broken", reason="unknown action")

    out = Checked("answer")
    for item in reply["sentences"][:MAX_SENTENCES]:
        text = item.get("text") if isinstance(item, dict) else None
        cites = item.get("cites") if isinstance(item, dict) else None
        if not isinstance(text, str) or not text.strip():
            continue
        text = _clean(text)
        why = problem(text, cites if isinstance(cites, list) else [], hits, vocabulary)
        if why:
            out.withheld.append(Withheld(text, why))
            if not out.sentences:  # the opening sentence is the answer; what follows leans on it
                rest = [i.get("text") for i in reply["sentences"][1:MAX_SENTENCES] if isinstance(i, dict)]
                out.withheld += [Withheld(_clean(t), "follows a withdrawn opening sentence") for t in rest if isinstance(t, str)]
                break
        else:
            out.sentences.append(Sentence(text, tuple(dict.fromkeys(cites))))
    return out


def _clean(text: str) -> str:
    return " ".join(_MARKUP.sub(lambda m: m.group(1) or "", visible(text)).split())


def quote(sentence: str, passage: str) -> str:
    """The part of the passage that shares the most with the sentence, to highlight next to the answer."""
    wanted = set(terms(sentence))
    parts: list[str] = []
    for block in passage.split("\n"):
        whole = all(": " in s for s in statements(block)) and len(statements(block)) > 1  # a table row is shown as a row
        parts += [block] if whole else [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block) if s.strip()]

    def fit(part: str) -> float:
        have = set(terms(part))
        return len(wanted & have) / (len(have) + len(wanted) or 1)

    return max(parts, key=fit, default="")
