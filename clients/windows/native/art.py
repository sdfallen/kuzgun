"""Draws what the user wants the way an illustrator does: the strong model writes the picture as vectors, from back to
front, a hidden browser turns what is there so far into pixels, and in Paint it grows before the user's eyes. Another
program gets the finished picture pasted; where only a pen works, its lines are drawn with the mouse.

Every picture is kept in Documents\\Kuzgun\\Resimler, and is changed later by a sentence.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import os
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import ear
import maker
import winapps

# As parse_line writes it.
LINE = re.compile(r"(?P<verb>draw|change) picture (?:(?P<here>here(?: \d+ ?x ?\d+)?) |by hand (?P<box>\d+ \d+ \d+ \d+) )?(?P<what>.+)", re.I | re.S)
PROFILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "easel"
WIDE = 1000  # the picture's own width: short numbers, wherever it is shown
FIRST_S, GROW_S = 2.5, 3.5  # the first look at what is there of it, and the next ones
IDLE_S = 300  # the hidden browser goes when nothing was drawn for this long
START_S = 15
ALIKE = 14  # of 255, the mean difference of two small looks at the same picture
PROMPT = """You are an illustrator. You reply with one SVG and nothing else: no word before or after it, no code fence.

Asked to DRAW a picture, you draw it as <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 W H"> in the size you are given, one element per line. No text unless it is asked for; no script, image, foreignObject, animation or address from elsewhere.
- The user watches it grow while you write: write it from back to front, the way a painter works. Sky and ground first, then the large shapes, shadow and light on them, details, highlights last. A gradient, clipPath or filter stands in its own <defs> right before its first use.
- Before you write, settle in your mind: the one thing the picture is about, large (it fills about two thirds of the height), its pose, and what makes it recognisable at once; true proportions (head to body, eyes on the head, joints, wheels to car); where the light comes from; four to six colours that belong together.
- Draw forms, not symbols: outlines are <path> with C and S curves that flow into each other, limbs grow out of the body, nothing hovers or ends open. No creature made of circles and rectangles. Each form gets its colour or a gradient, a darker shape on the side away from the light, a lighter one towards it, both clipped to it; a soft shadow on the ground.
- Faces: eyes level and of the same size with lid, iris, pupil and a small highlight; nose or muzzle, mouth and brows give the expression. Hands and paws have fingers. Fur, scales, leaves and feathers are suggested by a few dozen well placed strokes, not everywhere.
- A simple background with depth: far things paler and smaller. None at all when the user wants a logo, a sticker, or the thing alone.
- What is repeated (petals, windows, scales) is defined once and placed with <use>. 90 to 200 elements, coordinates without decimals.
- When the user wants something simple, a sketch, a diagram, a logo or a colouring page, draw it in that manner instead, with as few elements as that needs, just as carefully.

Asked for PIXEL ART, W and H are its real pixels: only <rect> on whole numbers, one for each run of the same colour, with shape-rendering="crispEdges" on the svg. It fills the canvas but for a pixel or two at the edge. A clear silhouette, a dark outline of the colour's own hue, 4 to 12 colours, light from above left, no gradients, no single stray pixels, no background unless it is asked for.

Asked to ADD to a picture that is not yours, you see it. Reply with an SVG of the same size that holds only what is new, in the picture's own manner, placed and sized so that it belongs there: what it does not cover stays as it is. To take something away or give it another colour, cover it exactly with what should be seen there.

Asked to draw BY HAND, there is only one pen of one colour: line art, 15 to 60 elements, all <path> with fill="none" stroke="black", long flowing lines, the outline first, then the inner lines that give it form and expression. No shading, no filled areas, no background, no <defs>.

Asked to CHANGE a picture of yours, you see it and get its SVG. """ + maker.PIECES + """ When most of it has to change, reply with the whole new SVG instead."""
STAGE = ("<meta charset=utf-8><meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:\">"
         "<style>html,body{margin:0;overflow:hidden}body>div{position:fixed;inset:0;background-size:100% 100%}body>div>svg{position:absolute;inset:0;width:100vw;height:100vh}</style><body><div></div>")
# Found by its place: a picture has names of its own in it, and "p" was once a petal's.
SHOW = "((s,u)=>{const p=document.body.firstElementChild;p.style.backgroundImage=u?`url(${u})`:'none';p.innerHTML=s;const v=p.querySelector('svg');if(v)v.setAttribute('preserveAspectRatio','none');return !!v})"
# Every outline as points on the screen of the hidden browser, a new line where the pen is lifted.
LINES = """[...document.body.firstElementChild.querySelectorAll('path,line,polyline,polygon,circle,ellipse,rect')].filter(e=>!e.closest('defs,clipPath,mask')).flatMap(e=>{
const n=e.getTotalLength(),m=e.getScreenCTM(),out=[];let one=[],was=null;if(!(n>2)||!m)return[];
for(let i=0,k=Math.ceil(n/3);i<=k;i++){const q=e.getPointAtLength(n*i/k),a=[m.a*q.x+m.c*q.y+m.e,m.b*q.x+m.d*q.y+m.f];
if(was&&Math.hypot(q.x-was.x,q.y-was.y)>n/k+2){if(one.length>1)out.push(one);one=[]}one.push(a);was=q}
if(one.length>1)out.push(one);return out})"""
_last = None  # the picture drawn last
held = None  # the Paint window that has the selection in hand since a picture was pasted, not its brush
_desk = maker.Writer(PROMPT)


class Picture:
    def __init__(self, title: str, svg: str, image, path: str):
        self.title, self.svg, self.image, self.path, self.at = title, svg, image, path, time.monotonic()


class Easel:
    """The hidden browser that shows the picture as far as it is written."""

    def __init__(self):
        self.lock, self.process, self.tab, self.count, self.size, self.timer = threading.Lock(), None, None, 0, None, None

    def warm(self) -> None:
        with self.lock:
            self._up()

    def _up(self) -> None:
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(IDLE_S, self.close)
        self.timer.daemon = True
        self.timer.start()
        if self.tab and self.process.poll() is None:
            return
        self._down()
        exe = ear.browser()
        if not exe:
            raise OSError("no Chrome or Edge on this PC")
        from websockets.sync.client import connect
        PROFILE.mkdir(parents=True, exist_ok=True)
        port = PROFILE / "DevToolsActivePort"
        port.unlink(missing_ok=True)
        self.process = subprocess.Popen(
            [exe, "--headless=new", f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
             "--disable-gpu", "--mute-audio", "--hide-scrollbars", "--remote-debugging-port=0",
             "data:text/html;base64," + base64.b64encode(STAGE.encode()).decode()],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ear._bind(self.process)
        end = time.monotonic() + START_S
        while time.monotonic() < end and self.process.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port.read_text().split()[0]}/json", timeout=2) as reply:
                    page = next(t for t in json.load(reply) if t["type"] == "page" and t["url"].startswith("data:"))
                self.tab, self.size = connect(page["webSocketDebuggerUrl"], max_size=None), None
                while time.monotonic() < end and not self._value("!!document.body?.firstElementChild"):
                    time.sleep(.05)
                return
            except (OSError, StopIteration, IndexError, ValueError):
                time.sleep(.05)
        self._down()
        raise OSError("the hidden browser did not start")

    def _say(self, method: str, **params) -> dict:
        self.count += 1
        self.tab.send(json.dumps(dict(id=self.count, method=method, params=params)))
        while True:
            told = json.loads(self.tab.recv(timeout=30))
            if told.get("id") == self.count:
                if "error" in told:
                    raise OSError(f"the hidden browser: {told['error'].get('message')}")
                return told["result"]

    def _value(self, script: str):
        return self._say("Runtime.evaluate", expression=script, returnByValue=True)["result"].get("value")

    def _set(self, svg: str, size, under) -> None:
        """Shows it. The browser may have ended meanwhile: once more, then."""
        for again in (True, False):
            self._up()
            try:
                if self.size != size:
                    self._say("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
                    self._say("Emulation.setDefaultBackgroundColorOverride", color=dict(r=0, g=0, b=0, a=0))
                    self.size = size
                if not self._value(f"{SHOW}({json.dumps(svg)},{json.dumps(under)})"):
                    raise ValueError("no picture in it")
                return
            except ValueError:
                raise
            except Exception:
                self._down()
                if not again:
                    raise

    def picture(self, svg: str, size: tuple[int, int], under: str | None = None):
        """`svg`, also when it is only begun, on top of `under` (an address of its own: data:)."""
        from PIL import Image
        with self.lock:
            self._set(svg, size, under)
            shot = self._say("Page.captureScreenshot", format="png", optimizeForSpeed=True)["data"]
        return Image.open(io.BytesIO(base64.b64decode(shot))).convert("RGBA")

    def lines(self, svg: str, size: tuple[int, int]) -> list[list[tuple[float, float]]]:
        with self.lock:
            self._set(svg, size, None)
            return [slim([tuple(q) for q in line]) for line in self._value(LINES) or []]

    def _down(self) -> None:
        if self.tab:
            try:
                self.tab.close()
            except Exception:
                pass
        if self.process and self.process.poll() is None:
            self.process.terminate()
        self.tab = self.process = None

    def close(self) -> None:
        with self.lock:
            self._down()


_easel = Easel()


def wake(like, effort: str | None = None, name: str = ""):
    """A picture is about to be wanted: its writer and the hidden browser start."""
    threading.Thread(target=_try, args=(_easel.warm,), daemon=True).start()
    return _desk.wake(like, effort, name)


def _try(what) -> None:
    try:
        what()
    except Exception:  # said when it is needed
        pass


def slim(line, off: float = .5):
    """The same line with the points left out that lie on it anyway."""
    if len(line) < 3:
        return line
    (x1, y1), (x2, y2) = line[0], line[-1]
    long = math.hypot(x2 - x1, y2 - y1)
    far = [abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / long if long > 1 else math.hypot(x - x1, y - y1) for x, y in line]
    at = max(range(len(line)), key=far.__getitem__)
    return slim(line[:at + 1], off)[:-1] + slim(line[at:], off) if far[at] > off else [line[0], line[-1]]


def begun(text: str) -> str:
    """The picture as far as it can be shown: up to its last whole element."""
    start = re.search(r"(?i)<svg\b", text)
    return text[start.start():text.rfind(">") + 1] if start else ""


def alike(a, b) -> bool:
    """Do two pictures of the same place show the same?"""
    from PIL import ImageChops, ImageStat
    from keys import on_white
    a, b = (on_white(i).resize((96, 60)) for i in (a, b))
    return max(ImageStat.Stat(ImageChops.difference(a, b)).mean) < ALIKE


def empty(image) -> bool:
    from keys import on_white
    return all(low == high for low, high in on_white(image).getextrema())


def _frame(image):
    """As the model gets to see it."""
    from freefall.types import Frame
    from keys import on_white
    out, small = io.BytesIO(), on_white(image)
    small.thumbnail((WIDE, WIDE))
    small.save(out, "JPEG", quality=85)
    return Frame(out.getvalue(), *small.size, 0.0)


def _address(image) -> str:
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=1)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


class Paint:
    """Paint's canvas: the same place gets the picture again and again while it grows."""
    grows, pixels = True, None  # pixels: the size of a picture that is made of them

    def __init__(self, typist, hwnd: int):
        self.typist, self.hwnd, self.whole = typist, hwnd, True

    def place(self) -> tuple[int, int, int, int]:
        """Where a picture goes on the screen: all of the view, whatever the canvas is now."""
        import pen
        view = winapps.user32.FindWindowExW(self.hwnd, None, "MSPaintView", None)
        left, top, right, bottom = winapps.rect(view)
        at, edge = pen.MARGIN, 30  # for the scroll bars and the handles
        return left + at, top + at, right - edge, bottom - edge

    def shows(self, picture) -> bool:
        return bool(picture) and alike(_grab(self._box(picture.image)), picture.image)

    def _box(self, image):
        left, top = self.place()[:2]
        return left, top, left + image.width, top + image.height

    def now(self):
        """The canvas as far as it shows; None when it is empty."""
        import pen
        area = pen.canvas(self.hwnd)
        if not area or area[2] - area[0] < 20 or area[3] - area[1] < 20:
            return None
        at, move = winapps.ctypes.wintypes.POINT(), winapps.user32.SetCursorPos
        winapps.user32.GetCursorPos(winapps.ctypes.byref(at))
        over = area[0] <= at.x < area[2] and area[1] <= at.y < area[3]
        if over:  # the brush in hand shows its colour there
            move(at.x, area[1] - 2 * pen.MARGIN)
            time.sleep(.06)
        image = _grab(area)
        if over:
            move(at.x, at.y)
        return None if empty(image) and image.getpixel((5, 5)) == (255, 255, 255) else image

    def put(self, image, last: bool) -> bool:
        global held
        if not winapps.same_app(self.hwnd):
            if not last:
                return False  # the user is elsewhere: it goes on without them
            winapps.bring_front(self.hwnd)
        box = self._box(image)
        for _ in range(3 if last else 1):
            if not _lent(self.typist, image):
                continue
            held = self.hwnd
            self.typist.chord("control", "v")
            seen = winapps._wait(lambda: alike(_grab(box), image), 2.5)
            # It is no longer held, but part of the canvas; a new one is all of the canvas.
            if last and self.whole:
                self.typist.chord("control", "shift", "x")
            self.typist.chord("escape")
            if seen:
                return True
        return False


class Front:
    """The program in front: one paste, when it is finished."""
    grows, pixels = False, None

    def __init__(self, typist, hwnd: int):
        self.typist, self.hwnd = typist, hwnd

    def place(self):
        left, top, right, bottom = winapps.rect(self.hwnd)
        return 0, 0, max(480, min(1400, (right - left) * 7 // 10)), max(320, min(900, (bottom - top) * 7 // 10))

    def shows(self, picture) -> bool:
        return bool(picture)

    def now(self):
        return None

    def put(self, image, last: bool) -> bool:
        winapps.same_app(self.hwnd) or winapps.bring_front(self.hwnd)
        if not _lent(self.typist, image):
            return False
        self.typist.chord("control", "v")
        return True


def _lent(typist, image) -> bool:
    """Is the picture on the clipboard? While another program holds that, a paste would bring what the user copied last."""
    return any(typist.clipboard.lend_picture(image) or time.sleep(.2) for _ in range(5))


def _grab(box):
    import mss
    from PIL import Image
    with mss.MSS() as screen:
        shot = screen.grab(dict(left=box[0], top=box[1], width=box[2] - box[0], height=box[3] - box[1]))
    return Image.frombytes("RGB", shot.size, bytes(shot.raw), "raw", "BGRX")


def folder() -> str:
    return os.path.join(maker.folder(), "Resimler")


def known(in_front: bool) -> str:
    """What the planner is told of the picture drawn last."""
    if not _last or not in_front and time.monotonic() - _last.at > IDLE_S:
        return ""
    return (f'The picture "{_last.title}" was drawn by you and is kept as "{_last.path}". A wish about it (another colour, something added, moved, '
            'larger, better) is the one line change picture "what to change", never picture and no paint lines.')


async def run(line: re.Match, request: str, provider, board, step=lambda: None, spoken_to=lambda: False) -> str:
    """Draws on `board`; what was done, for the model. Raises OSError with a reason."""
    return await maker.going_on(_run(line, request, provider, board, step), spoken_to)


async def _run(line, request, provider, board, step) -> str:
    global _last
    began, what = time.monotonic(), line["what"].strip()
    left, top, right, bottom = await asyncio.to_thread(board.place)
    size = right - left, bottom - top
    if board.pixels:
        size = tuple(min(max(n, 8), 512) for n in board.pixels)
    mine = _last if await asyncio.to_thread(board.shows, _last) else None
    there = None if mine else await asyncio.to_thread(board.now)
    ask, under, seen, own = f"The user's own words: {request}", None, (), None
    if there is not None:  # somebody else's drawing is never painted over, nor cut down to what shows of it
        board.whole = False
        size, seen, under = there.size, [_frame(there)], _address(there)
        ask = f"ADD, W={WIDE} H={round(WIDE * size[1] / size[0])}: {what}\n{ask}"
    elif line["verb"].lower() == "change":
        if not _last:
            raise OSError('there is no picture to change: draw one with picture "what it shows"')
        own, seen, size = _last, [_frame(_last.image)], _last.image.size
        ask = f"CHANGE: {what}\n{ask}\n\nIts SVG:\n{own.svg}"
    elif board.pixels:
        ask = f"PIXEL ART, W={size[0]} H={size[1]}: {what}\n{ask}"
    else:
        ask = f"DRAW, W={WIDE} H={round(WIDE * size[1] / size[0])}: {what}\n{ask}"
    text, drawn = "", 0

    def tell(piece):
        nonlocal text
        text += piece

    async def look(last=False):
        image = await asyncio.to_thread(_easel.picture, begun(text), size, under)
        if not empty(image):
            return image, await asyncio.to_thread(board.put, image, last)
        return None, False
    async with asyncio.timeout(maker.LONGEST_S):
        writing = asyncio.ensure_future(_desk.write(provider, ask, tell, seen))
        try:
            wait = FIRST_S
            while not writing.done():
                await asyncio.wait({writing}, timeout=wait)
                step()
                # What is only begun is shown where it can be drawn over, and only when there is more of it.
                if board.grows and not own and not writing.done() and (count := begun(text).count("\n")) > drawn + 3:
                    drawn, wait = count, GROW_S
                    try:
                        await look()
                    except OSError:
                        raise
                    except Exception:  # half a picture may not be one yet
                        pass
            reply = await writing
        finally:
            writing.cancel()
        text = maker.changed(own.svg, reply, "</svg>") if own else maker._bare(reply, "</svg>")
        if own and not text:  # a piece was not copied exactly: once more, whole
            text = maker.changed(own.svg, await _desk.write(provider, ask + "\n\nReply with the whole new SVG this time, not with pieces.",
                                                            lambda piece: None, seen), "</svg>")
    if not text or "<svg" not in text or "</svg>" not in text:
        raise OSError("the picture was not drawn to its end")
    image, there = await look(True)
    if image is None:
        raise OSError("the picture is empty")
    title = re.split(r"\s*[:|\n,.]\s*", what if not own else own.title)[0][:50].strip(" \"'") or "Resim"
    path = await asyncio.to_thread(_keep, title, text, image)
    _last = Picture(title, text, image, path)
    return (f'the picture is {"finished" if there else "drawn, but could not be put into the program"} and kept as "{path}" ({time.monotonic() - began:.0f} s). '
            'What the user wants changed in it later is one line: change picture "what to change".')


def _keep(title: str, svg: str, image) -> str:
    import files
    os.makedirs(folder(), exist_ok=True)
    path = files._free(os.path.join(folder(), maker._slug(title) + ".png"))
    image.save(path)
    with open(path[:-4] + ".svg", "w", encoding="utf-8", newline="\n") as out:
        out.write(svg)
    return path


async def by_hand(line: re.Match, request: str, provider, size: tuple[int, int]) -> list[list[tuple[float, float]]]:
    """The strokes of a line drawing, inside a field of this size."""
    size = round(size[0]), round(size[1])
    ask = f"BY HAND, W={WIDE} H={round(WIDE * size[1] / size[0])}: {line['what'].strip()}\nThe user's own words: {request}"
    async with asyncio.timeout(maker.LONGEST_S):
        svg = begun(await _desk.write(provider, ask, lambda piece: None))
    lines = await asyncio.to_thread(_easel.lines, svg, size) if svg else []
    if not lines:
        raise OSError("no lines were drawn")
    wide, high = size
    return [[(min(max(x, 1), wide - 1), min(max(y, 1), high - 1)) for x, y in one] for one in lines]
