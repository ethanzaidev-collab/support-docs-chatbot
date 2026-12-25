"""Decides whether a person who opens an HTML article can see a piece of its text.

Hidden text is how a sentence gets into a bot without anyone noticing it on the page. This reads the
style attributes and the style sheets inside the article. It is not a browser: selectors are matched
by their last part only, and sizes are estimates. Where it cannot tell, it says "hidden", because text
left out by mistake is reported to the people who own the article, and text let in by mistake would be
quoted to customers.

The reader it stands in for sits at a desk: a screen 1280 px wide and 800 high, light colors, a mouse.

Not seen: external style sheets, scripts, a hidden table column, and text covered by something else.
It knows the ways of hiding that are listed in tests/hiding.py. There are others.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
from dataclasses import dataclass, field
from urllib.parse import unquote, unquote_to_bytes

MAX_CSS = 1_000_000
MAX_WORK = 2_000_000  # rules compared with elements for one page; an article has a few thousand
SMALLEST = 5  # px; a font below this is not meant to be read
FAINTEST = 0.3
CLOSE = 24  # two colors whose channels differ by no more than this look the same
FAR = 500  # px; text moved further than this is off the page
FONT = 16.0  # px, where nothing sets a size
SCREEN = {"width": 1280.0, "height": 800.0}

# Lengths inside the page are estimates: its width and height are taken as 800 px.
_PX = {"px": 1, "pt": 4 / 3, "pc": 16, "in": 96, "cm": 37.8, "mm": 3.78, "q": 0.95, "em": 16, "rem": 16, "ex": 8, "ch": 8, "lh": 20,
       "%": 8, "vw": 8, "vh": 8, "vmin": 8, "vmax": 8, "": 1}  # fmt: skip
_NUMBER = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?"
_LENGTH = re.compile(rf"(?<![\w#.-])({_NUMBER})(px|pt|pc|in|cm|mm|q|em|rem|ex|ch|lh|%|vw|vh|vmin|vmax)?(?![\w.])")
_NAMED = {"white": (255, 255, 255), "black": (0, 0, 0), "snow": (255, 250, 250), "ivory": (255, 255, 240), "ghostwhite": (248, 248, 255),
          "whitesmoke": (245, 245, 245), "floralwhite": (255, 250, 240), "azure": (240, 255, 255), "mintcream": (245, 255, 250),
          "seashell": (255, 245, 238), "aliceblue": (240, 248, 255), "honeydew": (240, 255, 240),
          # what a browser paints with, for a reader with light colors
          "canvas": (255, 255, 255), "field": (255, 255, 255), "highlighttext": (255, 255, 255), "canvastext": (0, 0, 0),
          "fieldtext": (0, 0, 0), "buttontext": (0, 0, 0)}  # fmt: skip
_MOVES = re.compile(r"left|right|top|bottom|inset(-.*)?|margin(-.*)?|text-indent|translate|transform")
_STATES = re.compile(r"::|:(?:before|after|hover|focus|active|visited|target|checked|first-letter|placeholder)", re.I)
_STRING = r"\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.|[^'\\\n])*'?"
_PARTS = re.compile(rf"{_STRING}|[{{}};]")
_ESCAPED = 0xF0000  # ":" in the class name "md\:hidden" is kept apart from the ":" that starts ":hover"
_NAME = r"(?:[\w-]|[\U000F0000-\U000FFFFF])+"
_STAYS = {"display": "none", "visibility": "hidden|collapse", "content-visibility": "hidden"}
_INK = {"color", "-webkit-text-fill-color"}

Color = tuple[int, int, int]


class TooManyRules(ValueError):
    """A page whose style sheet would take minutes to compare with its elements. No article is like that."""


def _kept(char: str) -> str:
    """A character that was written with a backslash: part of a name, whatever it is."""
    return char if char.isalnum() or char in "_-" or ord(char) > 0xFFFF else chr(_ESCAPED + ord(char))


def _named(name: str) -> str:
    return re.sub(r"[^\w-]", lambda m: _kept(m[0]), name)


def _unescaped(css: str) -> str:
    """CSS as the browser reads it: no comments, and "d\\69splay" written out. What stands in quotes is no comment."""
    css = re.sub(rf"({_STRING})|/\*(?:[^*]|\*(?!/))*(?:\*/|$)", lambda m: m[1] or "", css)

    def one(match: re.Match) -> str:
        code = int(match[1], 16) if match[1] else 0
        return _kept(match[2] or (chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else "\ufffd"))

    return re.sub(r"\\(?:([0-9a-fA-F]{1,6})\s?|([^\n0-9a-fA-F]))", one, css)


def _split(text: str):
    """(what stands before, the brace or semicolon that ends it); a brace inside quotes ends nothing."""
    start = 0
    for match in _PARTS.finditer(text):
        if match[0][0] not in "\"'":
            yield text[start : match.start()], match[0]
            start = match.end()
    yield text[start:], ""


def declarations(style: str) -> dict[str, str]:
    """{property: value} of a style attribute or of the inside of a rule. The last one of a name wins,

    except that "display: none" stays: whether a later value is one the browser accepts, this cannot tell.
    """
    out: dict[str, str] = {}
    for part, _ in _split(_unescaped(style).lower()):
        name, colon, value = part.partition(":")
        name, value = name.strip(), re.sub(r"\s*!\s*important\s*$", "", value.strip())
        if colon and value and not (name in _STAYS and re.search(_STAYS[name], out.get(name, ""))):
            out[name] = value
    return out


def data_css(address: str) -> str:
    """The style sheet written into a "data:" address, or nothing."""
    head, comma, body = address.strip().partition(",")
    if not comma or not head.lower().startswith("data:text/css"):
        return ""
    try:
        raw = base64.b64decode(unquote(body)) if head.lower().endswith(";base64") else unquote_to_bytes(body)
    except (ValueError, binascii.Error):
        return ""
    return raw.decode("utf-8", "replace")


def _lengths(value: str, percent: float = _PX["%"]) -> list[float]:
    return [float(n) * (percent if unit == "%" else _PX[unit]) for n, unit in _LENGTH.findall(value)]


def _value(text: str, units: dict[str, float] | None = None) -> float | None:
    """What a number, a length or a calculation comes to, lengths in px. None for what this cannot work out."""
    units = units or _PX
    tokens = re.findall(r"(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?(?:[a-z]+|%)?|[a-z]+|[-+*/(),]", text)
    if "".join(tokens) != "".join(text.split()) or len(tokens) > 200:
        return None
    at = 0

    def peek() -> str:
        return tokens[at] if at < len(tokens) else ""

    def take(expected: str = "") -> str:
        nonlocal at
        token = peek()
        if not token or (expected and token != expected):
            raise ValueError(text)
        at += 1
        return token

    def factor() -> float:
        token = take()
        if token in "+-" and len(token) == 1:
            return factor() * (-1 if token == "-" else 1)
        if token == "(":
            inside = total()
            take(")")
            return inside
        if token in ("calc", "min", "max", "clamp"):
            take("(")
            given = [total()]
            while peek() == ",":
                take()
                given.append(total())
            take(")")
            if token == "clamp" and len(given) == 3:
                return max(given[0], min(given[1], given[2]))
            return {"calc": lambda v: v[0], "min": min, "max": max}[token](given)
        number = re.fullmatch(r"([\d.e+-]+?)([a-z]+|%)?", token)
        if not number or (number[2] or "") not in units:
            raise ValueError(text)
        return float(number[1]) * units[number[2] or ""]

    def product() -> float:
        result = factor()
        while peek() in ("*", "/"):
            result = result * factor() if take() == "*" else result / factor()
        return result

    def total() -> float:
        result = product()
        while peek() in ("+", "-"):
            result = result + product() if take() == "+" else result - product()
        return result

    try:
        result = total()
        return result if at == len(tokens) else None
    except (ValueError, ZeroDivisionError, RecursionError, OverflowError):
        return None


_SHARE = {**dict.fromkeys(_PX, math.nan), "": 1.0, "%": 0.01}


def _nothing(value: str, least: float) -> bool:
    """Whether a number, percentage or calculation comes to less than `least`. "calc(0)" does, an unknown word does not."""
    number = _value(value, _SHARE)
    if number is not None and not math.isnan(number):
        return number < least
    found = re.findall(_NUMBER, value)
    return bool(found) and value.startswith(("calc", "min", "max", "clamp")) and not any(float(n) for n in found)


def _share(value: str) -> float:
    """A number or percentage as a number, 1 for what this cannot work out."""
    number = _value(value, _SHARE)
    return 1.0 if number is None or math.isnan(number) else number


def _arguments(text: str) -> list[str]:
    """The parts between the commas that stand outside brackets."""
    parts, depth, start = [], 0, 0
    for n, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if char == "," and depth == 0:
            parts.append(text[start:n])
            start = n + 1
    return [*parts, text[start:]]


def _gray(light: float, vivid: bool, alpha: float) -> tuple[Color, float] | None:
    """Only the lightness: it tells black and white, and everything between is visible."""
    shade = max(0, min(255, round(light * 255)))
    return ((shade, shade, shade), alpha) if shade < 13 or (shade > 242 and not vivid) or alpha < FAINTEST else None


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
    match = re.fullmatch(r"([a-z-]+)\((.*)\)", value, re.S)
    if not match:
        return None
    kind, inside = match[1].removesuffix("a") if match[1] in ("rgba", "hsla") else match[1], match[2]
    if kind == "color-mix":
        return _mixed(inside)
    if "(" in inside or "from" in inside.split():
        return None
    main, slash, last = inside.partition("/")
    numbers = [(float(n), p) for n, p in re.findall(rf"({_NUMBER})(%?)", main)]
    faint = [(float(n), p) for n, p in re.findall(rf"({_NUMBER})(%?)", last)] if slash else numbers[3:4]
    alpha = faint[0][0] / (100 if faint[0][1] else 1) if faint else 1.0
    if len(numbers) < 3:
        return None
    (a, a_share), (b, b_share), (c, c_share) = numbers[:3]
    if kind == "rgb":
        red, green, blue = (round(n * 2.55) if p else round(n) for n, p in numbers[:3])
        return (red, green, blue), alpha
    if kind == "hsl":
        return _gray(c / 100, False, alpha)
    if kind == "hwb":
        white, black = b / 100, c / 100
        if white + black >= 1:
            return _gray(white / (white + black), False, alpha)
        return _gray(max(white, min(1 - black, 0.5)), white < 0.9, alpha) if white > 0.9 or black > 0.9 else None
    if kind in ("lab", "lch"):
        return _gray(a / 100, (max(abs(b), abs(c)) if kind == "lab" else b) * (1.25 if b_share else 1) > 10 and a < 99.5, alpha)
    if kind in ("oklab", "oklch"):
        light = a / 100 if a_share else a
        return _gray(light, (max(abs(b), abs(c)) if kind == "oklab" else b) * (0.004 if b_share else 1) > 0.03 and light < 0.995, alpha)
    if kind == "color" and re.match(r"\s*(?:srgb|srgb-linear|display-p3|a98-rgb|rec2020)\b", main):
        red, green, blue = (max(0, min(255, round(n * 2.55 if p else n * 255))) for n, p in numbers[:3])
        return (red, green, blue), alpha
    return None


def _mixed(inside: str) -> tuple[Color, float] | None:
    """color-mix(in srgb, white 30%, #eee): the two colors, each with its share."""
    parts = _arguments(inside)
    if len(parts) != 3:
        return None
    found = []
    for part in parts[1:]:
        match = re.fullmatch(rf"\s*(?:({_NUMBER})%\s+)?(.*?)(?:\s+({_NUMBER})%)?\s*", part, re.S)
        ink = color(match[2]) if match else None
        if not ink:
            return None
        share = match[1] or match[3]
        found.append((ink, float(share) / 100 if share else None))
    (first, one), (second, two) = found
    one, two = (
        (one if one is not None else 1 - (two if two is not None else 0.5)),
        (two if two is not None else 1 - (one if one is not None else 0.5)),
    )
    if one + two <= 0:
        return None
    one, two = one / (one + two), two / (one + two)
    return tuple(round(x * one + y * two) for x, y in zip(first[0], second[0], strict=True)), first[1] * one + second[1] * two  # type: ignore[return-value]


_COLOR_TOKEN = re.compile(r"#[0-9a-f]{3,8}\b|\b[a-z-]+\((?:[^()]|\([^()]*\))*\)|\b[a-z]+\b")
_GRADIENT_WORDS = re.compile(
    r"\b(?:to|top|bottom|left|right|at|center|circle|ellipse|closest|farthest|side|corner|in|from|deg|turn|rad|grad|px|em|rem)\b"
)


def backdrop(style: dict[str, str]) -> Color | str | None:
    """The background an element brings: a color, "unknown" for a picture or a gradient, or None for none."""
    value = style.get("background-color") or style.get("background") or ""
    if not value or value in ("none", "transparent", "inherit", "initial", "unset"):
        return None
    if "url(" in value:
        return "unknown"
    if match := re.search(r"gradient\((.*)\)", value, re.S):  # one color from end to end is a color
        stops = [color(token) for token in _COLOR_TOKEN.findall(_GRADIENT_WORDS.sub(" ", match[1]))]
        same = stops and all(
            s and s[1] >= FAINTEST and all(abs(x - y) <= CLOSE for x, y in zip(s[0], stops[0][0], strict=True)) for s in stops
        )
        return stops[0][0] if same else "unknown"
    for token in _COLOR_TOKEN.findall(value):
        found = color(token)
        if found:
            return found[0] if found[1] >= FAINTEST else None
    return "unknown"


def _angle(text: str) -> float | None:
    """Degrees."""
    match = re.fullmatch(rf"\s*({_NUMBER})(deg|turn|rad|grad)?\s*", text)
    return float(match[1]) * {"deg": 1, "turn": 360, "rad": 180 / math.pi, "grad": 0.9, None: 1}[match[2]] if match else None


def _edge_on(style: dict[str, str]) -> bool:
    """Turned so far that the reader looks at its edge, or at its back when the back is not drawn."""
    turns = re.findall(r"rotate([xy])\(([^()]*)\)", style.get("transform", ""))
    if match := re.fullmatch(r"\s*([xy])\s+(\S+)\s*|\s*(\S+)\s+([xy])\s*", style.get("rotate", "")):
        turns.append((match[1] or match[4], match[2] or match[3]))
    for _, text in turns:
        angle = _angle(text)
        if angle is not None:
            facing = math.cos(math.radians(angle))
            if abs(facing) < FAINTEST or (facing < 0 and style.get("backface-visibility") == "hidden"):
                return True
    for numbers in re.findall(r"matrix\(([^()]*)\)", style.get("transform", "")):
        found = [float(n) for n in re.findall(_NUMBER, numbers)]
        if len(found) == 6 and abs(found[0] * found[3] - found[1] * found[2]) < FAINTEST**2:
            return True
    return False


def _effects(ink: Color, filters: str) -> Color:
    """A color after "filter: invert(1) brightness(2)"."""
    for name, number, share in re.findall(rf"(invert|brightness|contrast)\(\s*({_NUMBER})?(%?)", filters):
        x = float(number) / (100 if share else 1) if number else 1.0
        if name == "invert":
            ink = tuple(c * (1 - min(x, 1)) + (255 - c) * min(x, 1) for c in ink)  # type: ignore[assignment]
        elif name == "brightness":
            ink = tuple(c * x for c in ink)  # type: ignore[assignment]
        else:
            ink = tuple((c - 127.5) * x + 127.5 for c in ink)  # type: ignore[assignment]
    return tuple(max(0, min(255, round(c))) for c in ink)  # type: ignore[return-value]


def hides(style: dict[str, str], behind: Color | str | None = None, inherited: Color | None = None, colors: bool = True) -> bool:
    """Whether these declarations keep the text of an element out of sight, on this background (white if None).

    `inherited` is the color of the letters where these declarations do not set one.
    """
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
    effects = get("filter", "")
    if (match := re.search(rf"opacity\(\s*({_NUMBER})(%?)", effects)) and float(match[1]) / (100 if match[2] else 1) < FAINTEST:
        return True
    if (match := re.search(r"blur\(([^()]*)\)", effects)) and any(n >= 8 for n in _lengths(match[1])):
        return True
    if any(_nothing(n, FAINTEST) for n in re.findall(rf"scale(?:[xy]|3d)?\(\s*({_NUMBER}%?)", get("transform", ""))) or _edge_on(style):
        return True
    for name, value in style.items():
        # A share of the element's own size, as in translateY(-50%), moves it far less than a share of the page.
        size = 1.5 if name in ("transform", "translate") else _PX["%"]
        if _MOVES.fullmatch(name) and any(n >= FAR or n <= -FAR / 5 for n in _lengths(value, size)):
            return True
    if get("position") == "fixed" and any(
        n <= -30 for name in ("top", "left", "right", "bottom", "inset") for n in _lengths(get(name, ""))
    ):
        return True  # fixed to the window, and above or beside it
    cut = " ".join(get(name, "") for name in ("overflow", "overflow-x", "overflow-y", "overflow-block", "overflow-inline", "contain"))
    if re.search(r"hidden|clip|scroll|auto|overlay|paint|strict|content", cut):
        if _nothing(get("line-height", "1"), FAINTEST):
            return True
        for name in ("width", "height", "max-width", "max-height", "inline-size", "block-size", "max-inline-size", "max-block-size"):
            if any(n < 4 for n in _lengths(get(name, ""))[:1]):
                return True
    if not colors:  # one rule of several: the color of the letters is judged once all of them are known
        return False
    ink = color(get("-webkit-text-fill-color") or get("color") or "")
    own = backdrop(style)
    if not ink and (own or re.search(r"invert|brightness|contrast", effects)):
        ink = (inherited or (0, 0, 0)), 1.0  # letters are dark where nothing says otherwise
    if ink:
        paper = own or behind or (255, 255, 255)
        if ink[1] < FAINTEST:
            return True
        if paper != "unknown":
            letters = _effects(ink[0], effects)
            if own:
                paper = _effects(paper, effects)  # type: ignore[arg-type]
            if all(abs(a - b) <= CLOSE for a, b in zip(letters, paper, strict=True)):
                return True
    return False


def _font(style: dict[str, str], around: float) -> float:
    """The size of the letters in px, where the element around them has `around`."""
    units = {**_PX, "em": around, "%": around / 100}
    for value in (style.get("font-size", ""), style.get("font", "")):
        if value.startswith(("calc", "min", "max", "clamp")):
            worked = _value(value, units)
            if worked is not None:
                return worked
        # In "font: 700 16px/1.4 Inter" the size is the first number with a unit; a bare 0 is a size too.
        size = next(((float(n), u) for n, u in _LENGTH.findall(value) if u or not float(n)), None)
        if size:
            return size[0] * units[size[1]]
    return around


# --- style sheets ----------------------------------------------------------------------------------------


def _feature(text: str) -> bool:
    """One condition of a media query, such as "min-width: 600px" or "width >= 600px"."""
    text = text.strip().strip("()").strip()
    size = "|".join(SCREEN)
    if match := re.fullmatch(rf"(?:(.+?)\s*(<=?|>=?|=)\s*)?(?:device-)?({size})(?:\s*(<=?|>=?|=)\s*(.+))?", text):
        have = SCREEN[match[3]]
        tests = []
        if match[1]:  # "400px <= width" reads the other way round
            tests.append(({"<": ">", "<=": ">=", ">": "<", ">=": "<=", "=": "="}[match[2]], match[1]))
        if match[5]:
            tests.append((match[4], match[5]))
        for sign, value in tests:
            wanted = _value(value)
            if wanted is None:
                return True
            if not {"<": have < wanted, "<=": have <= wanted, ">": have > wanted, ">=": have >= wanted, "=": have == wanted}[sign]:
                return False
        return True
    name, colon, value = (part.strip() for part in text.partition(":"))
    if match := re.fullmatch(rf"(min|max)-(?:device-)?({size})", name):
        wanted = _value(value)
        return wanted is None or (SCREEN[match[2]] >= wanted if match[1] == "min" else SCREEN[match[2]] <= wanted)
    if match := re.fullmatch(r"(min-|max-)?resolution", name):
        dots = re.fullmatch(rf"({_NUMBER})(dpi|dpcm|dppx|x)", value)
        if not dots:
            return True
        wanted = float(dots[1]) * {"dpi": 1, "dpcm": 2.54, "dppx": 96, "x": 96}[dots[2]]
        return wanted <= 96 if match[1] == "min-" else wanted >= 96 if match[1] == "max-" else wanted == 96
    here = {"orientation": "landscape", "prefers-color-scheme": "light", "prefers-reduced-motion": "no-preference", "hover": "hover",
            "any-hover": "hover", "pointer": "fine", "any-pointer": "fine", "prefers-contrast": "no-preference", "forced-colors": "none",
            "scripting": "enabled", "display-mode": "browser", "monochrome": "0", "update": "fast"}  # fmt: skip
    if name in here:
        return value == here[name] if colon else here[name] not in ("none", "0")
    return True  # nothing this knows: the rules inside count


def _media(query: str) -> bool:
    """Whether a media query holds for the reader at the desk."""

    def one(text: str) -> bool:
        text = text.strip()
        opposite = text.startswith("not ") or text.startswith("not(")
        text = re.sub(r"^(?:not|only)\b\s*", "", text)
        holds = any(
            all(
                _feature(part) if part.strip().startswith("(") else part.strip() in ("all", "screen", "")
                for part in re.split(r"\band\b", choice)
            )
            for choice in re.split(r"\bor\b", text)
        )
        return holds != opposite

    return not query.strip() or any(one(part) for part in _arguments(query))


def _applies(prelude: str) -> bool:
    """Whether the rules inside a block count. A block for printers does not, one for narrow screens does not either."""
    match = re.match(r"@([\w-]+)\s*(.*)", prelude, re.S)
    if not match:
        return True
    name = match[1].lower()
    if name == "container":  # how wide the element around it is, this does not know: the page is the nearest guess
        return _media(match[2][match[2].find("(") :].lower()) if "(" in match[2] else True
    return _media(match[2].lower()) if name == "media" else name != "starting-style"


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
            and (not self.id or self.id == _named(attributes.get("id", "").lower()))
            and self.classes <= {_named(name) for name in attributes.get("class", "").lower().split()}
            and all(n in attributes and (v is None or v in attributes[n].lower()) for n, v in self.attributes)
        )


def _selectors(text: str, depth: int = 0) -> list[_Selector]:
    text = re.sub(r"::?first-line\b", "", re.sub(r":not\((?:[^()]|\([^()]*\))*\)", "", text))  # a short text is all first line
    if (match := re.search(r":(?:is|where|matches|any)\(([^()]*)\)", text)) and depth < 4:
        return [
            s
            for choice in match[1].split(",")[:20]
            for s in _selectors(f"{text[: match.start()]} {choice} {text[match.end() :]}", depth + 1)
        ]
    if _STATES.search(text):
        return []  # how something looks while the mouse is on it
    last = re.split(r"[\s>+~]+(?![^\[]*\])", text.strip().lower())[-1]
    attributes = tuple((n, v if sign else None) for n, sign, v in re.findall(r"\[\s*([\w-]+)\s*([~|^$*]?=)?\s*[\"']?([^\"'\]]*)", last))
    plain = re.sub(r"\[[^\]]*\]|:[\w-]+(?:\([^()]*\))?", "", last)
    tag = re.match(r"[a-z][\w-]*", plain)
    name = re.search(rf"#({_NAME})", plain)
    return [_Selector(tag[0] if tag else "", frozenset(re.findall(rf"\.({_NAME})", plain)), name[1] if name else "", attributes)]


@dataclass
class StyleSheet:
    rules: list[tuple[_Selector, dict[str, str]]] = field(default_factory=list)
    ends: dict[str, dict[str, str]] = field(default_factory=dict)  # how each animation leaves an element
    work: int = 0
    _places: dict[tuple[str, str], list[int]] = field(default_factory=dict)
    _sorted: int = 0  # how many of the rules are in _places
    _hiding: dict[int, bool] = field(default_factory=dict)

    def hiding(self, style: dict[str, str]) -> bool:
        """Whether one of the sheet's rules hides, whatever stands in the others. Asked once for each rule."""
        if id(style) not in self._hiding:
            self._hiding[id(style)] = hides(style, colors=False)
        return self._hiding[id(style)]

    @classmethod
    def read(cls, css: str) -> StyleSheet:
        sheet = cls()
        css = re.sub(r"@import\s+(?:url\(\s*)?[\"']?(data:[^\"')\s]+)[\"']?\s*\)?[^;{}]*;?", lambda m: data_css(m[1]), css, flags=re.I)
        text = _unescaped(css)
        if len(text) > MAX_CSS:
            raise TooManyRules
        # (what stands before the brace, whether the rules in it count, the declarations found so far)
        around: list[tuple[str, bool, list[str]]] = [("", True, [])]
        for piece, end in _split(text):
            piece = piece.strip()
            if end == "{":
                around.append((piece, around[-1][1] and _applies(piece), []))
                continue
            if piece:
                around[-1][2].append(piece)
            if end == "}" and len(around) > 1:
                sheet._add(*around.pop(), inside=around[-1][0])
        while len(around) > 1:  # a browser closes what was left open
            sheet._add(*around.pop(), inside=around[-1][0])
        return sheet

    def _add(self, prelude: str, counts: bool, body: list[str], inside: str = "") -> None:
        style = declarations(";".join(body))
        if not counts or not style:
            return
        if re.match(r"@(?:-\w+-)?keyframes\b", inside, re.I):
            if re.search(r"\bto\b|100%", prelude, re.I):
                self.ends.setdefault(inside.split()[-1].lower(), {}).update(style)
            return
        if prelude.startswith("@"):
            return
        for part in _arguments(prelude):
            self.rules.extend((selector, style) for selector in _selectors(part))

    def of(self, tag: str, attributes: dict[str, str]) -> list[dict[str, str]]:
        """The declarations of every rule for this element, in the order of the sheet."""
        for n in range(self._sorted, len(self.rules)):  # each rule is filed under one thing an element must have
            selector = self.rules[n][0]
            key = ("#", selector.id) if selector.id else (".", min(selector.classes)) if selector.classes else ("", selector.tag)
            self._places.setdefault(key, []).append(n)
        self._sorted = len(self.rules)
        names = {_named(name) for name in attributes.get("class", "").lower().split()}
        keys = [("", ""), ("", tag), ("#", _named(attributes.get("id", "").lower())), *((".", name) for name in names)]
        possible = sorted({n for key in keys for n in self._places.get(key, ())})
        self.work += len(possible)
        if self.work > MAX_WORK:
            raise TooManyRules
        return [self.rules[n][1] for n in possible if self.rules[n][0].matches(tag, attributes)]


@dataclass(frozen=True)
class Given:
    """What an element has from the elements around it."""

    paper: Color | str | None = None  # the background its text stands on
    ink: Color | None = None  # the color of its letters, if anything set one
    opacity: float = 1.0
    size: float = FONT
    zoom: float = 1.0
    variables: dict[str, str] = field(default_factory=dict)


_VARIABLE = re.compile(r"var\(\s*(--[^\s,()]+)\s*(?:,((?:[^()]|\([^()]*\))*))?\)")


def _resolved(style: dict[str, str], variables: dict[str, str]) -> dict[str, str]:
    """The declarations with "var(--x)" written out. One that names nothing is no declaration to a browser."""
    if not any("var(" in value for value in style.values()):
        return style
    out = {}
    for name, value in style.items():
        for _ in range(8):
            if "var(" not in value:
                break
            value = _VARIABLE.sub(lambda m: variables.get(m[1]) or (m[2] or "").strip() or "\0", value)
        if "\0" not in value and "var(" not in value:
            out[name] = value
    return out


def look(tag: str, attributes: dict[str, str], sheet: StyleSheet, around: Given | None = None) -> tuple[bool, Given]:
    """(whether the element is hidden, what its text and the elements inside it have from it)"""
    around = around or Given()
    own = declarations(attributes.get("style", ""))
    for name, means in (("color", "color"), ("text", "color"), ("bgcolor", "background-color")):
        if name in attributes and (name != "text" or tag == "body"):
            own.setdefault(means, attributes[name].lower())
    found = sheet.of(tag, attributes)
    plain = "hidden" in attributes or "popover" in attributes or (tag == "dialog" and "open" not in attributes)
    plain = plain or (tag == "marquee" and any(attributes.get(name, "").strip() in ("0", "1", "2", "3") for name in ("height", "width")))
    if plain or not (found or own):  # most elements have no style of their own
        return plain, around
    # A rule that hides counts even if another one shows the element again: which one wins depends on more than this knows.
    apart = any(sheet.hiding(style) for style in found) or hides(own, colors=False)
    layers = [*found, own]
    variables = around.variables
    if new := {name: value for layer in layers for name, value in layer.items() if name.startswith("--")}:
        variables = {**variables, **new}
    layers = [_resolved(layer, variables) for layer in layers]
    merged = {name: value for layer in layers for name, value in layer.items()}
    letters = color(merged.get("-webkit-text-fill-color") or merged.get("color") or "")
    scale = [float(n) for n in re.findall(rf"scale\(\s*({_NUMBER})\s*[,)]", merged.get("transform", ""))]
    given = Given(
        paper=backdrop(merged) or around.paper,
        ink=letters[0] if letters else around.ink,
        opacity=around.opacity * min(1.0, max(0.0, _share(merged.get("opacity", "1")))),
        size=_font(merged, around.size),
        zoom=around.zoom * abs(_share(merged.get("zoom", "1")) * _share(merged.get("scale", "1").split()[0]) * math.prod(scale)),
        variables=variables,
    )
    ends = [
        sheet.ends[name]
        for name in re.findall(r"[\w-]+", f"{merged.get('animation-name', '')} {merged.get('animation', '')}")
        if name in sheet.ends
    ]
    gone = any(hides(end, colors=False) for end in ends)
    faint = given.opacity < FAINTEST or given.size * given.zoom < SMALLEST
    return apart or gone or faint or hides(merged, around.paper, around.ink), given
