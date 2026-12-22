"""The clickable controls of the window in front, read through UI Automation.

Each turn the planner gets them as an element table (`#4 button "Kaydet"
@612,388`) next to the screenshot and may write `press #4` or `type #7 "..."`
instead of guessing pixels. freefall-uia.exe does the reading (managed UI
Automation, one cached FindAll); this module keeps it running, maps its screen
rects into the frame and checks an element is still there before a click.
A read that misses its short budget leaves the turn on pixels alone.
"""
import asyncio
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time

import winapps
from freefall.act.mapping import Mapping
from freefall.elements import ElementStore, parse_table

EXE = "freefall-uia.exe"
READ_S = 0.4  # per turn; the model waits for it (a file dialog takes about 0.3)
CHECK_S = 0.2  # per element line, just before its click
MAX_LISTED = 80  # each line is prompt tokens, and tokens are latency
ROLES = {"Edit": "textfield", "Hyperlink": "link", "ComboBox": "combobox", "SplitButton": "button"}
FIELDS = {"textfield", "combobox"}  # listed even without a name


def _exe() -> str | None:
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, EXE), os.path.join(here, "uia", EXE)):
        if os.path.isfile(path):
            return path
    return None


class Reader:
    """One freefall-uia.exe for this engine process, asked one line at a time.
    A request still running (a huge web page) is not waited for: the next
    one is skipped until its reply arrives."""

    def __init__(self):
        self.proc = None
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.pending = None  # id of the request without a reply yet
        self.replies = {}
        self.arrived = threading.Condition(self.lock)

    def start(self) -> bool:
        if self.proc and self.proc.poll() is None:
            return True
        exe = _exe()
        if not exe:
            return False
        try:
            self.proc = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            return False
        self.pending = None
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return True

    def _read(self, proc):
        for line in proc.stdout:
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            with self.arrived:
                if reply.get("id") == self.pending:
                    self.pending = None
                    self.replies = {reply["id"]: reply}  # a late reply nobody waits for is dropped next time
                self.arrived.notify_all()
        with self.arrived:
            self.pending = None
            self.arrived.notify_all()

    def ask(self, words: str, timeout_s: float) -> dict | None:
        with self.arrived:
            if self.pending is not None or not self.start():
                return None
            n = next(self.ids)
            try:
                self.proc.stdin.write(f"{words.split(' ', 1)[0]} {n} {words.split(' ', 1)[1]}\n".encode())
                self.proc.stdin.flush()
            except OSError:
                return None
            self.pending = n
            self.arrived.wait_for(lambda: n in self.replies or self.pending != n, timeout_s)
            return self.replies.pop(n, None)


reader = Reader()
behind = 0  # the window the user came from: read while Freefall's own composer has the keyboard


def warm() -> None:
    """Start the reader and make one real read, off the clock: the first one
    in a fresh process (JIT, UI Automation start-up) takes far longer than
    the turn budget."""
    if reader.start():
        hwnd = _front() or winapps.user32.FindWindowW("Shell_TrayWnd", None)  # small: never the whole desktop
        reader.ask(f"list {hwnd}", 3)
        reader.ask("at 0 0", 1)


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def front_is_ours() -> bool:
    hwnd = winapps.foreground()
    return bool(hwnd) and winapps._exe(winapps._pid(hwnd)).lower() == "freefall.exe"


def _front() -> int | None:
    """The window to read: the app in front, not the desktop or Freefall."""
    if front_is_ours():
        return behind if behind and winapps.user32.IsWindowVisible(behind) else None
    hwnd = winapps.foreground()
    return None if not hwnd or winapps.front_is_shell() else hwnd


def _to_frame(mapping: Mapping, x: int, y: int, w: int, h: int):
    """A screen rect clipped to the display, in frame pixels; None when off it."""
    left, top = max(x, mapping.origin_x), max(y, mapping.origin_y)
    right = min(x + w, mapping.origin_x + mapping.width_pt) - 1
    bottom = min(y + h, mapping.origin_y + mapping.height_pt) - 1
    if right <= left or bottom <= top:
        return None
    (fx, fy), (fr, fb) = mapping.to_shot(left, top), mapping.to_shot(right, bottom)
    return fx, fy, max(1, fr - fx + 1), max(1, fb - fy + 1)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", winapps.fold(text)))


def elements(reply: dict, mapping: Mapping, dialog: bool, task: str = "") -> list[dict]:
    """The helper's reply as `ax.elements` entries in frame pixels. On a
    crowded page the controls named like the request come first, so the cap
    never cuts the one the user asked for."""
    out, seen = [], set()
    asked = _words(task)
    for e in reply.get("els") or []:
        role = ROLES.get(e.get("role"), str(e.get("role", "")).lower())
        name = _clean(e.get("name"))
        if not name and role not in FIELDS:
            continue
        rect = _to_frame(mapping, e["x"], e["y"], e["w"], e["h"])
        if rect is None or (role, name, rect) in seen:
            continue
        seen.add((role, name, rect))
        el = dict(role=role, x=rect[0], y=rect[1], w=rect[2], h=rect[3])
        if name:
            el["title"] = name
        if dialog:
            el["layer"] = "dialog"
        out.append(el)
    if len(out) > MAX_LISTED:
        out.sort(key=lambda el: -len(asked & _words(el.get("title", ""))))  # stable: ties keep their order
    return [dict(el, n=n) for n, el in enumerate(out[:MAX_LISTED], 1)]


def read_front(hwnd: int | None = None):
    """(window, the helper's reply) for the window in front, or the given one."""
    hwnd = hwnd or _front()
    return hwnd, reader.ask(f"list {hwnd}", READ_S) if hwnd else None


def read_table(mapping: Mapping, seq: int, task: str = "", early=None):
    hwnd, reply = early if early and early[1] and early[0] == _front() else read_front()
    if hwnd is None:
        return None
    if not reply or "els" not in reply:
        return None
    buf = winapps.ctypes.create_unicode_buffer(64)
    winapps.user32.GetClassNameW(hwnd, buf, 64)
    els = elements(reply, mapping, dialog=buf.value == "#32770", task=task)
    if not els:
        return None
    return parse_table(dict(table=f"uia{reply['id']}", frame_seq=seq,
                            frame=[mapping.shot_w, mapping.shot_h], elements=els))


def scroll_to(text: str, hwnd: int | None = None) -> dict:
    """{"rect": ...} once `text` of the window in front has been scrolled into view."""
    hwnd = hwnd or _front()
    return (reader.ask(f"goto {hwnd} {' '.join(text.split())}", 3) or {}) if hwnd else {}


def still_there(el: dict, gx: float, gy: float) -> bool:
    """Does the control at the screen point still carry the element's name?
    An unanswered check does not block the click: the table is this turn's."""
    name = el.get("title")
    if not name:
        return True
    reply = reader.ask(f"at {round(gx)} {round(gy)}", CHECK_S)
    if not reply or "names" not in reply:
        return True
    return name in {_clean(n) for n in reply["names"]}


class LiveElements(ElementStore):
    """Reads the table for the frame a turn plans on, when the turn starts."""

    def __init__(self, ring, task="", early=None):
        """early: a read_front() already running for the first turn."""
        super().__init__()
        self.task = task
        self.early = early
        self.ring = ring

    async def wait_for(self, seq, width, height, timeout=0.3):
        frames = self.ring.latest(1)
        if not frames or (frames[-1].width, frames[-1].height) != (width, height):
            return None
        t = time.perf_counter()
        early, self.early = self.early, None
        early = await early if early else None
        table = await asyncio.to_thread(read_table, Mapping.for_frame(frames[-1]), seq, self.task, early)
        if os.environ.get("FREEFALL_TRACE"):
            print(f"{time.perf_counter():.3f}   elements: {len(table) if table else 0} "
                  f"in {(time.perf_counter() - t) * 1000:.0f} ms", file=sys.stderr, flush=True)
        if table is None:
            self.clear()
            return None
        self.put(table)
        return table


if __name__ == "__main__":  # timing probe: python uia.py [hwnd]
    reader.start()
    hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else _front()
    for _ in range(3):
        t = time.perf_counter()
        r = reader.ask(f"list {hwnd}", 5)
        print(f"{(time.perf_counter() - t) * 1000:.0f} ms (helper {r and r.get('ms')} ms),",
              len((r or {}).get("els") or []), "elements", (r or {}).get("error", ""))
    for e in ((r or {}).get("els") or [])[:12]:
        print(" ", e["role"], repr(e["name"]), e["x"], e["y"], e["w"], e["h"])
