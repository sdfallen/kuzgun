"""Claude Code for a PC that does not have it yet: install it, sign in through the browser.

Both are Claude Code's own commands, run without a window. The sign-in page is
Claude's, in the user's browser; Kuzgun never sees the password or the token.
"""
import json
import os
import re
import subprocess
import sys
import threading

NO_WINDOW = 0x08000000
INSTALL = ("[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; "
           "irm https://claude.ai/install.ps1 | iex")
INSTALL_S = 1200  # about 250 MB to download
LOGIN_S = 600
TEXT = {"missing": "Claude Code kurulu değil.", "signed-out": "Claude hesabına giriş yapılmamış."}


class SetupNeeded(RuntimeError):
    def __init__(self, need):
        super().__init__(TEXT[need])
        self.need = need


def _env():
    from freefall.providers.claude_cli import clean_env
    return clean_env(os.environ)


def status():
    """"missing", "signed-out" or "ok"."""
    from freefall.providers.claude_cli import find_claude
    exe = find_claude()
    if not exe:
        return "missing"
    out = subprocess.run([exe, "auth", "status", "--json"], env=_env(), stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=30, creationflags=NO_WINDOW).stdout
    try:
        return "ok" if json.loads(out).get("loggedIn") else "signed-out"
    except (ValueError, AttributeError):
        return "ok"  # a version that answers differently: the first task will tell


def after_failure(text):
    """What a failed task was missing, or None when it failed for another reason."""
    try:
        need = status()
    except (OSError, subprocess.SubprocessError):
        return None
    if need != "ok":
        return need
    # Signed in on paper, but the server no longer takes it.
    return "signed-out" if re.search(r"/login|authentication_error|OAuth token", text or "") else None


def _run(argv, seconds, cancelled):
    """Exit code and last output line of a command that ends early when cancelled."""
    proc = subprocess.Popen(argv, env=_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    lines = []

    def read():
        for raw in proc.stdout:
            if line := raw.decode("utf-8", "replace").strip():
                lines.append(line)
    threading.Thread(target=read, daemon=True).start()
    waited = 0.0
    while proc.poll() is None:
        if cancelled.wait(.2) or (waited := waited + .2) > seconds:
            proc.kill()
            proc.wait()
            break
    if proc.returncode:  # for the log; an address of the sign-in is nobody else's business
        print("\n".join(s for s in lines[-15:] if "://" not in s), file=sys.stderr, flush=True)
    last = next((s for s in reversed(lines) if "://" not in s and "Paste code" not in s), "")
    return proc.returncode, last


def setup(emit):
    """Install when missing, then sign in when signed out. Closing stdin cancels."""
    from freefall.providers.claude_cli import find_claude
    cancelled = threading.Event()

    def listen():
        sys.stdin.buffer.raw.readline(2048)  # "stop", or the app is gone
        cancelled.set()
    threading.Thread(target=listen, daemon=True).start()

    def failed(what, last):
        if cancelled.is_set():
            return emit("setup", step="cancelled")
        return emit("setup", step="failed", need=need, text=f"{what} {last}".strip()[:300])

    need = status()
    if need == "missing":
        emit("setup", step="installing")
        code, last = _run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", INSTALL],
                          INSTALL_S, cancelled)
        if cancelled.is_set() or code or not find_claude():
            return failed("Claude Code kurulamadı.", last)
        need = status()
    if need == "signed-out":
        emit("setup", step="signing-in")
        code, last = _run([find_claude(), "auth", "login", "--claudeai"], LOGIN_S, cancelled)
        if cancelled.is_set() or code or status() != "ok":
            return failed("Giriş tamamlanmadı.", last)
    emit("setup", step="ready")
