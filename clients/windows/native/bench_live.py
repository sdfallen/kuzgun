"""What the app does around a task, on the real engine and a throwaway Chrome: a request
thought through while it is typed, a second task right after the first, a change of mind
in the middle, a lesson, a wait for something, a lasting wish. Prints the time from the
message to the first action.

    python bench_live.py [draft follow steer pause late teach watch later memory sound]
"""
import ctypes
import functools
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import bench_browser as bb


class Engine:
    """One engine process for all scenarios, like the app's."""

    def __init__(self, env, log):
        self.b = subprocess.Popen([sys.executable, "-B", "-u", bb.__file__, "--host"], cwd=bb.HERE, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        self.events = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.send(op="warm", model=bb.MODEL)
        assert self.until("warm")[1]["event"] == "warm"

    def _read(self):
        for line in self.b.stdout:
            self.events.put((time.perf_counter(), json.loads(line)))

    def send(self, **o):
        self.b.stdin.write((json.dumps(o) + "\n").encode())
        self.b.stdin.flush()
        return time.perf_counter()

    def until(self, *names, timeout=60):
        """(when, event) of the next event named so."""
        end = time.perf_counter() + timeout
        while True:
            at, e = self.events.get(timeout=max(.01, end - time.perf_counter()))
            if e["event"] in names or e["event"] == "error":
                return at, e


def user(at=None, text=""):
    """The user's own hand: a click at `at`, then typing."""
    u = ctypes.windll.user32
    if at:
        u.SetCursorPos(at["x"], at["y"])
        time.sleep(.05)
        u.mouse_event(2, 0, 0, 0, 0)
        u.mouse_event(4, 0, 0, 0, 0)
    for c in text:
        key = 13 if c == "\n" else u.VkKeyScanW(ord(c)) & 255
        u.keybd_event(key, 0, 0, 0)
        u.keybd_event(key, 0, 2, 0)
        time.sleep(.05)


def main():
    import winapps
    from freefall._win32 import ensure_dpi_aware
    ensure_dpi_aware()
    server = bb.http.server.ThreadingHTTPServer(("127.0.0.1", bb.WEB), bb.Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hidden = [w[0] for w in winapps.windows() if w[2] == "chrome.exe" or bb.CHAT_APPS.search(w[1] + w[2])]
    profile = tempfile.mkdtemp(prefix="freefall-chrome-")
    env = dict(os.environ, PYTHONPATH=os.path.join(bb.HERE, "..", "..", "..", "src"), FREEFALL_TRACE="1",
               BENCH_HIDDEN=json.dumps(hidden), BENCH_PROFILE=profile)
    os.makedirs(bb.OUT, exist_ok=True)
    log = open(os.path.join(bb.OUT, "live.txt"), "w", encoding="utf-8")
    local, only, good, total = f"http://127.0.0.1:{bb.WEB}/", sys.argv[1:], 0, 0

    def page(path):
        old = [t["id"] for t in bb.tabs()]
        if old:
            bb.cdp("new?" + local + path, "PUT")
            for t in old:
                bb.cdp("close/" + t)
        else:
            subprocess.Popen(bb.chrome_args(profile, "--start-maximized", local + path))
        time.sleep(2 if old else 3.5)
        hwnd = next(w[0] for w in winapps.windows() if w[2] == "chrome.exe" and w[0] not in hidden)
        winapps.bring_front(hwnd, 2)
        return hwnd

    def result(name, sent, engine, check):
        nonlocal good, total
        first, at, e = None, sent, {}
        while e.get("event") not in ("end", "error"):
            at, e = engine.until("step", "answer", "draw", "end")
            if e["event"] in ("step", "answer", "draw"):
                first = first or at
        until = time.monotonic() + 3
        while not (ok := check()) and time.monotonic() < until:
            time.sleep(.2)
        total, good = total + 1, good + bool(ok)
        print(f"{'OK  ' if ok else 'FAIL'} {name:32} first {(first or at) - sent:5.2f}s  end {at - sent:5.2f}s  "
              f"{e.get('status')}: {e.get('text')}", flush=True)
        if not ok:
            print("     left:", [t["title"] for t in bb.tabs()], flush=True)

    engine = None
    try:
        hwnd = page("crowd")
        engine = Engine(env, log)
        engine.send(op="look", front=hwnd)
        time.sleep(2.5)
        run = functools.partial(engine.send, op="run", model=bb.MODEL, front=hwnd)
        for name in only or ["draft", "follow", "steer", "pause", "late", "teach", "watch", "later", "memory", "sound"]:
            if name == "draft":  # typed at an easy pace, then Enter after a short and after a longer pause
                for n, pause in ((137, .15), (142, .6), (155, 1.5)):
                    hwnd = page("crowd")
                    text = f"Öğe {n}'ye tıkla"
                    for i in range(1, len(text) + 1):
                        engine.send(op="draft", text=text[:i], front=hwnd, model=bb.MODEL)
                        time.sleep(.09)
                    time.sleep(pause)
                    result(f"typed, Enter after {pause} s", run(text=text, front=hwnd), engine,
                           lambda n=n: bb.seen(f"BASILDI {n}"))
            elif name == "follow":  # a second task the moment the first one ends
                page("chat")
                result("first task", run(text="Toprak'ı aç"), engine, lambda: bb.seen("SOHBET Toprak"))
                result("second task at once", run(text="ona akşam geliyor musun yaz"), engine,
                       lambda: bb.seen("MESAJ Toprak", "geliyor musun"))
            elif name == "steer":  # another wish while the first one runs
                page("list")
                run(text="Ürün 90'ı sepete ekle")
                engine.until("step")
                time.sleep(.4)
                result("changed in the middle", run(text="yok vazgeçtim, Ürün 60 olsun"), engine,
                       lambda: bb.seen("SEPET 60") and not bb.seen("SEPET 90"))
            elif name == "pause":  # the user types to a running task: nothing happens on the screen meanwhile
                page("list")
                run(text="Ürün 80'i sepete ekle")
                engine.until("step")
                engine.send(op="hold")
                time.sleep(.3)
                while not engine.events.empty():
                    engine.events.get()
                time.sleep(2.5)
                held = [e for _, e in list(engine.events.queue) if e["event"] == "step"]
                print("     while held:", held or "nothing", flush=True)
                result("held, then changed", run(text="80 değil 70 olsun"), engine,
                       lambda: not held and bb.seen("SEPET 70") and not bb.seen("SEPET 80"))
            elif name == "late":  # stop, then a new task on the same engine
                page("list")
                run(text="Ürün 90'ı sepete ekle")
                engine.until("step")
                sent = engine.send(op="stop")
                at, e = engine.until("end")
                print(f"     stopped after {at - sent:.2f}s: {e['status']}", flush=True)
                hwnd = page("crowd")
                result("new task after a stop", run(text="Öğe 60'a tıkla", front=hwnd), engine, lambda: bb.seen("BASILDI 60"))
            elif name == "teach":  # the user does it, Freefall points; then it takes over
                page("chat")
                sent, at, marks = run(text="Toprak'a nasıl mesaj atacağımı adım adım göster, tıklamaları ben yapacağım"), None, []
                typed = False
                for turn in range(5):
                    while (e := engine.until("step", "draw", "end")[1])["event"] == "draw" or not e.get("text", "").startswith("wait user"):
                        if e["event"] == "draw" and e["verb"] != "clear":
                            marks.append(str(e["args"].get("label") or e["args"].get("text")))
                        elif e["event"] != "draw":
                            print("     not a lesson:", e, flush=True)
                            break
                    print(f"     step {turn + 1} after {time.perf_counter() - sent:.2f}s: {marks[-1:]} at {e.get('at')}", flush=True)
                    sent = time.perf_counter()
                    write = not typed and "yaz" in str(marks[-1:]).lower()
                    user(e.get("at"), "toprak" if write else "")
                    typed = typed or write
                    time.sleep(.3)
                    if sure := bb.seen("SOHBET Toprak"):
                        break
                engine.until("step")
                result("taught, then takes over", run(text="tamam gerisini sen yap, merhaba yaz"), engine,
                       lambda: sure and bb.seen("MESAJ Toprak", "merhaba"))
            elif name == "watch":  # nothing is asked of the model while nothing happens
                page("watch")
                result("when it is ready, press", run(text="Rapor hazır olunca İndir düğmesine bas"), engine,
                       lambda: bb.seen("BASILDI Hazır"))
            elif name == "later":
                hwnd = page("crowd")
                result("in ten seconds", run(text="10 saniye sonra Öğe 60'a tıkla", front=hwnd), engine, lambda: bb.seen("BASILDI 60"))
            elif name == "memory":
                page("text")
                result("a lasting wish", run(text="Bundan sonra bana hep kaptan diye hitap et"), engine, lambda: True)
                time.sleep(5)  # a new process with the new rules
                sent = run(text="Bu duyuruda toplantı ne zaman?")
                while (e := engine.until("answer", "draw", "end")[1])["event"] == "draw" and "text" not in e["args"]:
                    pass
                said = e.get("text") or e.get("args", {}).get("text")
                print("     said:", said, flush=True)
                result("remembered in the next task", sent, engine, lambda: "aptan" in str(said))
            elif name == "sound":  # what the PC plays, as English subtitles; then asked about
                from bench_voice import speak
                wav = os.path.join(tempfile.gettempdir(), "freefall-sound.wav")
                speak("Yarınki toplantı saat üçte dördüncü katta. Raporu Zeynep hazırlayacak.", wav)
                page("text")
                result("subtitles on", run(text="bilgisayarda çalan Türkçe konuşmayı İngilizce altyazıyla göster"), engine, lambda: True)
                time.sleep(3)
                import winsound
                played, shown = time.perf_counter(), []
                winsound.PlaySound(wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
                while time.perf_counter() < played + 11:
                    try:
                        at, e = engine.events.get(timeout=.5)
                    except queue.Empty:
                        continue
                    if e["event"] == "caption" and e["text"]:
                        shown.append((round(at - played, 1), e["text"]))
                print("     subtitles:", shown[:1], "...", shown[-1:], flush=True)
                sent = run(text="konuşmada raporu kim hazırlayacakmış?")
                while (e := engine.until("answer", "draw", "end")[1])["event"] == "draw" and "text" not in e["args"]:
                    pass
                said = str(e.get("text") or e.get("args", {}).get("text"))
                print("     said:", said, flush=True)
                result("asked about what was said", sent, engine, lambda: "Zeynep" in said and "meeting" in str(shown))
                result("subtitles off", run(text="altyazıyı kapat"), engine, lambda: True)
                os.remove(wav)
        print(f"{good}/{total}")
    finally:
        if engine:
            engine.b.stdin.close()
            try:
                engine.b.wait(15)
            except subprocess.TimeoutExpired:
                print("engine did not end by itself")
                engine.b.kill()
        log.close()
        for t in bb.tabs():
            bb.cdp("close/" + t["id"])
        server.shutdown()
        time.sleep(1.5)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    main()
