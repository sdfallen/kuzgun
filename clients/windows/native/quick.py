"""Short everyday requests done at once, with no screenshot and no model.

    sesi aç / kıs / kapat, sesi yüzde 40 yap       müziği durdur / devam ettir, sonraki şarkı
    Not Defteri'ni aç, Chrome'u kapat              yeni sekme aç, sekmeyi kapat, geri dön, sayfayı yenile
    masaüstünü göster, pencereyi küçült / büyüt    ekran görüntüsü al, saat kaç

Only a whole phrase counts, and an app only by its exact Start-menu name or
alias: "Not Defteri'ni aç ve merhaba yaz" or an unknown name goes to the
model. match() only decides (tested without touching the computer); the
action it returns does the work and gives the line to show, or None when it
could not, and then the model takes the request.
"""
import ctypes
import re
import time
from ctypes import wintypes
from uuid import UUID

import winapps

user32 = winapps.user32
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
VOLUME_STEP = 0.10
VK_NEXT, VK_PREVIOUS, VK_WIN, VK_PRINT = 0xB0, 0xB1, 0x5B, 0x2C
WM_CLOSE, WM_APPCOMMAND, APP_PLAY, APP_PAUSE = 0x10, 0x319, 46, 47
SW_MAXIMIZE, SW_MINIMIZE = 3, 6

# "açar mısın" -> "ac": folded text, so ı/i, ü/u, ş/s and ç/c are one letter.
POLITE = re.compile(r"^(?:(?:freefall|lutfen|hadi|simdi) )+|(?: (?:lutfen|hemen|simdi))+$")
ASK = (("acar misin", "ac"), ("kapatir misin", "kapat"), ("kisar misin", "kis"), ("yukseltir misin", "yukselt"),
       ("durdurur musun", "durdur"), ("gosterir misin", "goster"), ("yeniler misin", "yenile"),
       ("alir misin", "al"), ("yapar misin", "yap"))
UNITS = dict(sifir=0, bir=1, iki=2, uc=3, dort=4, bes=5, alti=6, yedi=7, sekiz=8, dokuz=9)
TENS = dict(on=10, yirmi=20, otuz=30, kirk=40, elli=50, altmis=60, yetmis=70, seksen=80, doksan=90, yuz=100)


def number(words: str) -> int | None:
    """"40" or "kirk bes" as 0-100."""
    if words.isdigit():
        return int(words) if int(words) <= 100 else None
    parts = words.split()
    if len(parts) == 1 and parts[0] in UNITS | TENS:
        return (UNITS | TENS)[parts[0]]
    if len(parts) == 2 and parts[0] in TENS and parts[0] != "yuz" and UNITS.get(parts[1]):
        return TENS[parts[0]] + UNITS[parts[1]]
    return None


# -------------------------------------------------------------- what to do
class _Volume:
    """The default speaker (IAudioEndpointVolume), by COM vtable slot."""

    def __enter__(self):
        ole = self.ole = ctypes.OleDLL("ole32")
        try:
            ole.CoInitialize(None)
            self.inited = True
        except OSError:  # this thread already uses COM another way
            self.inited = False
        self.held = []
        guid = lambda s: ctypes.create_string_buffer(UUID(s).bytes_le, 16)  # noqa: E731
        found = ctypes.c_void_p()
        ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                             guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(found))
        self.held.append(found)
        device = ctypes.c_void_p()
        self.call(found, 4, 0, 1, ctypes.byref(device))  # GetDefaultAudioEndpoint(render, multimedia)
        self.held.append(device)
        self.end = ctypes.c_void_p()
        self.call(device, 3, guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 23, None, ctypes.byref(self.end))
        self.held.append(self.end)
        return self

    def __exit__(self, *exc):
        for p in reversed(self.held):
            if p:
                self.call(p, 2)
        if self.inited:
            self.ole.CoUninitialize()

    @staticmethod
    def call(obj, slot, *args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        kinds = [ctypes.c_float if isinstance(a, ctypes.c_float) else ctypes.c_int if isinstance(a, int)
                 else ctypes.c_void_p for a in args]
        # Release returns a count, everything else an HRESULT that raises OSError.
        result = ctypes.c_ulong if slot == 2 else ctypes.HRESULT
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *kinds)(table[slot])(
            obj, *[ctypes.cast(a, ctypes.c_void_p) if isinstance(a, ctypes.Array) else a for a in args])

    def get(self) -> float:
        level = ctypes.c_float()
        self.call(self.end, 9, ctypes.byref(level))
        return level.value

    def set(self, level: float):
        self.call(self.end, 7, ctypes.c_float(min(1.0, max(0.0, level))), None)

    def mute(self, on: bool):
        self.call(self.end, 14, int(on), None)


def _volume(change):
    def run(press):
        with _Volume() as v:
            if change is None:
                v.mute(True)
                return "Ses kapatıldı."
            v.mute(False)
            v.set(change(v.get()))
            return f"Ses yüzde {round(v.get() * 100)}."
    return run


def _media(command, say):
    def run(press):
        # Play and pause as separate commands: the media key only toggles.
        # The taskbar passes them to whichever app is playing.
        tray = user32.FindWindowW("Shell_TrayWnd", None)
        if not tray:
            return None
        user32.PostMessageW(wintypes.HWND(tray), WM_APPCOMMAND, wintypes.WPARAM(tray),
                            wintypes.LPARAM(command << 16))
        return say
    return run


def _keys(say, *vks):
    """Keys the engine's own table does not name (1: extended key, 2: up)."""
    def run(press):
        for vk in vks:
            user32.keybd_event(vk, 0, 1, 0)
        for vk in reversed(vks):
            user32.keybd_event(vk, 0, 3, 0)
        return say
    return run


def _chord(keys, say, browser=False):
    def run(press):
        if browser and winapps._exe(winapps._pid(winapps.foreground())) not in BROWSERS:
            return None
        return say if press(keys) else None
    return run


def _window(how, say):
    def run(press):
        if winapps.front_is_shell():
            return None
        user32.ShowWindow(wintypes.HWND(winapps.foreground()), how)
        return say
    return run


def _open(name):
    def run(press):
        try:
            winapps.open_target(name)
        except (winapps.OpenError, OSError):
            return None
        return "Açıldı."
    return run


def _close(name):
    def run(press):
        app, _, hint = winapps._app(name)
        hit = winapps.find_window(app, hint)
        if not hit:
            return None
        hwnd = hit[0]
        user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, wintypes.WPARAM(0), wintypes.LPARAM(0))
        end = time.monotonic() + 3
        while time.monotonic() < end:
            if hwnd not in {w[0] for w in winapps.windows()}:
                return "Kapatıldı."
            if not user32.IsWindowEnabled(wintypes.HWND(hwnd)):  # it asks something first (save changes?)
                popup = int(user32.GetLastActivePopup(wintypes.HWND(hwnd)) or 0)
                if popup and popup != hwnd:
                    winapps.bring_front(popup)
                return "Kapanmadan önce soruyor: seçimini yap."
            time.sleep(.05)
        return None
    return run


def _clock(press):
    return time.strftime("Saat %H.%M.")


PHRASES = {
    **dict.fromkeys(("sesi ac", "sesi yukselt", "sesi artir", "sesi arttir", "sesi biraz ac", "ses ac"),
                    _volume(lambda v: v + VOLUME_STEP)),
    **dict.fromkeys(("sesi kis", "sesi azalt", "sesi dusur", "sesi biraz kis", "ses kis"),
                    _volume(lambda v: v - VOLUME_STEP)),
    **dict.fromkeys(("sesi kapat", "sessize al", "sesi sustur"), _volume(None)),
    **dict.fromkeys(("muzigi durdur", "sarkiyi durdur", "muzigi duraklat", "videoyu durdur", "videoyu duraklat"),
                    _media(APP_PAUSE, "Durduruldu.")),
    **dict.fromkeys(("muzigi devam ettir", "muzige devam et", "sarkiyi devam ettir", "videoyu devam ettir",
                     "videoya devam et"), _media(APP_PLAY, "Devam ediyor.")),
    **dict.fromkeys(("sonraki sarki", "sonraki sarkiya gec", "sarkiyi gec", "sarkiyi degistir"),
                    _keys("Sonraki şarkı.", VK_NEXT)),
    **dict.fromkeys(("onceki sarki", "onceki sarkiya gec", "onceki sarkiya don"), _keys("Önceki şarkı.", VK_PREVIOUS)),
    **dict.fromkeys(("yeni sekme", "yeni sekme ac"), _chord("ctrl+t", "Yeni sekme açıldı.", browser=True)),
    **dict.fromkeys(("sekmeyi kapat", "bu sekmeyi kapat"), _chord("ctrl+w", "Sekme kapatıldı.", browser=True)),
    "kapatilan sekmeyi ac": _chord("ctrl+shift+t", "Sekme geri açıldı.", browser=True),
    **dict.fromkeys(("geri don", "geri git", "onceki sayfaya don"), _chord("alt+left", "Geri dönüldü.", browser=True)),
    **dict.fromkeys(("ileri git",), _chord("alt+right", "İleri gidildi.", browser=True)),
    **dict.fromkeys(("sayfayi yenile", "yenile"), _chord("ctrl+r", "Yenilendi.", browser=True)),
    **dict.fromkeys(("masaustunu goster", "masaustune don"), _chord("win+d", "Masaüstü.")),
    **dict.fromkeys(("ekran goruntusu al",), _keys("Resimler klasörüne kaydedildi.", VK_WIN, VK_PRINT)),
    **dict.fromkeys(("pencereyi kucult", "bu pencereyi kucult"), _window(SW_MINIMIZE, "Küçültüldü.")),
    **dict.fromkeys(("pencereyi buyut", "bu pencereyi buyut", "tam ekran yap"), _window(SW_MAXIMIZE, "Büyütüldü.")),
    "saat kac": _clock,
}
LEVEL = re.compile(r"^sesi (?:yuzde |% ?)?(.+?)(?: ?(?:e|a|ye|ya))? (?:yap|getir|ayarla)$")
APP = re.compile(r"^(.+) (ac|kapat)$")


def app_name(words: str, apps) -> str | None:
    """The app or folder named exactly, with or without its case ending
    ("not defterini", "chrome u"); None when no name fits."""
    names = {winapps.fold(n) for n, _ in apps} | set(winapps.ALIASES) | (set(winapps.FOLDERS) - {"music", "muzik"})
    words = re.sub(r" uygulamasi(?:ni)?$", "", words)
    for form in (words, re.sub(r" ?[yn][iu]$", "", words), re.sub(r" ?[iu]$", "", words)):
        if form in names:
            return form
    return None


def match(task: str, apps=None):
    """The action for a request that is one whole known phrase, else None."""
    text = winapps.fold(task.replace("%", " yuzde "))
    text = POLITE.sub("", text)
    for ask, plain in ASK:
        if text.endswith(" " + ask):
            text = text[:-len(ask)] + plain
    if text in PHRASES:
        return PHRASES[text]
    if m := LEVEL.match(text):
        n = number(m.group(1))
        return None if n is None else _volume(lambda v: n / 100)
    if m := APP.match(text):
        name = app_name(m.group(1), winapps.start_apps() if apps is None else apps)
        if name:
            if m.group(2) == "ac":
                return _open(name)
            return None if name in winapps.FOLDERS else _close(name)
    return None
