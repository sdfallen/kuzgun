"""Windows regression. The live part uses only a blank test window. No network or stored frames."""
import asyncio
import os
import time
import sys
import subprocess
from types import SimpleNamespace

import pytest


def test_outcome():
    from bridge import outcome
    answer = "Ekranda Chrome açık."
    result = SimpleNamespace(status="done", error=None, summary=answer)
    assert outcome(result, []) == ("done", answer)
    result.summary = None
    assert outcome(result, ["Merhaba", "Tamam"]) == ("done", "Merhaba\nTamam")
    result.status, result.error = "error", "capture failure"
    assert outcome(result, ["x"]) == ("error", "capture failure")


def test_validate():
    from bridge import validate
    assert validate(dict(text="  Chrome'u aç ", model="")) == ("Chrome'u aç", "gpt-6.1-terra")
    assert validate(dict(text="soru", model="demo"))[1] == "demo"
    assert validate(dict(text="soru", model="claude-cli:claude-haiku-5-5"))[1] == "claude-cli:claude-haiku-5-5"
    for bad in (dict(text="   ", model=""), dict(text="x" * 4001, model=""), dict(text="ok", model="a b"),
                dict(text="ok", model="openai:gpt"), dict(text="ok", model="claude-cli:a b")):
        try:
            validate(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_find_on_a_site_reads_its_pages_at_once(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import webpage
    pages = {"/1": '<title>Shop 1</title><a href="/2">2</a><a href="/about">About</a>',
             "/2": '<title>Shop 2</title><a href="/item7">Mavi &ccedil;elik termos</a>',
             "/about": "<title>About</title>We sell things.",
             "/item7": "<title>Mavi çelik termos</title><p>Fiyat: 437 TL</p>"}

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((body or "").encode())

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shown = []
    monkeypatch.setattr(webpage.os, "startfile", shown.append)
    monkeypatch.setattr(webpage, "browser", lambda: None)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        text = webpage.find(base + "/1", "mavi termosu", lambda: False)
        assert "437 TL" in text and shown == [base + "/item7"]
        with pytest.raises(OSError, match="nothing about it"):
            webpage.find(base + "/1", "kirmizi bisiklet", lambda: False)
    finally:
        server.shutdown()


def test_claude_cli_env_is_standalone():
    from freefall.providers.claude_cli import clean_env
    env = clean_env({"PATH": "x", "USERPROFILE": "u", "CLAUDE_CODE_HOST_SESSION_ID": "s", "CLAUDECODE": "1",
                     "CLAUDE_CODE_MESSAGING_SOCKET": "p", "ANTHROPIC_BASE_URL": "b", "OPENAI_API_KEY": "k",
                     "MCP_CONNECTION_NONBLOCKING": "1"})
    assert env == {"PATH": "x", "USERPROFILE": "u"}


# Stands in for the CLI: one text line and one result per message, naming its place in the conversation.
FAKE_CLI = """import sys, json
for n, line in enumerate(sys.stdin, 1):
    if json.loads(line)["type"] == "control_request":
        print(json.dumps(dict(type="control_response")), flush=True)
        continue
    print(json.dumps(dict(type="stream_event", event=dict(type="content_block_delta",
          delta=dict(type="text_delta", text=f"message {n}")))), flush=True)
    print(json.dumps(dict(type="result", subtype="success", is_error=%s)), flush=True)
"""


def test_claude_cli_primed_before_the_task(tmp_path, monkeypatch):
    from freefall.providers import claude_cli
    from freefall.providers.base import Message

    async def replies(prime, warmup_fails):
        started = []

        class Fake(claude_cli.ClaudeCLIProvider):
            async def _spawn(self, system):
                started.append(system)
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-c", FAKE_CLI % (warmup_fails and len(started) == 1),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
                claude_cli._LIVE.add(proc)
                return claude_cli.Talk(proc, self._prompt_file(system)[1])

        p = Fake("m", exe="x", workdir=str(tmp_path))
        await p.warm("rules")
        if prime:
            p.prime()
            p.prime()  # typing began: the same warm-up, not another one
        out = []
        for _ in range(2):
            out.append("".join([t async for t in p.stream([Message("system", "rules"), Message("user", "go")])]))
        for follow in (14, 1):  # the next task goes on in a short conversation, not in a long one
            monkeypatch.setattr(claude_cli, "FOLLOW_TURNS", follow)
            await p.rest("rules")
            out.append("".join([t async for t in p.stream([Message("system", "rules"), Message("user", "go")])]))
        await claude_cli.close_all()
        return out, len(started)

    async def dropped(finished):
        """The reply after one that was given up: read to its first text, or not at all."""
        p = claude_cli.ClaudeCLIProvider("m", exe="x", workdir=str(tmp_path))
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-c", FAKE_CLI % False, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        claude_cli._LIVE.add(proc)
        p._talk = claude_cli.Talk(proc, p._prompt_file("rules")[1])
        ask = [Message("system", "rules"), Message("user", "go")]
        first = p.stream(ask)
        assert await anext(first) == "message 1"
        if finished:
            await first.aclose()
        out = "".join([t async for t in p.stream(ask)])  # `first` may still be open: its reader was cancelled
        await claude_cli.close_all()
        return out

    # A task is one conversation; the warm-up's own reply never reaches the planner.
    assert asyncio.run(replies(False, False)) == (["message 1", "message 2", "message 3", "message 1"], 2)
    assert asyncio.run(replies(True, False)) == (["message 2", "message 3", "message 4", "message 1"], 2)
    # A warm-up that fails costs a fresh process, never the task.
    assert asyncio.run(replies(True, True))[0] == ["message 1", "message 2", "message 3", "message 1"]
    # What is left of a reply that was given up is never read as the next one.
    assert asyncio.run(dropped(True)) == asyncio.run(dropped(False)) == "message 3"


def test_chess_board_is_read_from_the_screen():
    from PIL import Image, ImageDraw
    import chess_play as cp

    def draw(position, flipped=False, last=()):
        """Any site: a board of unknown colours with shapes on it."""
        im = Image.new("L", (900, 700), 60)
        d = ImageDraw.Draw(im)
        for s in range(64):
            c, r = (7 - s % 8, 7 - s // 8) if flipped else (s % 8, s // 8)
            x, y, p = 101 + c * 57, 83 + r * 57, position[s]
            d.rectangle((x, y, x + 56, y + 56), fill=150 if s in last else 205 if (s // 8 + s) % 2 == 0 else 120)
            if p != ".":
                fill, line = (245, 20) if p.isupper() else (30, 90)
                d.ellipse((x + 14, y + 14 + "pnbrqk".index(p.lower()) * 2, x + 42, y + 50), fill=fill, outline=line, width=3)
        return im

    def after(*moves):
        position = cp.START
        for m in moves:
            position = cp.apply(position, m)
        return position
    for flipped in (False, True):
        board = cp.find_board(draw(cp.START, flipped))
        assert board and board.cell == 57 and board.white_below is not flipped
        assert abs(board.x - 101) <= 2 and abs(board.y - 83) <= 2
        assert abs(board.centre(cp.sq("e2"))[1] - (83 + 57 * (1.5 if flipped else 6.5))) < 4

        def read(position, move, *others):
            im = draw(cp.apply(position, move), flipped, (cp.sq(move[:2]), cp.sq(move[2:4])))
            return cp.seen_move(board, draw(position, flipped), position, im, [move, *others])
        assert read(cp.START, "e2e4", "e2e3", "d2d4") == "e2e4"
        castle = "r...k..r" + cp.START[8:]
        assert read(castle, "e8g8", "h8f8", "h8g8", "e8f8", "e8c8") == "e8g8"
        assert read(castle, "h8f8", "e8g8", "e8f8") == "h8f8"
        two = after("e2e4", "d7d5", "a2a3", "f7f5")  # the pawn on e4 can take either way
        assert read(two, "e4d5", "e4f5", "e4e5") == "e4d5" and read(two, "e4f5", "e4d5") == "e4f5"
        assert cp.seen_move(board, draw(two, flipped), two, draw(two, flipped), ["e4d5"]) is None
    assert cp.find_board(draw("." * 64)) is None
    taken = cp.apply(after("e2e4", "a7a6", "e4e5", "d7d5"), "e5d6")
    assert taken[cp.sq("d5")] == "." and taken[cp.sq("d6")] == "P"
    try:  # never against people
        cp.play(None, None, lambda: False, None, title=lambda: "Play Chess Online - Rapid vs ali1970")
    except cp.ChessError as exc:
        assert "only plays against the computer" in str(exc)
    else:
        raise AssertionError


def test_small_change_is_seen_and_ends_a_wait():
    from PIL import Image, ImageDraw
    from bridge import until_change
    from freefall.capture.gate import ChangeGate
    from freefall.capture.ring import FrameRing
    from freefall.types import Frame

    def screen(piece, caret=False):
        im = Image.new("RGB", (1280, 720), (235, 236, 208))
        ImageDraw.Draw(im).ellipse((300, piece, 340, piece + 50), fill=(40, 40, 40))
        if caret:
            ImageDraw.Draw(im).rectangle((900, 500, 901, 518), fill="black")
        return im
    gate = ChangeGate(local=True)
    gate.check(screen(100), 0)
    assert gate.check(screen(100), .2)[:2] == (False, False)
    assert gate.check(screen(100, caret=True), .4)[:2] == (True, False)  # shown, but not a reaction
    assert gate.check(screen(240, caret=True), .6)[:2] == (True, True)  # one chess piece moved

    async def waited(at, seq=1, changed=True):
        ring = FrameRing(8)
        ring.push(Frame(b"", 1, 1, 0.0))
        asyncio.get_running_loop().call_later(at, lambda: ring.push(Frame(b"", 1, 1, 1.0, changed=changed)))
        t = time.monotonic()
        await until_change(ring, seq, 1.5)
        return time.monotonic() - t
    assert .6 < asyncio.run(waited(.2)) < 1.1
    assert asyncio.run(waited(.2, changed=False)) > 1.4  # a clock ticking does not end it


def test_pointer_jitter_does_not_stop_typing():
    from freefall.act.interrupt import ESC_KEYCODE, UserInputMonitor
    from freefall.safety.killswitch import KillSwitch
    stop = KillSwitch()
    mon = UserInputMonitor(stop)
    mon.handle("mouse_move", None, False, now=1.0)
    mon.handle("key_down", 0x41, True, now=1.1)  # our own key
    assert mon.user_takeovers == 0 and mon.user_events == 1
    for kind, key in (("key_down", 0x41), ("mouse_down", None), ("scroll", None)):
        mon.handle(kind, key, False, now=2.0)
    assert mon.user_takeovers == 3
    mon.handle("key_down", ESC_KEYCODE, False, now=3.0)
    mon.handle("key_down", ESC_KEYCODE, False, now=3.2)
    assert stop.stopped


def test_open_names():
    import winapps
    apps = [("Not Defteri", "{X}\\notepad.exe"), ("Hesap Makinesi", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
            ("Google Chrome", "Chrome"), ("Paint 3D", "Microsoft.MSPaint!App"), ("Paint", "{X}\\mspaint.exe")]
    assert winapps.fold("İNDİRİLENLER Şık") == "indirilenler sik"
    assert winapps.find_app("Notepad", apps)[0] == "Not Defteri"
    assert winapps.find_app("not defteri'ni", apps)[0] == "Not Defteri"
    assert winapps.find_app("hesap makinesi", apps)[0] == "Hesap Makinesi"
    assert winapps.find_app("Chrome", apps)[0] == "Google Chrome"
    assert winapps.find_app("Paint", apps)[0] == "Paint"
    assert winapps.find_app("Photoshop", apps) is None
    assert winapps._matches("not defteri", "", "Adsız - Not Defteri", "notepad.exe")
    assert not winapps._matches("not defteri", "", "Not defteri ipuçları - Google Chrome", "chrome.exe")


def test_folder_is_found_and_read(tmp_path, monkeypatch):
    import zipfile
    import reading
    import winapps
    from freefall.commands import Command, parse_line
    monkeypatch.setattr(winapps, "known_folder", lambda name: str(tmp_path / name))
    monkeypatch.setattr(winapps, "_last_dir", "")
    box = tmp_path / "Desktop" / "Jarvis config"
    (box / "node_modules").mkdir(parents=True)
    (box / "node_modules" / "x.js").write_text("GIZLI_KALABALIK", encoding="utf-8")
    (box / "main.py").write_text('"""Sesli asistanı başlatır."""\n' + "x = 1\n" * 900 + "def dinle():\n    pass\n", encoding="utf-8")
    (box / ".env").write_text("API_KEY=cok-gizli", encoding="utf-8")
    (box / "eski.txt").write_bytes("Şifreli değil, çağrı listesi".encode("cp1254"))
    (box / "resim.png").write_bytes(b"\x89PNG\0\0")
    with zipfile.ZipFile(box / "not.docx", "w") as z:
        z.writestr("word/document.xml", "<w:p><w:t>Toplantı notu</w:t></w:p>")
    for name in ("Jarvis config", "jarvis config'i", "Masaüstü/Jarvis config", str(box)):
        assert winapps.path_of(name) == str(box), name
    assert winapps.path_of("Toprak") is None
    text = reading.contents(str(box))
    for part in ("Sesli asistanı başlatır", "def dinle", "çağrı listesi", "Toplantı notu", "resim.png"):
        assert part in text, part
    assert "cok-gizli" not in text and "GIZLI_KALABALIK" not in text
    assert "Sesli" in reading.contents(str(box / "main.py"))
    assert isinstance(parse_line(r'open "C:\\Users\\me\\Desktop"'), Command)


def test_pdf_passages_come_from_the_right_page():
    import io
    import bench_browser
    import reading
    pages = reading.pdf_pages(io.BytesIO(bench_browser.MANUAL))
    assert len(pages) == 80
    text = reading.passages(pages, reading.words_of("en fazla kaç GB memory DDR4"), 3000)
    assert "[page 47]" in text and "maximum 12 GB" in text and "page 1\n" in text and len(text) < 3500


def test_links_are_numbered():
    import webpage
    webpage._known.clear()
    wrapped = "https://www.google.com/goto?url=CAES" + "x" * 300
    lines = webpage._links("https://www.google.com/search?q=a", [
        ["Görseller", "https://www.google.com/search?q=a&udm=2"], ["Kılavuz https://site.com", wrapped],
        ["Bu sayfanın çevirisini yap", wrapped + "y"]], {"kilavuz"})
    assert lines == ["link 1: Kılavuz https://site.com"] and webpage.address(1) == wrapped and webpage.address(2) is None
    lines = webpage._links("https://a.com/x", [["Hakkında", "https://a.com/h"], ["Bellek", "https://a.com/bellek.pdf"]], {"bellek"})
    assert lines[0].startswith("link 2: Bellek") and webpage.address(2).endswith("bellek.pdf")


def test_pc_facts_are_words():
    import pcinfo
    text = "\n".join(pcinfo.describe(dict(
        pc=dict(Manufacturer="LENOVO", Model="80QQ", PCSystemType=2), slots=[dict(MemoryDevices=2, MaxCapacityEx=16777216)],
        ram=dict(DeviceLocator="B", Capacity=8589934592, Speed=2666, SMBIOSMemoryType=26, FormFactor=12))))
    assert "80QQ (laptop)" in text and "8 GB in 1 of 2 slots, at most 16 GB" in text and "DDR4 SO-DIMM" in text
    pcinfo.describe({})  # a PC that answers nothing


def test_windows_prompt_has_open():
    from freefall.brain.prompt import system_prompt
    plain = system_prompt("pixels", platform="windows")
    win = system_prompt("pixels", platform="windows", windows_open=True)
    assert 'open "Name"' not in plain and "Press win to open Start" in plain
    assert 'open "Name"' in win and "Press win to open Start" not in win
    listed = system_prompt("pixels", platform="windows", windows_open=True, elements=True)
    assert "only on a turn whose context lists" in listed and "this turn lists" not in listed
    assert system_prompt("pixels", platform="macos", windows_open=True) == system_prompt("pixels", platform="macos")


def uia_table():
    import uia
    from freefall.act.mapping import Mapping
    # A 2560x1440 display at x=-2560 shown as a 1280x720 frame.
    m = Mapping(1280, 720, -2560, 0, 2560, 1440)
    reply = dict(id=7, els=[
        dict(role="Button", name="  Kaydet ", x=-2000, y=400, w=100, h=40),
        dict(role="Button", name="Kaydet", x=-2000, y=400, w=100, h=40),  # the same control twice
        dict(role="Button", name="", x=-1000, y=400, w=100, h=40),  # no name: nothing to call it
        dict(role="Edit", name="", x=-2400, y=100, w=600, h=30),  # a field may have none
        dict(role="Button", name="Kapat", x=10, y=10, w=40, h=40),  # on another display
        dict(role="Hyperlink", name="Sil", x=-2580, y=600, w=60, h=20),  # half on this display
    ])
    return uia, m, uia.elements(reply, m, dialog=True)


def test_uia_elements():
    from freefall.elements import parse_table
    _, m, els = uia_table()
    assert [(e["role"], e.get("title")) for e in els] == [("button", "Kaydet"), ("textfield", None), ("link", "Sil")]
    assert els[0]["x"] == 280 and els[0]["y"] == 200 and (els[0]["w"], els[0]["h"]) == (50, 20)
    assert els[2]["x"] == 0 and els[2]["w"] == 20  # clipped to the display
    assert all(e["layer"] == "dialog" for e in els)
    table = parse_table(dict(table="uia7", frame_seq=3, frame=[1280, 720], elements=els))
    assert table.lines()[0] == '#1 button "Kaydet" (in open dialog) @305,210'
    # The click lands on the control's centre on the screen.
    assert m.to_global(305, 210) == (-1949.0, 421.0)


def test_uia_crowded_page_keeps_what_was_asked():
    import uia
    from freefall.act.mapping import Mapping
    m = Mapping(1000, 1000, 0, 0, 1000, 1000)
    reply = dict(els=[dict(role="Button", name=f"Öğe {i}", x=i, y=i, w=9, h=9) for i in range(1, 181)])
    els = uia.elements(reply, m, dialog=False, task="Öğe 137'ye tıkla")
    assert els[0]["title"] == "Öğe 137" and len(els) == uia.MAX_LISTED
    assert [e["n"] for e in els] == list(range(1, uia.MAX_LISTED + 1))


def test_quick_phrases():
    import quick
    apps = [("Not Defteri", "n"), ("Hesap Makinesi", "h"), ("Google Chrome", "c"), ("Spotify", "s"), ("Word", "w")]
    for task in ("Sesi aç", "sesi biraz kıs", "Sessize al.", "sesi %40 yap", "sesi yüzde elli beşe getir",
                 "lütfen sesi kapat", "sesi açar mısın?", "müziği durdur", "sonraki şarkı", "saat kaç?",
                 "yeni sekme aç", "Sekmeyi kapat", "masaüstünü göster", "Not Defteri'ni aç", "not defterini aç",
                 "chrome u aç", "Chrome'u kapat", "hesap makinesini kapat", "Spotify'ı açar mısın", "word aç",
                 "indirilenleri aç", "spotify uygulamasını aç"):
        assert quick.match(task, apps), task
    # Anything more, or anything unknown, is the model's.
    for task in ("Not Defteri'ni aç ve merhaba yaz", "YouTube'da lofi müzik aç", "müzik aç", "sesi yüzde 140 yap",
                 "Hesap Makinesi'nde 12 çarpı 7", "ilk videoyu aç", "belgeleri kapat", "ışığı aç", "bu pencereyi kapat",
                 "sesi kısık olan videoyu aç", "sayfada ne yazıyor", ""):
        assert quick.match(task, apps) is None, task
    assert [quick.number(w) for w in ("40", "kirk", "doksan dokuz", "yuz", "101", "bes elli")] == [40, 40, 99, 100, None, None]


def test_uia_stale_check():
    import uia
    el = dict(title="Kaydet")
    real = uia.reader.ask
    try:
        uia.reader.ask = lambda words, timeout: dict(names=["Kaydetme", "", "Not Defteri"])
        assert not uia.still_there(el, 5, 5)
        uia.reader.ask = lambda words, timeout: dict(names=[" Kaydet", "Not Defteri"])
        assert uia.still_there(el, 5, 5)
        uia.reader.ask = lambda words, timeout: None  # busy or slow: the click goes ahead
        assert uia.still_there(el, 5, 5)
    finally:
        uia.reader.ask = real


def test_never_asks():
    from bridge import approve
    from freefall.safety import SafetyGate
    from freefall.commands import parse_line
    assert asyncio.run(approve(None, None)) is True
    gate = SafetyGate(None, confirm=approve, live=True, confirmations=False, platform="windows")
    for line in ('type "merhaba"', "press ctrl+w", "press alt+f4", "click 10 10"):
        cmd = parse_line(line)
        verdict = asyncio.run(gate.finalize(cmd, asyncio.run(gate.check(cmd))))
        assert verdict.action == "allow", (line, verdict)
    # Controls by name, risky names included: a refusal would stop the run.
    from freefall.elements import parse_table
    els = [dict(n=i, role="button", title=t, x=10 * i, y=10, w=8, h=8, layer="dialog")
           for i, t in enumerate(("Sil", "Kaydetme", "Kapat", "Gönder"), 1)]
    table = parse_table(dict(table="t", frame_seq=1, frame=[100, 100], elements=els))
    for line in ("press #1", "press #2", "press #3", "press #4", 'type #1 "x"', "click 13 13"):
        cmd = parse_line(line, width=100, height=100, elements=table)
        verdict = asyncio.run(gate.finalize(cmd, asyncio.run(gate.check(cmd))))
        assert verdict.action == "allow", (line, verdict)


if __name__ == "__main__" and sys.argv[1:] == ["--local-input"]:
    import win32gui as g
    import win32api
    from freefall.act.backend import make_input_backend
    from freefall.act.events import OSEvent
    from freefall.act.interrupt import UserInputMonitor
    from freefall.safety import KillSwitch
    import ctypes
    test_outcome()
    test_validate()
    test_never_asks()
    # A separate process owns the EDIT control.
    ps = subprocess.Popen([sys.executable, __file__, "--edit"], stdout=subprocess.PIPE)
    owner = int(ps.stdout.readline())
    stop = KillSwitch()
    mon = UserInputMonitor(stop).start()
    try:
        assert not mon.error
        h = field = 0
        for _ in range(75):
            h = g.FindWindow(None, "Freefall Local EDIT " + str(owner))
            field = h and g.FindWindowEx(h, 0, "Edit", None)
            if field and g.IsWindowVisible(h):
                break
            time.sleep(.1)
        assert field
        time.sleep(.3)
        x, y = g.ClientToScreen(field, (25, 20))

        def content():
            buf = ctypes.create_unicode_buffer(120)
            ctypes.windll.user32.SendMessageW(field, 13, 120, buf)
            return buf.value
        live = make_input_backend(True)
        for kind in ("mouse_move", "mouse_down", "mouse_up"):
            live.post(OSEvent(kind, x, y))
            time.sleep(.06)
        live.post(OSEvent("unicode", text="FREEFALL_OK"))
        time.sleep(.2)
        print("typed", repr(content()), "user events", mon.user_events)
        assert content() == "FREEFALL_OK" and mon.user_events == 0 and not stop.stopped
        for _ in range(2):
            win32api.keybd_event(0x1b, 0, 0, 0)
            win32api.keybd_event(0x1b, 0, 2, 0)
            time.sleep(.08)
        assert stop.stopped, "Esc x2"
        print("Esc x2", stop.reason)
    finally:
        mon.stop()
        if ps.poll() is None:
            h = g.FindWindow(None, "Freefall Local EDIT " + str(owner))
            if h:
                g.PostMessage(h, 16, 0, 0)
            ps.wait(timeout=4)

if __name__ == "__main__" and sys.argv[1:] == ["--edit"]:
    import win32gui as g
    class wc:
        COLOR_BTNFACE, WM_SETFOCUS = 15, 7
        WS_OVERLAPPEDWINDOW, WS_VISIBLE = 0x00CF0000, 0x10000000
        WS_CHILD, WS_BORDER, ES_AUTOHSCROLL = 0x40000000, 0x00800000, 0x80
    from freefall._win32 import ensure_dpi_aware
    ensure_dpi_aware()
    print(os.getpid(), flush=True)
    def proc(hwnd, msg, wp, lp):
        if msg == wc.WM_SETFOCUS and "e" in globals():
            g.SetFocus(e)
            return 0
        return g.DefWindowProc(hwnd, msg, wp, lp)
    cls = g.WNDCLASS()
    cls.hbrBackground = wc.COLOR_BTNFACE + 1
    cls.lpszClassName = "Freefall.Edit.Fixture"
    cls.lpfnWndProc = proc
    g.RegisterClass(cls)
    h = g.CreateWindow(cls.lpszClassName, "Freefall Local EDIT " + str(os.getpid()), wc.WS_OVERLAPPEDWINDOW | wc.WS_VISIBLE,
                       130, 150, 530, 210, 0, 0, 0, None)
    e = g.CreateWindow("EDIT", "", wc.WS_CHILD | wc.WS_VISIBLE | wc.WS_BORDER | wc.ES_AUTOHSCROLL,
                       24, 54, 440, 50, h, 0, 0, None)
    g.ShowWindow(h, 5)
    if g.GetForegroundWindow() != h:
        try:
            g.SetForegroundWindow(h)
        except g.error:
            pass
    g.SetFocus(e)
    until = time.monotonic() + 110
    while time.monotonic() < until and g.IsWindow(h):
        g.PumpWaitingMessages()
        time.sleep(.005)
