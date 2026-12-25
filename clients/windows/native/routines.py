"""Tasks that Kuzgun does by itself when their time comes: once, every day, on some days of the week, or every so many minutes.
Kept in a file; the engine looks at the clock, and Windows opens Kuzgun for them when it is closed."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import threading
from datetime import datetime, timedelta
from pathlib import Path

import winapps

REMIND = "hatırlat: "  # what begins so is only told, without a model
FILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "routines.json"
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
GUN = ("pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar")
WHEN = (r"(?:(?:weekly )?(?:on )?(?:every (?=[a-z]*day\b))?(daily|day|weekdays|weekends|(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day(?:, ?| and | )?)+) (?:at )?(\d{1,2}[:.]\d{2})|"
        r"(?:once )?(?:at )?((?:\d{4}-\d{2}-\d{2}[ T])?\d{1,2}[:.]\d{2})|every (?:(\d{1,4}) ?)?(minutes?|hours?))")
LINE = re.compile(rf"routine (?:(list)|(off)(?: (.+))?|{WHEN} \| (.+))", re.I | re.S)
MOST = 30
LATE = timedelta(hours=3)  # the PC was off or asleep: done still, a little later
AT_ONCE = timedelta(minutes=10)  # but nobody wants it switched off the next morning
ENDS = re.compile(r"\b(kapat|kapa|uyut|kilitle|yeniden baslat|durdur|sessiz|shut ?down|restart|sleep|lock|turn off|close|mute)")
TASK = "Kuzgun zamanli isler"
_lock = threading.Lock()


def kept() -> list[dict]:
    try:
        there = json.loads(FILE.read_text(encoding="utf-8"))
        return [r for r in there if isinstance(r, dict) and r.get("text") and datetime.fromisoformat(r["next"])]
    except (FileNotFoundError, ValueError, TypeError, KeyError):
        return []  # any other OSError goes up: a file that is only busy must not be written over


def _keep(there: list[dict]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fresh = FILE.with_suffix(".new")
    fresh.write_text(json.dumps(there, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(fresh, FILE)


def _next(r: dict, after: datetime) -> datetime | None:
    """The first time after `after`; None when it was for once."""
    if r.get("every"):
        return after + timedelta(minutes=r["every"])
    if not r.get("days"):
        return None
    hour, minute = map(int, r["clock"].split(":"))
    for n in range(8):
        at = (after + timedelta(days=n)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if at > after and at.weekday() in r["days"]:
            return at
    return None


def _clock(text: str) -> str:
    hour, minute = map(int, re.split("[:.]", text))
    if hour > 23 or minute > 59:
        raise ValueError(text)
    return f"{hour:02}:{minute:02}"


def told(r: dict) -> str:
    """When it comes, for the user."""
    if r.get("every"):
        return f"her {r['every'] // 60} saatte bir" if r["every"] % 60 == 0 else f"her {r['every']} dakikada bir"
    at = datetime.fromisoformat(r["next"])
    if not r.get("days"):
        return at.strftime("%d.%m.%Y %H:%M")
    days = {tuple(range(7)): "her gün", tuple(range(5)): "hafta içi her gün", (5, 6): "hafta sonu"}.get(tuple(r["days"]))
    return f"{days or 'her ' + ', '.join(GUN[d] for d in r['days'])} {r['clock']}"


def run(asked: re.Match, now: datetime | None = None) -> str:
    """Does what the line says; what to tell the user. ValueError: no such time."""
    now = now or datetime.now()
    with _lock:
        there = kept()
        if asked[1]:
            return "\n".join(f"{told(r)}: {r['text'].removeprefix(REMIND)}" for r in sorted(there, key=lambda r: r["next"])) or "Kurulu bir zamanlı iş yok."
        if asked[2]:
            if not there:
                return "Kurulu bir zamanlı iş yoktu."
            gone = there
            if asked[3]:
                want = set(winapps.fold(asked[3]).split())
                shared = [len(want & set(winapps.fold(told(r) + " " + r["text"]).split())) for r in there]
                if not max(shared):
                    raise ValueError("none of them is about that. There are: " + "; ".join(f"{told(r)}: {r['text']}" for r in there))
                gone = [r for r, n in zip(there, shared, strict=True) if n == max(shared)][:1]
            _keep([r for r in there if r not in gone])
            said = "Bütün zamanlı işler silindi." if not asked[3] else f"Silindi: {told(gone[0])}, {gone[0]['text']}"
        else:
            _, _, _, days, clock, once, every, unit, text = asked.groups()
            r = {"text": " ".join(text.split())[:600]}
            if unit:
                r["every"] = int(every or 1) * (60 if unit.lower().startswith("hour") else 1)
                if r["every"] < 1:
                    raise ValueError("every 1 minute is the least")
                first = now + timedelta(minutes=r["every"])
            elif once:
                day, _, at = once.replace("T", " ").rpartition(" ")
                hour, minute = map(int, _clock(at).split(":"))
                first = (datetime.fromisoformat(day) if day else now).replace(hour=hour, minute=minute, second=0, microsecond=0)
                if first <= now:
                    if day:
                        raise ValueError("that time is over")
                    first += timedelta(days=1)
            else:
                days = days.lower()
                r["days"] = (list(range(7)) if days in ("daily", "day") else list(range(5)) if days == "weekdays" else [5, 6] if days == "weekends"
                             else [i for i, d in enumerate(DAYS) if d in days])
                r["clock"] = _clock(clock)
                first = _next(r, now)
            r["next"] = first.isoformat(timespec="seconds")
            there = [x for x in there if (x["text"], told(x)) != (r["text"], told(r))]
            if len(there) >= MOST:
                raise ValueError(f"there are {MOST} already: one has to go first")
            _keep(there + [r])
            said = f"{told(r)}: {r['text'].removeprefix(REMIND)}"
    threading.Thread(target=_wake_for_them, daemon=True).start()
    return said


def due(now: datetime | None = None) -> str | None:
    """The text of one task whose time has come, and never again for that time."""
    now, text, left = now or datetime.now(), None, []
    with _lock:
        there = kept()
        for r in there:
            at = datetime.fromisoformat(r["next"])
            if at > now or text:
                left.append(r)
                continue
            if ahead := _next(r, now):
                left.append({**r, "next": ahead.isoformat(timespec="seconds")})
            if now - at <= (AT_ONCE if ENDS.search(winapps.fold(r["text"])) and not r["text"].startswith(REMIND) else LATE):
                text = r["text"]
        if left != there:
            _keep(left)
    return text


# Windows opens Kuzgun when it is closed at such a time. One task of the user's own, with the times of all of them.
def app() -> str | None:
    exe = Path(__file__).resolve().parent.parent / "Kuzgun.exe"
    return str(exe) if exe.is_file() else None


def script(there: list[dict], exe: str) -> str:
    times = []
    for r in there:
        if r.get("days"):
            days = ",".join(DAYS[d].capitalize() for d in r["days"])
            times.append(f"New-ScheduledTaskTrigger -Weekly -DaysOfWeek {days} -At '{r['clock']}'")
        elif not r.get("every"):
            times.append(f"New-ScheduledTaskTrigger -Once -At '{r['next']}'")
    if not times:
        return f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction SilentlyContinue"
    exe = exe.replace("'", "''")
    return (f"$t = @({'; '.join(times)}); $a = New-ScheduledTaskAction -Execute '{exe}' -Argument '--zamanli'; "
            "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5; "
            f"Register-ScheduledTask -TaskName '{TASK}' -Trigger $t -Action $a -Settings $s -Force | Out-Null")


def _wake_for_them() -> None:
    if not (exe := app()):
        return
    line = base64.b64encode(script(kept(), exe).encode("utf-16-le")).decode()
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", line], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass  # they still come while Kuzgun is open
