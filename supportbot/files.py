"""Word and PDF files, read into the same plain blocks as every other article.

Nothing read here goes live by itself. It becomes Markdown that a person sees in the editor or on the
import page first. Text that a reader of the file would not see, such as white or invisible letters, is
set aside and reported, for the same reason as in documents.py.

A PDF has no paragraphs or headings, only letters at places. They are worked out from the size of the
letters and the gaps between lines, which is right for ordinary documents and wrong for some. Tables in
a PDF come out as lines of text. Pages that are pictures hold no text at all.
"""

from __future__ import annotations

import contextlib
import io
import re
import statistics
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePath
from xml.etree import ElementTree
from xml.parsers import expat

from .documents import ArticleError, Block, parse
from .screen import visible

MAX_FILE = 20_000_000
MAX_UNPACKED = 100_000_000
MAX_PAGES = 300

Sections = list[tuple[str, list[Block]]]


@dataclass
class Found:
    """What was read: a title, sections, and a line for each piece of text that was left out."""

    title: str
    sections: Sections = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def read_file(name: str, data: bytes) -> Found:
    """Raises ArticleError with a message for the person who chose the file."""
    if len(data) > MAX_FILE:
        raise ArticleError(f"{name}: files can have up to {MAX_FILE // 1_000_000} MB")
    kind = PurePath(name).suffix.lower()
    try:
        if data.startswith(b"%PDF-"):
            found = _pdf(data)
        elif kind == ".docx" and data.startswith(b"PK"):
            found = _docx(data)
        elif kind in (".md", ".markdown", ".txt", ".html", ".htm"):
            found = read_text(data.decode("utf-8-sig"), "html" if kind.startswith(".htm") else "md")
        else:
            raise ArticleError(f"{name}: only Word (.docx), PDF, Markdown, text and HTML files can be read")
    except ArticleError:
        raise
    except Exception as error:  # these formats can be broken in more ways than their libraries name
        raise ArticleError(f"{name}: this file is damaged, or not what its name says") from error
    if not any(blocks for _, blocks in found.sections):
        raise ArticleError(f"{name}: there is no text in this file. If it was scanned, it holds pictures of text, which can't be read here")
    found.title = (
        " ".join(visible(found.title).split())[:200] or PurePath(name).stem.replace("-", " ").replace("_", " ").strip().capitalize()
    )
    return found


def read_text(source: str, format: str) -> Found:
    """Markdown and HTML go through the usual reader. A title and a date may be missing here, so they are lent."""
    lent = "Untitled import"
    source = source.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if format == "md":
        ready = source if source.startswith("---\n") else f"---\ntitle: {lent}\nupdated: 2000-01-01\n---\n{source}"
    else:
        ready = f"{source}<meta name=updated content=2000-01-01>"
        if not re.search(r"<title", source, re.I):
            ready += f"<title>{lent}</title>"
    article = parse("import", ready, format)
    sections: Sections = [(s.heading, list(s.blocks)) for s in article.sections]
    title = article.title
    if title == lent:
        title = ""
        if sections and sections[0][0]:  # the first heading of a file without a title is its title
            title, sections[0] = sections[0][0], ("", sections[0][1])
    return Found(title, sections, list(article.flags))


def _hidden(texts: list[str]) -> list[str]:
    return [f"Hidden text left out: {' '.join(t.split())[:160]}" for t in texts if t.strip()]


# --- Word --------------------------------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(data: bytes) -> Found:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
            raise ArticleError("This file is too large when unpacked")

        def tree(name: str) -> ElementTree.Element | None:
            if name not in archive.namelist():
                return None
            raw = archive.read(name)
            _refuse_definitions(raw)
            return ElementTree.fromstring(raw)

        document, styles, numbering = tree("word/document.xml"), tree("word/styles.xml"), tree("word/numbering.xml")
        properties = tree("docProps/core.xml")
    if document is None:
        raise ArticleError("This is not a Word document")
    names = {s.get(f"{_W}styleId"): (_value(s, "name") or "").lower() for s in (styles.iter(f"{_W}style") if styles is not None else ())}
    reader = _Word(names, _ordered(numbering))
    body = document.find(f"{_W}body")
    for element in body if body is not None else ():
        reader.take(element)
    title = reader.title
    if not title and properties is not None:
        title = next((e.text or "" for e in properties if e.tag.endswith("}title")), "")
    return Found(title, reader.sections, _hidden(reader.hidden))


class _Begun(Exception):
    pass


def _refuse_definitions(raw: bytes) -> None:
    """Word never writes a DOCTYPE, and one can hold names that stand for files or for gigabytes of text.

    The parser itself is asked, because the same letters look different in UTF-16. A DOCTYPE can only stand
    before the first element, so reading stops there.
    """

    def definition(*_) -> None:
        raise ArticleError("This file holds definitions that a Word file never has")

    def element(*_) -> None:
        raise _Begun

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler, parser.StartElementHandler = definition, element
    with contextlib.suppress(_Begun):
        parser.Parse(raw, True)


def _value(element: ElementTree.Element, *path: str) -> str | None:
    found = element.find("/".join(f"{_W}{p}" for p in path))
    return None if found is None else found.get(f"{_W}val", "")


def _ordered(numbering: ElementTree.Element | None) -> set[tuple[str, str]]:
    """(list, level) of the lists that count. The others have bullets."""
    if numbering is None:
        return set()
    counts = {
        (a.get(f"{_W}abstractNumId"), level.get(f"{_W}ilvl"))
        for a in numbering.iter(f"{_W}abstractNum")
        for level in a.iter(f"{_W}lvl")
        if _value(level, "numFmt") not in ("bullet", "none", None)
    }
    lists = {n.get(f"{_W}numId"): _value(n, "abstractNumId") for n in numbering.iter(f"{_W}num")}
    return {(n, level) for n, a in lists.items() for abstract, level in counts if abstract == a}


class _Word:
    def __init__(self, styles: dict[str | None, str], ordered: set[tuple[str, str]]) -> None:
        self.styles, self.ordered = styles, ordered
        self.title = ""
        self.sections: Sections = [("", [])]
        self.hidden: list[str] = []
        self._count = 0

    def take(self, element: ElementTree.Element) -> None:
        if element.tag == f"{_W}tbl":
            self._table(element)
        elif element.tag == f"{_W}p":
            self._paragraph(element)
        elif element.tag == f"{_W}sdt":  # a content control wraps ordinary paragraphs
            for inner in element.findall(f"{_W}sdtContent/*"):
                self.take(inner)

    def _paragraph(self, element: ElementTree.Element) -> None:
        text = self._words(element)
        style = self.styles.get(_value(element, "pPr", "pStyle"), "")
        number = (_value(element, "pPr", "numPr", "numId"), _value(element, "pPr", "numPr", "ilvl") or "0")
        listed = number[0] not in (None, "0") or style.startswith("list")
        if not listed:
            self._count = 0
        if not text:
            return
        if style == "title" or (style == "heading 1" and not self.title and not self.sections[0][1] and len(self.sections) == 1):
            self.title = self.title or text
        elif style.startswith("heading"):
            self.sections.append((text, []))
        elif listed and (number in self.ordered or "number" in style):
            self._count += 1
            self.sections[-1][1].append(Block("step", f"{self._count}. {text}"))
        elif listed:
            self.sections[-1][1].append(Block("item", text))
        else:
            self.sections[-1][1].append(Block("paragraph", text))

    def _table(self, element: ElementTree.Element) -> None:
        self._count = 0
        rows = [
            tuple(" ".join(filter(None, (self._words(p) for p in cell.iter(f"{_W}p")))) for cell in row.findall(f"{_W}tc"))
            for row in element.findall(f"{_W}tr")
        ]
        rows = [r for r in rows if any(r)]
        if not rows:
            return
        head, blocks = rows[0], self.sections[-1][1]
        if len(rows) == 1 or len(head) < 2:
            blocks += [Block("paragraph", " ".join(filter(None, r))) for r in rows]
            return
        blocks.append(Block("header", "", head))
        for row in rows[1:]:
            named = [f"{h}: {c}" for h, c in zip(head[1:], row[1:], strict=False) if c] + [c for c in row[len(head) :] if c]
            blocks.append(Block("row", f"{row[0]}. {'; '.join(named)}.", row))

    def _words(self, element: ElementTree.Element) -> str:
        """The text of a paragraph as it stands on the page: no deleted words, no hidden ones, no field codes."""
        out: list[str] = []
        pending = [element]
        while pending:
            node = pending.pop()
            if node.tag in (f"{_W}del", f"{_W}moveFrom", f"{_W}pPr"):
                continue
            if node.tag == f"{_W}r":
                text = "".join(
                    {f"{_W}t": child.text or "", f"{_W}tab": " ", f"{_W}br": " ", f"{_W}cr": " ", f"{_W}noBreakHyphen": "-"}.get(
                        child.tag, ""
                    )
                    for child in node
                )
                if text.strip() and self._unseen(node):
                    self.hidden.append(text.strip())
                else:
                    out.append(text)
                pending += [c for c in reversed(node) if c.tag not in (f"{_W}t", f"{_W}rPr")]
                continue
            pending += reversed(node)
        return " ".join(visible("".join(out)).split())

    @staticmethod
    def _unseen(run: ElementTree.Element) -> bool:
        style = run.find(f"{_W}rPr")
        if style is None:
            return False
        for name in ("vanish", "webHidden", "specVanish"):
            if (switch := style.find(f"{_W}{name}")) is not None and switch.get(f"{_W}val", "true") not in ("0", "false", "off"):
                return True
        if (size := _value(style, "sz")) and size.isdigit() and int(size) < 8:  # in half points
            return True
        ink = _value(style, "color") or ""
        behind = style.find(f"{_W}shd") is not None or style.find(f"{_W}highlight") is not None
        return not behind and bool(re.fullmatch(r"[0-9A-Fa-f]{6}", ink)) and all(int(ink[n : n + 2], 16) >= 231 for n in (0, 2, 4))


# --- PDF ---------------------------------------------------------------------------------------------------


@dataclass
class _Line:
    page: int
    x: float
    y: float
    size: float
    text: str


_MARK = re.compile(r"^(?:[\u2022\u25cf\u25aa\u25e6\u2023\u2043\u00b7\uf000-\uf0ff]|[-\u2013*](?=\s))\s*")
# What a browser prints on the edge of a page: the date and time, the address, "1/3".
_PRINTED = re.compile(
    r"^\d{1,2}/\d{1,2}/\d{2,4}, \d{1,2}:\d\d(?:\s?[AP]M)?\b|^(?:file|https?)://\S+(?:\s+\d+/\d+)?$|^(?:page )?\d+(?: ?(?:/|of) ?\d+)?$",
    re.I,
)
_NUMBER = re.compile(r"^(\d{1,3})[.)]\s+")


def _pdf(data: bytes) -> Found:
    from pypdf import PdfReader  # only needed here

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ArticleError("This PDF is protected with a password")
    if len(reader.pages) > MAX_PAGES:
        raise ArticleError(f"This PDF has {len(reader.pages)} pages. Up to {MAX_PAGES} can be read; split it by subject")
    lines: list[_Line] = []
    hidden: list[str] = []
    for number, page in enumerate(reader.pages):
        seen, dropped = _lines(page, number)
        lines += seen
        if dropped:
            hidden += [x.text for x in _lines(page, number, unseen=True)[0]]
    lines = [x for x in _without_furniture(lines, len(reader.pages)) if not _PRINTED.match(x.text)]
    found = Found(str((reader.metadata and reader.metadata.title) or ""), flags=_hidden(hidden))
    if not lines:
        return found
    body = Counter()
    for line in lines:
        body[round(line.size, 1)] += len(line.text)
    usual = body.most_common(1)[0][0]
    top = max((x.size for x in lines if x.page == 0), default=usual)
    gaps = [
        a.y - b.y for a, b in zip(lines, lines[1:], strict=False) if a.page == b.page and 0 < a.y - b.y < 4 * usual and a.size == b.size
    ]
    step = statistics.median(gaps) if gaps else usual * 1.2

    margin = min((x.x for x in lines if x.size == usual), default=0.0)
    sections, before, titled = found.sections, None, False
    sections.append(("", []))
    for line in lines:
        large = line.size >= usual * 1.12 and len(line.text) <= 160
        near = before is not None and before.page == line.page and 0 < before.y - line.y <= step * 1.25 + 0.5
        same = before is not None and abs(before.size - line.size) < 0.3
        blocks = sections[-1][1]
        if (
            large
            and line.page == 0
            and line.size == top
            and top > usual * 1.3
            and (not titled or (near and same and not blocks and len(sections) == 1))
        ):
            found.title = f"{found.title} {line.text}" if titled else line.text
            titled = True
        elif large:
            if near and same and not blocks and sections[-1][0]:  # a heading that goes on in the next line
                sections[-1] = (f"{sections[-1][0]} {line.text}", blocks)
            else:
                sections.append((line.text, []))
        elif mark := _MARK.match(line.text):
            blocks.append(Block("item", line.text[mark.end() :]))
        elif number := _NUMBER.match(line.text):
            blocks.append(Block("step", f"{number[1]}. {line.text[number.end() :]}"))
        elif line.x > margin + 8 and near and same and before.text.endswith((".", "!", "?")) and line.text[:1].isupper():
            blocks.append(Block("item", line.text))  # an indented line that starts anew: a list whose bullets are drawings
        elif blocks and same and (near or (before and before.page != line.page and not blocks[-1].text.endswith((".", "!", "?", ":")))):
            last = blocks[-1]
            joined = (
                last.text[:-1] + line.text if re.search(r"[a-z]-$", last.text) and line.text[:1].islower() else f"{last.text} {line.text}"
            )
            blocks[-1] = Block(last.kind, joined)
        else:
            blocks.append(Block("item" if line.x > margin + 8 else "paragraph", line.text))
        before = line
    return found


_SHOWS = {"Tj": 0, "TJ": 0, "'": 0, '"': 2}  # the operators that write text, and which operand holds it


def _lines(page, number: int, unseen: bool = False) -> tuple[list[_Line], bool]:
    """The lines of one page from top to bottom, with the size of their letters. With `unseen`, the words nobody can see
    instead. Also returns whether something was dropped.

    The library hands over text some time after it was written, when color and size may have changed already. So what
    is not wanted is emptied before the library reads it.
    """
    pieces: dict[float, list[tuple[float, float, str]]] = {}
    ink = {"mode": 0, "white": False, "clear": False, "size": 12.0}
    kept: list[dict] = []
    forms: list[tuple[dict, list[dict]]] = []  # what to go back to after a drawing within the page
    box = page.cropbox
    dropped = False

    def before(op, args, cm, tm) -> None:
        nonlocal dropped, kept
        name = op.decode("latin-1") if isinstance(op, bytes) else str(op)
        if name == "q":
            kept.append(dict(ink))
        elif name == "Q" and kept:
            ink.update(kept.pop())
        elif name == "Do":
            forms.append((dict(ink), kept))
            kept = []
        elif name == "Tr" and args:
            ink["mode"] = int(args[0])
        elif name == "Tf" and len(args) > 1:
            ink["size"] = float(args[1])
        elif name == "gs" and args:
            ink["clear"] = _opacity(page, args[0], 0.0 if ink["clear"] else 1.0) < 0.1
        elif name in ("g", "rg", "sc", "scn", "k") and args:
            numbers = [float(a) for a in args if isinstance(a, int | float)]
            if name == "k" or len(numbers) == 4:
                ink["white"] = len(numbers) == 4 and max(numbers) < 0.08
            else:
                ink["white"] = len(numbers) in (1, 3) and min(numbers) > 0.92
        elif name in _SHOWS and len(args) > _SHOWS[name]:
            x, y = _place(cm, tm)
            tiny = abs(ink["size"] * (tm[3] or tm[1] or 1) * (cm[3] or cm[1] or 1)) < 4
            outside = not forms and not (box.left - 2 <= x <= box.right and box.bottom - 2 <= y <= box.top)
            hidden = ink["mode"] in (3, 7) or ink["white"] or ink["clear"] or tiny or outside
            if hidden != unseen:
                args[_SHOWS[name]] = type(args[_SHOWS[name]])()
                dropped = True

    def after(op, args, cm, tm) -> None:
        nonlocal kept
        if op in (b"Do", "Do") and forms:
            state, kept = forms.pop()
            ink.update(state)

    def text(piece: str, cm, tm, font, size) -> None:
        if piece.strip():
            real = abs(float(size or 0) * (tm[3] or tm[1] or 1) * (cm[3] or cm[1] or 1))
            x, y = _place(cm, tm)
            place = next((k for k in pieces if abs(k - y) < max(1.5, real * 0.25)), y)
            pieces.setdefault(place, []).append((x, real, piece))

    page.extract_text(visitor_operand_before=before, visitor_operand_after=after, visitor_text=text)
    out = []
    for y in sorted(pieces, reverse=True):
        parts = pieces[y]
        size = max(parts, key=lambda p: len(p[2]))[1]
        words = " ".join(visible("".join(p[2] for p in parts)).split())
        if words:
            out.append(_Line(number, min(p[0] for p in parts), y, round(size, 1), words))
    return out, dropped


def _place(cm, tm) -> tuple[float, float]:
    return tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5]


def _opacity(page, name, otherwise: float) -> float:
    """How much of the ink arrives on the paper: 0 is glass. `otherwise` if this setting does not say."""
    try:
        return float(page["/Resources"]["/ExtGState"][name].get_object().get("/ca", otherwise))
    except (KeyError, TypeError, ValueError, AttributeError):
        return otherwise


def _without_furniture(lines: list[_Line], pages: int) -> list[_Line]:
    """Without what stands at the same place on most pages: running titles and page numbers."""
    if pages < 3:
        return lines

    def place(line: _Line) -> tuple[int, str]:
        return round(line.y / 4), re.sub(r"\d+", "#", line.text)

    seen = Counter(p for p in {(line.page, place(line)) for line in lines} for p in [p[1]])
    return [line for line in lines if seen[place(line)] < max(3, pages * 0.6)]
