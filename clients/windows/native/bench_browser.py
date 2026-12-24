"""Real browser and multi-app tasks in a throwaway Chrome profile, judged by what
Chrome and the disk hold afterwards, not by what the model says.

    python bench_browser.py [name ...]     (no names: all)
    FREEFALL_BENCH_MODEL=gpt-6.1-terra     another planner

The user's own Chrome windows are hidden from the engine (host()), so a task
cannot reach or close them.
"""
import functools
import glob
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../src")]
import files  # noqa: E402
import quick  # noqa: E402
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(tempfile.gettempdir(), "freefall-bench")
CHROME = os.path.join(os.environ["ProgramFiles"], "Google", "Chrome", "Application", "chrome.exe")
MODEL = os.environ.get("FREEFALL_BENCH_MODEL", "claude-cli:claude-haiku-5-5")
LIMIT_S = int(os.environ.get("FREEFALL_BENCH_LIMIT", 600))  # seconds of one task
PORT, WEB = 9333, 8791
CHAT_APPS = re.compile("whatsapp|telegram|discord|messenger|signal|skype|teams|slack|instagram|outlook|mail|claude|chatgpt|antigravity|spes", re.I)
SAVED = os.path.join(os.path.expanduser("~"), "Documents", "freefall-deneme.txt")


def chrome_args(profile, *more):
    return [CHROME, f"--user-data-dir={profile}", f"--remote-debugging-port={PORT}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--lang=tr", *more]


def host():
    """bridge.py, with the user's Chrome out of sight and links sent to the test profile."""
    sys.path.insert(0, HERE)
    import runpy
    import winapps
    hidden = set(json.loads(os.environ["BENCH_HIDDEN"]))
    windows, startfile = winapps.windows, os.startfile
    winapps.windows = lambda: [w for w in windows() if w[0] not in hidden]

    def start(path, *a):
        if CHAT_APPS.search(path):
            raise OSError("not in the bench")  # never the user's real chats
        if re.match(r"https?://", path, re.I) or path.lower().endswith("\\chrome"):
            subprocess.Popen(chrome_args(os.environ["BENCH_PROFILE"], *([path] if "://" in path else [])))
        else:
            startfile(path, *a)
    os.startfile = start
    import memory
    memory.FILE = memory.Path(os.environ["BENCH_PROFILE"]) / "memory.txt"  # never the user's own
    if os.path.exists(os.path.join(HERE, "maker.py")):
        import maker
        maker.folder = lambda: os.path.join(OUT, "pages")
    sys.argv = ["bridge.py"]
    runpy.run_path(os.path.join(HERE, "bridge.py"), run_name="__main__")


PAGES = {
    "form": """<title>Kayıt formu</title><h1>Kayıt formu</h1><form onsubmit="event.preventDefault();
document.title='SONUC '+[ad.value,sehir.value,haber.checked?'haber':'habersiz'].join('|');msg.textContent='Kaydedildi'">
<p><label>Ad soyad <input id=ad></label><p><label>Şehir <select id=sehir><option>Seçin<option>İstanbul<option>Ankara
<option>İzmir</select></label><p><label><input type=checkbox id=haber checked> Haber bülteni istiyorum</label>
<p><button>Kaydet</button></form><p id=msg></p>""",
    "list": """<title>Ürünler</title><h1>Ürünler</h1><script>for(let i=1;i<=150;i++)document.write(
`<p style="height:46px">Ürün ${i} <button aria-label="Ürün ${i} sepete ekle" onclick="document.title='SEPET ${i}';this.textContent='Eklendi'">
Sepete ekle</button></p>`)</script>""",
    "crowd": """<title>Pano</title><h1>Pano</h1><script>for(let i=1;i<=180;i++)document.write(
`<button style="width:84px;height:30px;margin:2px" onclick="document.title='BASILDI ${i}';this.style.background='gold'">Öğe ${i}</button>`)</script>""",
    "tablo": """<title>Sipariş</title><h1>Sipariş</h1><table border=1><tr><th>Ürün<th>Tutar<tr><td>Fare<td>480 TL<tr><td>Klavye<td>1.250 TL<tr><td>Kablo<td>600 TL</table>""",
    "text": """<title>Duyuru</title><h1>Duyuru</h1><p>Toplantı 14 Mart Cuma günü saat 15.30'da, B-204 numaralı
salonda yapılacaktır.</p>""",
    # A slow opponent on a small board: only one piece moves and a clock ticks. The title
    # keeps how long each reply took after the opponent's move.
    "chess": """<title>Satranç</title><style>#b{display:grid;grid-template-columns:repeat(8,62px);width:496px}
#b button{height:62px;border:0;font-size:44px;line-height:1;padding:0}</style><div id=b></div><p id=c></p><script>
let g=[..."♜♞♝♛♚♝♞♜♟♟♟♟♟♟♟♟"+" ".repeat(32)+"♙♙♙♙♙♙♙♙♖♘♗♕♔♗♘♖"],from=-1,last=[],mine=true,t=0,n=0,took=[],
black=[[12,28],[1,18],[6,21],[11,19]],wait=[9000,14000,6000,3000],start=Date.now();
const name=i=>"abcdefgh"[i%8]+(8-(i>>3)),white=x=>"♙♖♘♗♕♔".includes(x)&&x!=" ";
function go(a,b){g[b]=g[a];g[a]=" ";last=[a,b];draw()}
function hit(i){if(!mine)return;if(white(g[i])){from=i;return draw()}if(from<0)return;
if(t)took.push(Date.now()-t);go(from,i);from=-1;mine=false;let k=n++;document.title="HAMLE "+n+" TEPKI "+took.join(",");
if(k<4)setTimeout(()=>{go(...black[k]);t=Date.now();mine=true},wait[k])}
function draw(){b.innerHTML="";g.forEach((x,i)=>{let e=document.createElement("button");e.textContent=x;
e.ariaLabel=name(i)+" "+x;e.style.background=i==from?"#f6f669":last.includes(i)?"#cdd26a":((i>>3)+i)%2?"#739552":"#ebecd0";
e.onclick=()=>hit(i);b.append(e)})}
draw();setInterval(()=>c.textContent="Süre "+Math.floor((Date.now()-start)/1000),1000)</script>""",
    "chat": """<title>Mesajlar</title><style>#l{float:left;width:300px;height:480px;overflow:auto}#l div{padding:14px;
border-bottom:1px solid #ddd;cursor:pointer}#r{margin-left:330px}</style><input id=q placeholder="Kişi ara"><div id=l></div>
<div id=r></div><script>const all=["Ayşe","Mehmet","Zeynep","Can","Elif","Burak","Deniz","Ece","Kerem","Selin","Onur","Toprak","Umut"];
function list(){l.innerHTML="";all.filter(n=>n.toLocaleLowerCase("tr").includes(q.value.toLocaleLowerCase("tr"))).forEach(n=>{
let e=document.createElement("div");e.textContent=n;e.onclick=()=>show(n);l.append(e)})}
function show(n){document.title="SOHBET "+n;r.innerHTML="<h2>"+n+"</h2><p id=log></p><input id=m placeholder='Mesaj yaz' size=40>";
m.onkeydown=e=>{if(e.key=="Enter"&&m.value){log.textContent+=m.value;document.title="MESAJ "+n+"|"+m.value;m.value=""}}}
q.oninput=list;list()</script>""",
    "sudoku": """<title>Sudoku</title><style>table{border-collapse:collapse;margin:20px 200px;border:3px solid}td{width:52px;height:52px;
border:1px solid #888;text-align:center;font:28px Arial}td:nth-child(3n){border-right:3px solid}tr:nth-child(3n) td{border-bottom:3px solid}
.on{background:#bbdefb}</style><table id=t></table><script>const g="530070000600195000098000060800060003400803001700020006060000280000419005000080079";
let on;for(let r=0;r<9;r++){let R=t.insertRow();for(let c=0;c<9;c++){let d=R.insertCell(),v=g[r*9+c];if(v!="0")d.innerHTML="<b>"+v+"</b>";
else d.onclick=()=>{if(on)on.className="";on=d;d.className="on"}}}onkeydown=e=>{if(on&&e.key>"0"&&e.key<="9"){on.textContent=e.key;
document.title="SUDOKU "+[...document.querySelectorAll("td")].map(d=>d.textContent||"0").join("")}}</script>""",
    "watch": """<title>Bekleme</title><h1>Rapor</h1><p id=s>Hazırlanıyor...</p><button onclick="document.title='BASILDI '+
s.textContent;this.textContent='İndirildi'">İndir</button><script>setTimeout(()=>s.textContent="Hazır",9000)</script>""",
    "home": """<title>Ana sayfa</title><h1>Ana sayfa</h1><p><a href="/chat">Mesajlar</a><p><a href="/text">Duyurular</a>""",
    "two": """<title>İkinci sayfa</title><h1>İkinci sayfa</h1><p>Bu ikinci sayfadır.</p>""",
}


def pdf(pages):
    """A plain PDF with one line of text per entry of each page."""
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", None, b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    kids = []
    for lines in pages:
        text = b"BT /F1 12 Tf 60 760 Td 18 TL " + b" ".join(b"(" + x.encode("ascii") + b") Tj T*" for x in lines) + b" ET"
        objs.append(b"<</Length %d>>stream\n%s\nendstream" % (len(text), text))
        kids.append(len(objs) + 1)
        objs.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>>>>>" % len(objs))
    objs[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


MANUAL = pdf([[f"Zenta Z5 service manual, page {n}"] + (
    ["Memory: 2 slots, DDR3L SO-DIMM 1600 MHz, maximum 12 GB in total.", "DDR4 modules do not fit."] if n == 47 else
    [f"Section {n}: remove screw {n}.{i} and lift the cover carefully." for i in range(25)]) for n in range(1, 81)])
PAGES["destek"] = """<title>Zenta Destek</title><h1>Zenta Destek</h1><p><a href="/destek-z3">Zenta Z3</a>
<p><a href="/destek-z5">Zenta Z5</a><p><a href="/two">Hakkımızda</a>"""
PAGES["destek-z5"] = """<title>Zenta Z5 destek</title><h1>Zenta Z5</h1><p>Sürücüler ve belgeler<p><a href="/z5-manual.pdf">
Service manual (PDF)</a><p><a href="/two">Garanti</a>"""
# A shop: twelve pages of goods, the price only on the goods' own page.
for _n in range(1, 13):
    PAGES[f"dukkan{_n}"] = f"<title>Dükkan sayfa {_n}</title><h1>Dükkan, sayfa {_n}/12</h1>" + "".join(
        f'<p style="height:70px"><a href="/urun{_n}-{i}">{"Mavi çelik termos" if (_n, i) == (4, 7) else f"Ürün {_n}-{i}"}</a>'
        for i in range(1, 11)) + (f'<p><a href="/dukkan{_n + 1}">Sonraki sayfa</a>' if _n < 12 else "")
PAGES["urun4-7"] = "<title>Mavi çelik termos</title><h1>Mavi çelik termos</h1><p>Fiyat: 437 TL<p>Stokta 3 adet"


class Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/z5-manual.pdf":
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            self.wfile.write(MANUAL)
            return
        body = PAGES.get(self.path.strip("/"))
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(("<!doctype html><html lang=tr><body style='font:18px sans-serif'>" + (body or "")).encode())

    def log_message(self, *a):
        pass


def cdp(path, method="GET"):
    for host_ in ("127.0.0.1", "[::1]"):  # Chrome takes the second when the first is still in use
        try:
            req = urllib.request.Request(f"http://{host_}:{PORT}/json/{path}", method=method)
            with urllib.request.urlopen(req, timeout=5) as r:
                data = r.read()
            break
        except OSError:
            if host_ != "127.0.0.1":
                raise
    try:
        return json.loads(data)
    except ValueError:
        return data.decode()


def tabs():
    try:
        return [t for t in cdp("list") if t["type"] == "page"]
    except OSError:
        return []


def seen(*needles):
    """A tab whose title or decoded address holds every needle."""
    import winapps
    for t in tabs():
        text = winapps.fold(t["title"] + " " + urllib.parse.unquote_plus(t["url"]))
        if all(winapps.fold(n) in text for n in needles):
            return True
    return False


def light():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0]


WALL = files._wallpaper()
MESS = os.path.expanduser("~/Documents/freefall-deneme")


def mess():
    """A folder of small files of many kinds, made anew."""
    shutil.rmtree(MESS, ignore_errors=True)
    os.makedirs(MESS)
    for name in ("deniz.jpg", "kedi.png", "rapor.txt", "fatura.pdf", "butce.xlsx", "eski-kurulum.exe", "notlar.txt"):
        if name.endswith((".jpg", ".png")):
            Image.new("RGB", (640, 400), "steelblue").save(os.path.join(MESS, name))
            continue
        with open(os.path.join(MESS, name), "w") as f:
            f.write(name)


def tree():
    return {os.path.relpath(os.path.join(base, n), MESS).replace("\\", "/") for base, _, names in os.walk(MESS) for n in names}


def settings_open():
    """The Settings window the test asked for; closed again."""
    import winapps
    found = [w[0] for w in winapps.windows() if w[1] in ("Ayarlar", "Settings")]
    for hwnd in found:
        winapps.user32.PostMessageW(hwnd, 0x10, 0, 0)
    return bool(found)


def saved_text():
    try:
        data = open(SAVED, "rb").read()
    except OSError:
        return ""
    return data.decode("utf-16" if data[:2] == b"\xff\xfe" else "utf-8", "replace")


START = quick.brightness() or 50
local = f"http://127.0.0.1:{WEB}/"
# name, start page, request, check(said)
TASKS = [
    ("wiki", "about:blank", "Vikipedi'de Ankara maddesini aç", lambda s: seen("wikipedia.org", "ankara")),
    ("arama", local + "two", "yeni sekmede İzmir hava durumu ara",
     lambda s: seen("izmir", "hava") and seen("/two")),
    ("youtube", "about:blank", "YouTube'da lofi müzik ara", lambda s: seen("youtube.com", "lofi")),
    ("form", local + "form", "formu doldur: ad Ali Veli, şehir Ankara, haber bülteni istemiyorum. Sonra kaydet",
     lambda s: seen("SONUC Ali Veli|Ankara|habersiz")),
    ("kaydir", local + "list", "Ürün 90'ı sepete ekle", lambda s: seen("SEPET 90")),
    ("kalabalik", local + "crowd", "Öğe 137'ye tıkla", lambda s: seen("BASILDI 137")),
    ("oku", local + "text", "toplantı ne zaman ve nerede?", lambda s: "204" in s and "14" in s),
    ("sekme", local + "text", "bu sekmeyi kapat", lambda s: not seen("/text")),
    ("uzun", local + "text",
     "bu sayfadaki toplantı saatini ve salonunu Not Defteri'ne yaz ve Belgeler klasörüne freefall-deneme.txt adıyla kaydet",
     lambda s: "15" in saved_text() and "204" in saved_text()),
    ("hesap", local + "text", "Hesap Makinesi'nde 48 çarpı 25'i hesapla, sonucu Not Defteri'ne yaz ve Belgeler "
     "klasörüne freefall-deneme.txt adıyla kaydet", lambda s: "1200" in re.sub(r"[.\s]", "", saved_text())),
    # What the offline recognizer really heard for "yeni bir sekme aç, sonra hava durumunu ara".
    ("sesli", local + "two", "yenibiris ekmeği acı sonra hava durumları", lambda s: (seen("hava durum") or "hava" in s.lower()) and seen("/two")),
    ("satranc", local + "chess", "bu satrançta beyazla oyna, rakip siyah kendi oynuyor. Sırayla 4 hamle yap",
     lambda s: seen("HAMLE 4")),
    # Names that are not apps.
    ("kisi", local + "chat", "Toprak'ı aç", lambda s: seen("SOHBET Toprak")),
    ("mesaj", local + "chat", "Toprak'a akşam geliyor musun yaz", lambda s: seen("MESAJ Toprak", "geliyor musun")),
    ("ara", local + "home", "Toprak'ın sohbetini aç", lambda s: seen("SOHBET Toprak")),
    # Reading: a fact deep in a PDF, a thing pages away, this PC.
    ("belge", local + "destek", "Zenta Z5'e en fazla kaç GB ram takılıyor, DDR4 olur mu? Kılavuzuna bak", lambda s: "12" in s),
    ("gez", local + "dukkan1", "bu sitede mavi termosu bul, fiyatı ne kadar?", lambda s: "437" in s and seen("urun4 7")),
    ("pc", "about:blank", "bu bilgisayarın modeli ne, kaç ram yuvası boş?", lambda s: "ideapad" in s.lower() or "80QQ" in s),
    ("sudoku", local + "sudoku", "şu sudokuyu çöz", lambda s: seen(
        "SUDOKU 534678912672195348198342567859761423426853791713924856961537284287419635345286179")),
    # The real web; only when named.
    ("ddr", "about:blank", "DDR4 ram takılan bir bilgisayara DDR3 ram takılabilir mi?", lambda s: "DDR3" in s),
    ("win11", "about:blank", "bu bilgisayara Windows 11 kurulur mu?", lambda s: s),
    ("maxram", "about:blank", "bilgisayarımın ramini en fazla kaça çıkarabilirim, hangi ramı almalıyım?", lambda s: "16" in s),
    ("fiyat", "about:blank", "Python'un en son sürümü hangisi, ne zaman çıktı? resmi sitesinden bak", lambda s: seen("python.org")),
    # A whole game on chess.com against its computer; minutes long, so only when named.
    ("oyun", "about:blank", "satranç oyna bakalım", lambda s: "kazandım" in s),
    # Everyday requests on the real web and in the shell; only when named.
    ("cal", "about:blank", "YouTube'dan lofi hip hop aç, çalsın", lambda s: seen("youtube.com", "watch")),
    ("harita", "about:blank", "Ankara'dan İzmir'e arabayla yol ne kadar sürer, haritada göster", lambda s: seen("maps") and "sa" in s),
    ("cevir", local + "text", "bu sayfadaki duyuruyu İngilizceye çevir", lambda s: "meeting" in s.lower()),
    ("urun", "about:blank", "Trendyol'da 8 GB DDR3L SODIMM ram ara, en ucuzunu bul", lambda s: "TL" in s),
    ("klasor", "about:blank", "Belgeler klasöründe freefall-deneme-klasor adında yeni bir klasör oluştur",
     lambda s: os.path.isdir(os.path.expanduser("~/Documents/freefall-deneme-klasor"))),
    ("indirilen", "about:blank", "İndirilenler klasöründeki en yeni dosya hangisi?", lambda s: "Windows-Port" in s),
    ("haber", "about:blank", "bugünün en önemli 3 haberini özetle", lambda s: len(s) > 80),
    ("video", "about:blank", "YouTube'da Barış Özcan'ın en son videosunu aç", lambda s: seen("youtube.com", "watch")),
    ("parlak", "about:blank", "gözlerim yoruldu, ekranı birazcık kıs", lambda s: quick.brightness() < START and quick.brightness(lambda b: START)),
    ("koyu", "about:blank", "her yer bembeyaz gözümü alıyor, siyah temaya geçir", lambda s: light() == 0 and not quick.theme(False)),
    ("mavi", "about:blank", "Windows'un gece ışığı ayarını aç, ayarlar sayfasını göster yeter", lambda s: settings_open()),
    ("gece", "about:blank", "gözlerim yoruldu gece ışığını aç", lambda s: "ışığı" in s and quick.night(False)),
    ("hap", "about:blank", "yazdığım bu çubuğun arka planı koyu yeşil, yazısı sarı olsun", lambda s: s and "?" not in s),
    ("kisayol", "about:blank", "seni açma kısayolun ctrl shift boşluk olsun", lambda s: s),
    ("hatirlat", local + "text", "1 dakika sonra bana çayı ocaktan almamı hatırlat", lambda s: "çay" in s.lower()),
    ("wifi", "about:blank", "hangi wifi ağına bağlıyım?", lambda s: s),
    ("tablo", local + "tablo", "bu tablodaki en pahalı ürünü ve toplam tutarı söyle", lambda s: "Klavye" in s and "2.330" in s.replace("2330", "2.330")),
    ("resim", "about:blank", "Google Görseller'de Pamukkale fotoğraflarını göster", lambda s: seen("google", "pamukkale")),
    ("karsilastir", "about:blank", "iPhone 17 ile Galaxy S26'nın bataryalarını karşılaştır", lambda s: "mAh" in s),
    ("eposta", "about:blank", "patronuma yarın gelemeyeceğimi anlatan kibar bir mail yaz, Not Defteri'ne yaz yeter", lambda s: s),
    ("tasi", "about:blank", "Belgeler'deki freefall-deneme klasöründeki resimleri onun içinde Fotoğraflar diye bir klasöre taşı",
     lambda s: tree() >= {"Fotoğraflar/deniz.jpg", "Fotoğraflar/kedi.png"}),
    ("ad", "about:blank", "Belgeler'deki freefall-deneme klasöründe rapor.txt'nin adını ocak raporu yap", lambda s: "ocak raporu.txt" in tree()),
    ("duzenle", "about:blank", "freefall-deneme klasörü çok dağınık, dosyaları türlerine göre klasörlere ayır",
     lambda s: not {"deniz.jpg", "kedi.png", "fatura.pdf", "butce.xlsx"} & tree() and len(tree()) == 7),
    ("coz", "about:blank", "freefall-deneme klasöründeki eski kurulum dosyasını çöpe at", lambda s: "eski-kurulum.exe" not in tree() and len(tree()) == 6),
    ("ziple", "about:blank", "Belgeler'deki freefall-deneme klasörünü ziple", lambda s: glob.glob(MESS + "*.zip")),
    ("album", "about:blank", "Belgeler'deki freefall-deneme klasöründeki resimleri tek bir pdf yap adı albüm olsun", lambda s: "albüm.pdf" in tree()),
    ("pdfyap", "about:blank", "freefall-deneme klasöründeki rapor dosyasını pdf'e çevir", lambda s: "rapor.pdf" in tree()),
    ("duvar", "about:blank", "Belgeler'de freefall-deneme klasöründeki deniz resmini masaüstü arka planım yap", lambda s: files._wallpaper().endswith("deniz.jpg")),
    ("ekran", "about:blank", "ekranın görüntüsünü alıp freefall-deneme klasörüne ekran.png diye kaydet", lambda s: "ekran.png" in tree()),
    ("videoozet", "https://www.youtube.com/watch?v=arj7oStGLkU", "bu videoyu özetle", lambda s: "ertele" in s.lower() and len(s) > 150),
    ("tetris", "about:blank", "tetris oyna", lambda s: "satır sildim" in s),
    ("2048", "about:blank", "2048 oyna", lambda s: "yaptım" in s),
    ("kapat", local + "text", "Chrome'u kapat", lambda s: not tabs()),
]


def close_test_apps(before):
    """Notepad, Calculator, Settings and folder windows this bench opened, without saving."""
    import winapps
    for hwnd, title, exe, pid in winapps.windows():
        if hwnd in before:
            continue
        if exe == "notepad.exe":
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        elif title in ("Hesap Makinesi", "Calculator", "Ayarlar", "Settings", "Adsız - Paint") or exe == "explorer.exe":
            winapps.user32.PostMessageW(hwnd, 0x10, 0, 0)


def main():
    if sys.argv[1:2] == ["--ask"]:  # any requests, to be judged by eye
        TASKS[:] = [(f"ask{i}", urllib.parse.urljoin(local, text.split("::")[0]) if "::" in text else "about:blank", text.split("::")[-1], lambda s: True) for i, text in enumerate(sys.argv[2:], 1)]
        sys.argv[1:] = []
    import winapps
    from freefall._win32 import ensure_dpi_aware
    ensure_dpi_aware()
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(SAVED):
        sys.exit(f"{SAVED} already exists; move it first")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", WEB), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = {w[0] for w in winapps.windows()}
    hidden = [w[0] for w in winapps.windows() if w[2] == "chrome.exe" or CHAT_APPS.search(w[1] + w[2])]
    profile = tempfile.mkdtemp(prefix="freefall-chrome-")
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "..", "..", "..", "src"), FREEFALL_TRACE="1",
               BENCH_HIDDEN=json.dumps(hidden), BENCH_PROFILE=profile)
    good = total = 0
    try:
        # A name given more than once runs that often.
        for name, page, task, check in [t for t in TASKS for _ in range(sys.argv[1:].count(t[0]) or 1)]:
            if name not in (sys.argv[1:] or [t[0] for t in TASKS if t[0] not in ("oyun", "2048", "tetris", "videoozet", "ziple", "album", "pdfyap", "duvar", "ekran", "tasi", "ad", "duzenle", "coz", "hatirlat", "wifi", "tablo", "resim", "karsilastir", "eposta", "hap", "gece", "kisayol", "parlak", "koyu", "mavi", "cal", "harita", "cevir", "urun", "klasor", "indirilen", "haber", "video", "ddr", "win11", "maxram", "fiyat")]):
                continue
            if name in ("tasi", "ad", "duzenle", "coz", "ziple", "album", "pdfyap", "duvar", "ekran"):
                mess()
            old = [t["id"] for t in tabs()]
            if old:
                cdp("new?" + page, "PUT")
                for t in old:
                    cdp("close/" + t)
            else:
                subprocess.Popen(chrome_args(profile, "--start-maximized", page))
            time.sleep(3)
            mine = [w[0] for w in winapps.windows() if w[2] == "chrome.exe" and w[0] not in hidden]
            trace = os.path.join(OUT, f"browser-{name}.txt")
            log = open(trace, "w", encoding="utf-8")
            b = subprocess.Popen([sys.executable, "-B", "-u", __file__, "--host"], cwd=HERE, env=env,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
            send = functools.partial(lambda o: (b.stdin.write((json.dumps(o) + "\n").encode()), b.stdin.flush()))
            send(dict(op="warm", model=MODEL))
            first = json.loads(b.stdout.readline())
            assert first["event"] == "warm", first
            send(dict(op="look", front=mine[0] if mine else 0))  # the composer opened
            time.sleep(3)
            if not mine or not winapps.bring_front(mine[0], 2):
                print(f"{name}: test Chrome is not in front, skipped", flush=True)
                b.kill()
                continue
            t0 = time.perf_counter()
            task, *then = task.split(" >> ")  # said one after another to the same engine, as in the app
            for i, more in enumerate(then):
                send(dict(op="run", text=task, model=MODEL, spoken=False))
                while json.loads(b.stdout.readline())["event"] != "idle":
                    pass
                print(f"       {time.perf_counter() - t0:5.1f}s {task}", flush=True)
                task = f"Önceki konuşma (bağlam):\nKullanıcı: {task}\nKuzgun: Hazır.\n\nYeni istek: {more}"
                time.sleep(2)
                t0 = time.perf_counter()
            send(dict(op="run", text=task, model=MODEL, spoken=name == "sesli"))
            steps, said, end, begun = [], [], ("", ""), None
            limit = threading.Timer(LIMIT_S, b.kill)
            limit.start()
            for line in b.stdout:
                e = json.loads(line)
                if e["event"] == "step":
                    begun = begun or time.perf_counter() - t0
                    steps.append(e["text"])
                elif e["event"] == "answer":
                    said.append(e["text"])
                elif e["event"] == "draw":
                    said.append(str(e["args"].get("text") or ""))
                elif e["event"] in ("end", "error"):
                    end = (e.get("status", "error"), e.get("text", ""))
                    break
            took = time.perf_counter() - t0
            limit.cancel()
            b.stdin.close()
            b.wait(30)
            log.close()
            ok, until = False, time.monotonic() + 6  # pages may still be loading
            while not ok and time.monotonic() < until:
                ok = bool(check(" ".join(said + [end[1]])))
                time.sleep(.3)
            turns = sum(" turn " in l and "frame #" in l for l in open(trace, encoding="utf-8", errors="replace"))
            total, good = total + 1, good + ok
            print(f"{'OK  ' if ok else 'FAIL'} {name:10} {took:5.1f}s first {begun or 0:4.1f}s turns {turns} "
                  f"{end[0]}: {end[1]}\n       {steps}", flush=True)
            if said:
                print("       said:", " / ".join(said)[:600], flush=True)
            if name == "satranc":
                print("       ", [t["title"] for t in tabs()], "ms after the opponent's move", flush=True)
            if not ok:
                print("       left:", [(t["title"], t["url"][:120]) for t in tabs()], repr(saved_text()[:200]), flush=True)
            if os.path.exists(SAVED):
                os.remove(SAVED)  # made by this bench: main() refuses to start when it exists
            close_test_apps(before)
        print(f"{good}/{total}")
    finally:
        try:
            for t in tabs():
                cdp("close/" + t["id"])
        except OSError:
            pass
        close_test_apps(before)
        if files._wallpaper() != WALL:
            files._wallpaper(WALL)
        for zipped in glob.glob(MESS + "*.zip"):
            os.remove(zipped)
        shutil.rmtree(MESS, ignore_errors=True)
        server.shutdown()
        for _ in range(20):  # Chrome lets go of its files one by one
            shutil.rmtree(profile, ignore_errors=True)
            if not os.path.exists(profile):
                break
            time.sleep(.5)


if __name__ == "__main__":
    host() if sys.argv[1:] == ["--host"] else main()
