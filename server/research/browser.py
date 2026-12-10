"""Browser agent: fetch a URL and return readable text.

Two backends behind one interface, ``fetch(url) -> Page``:

* ``http``: httpx plus a stdlib ``html.parser`` extractor (always available).
* ``playwright``: headless Chromium for JS-heavy pages, used automatically when
  installed (``pip install playwright && playwright install chromium``), with a
  fallback to ``http`` if it fails to launch.

Fetching is polite: honest User-Agent, robots.txt, 10s timeout, 2 MB cap and at
most one request in flight per domain.
"""

from __future__ import annotations

import atexit
import importlib.util
import ipaddress
import os
import socket
import threading
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "NovelOS-Research/2.0 (+https://github.com/mrigankad/Novel-OS)"
TIMEOUT = 10.0
MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 20_000
MAX_REDIRECTS = 5
_REDIRECT_CODES = (301, 302, 303, 307, 308)
# Test seam: an httpx transport (e.g. httpx.MockTransport). None uses the network.
_transport: httpx.BaseTransport | None = None

__all__ = ["Page", "FetchError", "RobotsDisallowed", "fetch", "extract", "allowed", "backend_name",
           "check_url", "is_public_ip"]


class FetchError(Exception):
    pass


class RobotsDisallowed(FetchError):
    pass


@dataclass
class Page:
    url: str
    title: str = ""
    text: str = ""
    links: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ extraction

_SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg",
         "iframe", "template", "button", "select"}
_BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "td", "th",
          "dd", "dt", "figcaption", "article", "section", "div", "br", "tr"}
_VOID = {"br", "img", "hr", "meta", "link", "input", "source", "wbr", "area", "base", "col", "embed"}


class _Extractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.skip_depth = 0
        self.in_title = False
        self.title = ""
        self.blocks: list[str] = []
        self.buf: list[str] = []
        self.heading = False
        self.links: list[str] = []

    def _flush(self) -> None:
        text = " ".join("".join(self.buf).split())
        if text:
            self.blocks.append(("## " + text) if self.heading else text)
        self.buf = []
        self.heading = False

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag in _SKIP:
            if tag not in _VOID:
                self.skip_depth += 1
            return
        if tag == "title":
            self.in_title = True
        if self.skip_depth:
            return
        if tag == "a":
            href = dict(attrs).get("href")
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                self.links.append(urljoin(self.base, href))
        if tag in _BLOCK:
            self._flush()
            if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self.heading = True

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in _SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag == "title":
            self.in_title = False
        if not self.skip_depth and tag in _BLOCK:
            self._flush()

    def handle_data(self, data):  # noqa: ANN001
        if self.in_title:
            self.title += data
            return
        if not self.skip_depth:
            self.buf.append(data)


def extract(html: str, url: str = "") -> Page:
    """Strip chrome (nav, scripts, styles), keep headings and paragraphs, cap the text."""
    p = _Extractor(url)
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001 - malformed HTML still yields what we parsed
        pass
    p._flush()
    text = "\n\n".join(p.blocks)[:MAX_CHARS]
    seen: set[str] = set()
    links = [u for u in p.links if u.startswith("http") and not (u in seen or seen.add(u))]
    return Page(url=url, title=" ".join(p.title.split()), text=text, links=links[:200])


# ------------------------------------------------------------------ SSRF guard

def is_public_ip(ip: str) -> bool:
    """True only for globally routable addresses. Loopback, private (RFC 1918, ULA),
    link-local (incl. cloud metadata 169.254.169.254), multicast, reserved and
    unspecified addresses are all refused."""
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])  # drop IPv6 zone id
    except ValueError:
        return False
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
                or addr.is_reserved or addr.is_unspecified or not addr.is_global)


def check_url(url: str) -> None:
    """Refuse anything that is not http(s) to a public address. Resolves DNS and
    requires every returned address to be public. Raises FetchError."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise FetchError(f"Unsupported URL: {url}")
    port = u.port or (443 if u.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise FetchError(f"Could not resolve {u.hostname}") from e
    addrs = {info[4][0] for info in infos}
    if not addrs:
        raise FetchError(f"Could not resolve {u.hostname}")
    for a in addrs:
        if not is_public_ip(a):
            raise FetchError(f"Refusing to fetch a non-public address ({u.hostname})")


@dataclass
class _Raw:
    url: str
    status: int
    headers: httpx.Headers
    body: bytes


def _get_checked(url: str, headers: dict[str, str]) -> _Raw:
    """GET with redirects followed by hand: every hop is checked by check_url, at most
    MAX_REDIRECTS hops. Body is read up to MAX_BYTES (+1 to detect overflow)."""
    current = url
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers=headers,
                      transport=_transport) as c:
        for _hop in range(MAX_REDIRECTS + 1):
            check_url(current)
            with c.stream("GET", current) as r:
                if r.status_code in _REDIRECT_CODES and r.headers.get("location"):
                    location = urljoin(current, r.headers["location"])
                    if _hop == MAX_REDIRECTS:
                        raise FetchError(f"Too many redirects (more than {MAX_REDIRECTS})")
                    current = location
                    continue
                chunks, size = [], 0
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        break  # keep what we have
                    chunks.append(chunk)
                return _Raw(url=current, status=r.status_code, headers=r.headers, body=b"".join(chunks))
    raise FetchError(f"Too many redirects (more than {MAX_REDIRECTS})")


# ------------------------------------------------------------------ politeness

_robots: dict[str, RobotFileParser | None] = {}
_robots_lock = threading.Lock()
_domain_locks: dict[str, threading.Lock] = {}
_domain_guard = threading.Lock()


def _domain_lock(host: str) -> threading.Lock:
    with _domain_guard:
        return _domain_locks.setdefault(host, threading.Lock())


def _load_robots(origin: str) -> RobotFileParser | None:
    rp = RobotFileParser()
    try:
        check_url(origin + "/")
    except FetchError:
        rp.disallow_all = True  # private origin: nothing there may be fetched
        return rp
    try:
        r = _get_checked(origin + "/robots.txt", {"User-Agent": USER_AGENT})
    except httpx.HTTPError:
        return None  # unreachable robots.txt: treat as allowed
    except FetchError:
        rp.disallow_all = True  # redirected somewhere non-public: refuse the origin
        return rp
    if r.status in (401, 403):
        rp.disallow_all = True
    elif r.status >= 400:
        rp.allow_all = True
    else:
        rp.parse(r.body.decode("utf-8", errors="replace").splitlines())
    return rp


def allowed(url: str) -> bool:
    """robots.txt check, cached per origin."""
    u = urlparse(url)
    origin = f"{u.scheme}://{u.netloc}"
    with _robots_lock:
        cached = origin in _robots
        rp = _robots.get(origin)
    if not cached:
        rp = _load_robots(origin)
        with _robots_lock:
            _robots[origin] = rp
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def clear_cache() -> None:
    with _robots_lock:
        _robots.clear()


# ------------------------------------------------------------------ backends

def _playwright_available() -> bool:
    if os.environ.get("NOVEL_OS_RESEARCH_BROWSER", "").lower() == "http":
        return False
    return importlib.util.find_spec("playwright") is not None


def backend_name() -> str:
    return "playwright" if _playwright_available() else "http"


def _fetch_http(url: str) -> Page:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"}
    r = _get_checked(url, headers)
    if r.status >= 400:
        raise FetchError(f"HTTP {r.status} for {url}")
    ctype = r.headers.get("content-type", "")
    if ctype and "html" not in ctype and "text" not in ctype:
        raise FetchError(f"Not a web page ({ctype})")
    if int(r.headers.get("content-length") or 0) > MAX_BYTES:
        raise FetchError("Page larger than 2 MB")
    charset = "utf-8"
    if "charset=" in ctype.lower():
        charset = ctype.lower().split("charset=", 1)[1].split(";", 1)[0].strip(" \"'") or "utf-8"
    try:
        body = r.body.decode(charset, errors="replace")
    except LookupError:
        body = r.body.decode("utf-8", errors="replace")
    return extract(body, r.url)


_pw_local = threading.local()
_pw_all: list = []  # (playwright, browser) pairs, closed at exit
_pw_all_lock = threading.Lock()


def _shared_browser():
    """One headless Chromium per worker thread, reused across pages.

    Launching Chromium costs ~1-2s; a fresh *context* per page costs ~50ms and
    still isolates cookies/storage. Playwright's sync objects are thread-bound,
    hence thread-local rather than one global browser."""
    b = getattr(_pw_local, "browser", None)
    if b is not None and b.is_connected():
        return b
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    pw = sync_playwright().start()
    b = pw.chromium.launch(headless=True)
    _pw_local.pw, _pw_local.browser = pw, b
    with _pw_all_lock:
        _pw_all.append((pw, b))
    return b


def _close_browsers() -> None:
    with _pw_all_lock:
        pairs, _pw_all[:] = list(_pw_all), []
    for pw, b in pairs:
        for closer in (b.close, pw.stop):
            try:
                closer()
            except Exception:  # noqa: BLE001 - best effort at shutdown
                pass


atexit.register(_close_browsers)


def route_guard(route, request) -> None:  # noqa: ANN001 - Playwright Route / Request
    """Playwright request hook. Only top-level documents go out, and only to public
    addresses; scripts, images, XHR and everything else are aborted. A redirect hop
    is a new request, so it is checked too."""
    if request.resource_type != "document":
        route.abort()
        return
    try:
        check_url(request.url)
    except FetchError:
        route.abort()
        return
    route.continue_()


def _fetch_playwright(url: str) -> Page:
    browser = _shared_browser()
    ctx = browser.new_context(user_agent=USER_AGENT)
    try:
        ctx.route("**/*", route_guard)
        page = ctx.new_page()
        resp = page.goto(url, timeout=TIMEOUT * 1000, wait_until="domcontentloaded")
        if resp and resp.status >= 400:
            raise FetchError(f"HTTP {resp.status} for {url}")
        try:
            page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:  # noqa: BLE001 - busy pages never go idle; use what rendered
            pass
        html = page.content()[:MAX_BYTES]
        return extract(html, page.url)
    finally:
        ctx.close()


def fetch(url: str) -> Page:
    """Fetch and extract one page. Raises RobotsDisallowed / FetchError."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise FetchError(f"Unsupported URL: {url}")
    check_url(url)  # refuse private/loopback/metadata targets before anything else
    if not allowed(url):
        raise RobotsDisallowed(f"robots.txt disallows {url}")
    with _domain_lock(u.netloc.lower()):
        if _playwright_available():
            try:
                return _fetch_playwright(url)
            except FetchError:
                raise
            except Exception:  # noqa: BLE001 - chromium missing or crashed: fall back
                pass
        try:
            return _fetch_http(url)
        except httpx.HTTPError as e:
            raise FetchError(f"{type(e).__name__}: {e}") from e
