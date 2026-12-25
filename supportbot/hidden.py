"""Decides whether a person who opens an HTML article can see a piece of its text.

Hidden text is how a sentence gets into a bot without anyone noticing it on the page. This reads the
style attributes and the style sheets inside the article. It is not a browser: selectors are matched
by their last part only, and sizes are estimates. Where it cannot tell, it says "hidden", because text
left out by mistake is reported to the people who own the article, and text let in by mistake would be
quoted to customers.

Not seen: external style sheets, scripts, a hidden table column, and text covered by something else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_CSS = 200_000
SMALLEST = 5  # px; a font below this is not meant to be read
FAINTEST = 0.3
CLOSE = 24  # two colors whose channels differ by no more than this look the same
FAR = 500  # px; text moved further than this is off the page

# Page width and height are taken as 800 px, the size of a font as 16 px.
_PX = {"px": 1, "pt": 4 / 3, "pc": 16, "in": 96, "cm": 37.8, "mm": 3.78, "q": 0.95, "em": 16, "rem": 16, "ex": 8, "ch": 8, "lh": 20,
       "%": 8, "vw": 8, "vh": 8, "vmin": 8, "vmax": 8, "": 1}  # fmt: skip
_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?"
_LENGTH = re.compile(rf"(?<![\w#.-])({_NUMBER})(px|pt|pc|in|cm|mm|q|em|rem|ex|ch|lh|%|vw|vh|vmin|vmax)?(?![\w.])")
_NAMED = {"white": (255, 255, 255), "black": (0, 0, 0), "snow": (255, 250, 250), "ivory": (255, 255, 240), "ghostwhite": (248, 248, 255),
          "whitesmoke": (245, 245, 245), "floralwhite": (255, 250, 240), "azure": (240, 255, 255), "mintcream": (245, 255, 250),
          "seashell": (255, 245, 238), "aliceblue": (240, 248, 255), "honeydew": (240, 255, 240)}  # fmt: skip
_MOVES = re.compile(r"left|right|top|bottom|inset(-.*)?|margin(-.*)?|text-indent|translate|transform")
_STATES = re.compile(r"::|:(?:before|after|hover|focus|active|visited|target|checked|first-line|first-letter|placeholder)", re.I)
_NARROW = re.compile(r"\bprint\b|\bspeech\b|width|height|orientation|prefers|resolution|hover|pointer", re.I)

Color = tuple[int, int, int]


def _unescaped(css: str) -> str:
    """CSS as the browser reads it: no comments, and "d\\69splay" written out."""
    css = re.sub(r"/\*(?:[^*]|\*(?!/))*(?:\*/|$)", "", css)

    def one(match: re.Match) -> str:
        code = int(match[1], 16) if match[1] else 0
        return match[2] or (chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else "\ufffd")

    return re.sub(r"\\(?:([0-9a-fA-F]{1,6})\s?|([^\n0-9a-fA-F]))", one, css)


def declarations(style: str) -> dict[str, str]:
    """{property: value} of a style attribute or of the inside of a rule. The last one of a name wins."""
    out: dict[str, str] = {}
    for part in _unescaped(style).lower().split(";"):
        name, colon, value = part.partition(":")
        if colon and value.strip():
            out[name.strip()] = re.sub(r"\s*!\s*important\s*$", "", value.strip())
    return out


def _lengths(value: str, percent: float = _PX["%"]) -> list[float]:
    return [float(n) * (percent if unit == "%" else _PX[unit]) for n, unit in _LENGTH.findall(value)]


def _nothing(value: str, least: float) -> bool:
    """Whether a number, percentage or calculation comes to less than `least`. "calc(0)" does, "var(--x)" is unknown."""
    share = re.fullmatch(rf"({_NUMBER})(%?)", value)
    if share:
        return float(share[1]) / (100 if share[2] else 1) < least
    found = re.findall(_NUMBER, value)
    return bool(found) and value.startswith(("calc", "min", "max", "clamp")) and not any(float(n) for n in found)


def color(value: str) -> tuple[Color, float] | None:
    """(red, green, blue) and opacity, or None for a color this cannot work out."""
    value = value.strip()
    if value == "transparent":
        return (0, 0, 0), 0.0
    if value in _NAMED:
        return _NAMED[value], 1.0
    if match := re.fullmatch(r"#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", value):
        digits = match[1] if len(match[1]) > 4 else "".join(c * 2 for c in match[1])
        channels = [int(digits[n : n + 2], 16) for n in range(0, len(digits), 2)]
        return (channels[0], channels[1], channels[2]), (channels[3] / 255 if len(channels) > 3 else 1.0)
    if match := re.fullmatch(r"(rgb|hsl)a?\(([^()]*)\)", value):
        numbers = [(float(n), p) for n, p in re.findall(rf"({_NUMBER})(%?)", match[2])]
        if len(numbers) < 3:
            return None
        alpha = (numbers[3][0] / (100 if numbers[3][1] else 1)) if len(numbers) > 3 else 1.0
        if match[1] == "hsl":  # only the lightness: it tells black and white, and everything between is visible
            light = round(numbers[2][0] * 2.55)
            return ((light, light, light), alpha) if light < 13 or light > 242 or alpha < FAINTEST else None
        red, green, blue = (round(n * 2.55) if p else round(n) for n, p in numbers[:3])
        return (red, green, blue), alpha
    return None


def backdrop(style: dict[str, str]) -> Color | str | None:
    """The background an element brings: a color, "unknown" for a picture or a gradient, or None for none."""
    value = style.get("background-color") or style.get("background") or ""
    if not value or value in ("none", "transparent", "inherit", "initial", "unset"):
        return None
    for token in re.findall(r"[a-z]+a?\([^()]*\)|#[0-9a-f]+|[a-z]+", value):
        found = color(token)
        if found:
            return found[0] if found[1] >= FAINTEST else None
    return "unknown"


def hides(style: dict[str, str], behind: Color | str | None = None) -> bool:
    """Whether these declarations keep the text of an element out of sight, on this background (white if None)."""
    get = style.get
    if "none" in get("display", "") or get("visibility") in ("hidden", "collapse") or get("content-visibility") == "hidden":
        return True
    if _nothing(get("opacity", "1"), FAINTEST) or _nothing(get("zoom", "1"), FAINTEST) or _nothing(get("scale", "1").split()[0], FAINTEST):
        return True
    if any(
        get(name, "none") not in ("none", "auto")
        for name in ("clip", "clip-path", "mask", "mask-image", "-webkit-mask", "-webkit-mask-image")
    ):
        return True
    if (match := re.search(rf"opacity\(\s*({_NUMBER})(%?)", get("filter", ""))) and float(match[1]) / (100 if match[2] else 1) < FAINTEST:
        return True
    if any(_nothing(n, FAINTEST) for n in re.findall(rf"scale[xy]?\(\s*({_NUMBER}%?)", get("transform", ""))):
        return True
    if _tiny_font(style):
        return True
    for name, value in style.items():
        # A share of the element's own size, as in translateY(-50%), moves it far less than a share of the page.
        size = 1.5 if name in ("transform", "translate") else _PX["%"]
        if _MOVES.fullmatch(name) and any(n >= FAR or n <= -FAR / 5 for n in _lengths(value, size)):
            return True
    cut = " ".join(get(name, "") for name in ("overflow", "overflow-x", "overflow-y"))
    if re.search(r"hidden|clip|scroll|auto", cut):
        if _nothing(get("line-height", "1"), FAINTEST):
            return True
        for name in ("width", "height", "max-width", "max-height", "inline-size", "block-size"):
            if any(n < 4 for n in _lengths(get(name, ""))[:1]):
                return True
    ink = color(get("-webkit-text-fill-color") or get("color") or "")
    if ink:
        paper = backdrop(style) or behind or (255, 255, 255)
        if ink[1] < FAINTEST or (paper != "unknown" and all(abs(a - b) <= CLOSE for a, b in zip(ink[0], paper, strict=True))):
            return True
    return False


def _tiny_font(style: dict[str, str]) -> bool:
    for value in (style.get("font-size", ""), style.get("font", "")):
        sizes = [(float(n), unit) for n, unit in _LENGTH.findall(value)]
        # In "font: 700 16px/1.4 Inter" the size is the first number with a unit; a bare 0 is a size too.
        size = next(((n, u) for n, u in sizes if u or not n), None)
        if size and size[0] * (0.16 if size[1] == "%" else _PX[size[1]]) < SMALLEST:
            return not value.startswith("clamp")
    return False


# --- style sheets ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Selector:
    """The last part of a selector: "nav .menu > li.off" is matched as li.off."""

    tag: str = ""
    classes: frozenset[str] = frozenset()
    id: str = ""
    attributes: tuple[tuple[str, str | None], ...] = ()

    def matches(self, tag: str, attributes: dict[str, str]) -> bool:
        return (
            (not self.tag or self.tag == tag)
            and (not self.id or self.id == attributes.get("id", "").lower())
            and self.classes <= set(attributes.get("class", "").lower().split())
            and all(n in attributes and (v is None or v in attributes[n].lower()) for n, v in self.attributes)
        )


def _selector(text: str) -> _Selector | None:
    if _STATES.search(text):
        return None  # how something looks while the mouse is on it
    text = re.sub(r":(?:is|where|matches|any)\(([^(),]*)\)", r" \1", re.sub(r":not\([^()]*\)", "", text)).strip().lower()
    last = re.split(r"[\s>+~]+(?![^\[]*\])", text)[-1]
    attributes = tuple((n, v if sign else None) for n, sign, v in re.findall(r"\[\s*([\w-]+)\s*([~|^$*]?=)?\s*[\"']?([^\"'\]]*)", last))
    plain = re.sub(r"\[[^\]]*\]|:[\w-]+(?:\([^()]*\))?", "", last)
    tag = re.match(r"[a-z][\w-]*", plain)
    name = re.search(r"#([\w-]+)", plain)
    return _Selector(tag[0] if tag else "", frozenset(re.findall(r"\.([\w-]+)", plain)), name[1] if name else "", attributes)


@dataclass
class StyleSheet:
    rules: list[tuple[_Selector, dict[str, str]]] = field(default_factory=list)

    @classmethod
    def read(cls, css: str) -> StyleSheet:
        sheet = cls()
        text = _unescaped(css[:MAX_CSS])
        # (what stands before the brace, whether the rules in it count, the declarations found so far)
        around: list[tuple[str, bool, list[str]]] = [("", True, [])]
        start = 0
        for match in re.finditer(r"[{};]", text):
            piece, start = text[start : match.start()].strip(), match.end()
            if match[0] == "{":
                counts = around[-1][1] and not (piece.startswith("@") and _NARROW.search(piece))
                around.append((piece, counts, []))
                continue
            if piece:
                around[-1][2].append(piece)
            if match[0] == "}" and len(around) > 1:
                sheet._add(*around.pop())
        around[-1][2].append(text[start:])
        while len(around) > 1:  # a browser closes what was left open
            sheet._add(*around.pop())
        return sheet

    def _add(self, prelude: str, counts: bool, body: list[str]) -> None:
        style = declarations(";".join(body))
        if not counts or not style or prelude.startswith("@"):
            return
        for part in re.split(r",(?![^(]*\))", prelude):
            selector = _selector(part)
            if selector:
                self.rules.append((selector, style))

    def of(self, tag: str, attributes: dict[str, str]) -> list[dict[str, str]]:
        return [style for selector, style in self.rules if selector.matches(tag, attributes)]


def look(tag: str, attributes: dict[str, str], sheet: StyleSheet, behind: Color | str | None) -> tuple[bool, Color | str | None]:
    """(whether the element is hidden, the background its text and its children stand on)"""
    own = declarations(attributes.get("style", ""))
    if "color" in attributes:
        own.setdefault("color", attributes["color"].lower())
    if "bgcolor" in attributes:
        own.setdefault("background-color", attributes["bgcolor"].lower())
    layers = [*sheet.of(tag, attributes), own]
    merged = {name: value for layer in layers for name, value in layer.items()}
    paper = backdrop(merged) or behind
    if "hidden" in attributes or "popover" in attributes or (tag == "dialog" and "open" not in attributes):
        return True, paper
    # A rule that hides counts even if another one shows the element again: which one wins depends on more than this knows.
    ink = {"color", "-webkit-text-fill-color"}
    apart = any(hides({n: v for n, v in layer.items() if n not in ink}) for layer in layers)
    return apart or hides(merged, behind), paper
