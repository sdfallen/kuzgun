"""Short everyday requests done at once, with no screenshot and no model.

    sesi aç / kıs / kapat, sesi yüzde 40 yap       müziği durdur / devam ettir, sonraki şarkı
    Not Defteri'ni aç, Chrome'u kapat              yeni sekme aç, sekmeyi kapat, geri dön, sayfayı yenile
    masaüstünü göster, pencereyi küçült / büyüt    ekran görüntüsü al, saat kaç, şarj ne kadar
    parlaklığı artır / yüzde 40 yap                karanlık moda geç, ekranı kilitle

setting() is also what the model uses when it is said in any other way.

Only a whole phrase counts, and an app only by its exact Start-menu name or
alias: "Not Defteri'ni aç ve merhaba yaz" or an unknown name goes to the
model. match() only decides (tested without touching the computer); the
action it returns does the work and gives the line to show, or None when it
could not, and then the model takes the request.
"""
import ctypes
import re
import threading
import time
from ctypes import wintypes
from uuid import UUID

import winapps
from freefall._win32 import OUR_TAG

user32 = winapps.user32
VOLUME_STEP = 0.10
VK_NEXT, VK_PREVIOUS, VK_WIN, VK_PRINT = 0xB0, 0xB1, 0x5B, 0x2C
WM_CLOSE, WM_APPCOMMAND, APP_PLAY, APP_PAUSE = 0x10, 0x319, 46, 47
SW_MAXIMIZE, SW_MINIMIZE = 3, 6

# "açar mısın" -> "ac": folded text, so ı/i, ü/u, ş/s and ç/c are one letter.
# Words around a request that change nothing in it. The street's are among them: "aga sesi kis lan" is done as fast as "sesi kis".
_CALLED = "aga|agam|abi|abicim|kanka|kankam|kanki|knk|moruk|reis|hocam|kral|birader|dostum|bro|canim|lan|ulan|olm|ya|yaa|be|amk|aq|mk"
POLITE = re.compile(rf"^(?:(?:kuzgun|freefall|lutfen|hadi|simdi|hele|bi|bir zahmet|{_CALLED}) )+|"
                    rf"(?: (?:lutfen|hemen|simdi|hele|bakalim|acaba|bi zahmet|bir zahmet|{_CALLED}))+$")
ASK = (("acar misin", "ac"), ("kapatir misin", "kapat"), ("kisar misin", "kis"), ("yukseltir misin", "yukselt"),
       ("durdurur musun", "durdur"), ("gosterir misin", "goster"), ("yeniler misin", "yenile"),
       ("alir misin", "al"), ("yapar misin", "yap"),
       ("acsana", "ac"), ("aciver", "ac"), ("kapatsana", "kapat"), ("kapativer", "kapat"), ("kapa", "kapat"), ("kapasana", "kapat"),
       ("kissana", "kis"), ("kisiver", "kis"), ("yukseltsene", "yukselt"), ("durdursana", "durdur"), ("gostersene", "goster"),
       ("yenilesene", "yenile"), ("alsana", "al"), ("yapsana", "yap"), ("gecsene", "gec"), ("gectir", "gec"))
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


def brightness(change=None) -> int | None:
    """The built-in display's, in percent, after `change`; None when it has no such control."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateFileW.restype = wintypes.HANDLE
    lcd = kernel.CreateFileW(r"\\.\LCD", 0xC0000000, 3, None, 3, 0, None)
    if lcd == wintypes.HANDLE(-1).value:
        return None
    state, size = (ctypes.c_ubyte * 3)(), wintypes.DWORD()

    def ask(code, data=None):
        return kernel.DeviceIoControl(wintypes.HANDLE(lcd), code, data, 3 if data else 0, state, 0 if data else 3,
                                      ctypes.byref(size), None)
    try:
        if not ask(0x230498):  # IOCTL_VIDEO_QUERY_DISPLAY_BRIGHTNESS: source of power, level on it, on the battery
            return None
        now = state[2 if state[0] == 2 else 1]
        if change is None:
            return now
        new = max(5, min(100, round(change(now))))  # at 0 some displays go black
        return new if ask(0x23049C, (ctypes.c_ubyte * 3)(3, new, new)) else None
    finally:
        kernel.CloseHandle(wintypes.HANDLE(lcd))


def theme(dark: bool) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(not dark))
    # Every window is told in its turn, a busy one keeps the others waiting: not on the user's time.
    threading.Thread(target=user32.SendMessageTimeoutW, daemon=True, args=(
        wintypes.HWND(0xFFFF), 0x1A, wintypes.WPARAM(0), ctypes.c_wchar_p("ImmersiveColorSet"), 2, 1000, None)).start()


RADIO = """$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
 $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Wait-Op($op,$type){$t=$as.MakeGenericMethod($type).Invoke($null,@($op)); [void]$t.Wait(8000); $t.Result}
[void][Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
[void](Wait-Op ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]))
$all=Wait-Op ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r=@($all|?{$_.Kind -eq 'KIND'}); if(!$r){'none'}else{$r|%{Wait-Op ($_.SetStateAsync('STATE')) ([Windows.Devices.Radios.RadioAccessStatus])}}"""


# Windows has no call for it: the button of its Settings page is pressed, and the page closed again.
NIGHT = """Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[System.Windows.Automation.AutomationElement];$P=[System.Windows.Automation.PropertyCondition]
function Get-Button($n){$A::RootElement.FindFirst('Children',(New-Object $P($A::NameProperty,$w))).FindFirst('Descendants',
 (New-Object $P($A::AutomationIdProperty,"SystemSettings_Display_BlueLight_ManualToggle${n}_Button")))}
$w=@('Ayarlar','Settings')|?{(Get-UICulture).TwoLetterISOLanguageName -eq 'tr' -xor $_ -eq 'Settings'}|select -First 1
$open=$A::RootElement.FindFirst('Children',(New-Object $P($A::NameProperty,$w)))
Start-Process ms-settings:nightlight;$end=(Get-Date).AddSeconds(8);$did=$false
while((Get-Date) -lt $end){try{if(Get-Button 'OTHER'){'Allowed';break}
 if(!$did -and ($b=Get-Button 'STATE')){$b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke();$did=$true}}catch{}
 Start-Sleep -Milliseconds 60}
if(!$open){$A::RootElement.FindFirst('Children',(New-Object $P($A::NameProperty,$w))).GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()}"""


def radio(kind: str, on: bool) -> bool:
    """Bluetooth or WiFi, as the switches in the taskbar do it."""
    return _allowed(RADIO.replace("KIND", kind).replace("STATE", "On" if on else "Off"))


def night(on: bool) -> bool:
    return _allowed(NIGHT.replace("STATE", "On" if on else "Off").replace("OTHER", "Off" if on else "On"))


def _allowed(script: str) -> bool:
    import subprocess
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=20)
    return "Allowed" in done.stdout


def battery(press=None) -> str:
    state = (ctypes.c_ubyte * 12)()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(state))
    if state[1] & 128 or state[2] > 100:
        return "Bu bilgisayarda pil yok."
    left = int.from_bytes(bytes(state[4:8]), "little")
    more = ", şarj oluyor" if state[0] == 1 else f", yaklaşık {left // 3600} saat {left % 3600 // 60} dakika yeter" if left < 1 << 31 else ""
    return f"Pil yüzde {state[2]}{more}."


SETTING = re.compile(r"set (volume|brightness) ([+-]?)(\d{1,3})%?|set (mute|bluetooth|wifi|night ?light) (on|off)|set theme (dark|light)|(lock) the screen|"
                     r"set (shutdown|restart|sleep)(?: (now|off|\d{1,4}))?", re.I)


def _power(how: str, when: str) -> str | None:
    """Off, again or asleep: now, in so many minutes, or not after all."""
    import subprocess

    def shutdown(*words):
        return subprocess.run(["shutdown", *words], capture_output=True, creationflags=0x08000000, stdin=subprocess.DEVNULL).returncode
    if when == "off":
        return "Zamanlanmış kapanma iptal edildi." if shutdown("/a") == 0 else "Zamanlanmış bir kapanma yoktu."
    if how == "sleep":
        return "Bilgisayar uyuyor." if ctypes.windll.powrprof.SetSuspendState(0, 0, 0) else None
    minutes = 0 if when == "now" else int(when)
    shutdown("/a")  # a new time takes the place of the old one
    if shutdown("/s" if how == "shutdown" else "/r", "/t", str(minutes * 60)):  # at 0 a program may still ask to save
        return None
    name = "kapanıyor" if how == "shutdown" else "yeniden başlıyor"
    if not minutes:
        return f"Bilgisayar {name}."
    return f"Bilgisayar {time.strftime('%H:%M', time.localtime(time.time() + minutes * 60))} saatinde {name}; o zamana kadar dosyalarını kaydet."


def setting(asked: re.Match) -> str | None:
    """Does what a SETTING line says; the line for the user, or None when this PC cannot."""
    what, sign, n, switch, on, look, _, power, when = (g and g.lower() for g in asked.groups())
    if power:
        return _power(power, when or "now")
    if what:
        step = int(n) * (-1 if sign == "-" else 1)
        if what == "volume":
            return _volume((lambda v: v + step / 100) if sign else (lambda v: step / 100))(None)
        now = brightness((lambda b: b + step) if sign else (lambda b: step))
        return None if now is None else f"Parlaklık yüzde {now}."
    if switch == "mute":
        return _volume(None if on == "on" else lambda v: v)(None)
    if switch and switch.startswith("night"):
        return f"Gece ışığı {'açıldı' if on == 'on' else 'kapatıldı'}." if night(on == "on") else None
    if switch:
        name = {"bluetooth": "Bluetooth", "wifi": "WiFi"}[switch]
        return f"{name} {'açıldı' if on == 'on' else 'kapatıldı'}." if radio(name, on == "on") else None
    if look:
        theme(look == "dark")
        return "Karanlık mod açıldı." if look == "dark" else "Açık mod açıldı."
    return "Ekran kilitlendi." if user32.LockWorkStation() else None


def _set(line):
    return lambda press: setting(SETTING.fullmatch(line))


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
            user32.keybd_event(vk, 0, 1, OUR_TAG)
        for vk in reversed(vks):
            user32.keybd_event(vk, 0, 3, OUR_TAG)
        return say
    return run


def _chord(keys, say, browser=False):
    def run(press):
        if browser and winapps._exe(winapps._pid(winapps.foreground())) not in winapps.BROWSERS:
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


def _side_by_side(press):
    import winapps
    return f"{len(placed)} pencere yan yana." if (placed := winapps.arrange([])) else None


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
    **dict.fromkeys(("pencereleri yan yana diz", "pencereleri yan yana koy", "ekrandaki pencereleri yan yana diz", "pencereleri diz",
                     "acik pencereleri yan yana diz"), _side_by_side),
    **dict.fromkeys(("ekran goruntusu al",), _keys("Resimler klasörüne kaydedildi.", VK_WIN, VK_PRINT)),
    **dict.fromkeys(("pencereyi kucult", "bu pencereyi kucult"), _window(SW_MINIMIZE, "Küçültüldü.")),
    **dict.fromkeys(("pencereyi buyut", "bu pencereyi buyut", "tam ekran yap"), _window(SW_MAXIMIZE, "Büyütüldü.")),
    "saat kac": _clock,
    **dict.fromkeys(("parlakligi ac", "parlakligi artir", "parlakligi arttir", "parlakligi yukselt", "ekran parlakligini artir",
                     "ekran parlakligini arttir"), _set("set brightness +15")),
    **dict.fromkeys(("parlakligi kis", "parlakligi azalt", "parlakligi dusur", "ekran parlakligini azalt",
                     "ekran parlakligini dusur"), _set("set brightness -15")),
    **dict.fromkeys(("karanlik moda gec", "koyu moda gec", "karanlik modu ac", "koyu temaya gec", "gece moduna gec"),
                    _set("set theme dark")),
    **dict.fromkeys(("acik moda gec", "karanlik modu kapat", "acik temaya gec", "koyu modu kapat"), _set("set theme light")),
    **dict.fromkeys(("ekrani kilitle", "bilgisayari kilitle"), _set("lock the screen")),
    **dict.fromkeys(("sarj ne kadar", "sarjim ne kadar", "sarj yuzde kac", "sarjim yuzde kac", "pil yuzde kac", "pil ne kadar",
                     "sarj kac", "sarjim kac"), battery),
}
LEVEL = re.compile(r"^sesi (?:yuzde |% ?)?(.+?)(?: ?(?:e|a|ye|ya))? (?:yap|getir|ayarla)$")
BRIGHT = re.compile(r"^(?:ekran )?parlakli[gk]i(?:ni)? (?:yuzde )?(.+?)(?: ?(?:e|a|ye|ya))? (?:yap|getir|ayarla)$")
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
    if (short := re.sub(r"\b(?:bi|su|bir) (?!$)", "", text)) in PHRASES or short.rpartition(" ")[2] in dict(ASK):
        text = short  # "su sesi bi kis"
    for ask, plain in ASK:
        if text.endswith(" " + ask):
            text = text[:-len(ask)] + plain
    if text in PHRASES:
        return PHRASES[text]
    if m := LEVEL.match(text):
        n = number(m.group(1))
        return None if n is None else _volume(lambda v: n / 100)
    if m := BRIGHT.match(text):
        return None if (n := number(m.group(1))) is None else _set(f"set brightness {n}")
    if m := APP.match(text):
        name = app_name(m.group(1), winapps.start_apps() if apps is None else apps)
        if name:
            if m.group(2) == "ac":
                return _open(name)
            return None if name in winapps.FOLDERS else _close(name)
    return None
