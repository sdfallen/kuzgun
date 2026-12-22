"""The whole text and the links of a web page or PDF, for the planner.

A page is read from the user's own browser through UI Automation, so it is the
page the user sees, scripts and sign-ins included, below the fold too. A PDF
is fetched once more and read page by page: browsers show those as pictures.
"""
from __future__ import annotations

import html
import io
import os
import re
import threading
import time
import urllib.parse

import reading
import uia
import winapps

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "chromium.exe"}
LOAD_S = 11.0
FETCH_S = 25.0
MAX_BYTES = 60 << 20
TEXT, LINKS = 9000, 40
SEARCH = re.compile(r"//(www\.)?(google|bing|duckduckgo|yandex)\.[a-z.]+/", re.I)
WRAPPED = re.compile(r"//(www\.)?(google|bing|duckduckgo)\.[a-z.]+/(goto|url|ck/a|l/)", re.I)  # a result, by way of the engine
_reader = uia.Reader()  # its own: a slow page must not hold up the element table


def browser() -> int | None:
    """The browser window nearest the front."""
    return next((hwnd for hwnd, _, exe, _ in winapps.windows() if exe in BROWSERS), None)


def snapshot(hwnd: int, timeout_s: float = 4.0) -> dict:
    return _reader.ask(f"page {hwnd}", timeout_s) or {}


_shown = ("", None)  # the address and window of the page read last


def reusable() -> bool:
    """Is the tab in front the one the last read opened? The next page goes
    there too, instead of leaving a tab behind for each page looked at."""
    url, hwnd = _shown
    return bool(url and hwnd and hwnd == browser() and _same(snapshot(hwnd, 1.5).get("url") or "", url)
                and winapps.bring_front(hwnd, .5))


def _fetch(url: str, into: dict) -> None:
    """The file itself: PDF pages, or the page's bare text as a fallback."""
    import httpx
    try:
        data, end = bytearray(), time.monotonic() + FETCH_S  # bytes would be copied whole for each chunk
        with httpx.stream("GET", url, follow_redirects=True, timeout=10,
                          headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr,en;q=0.8"}) as r:
            r.raise_for_status()
            kind = r.headers.get("content-type", "").lower()
            likely = "pdf" in kind or urllib.parse.urlsplit(str(r.url)).path.lower().endswith(".pdf")
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > (MAX_BYTES if likely else 3 << 20) or time.monotonic() > end:
                    break
        # By its first bytes: some sites answer a PDF's address with a page about it.
        into["pdf"] = b"%PDF" in data[:1024]
        if into["pdf"]:
            into["pages"] = reading.pdf_pages(io.BytesIO(data))
        elif "html" in kind or "text" in kind or b"<html" in data[:2000].lower():
            text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>|<!--.*?-->", " ", data.decode("utf-8", "replace"))
            text = re.sub(r"(?i)<(br|/p|/div|/li|/tr|/h\d)\b[^>]*>", "\n", text)
            into["text"] = html.unescape(re.sub(r"<[^>]+>", " ", text))
    except Exception as exc:  # a page that cannot be fetched can still be read from the browser
        into["error"] = str(exc)[:160] or type(exc).__name__
    finally:
        into["done"] = True


def _same(url: str, target: str) -> bool:
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(target)
    return a.netloc.removeprefix("www.") == b.netloc.removeprefix("www.") and a.path.rstrip("/") == b.path.rstrip("/")


_known: list[str] = []  # link N of this task is _known[N - 1]


def address(n: int) -> str | None:
    return _known[n - 1] if 0 < n <= len(_known) else None


def _links(url: str, links: list, words: set[str]) -> list[str]:
    """`link N: name (site)` lines: a search's results in their order, else the
    ones that fit the request first. The model names the number, not the
    address: those are long, and a search engine's say nothing."""
    search, out, seen = bool(SEARCH.search(url)), [], set()
    for name, to in links:
        name, to = " ".join(name.split())[:140], to.strip()
        at = urllib.parse.urlsplit(to)
        own = bool(re.search(r"(^|\.)(google|bing|duckduckgo|yandex)\.", at.netloc)) and not WRAPPED.search(to)
        key = to.split("#")[0]
        if at.scheme not in ("http", "https") or not name or key in seen or key == url.split("#")[0] \
                or search and (own or winapps.fold(name).startswith(("bu sayfanin cevirisi", "translate this"))):
            continue
        seen.add(key)
        fit = 0 if search else len(words & set(winapps.fold(name + " " + to[:200]).split())) + at.path.lower().endswith(".pdf")
        site = "" if WRAPPED.search(to) else f" ({at.netloc.removeprefix('www.')}{at.path[:60]})"
        out.append((-fit, len(out), name + site, to))
    lines = []
    for _, _, name, to in sorted(out)[:LINKS]:
        if to not in _known:
            _known.append(to)
        lines.append(f"link {_known.index(to) + 1}: {name}")
    return lines


def read(url: str | None, words: set[str], stopped, opened: bool = False) -> str:
    """The page at `url`, shown in the browser too (opened: it already is), or
    the page in front. Raises OSError with a reason for the model."""
    end, got = time.monotonic() + LOAD_S, {}
    if url and not opened:
        os.startfile(url)
    front = browser()
    if not url:
        if not front:
            raise OSError("no browser window is open")
        shot = snapshot(front)
        url = shot.get("url") or ""
        if (shot.get("text") or "").strip() and not urllib.parse.urlsplit(url).path.lower().endswith(".pdf"):
            return _page(url, shot, words)
        if not url.startswith("http"):
            raise OSError("the page in front holds no text that can be read; look at the screen")
    # A search page asks a script to prove itself: only the browser reads that.
    if SEARCH.search(url):
        got["done"] = True
    else:
        threading.Thread(target=_fetch, args=(url, got), daemon=True).start()
    global _shown
    was = snapshot(front, 1.5).get("url") if front and not opened else ""
    wrapped = bool(WRAPPED.search(url))
    shot, last, still, raised = {}, -1, 0, False
    while not stopped():
        if got.get("pdf"):
            while not got.get("done") and time.monotonic() < end + FETCH_S and not stopped():
                time.sleep(.1)
            _shown = (url, browser())
            if pages := got.get("pages"):
                return f"PDF <{url}>, {len(pages)} pages. Passages that fit the request:\n" + reading.passages(pages, words, TEXT)
            raise OSError(f"this PDF holds no text that can be read ({got.get('error', 'pictures only')}); try another source")
        if front := browser():
            raised = raised or winapps.bring_front(front, .5)
            seen = snapshot(front, 3)
            size, at = len(seen.get("text") or ""), seen.get("url") or ""
            if wrapped and at.startswith("http") and at != was and not SEARCH.search(at):
                url, wrapped, got = at, False, {}  # where the result really leads
                threading.Thread(target=_fetch, args=(url, got), daemon=True).start()
            if opened and SEARCH.search(at) and not SEARCH.search(url):
                opened = False  # the address bar searched for the address instead of going there
                os.startfile(url)
                time.sleep(.5)
                continue
            if not wrapped and (_same(at, url) or (at and time.monotonic() > end - LOAD_S / 2)):
                shot = seen
                still = still + 1 if size and abs(size - last) <= size * .05 else 0
                if still >= (1 if size > 400 else 3):
                    break  # the text has stopped growing; a short one may be a page still loading
                last = size
        if time.monotonic() > end:
            break
        time.sleep(.2)
    if len(shot.get("text") or "") < 200 < len(got.get("text") or ""):
        shot = dict(shot, url=url, text=got["text"])
    if not shot.get("text"):
        raise OSError(f"the page could not be read ({got.get('error', 'it is still loading')}); look at the screen")
    _shown = (shot.get("url") or url, front)
    return _page(shot.get("url") or url, shot, words)


def _page(url: str, shot: dict, words: set[str]) -> str:
    text = re.sub(r"[ \t\xa0]+", " ", shot["text"].replace("\r", "\n").replace("\ufffc", " "))
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    links = _links(url, shot.get("links") or [], words)
    body = text if len(text) <= TEXT else reading.passages([text], words, TEXT)
    if SEARCH.search(url):
        links.append("These are only results, not an answer: now read the best one or two of them (open \"contents of "
                     "link N\"), a manual, PDF or specification of the maker first.")
    return f"Page \"{shot.get('title') or ''}\" <{url}>\n{body}" + ("\nLinks:\n" + "\n".join(links) if links else "")
