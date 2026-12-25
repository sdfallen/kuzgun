"""Looking after the PC: programs removed, kept from starting with Windows or ended by force, old leftovers cleaned away,
and a check-up that says what slows it down. One line each, no window to click through."""
from __future__ import annotations

import ctypes
import os
import re
import shlex
import subprocess
import time
import winreg

import winapps

NO_WINDOW = 0x08000000
LINE = re.compile(r"care (?:(uninstall|startup off|startup on|stop) (.+)|(clean up)|(empty bin)|(wifi password)|(virus scan))", re.I | re.S)
OLD_S = 24 * 3600  # a younger temporary file may still be in use
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
REMOVE = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
REMOVE32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
STORE = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"
HKCU, HKLM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
# Without these Windows goes down, or is no longer Windows.
NEEDED = {"system", "registry", "smss", "csrss", "wininit", "winlogon", "services", "lsass", "svchost", "dwm", "fontdrvhost", "sihost",
          "ctfmon", "conhost", "runtimebroker", "taskhostw", "audiodg", "spoolsv", "msmpeng", "memory compression", "kuzgun", "freefall", "applicationframehost"}


class Unclear(ValueError):
    """Nothing, or more than one thing, has that name: the message names what there is."""


def _open(root, path, access=winreg.KEY_READ):
    try:
        return winreg.OpenKey(root, path, 0, access)
    except OSError:
        return None


def _values(root, path) -> dict:
    if not (key := _open(root, path)):
        return {}
    with key:
        return {n: v for n, v, _ in (winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1]))}


def _keys(root, path) -> list[str]:
    if not (key := _open(root, path)):
        return []
    with key:
        return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]


def pick(name: str, there: dict) -> str:
    """The one key of `there` that is meant by `name`: the same words, else all of them in it."""
    want = winapps.fold(name)
    folded = {k: winapps.fold(k) for k in there}
    for fits in (lambda f: f == want, lambda f: f.replace(" ", "") == want.replace(" ", ""),
                 lambda f: f.startswith(want + " "), lambda f: set(want.split()) <= set(f.split())):  # never a mere part of a word
        if hits := [k for k, f in folded.items() if want and fits(f)]:
            if len(hits) == 1:
                return hits[0]
            raise Unclear(f'"{name}" is the name of several: ' + "; ".join(sorted(hits)[:12]) + ". Take the one the user means, by its whole name")
    near = [k for k, f in folded.items() if any(w in f for w in want.split() if len(w) > 2)]
    raise Unclear(f'nothing here is called "{name}"' + (". Similar: " + "; ".join(sorted(near)[:12]) if near else ""))


# ------------------------------------------------------------ what starts with Windows
def _links(folder: str) -> list[str]:
    try:
        return [n for n in os.listdir(folder) if n.lower() != "desktop.ini"]
    except OSError:
        return []


def startup() -> dict[str, tuple]:
    """name -> (on, root, key, value name) of all that starts with Windows, as the Task Manager shows it."""
    out = {}
    mine = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup")
    all_ = os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs\StartUp")
    for root, switch, names in ((HKCU, "Run", _values(HKCU, RUN)), (HKLM, "Run", _values(HKLM, RUN)), (HKLM, "Run32", _values(HKLM, RUN32)),
                                (HKCU, "StartupFolder", _links(mine)), (HKLM, "StartupFolder", _links(all_))):
        states = _values(root, rf"{APPROVED}\{switch}")
        for n in filter(None, names):
            state = states.get(n)
            out[re.sub(r"\.(lnk|exe|bat|cmd|vbs)$", "", n, flags=re.I)] = (not (state and state[0] & 1), root, rf"{APPROVED}\{switch}", n)
    apps = {i.partition("_")[0].lower(): n for n, i in winapps.start_apps() if "!" in i}
    for package in _keys(HKCU, STORE):
        for task in _keys(HKCU, rf"{STORE}\{package}"):
            state = _values(HKCU, rf"{STORE}\{package}\{task}").get("State")
            if isinstance(state, int):
                name = apps.get(package.partition("_")[0].lower())
                if name:
                    out[name] = (state in (2, 4), HKCU, rf"{STORE}\{package}\{task}", None)
    return out


def _switch(name: str, on: bool) -> str:
    there = startup()
    found = pick(name, there)
    was, root, key, value = there[found]
    if was == on:
        return f"{found} zaten {'açılışta başlıyor' if on else 'açılışta başlamıyor'}."
    if value is None:
        with winreg.OpenKey(root, key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "State", 0, winreg.REG_DWORD, 2 if on else 1)
    else:
        data = bytes([2 if on else 3]) + bytes(11)
        if root == HKCU:
            with winreg.CreateKeyEx(root, key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, value, 0, winreg.REG_BINARY, data)
        else:  # set for every user of this PC: Windows asks
            _raised("reg.exe", f'add "HKLM\\{key}" /v "{value}" /t REG_BINARY /d {data.hex()} /f')
    if startup()[found][0] != on:
        raise OSError("Windows did not take it: it asks for permission first, which only the user can give")
    return f"{found} artık bilgisayarla birlikte {'başlayacak' if on else 'başlamayacak'}."


class _Execute(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("mask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p), ("verb", ctypes.c_wchar_p), ("file", ctypes.c_wchar_p),
                ("args", ctypes.c_wchar_p), ("folder", ctypes.c_wchar_p), ("show", ctypes.c_int), ("inst", ctypes.c_void_p), ("ids", ctypes.c_void_p),
                ("klass", ctypes.c_wchar_p), ("key", ctypes.c_void_p), ("hot", ctypes.c_ulong), ("icon", ctypes.c_void_p), ("process", ctypes.c_void_p)]


def _raised(exe: str, args: str, verb: str | None = "runas", wait_s: float = 40, show: int = 0) -> bool:
    """Runs it, with Windows' own question when it needs more rights; True when it ended in time."""
    do = _Execute(size=ctypes.sizeof(_Execute), mask=0x40, verb=verb, file=exe, args=args, show=show)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(do)):
        raise OSError("the user did not allow it, or it could not start")
    if not do.process:
        return True
    k = ctypes.windll.kernel32
    ended = k.WaitForSingleObject(ctypes.c_void_p(do.process), int(wait_s * 1000)) == 0
    k.CloseHandle(ctypes.c_void_p(do.process))
    return ended


# ------------------------------------------------------------ programs
def programs() -> dict[str, dict]:
    """What the page "Apps" of Windows lists of programs, by name."""
    out = {}
    for root, path in ((HKCU, REMOVE), (HKLM, REMOVE), (HKLM, REMOVE32)):
        for key in _keys(root, path):
            about = _values(root, rf"{path}\{key}")
            name = str(about.get("DisplayName") or "").strip()
            if name and about.get("UninstallString") and not about.get("SystemComponent") and not about.get("ParentKeyName"):
                out[name] = {**about, "at": (root, rf"{path}\{key}"), "key": key}
    return out


def command(about: dict) -> tuple[str, str, bool]:
    """(program, arguments, does it alone) that removes it."""
    if about.get("WindowsInstaller") and re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", about.get("key", "")):
        return "msiexec.exe", f"/x {about['key']} /passive /norestart", True
    quiet = str(about.get("QuietUninstallString") or "").strip()
    line = os.path.expandvars(quiet or str(about["UninstallString"]).strip())
    m = re.match(r'"([^"]+)"\s*(.*)', line, re.S) or re.match(r"(.+?\.exe)\b\s*(.*)", line, re.S | re.I)
    exe, args = (m[1], m[2]) if m else (shlex.split(line, posix=False)[0], "")
    if re.fullmatch(r"unins\d{3}\.exe", os.path.basename(exe), re.I):  # Inno Setup
        return exe, "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", True
    return exe, args, bool(quiet)


def _remove(name: str) -> str:
    there = programs()
    store = {n: i for n, i in winapps.start_apps() if "!" in i and n not in there}
    found = pick(name, {**there, **store})
    if found in store:
        family = store[found].partition("!")[0]
        script = (f"$p = Get-AppxPackage | Where-Object PackageFamilyName -eq '{family}'; if ($p.NonRemovable) {{ exit 3 }}; "
                  f"$p | Remove-AppxPackage -ErrorAction Stop; if (Get-AppxPackage | Where-Object PackageFamilyName -eq '{family}') {{ exit 4 }}")
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, stdin=subprocess.DEVNULL,
                              creationflags=NO_WINDOW, timeout=90)
        if done.returncode:
            raise OSError("this app belongs to Windows and cannot be removed" if done.returncode == 3 else "Windows did not remove it")
        winapps.start_apps(refresh=True)
        return f"{found} kaldırıldı."
    about = there[found]
    exe, args, alone = command(about)
    _raised(exe, args, None, 60 if alone else 3, 1)
    end = time.monotonic() + (20 if alone else 0)
    while (left := _open(*about["at"])) and time.monotonic() < end:
        left.Close()
        time.sleep(.5)
    if left:
        left.Close()
        return f"OPEN {found}"
    winapps.start_apps(refresh=True)
    return f"{found} kaldırıldı."


def _running() -> dict[int, tuple[str, int]]:
    """pid -> (program without .exe, parent)."""
    import pcinfo
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap, entry, out = ctypes.c_void_p(k.CreateToolhelp32Snapshot(2, 0)), pcinfo._Entry(size=ctypes.sizeof(pcinfo._Entry)), {}
    more = k.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        out[entry.pid] = (re.sub(r"\.exe$", "", entry.exe, flags=re.I), entry.parent)
        more = k.Process32NextW(snap, ctypes.byref(entry))
    k.CloseHandle(snap)
    return out


def _stop(name: str) -> str:
    """Ends a program by force, with all its windows."""
    running, want = _running(), winapps.fold(re.sub(r"\.exe$", "", name.strip(), flags=re.I))
    ours = {os.getpid(), os.getppid()}
    while grown := {p for p, (_, parent) in running.items() if parent in ours} - ours:
        ours |= grown
    named = {exe for exe, _ in running.values()}
    exes = {exe for exe in named if winapps.fold(exe) == want}
    if not exes:  # by the title or the name in the Start menu: "Hesap Makinesi", "Google Chrome"
        titled = {}
        for hwnd, title, exe, _ in winapps.windows():
            if exe == "applicationframehost.exe":  # the frame of every Store app: the app is the one inside
                exe = winapps.framed(hwnd)
            if exe:  # by the name of the program, never by the page or file it shows
                titled.setdefault(re.split(r" [-\u2013\u2014] ", title)[-1], exe)
        try:
            exes = {re.sub(r"\.exe$", "", titled[pick(name, titled)], flags=re.I)}
        except Unclear:
            exes = {pick(name, dict.fromkeys(named - {n for n in named if n.lower() in NEEDED}))}
    if any(exe.lower() in NEEDED for exe in exes):
        raise Unclear(f"{name} is a part of Windows that must keep running")
    small = {exe.lower() for exe in exes}
    pids = [p for p, (exe, _) in running.items() if exe.lower() in small and p not in ours]
    if not pids:
        raise Unclear(f"{name} is not running")
    subprocess.run(["taskkill", "/F", *(x for p in pids for x in ("/PID", str(p)))], capture_output=True, stdin=subprocess.DEVNULL,
                   creationflags=NO_WINDOW, timeout=15)
    if small == {"explorer"}:  # the taskbar and the desktop come back
        subprocess.Popen(["explorer.exe"])
    time.sleep(.4)
    left = _running()
    if small != {"explorer"} and any(p in left and left[p][0].lower() in small for p in pids):
        raise OSError("Windows did not let it be ended: it runs with more rights than Kuzgun")
    return f"{sorted(exes)[0]} zorla kapatıldı."


# ------------------------------------------------------------ leftovers
def leftovers() -> list[str]:
    """Folders in which nothing is the user's own work."""
    local, windows = os.environ.get("LOCALAPPDATA", ""), os.environ.get("SystemRoot", r"C:\Windows")
    return [p for p in dict.fromkeys((os.path.join(local, "Temp"), os.path.join(windows, "Temp"), os.path.join(local, "CrashDumps"),
                                      os.path.join(local, r"Microsoft\Windows\WER"), os.path.join(local, "D3DSCache"),
                                      os.path.join(local, r"NVIDIA\DXCache"))) if os.path.isdir(p)]


def clean(folders: list[str], older_s: float = OLD_S, dry: bool = False, seconds: float = 40) -> tuple[int, int]:
    """(bytes, files) freed: whatever nobody has touched for `older_s` and nobody holds open. Links are never followed."""
    end, limit, freed, count = time.monotonic() + seconds, time.time() - older_s, 0, 0

    def walk(folder: str, top: bool) -> bool:
        """True when nothing is left in it."""
        nonlocal freed, count
        empty = True
        try:
            inside = list(os.scandir(folder))
        except OSError:
            return False
        for e in inside:
            if time.monotonic() > end:
                return False
            try:
                about = e.stat(follow_symlinks=False)
                if e.is_symlink() or e.is_junction():
                    empty = False
                elif e.is_dir(follow_symlinks=False):
                    # A folder with one young file is in use as a whole.
                    if _youngest(e.path, limit) and walk(e.path, False) and not dry:
                        os.rmdir(e.path)
                    else:
                        empty = False
                elif max(about.st_mtime, about.st_ctime) < limit:
                    if not dry:
                        os.unlink(e.path)
                    freed += about.st_size
                    count += 1
                else:
                    empty = False
            except OSError:
                empty = False  # held open, or not this user's
        return empty and not top
    for folder in folders:
        walk(folder, True)
    return freed, count


def _youngest(folder: str, limit: float) -> bool:
    """Is all in it older than `limit`?"""
    for path, _, files in os.walk(folder):
        for n in files:
            try:
                about = os.lstat(os.path.join(path, n))
                if max(about.st_mtime, about.st_ctime) >= limit:
                    return False
            except OSError:
                return False
    return True


class _Bin(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("bytes", ctypes.c_longlong), ("items", ctypes.c_longlong)]


def bin_() -> tuple[int, int]:
    """(bytes, things) in the recycle bin."""
    about = _Bin(size=ctypes.sizeof(_Bin))
    return (0, 0) if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(about)) else (about.bytes, about.items)


def _size(n: int) -> str:
    return f"{n / (1 << 30):.1f} GB".replace(".", ",") if n >= 1 << 30 else f"{n >> 20} MB"


def wifi_password() -> str:
    """Of the network this PC is on, as Windows keeps it. It goes to the user alone, never to a model or the log."""
    def netsh(*words):
        return subprocess.run(["netsh", "wlan", "show", *words], capture_output=True, encoding="oem", errors="replace", stdin=subprocess.DEVNULL,
                              creationflags=NO_WINDOW, timeout=8).stdout
    if not (name := re.search(r"^\s*SSID\s*: (.+?)\s*$", netsh("interfaces"), re.M)):
        raise OSError("this PC is on no Wi-Fi network")
    about = netsh("profile", f"name={name[1]}", "key=clear")
    if not (key := re.search(r"^\s*(?:Key Content|Anahtar İçeri[gğ]i|Anahtar .{0,3}çeri.{0,3}i)\s*: (.+?)\s*$", about, re.M)):
        raise OSError("Windows keeps no password for this network")
    return f"{name[1]} ağının şifresi: {key[1]}"


def virus_scan() -> str:
    """Windows' own quick scan, in the background; Windows itself tells the user what it finds."""
    exe = os.path.expandvars(r"%ProgramFiles%\Windows Defender\MpCmdRun.exe")
    scan = subprocess.Popen([exe, "-Scan", "-ScanType", "1"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=NO_WINDOW)
    try:
        code = scan.wait(4)
    except subprocess.TimeoutExpired:
        return "Virüs taraması arkada başladı, birkaç dakika sürer. Bir şey bulunursa Windows haber verir."
    if code:
        raise OSError("Windows' own scanner is not at work here, another antivirus is probably in charge: open that one")
    return "Virüs taraması bitti, bir şey bulunmadı."


def run(asked: re.Match) -> str:
    """Does what the line says; what to tell the user. Unclear: which one? OSError: Windows did not let it."""
    if asked[1]:
        what, name = asked[1].lower(), asked[2].strip()
        return _remove(name) if what == "uninstall" else _stop(name) if what == "stop" else _switch(name, what == "startup on")
    if asked[3]:
        freed, count = clean(leftovers())
        in_bin = bin_()
        return (f"{count} eski geçici dosya silindi, {_size(freed)} yer açıldı." if count else "Silinecek eski geçici dosya yoktu.") + \
            (f" Çöp kutusunda {_size(in_bin[0])} daha var." if in_bin[0] > 50 << 20 else "")
    if asked[4]:
        held = bin_()
        if not held[1]:
            return "Çöp kutusu zaten boş."
        if ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7):
            raise OSError("Windows did not empty it")
        return f"Çöp kutusu boşaltıldı, {_size(held[0])} yer açıldı."
    return virus_scan() if asked[6] else wifi_password()


def check_up() -> str:
    """What slows this PC down, for the model to act on."""
    import pcinfo
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:
        parts = pool.submit(pcinfo._quiet, pcinfo.load), pool.submit(startup), pool.submit(clean, leftovers(), OLD_S, True, 2.5)
        load, there, (old, count) = (p.result() for p in parts)
    up = ctypes.windll.kernel32
    up.GetTickCount64.restype = ctypes.c_ulonglong
    days, in_bin = up.GetTickCount64() / 86400000, bin_()
    on, off = sorted(n for n, s in there.items() if s[0]), sorted(n for n, s in there.items() if not s[0])
    return "\n".join(["Check-up of this PC", *pcinfo.now(load), f"Running since {days:.1f} days ago" + (" (a restart helps)" if days > 5 else ""),
                      "Starts with Windows: " + (", ".join(on) or "nothing"), "Switched off already, leave it so: " + (", ".join(off) or "nothing"),
                      f"Old temporary files: at least {_size(old)} in {count} files" if count else "Old temporary files: not counted, a clean up tells", f"Recycle bin: {_size(in_bin[0])} in {in_bin[1]} things",
                      "Now, when the user wants it faster or cleaner: write the lines that help (clean up, startup off for what need not run from the "
                      "start, stop program only for what they do not use and that holds much), and done with what it brings, in numbers. Name what "
                      "you switched off. When nothing much is wrong, say so and what really slows it (little memory, an old drive)."])
