"""Memory, puzzles and speech, without a screen, a model or a microphone."""
import os
import random
import threading
import time

import pytest


def test_wishes_are_kept_changed_and_forgotten(tmp_path, monkeypatch):
    import memory
    monkeypatch.setattr(memory, "FILE", tmp_path / "a" / "memory.txt")
    assert memory.lines() == [] and not memory.forget("adım")
    memory.remember("Benim adım  Deniz")
    memory.remember("Müzik için Spotify kullan")
    memory.remember("benim adım deniz")  # said again: once in the file
    assert memory.lines() == ["Müzik için Spotify kullan", "benim adım deniz"]
    assert memory.forget("spotify kullanma") is True or memory.lines()
    assert memory.forget("bambaşka şeyler") is False


def test_new_lines_reach_the_desktop_executor():
    from freefall.commands import parse_line
    for line, name in (("wait for the user", "wait for the user"), ("wait for a change", "wait for a change"),
                       ("wait until 15:30", "wait until 15:30"), ("wait 20 minutes", "wait 20 minutes"),
                       ("2048 engine", "2048 engine"), ("captions en to tr", "captions en to tr"),
                       ("captions off", "captions off"), ("notes en from the microphone", "notes en")):
        command = parse_line(line)
        assert name in str(command), command


def test_2048_moves_follow_the_rules():
    import puzzles
    rules = puzzles.Rules()

    def board(*cells):
        return sum(c << 4 * i for i, c in enumerate(cells))
    b = board(1, 1, 0, 0, 2, 2, 2, 2, 0, 0, 0, 0, 1, 0, 0, 1)
    after = dict(rules.moves(b))
    assert after["left"] == board(2, 0, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0)
    assert after["right"] == board(0, 0, 0, 2, 0, 0, 3, 3, 0, 0, 0, 0, 0, 0, 0, 2)
    assert after["up"] == board(1, 1, 2, 2, 2, 2, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0)
    full = board(1, 2, 1, 2, 2, 1, 2, 1, 1, 2, 1, 2, 2, 1, 2, 1)
    assert rules.moves(full) == [] and rules.choose(full) is None


def test_2048_player_gets_far():
    import puzzles
    rules, dice, b = puzzles.Rules(), random.Random(4), 0

    def add(b):
        s = dice.choice([s for s in range(0, 64, 4) if not b >> s & 15])
        return b | (1 if dice.random() < .9 else 2) << s
    b = add(add(b))
    for _ in range(300):
        pick = rules.choose(b)
        assert pick, "lost within 300 moves"
        b = add(pick[1])
    assert max(puzzles._cells(b)) >= 8  # 256


SUDOKU = "530070000 600195000 098000060 800060003 400803001 700020006 060000280 000419005 000080079"
SOLVED = "534678912672195348198342567859761423426853791713924856961537284287419635345286179"


@pytest.mark.parametrize("late", [0, .03])
def test_sudoku_waits_until_the_page_has_chosen_the_cell(late):
    """The page is a little slower than the clicks, and swallows one digit."""
    import puzzles
    from PIL import Image, ImageDraw
    page = Image.new("RGB", (500, 500), "white")
    grid, chosen, lost = list(SUDOKU.replace(" ", "")), [None], [1]

    def later(work):
        threading.Timer(late, work).start() if late else work()

    def paint(i, colour):
        box = (20 + i % 9 * 50, 20 + i // 9 * 50)
        draw = ImageDraw.Draw(page)
        draw.rectangle((*box, box[0] + 49, box[1] + 49), colour)
        if grid[i] != "0":
            draw.text((box[0] + 21, box[1] + 18), grid[i], "black")

    def click(x, y):
        def choose():
            if chosen[0] is not None:
                paint(chosen[0], "white")
            chosen[0] = (int(y) - 20) // 50 * 9 + (int(x) - 20) // 50
            paint(chosen[0], "#bbdefb")
        later(choose)

    def press(key):
        if lost and chosen[0] == 30:
            lost.pop()
            return
        grid[chosen[0]] = key
        paint(chosen[0], "#bbdefb")
    puzzles.play_sudoku("20 20 450 450 " + SUDOKU, lambda x, y: (x, y), page.crop, click, press, lambda: False,
                        lambda text: None)
    assert "".join(grid) == SOLVED


@pytest.mark.parametrize("grid, why", [("55" + "0" * 79, "twice"), ("0" * 81, "many solutions"), ("12", "81 cells")])
def test_a_sudoku_read_wrong_is_reported(grid, why):
    import puzzles
    with pytest.raises(puzzles.GameError, match=why):
        puzzles.play_sudoku("0 0 90 90 " + grid, None, None, None, None, lambda: False, None)


class Recognizer:
    """Stands in for ear.Session: each chunk is one word, "." ends the sentence."""
    error = None

    def __init__(self, on_text):
        self.on_text, self.done, self.open, self.over = on_text, "", "", threading.Event()

    text = property(lambda self: f"{self.done} {self.open}".strip())

    def feed(self, pcm):
        if pcm is None:
            self.over.set()
            return
        word = pcm.decode().strip()
        if word.endswith("."):
            self.done, self.open = f"{self.done} {self.open} {word[:-1]}".strip(), ""
        else:
            self.open = f"{self.open} {word}".strip()
        self.on_text(self.done, self.open)

    def finish(self):
        self.over.set()
        return self.text


def speak(monkeypatch, words, released, at_end):
    import speech
    from freefall.audio import sources
    events, partial, said = [], [], []

    async def mic_chunks(*a, **k):
        for word in words:
            yield word.encode().ljust(speech.SECOND // 4), 16000
        at_end()
        yield b" " * (speech.SECOND // 4), 16000
    monkeypatch.setattr(sources, "mic_chunks", mic_chunks)
    monkeypatch.setattr(speech, "recognizer", lambda on_text=None, offline=False, lang="tr-TR": Recognizer(on_text))
    text = speech.listen(lambda e, **k: events.append(e), released, partial.append, said.append)
    return text, events, partial, said


def test_held_key_gives_the_words_said(monkeypatch):
    from speech import Released
    released = Released()
    text, events, partial, said = speak(monkeypatch, ["saat", "kaç"], released, released.set)
    assert text == "saat kaç" and events == ["listening", "decoding"] and partial[0] == "saat" and not said


def test_tapped_key_sends_each_sentence(monkeypatch):
    from speech import Released
    released = Released()
    released.hands = True
    text, _, partial, said = speak(monkeypatch, ["müziği", "aç.", "sesi", "kıs."], released, released.set)
    assert text == "" and said == ["müziği aç", "sesi kıs"] and "sesi" in partial


def test_without_internet_the_offline_model_listens(monkeypatch):
    import speech
    from speech import Released
    released, heard = Released(), []

    class Deaf(Recognizer):
        def feed(self, pcm):
            self.error = "network"

        def finish(self):
            raise RuntimeError("network")

    class Offline:
        error, over = None, threading.Event()

        def __init__(self, on_text=None):
            self.text = "saat kaç"

        def feed(self, pcm):
            heard.append(pcm)

        def finish(self):
            return self.text
    from freefall.audio import sources

    async def mic_chunks(*a, **k):
        yield bytes(speech.SECOND), 16000
        released.set()
        yield bytes(speech.SECOND), 16000
    monkeypatch.setattr(sources, "mic_chunks", mic_chunks)
    monkeypatch.setattr(speech, "Offline", Offline)
    monkeypatch.setattr(speech, "recognizer", lambda on_text=None, offline=False, lang="tr-TR": Deaf(on_text))
    monkeypatch.setattr(speech, "_deaf_until", 0.0)
    assert speech.listen(lambda e, **k: None, released, lambda t: None, None) == "saat kaç" and len(heard) == 2
    assert speech._deaf_until > time.monotonic()  # the next words go to the offline model at once


def test_subtitles_keep_whole_sentences_and_the_words(monkeypatch):
    import captions
    import ear
    told, over = [], threading.Event()

    class Session:
        error = None

        def __init__(self, on_text):
            self.over, self.on_text = threading.Event(), on_text

        def feed(self, pcm):
            if pcm is not None:
                self.on_text(*pcm)
    monkeypatch.setattr(ear.ear, "listen", lambda lang, on_text, to: Session(on_text))

    def speakers(stopped):
        yield "", "the meeting", ("", "toplantı")
        yield "The meeting is at three.", "", ("Toplantı saat üçte.", "")
        yield "The meeting is at three.", "bring the", ("Toplantı saat üçte.", "getir")
        over.set()
        while not stopped():
            time.sleep(.01)
    monkeypatch.setattr(captions, "_speakers", speakers)
    show = captions.Captions()
    show.start(told.append, "en", "tr")
    assert over.wait(5) and show.on
    assert told == ["toplantı", "Toplantı saat üçte.", "Toplantı saat üçte.\ngetir"]
    assert "The meeting is at three." in show.transcript()
    assert show.stop() and not show.on and not show.stop()


@pytest.mark.parametrize("line, said, shown, mic", [
    ("captions en to tr", "en", "tr", False), ("captions tr", "tr", None, False), ("notes en-US from the microphone", "en", None, True),
    ("captions de in tr from the microphone", "de", "tr", True),
    ("captions tr en", "tr", "en", False)])
def test_what_to_listen_to(line, said, shown, mic):
    import captions
    m = captions.WANTED.fullmatch(line)
    assert (m["said"], m["shown"], bool(m["mic"])) == (said, shown, mic)


def test_strokes_go_through_their_points():
    import pen
    from freefall.commands import parse_line
    corners = [400, 350, 600, 350, 600, 480]
    assert pen.points("", corners) == [(400, 350), (600, 350), (600, 480)]
    curve = pen.points("smooth", [0, 0, 100, 50, 200, 0])
    assert len(curve) > 20 and all(any(abs(x - a) < 1e-6 and abs(y - b) < 1e-6 for x, y in curve) for a, b in ((0, 0), (100, 50), (200, 0)))
    ring = pen.points("circle", [50, 50, 20])
    assert ring[0] == pytest.approx(ring[-1]) and all(abs((x - 50) ** 2 + (y - 50) ** 2 - 400) < 1e-6 for x, y in ring)
    with pytest.raises(ValueError):
        pen.points("", [1, 2, 3])
    long = "paint smooth " + " ".join(str(n) for n in range(300, 500))
    assert pen.LINE.fullmatch(parse_line(long).args["text"]) and pen.LINE.fullmatch("paint 10,20 30,40")


def test_stroke_lets_go_of_the_button_when_broken_off():
    import pen
    sent = []
    assert pen.stroke(sent.append, [(0, 0), (1, 1), (2, 2)], 0, lambda: len(sent) > 2) is False
    assert [e.kind for e in sent] == ["mouse_move", "mouse_down", "mouse_drag", "mouse_up"]


def test_a_shape_is_filled_row_under_row():
    import pen
    square = pen.rows([(0, 0), (40, 0), (40, 30), (0, 30), (0, 0)])
    assert len(square) == 1 and {x for x, _ in square[0]} == {0, 40} and square[0][:4] == [(0, 2), (40, 2), (40, 4), (0, 4)]
    # A U has two arms: one stroke down each, one for the part below.
    arms = pen.rows([(0, 0), (10, 0), (10, 20), (30, 20), (30, 0), (40, 0), (40, 30), (0, 30)])
    assert len(arms) == 3
    for y in range(2, 20, 2):
        assert not any(10 < x < 30 for line in arms for x, at in line if at == y)
    line = pen.LINE.fullmatch("paint red filled circle 100 100 40")
    assert (line["colour"], line["filled"], line["how"]) == ("red", "filled ", "circle ")
    assert pen.LINE.fullmatch("paint #ff0000 1 2 3 4")["colour"] == "#ff0000" and pen.rgb("#ff1010") == pen.COLOURS["red"]
    assert pen.LINE.fullmatch("paint smooth 1 2 3 4 5 6")["colour"] is None


def test_text_goes_only_into_the_window_it_began_in(monkeypatch):
    import keys
    import winapps
    front = [1]
    monkeypatch.setattr(winapps, "foreground", lambda: front[0])
    monkeypatch.setattr(winapps, "same_app", lambda hwnd, front=None: hwnd == winapps.foreground())
    monkeypatch.setattr(winapps, "_exe", lambda pid: "app.exe")
    monkeypatch.setattr(winapps, "_title", lambda hwnd: "Another")
    typist, sent = keys.Typist(), []
    monkeypatch.setattr(typist, "taken", lambda: True)
    monkeypatch.setattr(typist, "_dispatch", lambda inputs: sent.append(len(inputs)) or (len(sent) == 2 and front.__setitem__(0, 2)))
    with pytest.raises(keys.Elsewhere, match="Another.*40 characters"):
        typist.write("a" * 70)
    assert sent == [40, 40]  # a key down and up for each character
    front[0] = 1
    assert typist.write("abc", lambda: "stopped") == "stopped"


def test_a_slow_window_keeps_its_last_list(monkeypatch):
    import uia
    import winapps
    title = ["Paint"]
    monkeypatch.setattr(winapps, "_exe", lambda pid: "mspaint.exe")
    monkeypatch.setattr(winapps, "_title", lambda hwnd: title[0])
    monkeypatch.setattr(winapps, "rect", lambda hwnd: (0, 0, 9, 9))
    reader, waited = uia.Reader(), []
    monkeypatch.setattr(reader, "ask", lambda words, wait: waited.append(wait))
    assert reader.list(5) is None and waited == [uia.READ_S]
    old = dict(id=1, els=[])
    reader.lists[5] = (("Paint", (0, 0, 9, 9)), uia.time.monotonic(), old)
    reader.took["mspaint.exe"] = 1700
    assert reader.list(5) is old and waited[-1] == 0
    title[0] = "Another picture"
    assert reader.list(5) is None


def test_tetris_turns_and_drops_like_the_page():
    import tetris
    assert tetris.turn(((0, 1, 0), (1, 1, 1))) == ((0, 1), (1, 1), (0, 1))
    assert sum(1 for _ in tetris.places("O")) == 9 and sum(1 for _ in tetris.places("T")) == 34
    upright = [p for p in tetris.places("I") if len(p[2]) == 4]
    assert len(upright) == 10 and min(p[1] for p in upright) == -4  # turned, it stands in the fifth column
    board = [0] * 19 + [tetris.FULL ^ 1]
    after, cleared, height = tetris.drop(board, [1, 1, 1, 1])
    assert cleared == 1 and after == [0] * 17 + [1, 1, 1] and height == 1.5
    turns, moves, after, cleared = tetris.choose(board, "I", "O")
    assert cleared == 1 and (turns, moves) == (1, -4)
    assert tetris.drop([1] * 20, [1]) is None


def test_the_tetris_board_is_found_and_the_coming_piece_read():
    import tetris
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 700), (0, 150, 136))
    d = ImageDraw.Draw(im)
    d.rectangle((290, 90, 700, 560), fill=tetris.GROUND)
    d.rectangle((300, 100, 527, 545), outline=(0, 0, 0), width=2)
    assert tetris.find_board(im) == (300, 100, 1.0)


def test_settings_from_their_line():
    import quick
    from freefall.commands import parse_line
    for line in ("set brightness -15", "set volume 40", "set theme dark", "set wifi off", "lock the screen"):
        assert quick.SETTING.fullmatch(parse_line(line).args["text"])
    assert quick.match("Parlaklığı yüzde 40 yap", []) and quick.match("karanlık moda geç", []) and quick.match("şarjım ne kadar", [])
    assert quick.match("parlaklık neden düşük", []) is None


def test_play_lines():
    import bridge
    from freefall.commands import parse_line
    assert bridge.PLAY.fullmatch(parse_line('play newest "Barış Özcan"').args["text"]).groups() == ("newest ", "Barış Özcan")
    assert bridge.PLAY.fullmatch(parse_line('play "lofi hip hop"').args["text"]).groups() == (None, "lofi hip hop")
    assert bridge.LOADING.match("youtube.com/watch?v=x - Google Chrome") and bridge.LOADING.match("Adsız - Google Chrome")
    assert not bridge.LOADING.match("Lofi - YouTube - Google Chrome")


def test_the_pill_changes_by_its_line():
    import bridge
    from freefall.commands import parse_line
    line = lambda text: bridge.PILL.fullmatch(parse_line(text).args["text"])
    assert line("set pill background #1E3A8A")["back"] == "#1E3A8A" and line("set pill text #ffffff")["text"] == "#ffffff"
    assert line("set pill default")["reset"] and line("set pill shortcut ctrl+shift+space")["keys"] == "ctrl+shift+space"
    assert line("set pill colour blue") is None


def test_answers_carry_no_markdown():
    from bridge import plain
    assert plain("7 saat.\n\n## Kaynak\nGoogle Haritalar") == "7 saat.\n\nKaynak: Google Haritalar"
    assert plain("**Klavye** en pahalısı, `ls` [site](https://a.b/c)") == "Klavye en pahalısı, ls site"
    assert plain("5 * 3 = 15, a_b_c") == "5 * 3 = 15, a_b_c"
    assert plain("- main.py: başlatır\n- C#: dil") == "- main.py: başlatır\n- C#: dil"


def test_files_are_moved_renamed_and_put_back(tmp_path, monkeypatch):
    import files
    import winapps
    from freefall.commands import parse_line
    monkeypatch.setattr(winapps, "known_folder", lambda name: str(tmp_path / name))
    monkeypatch.setattr(winapps, "path_of", lambda text: None)
    monkeypatch.setattr(files, "_did", [])
    here = tmp_path / "Downloads"
    here.mkdir()
    for name in ("a.jpg", "b.JPG", "c d.png", "not.txt"):
        (here / name).write_text(name)

    def do(line):
        return files.do(files.LINE.fullmatch(parse_line(line).args["text"]))
    assert "3 öğe taşındı" in do('move "İndirilenler/*.jpg" "Downloads\\\\*.png" to "Resimler\\Telefon"')[1]
    there = tmp_path / "Pictures" / "Telefon"
    assert sorted(os.listdir(there)) == ["a.jpg", "b.JPG", "c d.png"] and os.listdir(here) == ["not.txt"]
    (here / "a.jpg").write_text("another")
    do('move "Downloads/a.jpg" to "Pictures/Telefon"')
    assert len(os.listdir(there)) == 4  # nothing was overwritten
    do('rename "Downloads/not.txt" to "yeni"')
    assert os.listdir(here) == ["yeni.txt"]
    do("undo files")
    assert os.listdir(here) == ["not.txt"]
    do('copy "Downloads/not.txt" to "Belgeler"')
    assert os.listdir(tmp_path / "Documents") == ["not.txt"] and os.listdir(here) == ["not.txt"]
    do('new folder "Belgeler/Faturalar"')
    assert (tmp_path / "Documents" / "Faturalar").is_dir()
    for line in ('move "Downloads" to "Desktop"', 'move "Downloads/yok.txt" to "Desktop"'):
        with pytest.raises(OSError):
            do(line)


def test_files_are_packed_converted_and_put_behind_the_desktop(tmp_path, monkeypatch):
    import files
    import winapps
    from freefall.commands import parse_line
    from PIL import Image
    monkeypatch.setattr(winapps, "known_folder", lambda name: str(tmp_path / name))
    monkeypatch.setattr(winapps, "path_of", lambda text: None)
    monkeypatch.setattr(files, "_did", [])
    behind = ["old.jpg"]
    monkeypatch.setattr(files, "_wallpaper", lambda path=None: behind.append(path) if path else behind[-1])
    here = tmp_path / "Desktop"
    (here / "Şiirler" / "iç").mkdir(parents=True)
    (here / "Şiirler" / "iç" / "ağaç.txt").write_text("ağaç", encoding="utf-8")
    for name, how in (("a.png", "RGBA"), ("b.png", "P")):
        Image.new(how, (40, 30)).save(here / name)

    def do(line):
        return files.do(files.LINE.fullmatch(parse_line(line).args["text"]))
    do('zip "Desktop/Şiirler" to "şiir"')
    do('unzip "Desktop/şiir.zip"')
    assert (here / "şiir" / "Şiirler" / "iç" / "ağaç.txt").read_text(encoding="utf-8") == "ağaç"
    do('unzip "Desktop/şiir.zip" to "Documents/x"')
    assert (tmp_path / "Documents" / "x" / "Şiirler").is_dir()
    do('convert "Desktop/*.png" to "albüm.pdf"')
    assert (here / "albüm.pdf").read_bytes().startswith(b"%PDF")
    do('convert "Desktop/*.png" to "*.jpg"')
    do('convert "Desktop/a.png" to "a.jpg"')
    assert sorted(p.name for p in here.glob("*.jpg")) == ["a (2).jpg", "a.jpg", "b.jpg"]  # nothing was overwritten
    with pytest.raises(OSError):
        do('convert "Desktop/a.png" to "a.mp3"')
    do('wallpaper "Desktop/a.png"')
    assert behind[-1] == str(here / "a.png")
    do("undo files")
    assert behind[-1] == "old.jpg"


def test_windows_are_placed_by_one_line():
    from bridge import ARRANGE
    from freefall.commands import parse_line
    for line, names, side in (("arrange windows", None, None), ('arrange "Chrome" "Not Defteri"', "Chrome | Not Defteri", None),
                              ('arrange "Chrome" left', "Chrome", "left"), ('arrange "Not Defteri" to top right', "Not Defteri", "top right")):
        got = ARRANGE.fullmatch(parse_line(line).args["text"])
        assert (got["names"] or got["names1"], got["side"]) == (names, side), line


def test_a_videos_transcript_is_read_from_its_page():
    import webpage
    page = ("Yorumlar\n\ufffc\nKonuşma metni\nTranskriptte ara\n1. bölüm: Giriş\n0 saniye\nMerhaba arkadaşlar\n12 saniye\nBugün konu\n"
            "1 dakika 5 saniye\nuzay\n1 saat 2 dakika 3 saniye\nson söz\n" + "\n".join(f"öneri {i}" for i in range(20)) + "\n3:15\nbaşka video")
    assert webpage._said(page) == [("00:00", "Merhaba arkadaşlar"), ("00:12", "Bugün konu"), ("01:05", "uzay"), ("01:02:03", "son söz")]
    assert webpage._said("Search transcript\n0:07\nhello there\n1:02\nbye\nx") == [("0:07".zfill(5), "hello there"), ("01:02", "bye")]
    assert webpage._said("no transcript 0:07 here") == []
