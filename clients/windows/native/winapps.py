"""`open "Name"` on Windows: switch to an open window or start an app, folder,
file or link, and wait until its window is in front (ctypes only).

Apps are found by their Start-menu name (Get-StartApps: localized, e.g.
"Not Defteri", "Hesap Makinesi") and started through shell:AppsFolder, so
desktop and Store apps open the same way.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import threading
import time
import unicodedata
import winreg
from ctypes import wintypes

from freefall._win32 import OUR_TAG

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
user32.IsWindowEnabled.argtypes = [wintypes.HWND]
user32.GetLastActivePopup.argtypes = [wintypes.HWND]
user32.GetLastActivePopup.restype = wintypes.HWND
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.EnumChildWindows.argtypes = [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM]
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.WaitForInputIdle.argtypes = [wintypes.HANDLE, wintypes.DWORD]
user32.WaitForInputIdle.restype = wintypes.DWORD
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

GW_OWNER = 4
GWL_EXSTYLE, GWL_STYLE = -20, -16
WS_SYSMENU, WS_THICKFRAME, WS_MINIMIZEBOX = 0x00080000, 0x00040000, 0x00020000
VK_ESCAPE, KEYEVENTF_KEYUP = 0x1B, 2
OFFICE = {"excel.exe", "winword.exe", "powerpnt.exe"}
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "chromium.exe"}
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
DWMWA_CLOAKED = 14
SW_RESTORE = 9
SW_MAXIMIZE = 3
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000

OPEN_WAIT_S = 6.0      # a cold app start (Store apps take ~2-4 s here)
SWITCH_WAIT_S = 1.5
START_PAGE_S = 10.0
SPLASH_WAIT_S = 60.0   # a program that shows a picture while it starts
READY_WAIT_S = 3.0     # a Store app's content shows ~0.7 s after its frame here
POLL_S = 0.05
BEHIND_S = 0.4          # an app normally takes the front this soon after its window shows

URL = re.compile(r"^(https?://|www\.|mailto:|ms-settings:)", re.I)

# English (and common) names -> the Start-menu name on a Turkish Windows.
ALIASES = {
    "notepad": "not defteri", "calculator": "hesap makinesi", "calc": "hesap makinesi",
    "file explorer": "dosya gezgini", "explorer": "dosya gezgini", "settings": "ayarlar",
    "chrome": "google chrome", "command prompt": "komut istemi", "cmd": "komut istemi",
    "task manager": "gorev yoneticisi", "control panel": "denetim masasi", "edge": "microsoft edge",
    "snipping tool": "ekran alintisi araci", "sticky notes": "yapiskan notlar", "camera": "kamera",
    "photos": "fotograflar", "mail": "posta", "calendar": "takvim", "store": "microsoft store",
}
# Known folders by English and Turkish name -> path under the user profile.
FOLDERS = {
    "downloads": "Downloads", "indirilenler": "Downloads", "documents": "Documents", "belgeler": "Documents",
    "desktop": "Desktop", "masaustu": "Desktop", "pictures": "Pictures", "resimler": "Pictures",
    "music": "Music", "muzik": "Music", "videos": "Videos", "videolar": "Videos",
}


# FOLDERS value -> its name under User Shell Folders (OneDrive moves these).
_SHELL = {"Desktop": "Desktop", "Documents": "Personal", "Pictures": "My Pictures", "Music": "My Music",
          "Videos": "My Video", "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}


def known_folder(name: str) -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            path = os.path.expandvars(winreg.QueryValueEx(key, _SHELL[name])[0])
            if os.path.isdir(path):
                return path
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), name)


def fold(text: str) -> str:
    """Case- and accent-free form for matching names (Turkish i/ı/İ included)."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", text).split())


# ------------------------------------------------------------ Start-menu apps
_apps: list[tuple[str, str]] | None = None
_apps_lock = threading.Lock()


def _cache_path() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Kuzgun", "startapps.json")


def _read_start_apps() -> list[tuple[str, str]]:
    cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
           "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                         capture_output=True, timeout=20, creationflags=0x08000000).stdout
    data = json.loads(out.decode("utf-8-sig") or "[]")
    if isinstance(data, dict):
        data = [data]
    return [(d["Name"], d["AppID"]) for d in data if d.get("Name") and d.get("AppID")]


def start_apps(refresh: bool = False) -> list[tuple[str, str]]:
    """(name, AppID) of the Start menu. Cached in memory and on disk for a day."""
    global _apps
    with _apps_lock:
        if _apps is not None and not refresh:
            return _apps
        path = _cache_path()
        try:
            if not refresh and time.time() - os.path.getmtime(path) < 86400:
                with open(path, encoding="utf-8") as f:
                    _apps = [tuple(x) for x in json.load(f)]
                return _apps
        except (OSError, ValueError):
            pass
        try:
            _apps = _read_start_apps()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(_apps, f, ensure_ascii=False)
        except Exception:
            _apps = _apps or []
        return _apps


def warm() -> None:
    """Load the app list off the task's path (bridge prepare)."""
    threading.Thread(target=start_apps, daemon=True).start()


def find_app(name: str, apps: list[tuple[str, str]]) -> tuple[str, str] | None:
    """Best Start-menu entry for `name`: exact, then prefix, then word match."""
    want = fold(name.split("'")[0].split("\u2019")[0])  # "Not Defteri'ni" -> not defteri
    want = ALIASES.get(want, want)
    if not want:
        return None
    folded = [(fold(n), n, a) for n, a in apps]
    for test in (lambda f: f == want, lambda f: f.startswith(want + " "),
                 lambda f: f" {want} " in f" {f} ", lambda f: want in f):
        hits = [(len(f), n, a) for f, n, a in folded if test(f)]
        if hits:
            _, n, a = min(hits)
            return n, a
    return None


# ------------------------------------------------------------------- windows
def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _exe(pid: int) -> str:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower() if ok else ""
    finally:
        kernel32.CloseHandle(h)


def rect(hwnd) -> tuple[int, int, int, int]:
    """Left, top, right, bottom on the screen."""
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(hwnd, buf, 80)
    return buf.value


def _title(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _cloaked(hwnd) -> bool:
    val = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(val), ctypes.sizeof(val))
    return bool(val.value)


OURS = "kuzgun.exe"  # the app this engine belongs to


def windows() -> list[tuple[int, str, str, int]]:
    """Top-level app windows a user can switch to: (hwnd, title, exe, pid)."""
    out = []
    me = os.getpid()

    def each(hwnd, _):
        if (user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, GW_OWNER)
                and not user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW and not _cloaked(hwnd)):
            title = _title(hwnd)
            pid = _pid(hwnd)
            if title and pid != me:
                exe = _exe(pid)
                if exe != OURS:
                    out.append((int(hwnd), title, exe, pid))
        return True

    user32.EnumWindows(WNDENUMPROC(each), 0)
    return out


def _matches(want: str, exe_hint: str, title: str, exe: str) -> bool:
    t = fold(title)
    # "Document - App" is the Windows title convention; a page or file named
    # like the app ("Not defteri ipuçları - Google Chrome") is not the app.
    return bool(want) and (t == want or t.endswith(" " + want)
                           or (exe_hint and exe == exe_hint))


def find_window(name: str, exe_hint: str = "") -> tuple[int, str] | None:
    want = fold(name)
    for hwnd, title, exe, _ in windows():
        if _matches(want, exe_hint, title, exe):
            return hwnd, title
    return None


def front_title() -> str:
    return _title(foreground())


def foreground() -> int:
    return int(user32.GetForegroundWindow() or 0)


SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def front_is_shell() -> bool:
    """Is the desktop or the taskbar in front (no app)? alt+f4 there opens
    the Shut Down Windows dialog."""
    front = foreground()
    if not front:
        return True
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(front, buf, 64)
    return buf.value in SHELL_CLASSES


def front_dialog() -> tuple[str, list[str]] | None:
    """(title, button names) when a standard dialog (#32770) is in front."""
    front = foreground()
    buf = ctypes.create_unicode_buffer(64)
    if not front or (user32.GetClassNameW(front, buf, 64) and buf.value != "#32770"):
        return None
    buttons = []

    def each(h, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, cls, 64)
        if cls.value == "Button" and user32.IsWindowVisible(h) and (text := _title(h).replace("&", "")):
            buttons.append(text)
        return True

    user32.EnumChildWindows(front, WNDENUMPROC(each), 0)
    return _title(front), buttons


def same_app(hwnd: int, front: int | None = None) -> bool:
    """Is the window in front `hwnd` or another window of its process (a dialog)?"""
    front = foreground() if front is None else front
    return bool(front) and (front == hwnd or _pid(front) == _pid(hwnd))


# The Start menu, the search and the panels of the taskbar: while one is open no window comes to the front.
PANELS = {"shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchapp.exe", "searchui.exe", "searchhost.exe"}


def close_panel() -> None:
    panel = foreground()
    if panel and _class(panel) == "Windows.UI.Core.CoreWindow" and _exe(_pid(panel)) in PANELS:
        for up in (0, 2):
            user32.keybd_event(VK_ESCAPE, 0, up, OUR_TAG)
        _wait(lambda: foreground() != panel, .5)


def bring_front(hwnd: int, wait_s: float = SWITCH_WAIT_S) -> bool:
    """Restore and activate `hwnd`; True once it is the foreground window."""
    if not user32.IsWindow(hwnd):
        return False
    close_panel()
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    front = foreground()
    mine = kernel32.GetCurrentThreadId()
    theirs = user32.GetWindowThreadProcessId(front, None) if front else 0
    attached = bool(theirs and theirs != mine and user32.AttachThreadInput(mine, theirs, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(mine, theirs, False)
    there = _wait(lambda: same_app(hwnd), wait_s)
    if there and front != hwnd and _class(hwnd) == "Chrome_WidgetWin_1" and _blank(hwnd):
        _wake(hwnd)
    return there


THROUGH_S = .4  # how long the pill lets through what Kuzgun presses where it lies
_through = {"hwnd": 0, "until": 0.0}
_through_lock = threading.Lock()


def let_through(x, y) -> bool:
    """Kuzgun's own pill is not in the picture the model gets, but it lies above the other windows:
    what is pressed at its place is let through to the window under it. True when it has just been opened for that."""
    with _through_lock:
        until = time.monotonic() + THROUGH_S
        if hwnd := _through["hwnd"]:
            left, top, right, bottom = rect(hwnd)
            if left <= x < right and top <= y < bottom:
                _through["until"] = until
            return False
        hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        if not hwnd or _exe(_pid(hwnd)) != OURS:
            return False
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_TRANSPARENT)
        _through.update(hwnd=hwnd, until=until)

    def close():
        while True:
            with _through_lock:
                if (left := _through["until"] - time.monotonic()) <= 0:
                    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & ~WS_EX_TRANSPARENT)
                    _through["hwnd"] = 0
                    return
            time.sleep(left)
    threading.Thread(target=close).start()  # not a daemon: it is closed again also when the engine ends
    return True


def busy(hwnd: int) -> bool:
    """Is the app behind the window at work, not taking what is sent to it, as while it loads a dialog?"""
    return not user32.IsWindowEnabled(hwnd) or not user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, 60, None)


def _blank(hwnd: int) -> bool:
    """Is the inside of the window one colour, nothing drawn in it?"""
    import mss
    x0, y0, x1, y1 = rect(hwnd)
    wide, high = x1 - x0, y1 - y0
    # Beside the middle: Chrome's own notes hang from the upper right corner.
    part = dict(left=x0 + wide // 50, top=y0 + max(130, high // 5), width=wide // 2, height=high // 2)
    if part["width"] < 50 or part["top"] + part["height"] > y1:
        return False
    try:
        with mss.MSS() as screen:
            seen = bytes(screen.grab(part).raw)
    except mss.exception.ScreenShotError:
        return False
    return seen == seen[:4] * (len(seen) // 4)


def _wake(hwnd: int) -> None:
    """A Chrome window that was opened behind a full screen one takes itself for unseen and stays white in
    front too, until its state changes: to and fro at once, without Windows' animation."""
    still = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 3, ctypes.byref(still), 4)
    for state in (SW_RESTORE, SW_MAXIMIZE) if user32.IsZoomed(hwnd) else (SW_MAXIMIZE, SW_RESTORE):
        user32.ShowWindow(hwnd, state)
    still.value = 0
    ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 3, ctypes.byref(still), 4)


# Where a window goes, in halves of the free screen: from and to, across and down.
SIDES = {"left": (0, 1, 0, 2), "right": (1, 2, 0, 2), "top": (0, 2, 0, 1), "bottom": (0, 2, 1, 2), "full": (0, 2, 0, 2),
         "top left": (0, 1, 0, 1), "top right": (1, 2, 0, 1), "bottom left": (0, 1, 1, 2), "bottom right": (1, 2, 1, 2)}
GRIDS = {1: ["full"], 2: ["left", "right"], 3: ["left", "top right", "bottom right"],
         4: ["top left", "top right", "bottom left", "bottom right"]}


def place(hwnd: int, side: str) -> None:
    """Puts a window on its part of the screen, edge to edge, without its keys or the mouse."""
    if side == "full":
        user32.ShowWindow(hwnd, 3)
        return
    if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    free, seen = wintypes.RECT(), wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(free), 0)
    x0, x1, y0, y1 = SIDES[side]
    wide, high = (free.right - free.left) / 2, (free.bottom - free.top) / 2
    want = [round(free.left + x0 * wide), round(free.top + y0 * high), round(free.left + x1 * wide), round(free.top + y1 * high)]
    # A window's own frame is wider than what is seen of it: that much is given on top.
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(seen), ctypes.sizeof(seen)) == 0:
        own = rect(hwnd)
        want = [w + o - s for w, o, s in zip(want, own, (seen.left, seen.top, seen.right, seen.bottom), strict=True)]
    user32.SetWindowPos(hwnd, None, want[0], want[1], want[2] - want[0], want[3] - want[1], 0x4 | 0x10)


def arrange(names: list[str]) -> list[str]:
    """Puts these windows, or all that are to be seen, beside each other. The names of those placed."""
    if names:
        found = [w for name in names if (w := find_window(name))]
        shown = [(hwnd, title) for hwnd, title in found]
    else:
        shown = [(hwnd, title) for hwnd, title, _, _ in windows() if not user32.IsIconic(hwnd)]
    shown = shown[:4]
    for (hwnd, _), side in zip(shown, GRIDS.get(len(shown), []), strict=True):
        place(hwnd, side)
    for hwnd, _ in reversed(shown):
        bring_front(hwnd, .3)
    return [title for _, title in shown]


def _wait(test, timeout_s: float) -> bool:
    end = time.monotonic() + timeout_s
    while True:
        if test():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(POLL_S)


def splash(hwnd: int) -> bool:
    """A picture shown while the program starts: nothing to close, size or minimize it with, and not the whole screen."""
    left, _, right, _ = rect(hwnd)
    return (not user32.GetWindowLongW(hwnd, GWL_STYLE) & (WS_SYSMENU | WS_THICKFRAME | WS_MINIMIZEBOX)
            and right - left < user32.GetSystemMetrics(0))


def _start_page(hwnd: int, exe: str) -> None:
    """Excel, Word and PowerPoint begin with a page to choose from: on to the empty document."""
    end = time.monotonic() + START_PAGE_S
    while exe in OFFICE and time.monotonic() < end and not _wait(lambda: " - " in _title(hwnd), .4):
        if foreground() == hwnd:  # the page takes the key only once it is drawn
            for up in (0, KEYEVENTF_KEYUP):
                user32.keybd_event(VK_ESCAPE, 0, up, OUR_TAG)  # not the user's: two of theirs stop the task


def office_language() -> str:
    """The language Office shows, like "tr-tr"; "" without Office."""
    if not any(name in ("Excel", "PowerPoint", "Word") for name, _ in start_apps()):
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Office\16.0\Common\LanguageResources") as key:
            for name in ("UILanguageTag", "UISnapshotLanguages", "HelpLanguageTag"):
                try:
                    return str(winreg.QueryValueEx(key, name)[0]).split(";")[0].lower()
                except OSError:
                    continue
    except OSError:
        pass
    return "en-us"


def _new_front(before: set[int], want: str, exe_hint: str):
    """The window in front once it belongs to what was opened. `before` holds
    the window that was in front at the start too (it can be a dialog, which
    windows() leaves out): that one is never the opened app."""
    front = foreground()
    if not front or front in before or splash(front):
        return None
    title, exe = _title(front), _exe(_pid(front))
    if _matches(want, exe_hint, title, exe) or (exe != OURS and title):
        return front, title
    return None


def framed(frame_hwnd: int) -> str:
    """The program of the Store app inside a frame; "" while it shows none (it is asleep)."""
    return next((exe for h in _content(frame_hwnd) if (exe := _exe(_pid(h))) != "applicationframehost.exe"), "")


def _has_content(frame_hwnd: int) -> bool:
    return bool(_content(frame_hwnd))


def _content(frame_hwnd: int) -> list[int]:
    found = []

    def each(h, _):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, buf, 64)
        if buf.value == "Windows.UI.Core.CoreWindow":
            found.append(h)
            return False
        return True

    user32.EnumChildWindows(frame_hwnd, WNDENUMPROC(each), 0)
    return found


def ready(hwnd: int, timeout_s: float = READY_WAIT_S) -> None:
    """Wait (bounded) until a just-started app takes keys. A Store app's frame
    comes to the front before its content window exists: keys sent then are
    lost (Calculator showed 0 after type "12*7="). A desktop app: until its
    message loop is idle."""
    pid = _pid(hwnd)
    if _exe(pid) == "applicationframehost.exe":
        _wait(lambda: _has_content(hwnd), timeout_s)
        return
    h = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            user32.WaitForInputIdle(h, int(timeout_s * 1000))
        finally:
            kernel32.CloseHandle(h)


# ------------------------------------------------------------ files, folders
_last_dir = ""  # the folder opened last: its files are meant first


def find_item(text: str) -> str | None:
    """The file or folder the user means by a bare name: in the folder opened
    last, on the desktop, or in Documents, Downloads, Pictures, Music, Videos."""
    want = fold(re.split("['\u2019]", text)[0])
    if not want:
        return None
    roots = [_last_dir, known_folder("Desktop"), os.path.join(os.environ.get("PUBLIC", ""), "Desktop"),
             *map(known_folder, ("Documents", "Downloads", "Pictures", "Music", "Videos"))]
    begins = None
    for root in roots:
        try:
            names = os.listdir(root) if root else []
        except OSError:
            continue
        for name in names:
            if want in (fold(name), fold(os.path.splitext(name)[0])):
                return os.path.join(root, name)
            if len(want) > 3 and not begins and fold(name).startswith(want + " "):
                begins = os.path.join(root, name)
    return begins


def path_of(text: str) -> str | None:
    """The existing path `text` names, or None."""
    # The model's "C:\temp" arrives with a tab in it.
    text = text.strip().strip('"').strip().replace("\t", "\\t").replace("\n", "\\n")
    folder = FOLDERS.get(fold(text))
    path = known_folder(folder) if folder else os.path.expandvars(os.path.expanduser(text))
    if not os.path.isabs(path):
        head, _, tail = path.replace("/", "\\").partition("\\")  # Desktop\\Jarvis config
        base = FOLDERS.get(fold(head)) if tail else None
        if not base:
            return find_item(text)
        path = os.path.join(known_folder(base), tail)
    return os.path.normpath(path) if os.path.exists(path) else find_item(os.path.basename(path))


def _shown_name(path: str) -> str:
    """The name Explorer shows: "Masaüstü" for ...\\Desktop."""
    class Info(ctypes.Structure):
        _fields_ = [("icon", wintypes.HANDLE), ("index", ctypes.c_int), ("attributes", wintypes.DWORD),
                    ("name", wintypes.WCHAR * 260), ("type", wintypes.WCHAR * 80)]
    info = Info()
    ctypes.windll.ole32.CoInitializeEx(None, 2)  # without it the name is the one on the disk; once per thread is enough
    ok = ctypes.windll.shell32.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info), 0x200)
    return info.name if ok and info.name else os.path.basename(path)


def _open_path(path: str) -> tuple[str, str, int | None]:
    global _last_dir
    is_dir = os.path.isdir(path)
    _last_dir = path if is_dir else os.path.dirname(path)
    name, front = _shown_name(path), foreground()
    want = fold(name)

    def window():
        # "Belgeler", on Windows 11 "Belgeler - Dosya Gezgini"; "notlar.txt - Not Defteri"
        for hwnd, title, exe, _ in windows():
            if fold(title).startswith(want) and (not is_dir or exe == "explorer.exe"):
                return hwnd, title
        return None
    hit = window() if want else None
    if not hit:
        before = {w[0] for w in windows()} | {front}
        os.startfile(path)
        _wait(lambda: window() or _new_front(before, want, ""), OPEN_WAIT_S)
        hit = window() or _new_front(before, want, "")
    if hit:
        bring_front(hit[0])
    return "folder" if is_dir else "file", name, hit[0] if hit else None


# ---------------------------------------------------------------------- open
class OpenError(RuntimeError):
    pass


def _app(text: str) -> tuple[str, str, str]:
    """(Start-menu name, AppID, exe name or "") for an app name."""
    entry = find_app(text, start_apps())
    name, app_id = entry if entry else (text, "")
    exe_hint = os.path.basename(app_id).lower() if app_id.lower().endswith(".exe") else ""
    if not exe_hint and not app_id and fold(name).replace(" ", "").isalnum():
        exe_hint = fold(name).replace(" ", "") + ".exe"
    return name, app_id, exe_hint


def is_open(text: str) -> bool:
    """Has the app named `text` a window now?"""
    name, _, exe_hint = _app(text)
    return find_window(name, exe_hint) is not None


def open_target(text: str) -> tuple[str, str, int | None]:
    """Open `text` and wait for its window. Returns (kind, name, hwnd):
    kind is app, folder, file or url; hwnd the window in front (None for a
    link). Raises OpenError with a reason the model can act on."""
    text = text.strip().strip('"').strip()
    close_panel()
    if URL.match(text):
        os.startfile(text if not text.lower().startswith("www.") else "https://" + text)
        return "url", text, None
    name, app_id, exe_hint = _app(text)
    # An app named exactly so comes before a file, a file before a similar app name.
    if not app_id or fold(name) != ALIASES.get(fold(text), fold(text)):
        if path := path_of(text):
            return _open_path(path)
    want = fold(name)
    hit = find_window(name, exe_hint)
    if hit:
        hwnd, title = hit
        popup = int(user32.GetLastActivePopup(hwnd) or 0)
        if not user32.IsWindowEnabled(hwnd) and popup and popup != hwnd:
            # A modal dialog (save changes?) owns the keys: bring it, not the
            # blocked window, so keys answer it rather than miss.
            if bring_front(popup):
                return "dialog", _title(popup) or title, popup
        if bring_front(hwnd):
            return "app", title, hwnd
        raise OpenError(f'"{title}" is open but Windows did not let it come to the front; click its window')
    before = {w[0] for w in windows()} | {foreground()}
    try:
        if app_id:
            os.startfile("shell:AppsFolder\\" + app_id)
        else:
            os.startfile(text)
    except OSError:
        raise OpenError(f'no app, folder or file named "{text}". An app needs its Start menu name; a person, chat, song or '
                        "page is opened by clicking it on the screen or searching for it in the app or site "
                        "that has it") from None
    hit = _wait_for(before, want, exe_hint, OPEN_WAIT_S)
    if not hit:
        raise OpenError(f'"{name}" was started but its window did not come to the front within '
                        f"{OPEN_WAIT_S:.0f} s; look at the screen before typing")
    ready(hit[0])
    _start_page(hit[0], _exe(_pid(hit[0])))
    return "app", _title(hit[0]) or hit[1], hit[0]


def _wait_for(before: set[int], want: str, exe_hint: str, timeout_s: float):
    found, seen = [], {}

    def test():
        hit = _new_front(before, want, exe_hint)
        if not hit:
            # Its window is there but Windows kept it behind (focus-stealing
            # prevention): bring it forward now, not when the time is up.
            for hwnd, title, exe, _ in windows():
                if hwnd not in before and _matches(want, exe_hint, title, exe) and not splash(hwnd):
                    if time.monotonic() - seen.setdefault(hwnd, time.monotonic()) > BEHIND_S and bring_front(hwnd, .3):
                        hit = hwnd, title
                    break
        if hit:
            found.append(hit)
        return bool(hit)

    end = time.monotonic() + SPLASH_WAIT_S
    while not _wait(test, timeout_s):
        # A big program shows its picture for as long as it takes.
        if time.monotonic() > end or not ((front := foreground()) and front not in before and splash(front)):
            break
    if found:
        return found[-1]
    # Started but not activated (focus-stealing prevention): bring it forward.
    hit = find_window(want, exe_hint) if want else None
    if hit and bring_front(hit[0]):
        return hit
    return None
