"""Builds what the user describes as one web page while they watch: a game, a tool, a
simulation, a drawing, an invitation, a chart. Each is one HTML file in Documents\\Kuzgun
that needs nothing else, and is changed later by a sentence.

The browser gets the page from here as the model writes it: the code runs down a panel
beside the picture that grows with it. When it is finished the page tries itself, and what
it reports as broken goes back to the model once.
"""
from __future__ import annotations

import contextlib
import http.server
import os
import re
import threading
import time
import urllib.parse

import winapps

# As parse_line writes it.
LINE = re.compile(r"(make|change) page (.+)", re.I | re.S)
TRIAL_S = 1.6  # a page shows its mistakes in the first moments, or not by itself
LONGEST_S = 150
KEPT_S = 240
PORT = 47811
PROMPT = """You make and change web pages that are one HTML file each: whatever the user describes, whether a game, a tool, a simulation, a drawing, an invitation or a chart.

Asked to MAKE one, reply with the file and nothing else, from <!DOCTYPE html> to </html>: no word before or after it, no code fence.
- It works alone: all CSS and JavaScript inside, no libraries, no files, fonts or pictures from elsewhere. Draw with canvas, SVG and CSS; sounds with WebAudio, started by the first click or key.
- In this order: <meta charset>, <title>, <style>, what is to be seen, then one <script> last. The user watches the page appear while you write.
- It runs in Chrome in a window of 1366x650 and fits it without scrolling when it is a game, a tool or a picture; it follows the window's size.
- All words in the user's language.
- A game is one people play twice: a start screen that says the keys (Enter, space or a click starts it), arrow keys and WASD and the mouse, something to do besides dodging (shoot, collect, build), two or three kinds of opponents or things, a power-up, score with the best one kept, lives or a goal, levels that grow harder, short sounds, an end with "again". The arrow keys and space never scroll the page; motion by the time passed (requestAnimationFrame); bursts of particles, glow, a shake, numbers that pop up.
- The look is a designer's own for this one thing: a clear idea, few colours that fit it, large type, room, small motions. Not the usual purple gradient with cards.
- Check in your head that every name is defined before it is used and every button does something.
- Compact code, no comments, at most about 250 lines: spend them on what the user sees and does.

Asked to CHANGE one, you get the file and what the user wants. Reply only with the pieces to replace, each written exactly so:
<<<<
lines exactly as they are in the file, enough of them to be found only once
====
the lines that take their place
>>>>
Nothing before, between or after them. As few and as small as the change needs; everything else stays as it is. All CSS and JavaScript stay inside the file, nothing is loaded from elsewhere. When most of the file has to change, reply with the whole new file instead, from <!DOCTYPE html> to </html>."""
PIECE = re.compile(r"<<<<+[^\n]*\n(.*?)\n?====+[^\n]*\n(.*?)\n?>>>>+", re.S)
# Beside the finished page, not in its file: it loads itself again after a change and tells what breaks.
WATCH = """<script>(()=>{const tell=m=>navigator.sendBeacon("/broken?NAME",String(m).slice(0,400));
addEventListener("error",e=>tell(e.message+" (line "+e.lineno+")"));addEventListener("unhandledrejection",e=>tell(e.reason));
new EventSource("/changed?NAME").onmessage=()=>location.reload()})()</script>"""
STAGE = """<!DOCTYPE html><html lang=tr><meta charset=utf-8><title>TITLE</title><style>
html,body{margin:0;height:100%;background:#0c0d10;overflow:hidden}
iframe{position:fixed;inset:0;width:100%;height:100%;border:0;background:#0c0d10;opacity:.0;transition:opacity .6s}
iframe.on{opacity:1}
#code{position:fixed;left:0;top:0;bottom:0;width:min(46vw,620px);box-sizing:border-box;padding:22px 26px 60px;overflow:hidden;color:#c9d1e4;
background:#101218f2;box-shadow:12px 0 60px #000a;font:12.5px/1.55 "Cascadia Code",Consolas,monospace;white-space:pre-wrap;word-break:break-all;
transition:transform .55s cubic-bezier(.7,0,.2,1);display:flex;flex-direction:column;justify-content:flex-end}
#bar{position:fixed;left:0;bottom:0;width:min(46vw,620px);box-sizing:border-box;padding:14px 26px;font:600 13px "Segoe UI",sans-serif;color:#fff;
background:#101218;transition:transform .55s cubic-bezier(.7,0,.2,1)}
#bar b{color:#62b7ff}.end #code,.end #bar{transform:translateX(-104%)}
#text i{font-style:normal;color:#62b7ff}
</style><iframe src="/NAME?raw" id=f></iframe><div id=code><div id=text></div></div><div id=bar><b id=n>0</b> satır</div><script>
(async()=>{const r=(await fetch("/NAME?raw")).body.getReader(),d=new TextDecoder();let all="",shown="",lines=1,open=true;
const draw=()=>{if(shown.length<all.length){shown=all.slice(0,shown.length+Math.max(3,Math.ceil((all.length-shown.length)/9)));
text.textContent=shown.slice(-3600);n.textContent=shown.split("\\n").length}
if(/<(body|canvas|main|svg|div|h1)/i.test(shown))f.className="on";
if(open||shown.length<all.length)requestAnimationFrame(draw);else{document.body.className="end";setTimeout(()=>location.replace("/NAME"),560)}};
draw();for(;;){const{done,value}=await r.read();if(done)break;all+=d.decode(value,{stream:true})}open=false})()</script>"""


class Page:
    """One page: its text as far as it is written, and who waits for more of it."""

    def __init__(self, name: str, title: str, path: str, text: str = "", done: bool = False):
        self.name, self.title, self.path, self.text, self.done = name, title, path, text, done
        self.more = threading.Condition()
        self.version, self.broken = 0, []
        self.tabs = 0  # how many browser tabs show it

    def add(self, piece: str = "", done: bool = False) -> None:
        with self.more:
            self.text += piece
            self.done = self.done or done
            self.more.notify_all()

    def put(self, text: str) -> None:
        with self.more:
            self.text, self.version, self.broken = text, self.version + 1, []
            self.more.notify_all()

    def pieces(self):
        at = 0
        while True:
            with self.more:
                self.more.wait_for(lambda: len(self.text) > at or self.done, 60)
                piece, done = self.text[at:], self.done
            at += len(piece)
            if piece:
                yield piece
            elif done:
                return


pages: dict[str, Page] = {}
_last: Page | None = None
_server = None


class _Serve(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _head(self, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

    def _piece(self, text: str) -> None:
        data = text.encode("utf-8", "replace")
        self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
        self.wfile.flush()

    def do_GET(self):
        at = urllib.parse.urlsplit(self.path)
        name = urllib.parse.unquote(at.path.strip("/"))
        page = _find(urllib.parse.unquote(at.query) if name == "changed" else name)
        if not page:
            self.send_error(404)
            return
        with contextlib.suppress(OSError):  # the tab was closed
            if name == "changed":
                self._head("text/event-stream")
                seen, page.tabs = page.version, page.tabs + 1
                try:
                    while True:
                        with page.more:
                            page.more.wait_for(lambda: page.version != seen, 2)
                        self._piece("data: new\n\n" if page.version != seen else ": still here\n\n")
                        seen = page.version
                finally:
                    page.tabs -= 1
            self._head("text/html")
            slug = urllib.parse.quote(page.name)
            if at.query == "raw":
                for piece in page.pieces():
                    self._piece(piece)
            elif not page.done:
                self._piece(STAGE.replace("NAME", slug).replace("TITLE", page.title.replace("<", "")))
            else:
                self._piece(WATCH.replace("NAME", slug) if not page.text.lstrip().lower().startswith("<!doctype") else
                            re.sub(r"(?i)^\s*<!doctype[^>]*>", lambda m: m[0] + WATCH.replace("NAME", slug), page.text, count=1))
            self.wfile.write(b"0\r\n\r\n")

    def do_POST(self):
        if self.headers.get("Origin", _origin()) != _origin():
            self.send_error(403)  # another site's page
            return
        said = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4000)).decode("utf-8", "replace")
        if page := pages.get(urllib.parse.unquote(urllib.parse.urlsplit(self.path).query)):
            if said not in page.broken and len(page.broken) < 5:
                page.broken.append(said)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


class _Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows two engines would share the port
    daemon_threads = True


def _origin() -> str:
    return f"http://127.0.0.1:{_server.server_port}"


def _find(name: str) -> Page | None:
    """The page of this name, also one made before Kuzgun was started anew."""
    if name not in pages and re.fullmatch(r"[\w() -]+", name):
        with contextlib.suppress(OSError), open(os.path.join(folder(), name + ".html"), encoding="utf-8") as f:
            pages[name] = Page(name, name, f.name, f.read(), True)
    return pages.get(name)


def _address(page: Page) -> str:
    global _server
    if _server is None:
        try:  # always the same place: a game finds its best score again
            _server = _Server(("127.0.0.1", PORT), _Serve)
        except OSError:
            _server = _Server(("127.0.0.1", 0), _Serve)
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    return f"{_origin()}/{urllib.parse.quote(page.name)}"


def folder() -> str:
    return os.path.join(winapps.known_folder("Documents"), "Kuzgun")


def _slug(title: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", winapps.fold(title)))[:48].strip("-") or "sayfa"


def _latest() -> Page | None:
    """The page made last, also before Kuzgun was started anew."""
    if _last:
        return _last
    with contextlib.suppress(OSError):
        files = [e for e in os.scandir(folder()) if e.name.lower().endswith(".html")]
        if files:
            newest = max(files, key=lambda e: e.stat().st_mtime)
            text = open(newest.path, encoding="utf-8").read()
            name = os.path.splitext(newest.name)[0]
            return Page(name, name, newest.path, text, True)
    return None


def shown() -> str:
    """The title of the page made last, while the browser has it open."""
    return _last.title if _last and _last.tabs else ""


def _bare(text: str) -> str:
    """The file alone, without a fence or words around it."""
    start = re.search(r"(?i)<!doctype|<html|<svg", text)
    end = text.lower().rfind("</html>")
    return text[start.start() if start else 0:end + 7 if end > 0 else None].strip() + "\n"


def changed(text: str, reply: str) -> str | None:
    """`text` with the reply's pieces in place; None when one of them is not to be found."""
    pieces = PIECE.findall(reply)
    if not pieces:
        whole = _bare(reply)
        return whole if "</html>" in whole.lower() else None
    for old, new in pieces:
        if not old.strip():
            return None
        if text.count(old) != 1:  # the same lines with other spaces before them
            loose = r"[ \t]*" + r"\s*\n\s*".join(re.escape(line.strip()) for line in old.strip().split("\n"))
            if len(hits := re.findall(loose, text)) != 1:
                return None
            old = hits[0]
        text = text.replace(old, new, 1)
    return text


_writer, _ready, _leave = None, None, None  # the model that writes, its process being started, when it goes


def writer(like, effort: str | None = None, name: str = ""):
    """The model that writes pages (`name`, or the task's own), on its own conversation beside the task's. Its process
    starts now and stays for a while after the last page: what was made is mostly changed right away."""
    global _writer, _ready
    import asyncio
    from freefall.providers import get_provider
    name = name or like.name
    if _writer is None or _writer.name != name:
        leave()
        _writer = get_provider(name, None)
        if hasattr(_writer, "warm"):
            _writer.effort, _writer.workdir = effort, like.workdir
            _ready = asyncio.ensure_future(_writer.warm(PROMPT) if name.startswith("claude-cli:") else _writer.warm())
    _stay()
    return _writer


def _stay() -> None:
    global _leave
    import asyncio
    if _leave:
        _leave.cancel()
    _leave = asyncio.get_running_loop().call_later(KEPT_S, leave)


def leave() -> None:
    """The writer's processes end."""
    global _writer, _ready
    from freefall.providers import claude_cli
    for talk in (getattr(_writer, "_talk", None), getattr(_writer, "_spare", None)):
        if talk:
            claude_cli._kill(talk.proc)
    _writer = _ready = None


async def _write(provider, ask: str, tell):
    """The model's reply, piece by piece to `tell`."""
    from freefall.types import Message
    reply = ""
    if provider is _writer and _ready:
        await _ready
    async for piece in provider.stream([Message("system", PROMPT), Message("user", ask)], max_tokens=16000):
        reply += piece
        tell(piece)
    return reply


_making = None  # the page being written; it goes on when the user speaks up meanwhile


async def run(line: re.Match, request: str, provider, step, show, spoken_to=lambda: False) -> tuple[str, str]:
    """As _run. When the user says something while it is written (`spoken_to`), the writing goes on by itself
    and the next line about it waits for its end; when the user stops the task, it stops."""
    import asyncio
    global _making
    if _making and not _making.done():
        await asyncio.wait({_making})
    work = _making = asyncio.ensure_future(_run(line, request, provider, step, show))
    work.add_done_callback(lambda w: w.cancelled() or w.exception())  # nobody may be waiting for it any more
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        if not spoken_to():
            work.cancel()
        raise


async def _run(line: re.Match, request: str, provider, step, show) -> tuple[str, str]:
    """(what was done, for the model; its title). `step(lines)` is told how far it is, `show(url)` opens the
    browser there, `show(None)` only brings it to the front.
    Raises OSError with a reason."""
    import asyncio
    global _last
    new, what = line[1].lower() == "make", line[2].strip()
    began, page = time.monotonic(), None if new else _latest()
    if not new and not page:
        raise OSError("no page has been made yet: use make")
    ask = f"{'MAKE' if new else 'CHANGE'}: {what}\nThe user's own words: {request}"
    told = 0.0

    def tell(_):
        nonlocal told
        if time.monotonic() - told > .4:
            told = time.monotonic()
            step(page.text.count("\n") + 1 if new else 0)

    async with asyncio.timeout(LONGEST_S):
        if new:
            title = re.split(r"\s*[:|\n]\s*", what)[0][:60].strip(" \"'") or "Sayfa"
            await asyncio.to_thread(os.makedirs, folder(), exist_ok=True)
            import files
            path = files._free(os.path.join(folder(), _slug(title) + ".html"))
            page = Page(os.path.splitext(os.path.basename(path))[0], title, path)
            pages[page.name] = page
            head = ""

            def grow(piece):
                nonlocal head
                if not page.text:  # nothing before the file itself is shown
                    head += piece
                    if not (start := re.search(r"(?i)<!doctype|<html|<svg|<meta|<title", head)):
                        return
                    piece = head[start.start():]
                page.add(piece)
                tell(piece)
            await asyncio.to_thread(show, _address(page))
            try:
                reply = await _write(provider, ask, grow)
            finally:  # also when the user has stopped it: the browser is not left waiting
                page.text = _bare(page.text) if "</html>" in page.text.lower() else page.text
                page.add(done=True)
            if "<" not in reply:
                raise OSError("the page was not written")
            _last = page
        else:
            pages.setdefault(page.name, page)
            await _change(page, provider, ask, tell)
            _last = page
            await asyncio.to_thread(show, None if page.tabs else _address(page))  # a tab that has it loads it again by itself
        await asyncio.to_thread(_save, page)
        await asyncio.sleep(TRIAL_S + (.6 if new else 0))
        if page.broken:
            step(-1)
            wrong = "; ".join(page.broken)
            with contextlib.suppress(OSError):
                await _change(page, provider, f"CHANGE: the page reports these errors when it is opened, mend them: {wrong}", tell)
                await asyncio.to_thread(_save, page)
    lines = page.text.count("\n") + 1
    return (f'the page "{page.title}" is open in the browser and kept as "{page.path}" ({lines} lines, '
            f'{time.monotonic() - began:.0f} s). To change it later: change page "what to change"'), page.title


async def _change(page: Page, provider, ask: str, tell) -> None:
    ask = f"{ask}\n\nThe file:\n{page.text}"
    text = changed(page.text, await _write(provider, ask, tell))
    if not text:  # a piece was not copied exactly: once more, whole
        text = changed(page.text, await _write(provider, ask + "\n\nReply with the whole new file this time, not with pieces.", tell))
    if not text:
        raise OSError("the change could not be made; say it in other words")
    page.put(text)


def _save(page: Page) -> None:
    with open(page.path, "w", encoding="utf-8", newline="\n") as out:
        out.write(page.text)
