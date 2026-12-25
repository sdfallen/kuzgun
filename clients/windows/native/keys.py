"""Writing text at the speed of the app it goes to, and only into that app: short
text as keys, long text by a paste that leaves the user's clipboard as it was."""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes

import winapps
from freefall.act import interrupt_win, windows
from freefall.act.events import OSEvent
from freefall.act.windows import KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, VK_NAMES, WindowsBackend

BURST = 20  # characters in one go; a check of the window in front goes between
AHEAD = 600  # characters an app may be behind; then SLOW_S after every burst, about as fast as apps take them
QUICK_S, SLOW_S = .002, .02
TAKEN_S = 8  # an app that has not taken its keys by then is not waited for
LOOK_S, IDLE_LOOKS, IDLE_CYCLES = .015, 3, 5_000_000  # a thread at work spends about 30 million in one look
THREAD_QUERY_LIMITED_INFORMATION = 0x0800
PASTE_FROM = 80  # characters
RESTORE_S = 1.5  # some apps read the clipboard a little after the keys
NO_PASTE = {"mintty.exe", "putty.exe", "vmconnect.exe", "mstsc.exe"}  # ctrl+v is something else there


class Elsewhere(RuntimeError):
    """Another window came to the front while text was being written."""


HOVER_S = .02
TOUCHED_S = .55  # Chrome takes the mouse for an echo of the finger this long after a tap


class Typist(WindowsBackend):
    max_type_chars = 20000

    def __init__(self):
        super().__init__()
        self.into, self.typed, self.clipboard = 0, 0, Clipboard()

    def post(self, e) -> None:
        if e.kind == "mouse_down" and (left := interrupt_win.tapped_at + TOUCHED_S - time.monotonic()) > 0 \
                and winapps._class(winapps.foreground()).startswith("Chrome_"):
            time.sleep(left)
        if e.kind in ("mouse_down", "mouse_drag", "scroll") and e.x is not None and winapps.let_through(e.x, e.y):
            # The window under the pill has not seen the pointer come: a ribbon takes no press without that.
            for beside in (1, 0):
                super().post(OSEvent("mouse_move", e.x + beside, e.y))
                time.sleep(HOVER_S)
        super().post(e)

    def write(self, text: str, interrupted=lambda: None) -> str | None:
        """Writes into the window in front and waits until its app has all of it. None, or why it was broken off."""
        self.into, self.typed = winapps.foreground(), 0
        text = text.replace("\r\n", "\n")
        exe = winapps._exe(winapps._pid(self.into))
        if len(text) >= PASTE_FROM and exe not in NO_PASTE and self.clipboard.lend(text):
            self.chord("control", "v")
            self.taken()
            return None
        for at in range(0, len(text), BURST):
            if why := interrupted():
                return why
            self._burst(text[at:at + BURST], exe)
        self.taken()
        return None

    def chord(self, *names: str) -> None:
        for up in (False, True):
            for name in reversed(names) if up else names:
                self._dispatch(self._vk_inputs(VK_NAMES[name], up=up))

    def _burst(self, part: str, exe: str) -> None:
        if self.into and not winapps.same_app(self.into):
            raise Elsewhere(f'"{winapps._title(winapps.foreground())}" came to the front after {self.typed} characters')
        # Windows 11's Notepad loses characters that come at once (public #1260).
        careful, inputs = exe == "notepad.exe" and sys.getwindowsversion().build >= 22000, []
        for ch in part:
            key = VK_NAMES["return"] if ch in "\r\n" else VK_NAMES["tab"] if ch == "\t" else None
            if key is not None:
                inputs += self._vk_inputs(key, up=False) + self._vk_inputs(key, up=True)
            else:
                units = ch.encode("utf-16-le")
                for i in range(0, len(units), 2):
                    unit = units[i] | units[i + 1] << 8
                    inputs += [windows._key_input(scan=unit, flags=KEYEVENTF_UNICODE | up) for up in (0, KEYEVENTF_KEYUP)]
            if careful:
                self._dispatch(inputs)
                inputs = []
                time.sleep(windows.TYPE_GAP_S)
        self._dispatch(inputs)
        self.typed += len(part)
        time.sleep(SLOW_S if self.typed > AHEAD else QUICK_S)

    def taken(self) -> bool:
        """Waits until the app has taken every key sent so far: until then they would follow the user, or the next
        line, into another window. Its window's thread works without a break as long as keys are waiting."""
        k = ctypes.windll.kernel32
        thread = winapps.user32.GetWindowThreadProcessId(self.into or winapps.foreground(), None)
        handle = k.OpenThread(THREAD_QUERY_LIMITED_INFORMATION, False, thread)
        if not handle:
            return False
        try:
            spent, before, idle, end = ctypes.c_ulonglong(), None, 0, time.monotonic() + TAKEN_S
            while idle < IDLE_LOOKS and time.monotonic() < end:
                k.QueryThreadCycleTime(handle, ctypes.byref(spent))
                idle = idle + 1 if before is not None and spent.value - before < IDLE_CYCLES else 0
                before = spent.value
                time.sleep(LOOK_S)
            return idle >= IDLE_LOOKS
        finally:
            k.CloseHandle(handle)


def on_white(image):
    from PIL import Image
    if image.mode != "RGBA":
        return image.convert("RGB")
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    return flat


class Clipboard:
    """The clipboard, borrowed for one paste and given back."""
    TEXT, PICTURE, FILES, MOVEABLE = 13, 8, 15, 2
    PLAIN = {13, 1, 7, 16}  # text in its three forms, and its language

    def __init__(self):
        self.u, self.k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        self.u.GetClipboardData.restype = self.k.GlobalLock.restype = self.k.GlobalAlloc.restype = ctypes.c_void_p
        self.u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        self.k.GlobalLock.argtypes = self.k.GlobalUnlock.argtypes = self.k.GlobalSize.argtypes = [ctypes.c_void_p]
        self.k.GlobalAlloc.argtypes, self.k.GlobalSize.restype = [wintypes.UINT, ctypes.c_size_t], ctypes.c_size_t
        # Kept out of the clipboard history (Win+V) and of the user's other devices.
        self.private = [self.u.RegisterClipboardFormatW(name) for name in (
            "ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")]
        self.png = self.u.RegisterClipboardFormatW("PNG")
        self.whole = {self.TEXT, self.PICTURE, self.FILES, self.png} | {self.u.RegisterClipboardFormatW(name) for name in (
            "HTML Format", "Rich Text Format", "Preferred DropEffect")}
        self.lock, self.kept, self.mine, self.timer = threading.Lock(), None, None, None

    def _open(self) -> bool:
        for _ in range(20):
            if self.u.OpenClipboard(None):
                return True
            time.sleep(.01)
        return False

    def _read(self) -> dict[int, bytes] | None:
        """What the clipboard holds; None when that cannot be put back."""
        held, form = {}, 0
        while form := self.u.EnumClipboardFormats(form):
            if form in self.whole:
                handle = self.u.GetClipboardData(form)
                at = self.k.GlobalLock(handle) if handle else None
                if not at:
                    return None
                held[form] = ctypes.string_at(at, self.k.GlobalSize(handle))
                self.k.GlobalUnlock(handle)
            elif form in (3, 14):  # a drawing of an older kind
                return None
        return held

    def _put(self, held: dict[int, bytes]) -> None:
        self.u.EmptyClipboard()
        for form, data in held.items():
            handle = self.k.GlobalAlloc(self.MOVEABLE, max(1, len(data)))
            ctypes.memmove(self.k.GlobalLock(handle), data, len(data))
            self.k.GlobalUnlock(handle)
            self.u.SetClipboardData(form, handle)

    def keep(self, text: str) -> bool:
        """Text the user asked for: it stays there for them, in the history (Win+V) too."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self._open():
                return False
            try:
                self._put({self.TEXT: text.replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"})
            finally:
                self.u.CloseClipboard()
            self.kept = self.mine = None
            return True

    def lend(self, text: str) -> bool:
        return self._lend({self.TEXT: text.replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"})

    def lend_picture(self, image) -> bool:
        """`image`: PIL's. See-through where the program understands that, on white where not."""
        import io
        flat, png = io.BytesIO(), io.BytesIO()
        on_white(image).save(flat, "BMP")
        image.save(png, "PNG", compress_level=1)
        return self._lend({self.PICTURE: flat.getvalue()[14:], self.png: png.getvalue()}, must=True)

    def _lend(self, what: dict[int, bytes], must: bool = False) -> bool:
        with self.lock:
            if self.timer:
                self.timer.cancel()
            if not self._open():
                return False
            try:
                if self.kept is None or self.u.GetClipboardSequenceNumber() != self.mine:
                    self.kept = self._read()
                    if self.kept is None and not must:
                        return False
                self._put({**what, **{form: bytes(4) for form in self.private}})
            finally:
                self.u.CloseClipboard()
            self.mine = self.u.GetClipboardSequenceNumber()
            self.timer = threading.Timer(RESTORE_S, self.give_back)
            self.timer.start()
            return True

    def give_back(self) -> None:
        with self.lock:
            # Unless the user has copied something since.
            if self.kept is not None and self.u.GetClipboardSequenceNumber() == self.mine and self._open():
                try:
                    self._put(self.kept)
                finally:
                    self.u.CloseClipboard()
            self.kept = None
