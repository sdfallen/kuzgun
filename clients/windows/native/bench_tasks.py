"""Run real tasks through the bridge (as the app does) and record what happened."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.environ.get("TEMP", HERE), "freefall-bench")
os.makedirs(OUT, exist_ok=True)
model = "claude-cli:claude-haiku-5-5"
TASKS = [
    "Not Defteri'ni aç",
    "Not Defteri'ne 'Merhaba dünya' yaz",
    "şimdi bunu sil ve 'Freefall testi' yaz",
    "Hesap Makinesi'ni aç ve 12 çarpı 7'yi hesapla",
    "sonuç ne çıktı?",
    "Hesap Makinesi'ni kapat",
    "Not Defteri'ni kaydetmeden kapat",
]
TASKS = sys.argv[1:] or TASKS
env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "..", "..", "..", "src"), FREEFALL_TRACE="1")
history = []
for i, task in enumerate(TASKS):
    trace = os.path.join(OUT, f"trace{i}.txt")
    b = subprocess.Popen([sys.executable, "-B", "-u", os.path.join(HERE, "bridge.py")], cwd=HERE, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(trace, "w", encoding="utf-8"))
    b.stdin.write((json.dumps(dict(op="warm", model=model)) + "\n").encode()); b.stdin.flush()
    assert json.loads(b.stdout.readline())["event"] == "warm"
    b.stdin.write(b'{"op": "look"}\n'); b.stdin.flush()  # the composer opened
    time.sleep(4)
    # The app sends the last chat lines as context, like Desktop.Context().
    ctx = ("Önceki konuşma (bağlam):\n" + "\n".join(history[-4:]) + "\n\nYeni istek: ") if history else ""
    t0 = time.perf_counter()
    b.stdin.write((json.dumps(dict(op="run", text=ctx + task, model=model)) + "\n").encode()); b.stdin.flush()
    steps, said, end = [], [], None
    for line in b.stdout:
        e = json.loads(line)
        t = round(time.perf_counter() - t0, 1)
        if e["event"] == "step": steps.append(f"{t}s {e['text']}")
        if e["event"] == "answer": said.append(e["text"])
        if e["event"] == "draw": said.append(f"[{e.get('verb')}] " + str(e["args"].get("text") or e["args"].get("label") or ""))
        if e["event"] in ("end", "error"):
            end = (t, e.get("status", "error"), e.get("text", ""))
            break
    b.stdin.close(); b.wait(30)
    history.append("Kullanıcı: " + task)
    reply = said[-1] if said else (end[2] if end else "")
    if reply: history.append("Freefall: " + reply)
    turns = sum(1 for l in open(trace, encoding="cp1254", errors="replace") if " turn " in l and "frame #" in l)
    print(json.dumps(dict(task=task, end=end, turns=turns, steps=steps, said=said), ensure_ascii=False), flush=True)
    time.sleep(1.5)
