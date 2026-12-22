"""What the app does around a task, on the real engine and a throwaway Chrome: a request
thought through while it is typed, a second task right after the first, a change of mind
in the middle. Prints the time from the message to the first action.

    python bench_live.py [draft follow steer pause late]
"""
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
        for name in only or ["draft", "follow", "steer", "pause", "late"]:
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
                result("first task", run(text="Poyraz'ı aç"), engine, lambda: bb.seen("SOHBET Poyraz"))
                result("second task at once", run(text="ona akşam geliyor musun yaz"), engine,
                       lambda: bb.seen("MESAJ Poyraz", "geliyor musun"))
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
