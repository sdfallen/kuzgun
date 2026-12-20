"""Opt-in local Windows desktop acceptance fixture.

No model, network, credentials, desktop screenshots or saved images.
Only the fixture's coloured canvas is captured. Tagged test input is sent
only while this process's fixture owns foreground and the intended target.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import os
import sys
import tkinter as tk

import mss

from freefall._win32 import ensure_dpi_aware
from freefall.act.events import OSEvent
from freefall.act.interrupt import UserInputMonitor
from freefall.act.windows import WindowsBackend
from freefall.safety.killswitch import KillSwitch


def main() -> int:
    if sys.platform != "win32" or "--opt-in-fixture" not in sys.argv:
        print("This local fixture requires explicit --opt-in-fixture.")
        return 2
    ensure_dpi_aware()
    user32 = C.WinDLL("user32.dll", use_last_error=True, winmode=0x800)
    user32.GetForegroundWindow.restype = W.HWND
    user32.GetAncestor.argtypes = [W.HWND, W.UINT]
    user32.GetAncestor.restype = W.HWND
    user32.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
    user32.GetWindowThreadProcessId.restype = W.DWORD
    user32.WindowFromPoint.argtypes = [W.POINT]
    user32.WindowFromPoint.restype = W.HWND
    user32.GetAsyncKeyState.argtypes = [C.c_int]
    user32.GetAsyncKeyState.restype = C.c_short

    root = tk.Tk()
    root.title("Freefall Windows - local fixture")
    root.geometry("500x370")
    root.configure(bg="#182c3d")
    root.attributes("-topmost", True)
    tk.Label(root, text="Freefall local fixture • no network", bg="#182c3d", fg="white",
             font=("Segoe UI", 14, "bold")).pack(pady=10)
    canvas = tk.Canvas(root, width=240, height=60, bg="#224466", highlightthickness=0)
    canvas.pack(pady=5)
    clicked = tk.BooleanVar(value=False)
    button = tk.Button(root, text="Fixture click", command=lambda: clicked.set(True), width=20)
    button.pack(pady=12)
    entry = tk.Entry(root, width=30, font=("Segoe UI", 12))
    entry.pack(pady=5)
    outcome = tk.StringVar(value="Click Start local test, then do not touch mouse/keyboard. Esc cancels.")
    tk.Label(root, textvariable=outcome, bg="#182c3d", fg="white").pack(pady=15)
    root.update_idletasks()
    root.lift()
    root.focus_force()
    entry.focus_force()

    guard = KillSwitch()
    monitor = UserInputMonitor(guard).start()
    backend = WindowsBackend()
    code = 2

    def own_root(hwnd):
        return user32.GetAncestor(hwnd, 2) if hwnd else None

    root_handle = own_root(root.winfo_id())

    def owns_foreground() -> bool:
        hwnd = user32.GetForegroundWindow()
        pid = W.DWORD()
        if hwnd:
            user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
        return bool(hwnd and pid.value == os.getpid() and own_root(hwnd) == root_handle)

    def abort(*_):
        guard.trigger("user cancelled fixture")
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", abort)
    root.bind("<Escape>", abort)

    def test():
        nonlocal code
        baseline = monitor.user_events
        def require_safe(x=None, y=None):
            if monitor.error or guard.stopped or monitor.user_events != baseline or not owns_foreground():
                raise RuntimeError(f"Fixture stopped (foreground={owns_foreground()}, monitor_ok={not monitor.error}, user_event={monitor.user_events != baseline}, killed={guard.stopped}); no further input.")
            if any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x10,0x11,0x12,0x5B,0x5C,0x01,0x02,0x04)):
                raise RuntimeError("A modifier/button is held; test cancelled.")
            if x is not None and own_root(user32.WindowFromPoint(W.POINT(x,y))) != root_handle:
                raise RuntimeError("Mouse point is not within the fixture.")

        try:
            require_safe()
            left, top = canvas.winfo_rootx(), canvas.winfo_rooty()
            rect = dict(left=left+5, top=top+5, width=30, height=30)
            require_safe(left+10,top+10)
            with mss.MSS() as cap:
                sample = cap.grab(rect)
                assert (sample.width, sample.height) == (30, 30), "capture dimensions"
                assert sample.pixel(10,10) == (34,68,102), "fixture colour not visible"
            print("Fixture-only MSS capture: PASS", flush=True)

            x = button.winfo_rootx()+button.winfo_width()//2
            y = button.winfo_rooty()+button.winfo_height()//2
            require_safe(x,y)
            try:
                backend.post(OSEvent("mouse_down",x=x,y=y))
            finally:
                backend.post(OSEvent("mouse_up"))
            root.update()
            assert clicked.get(), "fixture did not receive click"
            print("Tagged native mouse click: PASS", flush=True)

            entry.focus_force()
            root.update()
            for char in "FREEFALL_OK":
                require_safe()
                if root.focus_get() != entry:
                    raise RuntimeError("Fixture entry lost focus")
                backend.post(OSEvent("unicode", text=char))
                root.update()
            assert entry.get() == "FREEFALL_OK", "fixture text mismatch"
            assert monitor.user_events == baseline, "agent inputs were not filtered"
            print("Tagged native typing: PASS", flush=True)
            print("Input hook observed no agent events as user input: PASS", flush=True)
            outcome.set("Local capture, click and typing: PASS")
            code = 0
        except Exception as exc:
            print(f"Fixture safely stopped: {type(exc).__name__}: {exc}", flush=True)
            outcome.set("Stopped safely • check terminal")
        finally:
            root.after(2200, root.destroy)
    def begin():
        start_button.configure(state="disabled")
        outcome.set("Testing now; please keep hands off.")
        root.after(900, test)
    start_button = tk.Button(root, text="Start local test", command=begin, width=22)
    start_button.pack(pady=6)
    root.after(60000, abort)
    try:
        root.mainloop()
    finally:
        monitor.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
