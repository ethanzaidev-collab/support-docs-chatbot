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
import math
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
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
# What Word itself understands. A choice that asks for anything else is not drawn: Word draws the fallback.
_WORD_KNOWS = {
    "wps",
    "wpg",
    "wpc",
    "wpi",
    "w14",
    "w15",
    "w16",
    "w16se",
    "w16cid",
    "w16cex",
    "w16sdtdh",
    "wp14",
    "a14",
    "cx",
    "cx1",
    "cx2",
    "aink",
    "am3d",
    "v",
}
_MARKERS = {"white": (255, 255, 255), "black": (0, 0, 0), "yellow": (255, 255, 0), "green": (0, 255, 0), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
            "blue": (0, 0, 255), "red": (255, 0, 0), "darkblue": (0, 0, 128), "darkcyan": (0, 128, 128), "darkgreen": (0, 128, 0),
            "darkmagenta": (128, 0, 128), "darkred": (128, 0, 0), "darkyellow": (128, 128, 0), "darkgray": (128, 128, 128),
            "lightgray": (192, 192, 192)}  # fmt: skip
FAR_LEFT = -5000  # twentieths of a point: three and a half inches to the left of the text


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
    if styles is not None:  # a run looks the way its styles say, unless it says otherwise itself
        reader.looks = {s.get(f"{_W}styleId"): (_value(s, "basedOn"), s.find(f"{_W}rPr")) for s in styles.iter(f"{_W}style")}
        reader.default = styles.find(f"{_W}docDefaults/{_W}rPrDefault/{_W}rPr")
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
        self.looks: dict[str | None, tuple[str | None, ElementTree.Element | None]] = {}
        self.default: ElementTree.Element | None = None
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
        rows = []
        for row in element.findall(f"{_W}tr"):
            height = row.find(f"{_W}trPr/{_W}trHeight")
            if (
                height is not None
                and height.get(f"{_W}hRule") == "exact"
                and (height.get(f"{_W}val") or "").isdigit()
                and int(height.get(f"{_W}val")) < 60
            ):
                self.hidden.append(" ".join(t.text or "" for t in row.iter(f"{_W}t")))  # a row three points high shows nothing
                continue
            rows.append(tuple(" ".join(filter(None, (self._words(p) for p in cell.iter(f"{_W}p")))) for cell in row.findall(f"{_W}tc")))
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
        around = _value(element, "pPr", "pStyle") if element.tag == f"{_W}p" else None
        moved = [element.find(f"{_W}pPr/{_W}ind"), element.find(f"{_W}pPr/{_W}framePr")]
        if any(
            re.fullmatch(r"-\d+", place.get(f"{_W}{name}", "")) and int(place.get(f"{_W}{name}")) <= FAR_LEFT
            for place in moved
            if place is not None
            for name in ("left", "start", "x", "y")
        ):
            self.hidden.append(" ".join(t.text or "" for t in element.iter(f"{_W}t")))  # pushed off the page
            return ""
        while pending:
            node = pending.pop()
            if node.tag in (f"{_W}del", f"{_W}moveFrom", f"{_W}pPr"):
                continue
            if node.tag == f"{_MC}AlternateContent":
                choice, fallback = node.find(f"{_MC}Choice"), node.find(f"{_MC}Fallback")
                drawn = choice is not None and set((choice.get("Requires") or "").split()) <= _WORD_KNOWS
                shown, other = (choice, fallback) if drawn else (fallback, choice)
                if shown is not None:
                    pending.append(shown)
                if not drawn and other is not None:
                    self.hidden.append(" ".join(t.text or "" for t in other.iter(f"{_W}t")))
                continue
            if node.tag == f"{_W}r":
                text = "".join(
                    {f"{_W}t": child.text or "", f"{_W}tab": " ", f"{_W}br": " ", f"{_W}cr": " ", f"{_W}noBreakHyphen": "-"}.get(
                        child.tag, ""
                    )
                    for child in node
                )
                if text.strip() and self._unseen(node, around):
                    self.hidden.append(text.strip())
                else:
                    out.append(text)
                pending += [c for c in reversed(node) if c.tag not in (f"{_W}t", f"{_W}rPr")]
                continue
            pending += reversed(node)
        return " ".join(visible("".join(out)).split())

    def _unseen(self, run: ElementTree.Element, paragraph_style: str | None = None) -> bool:
        """Whether a run cannot be read on the page. What the run does not say about itself, its styles say."""
        layers = [self.default]  # from the weakest to the strongest
        for name in (paragraph_style, _value(run, "rPr", "rStyle")):
            chain = []
            while name in self.looks and len(chain) < 10:
                name, look = self.looks[name]
                chain.append(look)
            layers += reversed(chain)
        layers.append(run.find(f"{_W}rPr"))

        def last(name: str) -> ElementTree.Element | None:
            return next((found for look in reversed(layers) if look is not None and (found := look.find(f"{_W}{name}")) is not None), None)

        for name in ("vanish", "webHidden", "specVanish"):
            if (switch := last(name)) is not None and switch.get(f"{_W}val", "true") not in ("0", "false", "off"):
                return True
        if (size := last("sz")) is not None and size.get(f"{_W}val", "").isdigit() and int(size.get(f"{_W}val")) < 8:  # in half points
            return True
        ink = (found.get(f"{_W}val") or "") if (found := last("color")) is not None else ""
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", ink):
            return False
        paper: tuple[int, ...] | None = (255, 255, 255)
        if (shade := last("shd")) is not None and re.fullmatch(r"[0-9A-Fa-f]{6}", shade.get(f"{_W}fill") or ""):
            paper = tuple(int(shade.get(f"{_W}fill")[n : n + 2], 16) for n in (0, 2, 4))
        if (marker := last("highlight")) is not None and marker.get(f"{_W}val") not in (None, "none"):
            paper = _MARKERS.get(marker.get(f"{_W}val"))  # a marker this does not know: the letters are taken as readable
        return paper is not None and all(abs(int(ink[n : n + 2], 16) - behind) <= 24 for n, behind in zip((0, 2, 4), paper, strict=True))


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
    ink = {"mode": 0, "white": False, "clear": False, "size": 12.0, "squeezed": False, "space": None, "window": None, "pale": False}
    path: dict = {"box": None, "cuts": False}  # the rectangle that was just drawn, and whether it is to cut the page down to it
    layers: list[bool] = []  # for each marked part that is open: whether it lies on a layer that is switched off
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
            setting = _setting(page, "/ExtGState", args[0])
            with contextlib.suppress(KeyError, TypeError, ValueError, IndexError):
                ink["size"] = float(setting["/Font"][1])  # a size can be set here as well
            if str(setting.get("/BM", "")) in ("/Lighten", "/Screen", "/ColorDodge"):
                ink["clear"] = True  # only what is lighter than the paper is drawn, and letters are not
        elif name in ("Tz", "Tc") and args:
            ink["squeezed"] = abs(float(args[0])) < 5 if name == "Tz" else abs(float(args[0])) > 200 or ink["squeezed"]
        elif name == "re" and len(args) == 4:
            x, y, wide, high = (float(a) for a in args)
            corners = [(px * cm[0] + py * cm[2] + cm[4], px * cm[1] + py * cm[3] + cm[5]) for px in (x, x + wide) for py in (y, y + high)]
            path["box"] = (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners))
        elif name in ("m", "l", "c", "v", "y"):
            path["box"] = None  # some other shape: this does not work out what it leaves
        elif name in ("W", "W*"):
            path["cuts"] = True
        elif name in ("n", "f", "F", "f*", "S", "s", "B", "B*", "b", "b*"):
            if path["cuts"] and path["box"]:
                old, new = ink["window"], path["box"]
                ink["window"] = new if not old else (max(old[0], new[0]), max(old[1], new[1]), min(old[2], new[2]), min(old[3], new[3]))
            path.update(box=None, cuts=False)
        elif name in ("G", "RG", "K") and args:  # the color of outlines, for letters that are drawn as outlines only
            numbers = [float(a) for a in args if isinstance(a, int | float)]
            ink["pale"] = (max(numbers) < 0.08) if name == "K" else bool(numbers) and min(numbers) > 0.92
        elif name in ("BDC", "BMC"):
            layers.append(name == "BDC" and len(args) > 1 and str(args[0]) == "/OC" and _switched_off(page, args[1]))
        elif name == "EMC" and layers:
            layers.pop()
        elif name in ("cs", "g", "rg", "k") and args:
            ink["space"] = _color_space(page, args[0]) if name == "cs" else None
        if name in ("g", "rg", "sc", "scn", "k") and args:
            numbers = [float(a) for a in args if isinstance(a, int | float)]
            if name in ("sc", "scn") and ink["space"] == "lab":
                ink["white"] = bool(numbers) and numbers[0] > 95
            elif name in ("sc", "scn") and isinstance(ink["space"], list):
                ink["white"] = bool(numbers) and 0 <= int(numbers[0]) < len(ink["space"]) and min(ink["space"][int(numbers[0])]) > 235
            elif name == "k" or len(numbers) == 4:
                ink["white"] = len(numbers) == 4 and max(numbers) < 0.08
            else:
                ink["white"] = len(numbers) in (1, 3) and min(numbers) > 0.92
        elif name in _SHOWS and len(args) > _SHOWS[name]:
            x, y = _place(cm, tm)
            tiny = abs(ink["size"] * (tm[3] or tm[1] or 1) * (cm[3] or cm[1] or 1)) < 4
            # as wide as it is high, unless the letters are squeezed: then a line is a hair
            across = math.hypot(tm[0] * cm[0] + tm[1] * cm[2], tm[0] * cm[1] + tm[1] * cm[3])
            tiny = tiny or abs(ink["size"] * across) < 1
            outside = not forms and not (box.left - 2 <= x <= box.right and box.bottom - 2 <= y <= box.top)
            window = ink["window"]
            outside = outside or bool(window and not (window[0] - 2 <= x <= window[2] and window[1] - 2 <= y <= window[3]))
            outlined = ink["mode"] in (1, 5) and ink["pale"] or ink["mode"] in (2, 6) and ink["pale"] and ink["white"]
            # inside one "TJ" a number moves the next letters: a very large one moves them off the page
            thrown = name == "TJ" and any(isinstance(part, int | float) and abs(part) > 20_000 for part in args[0])
            hidden = (
                ink["mode"] in (3, 7)
                or ink["white"]
                or ink["clear"]
                or ink["squeezed"]
                or tiny
                or outside
                or any(layers)
                or outlined
                or thrown
            )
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


def _setting(page, kind: str, name) -> dict:
    """One of the page's named settings, or nothing."""
    try:
        found = page["/Resources"][kind][name].get_object()
        return found if hasattr(found, "get") else {}
    except (KeyError, TypeError, AttributeError):
        return {}


def _color_space(page, name) -> str | list[tuple[int, ...]] | None:
    """ "lab" for a space whose first number is lightness, the colors of a palette, or None for the usual ones."""
    try:
        space = page["/Resources"]["/ColorSpace"][name].get_object()
        if str(space[0]) == "/Lab":
            return "lab"
        if str(space[0]) == "/Indexed":
            base, table = str(space[1].get_object() if hasattr(space[1], "get_object") else space[1]), space[3].get_object()
            raw = (
                table.get_data()
                if hasattr(table, "get_data")
                else bytes(table.original_bytes if hasattr(table, "original_bytes") else table)
            )
            step = {"/DeviceRGB": 3, "/DeviceGray": 1}.get(base)
            return [tuple(raw[n : n + step]) for n in range(0, len(raw), step)] if step else None
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        pass
    return None


def _switched_off(page, name) -> bool:
    """Whether a part of the page lies on a layer that the file says is not shown."""
    try:
        layer = page["/Resources"]["/Properties"].raw_get(name)
        off = page.pdf.root_object["/OCProperties"]["/D"].get("/OFF", [])
        return getattr(layer, "idnum", None) in {getattr(o, "idnum", -1) for o in off}
    except (KeyError, TypeError, AttributeError):
        return False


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
