"""The whole text and the links of a web page or PDF, for the planner.

A page is read from the user's own browser through UI Automation, so it is the
page the user sees, scripts and sign-ins included, below the fold too. A PDF
is fetched once more and read page by page: browsers show those as pictures.
"""
from __future__ import annotations

import concurrent.futures as futures
import html
import io
import os
import re
import sys
import threading
import time
import urllib.parse

import reading
import uia
import winapps

LOAD_S = 11.0
FETCH_S = 25.0
GRACE_S = 0.7  # after the bare page is there, the browser gets this much longer to show more than it
FIND_S, FIND_PAGES = 6.0, 60  # one search through a site
# The results page is the user's browser's own. This engine's links are the pages'
# addresses, so they can all be read at once; Google's lead there only by a click.
RESULTS = "https://duckduckgo.com/?kl=tr-tr&q="
OTHER_RESULTS = "https://www.google.com/search?q="  # when that one shows nothing
RESULTS_S, READ_S, READ_PAGES = 7.0, 2.0, 9
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "tr,en;q=0.8"}
MAX_BYTES = 60 << 20
TEXT, LINKS = 9000, 40
SEARCH = re.compile(r"//(www\.)?(google|bing|duckduckgo|yandex)\.[a-z.]+/", re.I)
WRAPPED = re.compile(r"//(www\.)?(google|bing|duckduckgo)\.[a-z.]+/(goto|url|ck/a|l/)", re.I)  # a result, by way of the engine
_reader = uia.Reader()  # its own: a slow page must not hold up the element table


def browser() -> int | None:
    """The browser window nearest the front."""
    return next((hwnd for hwnd, _, exe, _ in winapps.windows() if exe in winapps.BROWSERS), None)


def snapshot(hwnd: int, timeout_s: float = 4.0) -> dict:
    return _reader.ask(f"page {hwnd}", timeout_s) or {}


_shown = ("", None)  # the address and window of the page read last


def showing(url: str) -> bool:
    """Is exactly this page the one in front? Then it is read as it stands, scripts done, and not loaded again."""
    def bare(address):
        at = urllib.parse.urlsplit(address)
        return at.netloc.removeprefix("www."), at.path.rstrip("/"), urllib.parse.unquote_plus(at.query)
    front = browser()
    return bool(front) and bare(snapshot(front, 1.5).get("url") or "") == bare(url)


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
        with httpx.stream("GET", url, follow_redirects=True, timeout=10, headers=HEADERS) as r:
            if r.status_code in (404, 410):
                into["gone"] = time.monotonic()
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
            page = _bare(data.decode("utf-8", "replace"), str(r.url))
            into["done_at"] = time.monotonic()
            into.update(page)
    except Exception as exc:  # a page that cannot be fetched can still be read from the browser
        into["error"] = str(exc)[:160] or type(exc).__name__
    finally:
        into["done"] = True


def video(words: str, newest: bool = False) -> str:
    """The address of the first YouTube video for `words`, or of the newest one of that channel; else of the results."""
    import httpx
    results = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(words)
    first = re.compile(r'"channelRenderer":\{"channelId":"(UC[\w-]+)"' if newest else r'"videoRenderer":\{"videoId":"([\w-]{11})"')
    try:
        with httpx.Client(follow_redirects=True, timeout=5, headers=HEADERS) as web:
            with web.stream("GET", results) as r:
                source, end, hit = "", time.monotonic() + FETCH_S, None
                for part in r.iter_text(1 << 16):
                    source = source[-200:] + part
                    if (hit := first.search(source)) or time.monotonic() > end:
                        break
            if hit and newest:
                feed, channel = "https://www.youtube.com/feeds/videos.xml?channel_id=" + hit[1], hit[1]
                for _ in range(2):  # it answers with an error now and then
                    if hit := re.search(r"<yt:videoId>([\w-]{11})<", web.get(feed).text):
                        break
                else:
                    page = web.get(f"https://www.youtube.com/channel/{channel}/videos").text
                    hit = re.search(r'"videoId":"([\w-]{11})"', page)
    except httpx.HTTPError:
        hit = None
    return "https://www.youtube.com/watch?v=" + hit[1] if hit else results + ("&sp=CAI%253D" if newest else "")  # by date


def _bare(source: str, url: str) -> dict:
    """What a page's HTML says without its scripts: title, text and links."""
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", source)
    text = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>|<!--.*?-->", " ", source)
    links = [[html.unescape(re.sub(r"<[^>]+>", " ", name)), urllib.parse.urljoin(url, html.unescape(to))]
             for to, name in re.findall(r"""(?is)<a\b[^>]*?\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", text)]
    signs_in = bool(re.search(r"""(?i)type\s*=\s*["']?password""", text))
    text = re.sub(r"(?i)<(br|/p|/div|/li|/tr|/h\d)\b[^>]*>", "\n", text)
    return dict(url=url, title=" ".join(html.unescape(title[1]).split()) if title else "", links=links,
                text=html.unescape(re.sub(r"<[^>]+>", " ", text)), signs_in=signs_in)


def _same(url: str, target: str) -> bool:
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(target)
    return a.netloc.removeprefix("www.") == b.netloc.removeprefix("www.") and a.path.rstrip("/") == b.path.rstrip("/")


_known: list[str] = []  # link N of this task is _known[N - 1]
TREE_S = 2.0  # how long a page in front may take to tell its text
SHOWN = 60  # characters of a link's path the model gets


def address(n: int) -> str | None:
    return _known[n - 1] if 0 < n <= len(_known) else None


ADDRESS = re.compile(r"""(?:https?://)?(?:www\.)?((?:[\w-]+\.)+[a-z]{2,})(/[^\s"'<>|;]+)""", re.I)


def whole(text: str) -> str:
    """`text` with the addresses in it as they really are: the model copies them from the
    lists of links, where a long one is cut."""
    used: dict[str, int] = {}

    def real(m):
        fits = [k for k in _known if (at := urllib.parse.urlsplit(k)).path[:SHOWN] == m[2] and len(at.path) > SHOWN
                and at.netloc.removeprefix("www.").lower() == m[1].lower()]
        used[m[0]] = used.get(m[0], -1) + 1  # two that begin alike: in their order
        return fits[min(used[m[0]], len(fits) - 1)] if fits else m[0]
    return ADDRESS.sub(real, text) if _known and "/" in text else text


def in_cells(text: str, turkish: bool) -> str:
    """For Excel: a cell that is only an address becomes a word to click."""
    call = '=KÖPRÜ("{}"{}"Aç")' if turkish else '=HYPERLINK("{}"{}"Open")'
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as key:
            between = winreg.QueryValueEx(key, "sList")[0]
    except OSError:
        between = ";" if turkish else ","
    return re.sub(r'(^|[\t\n])(https?://[^\s"]{1,250})(?=[\t\n]|$)', lambda m: m[1] + call.format(m[2], between), text)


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
        site = "" if WRAPPED.search(to) else f" ({at.netloc.removeprefix('www.')}{at.path[:SHOWN]})"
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
        shot, until = snapshot(front), time.monotonic() + TREE_S
        while not shot.get("text") and not shot.get("url") and time.monotonic() < until and not stopped():
            time.sleep(.1)  # Chrome begins to tell what a page holds only when it is first asked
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
    shot, last, still, raised, source = {}, -1, 0, False, "browser"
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
                if still >= (1 if size > 400 else 3 if size > 60 else 15):  # next to nothing: scripts are still to draw it
                    break  # the text has stopped growing; a short one may be a page still loading
                last = size
        if time.monotonic() > end:
            break
        if time.monotonic() - got.get("gone", end) > GRACE_S * 2:  # shown to the browser alone, it would be here by now
            raise OSError("there is no such page (404); go on from the page before it, which is still open in its tab")
        if front and not wrapped and got.get("text") and time.monotonic() - got["done_at"] > GRACE_S \
                and _same(at, url) and size <= len(_tidy(got["text"])) * 1.1 and _enough(got, url, words):
            shot, source = {k: got[k] for k in ("url", "title", "text", "links")}, "fetched"
            break  # the browser is still drawing what is already known
        time.sleep(.1)
    if len(shot.get("text") or "") < 200 < len(got.get("text") or ""):
        shot, source = dict(shot, url=url, text=got["text"]), "fetched"
    if not shot.get("text"):
        raise OSError(f"the page could not be read ({got.get('error', 'it is still loading')}); look at the screen")
    _shown = (shot.get("url") or url, front)
    if os.environ.get("FREEFALL_TRACE"):
        print(f"  page from: {source}, {len(shot['text'])} of browser {last} / fetched {len(got.get('text') or '')}",
              file=sys.stderr, flush=True)
    return _page(shot.get("url") or url, shot, words)


# A video page's own transcript, as its button shows it: Turkish and English.
MORE, TRANSCRIPT = "#expand", "Transkripti göster|Show transcript"
TIME = re.compile(r"(?:\d+ (?:saat|dakika|saniye|hours?|minutes?|seconds?),? ?)+|(?:\d+:)?\d+:\d\d")
SPOKEN = 30_000  # letters of it given to the model


def _said(text: str) -> list[tuple[str, str]]:
    """[(time, words)] of the transcript in a page's text."""
    lines = [" ".join(line.split()) for line in text.replace("\ufffc", "").split("\n")]
    lines = [line for line in lines if line]
    mark = max((i for i, line in enumerate(lines) if line in ("Transkriptte ara", "Search transcript", "Search in video")), default=-1)
    out = []
    at = mark + 1
    while mark >= 0 and at < len(lines) - 1:
        if TIME.fullmatch(lines[at]) and not TIME.fullmatch(lines[at + 1]):
            when = [int(n) for n in ("0:0:" + lines[at]).split(":")[-3:]] if ":" in lines[at] else [0, 0, 0]
            for n, unit in re.findall(r"(\d+) (\w+)", lines[at]):
                when[0 if unit[:3] in ("saa", "hou") else 1 if unit[:3] in ("dak", "min") else 2] = int(n)
            out.append((":".join(f"{n:02}" for n in when).removeprefix("00:"), lines[at + 1]))
            at += 2
        elif out and at - mark > 12 and not any(TIME.fullmatch(line) for line in lines[at:at + 4]):
            break  # what follows is the rest of the page
        else:
            at += 1
    return out


def spoken(stopped) -> str:
    """What is said in the video in front. Raises OSError with a reason for the model."""
    front = browser()
    shot = snapshot(front) if front else {}
    if short := re.search(r"youtube\.com/shorts/([\w-]{11})", shot.get("url") or ""):  # only the full page has a transcript
        os.startfile("https://www.youtube.com/watch?v=" + short[1])
        end = time.monotonic() + 6
        while short[1] not in (shot.get("url") or "").partition("watch")[2] and time.monotonic() < end and not stopped():
            time.sleep(.2)
            shot = snapshot(front)
    if not re.search(r"youtube\.com/watch", shot.get("url") or ""):
        raise OSError("the page in front is no YouTube video; for any other sound use live captions or notes")
    said, end, tries, began, took = _said(shot.get("text") or ""), time.monotonic() + 15, 0, time.monotonic(), []
    opened = None  # when the video's description was unfolded: the button lies in it
    while not said and time.monotonic() < end and not stopped():
        if not (_reader.ask(f"press {front} {TRANSCRIPT}", 4) or {}).get("pressed"):
            if opened and time.monotonic() - opened > 3:
                break
            if not opened and (_reader.ask(f"press {front} {MORE}", 4) or {}).get("pressed"):
                opened, tries = time.monotonic(), tries + 1
            time.sleep(.15)
            continue
        size = 0
        took.append(f"button {time.monotonic() - began:.1f}s")
        while time.monotonic() < end and not stopped():
            time.sleep(.25)
            said = _said((shot := snapshot(front, 5)).get("text") or "")
            took.append(f"{len(said)} at {time.monotonic() - began:.1f}s")
            if said and len(said) == size:
                break
            size = len(said)
    if os.environ.get("FREEFALL_TRACE"):
        text = shot.get("text") or ""
        print(f"  transcript: {len(said)} lines, page {len(text)}, more pressed {tries} times; {', '.join(took[:9])}; "
              + repr(text[text.lower().rfind("transkri") - 80:][:260]), file=sys.stderr, flush=True)
    if not said:
        raise OSError("this video has no transcript; say so, or take notes while it plays")
    out, last = [], -99
    for at, words in said:
        now = sum(int(n) * 60 ** i for i, n in enumerate(reversed(at.split(":"))))
        if now - last >= 20:
            out.append(f"\n[{at}]")
            last = now
        out.append(words)
    text = " ".join(out)
    if len(text) > SPOKEN:  # a piece from everywhere in it
        parts, keep = re.split(r"(?=\n\[)", text), SPOKEN / len(text)
        text = "".join(p[:int(len(p) * keep)] for p in parts)
    return (f'What is said in the video "{shot.get("title") or ""}" <{shot.get("url")}> (minutes and seconds in brackets; to go '
            'there, open the address with &t=SECONDSs at its end and nothing else):' + text)


def _enough(got: dict, url: str, words: set[str]) -> bool:
    """Is the bare page the page itself, not a sign-in, a redirect or a shell
    for scripts? It must say something of what was asked."""
    text = winapps.fold(got["text"])
    return not got["signs_in"] and _same(got["url"], url) and len(_tidy(got["text"])) > 1500 \
        and sum(_stem(w) in text for w in words) * 3 >= len(words)


def results_page(query: str) -> str:
    return RESULTS + urllib.parse.quote_plus(query)


# The shops people name here: where each lists what it has, and how it puts the well rated first.
SHOPS = {"trendyol": ("https://www.trendyol.com/sr?q=", "&pr=4.5&sst=MOST_RATED"), "hepsiburada": ("https://www.hepsiburada.com/ara?q=", ""),
         "n11": ("https://www.n11.com/arama?q=", ""), "amazon": ("https://www.amazon.com.tr/s?k=", "&s=review-rank")}
SHOP = re.compile(rf"\b({'|'.join(SHOPS)})(?:\.com(?:\.tr)?)?(?P<there>['’]?[dt][ae]n?)?\b", re.I)
BUYING = re.compile(r"\bucuz|\buygun fiyat|\bfiyat|satın al|sipariş|\blira|\btl\b|\böner|\ben (?:iyi|çok satan)|\bpuan\w* (?:en )?yüksek|\byüksek puan", re.I)
ABOUT_IT = re.compile(r"iade|kargo|müşteri|kupon|\bkod|telefon numar|iletişim|şikayet|nasıl|nedir|kimin|hisse|ilan|uygulama|sahibi|üyelik|prime|satıcı ol|"
                      r"web services|\baws\b|nehri?\b|orman|kurucu|kuruld|ne zaman|\blig|haber|\bkim\b|çalışan|çalışma|maaş|borsa|tarih", re.I)
RATED = re.compile(r"(?:en )?(?:yüksek|çok|iyi) (?:puan|yorum|değerlendir)\w*|puan\w*(?: en)? (?:yüksek|iyi)\w*|en (?:iyi|beğenilen)\w*", re.I)
NOISE = re.compile(r"\b(?:en )?(?:ucuz|uygun|çok satan)\w*|\bfiyat\w*|\b(?:ürün|öneri|yorum|site|model)(?:ler|lar)?[iı]?\b|\bsatın al\w*|\bhangisi\b|"
                   r"\b[\d.]+ ?(?:tl|lira)\w*(?:['’]\w+)?(?: alt\w*)?|\balt[ıi](?:nda)?\b|\ben\b|\b20[23]\d\b", re.I)


def shop(wanted: str, asked: str = "") -> str | None:
    """The page of the shop named in a search for something to buy ("Trendyol'da", a price, the best one):
    it knows its prices, the web does not. asked: the user's own words."""
    named, both = SHOP.search(wanted), f"{wanted} {asked}"
    if not named or ABOUT_IT.search(both) or not (BUYING.search(both) or any(m["there"] for m in SHOP.finditer(both))):
        return None
    words = SHOP.sub(" ", wanted)
    rated = RATED.search(words)
    words = " ".join(NOISE.sub(" ", RATED.sub(" ", words)).split())
    where, best = SHOPS[named[1].lower()]
    return where + urllib.parse.quote_plus(words) + (best if rated else "") if words else None


def _query(url: str) -> tuple[str, str]:
    at = urllib.parse.urlsplit(url)
    return at.netloc.lower(), " ".join(urllib.parse.parse_qs(at.query).get("q", [""])[0].lower().split())


def research(url: str, words: set[str], stopped) -> str:
    """The results page at `url` is loading in the browser: as soon as it lists
    results, the first ones are fetched beside each other, and what they say
    about `words` comes back with the list. Raises OSError with a reason."""
    began = time.monotonic()
    end, shot, found = began + RESULTS_S, {}, []
    while time.monotonic() < end and not stopped():
        if front := browser():
            shot = snapshot(front, 3)
            if _query(shot.get("url") or "") == _query(url):  # not the page of the search before
                before, found = len(found), []
                for name, to in shot.get("links") or []:
                    if m := re.search(r"[?&]uddg=([^&]+)", to):
                        to = urllib.parse.unquote(m[1])
                    host = urllib.parse.urlsplit(to).netloc
                    if to.startswith("http") and host and "duckduckgo" not in host and "duck.ai" not in host \
                            and to not in (f[1] for f in found) and sum(host == f[2] for f in found) < 2:
                        found.append((" ".join(name.split())[:120], to, host))
                if len(found) != before:
                    grew = time.monotonic()
                if len(found) >= 6 or found and time.monotonic() - grew > 1.5:
                    break
        time.sleep(.1)
    if not found:
        raise OSError("the search showed no results; look at the screen")
    listed = time.monotonic()
    pages = {to: {} for _, to, _ in found[:READ_PAGES]}
    for to, into in pages.items():
        threading.Thread(target=_fetch, args=(to, into), daemon=True).start()

    def says(page):
        text = "\n".join(page["pages"]) if page.get("pages") else _tidy(page.get("text") or "")
        return text if len(text) > 300 else ""

    end = time.monotonic() + READ_S
    while time.monotonic() < end and not stopped() and not all(p.get("done") for p in pages.values()):
        time.sleep(.05)
        here = [bool(p.get("done") and says(p)) for p in pages.values()]
        # Enough to answer from: six of them, or the first ones the engine found best.
        if sum(here) >= 6 or sum(here) >= 4 and sum(here[:4]) >= 3 and time.monotonic() - listed > .6:
            break
    stems = {_stem(w) for w in words}

    def fit(text):
        have = winapps.fold(text[:200_000])
        return sum(w in have for w in stems)
    read = [(fit(text), -i, to, page) for i, (to, page) in enumerate(pages.items()) if page.get("done") and (text := says(page))]
    best = sorted(sorted(read, key=lambda r: r[:2], reverse=True)[:5], key=lambda r: -r[1])
    lines = _links(url, [(f"{name} ({host})", to) for name, to, host in found], words)
    out = ["Results of the web search (its page is open in the browser):\n" + "\n".join(lines[:12])]
    text = _tidy(shot.get("text") or "")
    out.append("What the results page says of them:\n" + reading.passages([text], words, 2500))
    for _, _, to, page in best:
        n = _known.index(to) + 1 if to in _known else 0
        out.append(f'Read: link {n} "{page.get("title") or ""}" <{to}>\n'
                   + reading.passages(page.get("pages") or [_tidy(page["text"])], words, 2400))
    if os.environ.get("FREEFALL_TRACE"):
        print(f"  research: {len(found)} results after {listed - began:.1f}s, {len(read)} of {len(pages)} pages read in "
              f"{time.monotonic() - listed:.1f}s; not: "
              + ", ".join(urllib.parse.urlsplit(to).netloc for to, p in pages.items() if not (p.get("done") and says(p))),
              file=sys.stderr, flush=True)
    out.append("Answer from what was read here when it holds the answer; else read one more page in full "
               '(open "contents of link N") or search with other words.')
    return "\n---\n".join(out)


def _stem(word: str) -> str:
    """Without most Turkish endings: "termosu" and "termoslar" are "termos"."""
    return word[:max(5, len(word) - 3)] if len(word) > 5 else word


def scheme(url: str) -> str:
    """`url` with the scheme of the page in front when it is on the same site:
    browsers hide it, so the model has to guess."""
    now = urllib.parse.urlsplit(snapshot(browser() or 0, 1.5).get("url") or "")
    at = urllib.parse.urlsplit(url)
    return at._replace(scheme=now.scheme).geturl() if now.scheme and now.netloc == at.netloc else url


def find(start: str | None, wanted: str, stopped) -> str:
    """Look for `wanted` on a whole site: its pages are fetched beside each
    other, the most promising links and page 2, 3, 4... first. The best page is
    then shown in the browser. Raises OSError with a reason for the model."""
    import httpx
    global _shown
    front = snapshot(browser() or 0).get("url") or ""
    start = start or front
    if not start.startswith("http"):
        raise OSError("no web page is in front")
    words = {_stem(w) for w in winapps.fold(wanted).split() if len(w) > 1}
    host = urllib.parse.urlsplit(start).netloc.removeprefix("www.")
    end, seen, pages, waiting = time.monotonic() + FIND_S, {start.split("#")[0]}, [], {}

    def score(text: str) -> float:
        have = winapps.fold(text)
        return sum(w in have for w in words) / max(1, len(words))

    def rank(name: str, to: str) -> float:
        at = urllib.parse.urlsplit(to)
        pager = re.fullmatch(r"\W*(\d{1,3}|sonraki\W*|next\W*|ileri\W*|[›»>]+)\W*", name.strip(), re.I) \
            or re.search(r"(page|sayfa|p|pg)[=/-]?\d+", at.path + "?" + at.query, re.I)
        return score(name + " " + at.path) * 2 + bool(pager)

    with httpx.Client(follow_redirects=True, timeout=5, headers=HEADERS) as web, futures.ThreadPoolExecutor(8) as pool:
        def get(url):
            r = web.get(url)
            return _bare(r.text, str(r.url)) if r.is_success and "html" in r.headers.get("content-type", "") else None
        todo = [(9.0, start)]
        if front.startswith("http") and front != start and urllib.parse.urlsplit(front).netloc.removeprefix("www.") == host:
            todo.append((8.9, front))  # the address a model writes for a site is not always one of its pages
            seen.add(front.split("#")[0])
        if _shown and _shown[0].split("#")[0] not in seen and urllib.parse.urlsplit(_shown[0]).netloc.removeprefix("www.") == host:
            todo.append((8.8, _shown[0]))  # nor is the one in front: it may be an error page
            seen.add(_shown[0].split("#")[0])
        while (todo or waiting) and time.monotonic() < end and not stopped():
            todo.sort(key=lambda t: -t[0])
            while todo and len(waiting) < 8 and len(pages) + len(waiting) < FIND_PAGES:
                url = todo.pop(0)[1]
                waiting[pool.submit(get, url)] = url
            if not waiting:
                break
            done, _ = futures.wait(waiting, timeout=.2, return_when=futures.FIRST_COMPLETED)
            for job in done:
                url = waiting.pop(job)
                page = None if job.exception() else job.result()
                if not page:
                    continue
                page["fit"] = score(page["title"]) + score(page["text"])
                pages.append(page)
                for name, to in page["links"]:
                    at, key = urllib.parse.urlsplit(to), to.split("#")[0]
                    if at.scheme in ("http", "https") and at.netloc.removeprefix("www.") == host and key not in seen:
                        seen.add(key)
                        todo.append((rank(name, to), key))
            if any(p["fit"] >= 2 for p in pages):
                break  # a page whose title and text both hold every word
        pool.shutdown(wait=False, cancel_futures=True)
    best = sorted((p for p in pages if p["fit"]), key=lambda p: -p["fit"])[:4]
    if not best:
        raise OSError(f"nothing about it on {len(pages)} pages of {host}; use the site's own search or read its pages")
    if not _same(start, best[0]["url"]):
        os.startfile(best[0]["url"])
        _shown = (best[0]["url"], browser())
    out = [f'Looked for "{wanted}" on {len(pages)} pages of {host}; the first one below is now shown in the browser.']
    for page in best:
        out.append(f'Page "{page["title"]}" <{page["url"]}>\n' + reading.passages([_tidy(page["text"])], words, TEXT // 3))
    return "\n---\n".join(out)


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t\xa0]+", " ", text.replace("\r", "\n").replace("\ufffc", " "))
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def _page(url: str, shot: dict, words: set[str]) -> str:
    text = _tidy(shot["text"])
    links = _links(url, shot.get("links") or [], words)
    body = text if len(text) <= TEXT else reading.passages([text], words, TEXT)
    if SEARCH.search(url):
        links.append("These are only results, not an answer: now read the best one or two of them (open \"contents of "
                     "link N\"), a manual, PDF or specification of the maker first.")
    return f"Page \"{shot.get('title') or ''}\" <{url}>\n{body}" + ("\nLinks:\n" + "\n".join(links) if links else "")
