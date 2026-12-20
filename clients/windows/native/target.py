"""Window-scoped Windows adapters. Never redirect a failed background action to SendInput."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import replace
import time

from PIL import Image
import win32gui as gui
import win32process
import struct

from freefall._win32 import ensure_dpi_aware
from freefall.act.windows import WindowsBackend, TYPE_GAP_S, VK_NAMES
from freefall.capture.gate import downscale
from freefall.types import DisplayGeometry

ensure_dpi_aware()
user = c.WinDLL("user32", use_last_error=True)
user.PrintWindow.argtypes = (w.HWND, w.HDC, w.UINT)
user.GetAsyncKeyState.restype = c.c_short
gdi = c.WinDLL("gdi32", use_last_error=True)
gdi.GetDIBits.argtypes = (w.HDC, w.HBITMAP, w.UINT, w.UINT, c.c_void_p, c.c_void_p, w.UINT)


def pid(hwnd):
    return win32process.GetWindowThreadProcessId(hwnd)[1] if hwnd else 0


class ThreadInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [
        (name, w.HWND) for name in ("active", "focus", "capture", "menu", "move", "caret")
    ] + [("rect", w.RECT)]


def keyboard_target(window):
    window.check(True)
    info = ThreadInfo()
    info.size = c.sizeof(info)
    if (not user.GetGUIThreadInfo(0, c.byref(info)) or not info.focus or info.active != window.hwnd
            or pid(info.focus) != window.owner or password(info.focus)
            or info.focus != window.hwnd and not gui.IsChild(window.hwnd, info.focus)):
        raise RuntimeError("Klavye odağı doğrulanamadı.")
    return info.focus


def password(hwnd):
    return "edit" in gui.GetClassName(hwnd).lower() and gui.GetWindowLong(hwnd, -16) & 0x20


class Window:
    name = "Win32 PrintWindow"

    def __init__(self, hwnd, owner):
        self.hwnd, self.owner = hwnd, owner
        self.rect = gui.GetWindowRect(hwnd)
        x, y, right, bottom = self.rect
        self.width, self.height = right - x, bottom - y
        if not (50 <= self.width <= 4096 and 40 <= self.height <= 4096):
            raise ValueError("Pencere boyutu uygun değil.")
        self.geometry = DisplayGeometry(1, x, y, self.width, self.height, 1)
        self.check()

    def check(self, front=False):
        h = self.hwnd
        if (not self.owner or pid(h) != self.owner or gui.IsIconic(h) or not gui.IsWindowVisible(h)
                or gui.GetWindowRect(h) != self.rect or (front and gui.GetForegroundWindow() != h)):
            raise RuntimeError("Hedef değişti, taşındı veya odağı kaybetti.")
        protected = []
        def inspect(child, _):
            if gui.IsWindowVisible(child) and password(child):
                protected.append(child)
        gui.EnumChildWindows(h, inspect, None)
        if protected or password(h):
            raise RuntimeError("Parola alanı görünen pencere paylaşılamaz.")

    def grab(self, display, max_edge):
        self.check()
        dc = gui.GetWindowDC(self.hwnd)
        dest = bitmap = None
        try:
            dest = gui.CreateCompatibleDC(dc)
            bitmap = gui.CreateCompatibleBitmap(dc, self.width, self.height)
            old = gui.SelectObject(dest, bitmap)
            try:
                if not user.PrintWindow(self.hwnd, dest, 2):
                    raise RuntimeError("Bu pencere yakalamayı desteklemiyor.")
            finally:
                gui.SelectObject(dest, old)
            # Top-down BGRA DIB, independent of desktop colour depth and MFC.
            header = c.create_string_buffer(struct.pack("<IiiHH24x", 40, self.width, -self.height, 1, 32), 44)
            buf = c.create_string_buffer(self.width * self.height * 4)
            if gdi.GetDIBits(dc, int(bitmap), 0, self.height, buf, header, 0) != self.height:
                raise RuntimeError("Pencere pikselleri alınamadı.")
            image = Image.frombytes("RGB", (self.width, self.height), buf.raw, "raw", "BGRX", 0, 1)
        finally:
            if dest:
                gui.DeleteDC(dest)
            if bitmap:
                gui.DeleteObject(bitmap)
            gui.ReleaseDC(self.hwnd, dc)
        self.check()
        if not image.getbbox():
            raise RuntimeError("Hedef boş görüntü döndürdü.")
        return downscale(image, max_edge)

    def at(self, e):
        x, y = (int(e.x), int(e.y)) if e.x is not None else gui.GetCursorPos()
        h = gui.WindowFromPoint((x, y))
        if (not h or pid(h) != self.owner or (h != self.hwnd and not gui.IsChild(self.hwnd, h))
                or password(h)):
            raise RuntimeError("Nokta hedefin dışında veya korumalı.")
        return h, (x, y)


class Drive(WindowsBackend):
    """Keep upstream tagging, key mapping and pacing. Recheck before each character."""
    def __init__(self, window, stop):
        super().__init__()
        self.window, self.stop = window, stop
        self.focus = None
        self.modifiers = set()

    def guard(self, e):
        if self.stop.stopped:
            raise RuntimeError("Durduruldu.")
        self.window.check(True)
        if e.kind in ("unicode", "key_down") and keyboard_target(self.window) != self.focus:
            raise RuntimeError("Onaydan sonra klavye odağı değişti.")
        if any(user.GetAsyncKeyState(v) & 0x8000 for v in (160, 161, 162, 163, 164, 165, 91, 92) if v not in self.modifiers):
            raise RuntimeError("Değiştirici tuş basılı.")
        if e.kind.startswith("mouse") or e.kind == "scroll":
            self.window.at(e)

    def post(self, e):
        if e.kind == "key_up":
            self.modifiers.discard(VK_NAMES.get(e.key))
        if e.kind in ("key_up", "mouse_up"):
            if e.kind == "mouse_up":
                try:
                    self.guard(e)
                except Exception:
                    e = replace(e, x=None, y=None)
            return super().post(e)
        if e.kind == "unicode":
            for i, ch in enumerate(e.text.replace("\r\n", "\n")):
                if i:
                    time.sleep(TYPE_GAP_S)
                self.guard(e)
                super().post(replace(e, text=ch))
            return
        self.guard(e)
        super().post(e)
        if e.kind == "key_down":
            self.modifiers.add(VK_NAMES.get(e.key))


class Background:
    """Conservative native Win32 control subset for a bound HWND."""
    max_type_chars = 1000

    def __init__(self, window, stop):
        self.window, self.stop = window, stop
        self.edit = None
        self.down = None

    def send(self, hwnd, msg, wp=0, lp=0):
        self.window.check()
        if (self.stop.stopped or not hwnd or pid(hwnd) != self.window.owner
                or not gui.IsChild(self.window.hwnd, hwnd) or password(hwnd)
                or not gui.IsWindowEnabled(hwnd) or not gui.IsWindowVisible(hwnd)):
            raise RuntimeError("Hedef denetim uygun değil.")
        gui.SendMessageTimeout(hwnd, msg, wp, lp, 2, 300)

    def post(self, e):
        if e.kind == "mouse_move":
            return
        if e.kind in ("mouse_down", "mouse_up") and e.button == "left":
            hwnd, xy = self.window.at(e)
            if e.kind == "mouse_down":
                self.down = hwnd
                return
            if not self.down or self.down != hwnd:
                raise RuntimeError("Tıklama hedefi değişti.")
            self.down = self.edit = None
            kind = gui.GetClassName(hwnd).lower()
            if kind == "button":
                return self.send(hwnd, 0xF5)  # BM_CLICK
            if kind == "edit":
                x, y = gui.ScreenToClient(hwnd, xy)
                pos = (y << 16) | (x & 65535)
                self.send(hwnd, 0x201, 1, pos)
                self.send(hwnd, 0x202, 0, pos)
                self.edit = hwnd
                return
        if e.kind == "unicode" and self.edit and gui.GetClassName(self.edit).lower() == "edit":
            if not e.text.isprintable():
                raise RuntimeError("Yalnız yazdırılabilir metin.")
            data = e.text.encode("utf-16-le")
            for i in range(0, len(data), 2):
                self.send(self.edit, 0x102, int.from_bytes(data[i:i+2], "little"))
            return
        raise RuntimeError("Background yalnızca standart düğme ve seçilen Edit alanını destekler.")
