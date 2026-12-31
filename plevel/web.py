"""Internet access. This is the only file in Plevel that talks to anything outside this computer,
and it runs only for a question asked with the Web switch on.

The model itself never goes online. Plevel searches, downloads a few pages, keeps their text and
hands the useful passages to the model with a number for each source.

What leaves the laptop: the search words (to the search engine) and ordinary page requests.
Your files, documents and the rest of the chat are never sent.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import __version__

MAX_PAGE_BYTES = 3_000_000
MAX_PDF_BYTES = 25_000_000
TIMEOUT = 10
AGENT = f"Mozilla/5.0 (compatible; Plevel/{__version__}; +https://github.com/pankqx/plevel)"
URL = re.compile(r"https?://[^\s<>\"'`\]]+")


class WebError(Exception):
    """Said to the user as it is."""


@dataclass
class Page:
    title: str
    url: str
    text: str               # the readable part of the page, or the search snippet
    full: bool = True       # False when only the snippet could be had

    @property
    def site(self) -> str:
        return (urllib.parse.urlparse(self.url).hostname or self.url).removeprefix("www.")


def urls_in(text: str) -> list[str]:
    """Web addresses somebody typed, without the full stop or bracket that follows them."""
    out = []
    for u in URL.findall(text):
        u = u.rstrip(".,;:!?")
        while u.endswith(")") and u.count("(") < u.count(")"):
            u = u[:-1]
        out.append(u)
    return list(dict.fromkeys(out))


# ----------------------------------------------------------------- search
def search(query: str, count: int = 6) -> list[Page]:
    """Search results with their snippets. No account or key is needed."""
    try:
        found = _ddgs(query, count)
        if found:
            return found
        problem = "the search engines returned nothing"
    except Exception as exc:                    # rate limits, no network, engine changes
        problem = " ".join((str(exc) or type(exc).__name__).split())[:160]
    try:
        found = _wikipedia(query, count)        # an official, stable API as the fallback
        if found:
            return found
    except (OSError, ValueError, WebError) as exc:
        raise WebError("Couldn't search the web. Check your internet connection and try again; "
                       f"search engines also refuse too many searches in a row. ({problem}; {exc})") from exc
    return []


def _ddgs(query: str, count: int) -> list[Page]:
    from ddgs import DDGS

    rows = DDGS(timeout=TIMEOUT).text(query, max_results=count, safesearch="moderate")
    return [Page(r.get("title") or r.get("href", ""), r["href"], r.get("body") or "", False)
            for r in rows if str(r.get("href", "")).startswith("http")]


def _wikipedia(query: str, count: int) -> list[Page]:
    args = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": query,
                                   "srlimit": min(count, 4), "format": "json"})
    raw, _, _ = download("https://en.wikipedia.org/w/api.php?" + args)
    out = []
    for hit in json.loads(raw)["query"]["search"]:
        snippet = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
        out.append(Page(hit["title"] + " (Wikipedia)", "https://en.wikipedia.org/wiki/"
                        + urllib.parse.quote(hit["title"].replace(" ", "_")), snippet, False))
    return out


# --------------------------------------------------------------- download
def check_public(url: str) -> None:
    """Refuse addresses inside this computer or the local network, so that a web page can't
    send Plevel to your router or to a service running on localhost."""
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError(f"{url} is not a web address.")
    try:
        found = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebError(f"Can't find {u.hostname}. Check the address and your internet connection.") from exc
    for *_, addr in found:
        if not ipaddress.ip_address(addr[0].split("%")[0]).is_global:
            raise WebError(f"{u.hostname} is on this computer or your own network, so Plevel won't open it.")


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)                    # every hop is checked, not only the first
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, limit: int = MAX_PAGE_BYTES) -> tuple[bytes, str, str]:
    """(content, content type, final address)"""
    check_public(url)
    parts = urllib.parse.urlsplit(url)          # spaces and accents in an address must be encoded
    url = urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(parts.path, safe="/%:@!$&'()*+,;=~"),
                                                 query=urllib.parse.quote(parts.query, safe="/%:@!$&'()*+,;=~?"),
                                                 fragment=""))
    req = urllib.request.Request(url, headers={
        "User-Agent": AGENT, "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5",
        "Accept-Language": "en;q=0.9,*;q=0.5"})
    try:
        with urllib.request.build_opener(_Redirects).open(req, timeout=TIMEOUT) as r:
            kind = r.headers.get("Content-Type", "").lower()
            if "pdf" in kind:
                limit = MAX_PDF_BYTES
            raw = r.read(limit + 1)
            if len(raw) > limit and "pdf" in kind:
                raise WebError(f"The PDF at {parts.hostname} is over {MAX_PDF_BYTES // 1_000_000} MB.")
            return raw[:limit], kind, r.geturl()
    except urllib.error.HTTPError as exc:
        why = {401: "asks for a login", 403: "refuses automatic readers", 404: "says the page doesn't exist",
               429: "says there were too many requests"}.get(exc.code, f"answered with error {exc.code}")
        raise WebError(f"{parts.hostname} {why}.") from exc
    except (OSError, ValueError) as exc:
        raise WebError(f"Couldn't open {parts.hostname}: {getattr(exc, 'reason', exc)}") from exc


def fetch(url: str) -> Page:
    """Download one page and keep only its readable text."""
    raw, kind, final = download(url)
    if "pdf" in kind or raw[:5] == b"%PDF-":
        from .documents import DocumentError, read_document
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / (Path(urllib.parse.urlparse(final).path).name[-80:] or "page.pdf")
            f = f.with_suffix(".pdf")
            f.write_bytes(raw)
            try:
                return Page(f.name, final, read_document(f).text())
            except DocumentError as exc:
                raise WebError(str(exc)) from exc
    if kind and not any(k in kind for k in ("html", "text", "xml", "json")):
        raise WebError(f"{urllib.parse.urlparse(final).hostname} sent a {kind.split(';')[0]} file, not a page to read.")
    if "html" not in kind and "xml" not in kind and kind:
        return Page(final, final, raw.decode("utf-8", "replace"))
    title, text = readable(raw, kind)
    if len(text) < 80:
        raise WebError(f"{urllib.parse.urlparse(final).hostname} shows its text only in a real browser.")
    return Page(title or final, final, text)


_JUNK = ("script", "style", "noscript", "template", "svg", "iframe", "form", "button", "nav", "header",
         "footer", "aside", "dialog", "select", "video", "audio", "canvas", "figure")
_JUNK_NAME = re.compile(r"(^|[-_ ])(nav|menu|footer|sidebar|cookie|consent|banner|advert|ads?|promo|share|social|"
                        r"related|comments?|breadcrumbs?|newsletter|subscribe|popup|modal)([-_ ]|$)", re.I)


def readable(raw: bytes, content_type: str = "") -> tuple[str, str]:
    """(title, text) of an HTML page without its menus, adverts and footers."""
    import lxml.html

    charset = re.search(r"charset=([\w-]+)", content_type)
    parser = lxml.html.HTMLParser(encoding=charset.group(1) if charset else None, remove_comments=True)
    if not charset and b"charset" not in raw[:4000].lower():
        parser = lxml.html.HTMLParser(encoding="utf-8", remove_comments=True)
    try:
        root = lxml.html.document_fromstring(raw, parser=parser)
    except (ValueError, LookupError, lxml.etree.ParserError):
        return "", ""
    title = " ".join((root.findtext(".//title") or "").split())
    body = root.find("body")
    if body is None:
        return title, ""
    for el in list(body.iter(*_JUNK)):
        # an article may keep its headline in its own <header>
        if el.tag == "header" and any(a.tag in ("article", "main") for a in el.iterancestors()):
            continue
        if el.getparent() is not None:
            el.drop_tree()
    for el in list(body.iter()):
        if not isinstance(el.tag, str) or el is body or el.getparent() is None:
            continue
        name = f"{el.get('class', '')} {el.get('id', '')}"
        hidden = "display:none" in el.get("style", "").replace(" ", "") or el.get("aria-hidden") == "true"
        if hidden or (_JUNK_NAME.search(name) and el.tag in ("div", "section", "ul", "ol", "span", "p", "table")
                      and len(el.text_content()) < 0.4 * len(body.text_content())):
            el.drop_tree()
    best = body
    for tag in ("article", "main"):
        found = [e for e in body.iter(tag)]
        if found:
            biggest = max(found, key=lambda e: len(e.text_content()))
            if len(biggest.text_content()) > 0.3 * len(body.text_content()):
                best = biggest
                break
    return title, _text_of(best)


_BLOCKS = {"p", "div", "section", "article", "main", "ul", "ol", "table", "blockquote", "pre", "dl", "dd",
           "dt", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "li", "br", "hr", "header"}


def _text_of(root) -> str:
    out: list[str] = []

    def walk(el):
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag in _BLOCKS:
            out.append("\n\n" if tag in ("p", "table", "pre", "blockquote") or tag.startswith("h") else "\n")
        if tag == "li":
            out.append("- ")
        elif re.fullmatch(r"h[1-6]", tag):
            out.append("## ")
        if el.text:
            out.append(_keep_indent(el.text) if tag == "pre" else re.sub(r"\s+", " ", el.text))
        for child in el:
            walk(child)
            if child.tail:
                out.append(re.sub(r"\s+", " ", child.tail))
        if tag in ("td", "th"):
            out.append(" | ")
        if tag in _BLOCKS:
            out.append("\n")

    try:
        walk(root)
    except RecursionError:                      # absurdly nested page
        return re.sub(r"\s*\n\s*", "\n", root.text_content()).strip()
    lines = [ln.strip() for ln in "".join(out).split("\n")]
    lines = ["" if ln in ("-", "##", "|") else ln for ln in lines]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).replace("\x01", " ").strip()


def _keep_indent(code: str) -> str:
    return re.sub(r"^ +", lambda m: "\x01" * len(m.group()), code, flags=re.M)


def read_all(pages: list[Page], want: int = 4, opened=lambda done, total: None) -> list[Page]:
    """Replace search snippets with the full text of the pages, several at once. A page that
    refuses to load keeps its snippet, so its result is not lost."""
    def one(p: Page) -> Page:
        try:
            full = fetch(p.url)
            return Page(p.title or full.title, full.url, full.text)
        except WebError:
            return p

    if not pages:
        return []
    got = []
    with ThreadPoolExecutor(max_workers=min(6, len(pages))) as pool:
        for p in pool.map(one, pages):
            got.append(p)
            opened(len(got), len(pages))
    got.sort(key=lambda p: not p.full)          # stable: pages that loaded come first
    return [p for p in got if p.text.strip()][:want]
