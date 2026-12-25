"""Help articles in Markdown or HTML, read into plain blocks of text.

Both formats go through one HTML reader, so there is a single place that decides what a reader can
see. The result holds text only. No markup from an article ever reaches a browser: the chat window
builds its own elements from these blocks.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from html import unescape
from html.parser import HTMLParser

import yaml
from markdown_it import MarkdownIt

from .hidden import Given, StyleSheet, TooManyRules, data_css, look
from .screen import gives_orders, suspicion, visible
from .viewer import AUDIENCES, INTERNAL

MAX_CHUNK_WORDS = 180
MAX_HEADER = 4000
MAX_TITLE = 200
_PLAIN = (str, int, float, bool, date, type(None))


class ArticleError(ValueError):
    """An article that cannot be indexed, with a message for the person who wrote it."""


@dataclass(frozen=True)
class Block:
    kind: str  # paragraph, item, step, header (of a table) or row
    text: str
    cells: tuple[str, ...] = ()


@dataclass(frozen=True)
class Section:
    heading: str  # empty for the text above the first heading
    anchor: str
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class Chunk:
    """The unit that is searched and cited: one section of one version of one article."""

    id: str
    article: str
    title: str
    heading: str
    anchor: str
    category: str
    audience: str
    updated: str
    version: int
    text: str


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    category: str
    audience: str
    updated: str
    format: str
    source: str
    sections: tuple[Section, ...]
    flags: tuple[str, ...] = ()  # why text was left out, for the people who look after the articles
    version: int = 1


# Never shown as text, or shown only by a browser that lacks a feature ("your browser cannot play this video").
_SKIPPED = {"script", "style", "template", "noscript", "iframe", "object", "svg", "math", "head", "title", "select", "textarea",
            "datalist", "audio", "video", "canvas", "meter", "progress", "noframes", "noembed", "rp"}  # fmt: skip
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# An end tag does not reach through these: "</div>" inside a table cell closes no div outside the table.
_WALLS = {"table", "td", "th", "caption", "marquee", "object", "applet", "template", "select"}
_TABLE_PARTS = {"table", "tbody", "thead", "tfoot", "tr", "td", "th", "caption"}
_TEXT_ENDS = {"p", "div", "section", "article", "blockquote", "pre", "ul", "ol", "table", "figure", "dl", "dt", "dd", "main", "body"}


class _Sheets(HTMLParser):
    """Collects the style sheets first: one at the end of a page also hides what stands above it."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []
        # A page has one <html> and one <body>, written or not. A second tag adds its attributes to the first.
        self.roots: dict[str, dict[str, str]] = {"html": {}, "body": {}}
        self._inside = self._drawing = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inside = tag == "style"
        self._drawing = self._drawing or tag == "svg"
        values = {k: v or "" for k, v in reversed(attrs)}
        if tag in self.roots:
            self.roots[tag] = {**values, **self.roots[tag]}
        if tag == "link" and "stylesheet" in values.get("rel", "").lower():
            self.found.append(data_css(values.get("href", "")))

    def handle_endtag(self, tag: str) -> None:
        self._inside = False
        self._drawing = self._drawing and tag != "svg"

    def handle_data(self, data: str) -> None:
        if self._inside:  # inside a drawing a style sheet is ordinary markup: "&#110;" is a letter there
            self.found.append(unescape(re.sub(r"<!--.*?(?:-->|$)", "", data, flags=re.S)) if self._drawing else data)


@dataclass
class _Reader(HTMLParser):
    """Collects what a person would read. Text they would not see is set aside, not indexed."""

    # What is inside these is not markup for a browser: a closing tag in there closes nothing outside.
    CDATA_CONTENT_ELEMENTS = ("script", "style", "noscript", "iframe", "noembed", "noframes")

    sheet: StyleSheet = field(default_factory=StyleSheet)
    root: Given = field(default_factory=Given)  # what the page gives every element: its colors, its font
    blank: bool = False  # the page as a whole is hidden
    meta: dict[str, str] = field(default_factory=dict)
    out: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    hidden: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._text: list[str] = []
        self._kind = "paragraph"
        self._skip: list[str] = ["html"] if self.blank else []  # open tags inside a part nobody sees
        self._skip_is_hidden = self.blank
        self._open: list[tuple[str, Given]] = []  # open tags and what they give the elements inside them
        self._lists: list[list] = []  # [ordered, count]
        self._cells: list[str] = []
        self._headers: tuple[str, ...] = ()
        self._row_is_header = False
        self._kinds: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in reversed(attrs)}  # of two attributes with one name the first counts
        if tag == "meta" and values.get("name"):
            self.meta[values["name"].lower()] = values.get("content", "")
        if tag in ("html", "body"):  # read before anything else, see parse()
            if not self._skip:
                self._flush()
            return
        if self._skip:
            self._in_title = tag == "title"
            if tag not in _VOID:
                self._skip.append(tag)
            return
        hidden, given = look(tag, values, self.sheet, self._open[-1][1] if self._open else self.root)
        if tag == "template" and ("shadowrootmode" in values or "shadowroot" in values) and self._open:
            # The browser draws what is in the template in place of everything else inside the element around it.
            self._text.append(" ")
            self._skip, self._skip_is_hidden = [self._open.pop()[0], tag], True
            return
        if tag not in _VOID and tag not in _SKIPPED and not hidden:
            self._open.append((tag, given))
        if (hidden or tag in _SKIPPED) and tag not in _VOID:
            self._text.append(" ")  # the sentence around it goes on
            self._skip, self._skip_is_hidden, self._in_title = [tag], hidden, tag == "title"
            return
        if re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self._kind = tag
        elif tag in ("ul", "ol"):
            self._flush()
            first = values.get("start", "")  # a list that goes on after a paragraph says where: <ol start="3">
            self._lists.append([tag == "ol", int(first) - 1 if tag == "ol" and re.fullmatch(r"-?\d{1,6}", first) else 0])
        elif tag == "li":
            self._flush()
            ordered = bool(self._lists and self._lists[-1][0])
            if self._lists:
                self._lists[-1][1] += 1
            self._kind = "step" if ordered else "item"
        elif tag == "table":
            self._flush()
            self._headers = ()
        elif tag == "tr":
            self._flush()
            self._cells, self._row_is_header, self._kinds = [], False, []
        elif tag in ("td", "th"):
            self._text = []
            self._kinds.append(tag)
            self._row_is_header = all(kind == "th" for kind in self._kinds)  # one header cell at the start names the row
        elif tag == "br":
            self._text.append(" ")
        elif tag in _TEXT_ENDS and self._kind not in ("item", "step"):
            self._flush()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """To a browser, "<div hidden/>" is an open tag. Only drawings and formulas may close themselves."""
        if tag not in ("svg", "math"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        walls = _WALLS - _TABLE_PARTS if tag in _TABLE_PARTS else _WALLS
        if self._skip:
            self._in_title = False
            for n in range(len(self._skip) - 1, -1, -1):  # an unclosed tag inside does not end the hidden part early
                if self._skip[n] == tag:
                    if not (self.blank and n == 0):
                        del self._skip[n:]
                    break
                if self._skip[n] in walls:
                    break
            return
        for n in range(len(self._open) - 1, max(-1, len(self._open) - 40), -1):
            if self._open[n][0] == tag:
                del self._open[n:]
                break
            if self._open[n][0] in walls:
                break
        if tag in ("td", "th"):
            self._cells.append(self._take())
        elif tag == "tr":
            self._end_row()
        elif tag in ("ul", "ol"):
            self._flush()
            if self._lists:
                self._lists.pop()
        elif tag == "li" or re.fullmatch(r"h[1-6]", tag) or (tag in _TEXT_ENDS and self._kind not in ("item", "step")):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip:
            if self._in_title:
                self.meta.setdefault("title", data)
            elif self._skip_is_hidden and data.strip():
                self.hidden.append(data.strip())
            return
        self._text.append(data)

    def handle_comment(self, data: str) -> None:
        if gives_orders(data):
            self.hidden.append(data.strip())

    def close(self) -> None:
        super().close()
        self._flush()

    def _take(self) -> str:
        text = " ".join(visible("".join(self._text)).split())
        self._text = []
        return text

    def _flush(self) -> None:
        text, kind = self._take(), self._kind
        self._kind = "paragraph"
        if not text:
            return
        if kind == "step":
            number = self._lists[-1][1] if self._lists else 1
            text = f"{number}. {text}"
        self.out.append((kind, text, ()))

    def _end_row(self) -> None:
        cells = tuple(self._cells)
        self._cells = []
        if not any(cells):
            return
        if self._row_is_header and not self._headers:
            self._headers = cells
            self.out.append(("header", "", cells))
            return
        if len(cells) == 1:
            self.out.append(("paragraph", cells[0], ()))
            return
        named = [f"{h}: {c}" for h, c in zip(self._headers[1:], cells[1:], strict=False) if c] or [c for c in cells[1:] if c]
        if self._headers and len(cells) > len(self._headers):
            named += [c for c in cells[len(self._headers) :] if c]  # more cells than the header has names for
        self.out.append(("row", f"{cells[0]}. " + "; ".join(named) + ".", cells))


def _anchor(heading: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-") or "section"
    name, n = base, 2
    while name in used:
        name, n = f"{base}-{n}", n + 1
    used.add(name)
    return name


def _day(value: object, article: str) -> str:
    try:
        return (value if isinstance(value, date) else date.fromisoformat(str(value).strip())).isoformat()[:10]
    except ValueError:
        raise ArticleError(f"{article}: 'updated' must be a date such as 2026-09-14") from None


def _header(article_id: str, text: str) -> dict:
    """The lines between the dashes. Plain values only: a few nested lists that repeat each other could fill the memory."""
    try:
        meta = yaml.safe_load(text) or {}
        if len(text) > MAX_HEADER or not isinstance(meta, dict) or not all(isinstance(v, _PLAIN) for v in meta.values()):
            raise ArticleError(f"{article_id}: the header must be a short list of 'name: value' lines")
        return {str(k).strip().lower(): str(v) if v is not None else "" for k, v in meta.items()}
    except (yaml.YAMLError, ValueError, RecursionError) as error:
        if isinstance(error, ArticleError):
            raise
        raise ArticleError(f"{article_id}: the header is not valid YAML") from error


def parse(article_id: str, source: str, format: str) -> Article:
    """Read one article. Raises ArticleError with a message that says what to fix."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", article_id):
        raise ArticleError(f"{article_id!r}: an article id may hold only a-z, 0-9 and hyphens")
    source = source.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")  # files written on Windows
    meta: dict = {}
    body = source
    if format == "md":
        match = re.match(r"---\n(.*?)\n---\n(.*)", source, re.S)
        if match:
            meta = _header(article_id, match.group(1))
            body = match.group(2)
        body = MarkdownIt("commonmark", {"html": True}).enable("table").render(body)
    elif format != "html":
        raise ArticleError(f"{article_id}: unknown format {format!r}")
    sheets = _Sheets()
    sheets.feed(body)
    sheets.close()
    try:
        sheet = StyleSheet.read("\n".join(sheets.found))
        blank, root = look("html", sheets.roots["html"], sheet)
        hidden, root = look("body", sheets.roots["body"], sheet, root)
        reader = _Reader(sheet=sheet, root=root, blank=blank or hidden)
        reader.feed(body)
        reader.close()
    except TooManyRules:
        raise ArticleError(f"{article_id}: the style sheet in this page is too large to check for hidden text") from None
    meta = {**reader.meta, **meta}

    title = " ".join(visible(str(meta.get("title") or "")).split())
    if not title:
        raise ArticleError(f"{article_id}: the article has no title")
    if len(title) > MAX_TITLE or gives_orders(title):  # the title goes to the model with every passage
        raise ArticleError(f"{article_id}: the title is too long, or reads like an instruction to an AI")
    # An article that does not say who it is for is kept from customers.
    audience = str(meta.get("audience") or INTERNAL).strip().lower()
    if audience not in AUDIENCES:
        raise ArticleError(f"{article_id}: 'audience' must be one of {', '.join(AUDIENCES)}, not {audience!r}")

    flags = [f"Hidden text left out: {t[:160]}" for t in reader.hidden]
    sections: list[tuple[str, list[Block]]] = [("", [])]
    for kind, text, cells in reader.out:
        whole = text or " ".join(cells)
        level = suspicion(whole)
        if level:
            flags.append(
                f"{'Reads like an instruction to an AI, left out' if level == 2 else 'Worth a look, may be meant for an AI'}: {whole[:160]}"
            )
        if level == 2:
            if kind[0] == "h" and kind[1:].isdigit():
                sections.append(("", []))  # what follows does not belong to the section before
        elif kind[0] == "h" and kind[1:].isdigit():
            if not (kind == "h1" and text == title):
                sections.append((text, []))
        else:
            sections[-1][1].append(Block(kind, text, cells))
    used: set[str] = set()
    return Article(
        id=article_id,
        title=title,
        category=str(meta.get("category") or "general").strip().lower(),
        audience=audience,
        updated=_day(meta.get("updated"), article_id),
        format=format,
        source=source,
        sections=tuple(Section(h, _anchor(h or "top", used), tuple(b)) for h, b in sections if b),
        flags=tuple(flags),
    )


_INLINE = re.compile(r"[\\`*<\[]|(?<![^\W_])_|_(?![^\W_])|&(?=#|\w+;)|#$")
_LINE_START = re.compile(r"^(#|>|[-+=~](?=\s|[-+=~]|$)|:?-+:?\s*\||\d{1,9}(?=[.)](?:\s|$)))")


def _written(text: str) -> str:
    """Text as Markdown that reads as exactly this text."""
    text = _INLINE.sub(lambda m: "&amp;" if m[0] == "&" else f"\\{m[0]}", " ".join(text.split()))
    return _LINE_START.sub(lambda m: f"{m[1]}\\" if m[1].isdigit() else f"\\{m[1]}", text)


def as_markdown(title: str, sections: list[tuple[str, list[Block]]], *, category: str, audience: str, updated: str) -> str:
    """An article written out as a file of the help center, so that a person can read and change it before it goes in."""
    out = [
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"category: {category}",
        f"audience: {audience}",
        f"updated: {updated}",
        "---",
    ]
    for heading, blocks in sections:
        if heading:
            out += ["", f"## {_written(heading)}"]
        before = ""
        for block in blocks:
            kind = "table" if block.kind in ("header", "row") else block.kind
            if kind != before or kind == "paragraph" or block.kind == "header":
                out.append("")
                if block.kind == "row":  # Markdown knows no table without a head
                    out += ["|" + " |" * len(block.cells), "|" + "---|" * len(block.cells)]
            before = kind
            if kind == "item":
                out.append(f"- {_written(block.text)}")
            elif kind == "step":
                number, _, rest = block.text.partition(". ")
                out.append(f"{number}. {_written(rest)}")
            elif kind == "table":
                out.append("| " + " | ".join(_written(c).replace("|", "\\|") for c in block.cells) + " |")
                if block.kind == "header":
                    out.append("|" + "---|" * len(block.cells))
            else:
                out.append(_written(block.text))
    return "\n".join(out) + "\n"


def _pieces(text: str) -> list[str]:
    """A block as it is, or cut at the ends of sentences if it alone is longer than a passage may be."""
    if len(text.split()) <= MAX_CHUNK_WORDS:
        return [text]
    out: list[list[str]] = [[]]
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        words = sentence.split()
        for start in range(0, len(words), MAX_CHUNK_WORDS):  # a sentence without an end is cut by the word
            part = words[start : start + MAX_CHUNK_WORDS]
            if out[-1] and len(out[-1]) + len(part) > MAX_CHUNK_WORDS:
                out.append([])
            out[-1] += part
    return [" ".join(part) for part in out if part]


def chunks_of(article: Article) -> list[Chunk]:
    """One chunk per section. A long section is cut between blocks, and inside a block only if the block alone is too long."""
    out: list[Chunk] = []
    for section in article.sections:
        parts: list[list[str]] = [[]]
        for text in (piece for block in section.blocks if block.text for piece in _pieces(block.text)):
            words = sum(len(t.split()) for t in parts[-1])
            if parts[-1] and words + len(text.split()) > MAX_CHUNK_WORDS:
                parts.append([])
            parts[-1].append(text)
        for n, part in enumerate(p for p in parts if p):
            suffix = f"~{n + 1}" if n else ""
            out.append(
                Chunk(
                    id=f"{article.id}#{section.anchor}{suffix}",
                    article=article.id,
                    title=article.title,
                    heading=section.heading,
                    anchor=section.anchor,
                    category=article.category,
                    audience=article.audience,
                    updated=article.updated,
                    version=article.version,
                    text="\n".join(part),
                )
            )
    return out
