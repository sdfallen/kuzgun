"""Kuzgun's own pointer: taps by touch injection, so the user keeps the mouse.

Windows has one mouse cursor, but a touch is a separate contact. Apps that read
touch themselves (browsers, Store apps) never move the cursor. For older apps
Windows turns the touch into mouse messages and puts the cursor at the tap a few
milliseconds later; it is taken back to where the user had it. Windows also hides
the cursor after a touch until the mouse moves; one pixel there and back shows it.
"""
import ctypes
import threading
import time
from ctypes import wintypes as W

import winapps
from freefall.act import interrupt_win
from freefall.act.events import OSEvent

HOLD_S = .015
WATCH_S = .5  # a busy app turns the touch into a click late
NEAR = 40  # px: closer than this to the tap, a moved cursor bothers nobody

DOWN = 0x10000 | 0x2 | 0x4  # DOWN | INRANGE | INCONTACT
UP = 0x40000


class _Pointer(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("id", W.UINT), ("frame", W.UINT), ("flags", W.UINT), ("device", W.HANDLE),
                ("hwnd", W.HWND), ("at", W.POINT), ("himetric", W.POINT), ("raw", W.POINT), ("himetric_raw", W.POINT),
                ("time", W.DWORD), ("history", W.UINT), ("data", ctypes.c_int), ("keys", W.DWORD),
                ("counter", ctypes.c_uint64), ("button", ctypes.c_int)]


class _Touch(ctypes.Structure):
    _fields_ = [("pointer", _Pointer), ("flags", W.UINT), ("mask", W.UINT), ("contact", W.RECT),
                ("contact_raw", W.RECT), ("orientation", W.UINT), ("pressure", W.UINT)]


class _Cursor(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("flags", W.DWORD), ("handle", W.HANDLE), ("at", W.POINT)]


def near(a, b):
    return abs(a[0] - b[0]) < NEAR and abs(a[1] - b[1]) < NEAR


class Finger:
    def __init__(self, backend):
        self.backend = backend
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.works = bool(self.user32.InitializeTouchInjection(1, 3))  # one finger, no visual feedback
        self._watcher = None
        self._until = 0.0
        self._tap = self._home = None  # the last tap, and where the user's cursor was

    def cursor(self):
        p = W.POINT()
        self.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def tap(self, x, y) -> bool:
        """One tap; False when Windows refused it and nothing was pressed."""
        if not self.works:
            return False
        self.settle()
        x, y = int(x), int(y)
        t = _Touch()
        t.pointer.type, t.pointer.at, t.mask = 2, W.POINT(x, y), 1
        t.contact = W.RECT(x - 1, y - 1, x + 1, y + 1)
        now = self.cursor()
        # Still at the last tap (a double tap): the user's own place is the one before it.
        if not (self._tap and near(now, self._tap) and time.monotonic() - interrupt_win.tapped_at < WATCH_S):
            self._home = now
        self._tap = x, y
        interrupt_win.tapped_at = time.monotonic()
        winapps.let_through(x, y)
        t.pointer.flags = DOWN
        if not self.user32.InjectTouchInput(1, ctypes.byref(t)):
            return False
        try:
            time.sleep(HOLD_S)
        finally:
            t.pointer.flags = UP
            self.user32.InjectTouchInput(1, ctypes.byref(t))
            interrupt_win.tapped_at = time.monotonic()
        self._until = time.monotonic() + WATCH_S
        self._watcher = threading.Thread(target=self._keep, daemon=True)
        self._watcher.start()
        return True

    def settle(self, wait=False):
        """Stop watching the cursor: the next pointer event is about to go out.
        wait: let the watch run out first, before the process ends."""
        if not wait:
            self._until = 0.0
        if self._watcher:
            self._watcher.join()
            self._watcher = None

    def put(self, at):
        self.backend.post(OSEvent("mouse_move", *at))

    def _hidden(self):
        c = _Cursor(ctypes.sizeof(_Cursor))
        return bool(self.user32.GetCursorInfo(ctypes.byref(c))) and c.flags == 2  # CURSOR_SUPPRESSED

    def _keep(self):
        while time.monotonic() < self._until:
            now = self.cursor()
            if near(now, self._tap) and not near(self._home, self._tap):
                self.put(self._home)
            else:
                self._home = now  # the user moves it meanwhile
                if self._hidden():
                    self.put((now[0] + (1 if now[0] < 1 else -1), now[1]))
                    self.put(now)
            time.sleep(.002)
