"""What this computer is, as facts for the planner: model, board, processor,
memory modules and slots, graphics, disks, Windows and what loads it now."""
from __future__ import annotations

import socket
import re
import ctypes
import json
import os
import shutil
import string
import subprocess
import threading
import time

NO_WINDOW = 0x08000000
FRESH_S = 86400  # the parts; the load is read each time
# SMBIOS memory device type and Win32_PhysicalMemory form factor.
MEMORY = {20: "DDR", 21: "DDR2", 22: "DDR2 FB-DIMM", 24: "DDR3 (or DDR3L, 1.35 V: Windows does not tell; look up the part number before advising a purchase)", 26: "DDR4", 27: "LPDDR", 28: "LPDDR2",
          29: "LPDDR3", 30: "LPDDR4", 34: "DDR5", 35: "LPDDR5"}
FORM = {8: "DIMM (desktop)", 12: "SO-DIMM (laptop)"}
PARTS = r"""
$ErrorActionPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
function q($c,$p){@(Get-CimInstance $c | Select-Object $p)}
@{ pc=q Win32_ComputerSystem Manufacturer,Model,SystemFamily,PCSystemType
   product=q Win32_ComputerSystemProduct Version
   board=q Win32_BaseBoard Manufacturer,Product
   bios=q Win32_BIOS SMBIOSBIOSVersion,@{n='Date';e={$_.ReleaseDate.ToString('yyyy-MM-dd')}}
   cpu=q Win32_Processor Name,NumberOfCores,NumberOfLogicalProcessors
   slots=q Win32_PhysicalMemoryArray MemoryDevices,MaxCapacityEx
   ram=q Win32_PhysicalMemory DeviceLocator,Manufacturer,PartNumber,Capacity,Speed,ConfiguredVoltage,SMBIOSMemoryType,FormFactor
   gpu=q Win32_VideoController Name,DriverVersion,@{n='Date';e={$_.DriverDate.ToString('yyyy-MM-dd')}}
   disk=@(Get-PhysicalDisk | Select-Object FriendlyName,@{n='Media';e={"$($_.MediaType)"}},@{n='Bus';e={"$($_.BusType)"}},Size)
   net=@(Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter=1' | Select-Object Name)
   os=q Win32_OperatingSystem Caption,Version,OSArchitecture
   uefi=(Get-ItemProperty HKLM:\SYSTEM\CurrentControlSet\Control).PEFirmwareType
   secure=(Get-ItemProperty HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State).UEFISecureBootEnabled
} | ConvertTo-Json -Depth 4 -Compress"""
_lock = threading.Lock()


def _ask(script: str) -> dict:
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, timeout=25, creationflags=NO_WINDOW).stdout
    return json.loads(out.decode("utf-8-sig") or "{}")


def _kept() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Freefall", "pc.json")


def parts() -> dict:
    """The hardware, kept on disk for a day like the Start-menu list."""
    path = _kept()
    with _lock:
        try:
            if time.time() - os.path.getmtime(path) < FRESH_S:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        except (OSError, ValueError):
            pass
        found = _ask(PARTS)
        if found.get("pc"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(found, f, ensure_ascii=False)
        return found


class _Entry(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("usage", ctypes.c_ulong), ("pid", ctypes.c_ulong), ("heap", ctypes.c_size_t),
                ("module", ctypes.c_ulong), ("threads", ctypes.c_ulong), ("parent", ctypes.c_ulong),
                ("base", ctypes.c_long), ("flags", ctypes.c_ulong), ("exe", ctypes.c_wchar * 260)]


class _Used(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (n, ctypes.c_size_t) for n in ("peak", "working", "a", "b", "c", "d", "page", "ppage")]


def load() -> dict:
    """How busy the processor is over a quarter second, and what holds the most memory."""
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = ctypes.c_void_p
    times = [[ctypes.c_ulonglong() for _ in range(3)] for _ in range(2)]
    k.GetSystemTimes(*map(ctypes.byref, times[0]))
    snap, entry, held = ctypes.c_void_p(k.CreateToolhelp32Snapshot(2, 0)), _Entry(size=ctypes.sizeof(_Entry)), {}
    more = k.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        if h := k.OpenProcess(0x1000, False, entry.pid):  # QUERY_LIMITED_INFORMATION
            used = _Used(size=ctypes.sizeof(_Used))
            if k.K32GetProcessMemoryInfo(ctypes.c_void_p(h), ctypes.byref(used), used.size):
                name = entry.exe.removesuffix(".exe")
                held[name] = held.get(name, 0) + used.working
            k.CloseHandle(ctypes.c_void_p(h))
        more = k.Process32NextW(snap, ctypes.byref(entry))
    k.CloseHandle(snap)
    time.sleep(.25)
    k.GetSystemTimes(*map(ctypes.byref, times[1]))
    idle, kernel, user = (b.value - a.value for a, b in zip(*times))  # kernel time holds the idle time
    top = sorted(held.items(), key=lambda p: -p[1])[:8]
    return {"cpu": round(100 * (1 - idle / max(1, kernel + user))), "top": [{"n": n, "m": m >> 20} for n, m in top]}


def brief() -> str:
    """This PC in one line, when its parts are known already. However old: the first task does not wait for them."""
    try:
        with open(_kept(), encoding="utf-8") as f:
            about = describe(json.load(f))
    except (OSError, ValueError):
        return ""
    lines = dict(line.partition(": ")[::2] for line in about if not line.startswith((" ", "Graphics")))
    cards = [line.partition(": ")[2].partition(",")[0] for line in about if line.startswith("Graphics")]
    cards.sort(key=lambda c: "Intel" in c)  # beside another one, Intel's is not what games use
    ram = lines.get("Memory", "").partition(" in ")[0]
    return "; ".join(x for x in (lines.get("Model"), lines.get("Processor", "").partition(",")[0], ram and ram + " memory", "graphics " + " and ".join(cards),
                                 lines.get("System")) if x)


def warm() -> None:
    threading.Thread(target=lambda: _quiet(parts), daemon=True).start()


def _quiet(read):
    try:
        return read()
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def _gb(n) -> str:
    return f"{int(n or 0) / (1 << 30):.0f} GB"


def describe(d: dict) -> list[str]:
    d = {k: [v] if isinstance(v, dict) else v for k, v in d.items()}  # PowerShell unwraps lists of one

    def one(key):
        return (d.get(key) or [{}])[0]
    pc, slots, ram = one("pc"), one("slots"), d.get("ram") or []
    kind = {1: "desktop", 2: "laptop", 3: "workstation"}.get(pc.get("PCSystemType"), "computer")
    out = [f"Model: {pc.get('Manufacturer')} {one('product').get('Version') or ''} {pc.get('Model')} ({kind})",
           f"Mainboard: {one('board').get('Manufacturer')} {one('board').get('Product')}; BIOS "
           f"{one('bios').get('SMBIOSBIOSVersion')} of {one('bios').get('Date')}, "
           f"{'UEFI' if d.get('uefi') == 2 else 'legacy BIOS mode'}, secure boot {'on' if d.get('secure') and d.get('uefi') == 2 else 'off'}"]
    out += [f"Processor: {c.get('Name')}, {c.get('NumberOfCores')} cores, {c.get('NumberOfLogicalProcessors')} threads"
            for c in d.get("cpu") or []]
    total = sum(int(m.get("Capacity") or 0) for m in ram)
    top = f", at most {int(slots['MaxCapacityEx']) >> 20} GB by the BIOS" if slots.get("MaxCapacityEx") else ""
    out.append(f"Memory: {_gb(total)} in {len(ram)} of {slots.get('MemoryDevices') or '?'} slots{top}")
    for m in ram:
        volts = f", {int(m['ConfiguredVoltage']) / 1000:g} V" if m.get("ConfiguredVoltage") else ""
        out.append(f"  {m.get('DeviceLocator')}: {_gb(m.get('Capacity'))} "
                   f"{MEMORY.get(m.get('SMBIOSMemoryType'), 'unknown type')} {FORM.get(m.get('FormFactor'), '')} "
                   f"{m.get('Speed')} MHz{volts}, {m.get('Manufacturer')} {str(m.get('PartNumber') or '').strip()}")
    out += [f"Graphics: {g.get('Name')}, driver {g.get('DriverVersion')} of {g.get('Date')}" for g in d.get("gpu") or []]
    out += [f"Drive: {x.get('FriendlyName')}, {x.get('Media')} {x.get('Bus')}, {_gb(x.get('Size'))}" for x in d.get("disk") or []]
    out += ["Network: " + ", ".join(n.get("Name") or "" for n in d.get("net") or [])]
    out += [f"System: {one('os').get('Caption')} {one('os').get('Version')} {one('os').get('OSArchitecture')}"]
    return out


class _Memory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "free", "ptotal", "pfree", "vtotal", "vfree", "ext")]


def now(load: dict) -> list[str]:
    m = _Memory(size=ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    out = [f"Now: processor {load.get('cpu')}% busy, memory {m.load}% used ({_gb(m.free)} free)"]
    for letter in string.ascii_uppercase:
        if ctypes.windll.kernel32.GetDriveTypeW(letter + ":\\") == 3:
            try:
                use = shutil.disk_usage(letter + ":\\")
                out.append(f"  {letter}: {_gb(use.free)} free of {_gb(use.total)}")
            except OSError:
                pass
    if top := load.get("top"):
        out.append("  most memory: " + ", ".join(f"{p['n']} {p['m']} MB" for p in top))
    return out


def speed(seconds: float = 4.0) -> str:
    """How fast the internet connection is, measured as Cloudflare's own test page does it."""
    import httpx
    site, zeros = "https://speed.cloudflare.com", bytes(1 << 16)
    began, moved, lock, stop = 0.0, 0, threading.Lock(), threading.Event()

    def count(n):
        nonlocal moved
        with lock:
            moved += n

    def down():
        with httpx.stream("GET", site + "/__down?bytes=90000000", timeout=10) as r:
            for part in r.iter_raw(1 << 16):
                count(len(part))
                if stop.is_set():
                    break

    def up():
        def parts():
            while not stop.is_set():
                yield zeros
                count(len(zeros))
        httpx.post(site + "/__up", content=parts(), timeout=10)

    def measure(way):
        nonlocal began, moved
        stop.clear()
        moved = 0

        def one():
            try:
                way()
            except httpx.HTTPError:
                pass
        crew = [threading.Thread(target=one, daemon=True) for _ in range(4)]
        for t in crew:
            t.start()
        time.sleep(1.2)  # a connection starts slowly
        with lock:
            before, began = moved, time.monotonic()
        time.sleep(seconds)
        with lock:
            rate = (moved - before) * 8 / (time.monotonic() - began) / 1e6
        stop.set()
        for t in crew:
            t.join(1)
        return rate
    waits = []
    for _ in range(5):
        at = time.monotonic()
        try:
            with socket.create_connection(("speed.cloudflare.com", 443), 3):
                waits.append((time.monotonic() - at) * 1000)
        except OSError:
            pass
    if not waits:
        raise OSError("there is no internet connection")
    got, sent = measure(down), measure(up)
    return (f"Internet speed measured just now: download {got:.1f} Mbps, upload {sent:.1f} Mbps, ping {sorted(waits)[len(waits) // 2]:.0f} ms. "
            "(For comparison: 5 Mbps carries an HD film, 25 Mbps a 4K one.)\n" + "\n".join(_quiet(network) or []))


def _size(path: str, end: float) -> tuple[int, bool]:
    """Bytes under `path`, and whether all of it was seen before `end`."""
    total, todo = 0, [path]
    while todo:
        if time.monotonic() > end:
            return total, False
        try:
            with os.scandir(todo.pop()) as inside:
                for e in inside:
                    try:
                        if e.is_symlink() or e.is_junction():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass  # not this user's to read
    return total, True


def space(seconds: float = 15.0) -> list[str]:
    """What takes the room on the Windows drive: its biggest folders, one level below the crowded ones."""
    from concurrent.futures import ThreadPoolExecutor
    home, drive = os.path.expanduser("~"), os.environ.get("SystemDrive", "C:") + "\\"
    crowded = [drive, home, *(os.path.join(home, "AppData", n) for n in ("Local", "Roaming")),
               *(os.environ.get(n, "") for n in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"))]
    inner = {os.path.normcase(p) for p in [*crowded, os.path.join(drive, "Users"), os.path.join(home, "AppData")]}
    tops = []
    for base in filter(None, crowded):
        try:
            tops += [e.path for e in os.scandir(base) if e.is_dir(follow_symlinks=False) and not e.is_junction()
                     and os.path.normcase(e.path) not in inner]
        except OSError:
            pass
    end = time.monotonic() + seconds
    with ThreadPoolExecutor(24) as pool:
        sizes = list(zip(tops, pool.map(lambda p: _size(p, end), tops), strict=True))
    sizes.sort(key=lambda s: -s[1][0])
    return ["Biggest folders on " + drive + " (+ means: at least this much, not counted to the end):"] + \
        [f"  {_gb(n)}{'' if whole else '+'}  {path}" for path, (n, whole) in sizes[:20]]


def network() -> list[str]:
    """The Wi-Fi network by name and strength, and the address on it."""
    out = []
    said = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, encoding="oem", errors="replace",
                          stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=5).stdout
    if name := re.search(r"^\s*SSID\s*: (.+?)\s*$", said, re.M):
        strength, speed = re.search(r"(\d+)%", said), re.search(r"Mbps\)\s*: ([\d.]+)", said)
        out.append(f"Wi-Fi: connected to \"{name[1]}\"" + (f", signal {strength[1]} %" if strength else "")
                   + (f", {speed[1]} Mbps" if speed else ""))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # sends nothing: Windows only picks the way out
        out.append("Address on the local network: " + probe.getsockname()[0])
    return out


def facts(disk: bool = False) -> str:
    """disk: what fills it was asked too, which takes its time to count."""
    import quick
    return "\n".join(["This computer", *describe(_quiet(parts)), *now(_quiet(load)), *(_quiet(network) or []), quick.battery(),
                      *(space() if disk else []),
                      "These lines are read from the PC itself: when what was asked is in them (its model, slots, memory, space), answer "
                      "now, no search. Only whether a part fits, what is the most it takes, what it can run or whether something is "
                      "supported is not here: when that was asked, search the web for the model's name above and that question."])
