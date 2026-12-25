"""The programs that are open, with their folders, pages and places on the screen, kept under a name and set up again later."""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

import winapps

FILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "desks.json"
LINE = re.compile(r"desk (?:(list)|(save|open|delete) (.+))", re.I | re.S)
START_S = 30  # for the slowest program
SETTLE_S = 1.2  # some put their window where they like right after it shows
user32 = winapps.user32


class Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT), ("min", wintypes.POINT), ("max", wintypes.POINT), ("box", wintypes.RECT)]


def _path(pid: int) -> str:
    h = winapps.kernel32.OpenProcess(winapps.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1000), wintypes.DWORD(1000)
        return buf.value if winapps.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        winapps.kernel32.CloseHandle(h)


def _folders() -> dict[int, str]:
    """What each window of the Explorer shows."""
    got = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                          "(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { \"$($_.HWND)|$($_.Document.Folder.Self.Path)\" }"],
                         capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=20)
    out = {}
    for line in got.stdout.decode("utf-8", "replace").splitlines():
        hwnd, _, path = line.strip().partition("|")
        if hwnd.isdigit() and re.match(r"[A-Za-z]:\\|\\\\", path):  # not This PC or the control panel, which have no path
            out[int(hwnd)] = path
    return out


def _app(title: str, exe: str, path: str) -> str:
    """Its place in the Start menu, which stays when a program is updated: "" when it has none."""
    names = {winapps.fold(re.split(r" [-\u2013\u2014|] ", title)[-1]), winapps.fold(exe.removesuffix(".exe"))}
    for name, app in winapps.start_apps():
        if winapps.fold(name) in names or path and os.path.normcase(app).endswith(os.path.normcase(path)):
            return app
    return ""


def _place(hwnd: int) -> tuple[int, list[int]]:
    p = Placement(length=ctypes.sizeof(Placement))
    user32.GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(p))
    return p.show, [p.box.left, p.box.top, p.box.right, p.box.bottom]


def _put(hwnd: int, show: int, box: list[int]) -> None:
    """2 is minimized, 3 is maximized. It does not take the keys."""
    p = Placement(length=ctypes.sizeof(Placement), show={2: 7, 3: 3}.get(show, 4), box=wintypes.RECT(*box))
    if show == 3:  # on the screen it was on
        user32.SetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(Placement(length=ctypes.sizeof(Placement), show=4, box=wintypes.RECT(*box))))
    user32.SetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(p))


def _windows():
    return [w for w in winapps.windows() if winapps._class(w[0]) not in winapps.SHELL_CLASSES and w[2] != "textinputhost.exe"]


def look() -> list[dict]:
    """The windows as they stand, the one in front first."""
    there, out = _windows(), []
    folders = _folders() if any(exe == "explorer.exe" for _, _, exe, _ in there) else {}
    for hwnd, title, exe, pid in there:
        show, box = _place(hwnd)
        one = dict(title=title[:80], exe=exe, path=_path(pid), show=show, box=box)
        if exe == "explorer.exe":
            if hwnd not in folders:
                continue  # This PC, the control panel: nothing to come back to
            one["folder"] = folders[hwnd]
        else:
            one["app"] = _app(title, exe, one["path"])
            if exe in winapps.BROWSERS and show != 2:
                import webpage
                url = webpage.snapshot(hwnd, 2.0).get("url") or ""
                if url.startswith(("http://", "https://")):
                    one["url"] = url
        if one["path"] or one.get("app"):
            out.append(one)
    return out


def kept() -> dict:
    try:
        there = json.loads(FILE.read_text(encoding="utf-8"))
        return {k: v for k, v in there.items() if isinstance(v, list)} if isinstance(there, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}  # any other OSError goes up: a file that is only busy must not be written over


def _keep(there: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fresh = FILE.with_suffix(".new")
    fresh.write_text(json.dumps(there, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(fresh, FILE)


def _named(name: str, there: dict) -> str | None:
    want = winapps.fold(name)
    return next((k for k in there if winapps.fold(k) == want), None) or next((k for k in there if want and (f" {want} " in f" {winapps.fold(k)} " or winapps.fold(k) and f" {winapps.fold(k)} " in f" {want} ")), None)


def _called(one: dict) -> str:
    return os.path.basename(one["folder"]) or one["folder"] if one.get("folder") else re.split(r" [-\u2013\u2014] ", one["title"])[-1]


def _start(one: dict) -> bool:
    try:
        if one.get("folder"):
            os.startfile(one["folder"])
        elif one.get("url") and one["path"]:
            subprocess.Popen([one["path"], "--new-window" if one["exe"] != "firefox.exe" else "-new-window", one["url"]], close_fds=True)
        elif one.get("app"):
            os.startfile("shell:AppsFolder\\" + one["app"])
        else:
            os.startfile(one["path"], "open", "", os.path.dirname(one["path"]))
        return True
    except OSError:
        return False


def _fits(one: dict, window, folders: dict) -> bool:
    hwnd, title, exe, _ = window
    if exe != one["exe"]:
        return False
    if one.get("folder"):
        return os.path.normcase(folders.get(hwnd, "")) == os.path.normcase(one["folder"])
    # Store apps share one program: they are told apart by their names.
    return exe != "applicationframehost.exe" or winapps.fold(_called(one)) in winapps.fold(title)


def set_up(items: list[dict], stopped=lambda: False) -> tuple[list[str], list[str]]:
    """Opens what is not open, puts each into its place, the rest out of the way. (what is there now, what did not come)"""
    first, used, at = {w[0] for w in _windows()}, set(), {}
    folders = _folders() if any(o.get("folder") for o in items) else {}

    def take(new: bool):
        for i, one in enumerate(items):
            if i in at:
                continue
            for w in _windows():
                if w[0] not in used and (not new or w[0] not in first or one["exe"] == "explorer.exe") and _fits(one, w, folders):
                    used.add(w[0])
                    at[i] = w[0]
                    _put(w[0], one["show"], one["box"])
                    break
    take(False)
    asked = {i for i, one in enumerate(items) if i not in at and _start(one)}
    end = time.monotonic() + START_S
    while asked - at.keys() and time.monotonic() < end and not stopped():
        time.sleep(.5)
        if any(items[i].get("folder") for i in asked - at.keys()):
            folders = _folders()
        take(True)
    if at and not stopped():
        for hwnd, *_ in _windows():
            if hwnd in first and hwnd not in used:
                user32.ShowWindow(hwnd, 7)  # nothing is closed: there may be work in it
        if asked:
            time.sleep(SETTLE_S)
        for i in sorted(at, reverse=True):  # the first of them was in front
            _put(at[i], items[i]["show"], items[i]["box"])
            if items[i]["show"] != 2:
                winapps.bring_front(at[i], .3)
    return [_called(items[i]) for i in sorted(at)], [_called(o) for i, o in enumerate(items) if i not in at]


def run(asked: re.Match, stopped=lambda: False) -> str:
    """Does what the line says; what to tell the user. ValueError with a reason."""
    there = kept()
    if asked[1]:
        return "\n".join(f"{name}: {', '.join(map(_called, items))}" for name, items in there.items()) or "Kayıtlı bir masa düzeni yok."
    what, name = asked[2].lower(), " ".join(asked[3].split())[:60].strip(" \"'.")
    if what == "save":
        if not name:
            raise ValueError("it needs a name")
        items = look()
        if not items:
            raise ValueError("no program is open that could be kept")
        there.pop(_named(name, {k: 0 for k in there if winapps.fold(k) == winapps.fold(name)}) or "", None)
        _keep({**there, name: items})
        return f'"{name}" düzeni kaydedildi: {", ".join(map(_called, items))}'
    known = _named(name, there)
    if not known:
        raise ValueError(f'nothing is kept as "{name}". There is: {", ".join(there) or "nothing yet"}. A desk is kept once its programs are open: desk save "name"')
    if what == "delete":
        items = there.pop(known)
        _keep(there)
        return f'"{known}" düzeni silindi'
    came, missing = set_up(there[known], stopped)
    if not came:
        raise ValueError("none of its programs could be opened: " + ", ".join(missing))
    return f'"{known}" düzeni açık: {", ".join(came)}' + (f'. Açılmayan: {", ".join(missing)}' if missing else "")
