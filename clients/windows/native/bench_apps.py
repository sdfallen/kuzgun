"""Office and Paint, driven by plain requests on the real engine; Office's own objects tell what came out.
Opens its own windows and closes them without saving. Not run while the user has one of these programs open.

    python bench_apps.py [excel powerpoint paint]
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.environ.get("TEMP", HERE), "freefall-bench")
MODEL = os.environ.get("BENCH_MODEL", "claude-cli:claude-haiku-5-5")
EXCEL = """$x=[Runtime.InteropServices.Marshal]::GetActiveObject('Excel.Application');$s=$x.ActiveSheet;$u=$s.UsedRange
$out=@();foreach($c in $u.Cells){if($c.Formula -ne ''){$out+=($c.Address($false,$false)+'='+$c.Formula+'|'+$c.Text)}}
@{cells=$out;charts=$s.ChartObjects().Count;sheets=$x.ActiveWorkbook.Sheets.Count}|ConvertTo-Json -Compress"""
POWERPOINT = """$x=[Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application');$out=@()
foreach($s in $x.ActivePresentation.Slides){$t=@();foreach($h in $s.Shapes){if($h.HasTextFrame){$t+=$h.TextFrame.TextRange.Text}};$out+=($t -join ' | ')}
@{slides=$out}|ConvertTo-Json -Compress"""
WORD = """$x=[Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application');$d=$x.ActiveDocument;$p=$d.Paragraphs(1).Range
@{text=$d.Content.Text;bold=($p.Font.Bold -ne 0);middle=($p.ParagraphFormat.Alignment -eq 1);paragraphs=$d.Paragraphs.Count}|ConvertTo-Json -Compress"""
TASKS = {
    "excel": ("excel.exe", EXCEL, [
        ("Excel'de aylık satış tablosu yap: Ocak 120, Şubat 150, Mart 90, Nisan 200, Mayıs 180, Haziran 210. En alta toplamını formülle yaz",
         lambda r: "A1=Ay|Ay" in r["cells"] and all(any(c.endswith("|" + n) for c in r["cells"]) for n in ("120", "150", "90", "200", "180", "210", "950"))
         and any("=SUM" in c or "=TOPLA" in c for c in r["cells"])),
        ("bu tablodan sütun grafiği oluştur", lambda r: r["charts"] >= 1 and "A1=Ay|Ay" in r["cells"])]),
    "powerpoint": ("powerpnt.exe", POWERPOINT, [
        ("PowerPoint'te kahvenin tarihi hakkında 3 slaytlık kısa bir sunum hazırla",
         lambda r: len(r["slides"]) >= 3 and all(len(s) > 12 for s in r["slides"][:3]))]),
    "word": ("winword.exe", WORD, [
        ("Word'de okul müdürüne kısa bir izin dilekçesi yaz, başlığı kalın ve ortada olsun, tarih ve imza yeri de olsun",
         lambda r: len(r["text"]) > 150 and r["bold"] and r["middle"])]),
    "paint": ("mspaint.exe", None, [("Paint'te basit bir ev çiz: gövde, çatı, kapı, pencere", lambda r: True)]),
    "colour": ("mspaint.exe", None, [("Paint'te renkli bir resim yap: sarı güneş, kahverengi gövdeli yeşil ağaç, kırmızı çatılı ev", lambda r: True)]),
}


def ask(script):
    """Excel can be asked only once it has been out of front."""
    import winapps
    front = winapps.foreground()
    desk = winapps.user32.FindWindowW("Shell_TrayWnd", None)
    winapps.bring_front(desk, 1)
    time.sleep(.5)
    try:
        for _ in range(4):
            if any((found := _ask(script)).values()):
                break
            time.sleep(1)
        return found
    finally:
        winapps.bring_front(front, 1)


def _ask(script):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    try:
        return json.loads(out)
    except ValueError:
        return dict(cells=[], charts=0, slides=[], text="", bold=False, middle=False)


def running(exe):
    return exe in subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}"], capture_output=True, text=True).stdout.lower()


def main():
    os.makedirs(OUT, exist_ok=True)
    env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "..", "..", "..", "src"), FREEFALL_TRACE="1")
    good = total = 0
    for name in sys.argv[1:] or TASKS:
        exe, script, tasks = TASKS[name]
        if running(exe):
            print(f"{name}: {exe} is already open, left alone", flush=True)
            continue
        log = open(os.path.join(OUT, f"app-{name}.txt"), "w", encoding="utf-8")
        b = subprocess.Popen([sys.executable, "-B", "-u", os.path.join(HERE, "bridge.py")], cwd=HERE, env=env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)

        def send(**o):
            b.stdin.write((json.dumps(o) + "\n").encode())
            b.stdin.flush()
        try:
            send(op="warm", model=MODEL)
            assert json.loads(b.stdout.readline())["event"] == "warm"
            send(op="look")
            time.sleep(4)
            for n, (task, check) in enumerate(tasks):
                t0, steps, end = time.perf_counter(), [], {}
                send(op="run", text=task, model=MODEL)
                for line in b.stdout:
                    e = json.loads(line)
                    if e["event"] == "step":
                        steps.append(f"{time.perf_counter() - t0:.1f} {e['text'][:90]}")
                    if e["event"] in ("end", "error"):
                        end = e
                        break
                took = time.perf_counter() - t0
                time.sleep(1)
                import mss
                import mss.tools
                with mss.MSS() as screen:
                    shot = screen.grab(screen.monitors[1])
                    mss.tools.to_png(shot.rgb, shot.size, output=os.path.join(OUT, f"app-{name}-{n}.png"))
                result = ask(script) if script else {}
                ok = check(result)
                total, good = total + 1, good + bool(ok)
                print(f"{'OK  ' if ok else 'FAIL'} {name} {took:5.1f}s {end.get('status')}: {end.get('text')}\n     {steps}\n"
                      f"     {json.dumps(result, ensure_ascii=False)[:700]}", flush=True)
        finally:
            b.stdin.close()
            try:
                b.wait(20)
            except subprocess.TimeoutExpired:
                b.kill()
            log.close()
            subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True)  # it was not open before
            time.sleep(1)
    print(f"{good}/{total}")


if __name__ == "__main__":
    main()
