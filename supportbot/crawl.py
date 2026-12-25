"""Reading the help pages of a website, so that nobody has to copy them over by hand.

It starts at one address and follows links on the same site, below that address. It obeys robots.txt,
says who it is, and stops at a number of pages and after a time.

The address comes from an administrator, but the pages come from anywhere, and a server that fetches
addresses for others is a door into the network it stands in. So the name is looked up once, every
address behind it has to be a public one, and the connection goes to exactly that address.
"""

from __future__ import annotations

import contextlib
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import zlib
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

from .documents import ArticleError
from .files import Found, read_text

AGENT_NAME = "support-docs-chatbot"
MAX_PAGES = 150
MAX_PAGE = 2_000_000
MAX_SECONDS = 60
AT_ONCE = 6
TIMEOUT = 10.0
MAX_WAIT = 20.0  # for one page


class Refused(ArticleError):
    """An address this does not go to, or an answer it does not read."""


@dataclass(frozen=True)
class Page:
    url: str
    status: int
    kind: str
    body: bytes
    changed: str = ""  # Last-Modified, as a date
    location: str = ""


Fetch = Callable[[str], Page]


# --- one request -------------------------------------------------------------------------------------------


# Public addresses are all in here. Outside of it, 64:ff9b::/96 and others stand for IPv4 addresses, private ones included.
_PUBLIC_V6 = ipaddress.ip_network("2000::/3")


def _addresses(host: str, port: int, private: bool) -> list[str]:
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise Refused(f"There is no website at {host}") from None
    for address in found:
        ip = ipaddress.ip_address(address.partition("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        inside = not ip.is_global or ip.is_multicast or (ip.version == 6 and ip not in _PUBLIC_V6)
        # 6to4 and Teredo addresses carry an IPv4 address inside. Older versions of Python call them public.
        inside = inside or (ip.version == 6 and bool(ip.sixtofour or ip.teredo))
        if inside and not private:
            raise Refused(f"{host} is an address inside a private network. Set READ_PRIVATE_SITES=on to allow that")
    return sorted(found, key=lambda a: ":" in a)


def fetch(url: str, private: bool = False) -> Page:
    """One GET. Redirects are returned, not followed: where they lead has to pass the same questions."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise Refused("The address has to start with https:// or http://")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise Refused("This is not a web address") from None
    if port not in (80, 443) and not private:
        raise Refused("Only websites on the usual ports can be read")
    problem = ""
    for address in _addresses(parts.hostname, port, private)[:3]:
        try:
            return _get(url, address, port)
        except (OSError, http.client.HTTPException) as error:
            problem = type(error).__name__
    raise Refused(f"{parts.hostname} could not be read ({problem})")


def _get(url: str, address: str, port: int) -> Page:
    """The request itself, to an address that was looked at before."""
    parts = urlsplit(url)
    host, late = parts.hostname or "", threading.Event()
    sock = socket.create_connection((address, port), TIMEOUT)

    def stop() -> None:
        late.set()
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)

    # TIMEOUT is for each piece. A server that sends a byte now and then would never exceed it.
    timer = threading.Timer(MAX_WAIT, stop)
    timer.daemon = True
    timer.start()
    connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
    try:
        if parts.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
            sock.do_handshake()
        connection.sock = sock
        name = f"[{host}]" if ":" in host else host
        headers = {"Host": name if port in (80, 443) else f"{name}:{port}", "User-Agent": AGENT_NAME, "Accept": "text/html,*/*;q=0.5",
                   "Accept-Encoding": "identity"}  # fmt: skip
        connection.request("GET", urlunsplit(("", "", _path(parts.path) or "/", _path(parts.query), "")), headers=headers)
        answer = connection.getresponse()
        body = b"" if 300 <= answer.status < 400 else _unpacked(answer.read(MAX_PAGE + 1), answer.getheader("Content-Encoding") or "")
        if len(body) > MAX_PAGE:
            raise Refused(f"{url} is larger than {MAX_PAGE // 1_000_000} MB")
        if late.is_set():
            raise TimeoutError
        return Page(url, answer.status, (answer.getheader("Content-Type") or "").lower(), body, _date(answer.getheader("Last-Modified")),
                    answer.getheader("Location") or "")  # fmt: skip
    except (OSError, http.client.HTTPException, Refused):
        if late.is_set():
            raise Refused(f"{url} took longer than {MAX_WAIT:.0f} seconds") from None
        raise
    finally:
        timer.cancel()
        connection.close()
        sock.close()


def _unpacked(body: bytes, how: str) -> bytes:
    """Some servers compress a page although they were asked not to."""
    how = how.strip().lower()
    if how in ("", "identity") or not body:
        return body
    if how not in ("gzip", "x-gzip", "deflate"):
        raise Refused("The website sends its pages compressed in a way that can't be read here")
    try:
        return zlib.decompressobj(zlib.MAX_WBITS | 32).decompress(body, MAX_PAGE + 1)
    except zlib.error:
        raise Refused("The website sent a page that can't be unpacked") from None


def _path(text: str) -> str:
    """Letters that may not stand in a request line, written as %XX. What is written so already stays."""
    return re.sub(r"[^!-~]|[\"<>\\^`{|}]", lambda m: "".join(f"%{b:02X}" for b in m[0].encode()), text)


def _date(header: str | None) -> str:
    try:
        return parsedate_to_datetime(header or "").date().isoformat()
    except (ValueError, TypeError):
        return ""


# --- one page ----------------------------------------------------------------------------------------------

_FURNITURE = {"nav", "aside", "form", "button", "dialog", "footer"}
_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


@dataclass
class _Parts(HTMLParser):
    """Where the text of a page is, and where it is only the frame around the text. Also collects links and dates."""

    links: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    title: str = ""
    heading: str = ""

    def __post_init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cuts: list[tuple[int, int]] = []
        self.mains: list[tuple[int, int]] = []
        self.base = ""
        self.canonical = ""
        self._starts: list[int] = []
        self._open: list[tuple[str, int, str]] = []  # tag, where it starts, what it is: "main", "cut" or nothing
        self._style = self._in_title = self._in_heading = False

    def read(self, html: str) -> _Parts:
        self._starts = [0, *(m.end() for m in re.finditer("\n", html))]
        self._end = len(html)
        self.feed(html)
        self.close()
        while self._open:  # what was never closed ends with the page
            self._shut(len(html))
        return self

    def _here(self) -> int:
        line, column = self.getpos()
        return self._starts[min(line - 1, len(self._starts) - 1)] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in reversed(attrs)}
        if tag == "a" and values.get("href") and "nofollow" not in values.get("rel", ""):
            self.links.append(values["href"])
        elif tag == "base":
            self.base = self.base or values.get("href", "")
        elif tag == "link" and values.get("rel", "").lower() == "canonical":
            self.canonical = values.get("href", "")
        elif tag == "meta" and (values.get("property") or values.get("name") or "").lower() in (
            "article:modified_time",
            "last-modified",
            "updated",
        ):
            self.dates.insert(0, values.get("content", ""))
        elif tag == "time" and values.get("datetime"):
            self.dates.append(values["datetime"])
        self._style, self._in_title = tag == "style", tag == "title"
        self._in_heading = self._in_heading or (tag == "h1" and not self.heading)
        if tag in _VOID:
            return
        inside = any(kind == "main" for _, _, kind in self._open)
        role = values.get("role", "").lower()
        kind = ""
        if tag == "main" or role == "main" or (tag == "article" and not inside):
            kind = "main"
        elif tag in _FURNITURE or role in _ROLES or (tag == "header" and not inside):
            kind = "cut"
        self._open.append((tag, self._here(), kind))

    def handle_endtag(self, tag: str) -> None:
        self._style = self._in_title = False
        self._in_heading = self._in_heading and tag != "h1"
        if not any(t == tag for t, _, _ in self._open[-60:]):
            return
        end = self._here() + len(tag) + 3
        while self._shut(end) != tag:
            pass

    def _shut(self, end: int) -> str:
        tag, start, kind = self._open.pop()
        if kind:
            (self.mains if kind == "main" else self.cuts).append((start, end))
        return tag

    def handle_data(self, data: str) -> None:
        if self._style:
            self.styles.append(data)
        elif self._in_title:
            self.title += data
        elif self._in_heading:
            self.heading += data


def read_page(html: str) -> tuple[Found, _Parts]:
    """The text of a page without the menus around it. Style sheets stay, because they say what is hidden."""
    parts = _Parts().read(html)
    ranges = _largest(parts.mains) or [(0, len(html))]
    out = []
    for start, end in ranges:
        at = start
        for a, b in sorted(parts.cuts):
            if a >= end or b <= at or (a <= start and b >= end):
                continue
            out.append(html[at : max(at, a)])
            at = max(at, b)
        out.append(html[at:end])
    title = " ".join(parts.heading.split()) or re.split(r"\s+[|\u2013\u2014\u00b7-]\s+", " ".join(parts.title.split()))[0]
    styles = "".join(f"<style>{s}</style>" for s in parts.styles)
    escaped = title.replace("&", "&amp;").replace("<", "&lt;")
    return read_text(f"<title>{escaped or 'Untitled import'}</title>{styles}{''.join(out)}", "html"), parts


def _largest(mains: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The outermost ones, in the order of the page: a list of articles is several, a main with an article in it is one."""
    outer = [m for m in mains if not any(o != m and o[0] <= m[0] and m[1] <= o[1] for o in mains)]
    return sorted(outer)


# --- a site ------------------------------------------------------------------------------------------------


@dataclass
class Visit:
    pages: list[tuple[str, Found, str]] = field(default_factory=list)  # address, text, date
    skipped: dict[str, str] = field(default_factory=dict)
    stopped: str = ""  # why there may be more pages than were read


def _tidy(url: str) -> str:
    parts = urlsplit(urldefrag(url)[0])
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/", parts.query, ""))


def _site(url: str) -> tuple[str, str]:
    """www.shop.example and shop.example are one site, and so are its http and https addresses."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    return host, "" if parts.port in (None, 80, 443) else str(parts.port)


_NOT_PAGES = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|ico|css|js|json|xml|zip|gz|mp4|mp3|webm|woff2?|exe|dmg|docx?|xlsx?|pptx?|pdf)$", re.I)


def _under(path: str, folder: str) -> bool:
    """Whether a path lies in a folder: /help/billing lies under /help, /helpdesk-internal does not."""
    return path == folder or path.startswith(folder if folder.endswith("/") else f"{folder}/")


def visit(start: str, get: Fetch, clock: Callable[[], float] = time.monotonic) -> Visit:
    """Read the pages at and below an address."""
    begun, out = clock(), Visit()
    start = _tidy(start if "://" in start else f"https://{start}")
    page = _follow(start, get)
    if isinstance(page, str):
        raise Refused(page)
    start = page.url
    below = start if start.endswith("/") else start.rpartition("/")[0] + "/"
    if not re.search(r"\.\w{2,5}$", start) and not start.endswith("/"):
        below = start  # /help stands for /help and /help/...
    robots = RobotFileParser()
    rules = _follow(urljoin(start, "/robots.txt"), get)
    robots.parse(rules.body.decode("utf-8", "replace").splitlines() if isinstance(rules, Page) and rules.status == 200 else [])

    def wanted(url: str) -> bool:
        return _site(url) == _site(start) and _under(urlsplit(url).path, urlsplit(below).path) and not _NOT_PAGES.search(urlsplit(url).path)

    seen, waiting = {start}, deque([start])
    read: dict[str, Page] = {start: page}
    with ThreadPoolExecutor(AT_ONCE) as pool:
        while waiting:
            if len(out.pages) >= MAX_PAGES or clock() - begun > MAX_SECONDS:
                out.stopped = f"Stopped after {len(out.pages)} pages. Start at an address further down to read the rest."
                break
            batch = [waiting.popleft() for _ in range(min(AT_ONCE, len(waiting), MAX_PAGES - len(out.pages)))]
            for url, got in zip(
                batch,
                pool.map(
                    lambda u: read.get(u) or (_follow(u, get) if robots.can_fetch(AGENT_NAME, u) else "robots.txt asks not to read it"),
                    batch,
                ),
                strict=True,
            ):
                why = got if isinstance(got, str) else _unreadable(got)
                if why or isinstance(got, str):
                    out.skipped[url] = why
                    continue
                if got.url != url:
                    if got.url in seen or not wanted(got.url):
                        continue
                    seen.add(got.url)
                try:
                    found, parts = read_page(_decoded(got))
                except ArticleError as error:
                    out.skipped[url] = str(error)
                    continue
                own = _tidy(urljoin(got.url, parts.canonical)) if parts.canonical else got.url
                if own != got.url and wanted(own):  # the page says that it is a copy of another one
                    out.skipped[url] = f"It says that it is a copy of {own}"
                    links = [own]
                else:
                    if any(blocks for _, blocks in found.sections):
                        out.pages.append((got.url, found, next(filter(None, map(_day, parts.dates)), "") or got.changed))
                    else:
                        out.skipped[url] = "There is no text on it. Pages that are built by a script in the browser can't be read here"
                    links = [
                        _tidy(urljoin(urljoin(got.url, parts.base), link))
                        for link in parts.links
                        if not link.lower().startswith(("mailto:", "tel:", "javascript:", "data:"))
                    ]
                for link in links:
                    if link not in seen and wanted(link):
                        seen.add(link)
                        waiting.append(link)
    if not out.pages:
        raise Refused(f"Nothing could be read there. {next(iter(out.skipped.values()), '')}".strip())
    return out


def _follow(url: str, get: Fetch) -> Page | str:
    """The page behind an address, or why there is none. A redirect may not lead to another site."""
    first = url
    for _ in range(5):
        try:
            page = get(url)
        except ArticleError as error:
            return str(error)
        if not (300 <= page.status < 400 and page.location):
            return page
        url = _tidy(urljoin(url, page.location))
        if _site(url) != _site(first):
            return f"It leads to another site, {urlsplit(url).hostname}"
    return "It leads from one address to the next without an end"


def _unreadable(page: Page) -> str:
    if page.status != 200:
        return f"The website answered with status {page.status}"
    return "" if "html" in page.kind else "It is not a web page"


def _decoded(page: Page) -> str:
    named = re.search(r"charset=[\"']?([\w-]+)", page.kind) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", page.body[:2000], re.I)
    name = named[1].decode() if named and isinstance(named[1], bytes) else named[1] if named else "utf-8"
    try:
        return page.body.decode(name, "replace")
    except LookupError:
        return page.body.decode("utf-8", "replace")


def _day(text: str) -> str:
    try:
        moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    return moment.date().isoformat() if 1990 < moment.year <= datetime.now(UTC).year else ""


def name_for(url: str, start: str) -> str:
    """A name for the article of a page, the same every time the site is read."""
    path = re.sub(r"(?:/index)?\.(?:html?|php|aspx?)$|/index$", "", urlsplit(url).path)
    base = urlsplit(start).path.rstrip("/")
    path = path.removeprefix(base) if path.startswith(f"{base}/") else path
    name = re.sub(r"[^a-z0-9]+", "-", f"{path} {urlsplit(url).query}".lower()).strip("-")
    return name[:100].strip("-") or re.sub(r"[^a-z0-9]+", "-", (urlsplit(url).hostname or "page").lower()).strip("-")
