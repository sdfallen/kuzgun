"""Alarms, timers and reminders: one line instead of a trip through the clock app.

Windows itself holds them as notifications due at their time, so they come
also when Kuzgun is closed. A sleeping PC shows them when it wakes."""
import base64
import html
import re
import subprocess
from datetime import datetime, timedelta

NO_WINDOW = 0x08000000
APP = "Freefall.Reminders"  # the name Windows files them under
DAYS = 30  # how far ahead a daily one is laid down
LINE = re.compile(r"remind (?:(off|list)|(in|at|daily) (\S+(?: \d{1,2}:\d{2})?)(?: (.*))?)", re.I | re.S)

READY = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$key = 'HKCU:\Software\Classes\AppUserModelId\%s'
if (-not (Test-Path $key)) { New-Item $key -Force | Out-Null }
Set-ItemProperty $key DisplayName 'Kuzgun'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$to = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('%s')
$known = try { $to.Setting.ToString() } catch { '' }
if (-not $known) {  # Windows drops what a name it has never seen has scheduled: one unseen notification makes it known
  $first = New-Object Windows.Data.Xml.Dom.XmlDocument
  $first.LoadXml('<toast><visual><binding template="ToastGeneric"><text>Kuzgun</text></binding></visual><audio silent="true"/></toast>')
  $first = New-Object Windows.UI.Notifications.ToastNotification $first
  $first.SuppressPopup = $true
  $to.Show($first)
  Start-Sleep -Milliseconds 500
  [Windows.UI.Notifications.ToastNotificationManager]::History.Clear('%s')
}
""" % (APP, APP, APP)
ADD = r"""
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%s')))
foreach ($at in '%s'.Split(' ')) {
  $to.AddToSchedule((New-Object Windows.UI.Notifications.ScheduledToastNotification $xml, ([DateTimeOffset][DateTime]::Parse($at))))
}
"""
TOLD = r"""
$to.GetScheduledToastNotifications() | Sort-Object DeliveryTime | ForEach-Object {
  $_.DeliveryTime.LocalDateTime.ToString('yyyy-MM-ddTHH:mm') + ' ' + $_.Content.GetElementsByTagName('text').Item(0).InnerText }
"""
DROP = "$all = @($to.GetScheduledToastNotifications()); $all | ForEach-Object { $to.RemoveFromSchedule($_) }; $all.Count"


def _ask(script: str) -> str:
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                           base64.b64encode((READY + script).encode("utf-16-le")).decode()],
                          capture_output=True, timeout=20, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise OSError("Windows did not take the reminder")
    return done.stdout.decode("utf-8", "replace").strip()


def _toast(text: str) -> str:
    text = html.escape(text, quote=True)
    return ('<toast scenario="alarm"><visual><binding template="ToastGeneric">'
            f'<text>{text}</text></binding></visual>'
            '<audio src="ms-winsoundevent:Notification.Looping.Alarm" loop="true"/><actions>'
            '<action activationType="system" arguments="snooze" content=""/>'
            '<action activationType="system" arguments="dismiss" content=""/></actions></toast>')


def due(how: str, when: str, now: datetime) -> list[datetime]:
    """When it is to come: in 10 (minutes, also 1.5), at 08:00 (the next one), at 2026-12-25 09:00, daily 21:00."""
    if how == "in":
        return [now + timedelta(minutes=float(when.replace(",", ".")))]
    day, _, clock = when.replace("T", " ").rpartition(" ")
    hour, minute = map(int, clock.split(":"))
    if day:
        first = datetime.fromisoformat(day).replace(hour=hour, minute=minute)
        if first <= now:
            raise ValueError(when)
        return [first]
    first = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if first <= now:
        first += timedelta(days=1)
    return [first + timedelta(days=n) for n in range(DAYS if how == "daily" else 1)]


def _day(at: datetime, now: datetime) -> str:
    ahead = (at.date() - now.date()).days
    return {0: "bugün", 1: "yarın"}.get(ahead, at.strftime("%d.%m.%Y"))


def run(asked: re.Match, now: datetime | None = None) -> str:
    """Does what the line says; what to tell the user. OSError: Windows refused; ValueError: no such time."""
    now, how = now or datetime.now(), (asked[1] or asked[2]).lower()
    if how == "off":
        return "Bütün alarm ve hatırlatmalar silindi." if int(_ask(DROP) or 0) else "Kurulu bir alarm yoktu."
    if how == "list":
        lines = [line.partition(" ") for line in _ask(TOLD).splitlines() if line.strip()]
        return "\n".join(f"{_day(at := datetime.fromisoformat(w), now)} {at:%H:%M} {text}" for w, _, text in lines[:20]) \
            or "Kurulu alarm yok."
    times, text = due(how, asked[3], now), (asked[4] or "").strip() or "Alarm"
    _ask(ADD % (base64.b64encode(_toast(text).encode()).decode(), " ".join(t.isoformat(timespec="seconds") for t in times)))
    at = times[0]
    return (f"{at:%H:%M} için her gün ({DAYS} gün)" if how == "daily" else f"{_day(at, now)} {at:%H:%M}") + f": {text}"
