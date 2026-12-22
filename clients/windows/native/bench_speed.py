"""Task speed: time from Enter to the engine's events, on a blank local test window.

    python bench_speed.py <model> [<model> ...]      ("" or default = Codex's own setting)

Each run starts the same bridge the app uses, gives it one task, and prints:
ready (screen captured), first input step, end, and the total.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = ('Bu tek kullanımlık yerel test penceresi. Metin alanı zaten odakta. '
        'Yalnızca type "{word}" satırını bir kez kullan, sonra done.')


def fixture():
    if os.environ.get("BENCH_APP") == "notepad":  # a real app; the pid we started is the one we end
        import win32gui as g, win32process
        import winapps
        ps = subprocess.Popen(["notepad.exe"])
        for _ in range(50):
            time.sleep(.1)
            found = []
            g.EnumWindows(lambda w, _: found.append(w) if g.GetClassName(w) == "Notepad"
                          and win32process.GetWindowThreadProcessId(w)[1] == ps.pid else None, None)
            if found:
                break
        if not found or not winapps.bring_front(found[0], 2):
            ps.kill()
            sys.exit("Notepad could not come to the front; nothing was typed.")
        return ps, found[0], g.FindWindowEx(found[0], 0, "Edit", None)
    ps = subprocess.Popen([sys.executable, str(HERE / "test_fixture.py"), "--edit"], stdout=subprocess.PIPE)
    owner = int(ps.stdout.readline())
    import win32gui as g
    for _ in range(50):
        h = g.FindWindow(None, "Freefall Local EDIT " + str(owner))
        field = h and g.FindWindowEx(h, 0, "Edit", None)
        if field:
            break
        time.sleep(.1)
    # Never click or type into someone else's window: only once ours is in front.
    import winapps
    if not winapps.bring_front(h, 2):
        ps.kill()
        sys.exit("The test window could not come to the front; nothing was clicked or typed.")
    # Focus the field the way a user would: one real click.
    from freefall.act.backend import make_input_backend
    from freefall.act.events import OSEvent
    x, y = g.ClientToScreen(field, (25, 20))
    live = make_input_backend(True)
    for _ in range(5):
        for kind in ("mouse_move", "mouse_down", "mouse_up"):
            live.post(OSEvent(kind, x, y))
            time.sleep(.05)
        time.sleep(.2)
        if g.GetForegroundWindow() == h:
            break
    return ps, h, field


def content(field):
    import ctypes
    buf = ctypes.create_unicode_buffer(120)
    ctypes.windll.user32.SendMessageW(field, 13, 120, buf)
    return buf.value


def run(model, word):
    ps, h, field = fixture()
    time.sleep(.4)
    env = dict(os.environ, PYTHONPATH=str(HERE.parents[2] / "src"))
    bridge = subprocess.Popen([sys.executable, "-B", "-u", str(HERE / "bridge.py")], cwd=HERE, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.environ.get("BENCH_TRACE", os.devnull), "w"))
    # Like the app: the engine is warm before the user presses Enter.
    bridge.stdin.write((json.dumps(dict(op="warm", model=model)) + "\n").encode())
    bridge.stdin.flush()
    assert json.loads(bridge.stdout.readline())["event"] == "warm"
    bridge.stdin.write((json.dumps(dict(op="look", front=h)) + "\n").encode())  # the composer opened
    bridge.stdin.flush()
    # The user takes a few seconds to type the task; the engine finishes warming meanwhile.
    time.sleep(float(os.environ.get("BENCH_TYPING_S", "4")))
    import winapps
    front = winapps.bring_front(h, 2)
    if not front:
        bridge.kill()
        ps.kill()
        sys.exit("The test window lost the front; nothing was typed.")
    t0 = time.perf_counter()
    print(f"{t0:.3f} ENTER", file=sys.stderr, flush=True)
    bridge.stdin.write((json.dumps(dict(op="run", text=TASK.format(word=word), model=model)) + "\n").encode())
    bridge.stdin.flush()
    marks = {}
    for line in bridge.stdout:
        e = json.loads(line)
        t = time.perf_counter() - t0
        kind = e["event"]
        if kind == "step" and "step" not in marks:
            marks["step"] = t
        elif kind in ("ready", "end", "error"):
            marks[kind] = t
            if kind != "ready":
                marks["status"] = e.get("status", "error") + " " + e.get("text", "")[:60]
                break
    bridge.stdin.close()
    bridge.wait(30)
    typed = content(field)
    ps.kill()
    marks["front"] = front
    return marks, typed == word


def notepad(model):
    """Multi-step: open Notepad from the Start menu and type a line. Closes it after."""
    import win32gui as g
    env = dict(os.environ, PYTHONPATH=str(HERE.parents[2] / "src"))
    bridge = subprocess.Popen([sys.executable, "-B", "-u", str(HERE / "bridge.py")], cwd=HERE, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.environ.get("BENCH_TRACE", os.devnull), "w"))
    bridge.stdin.write((json.dumps(dict(op="warm", model=model)) + "\n").encode())
    bridge.stdin.flush()
    assert json.loads(bridge.stdout.readline())["event"] == "warm"
    t0 = time.perf_counter()
    task = "Not Defteri'ni aç ve içine 'Freefall hız testi' yaz. Başka bir şey yapma."
    bridge.stdin.write((json.dumps(dict(op="run", text=task, model=model)) + "\n").encode())
    bridge.stdin.flush()
    marks, steps = {}, 0
    for line in bridge.stdout:
        e = json.loads(line)
        if e["event"] == "step":
            steps += 1
            marks.setdefault("step", time.perf_counter() - t0)
        if e["event"] in ("end", "error"):
            marks["end"] = time.perf_counter() - t0
            marks["status"] = e.get("status", "error") + " " + e.get("text", "")[:60]
            break
    bridge.stdin.close()
    bridge.wait(30)
    time.sleep(1)
    h = g.FindWindow("Notepad", None)
    edit = h and (g.FindWindowEx(h, 0, "Edit", None) or g.FindWindowEx(h, 0, "RichEditD2DPT", None))
    ok = bool(edit) and "Freefall" in content(edit)
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
    return marks, steps, ok


def close_app(model):
    """Close an empty Notepad and make sure it stays closed (no close/open loop)."""
    import win32gui as g
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
    pad = subprocess.Popen(["notepad.exe"])
    for _ in range(50):
        h = g.FindWindow("Notepad", None)
        if h:
            break
        time.sleep(.1)
    time.sleep(.6)
    env = dict(os.environ, PYTHONPATH=str(HERE.parents[2] / "src"))
    bridge = subprocess.Popen([sys.executable, "-B", "-u", str(HERE / "bridge.py")], cwd=HERE, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.environ.get("BENCH_TRACE", os.devnull), "w"))
    bridge.stdin.write((json.dumps(dict(op="warm", model=model)) + "\n").encode())
    bridge.stdin.flush()
    assert json.loads(bridge.stdout.readline())["event"] == "warm"
    time.sleep(float(os.environ.get("BENCH_TYPING_S", "4")))
    try:
        g.SetForegroundWindow(h)
    except g.error:
        pass
    t0 = time.perf_counter()
    bridge.stdin.write((json.dumps(dict(op="run", text="Not Defteri'ni kapat.", model=model)) + "\n").encode())
    bridge.stdin.flush()
    import threading
    states = []
    def watch():
        last = None
        while bridge.poll() is None:
            now = bool(g.FindWindow("Notepad", None))
            if now != last:
                states.append((round(time.perf_counter() - t0, 1), "open" if now else "closed"))
                last = now
            time.sleep(.05)
    threading.Thread(target=watch, daemon=True).start()
    steps, end = [], None
    for line in bridge.stdout:
        e = json.loads(line)
        if e["event"] == "step":
            steps.append(e["text"])
        if e["event"] in ("end", "error"):
            end = (round(time.perf_counter() - t0, 1), e.get("status", "error"), e.get("text", "")[:50])
            break
    bridge.stdin.close()
    bridge.wait(30)
    time.sleep(1)
    still = bool(g.FindWindow("Notepad", None))
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
    return states, steps, end, still


if __name__ == "__main__" and sys.argv[1:2] == ["close"]:
    for model in sys.argv[2:] or ["default"]:
        states, steps, end, still = close_app("" if model == "default" else model)
        reopened = sum(1 for _, s in states if s == "open") > 1
        print(f"close {model:28} end {end}  steps {steps}  window {states}  open after: {still}  "
              f"{'LOOP' if reopened or still else 'ok'}", flush=True)
    sys.exit()

if __name__ == "__main__" and sys.argv[1:2] == ["notepad"]:
    for model in sys.argv[2:] or ["default"]:
        marks, steps, ok = notepad("" if model == "default" else model)
        print(f"notepad {model:14} first input {marks.get('step', 0):5.1f}s  end {marks.get('end', 0):5.1f}s"
              f"  input steps {steps}  notepad open={'yes' if ok else 'NO'}  {marks.get('status', '')}", flush=True)
    sys.exit()

if __name__ == "__main__":
    for model in sys.argv[1:] or [""]:
        model = "" if model == "default" else model
        marks, ok = run(model, "FF" + str(int(time.time()) % 10000))
        fmt = lambda k: f"{marks[k]:5.2f}s" if k in marks else "   - "
        print(f"{model or 'default':16} ready {fmt('ready')}  first input {fmt('step')}  end {fmt('end')}"
              f"  typed={'yes' if ok else 'NO'} (test window in front at Enter: {marks.get('front')})  {marks.get('status', '')}", flush=True)
