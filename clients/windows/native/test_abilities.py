"""Memory, puzzles and speech, without a screen, a model or a microphone."""
import asyncio
import datetime
import os
import random
import sys
import threading
import time
import urllib.request

import pytest


@pytest.fixture(autouse=True)
def _nothing_of_the_users(monkeypatch, tmp_path_factory):
    """What Kuzgun remembers stays out of the tests, and the tests out of it."""
    import desks
    import papers
    import routines
    import tone
    home = tmp_path_factory.mktemp("home")
    for module, name, file in ((desks, "FILE", "desks.json"), (routines, "FILE", "routines.json"), (tone, "FILE", "tone.json"), (papers, "STORE", "documents")):
        monkeypatch.setattr(module, name, home / file)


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
    error, stuck = None, False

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
    events, partial, said = [], [], []

    async def chunks(self):
        for word in words:
            yield word.encode().ljust(speech.SECOND // 4)
        at_end()
        yield b" " * (speech.SECOND // 4)
    monkeypatch.setattr(speech.Microphone, "chunks", chunks)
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

    async def chunks(self):
        yield bytes(speech.SECOND)
        released.set()
        yield bytes(speech.SECOND)
    monkeypatch.setattr(speech.Microphone, "chunks", chunks)
    monkeypatch.setattr(speech, "Offline", Offline)
    monkeypatch.setattr(speech, "recognizer", lambda on_text=None, offline=False, lang="tr-TR": Deaf(on_text))
    monkeypatch.setattr(speech, "_deaf_until", 0.0)
    assert speech.listen(lambda e, **k: None, released, lambda t: None, None) == "saat kaç" and len(heard) == 2
    assert speech._deaf_until > time.monotonic()  # the next words go to the offline model at once


class Headset:
    """A sound library with one headset. `sound`: what it sends every few ms, None: nothing any more. An unplugged
    one is found again only by a library that looks anew."""

    def __init__(self, monkeypatch):
        import speech
        self.plugged, self.sound, self.looks, self.opened, self.listed = True, b"\1\0", 0, 0, True
        monkeypatch.setitem(sys.modules, "sounddevice", self)
        monkeypatch.setattr(speech, "microphones", lambda: (0, "Headset") if self.plugged else (0xFFFFFFFF,))
        monkeypatch.setattr(speech, "_known", (0, "Headset"))
        monkeypatch.setattr(speech, "GONE_S", .3)
        monkeypatch.setattr(speech, "MUTE_S", .3)

    def _terminate(self):
        self.looks += 1

    def _initialize(self):
        self.listed = self.plugged

    def RawInputStream(self, callback, **k):
        if not self.listed:
            raise OSError("Error querying device -1")
        self.opened += 1
        over, born = threading.Event(), self.opened

        def run():
            while not over.wait(.01) and self.plugged:
                if self.sound is not None and not (self.sound == b"\0\0" and born < self.opened):
                    callback(self.sound * 480, 480, None, None)

        class Stream:
            start = threading.Thread(target=run, daemon=True).start
            close = over.set
        return Stream


def listening(monkeypatch, headset, story):
    """listen(), hands-free, while `story(released, events)` happens."""
    import speech
    released, events, fed = speech.Released(), [], []
    released.hands = True

    class Heard(Recognizer):
        def feed(self, pcm):
            if pcm:
                fed.append(any(pcm))
    monkeypatch.setattr(speech, "recognizer", lambda on_text=None, offline=False, lang="tr-TR": Heard(on_text))
    work = threading.Thread(target=speech.listen, args=(lambda e, **k: events.append(e), released, lambda t: None, lambda t: None), daemon=True)
    work.start()
    story(events, fed)
    released.set()
    work.join(3)
    assert not work.is_alive()  # it can always be ended
    return events


def until(condition, seconds=8):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end
        time.sleep(.01)


def test_a_headset_that_goes_and_comes_back_is_heard_again(monkeypatch):
    headset = Headset(monkeypatch)

    def story(events, fed):
        until(lambda: len(fed) > 5)
        headset.plugged = False
        until(lambda: events[-1] == "deaf")
        before = len(fed)
        headset.plugged = True
        until(lambda: len(fed) > before + 5)
    assert listening(monkeypatch, headset, story) == ["listening", "deaf", "listening"] and headset.looks


def test_a_microphone_that_only_falls_silent_is_opened_again(monkeypatch):
    headset = Headset(monkeypatch)

    def gone(events, fed):  # still listed, but not a sample comes
        until(lambda: len(fed) > 5)
        headset.sound = None
        until(lambda: events[-1] == "deaf")
        headset.sound = b"\1\0"
        until(lambda: events[-1] == "listening")
    assert listening(monkeypatch, headset, gone) == ["listening", "deaf", "listening"]
    headset = Headset(monkeypatch)

    def muted(events, fed):  # zeros from the old stream: a second one is opened beside it, the library stays
        headset.sound = b"\0\0"
        until(lambda: headset.opened > 1)
    assert listening(monkeypatch, headset, muted) == ["listening"] and not headset.looks


def test_the_end_of_listening_without_a_microphone(monkeypatch):
    headset = Headset(monkeypatch)
    headset.plugged = headset.listed = False
    assert listening(monkeypatch, headset, lambda events, fed: until(lambda: "deaf" in events)) == ["deaf"]


def test_hands_free_goes_back_to_the_better_recognizer(monkeypatch):
    import speech
    Headset(monkeypatch)
    released, made = speech.Released(), []
    released.hands = True

    class Offline(Recognizer):
        feed = lambda self, pcm: None

    class Browser(Recognizer):
        feed = lambda self, pcm: None

    def recognizer(on_text=None, offline=False, lang="tr-TR"):
        made.append((Browser if time.monotonic() > speech._deaf_until else Offline)(on_text))
        return made[-1]
    monkeypatch.setattr(speech, "Offline", Offline)
    monkeypatch.setattr(speech, "recognizer", recognizer)
    monkeypatch.setattr(speech, "_deaf_until", time.monotonic() + .5)
    work = threading.Thread(target=speech.listen, args=(lambda e, **k: None, released, lambda t: None, lambda t: None), daemon=True)
    work.start()
    until(lambda: len(made) == 2)
    released.set()
    work.join(3)
    assert [type(m) for m in made] == [Offline, Browser] and not work.is_alive()


def test_a_sentence_the_recognizer_never_closes_is_said_once(monkeypatch):
    import speech
    Headset(monkeypatch)
    released, made, said = speech.Released(), [], []
    released.hands = True
    monkeypatch.setattr(speech, "OPEN_S", .2)

    class Quiet(Recognizer):
        feed = lambda self, pcm: self.over.set() if pcm is None else None

    def recognizer(on_text=None, offline=False, lang="tr-TR"):
        made.append(Quiet(on_text))
        return made[-1]

    def words(n, done, open):
        made[n].done, made[n].open = done, open
        made[n].on_text(done, open)
    monkeypatch.setattr(speech, "recognizer", recognizer)
    work = threading.Thread(target=speech.listen, args=(lambda e, **k: None, released, lambda t: None, said.append), daemon=True)
    work.start()
    until(lambda: made)
    words(0, "müziği aç", "")
    words(0, "müziği aç", " sesi kıs")  # and it stays like this
    until(lambda: len(made) == 2)
    words(0, "müziği aç sesi kıs", "")  # too late: it counts already
    assert made[0].over.is_set()  # nothing of it is left behind
    made[1].open = "ışığı kapat"
    made[1].over.set()  # it ends with a sentence that is not closed
    until(lambda: len(made) == 3)
    released.set()
    work.join(3)
    assert said == ["müziği aç", "sesi kıs", "ışığı kapat"] and not work.is_alive()


def test_a_session_that_ended_leaves_no_connection_open():
    import ear
    mine = ear.Ear()
    session = mine.sessions[1] = ear.Session()
    server = ear.Server(("127.0.0.1", 0), mine._handler())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    at = f"http://127.0.0.1:{server.server_port}"
    try:
        session.feed(b"12")
        with urllib.request.urlopen(f"{at}/sound?{mine.key}&id=1", timeout=5) as sound:
            assert sound.read(2) == b"12"
            urllib.request.urlopen(f"{at}/heard?{mine.key}", b'{"id":1,"end":1}', timeout=5).close()
            assert sound.read() == b"" and session.over.is_set()  # without this the browser is deaf after six of them
    finally:
        server.shutdown()
        server.server_close()


def test_a_browser_that_hangs_is_replaced_and_no_word_is_lost(monkeypatch):
    import ear
    import speech
    Headset(monkeypatch)
    released, closed, fed = speech.Released(), [], []
    released.hands = True

    class Offline(Recognizer):
        feed = lambda self, pcm: fed.append(pcm)
    monkeypatch.setattr(ear, "STUCK", 5)
    monkeypatch.setattr(ear.ear, "listen", lambda lang, on_text: ear.Session(on_text))
    monkeypatch.setattr(ear.ear, "close", lambda: closed.append(1))
    monkeypatch.setattr(speech, "Offline", Offline)
    monkeypatch.setattr(speech, "_deaf_until", 0.0)
    work = threading.Thread(target=speech.listen, args=(lambda e, **k: None, released, lambda t: None, lambda t: None), daemon=True)
    work.start()
    until(lambda: len(fed) > 8)
    released.set()
    work.join(3)
    assert closed == [1] and all(fed[:8]) and not work.is_alive()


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
    assert pen.points("rect", [10, 20, 30, 40]) == [(10, 20), (40, 20), (40, 60), (10, 60), (10, 20)]
    assert pen.LINE.fullmatch(parse_line("paint red filled rect 400 350 100 100").args["text"])["how"] == "rect "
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


def test_reminders_are_understood_and_come_at_the_right_time():
    import alarms
    from freefall.commands import parse_line
    now = datetime.datetime(2026, 12, 23, 14, 30)

    def times(line):
        asked = alarms.LINE.fullmatch(parse_line(line).args["text"])
        return alarms.due(asked[2], asked[3], now), asked[4]
    assert times('remind "Çayı kapat" in 10 minutes') == ([now + datetime.timedelta(minutes=10)], "Çayı kapat")
    assert times('remind "Alarm" at 08:00') == ([datetime.datetime(2026, 12, 24, 8)], "Alarm")
    assert times('remind "Alarm" at 15:00')[0] == [datetime.datetime(2026, 12, 23, 15)]
    assert times('remind "Diş" at 2027-01-15 09:00') == ([datetime.datetime(2027, 1, 15, 9)], "Diş")
    daily = times('remind "İlaç" daily 21:00')[0]
    assert len(daily) == alarms.DAYS and daily[1] - daily[0] == datetime.timedelta(days=1)
    for off in ("remind off", "remind list"):
        assert alarms.LINE.fullmatch(parse_line(off).args["text"])
    with pytest.raises(ValueError):
        times('remind "x" at 2020-01-01 09:00')
    assert "&quot;" in alarms._toast('a "b" <c>') and "<c>" not in alarms._toast("<c>")


def test_a_search_for_a_shops_goods_goes_to_the_shop():
    import webpage
    assert webpage.shop("Trendyol kablosuz kulaklık en yüksek puanlı") == \
        "https://www.trendyol.com/sr?q=kablosuz+kulakl%C4%B1k&pr=4.5&sst=MOST_RATED"
    assert webpage.shop("trendyol'da en ucuz SSD fiyatları") == "https://www.trendyol.com/sr?q=SSD"
    assert webpage.shop("hepsiburada mouse 1000 TL altı kablosuz mouse fiyatları") == "https://www.hepsiburada.com/ara?q=mouse+kablosuz+mouse"
    assert webpage.shop("en iyi ssd amazon.com.tr") == "https://www.amazon.com.tr/s?k=ssd&s=review-rank"
    assert webpage.shop("trendyol kablosuz kulaklık", "trendyolda kablosuz kulaklık bul") == "https://www.trendyol.com/sr?q=kablosuz+kulakl%C4%B1k"
    for other in ("trendyol iade nasıl yapılır", "Trendyol", "amazon hisse fiyatı", "en iyi kulaklık 2026", "amazon ormanları yangın",
                  "amazon nehri uzunluğu", "trendyol kurucusu kim", "hepsiburada ne zaman kuruldu", "amazon web services fiyat",
                  "trendyol süper lig puan durumu", "amazon rainforest", "Amazon Prime Video dizileri"):
        assert webpage.shop(other) is None, other


def test_the_first_task_of_a_new_day_does_not_wait_for_the_parts_of_this_pc(tmp_path, monkeypatch):
    import json
    import pcinfo
    monkeypatch.setattr(pcinfo, "_kept", lambda: str(tmp_path / "pc.json"))
    monkeypatch.setattr(pcinfo, "_ask", lambda script: pytest.fail("Windows was asked"))
    assert pcinfo.brief() == ""
    (tmp_path / "pc.json").write_text(json.dumps({"pc": {"Model": "X1"}, "gpu": [{"Name": "Intel A"}, {"Name": "GeForce B"}]}), encoding="utf-8")
    os.utime(tmp_path / "pc.json", (0, 0))
    assert "X1" in pcinfo.brief() and "graphics GeForce B and Intel A" in pcinfo.brief()


def _shown(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read().decode()


def test_a_page_is_shown_while_it_is_written_kept_and_changed(tmp_path, monkeypatch):
    import maker
    monkeypatch.setattr(maker, "folder", lambda: str(tmp_path))
    monkeypatch.setattr(maker, "TRIAL_S", 0)
    monkeypatch.setattr(maker, "_last", None)
    monkeypatch.setattr(maker, "PORT", 0)
    opened, asks = [], []

    class Model:
        def __init__(self, *replies):
            self.replies = list(replies)

        async def stream(self, messages, images=(), max_tokens=0):
            asks.append(messages[1].content)
            for piece in self.replies.pop(0):
                yield piece

    from freefall.commands import parse_line
    line = parse_line('make "Sayaç: ondan geriye sayan bir sayaç"')
    made = maker.LINE.fullmatch(line.args["text"])
    model = Model(["Tabii!\n```html\n<!DOC", "TYPE html><title>Sayaç</title>\n<p id=a>10</p>\n", "<p>b</p>\n</html>\n```"])
    done, title = asyncio.run(maker.run(made, "sayaç yap", model, lambda n: None, opened.append))
    assert title == "Sayaç" and "sayac.html" in done
    kept = (tmp_path / "sayac.html").read_text(encoding="utf-8")
    assert kept.startswith("<!DOCTYPE html>") and kept.rstrip().endswith("</html>") and "Tabii" not in kept
    assert _shown(opened[0] + "?raw") == kept
    assert "EventSource" in _shown(opened[0]) and "EventSource" not in kept
    # A sentence later: only the piece that changes is written.
    change = maker.LINE.fullmatch(parse_line('change page "beşten başlasın"').args["text"])
    asyncio.run(maker.run(change, "beşten başlasın", Model(["<<<<\n<p id=a>10</p>\n====\n<p id=a>5</p>\n>>>>"]), lambda n: None, opened.append))
    assert "<p id=a>5</p>" in (tmp_path / "sayac.html").read_text(encoding="utf-8") and kept[:40] in asks[-1]
    # What it breaks at the first try is mended before the user is told.
    monkeypatch.setattr(maker, "TRIAL_S", .5)
    broken = Model(["<<<<\n<p>b</p>\n====\n<script>x()</script>\n>>>>"], ["<<<<\n<script>x()</script>\n====\n<p>b</p>\n>>>>"])

    def report(url):
        urllib.request.urlopen(opened[0].replace("/sayac", "/broken?sayac"), b"x is not defined (line 3)", timeout=5).close()
    asyncio.run(maker.run(change, "x", broken, lambda n: None, report))
    assert "x()" not in (tmp_path / "sayac.html").read_text(encoding="utf-8") and "x is not defined" in asks[-1]


def test_an_earlier_version_a_song_and_a_page_from_before(tmp_path, monkeypatch):
    import maker
    from freefall.commands import parse_line
    home = tmp_path / "Kuzgun"
    for name, value in dict(folder=lambda: str(home), TRIAL_S=0, _last=None, PORT=0, pages={}, _server=None).items():
        monkeypatch.setattr(maker, name, value)
    song = tmp_path / "new şarkı.wav"
    song.write_bytes(bytes(range(200)))
    asks, opened = [], []

    class Model:
        def __init__(self, *replies):
            self.replies = list(replies)

        async def stream(self, messages, images=(), max_tokens=0):
            asks.append(messages[1].content)
            yield self.replies.pop(0)

    def tell(line, *replies):
        wish = maker.LINE.fullmatch(parse_line(line).args["text"])
        return asyncio.run(maker.run(wish, "x", Model(*replies), lambda n: None, opened.append))[0]
    file = home / "lex.html"
    tell('make "Lex: bir site"', "<!DOCTYPE html><title>Lex</title>\n<p>1</p>\n</html>")
    first = file.read_text(encoding="utf-8")
    done = tell(f'change page "{song} çalsın"', "<<<<\n<p>1</p>\n====\n<audio src='new%20%C5%9Fark%C4%B1.wav'></audio>\n>>>>")
    assert '"new%20%C5%9Fark%C4%B1.wav"' in asks[-1] and '1 "Lex: bir site"' in done and "2 " in done
    # The browser gets the song, also in parts.
    at = opened[0].rpartition("/")[0] + "/new%20%C5%9Fark%C4%B1.wav"
    with urllib.request.urlopen(urllib.request.Request(at, headers={"Range": "bytes=10-19"}), timeout=5) as part:
        assert part.status == 206 and part.read() == bytes(range(10, 20)) and part.headers["Content-Range"] == "bytes 10-19/200"
    with urllib.request.urlopen(at, timeout=5) as whole:
        assert whole.read() == song.read_bytes() and "audio" in whole.headers["Content-Type"]
    # The earlier one comes back as it was, without the model; a further wish starts from there.
    before = len(asks)
    assert "version 1 again" in tell('change page "back to 1"') and file.read_text(encoding="utf-8") == first and len(asks) == before
    tell('change page "back to 2, then: 3 yaz"', "<<<<\n<title>Lex</title>\n====\n<title>3</title>\n>>>>")
    assert "<title>3</title>" in (text := file.read_text(encoding="utf-8")) and "audio" in text
    with pytest.raises(OSError, match="no version 9"):
        tell('change page "back to 9"')
    # Kuzgun was started anew.
    monkeypatch.setattr(maker, "_last", None)
    monkeypatch.setattr(maker, "pages", {})
    assert not maker.known(False) and '"lex" (' in maker.known(True) and '5 "3 yaz"' in maker.known(True)
    title, at = maker.again("Lex.html")
    assert title == "lex" and "<title>3</title>" in _shown(at) and maker._latest().name == "lex"
    with pytest.raises(OSError):
        maker.again("yok")


def test_a_changed_piece_must_fit_once():
    import maker
    page = "<html>\n  <b>1</b>\n  <i>1</i>\n</html>\n"
    assert maker.changed(page, "<<<<\n<b>1</b>\n====\n<b>2</b>\n>>>>") == page.replace("<b>1", "<b>2")
    assert maker.changed(page, "<<<<\n<b>1</b>\n<i>1</i>\n====\n<u>3</u>\n>>>>") == "<html>\n<u>3</u>\n</html>\n"
    assert maker.changed(page, "<<<<\n1\n====\n2\n>>>>") is None  # found twice
    assert maker.changed(page, "<!DOCTYPE html><html>yeni</html>") == "<!DOCTYPE html><html>yeni</html>\n"


def test_a_photo_is_changed_beside_itself(tmp_path, monkeypatch):
    from PIL import Image

    import files
    import photo
    import video
    from freefall.commands import parse_line
    monkeypatch.setattr(files, "_did", [])
    ben = tmp_path / "ben.jpg"
    Image.new("RGB", (400, 300), (120, 140, 160)).save(ben)
    was = ben.read_bytes()

    def edit(wishes, *others):
        line = parse_line(f'edit "{ben}"' + "".join(f' "{o}"' for o in others) + f": {wishes}")
        return video.do(video.LINE.fullmatch(line.args["text"]))
    done, _, made = edit('crop 9:16, resize 180, cinematic, text "Tokyo 2026" top yellow')
    with Image.open(made) as p:
        assert p.size[0] == 180 and 316 <= p.size[1] <= 322 and max(p.getpixel((90, 40))) > 0
    assert ben.read_bytes() == was and "Not understood" not in done
    for look in photo.LOOKS:
        assert os.path.getsize(edit(look)[2]) > 500, look
    _, _, second = edit("flip")
    assert second != made
    # The remover's answer stands in for PowerPoint.
    clear = Image.new("RGBA", (400, 300))
    clear.paste((200, 0, 0, 255), (100, 100, 300, 300))
    monkeypatch.setattr(photo, "_subject", lambda picture: clear.copy())
    with Image.open(edit("no background")[2]) as p:
        assert p.mode == "RGBA" and p.getpixel((5, 5))[3] == 0
    with Image.open(edit("background navy")[2]) as p:
        assert p.getpixel((5, 5))[2] > 90 > p.getpixel((5, 5))[0]
    done, _, made = edit("collage, uçan halı", ben, second)
    assert "uçan halı" in done
    files.do(files.LINE.fullmatch("files undo"))
    assert not os.path.exists(made) and ben.exists()


def test_a_video_line_becomes_the_right_pieces(tmp_path, monkeypatch):
    import files
    import video
    monkeypatch.setattr(files, "_did", [])
    plans = []

    def ask(plan, tell=None):
        plans.append(plan)
        if plan["op"] == "look":
            return {"seconds": 100.0, "w": 1280, "h": 720, "sound": True}
        open(plan["out"], "wb").write(b"x")
        return {"ok": True}
    monkeypatch.setattr(video, "_ask", ask)
    film = tmp_path / "film.mp4"
    film.write_bytes(b"film")

    def spans(wishes):
        plans.clear()
        made, unread = video.edit([str(film)], wishes)
        assert not unread, unread
        return [[(round(c["from"], 2), round(c["to"], 2)) for c in p["clips"]] for p in plans if p["op"] == "render"], made
    assert spans("keep 0:10-0:25 1:00-end")[0] == [[(10, 25), (60, 100)]]
    assert spans("remove 0:30-0:40, vertical")[0] == [[(0, 30), (40, 100)]]
    assert (plans[-1]["w"], plans[-1]["h"], plans[-1]["fill"]) == (720, 1280, True)
    pieces, made = spans("remove 0:10-0:20, split 3")
    assert pieces == [[(0, 10), (20, 40)], [(40, 70)], [(70, 100)]] and len(set(made)) == 3
    spans('mute, title "Tatil\\n2026"')
    assert plans[-1]["volume"] == 0 and plans[-1]["shown"] == 4
    monkeypatch.setattr(video, "pauses", lambda sound: [(5.0, 7.0)])
    assert spans("no silence")[0] == [[(0, 5), (7, 100)]]
    with pytest.raises(OSError):
        video.edit([str(film)], "daha havalı")
    with pytest.raises(OSError):
        video.edit([str(film)], "keep 2:00-3:00")
    assert film.read_bytes() == b"film"


def test_pauses_are_found_by_loudness(tmp_path):
    import array
    import math
    import wave

    import video
    path = tmp_path / "s.wav"
    tone = [int(9000 * math.sin(i / 5)) for i in range(16000)]
    noise = [(-1) ** i * 60 for i in range(16000)]
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(array.array("h", tone + noise + tone + noise[:4800] + tone).tobytes())
    assert [(round(a, 1), round(b, 1)) for a, b in video.pauses(str(path))] == [(1.1, 1.9)]  # the short one is a breath


def test_a_cut_address_is_written_whole(monkeypatch):
    import webpage
    long = "https://www.trendyol.com/barbanti/soundwear-e6-s-dots-kablosuz-kulak-ici-bluetooth-5-0-kulaklik-p-123?m=1"
    twin = long.replace("p-123", "p-777")
    monkeypatch.setattr(webpage, "_known", [])
    listed = webpage._links("https://www.trendyol.com/sr", [["Barbanti", long], ["Barbanti 2", twin], ["Kısa", "https://a.com/b"]], set())
    shown = "https://" + listed[0].split("(")[1].rstrip(")")
    assert shown != long and len(webpage.address(1)) == len(long)
    assert webpage.whole(f"Ad\\t{shown}\\nB\\t{shown}\\nC\\thttps://a.com/b ve/veya 3/4".replace("\\t", "\t").replace("\\n", "\n")) \
        == f"Ad\t{long}\nB\t{twin}\nC\thttps://a.com/b ve/veya 3/4"
    cells = webpage.in_cells(f"Ad\tLink\nX\t{long}\nBak: {long}", True)
    assert cells.startswith('Ad\tLink\nX\t=KÖPRÜ("' + long + '"') and cells.endswith('"Aç")\nBak: ' + long)


def test_only_a_wish_to_make_something_wakes_its_writer():
    from winapps import fold

    from bridge import MAKES
    for text in ("bana neon bir uzay oyunu yap, gemi meteorları vursun", "Bir pomodoro sayacı hazırlar mısın", "make me a snake game",
                 "güneş sistemi simülasyonu yap", "kahve dükkanım için web sitesi tasarla"):
        assert MAKES.search(fold(text)), text
    for text in ("Toprak'a akşam geliyor musun yaz", "toplantı saatini not defterine yaz", "bu oyunu kapat", "bu sayfadaki numaraları yaz",
                 "chrome uygulamasını aç", "Trendyol'da kulaklık bul, excel tablosu yap"):
        assert not MAKES.search(fold(text)), text


def test_a_page_that_tells_its_text_late_is_asked_again(monkeypatch):
    import webpage
    answers = [{}, {}, {"url": "http://a.com/x", "title": "X", "text": "Toplantı 15.30'da", "links": []}]
    monkeypatch.setattr(webpage, "browser", lambda: 1)
    monkeypatch.setattr(webpage, "snapshot", lambda hwnd, timeout_s=4: answers.pop(0) if len(answers) > 1 else answers[0])
    assert "15.30" in webpage.read(None, set(), lambda: False)
    answers[:] = [{}]
    monkeypatch.setattr(webpage, "TREE_S", .2)
    with pytest.raises(OSError):
        webpage.read(None, set(), lambda: False)


def test_a_page_goes_on_while_the_user_speaks_and_ends_when_stopped(tmp_path, monkeypatch):
    import maker
    monkeypatch.setattr(maker, "folder", lambda: str(tmp_path))
    monkeypatch.setattr(maker, "TRIAL_S", 0)
    monkeypatch.setattr(maker, "PORT", 0)
    monkeypatch.setattr(maker, "_last", None)
    monkeypatch.setattr(maker, "_making", None)

    class Slow:
        async def stream(self, messages, images=(), max_tokens=0):
            change = messages[1].content.startswith("CHANGE")
            for piece in ["<<<<\n<p>1</p>\n====\n<p>2</p>\n>>>>"] if change else ["<!DOCTYPE html><html>\n", "<p>1</p>\n", "</html>"]:
                yield piece
                await asyncio.sleep(.05)

    async def talk(spoken_to):
        make, change = (maker.LINE.fullmatch(t) for t in ("make page Oyun: x", "change page daha hızlı"))
        work = asyncio.ensure_future(maker.run(make, "x", Slow(), lambda n: None, lambda url: None, lambda: spoken_to))
        await asyncio.sleep(.06)
        work.cancel()
        await asyncio.wait({work})
        if spoken_to:
            await maker.run(change, "daha hızlı", Slow(), lambda n: None, lambda url: None)
        else:
            await asyncio.wait({maker._making})
    asyncio.run(talk(True))
    assert "<p>2</p>" in (tmp_path / "oyun.html").read_text(encoding="utf-8")
    monkeypatch.setattr(maker, "_making", None)
    asyncio.run(talk(False))
    assert len(list(tmp_path.glob("*.html"))) == 1  # stopped: nothing half written is kept


def test_a_wait_tells_whether_anything_changed():
    from types import SimpleNamespace

    from bridge import until_change

    class Ring:
        seq = 5

        def __init__(self, frames):
            self.frames = frames

        async def wait_for(self, fits, timeout, poll=None):
            return next((f for f in self.frames if fits(f)), None)
    frame = lambda seq, changed: SimpleNamespace(seq=seq, changed=changed)  # noqa: E731
    assert asyncio.run(until_change(Ring([frame(4, True), frame(5, True)]), 4, .1)) is True
    assert asyncio.run(until_change(Ring([frame(4, True), frame(5, False)]), 4, .1)) is False


def test_a_video_broken_off_leaves_no_half_file(tmp_path, monkeypatch):
    import threading

    import video
    if not video.EXE.exists():
        pytest.skip("the video helper is not built")
    from PIL import Image
    for n in range(3):
        Image.new("RGB", (1280, 720), (90 * n, 60, 120)).save(tmp_path / f"{n}.jpg")
    line = video.LINE.fullmatch("edit " + " | ".join(str(tmp_path / f"{n}.jpg") for n in range(3)) + " > video, 20 seconds each")
    begun = threading.Event()
    ended = []

    def work():
        try:
            ended.append(video.do(line, lambda p: begun.set()))
        except OSError as exc:
            ended.append(exc)
    thread = threading.Thread(target=work)
    thread.start()
    begun.wait(20)
    video.stop()
    thread.join(20)
    assert isinstance(ended[0], OSError) and not list(tmp_path.glob("*.mp4"))


def test_the_long_rules_go_only_with_what_they_are_about():
    from winapps import fold

    from bridge import EDITING, MADE, MAKES, MAKING, OWN_LINES, PICTURES, planner_prompt
    system = planner_prompt()
    assert OWN_LINES in system and EDITING not in system and MAKING not in system
    for text in ("son fotoğrafımı sinema gibi yap", "bu videonun sessiz yerlerini kes", "masaüstündeki ben.jpg'nin arka planını sil",
                 "üç resimden kolaj yap"):
        assert PICTURES.search(fold(text)), text
    for text in ("bana uzay oyunu yap", "kahve dükkanım için web sitesi tasarla", "pomodoro sayacı lazım", "doğum günü davetiyesi istiyorum",
                 "bana doğum günü için neşeli bir şey hazırla, üzerinde Ayşe yazsın"):
        assert MAKES.search(fold(text)) or MADE.search(fold(text)), text
    for text in ("bu sayfadaki toplantı saatini not defterine yaz", "Hesap Makinesi'nde 48 çarpı 25'i hesapla", "Toprak'ı aç",
                 "en ucuz 5 kulaklığı bul, excel tablosu yap", "sesi 40 yap", "kahve hakkında sunum hazırla", "masaüstünde Tatil klasörü oluştur"):
        assert not (PICTURES.search(fold(text)) or MAKES.search(fold(text)) or MADE.search(fold(text))), text


def test_the_next_look_is_from_after_a_dialog_has_closed():
    from types import SimpleNamespace

    from bridge import shown_since

    async def look():
        old, ring = SimpleNamespace(t=1.0, meta={}), SimpleNamespace()
        ring.newest = lambda: old
        wait = asyncio.ensure_future(shown_since(ring, 2.0, 5))
        await asyncio.sleep(.05)
        assert not wait.done()  # the picture is from before
        old.meta["verified_t"] = 2.1  # looked at again: the screen is still the same
        await asyncio.wait_for(wait, 1)
    asyncio.run(look())


def test_a_search_on_the_site_in_front_is_known_from_the_sentence():
    import winapps
    from bridge import FINDS, ON_SITE

    def seeks(text):
        said = winapps.fold(text)
        return bool(ON_SITE.search(said) and FINDS.search(said))
    for text in ("bu sitede mavi termosu bul, fiyatı ne kadar?", "şu mağazada en ucuz termos hangisi", "bu sitede kablosuz kulaklık var mı",
                 "sitenin içinde iletişim numarasını bul", "find the return policy on this site"):
        assert seeks(text), text
    for text in ("bu siteyi kapat", "bu siteyi Türkçeye çevir", "Trendyol'da en ucuz kulaklığı bul", "bu sitede aşağı kaydır", "bana bir mağaza sitesi yap"):
        assert not seeks(text), text


def test_a_press_where_the_pill_lies_goes_to_the_window_under_it(monkeypatch):
    import tkinter

    import winapps
    root = tkinter.Tk()
    try:
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry("80x40+4+300")
        root.update()
        at = winapps.user32.WindowFromPoint(winapps.wintypes.POINT(40, 320))

        def open_():
            root.update()
            return bool(winapps.user32.GetWindowLongW(at, winapps.GWL_EXSTYLE) & winapps.WS_EX_TRANSPARENT)
        winapps.let_through(40, 320)
        assert not open_()  # another program's window stays as it is
        monkeypatch.setattr(winapps, "_exe", lambda pid: winapps.OURS)
        winapps.let_through(40, 320)
        assert open_()
        end = time.monotonic() + 3
        while open_() and time.monotonic() < end:
            time.sleep(.02)
        assert not open_()  # and it can be pressed by the user again
    finally:
        root.destroy()


def test_the_mouse_waits_until_chrome_has_done_with_the_finger(monkeypatch):
    import keys
    import winapps
    from freefall.act.events import OSEvent
    slept, sent, typist = [], [], keys.Typist()
    monkeypatch.setattr(keys.WindowsBackend, "post", lambda self, e: sent.append(e.kind))
    monkeypatch.setattr(keys.time, "sleep", slept.append)
    monkeypatch.setattr(winapps, "let_through", lambda x, y: False)
    monkeypatch.setattr(keys.interrupt_win, "tapped_at", time.monotonic())
    monkeypatch.setattr(winapps, "_class", lambda hwnd: "Notepad")
    typist.post(OSEvent("mouse_down", 5, 5))
    assert not slept
    monkeypatch.setattr(winapps, "_class", lambda hwnd: "Chrome_WidgetWin_1")
    typist.post(OSEvent("mouse_down", 5, 5))
    assert len(slept) == 1 and .4 < slept[0] <= keys.TOUCHED_S and sent == ["mouse_down"] * 2
    monkeypatch.setattr(keys.interrupt_win, "tapped_at", time.monotonic() - 1)
    typist.post(OSEvent("mouse_down", 5, 5))
    assert len(slept) == 1


def _page(*blocks, ground="#ffffff"):
    """A screenshot with something busy in these places."""
    import io

    from PIL import Image, ImageDraw
    shot = Image.new("RGB", (1280, 720), ground)
    d = ImageDraw.Draw(shot)
    for x, y, w, h in blocks:
        for k in range(0, h, 12):
            d.text((x, y + k), "soru metni " * (w // 60), fill="#202020")
    out = io.BytesIO()
    shot.save(out, "JPEG", quality=80)
    return out.getvalue()


def test_lesson_lines_reach_the_board():
    from freefall.commands import parse_line
    for line in ("board x -4 4 y -2 2", "board blank x 0 4 y 0 3", 'plot sin(x) "y = sin x" blue', 'explain "Sinüs karşı bölü hipotenüs." red'):
        cmd = parse_line(line)
        assert (cmd.verb, cmd.args["lesson"]) == ("text", line)
    assert parse_line('type "explain this"').verb == "type" and parse_line("Explain the plot to me") is None


def test_formulas_as_people_write_them():
    import math

    from board import formula, number
    assert formula("2x^2 - 3(x+1)")(2) == -1 and formula("|x|")(-3) == 3 and formula("x²")(3) == 9
    assert abs(formula("sin(30deg)")(0) - .5) < 1e-9 and abs(number("3pi/2") - 4.712389) < 1e-5 and abs(number("sqrt(3)/2") - .8660254) < 1e-6
    assert formula("1/x")(0) is None and formula("sqrt(x)")(-1) is None and formula("tan(x)")(math.pi / 4)
    for bad in ("__import__('os')", "x.real", "print(1)", "sin(", "y+1"):
        with pytest.raises(ValueError):
            formula(bad)


def test_a_lesson_goes_where_the_screen_is_empty():
    import board
    size = (1280, 720)
    words = (40, 90, 420, 560)
    b, out = board.do("board blank x 0 4 y 0 3", None, _page(words), size, [(470, 10, 340, 40)])
    sheet = out[0][1]
    assert out[0][0] == "sheet" and sheet["calm"] and sheet["ground"] == "#ffffff" and sheet["x"] >= 425 and sheet["y"] >= 50
    # A right triangle keeps its shape, inside its place; its angle is a little square, and the label finds a free place.
    (_, tri), = board.do("plot triangle 0 0 4 0 4 3", b, b"", size)[1]
    p = tri["lines"][0]["pts"]
    assert p[0] == p[-1] and abs((p[1][0] - p[0][0]) / 4 - (p[1][1] - p[2][1]) / 3) < .2
    x, y, w, h = b.figure
    assert all(x <= a <= x + w and y <= c <= y + h for a, c in p)
    (_, right), = board.do('plot angle 0 0 4 0 4 3 "90°"', b, b"", size)[1]
    assert len(right["lines"][0]["pts"]) == 3 and not right["notes"]
    first = board.do('plot line 4 0 4 3 "h = ?" green', b, b"", size)[1][0][1]["notes"][0]
    again = board.do('plot line 4 3 4 0 "3 cm" red', b, b"", size)[1][0][1]["notes"][0]
    assert first["of"] == again["of"]  # the new name of the same side takes the place of the old one
    # Sentences need no board; a second one goes under the first in the same place.
    b, out = board.do('explain "Birinci adım." red', None, _page(words), size)
    assert [v for v, _ in out] == ["sheet", "explain"] and out[1][1] == dict(text="Birinci adım.", color="red")
    assert [v for v, _ in board.do('explain "İkinci adım."', b, _page(words), size)[1]] == ["explain"]
    # No room anywhere: a sheet of its own, away from what is marked.
    mark = (800, 100, 300, 200)
    full = board.do("board x -2 2 y -1 4", None, _page((0, 0, 1280, 720)), size, [mark])[1][0][1]
    assert not full["calm"] and not (full["x"] < 1100 and 800 < full["x"] + full["w"] and full["y"] < 300 and 100 < full["y"] + full["h"])
    with pytest.raises(ValueError):
        board.do("plot sin(x)", None, _page(), size)


def test_a_curve_is_cut_where_the_board_ends_and_where_it_jumps():
    import board
    b, out = board.do("board x -pi 2*pi y -1.5 1.5", None, _page(), (1280, 720))
    assert {"π", "π/2", "-π/2"} <= {n["text"] for n in out[1][1]["notes"]}
    x, y, w, h = b.figure
    tangent = board.do("plot tan(x)", b, b"", (1280, 720))[1][0][1]["lines"]
    assert len(tangent) == 4 and all(y <= p[1] <= y + h for run in tangent for p in run["pts"])
    assert len(board.do('plot y = sin x "sinüs"'.replace("sin x", "sin(x)"), b, b"", (1280, 720))[1][0][1]["lines"]) == 1


def test_the_robot_game_is_known_by_its_site():
    import bridge
    from winapps import fold
    for text in ("neal.fun sitesindeki robot testini benim yerime yap", "robot testini çöz, neal.fun'da", "I'm not a robot oyununu oyna"):
        assert bridge.ROBOT_GAME_ASKED.search(fold(text)), text
    for text in ("robot testini yap", "neal.fun'ı aç", "siteye girerken çıkan captcha'yı çöz"):
        assert not bridge.ROBOT_GAME_ASKED.search(fold(text)), text
    assert "neal.fun" in bridge.ROBOT_GAME and "another site stays the user's" in bridge.ROBOT_GAME


def test_only_hard_things_go_to_the_strong_model(monkeypatch):
    import strong
    from winapps import fold
    monkeypatch.setattr(strong, "_until", 0.0)
    for text in ("bu soruyu çözemedim bunda bana yardım eder misin", "şu soruyu çizerek anlat", "bana türevi öğret", "fotosentezi anlat",
                 "bu denklemi çöz", "bu sorunun çözümünü göster", "hatamı anlamadım bu soruda", "explain the unit circle"):
        assert strong.wanted(fold(text)), text
    for text in ("Chrome'u aç", "bu sayfayı anlat", "bu resimde anahtar nerede", "sesi 40 yap", "bu makaleyi açıkla", "anneme akşam geliyorum yaz",
                 "şemsiyeyi bul çizerek göster", "çizgi film aç", "peki yarın hava nasıl", "ekran çözünürlüğünü söyle", "yazıcı sorununu çöz", "bu hatayı çözer misin", "bu sudokuyu çöz", "zip dosyasını çöz", "bu cümlenin altını çiz",
                 "Paint'te bir kedi çiz", "bana bir ev çizer misin"):  # the picture is the strong model's, the task around it is not
        assert not strong.wanted(fold(text)), text
    # What is said next about the lesson, for a while; the rest is the daily model's again.
    monkeypatch.setattr(strong, "_until", time.monotonic() + 60)
    assert strong.wanted(fold("peki neden üçüncü bölgede")) and not strong.wanted(fold("Spotify'ı aç"))
    daily = type("P", (), dict(name="claude-cli:claude-haiku-5-5"))
    assert strong.name(daily) == strong.MODEL
    monkeypatch.setattr(strong, "leave", lambda: None)
    monkeypatch.setattr(strong, "_out", 0.0)
    strong.failed()
    assert strong.name(daily) == daily.name  # it did not answer: the daily one for a while
    assert strong.name(type("P", (), dict(name="chatgpt:gpt-6.1-terra"))) == "chatgpt:gpt-6.1-terra"


def test_a_colour_is_taken_from_the_palette_and_not_from_the_title_bar(monkeypatch):
    import mss
    import pen
    from PIL import Image, ImageDraw
    wide, high = 1366, 140
    window = Image.new("RGB", (wide, high), "#f5f6f7")
    d = ImageDraw.Draw(window)
    d.rectangle((0, 0, wide, 30), fill="white")  # the title bar, with the button that closes the window at its end
    d.rectangle((1330, 8, 1345, 22), fill="black")
    d.rectangle((700, 60, 730, 90), fill=pen.COLOURS["red"])  # the colour in use
    twenty = list(pen.COLOURS)[:20]
    at = {name: (800 + n % 10 * 22, 58 + n // 10 * 22) for n, name in enumerate(twenty)}
    for name, (x, y) in at.items():
        d.rectangle((x, y, x + 17, y + 17), fill=pen.COLOURS[name])

    class Screen:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def grab(self, box):
            return type("Shot", (), dict(raw=window.convert("RGBA").tobytes("raw", "BGRA"), width=wide, height=high))
    monkeypatch.setattr(mss, "MSS", Screen)
    for name, (x, y) in at.items():
        px, py = pen.swatch(pen.COLOURS[name], (0, 0, wide, high))
        assert x <= px <= x + 17 and y <= py <= y + 17, name
    d.rectangle((790, 50, 1030, 110), fill="#f5f6f7")  # a narrow window folds the palette away
    assert pen.swatch(pen.COLOURS["white"], (0, 0, wide, high)) is None


def test_a_canvas_up_to_the_edge_of_the_screen():
    import pen
    from freefall.act.mapping import Mapping
    m = Mapping(origin_x=0, origin_y=0, width_pt=1366, height_pt=768, shot_w=1280, shot_h=720)
    assert pen.shown((5, 144, 1366, 702), m) == (4, 135, 1279, 657)
    assert pen.shown((-200, 144, 1500, 900), m) == (0, 135, 1279, 719)  # a window partly beside the screen


def _model(asks, *replies):
    """A writer that says these, one after the other."""
    class Model:
        name = "x"

        async def stream(self, messages, images=(), max_tokens=0):
            asks.append((messages[-1].content, len(images)))
            yield replies[len(asks) - 1]
    return Model()


def test_a_picture_is_one_line_and_a_shape_is_none():
    import art
    import strong
    from freefall.commands import parse_line
    from winapps import fold
    for line, here, box in (('picture "bir kedi, pencerede"', None, None), ('picture here "logo"', "here", None),
                            ('picture here 32x32 "kalp"', "here 32x32", None), ('picture by hand 10 20 300 400 "ev"', None, "10 20 300 400")):
        wish = art.LINE.fullmatch(parse_line(line).args["text"])
        assert (wish["verb"], wish["here"], wish["box"]) == ("draw", here, box), line
    assert art.LINE.fullmatch(parse_line('change picture "şapka ekle"').args["text"])["verb"] == "change"
    for text, shape in (("Paint'te bir kedi çiz", False), ("kırmızı dolu bir daire çiz", True), ("altına mavi bir çizgi çek ve ev çiz", True)):
        assert strong.DRAWS.search(fold(text)) and bool(strong.SHAPE.search(fold(text))) == shape, text
    assert art.begun("Tabii!\n<svg viewBox='0 0 9 9'>\n<path d='M0 0'/>\n<circle cx='") == "<svg viewBox='0 0 9 9'>\n<path d='M0 0'/>"
    assert art.slim([(0, 0), (1, 0), (2, 0), (3, 0), (3, 5)]) == [(0, 0), (3, 0), (3, 5)]


def test_what_somebody_else_drew_is_kept_under_the_picture(tmp_path, monkeypatch):
    import art
    import maker
    from PIL import Image
    monkeypatch.setattr(maker, "folder", lambda: str(tmp_path))
    monkeypatch.setattr(art, "_last", None)
    shown, asks = [], []

    def picture(svg, size, under=None):
        shown.append((svg, size, under))
        return Image.effect_noise(size, 90).convert("RGBA")
    monkeypatch.setattr(art._easel, "picture", picture)

    class Board:
        grows, pixels, whole, there, mine = False, None, True, None, False

        def place(self):
            return 0, 0, 1000, 500

        def shows(self, last):
            return bool(last) and self.mine

        def now(self):
            return self.there

        def put(self, image, last):
            return True
    first, board = '<svg viewBox="0 0 1000 500">\n<path d="M1 1"/>\n</svg>', Board()

    def draw(line, reply):
        return asyncio.run(art.run(art.LINE.fullmatch(line), "çiz", _model(asks, *[None] * len(asks), reply), board))
    assert "finished" in draw("draw picture kedi", first) and asks[-1][0].startswith("DRAW, W=1000 H=500") and board.whole
    assert {p.suffix for p in (tmp_path / "Resimler").iterdir()} == {".png", ".svg"}
    # Its own picture is changed by a piece of it.
    board.mine = True
    draw("change picture şapka", '<<<<\n<path d="M1 1"/>\n====\n<path d="M1 1"/>\n<path d="M2 2"/>\n>>>>')
    assert asks[-1][0].startswith("CHANGE") and asks[-1][1] == 1 and "M2 2" in shown[-1][0]
    # What the user drew stays: also when a whole new picture was asked for, and all of it, not only what shows.
    board.mine, board.there = False, Image.new("RGB", (400, 300), "red")
    for line in ("draw picture çiçek", "change picture çiçek ekle"):
        board.whole = True
        draw(line, first)
        assert asks[-1][0].startswith("ADD, W=1000 H=750") and shown[-1][1] == (400, 300) and shown[-1][2].startswith("data:image/png") and not board.whole
    board.there, board.pixels = None, (32, 32)
    draw("draw picture here 32x32 kalp", first)
    assert asks[-1][0].startswith("PIXEL ART, W=32 H=32") and shown[-1][1] == (32, 32)


def test_names_inside_a_picture_do_not_disturb_the_easel(tmp_path, monkeypatch):
    import art
    import ear
    if not ear.browser():
        pytest.skip("no Chrome or Edge")
    monkeypatch.setattr(art, "PROFILE", tmp_path / "easel")
    easel = art.Easel()
    petals = '<svg viewBox="0 0 100 100"><path id="p" d="M10 10H90"/><path id="p" d="M10 50H90" stroke="red"/><rect width="40" height="40" fill="lime"/></svg>'
    try:
        for _ in range(2):
            assert easel.picture(petals, (200, 100)).getpixel((20, 5)) == (0, 255, 0, 255)
        assert len(easel.lines(petals, (200, 100))) == 3
    finally:
        easel.close()


def test_the_canvas_ends_where_the_ground_begins(monkeypatch):
    import mss
    import pen
    import winapps
    from PIL import Image, ImageDraw
    wide, high = 900, 500
    view = Image.new("RGB", (wide, high), (200, 209, 225))
    d = ImageDraw.Draw(view)
    d.rectangle((pen.MARGIN, pen.MARGIN, 700, 400), fill="white")
    d.rectangle((pen.MARGIN, 60, 700, 300), fill=(200, 210, 226))  # a pale sky up to the edge, of the ground's own colour
    d.rectangle((703, 198, 707, 202), fill="white")  # a grip

    class Screen:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def grab(self, box):
            return type("Shot", (), dict(raw=view.convert("RGBA").tobytes("raw", "BGRA"), width=wide, height=high))

    class User:
        FindWindowExW = staticmethod(lambda *_: 7)

        @staticmethod
        def GetClientRect(_, size):
            size._obj.right, size._obj.bottom = wide, high
    monkeypatch.setattr(mss, "MSS", Screen)
    monkeypatch.setattr(winapps, "user32", User)
    monkeypatch.setattr(winapps, "_class", lambda _: "MSPaintApp")
    monkeypatch.setattr(winapps, "rect", lambda _: (10, 100, 10 + wide, 100 + high))
    left, top, right, bottom = pen.canvas(1)
    assert (left, top) == (10 + pen.MARGIN, 100 + pen.MARGIN) and abs(right - 711) <= 1 and abs(bottom - 501) <= 1


def test_notes_become_midi_files(tmp_path, monkeypatch):
    import maker
    import music
    from freefall.commands import parse_line
    monkeypatch.setattr(maker, "folder", lambda: str(tmp_path))
    monkeypatch.setattr(music, "_last", None)
    piece = "tempo 140\nkey F minor\ntrack Drums drums\n0 4 x2: 36 0 .5 118, 42 .5 .25 70, zz 1 1 1\ntrack Bells 14\n0 8: C4 0 4 90, C4 2 4 80, F#5 7 1 300\nend"
    tempo, parts = music.notes(piece)
    assert tempo == 140 and [(n, p, len(x)) for n, p, x in parts] == [("Drums", None, 4), ("Bells", 14, 3)]
    assert music.pitch("C4") == 60 and music.pitch("Bb3") == 58 and parts[1][2][2][3] == 127
    raw = music.midi(tempo, parts)
    assert raw[:14] == b"MThd\0\0\0\x06\0\x01\0\x03\x01\xe0" and raw.count(b"MTrk") == 3 and raw.endswith(b"\0\xff\x2f\0")
    # The same key again: let go before it is struck the second time.
    on, off = bytes((0x91, 60, 80)), bytes((0x81, 60, 0))  # the second channel
    assert raw.index(off) < raw.index(on)
    asks = []

    def write(line, reply, program="fl64.exe"):
        wish = music.LINE.fullmatch(parse_line(line).args["text"])
        return asyncio.run(music.run(wish, "beat yap", _model(asks, *[None] * len(asks), reply), program))
    done = write('music "Karanlık trap, 140 bpm"', piece)
    base = tmp_path / "Müzik" / "karanlik-trap"
    assert sorted(p.name for p in base.iterdir()) == ["1-drums.mid", "2-bells.mid", "karanlik-trap.mid", "notalar.txt"]
    assert "Import" in done and "tempo to 140" in done
    done = write('change music "daha yavaş"', "<<<<\ntempo 140\n====\ntempo 90\n>>>>", "notepad.exe")
    assert "tempo 90" in done and "No music program" in done and (tmp_path / "Müzik" / "karanlik-trap-2" / "karanlik-trap.mid").exists()
    with pytest.raises(OSError):
        write('music "x"', "Üzgünüm, yapamam.")


def test_programs_that_draw_their_own_controls_are_known(monkeypatch):
    import apps
    from winapps import fold
    front, few = {"exe": "x"}, {"els": [1] * 8}
    monkeypatch.setattr(apps, "exe", lambda _: front["exe"])
    monkeypatch.setattr(apps, "whole_screen", lambda _: False)

    def told(exe, said, reply=few):
        async def ask():
            early = asyncio.get_running_loop().create_future()
            if reply:
                early.set_result((1, reply))
            return await apps.guide(1, fold(said), early)
        front["exe"] = exe
        return asyncio.run(ask())
    assert told("fl64.exe", "bir bas ekle") == [apps.WORKSHOP, apps.FL_KEYS, apps.MUSIC]
    monkeypatch.setattr(apps.winapps, "windows", lambda: [(1, "Google", "chrome.exe", 2)])
    for said in ("FL Studio'da yeni bir kalıp aç", "fl studioda tempoyu 90 yap", "FL Studio'yu aç ve kanal ekle"):
        assert told("explorer.exe", said)[:2] == [apps.WORKSHOP, apps.FL_KEYS], said
    # Opening it, asking about it and hearing music stay the daily model's.
    for said in ("FL Studio'yu aç", "unity ne demek", "blender indir", "Spotify'da lofi müzik çal", "bir piyano parçası çal", "trap beat çal"):
        assert told("chrome.exe", said) == [], said
    monkeypatch.setattr(apps.winapps, "windows", lambda: [(1, "a", "Blender.exe", 2)])
    assert told("chrome.exe", "blender'a dön ve küpü sil") == [apps.WORKSHOP]
    assert told("blender.exe", "bir küp ekle") == [apps.WORKSHOP] == told("unknown.exe", "kaydet")
    assert told("chrome.exe", "bana bir trap beat yap") == [apps.MUSIC]
    # The daily ones, one that tells of its controls, one that has not answered in time.
    assert told("chrome.exe", "sesi aç") == told("mspaint.exe", "kaydet") == told("unknown.exe", "kaydet", {"els": [1] * 40}) == told("unknown.exe", "kaydet", None) == []


def test_chess_online_is_a_private_game(monkeypatch):
    import bridge
    from winapps import fold
    for text in ("ben telefondan gireceğim sen bilgisayardan satranç oyna", "online satranç maçı aç", "satrançta bana karşı oyna", "play chess with me"):
        assert bridge.ONLINE_CHESS.search(fold(text)), text
    for text in ("satranç oyna", "online film aç", "satranç nasıl oynanır"):
        assert not bridge.ONLINE_CHESS.search(fold(text)), text


def test_the_chess_room_plays_until_the_other_one_leaves(tmp_path, monkeypatch):
    import json
    import chess_play
    import httpx
    import websockets.sync.client as sockets
    monkeypatch.setattr(chess_play, "KEPT", tmp_path / "room.json")
    monkeypatch.setattr(chess_play, "_room", None)
    room = dict(Version=1, Viewer="k", Stage="waiting", CurrentGameId="g1", Members=[dict(Id="k", NickName="Kuzgun")])
    acts, moves, told, ended = [], [], [], threading.Event()

    class Reply:
        status_code, text = 200, f'<input name="{chess_play.TOKEN.strip()}" value="abc">'

        def __init__(self, url=""):
            self.url = httpx.URL("https://x" + url)

        def raise_for_status(self):
            return self

        def json(self):
            return json.loads(json.dumps(room))

    class Web:
        def __init__(self, **_):
            self.cookies = httpx.Cookies({"a": "b"})

        def get(self, path):
            return Reply(path)

        def post(self, path, data=None, headers=None):
            if path == "/rooms/create":
                return Reply("/rooms/77")
            if path.endswith("/action"):
                acts.append({k: v for k, v in data.items() if k in ("Kind", "Target", "Seat", "Public")})
                if data["Kind"] == "start":
                    room["Stage"] = "playing"
            return Reply(path)

    class Line:
        def __init__(self, *_, **__):
            self.states = [dict(Moves=[], WhiteId="a", Position="p0", Game=dict(Ended=False, Turn="w")),
                           dict(State=dict(Moves=["e4"], WhiteId="a", Position="p1", Game=dict(Ended=False, Turn="b"))),
                           dict(Moves=["e4"], WhiteId="a", Position="p1", Game=dict(Ended=False, Turn="b")),  # told once more: not played twice
                           dict(Moves=["e4", "e5"], WhiteId="a", Position="p2", EndReason="Resigned", Game=dict(Ended=True, Turn="w", Won=dict(AsChar="b")))]

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def recv(self, timeout):
            return json.dumps(self.states.pop(0))

        def send(self, text):
            moves.append(json.loads(text)["Move"])

    class Engine:
        def answer(self, position):
            return "best of " + position

        def close(self):
            ended.set()

    def tell(text):
        told.append(text)
        if "Pes" in text:
            room["Stage"] = "finished"
    monkeypatch.setattr(httpx, "Client", Web)
    monkeypatch.setattr(sockets, "connect", Line)
    monkeypatch.setattr(chess_play, "Engine", Engine)
    link = chess_play.invite(tell)
    assert link.endswith("/rooms/77") and chess_play.invite(tell) == link  # the same room while it is open
    room["Members"].append(dict(Id="a", NickName="Ali"))
    end = time.monotonic() + 8
    while len(told) < 2 and time.monotonic() < end:
        time.sleep(.05)
    assert told == ["Ali geldi, satranç başladı.", "Pes ettin, satrancı kazandım."] and moves == ["best of p1"]
    assert dict(Kind="move", Target="a", Seat="white") in acts and dict(Kind="move", Target="k", Seat="black") in acts
    assert acts[0]["Kind"] == "settings" and acts[0]["Public"] is False
    assert chess_play.leave() and ended.wait(5) and not chess_play.KEPT.exists() and not chess_play.leave()


def test_it_talks_as_the_user_does(monkeypatch, tmp_path):
    import bridge
    import tone
    monkeypatch.setattr(tone, "FILE", tmp_path / "tone.json")
    for said, way in {"sesi kıs": None, "Kral Şakir izle": None, "aksiyon filmi bul": None, "canımı sıktı bu program": None, "sıkıştır şu dosyayı": None,
                      "götürü usulü ne demek": None, "ya da bunu yap": None, "kamyon resmi": None, "Can you open chrome": None, "oğlum için oyun yap": None,
                      "AGA SESİ KIS": tone.STREET, "istiyon mu": tone.STREET, "sesi aç kral": tone.STREET, "bi mail yazıcam": tone.WARM,
                      "amk bilgisayarı yine kasıyo": tone.ROUGH, "SİKTİR": tone.ROUGH, "sesi kısar mısınız": tone.POLITE}.items():
        assert tone.mark(said) == way, said
    assert tone.of("chrome aç") == (tone.PLAIN, "") and tone.hint(*tone.of("chrome aç")) is None  # nothing is told where nothing is known
    # What is quoted is written for somebody else.
    assert tone.of('anneme "naber lan" yaz') == (tone.PLAIN, "")
    assert tone.of("lan şu sesi kıs amk kanka") == (tone.ROUGH, "kanka")
    assert '"kanka" for the user' in tone.hint(*tone.of("lan bak kanka"))
    # The next day, and without a word of that kind: still the same friend, no longer angry.
    tone.of("amk")
    assert tone.of("chrome aç") == (tone.STREET, "kanka")
    assert tone.of("sekmeyi kapat", ["Rica etsem saati söyler misiniz"])[0] == tone.POLITE
    tone.FILE.write_text("[1", encoding="utf-8")
    assert tone.of("chrome aç") == (tone.PLAIN, "")
    assert tone.dress("Ses kapatıldı.", tone.PLAIN, "") == "Ses kapatıldı."
    said = {tone.dress("Ses kapatıldı.", tone.STREET, "aga") for _ in range(2)}
    assert said == {"Sesi kapattım aga.", "Sesi kapattım."}
    task = "Önceki konuşma (bağlam):\nKullanıcı: naber moruk\nKuzgun: iyi\n\nYeni istek: chrome aç"
    assert "moruk" in bridge.manner(task)[0]


def test_the_street_is_as_fast(monkeypatch):
    import quick
    here = [("Google Chrome", "x"), ("Chrome", "y")]
    for said in ("aga sesi kıs lan", "kanka şu sesi bi kıs", "chrome aç moruk", "hadi chrome'u kapatsana", "abi saat kaç", "lan sekmeyi kapa",
                 "sesi 40 yap knk", "bi ekran görüntüsü alsana"):
        assert quick.match(said, here), said
    for said in ("su aç", "aga", "lan", "kapat", "aga annemi ara", "bi"):
        assert not quick.match(said, here), said


def test_who_writes_a_joke():
    import bridge
    import winapps
    import strong
    for said, by in {"lan bana küfürlü bi fıkra anlat": 1, "ödevimi yaz": 0, "sevgilime şiir yaz": 1, "bana rap yaz": 1, "tezimi yaz": 0, "raporu yazdır": 0,
                     "tezgahı bul": 0, "instagramda hikaye paylaş": 0, "chrome aç": 0}.items():
        assert strong.wanted(winapps.fold(said)) == bool(by), said
    assert not bridge.EXPLAINS.search("bana bi fikra anlat") and bridge.EXPLAINS.search("bana turevi anlat")


def test_it_does_not_lecture():
    import bridge
    rules = bridge.planner_prompt()
    assert bridge.WILLING in rules and rules.index(bridge.STAY_DONE) < rules.index(bridge.WILLING)
    assert "real harm to somebody else" in bridge.WILLING


def test_care_of_the_pc(monkeypatch, tmp_path):
    import subprocess
    import winreg
    import bridge
    import doctor
    import winapps
    from freefall.commands import parse_line
    for line, asked in {'uninstall "Candy Crush"': "care uninstall Candy Crush", 'startup off "Discord"': "care startup off Discord", 'stop program "chrome"': "care stop chrome",
                        "clean up": "care clean up", "empty recycle bin": "care empty bin", "wifi password": "care wifi password"}.items():
        assert parse_line(line).args["text"] == asked and doctor.LINE.fullmatch(asked), line
        m = doctor.LINE.fullmatch(asked)
        assert bridge.CARING[(m[1] or m[3] or m[4] or m[5]).lower()]
    # One name, one thing; else the names that there are.
    there = dict.fromkeys(["Google Chrome", "Unity 6000.3.23f1", "Unity 6000.4.6f1", "Unity Hub 3.21.1", "Discord"])
    assert doctor.pick("chrome", there) == "Google Chrome" and doctor.pick("unity hub", there) == "Unity Hub 3.21.1"
    for name, says in (("unity", "several"), ("Zoom", "nothing"), ("", "nothing")):
        with pytest.raises(doctor.Unclear, match=says):
            doctor.pick(name, there)
    inno = {"UninstallString": r'"C:\A b\unins000.exe"', "key": "x_is1"}
    assert doctor.command(inno) == (r"C:\A b\unins000.exe", "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART", True)
    assert doctor.command({"UninstallString": r"C:\Program Files\W\uninstall.exe", "key": "W"}) == (r"C:\Program Files\W\uninstall.exe", "", False)
    msi = "{D1713EC1-4B0C-464C-BBA5-FD550FD5046F}"
    assert doctor.command({"UninstallString": "MsiExec.exe /I" + msi, "WindowsInstaller": 1, "key": msi})[1] == f"/x {msi} /passive /norestart"
    # Leftovers: only what is old, all of it in one folder, and never behind a link.
    old, new, mine = tmp_path / "temp" / "old", tmp_path / "temp" / "new", tmp_path / "mine"
    for folder in (old / "in", new, mine):
        folder.mkdir(parents=True)
    for f in (old / "a.tmp", old / "in" / "b.tmp", new / "c.tmp", tmp_path / "temp" / "d.tmp", mine / "keep.txt"):
        f.write_bytes(b"x" * 1000)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "temp" / "link"), str(mine)], capture_output=True, check=True)
    before = time.time() - 3 * 86400
    real = os.scandir

    class Aged:
        """Windows does not let a test set when a file came to be."""
        def __init__(self, e):
            self.e = e

        def __getattr__(self, name):
            return getattr(self.e, name)

        def stat(self, **k):
            s = self.e.stat(**k)
            return s if "new" in self.e.path else type("S", (), dict(st_mtime=before, st_ctime=before, st_size=s.st_size))
    lstat = os.lstat
    monkeypatch.setattr(doctor.os, "scandir", lambda p: [Aged(e) for e in real(p)])
    monkeypatch.setattr(doctor.os, "lstat", lambda p: lstat(p) if "new" in str(p) else type("S", (), dict(st_mtime=before, st_ctime=before)))
    monkeypatch.setattr(doctor.os, "walk", lambda p: [(d, [], [f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))]) for d in
                                                      ([str(old), str(old / "in")] if str(p) == str(old) else [str(p)])])
    assert doctor.clean([str(tmp_path / "temp")], dry=True) == (3000, 3) and (old / "a.tmp").exists()
    assert doctor.clean([str(tmp_path / "temp")]) == (3000, 3)
    monkeypatch.undo()
    assert not old.exists() and (new / "c.tmp").exists() and (mine / "keep.txt").exists()
    # The switch in Windows' own list, on an entry of this test.
    key, name = r"Software\KuzgunTest", "KuzgunDeneme"
    monkeypatch.setattr(doctor, "RUN", key + r"\Run")
    monkeypatch.setattr(doctor, "APPROVED", key + r"\Approved")
    monkeypatch.setattr(winapps, "start_apps", lambda *a, **k: [])
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, doctor.RUN) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, "x.exe")
        assert doctor.startup()[name][0]
        assert doctor.run(doctor.LINE.fullmatch("care startup off kuzgundeneme")) == f"{name} artık bilgisayarla birlikte başlamayacak."
        assert not doctor.startup()[name][0] and "zaten" in doctor._switch(name, False)
        doctor._switch(name, True)
        assert doctor.startup()[name][0]
    finally:
        for sub in (r"\Approved\Run", r"\Approved", r"\Run", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + sub)
            except OSError:
                pass
    # Ended by force: only that program, and nothing Windows lives on.
    import shutil
    shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), tmp_path / "kuzgunping.exe")  # nobody else runs one of that name
    p = subprocess.Popen([str(tmp_path / "kuzgunping.exe"), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        monkeypatch.setattr(doctor, "os", type("O", (), dict(vars(os), getpid=lambda: -1, getppid=lambda: -1)))
        assert doctor._stop("kuzgunping") == "kuzgunping zorla kapatıldı." and p.wait(5) is not None
    finally:
        p.poll() is None and p.kill()
    for name in ("lsass", "csrss.exe"):
        with pytest.raises(doctor.Unclear, match="Windows"):
            doctor._stop(name)


def test_tasks_at_their_time(monkeypatch, tmp_path):
    from datetime import datetime
    import routines
    from freefall.commands import parse_line
    monkeypatch.setattr(routines, "FILE", tmp_path / "routines.json")
    monkeypatch.setattr(routines, "_wake_for_them", lambda: None)

    def at(text):
        return datetime.fromisoformat("2026-12-" + text)

    def say(line, now="25 01:00"):  # a Friday
        asked = parse_line(line).args["text"]
        return routines.run(routines.LINE.fullmatch(asked), at(now))
    assert say('routine "haberleri bul ve özetle" daily 09:00') == "her gün 09:00: haberleri bul ve özetle"
    assert say('routine "raporu aç" monday, friday 10.30') == "her pazartesi, cuma 10:30: raporu aç"
    assert say('routine "bilgisayarı kapat" at 23:00') == "25.12.2026 23:00: bilgisayarı kapat"
    assert say('routine "su iç de" every 2 hours') == "her 2 saatte bir: su iç de"
    assert say('routine "raporu aç" monday, friday 10:30').startswith("her pazartesi") and len(routines.kept()) == 4  # not twice
    assert say("routine list").count("\n") == 3
    for when, tells in (("weekly monday 10:00", "her pazartesi 10:00"), ("every friday 10:00", "her cuma 10:00"), ("every day at 09:00", "her gün 09:00")):
        assert say(f'routine "zzz" {when}') == tells + ": zzz"
        say('routine off "zzz"')
    assert parse_line('remind "Su iç" every 30 minutes').args["text"] == "routine every 30 minutes | hatırlat: Su iç"
    assert say('remind "Su iç" every hour') == "her 1 saatte bir: Su iç" and routines.kept()[-1]["text"] == "hatırlat: Su iç"
    say("routine off \"her 1 saatte\"")
    # Each comes once at its time, and again at the next.
    assert routines.due(at("25 02:59")) is None
    assert routines.due(at("25 03:00")) == "su iç de" and routines.due(at("25 03:01")) is None
    say('routine off "su iç"')
    assert routines.due(at("25 09:01")) == "haberleri bul ve özetle" and routines.due(at("25 09:02")) is None
    assert routines.due(at("25 11:00")) == "raporu aç" and routines.due(at("26 08:00")) is None  # the PC was off at 23:00: not switched off now
    assert routines.due(at("26 11:59")) == "haberleri bul ve özetle"  # late, but the same morning
    assert routines.due(at("28 16:00")) is None  # too late for both
    assert {r["next"] for r in routines.kept()} == {"2026-12-29T09:00:00", "2027-01-01T10:30:00"}
    for wrong in ('routine "x" daily 25:00', 'routine "x" at 2026-12-01 09:00', 'routine off "zebra"'):
        with pytest.raises(ValueError):
            say(wrong)
    assert not routines.LINE.fullmatch(parse_line('routine "x" sometimes').args["text"])
    script = routines.script(routines.kept(), r"C:\K'x\Kuzgun.exe")
    assert "-DaysOfWeek Monday,Friday -At '10:30'" in script and r"C:\K''x\Kuzgun.exe" in script
    assert say("routine off") == "Bütün zamanlı işler silindi." and say("routine list") == "Kurulu bir zamanlı iş yok."
    assert routines.script([], "x").startswith("Unregister")
    routines.FILE.write_text('[{"text": 1}, 3, {"text": "a", "next": "x"}]', encoding="utf-8")
    assert routines.kept() == [] and routines.due() is None


SLIDES = """Tabii, işte sunum:
```
slides
title Güneş & Rüzgâr <1>
look E07A1F 17324D F4EFE6 FFFFFF 1E2A32 | Georgia | Yok Böyle Font
== cover
# Güneş & "Rüzgâr" <1>
Işığın yolculuğu
picture: a sunny roof
notes: Merhaba.
İkinci satır.
== points
# Başlık
- Birinci **önemli** nokta
- İkinci
== numbers
- %40 :: pay
- 25 yıl :: ömür
== steps
# Adımlar
- Bir :: ilk
- İki :: son
== compare
# İkisi
## Sol
- a
## Sağ
- b
== table
# Tablo
| A | B |
|---|---|
| 1 | 2 |
== quote
> Söz.
Kimin
== close
# Son
end
```"""


def _parts(data):
    import io
    import zipfile
    from xml.etree import ElementTree
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        parts = {n: z.read(n) for n in z.namelist()}
    trees = {n: ElementTree.fromstring(d) for n, d in parts.items() if n.endswith((".xml", ".rels"))}  # each is well-formed
    for name, tree in trees.items():  # and each part that is named is there
        if name.endswith(".rels"):
            base = name.replace("_rels/", "").rpartition("/")[0]
            for tie in tree:
                assert os.path.normpath(os.path.join(base, tie.get("Target"))).replace("\\", "/") in parts, (name, tie.attrib)
    return parts, {n: "".join(t.itertext()) for n, t in trees.items()}


def test_a_presentation_is_a_real_file():
    import papers
    title, ending, data, has = papers.made(papers._bare(SLIDES))
    parts, words = _parts(data)
    assert (title, ending) == ("Güneş & Rüzgâr <1>", ".pptx") and has.startswith("8 slides")
    assert 'Güneş & "Rüzgâr" <1>' in words["ppt/slides/slide1.xml"] and "önemli nokta" in words["ppt/slides/slide2.xml"]
    assert words["ppt/notesSlides/notesSlide1.xml"].endswith("Merhaba.İkinci satır.")
    assert b'typeface="Calibri"' in parts["ppt/theme/theme1.xml"]  # an unknown font is not taken
    with pytest.raises(ValueError):
        papers.made("Üzgünüm, bunu yapamam.")
    # Whatever was chosen, it can be read: white on white, yellow on white.
    import ooxml
    look = papers._look("FFFF00 FFFFFF FFFFFF FFFFFF EEEEEE | Georgia")
    assert ooxml.apart(look["ink"], look["ground"]) >= 7 and ooxml.apart(look["dark"], look["ground"]) >= 7 and ooxml.apart(look["ink"], look["soft"]) >= 7
    # Long words and texts get smaller, and never larger than their field.
    size = papers._fits(["kelime " * 60], 30, 500, 300, ("Calibri", False))
    assert 12 <= size < 30 and papers._tall(["kelime " * 60], size, 500, ("Calibri", False)) <= 300


def test_a_paper_is_a_real_file():
    import papers
    title, ending, data, _ = papers.made("paper\ntitle Ödev\nlook 3F6B4F 21382B EEF3EC FFFFFF 222222 | Cambria | Calibri\ncover Ödev | Biyoloji | [Ad Soyad]\n"
                                         "# Giriş\nMetin **koyu** ve *eğik*; 3 * 4 < 13 & 5.\n- a\n- b\n\n- c\n1. bir\n2. iki\n## Ara\n1. yeniden\n| x | y |\n| 1 |\n> söz\n>> sağ\n---\nend\n")
    parts, words = _parts(data)
    text = parts["word/document.xml"].decode()
    assert ending == ".docx" and "Metin koyu ve eğik; 3 * 4 < 13 & 5." in words["word/document.xml"]
    assert "<w:b/>" in text and "<w:i/>" in text and 'w:numId w:val="2"' in text and 'w:numId w:val="3"' in text  # the second list begins at 1 again


def test_a_table_is_a_real_file():
    import ooxml
    import papers
    title, ending, data, has = papers.made("sheet\ntitle Bütçe\nlook 2E7D6B 1E3A34 EEF5F2 FFFFFF 1F2A28\n== Gelir & Gider\nformats B money, C percent, D date, E text\n"
                                           "| Ad | Tutar | Oran | Gün | Kod |\n| Kira | 15000 | %12,5 | 2027-01-05 | 007 |\n| Su | =IF(B3=\"a;b\";1;2) | =B3/B4 | - | 5 |\n"
                                           "| Bozuk | =SUM(B3 | =Yok!B2 | ='gelir & gider'!B3 | |\ntotal | Toplam | =SUM(B3:B5) | | | |\n"
                                           "chart bar | Tutarlar | A3:A5 | B3:B5\nchart pie | Yok | x | y\nend\n")
    parts, _ = _parts(data)
    sheet = parts["xl/worksheets/sheet1.xml"].decode()
    assert ending == ".xlsx" and has == 'sheets "Gelir & Gider" (4 rows)' and 'name="Gelir &amp; Gider"' in parts["xl/workbook.xml"].decode()
    assert "<v>15000</v>" in sheet and "<v>0.125</v>" in sheet and "<v>46392</v>" in sheet and ">007</t>" in sheet
    assert '<f>IF(B3="a;b",1,2)</f>' in sheet and "<f>'gelir &amp; gider'!B3</f>" in sheet
    assert "<f>SUM(B3</f>" not in sheet and "<f>Yok!B2</f>" not in sheet  # such a file Excel would want to repair
    assert "'Gelir &amp; Gider'!$B$3:$B$5" in parts["xl/charts/chart1.xml"].decode() and "xl/charts/chart2.xml" not in parts
    assert ooxml.letter(0) == "A" and ooxml.letter(27) == "AB"


def test_a_document_is_asked_for_in_one_line(monkeypatch, tmp_path):
    import asyncio
    import papers
    import strong
    import winapps
    from freefall.commands import parse_line
    asked = parse_line('document "8 slaytlık \\"kahve\\" sunumu"').args["text"]
    assert papers.LINE.fullmatch(asked)[1] == "write" and "kahve" in asked
    for line in ("document", "music", "picture", "change picture", "make", "remind"):  # a wish may be told at length
        assert parse_line(f'{line} "{"uzun bir tarif, " * 40}"' + " in 5" * (line == "remind")).args["text"].count("tarif") == 40, line
    assert parse_line(f'routine "{"uzun bir tarif, " * 30}" daily 09:00').args["text"].count("tarif") == 30
    assert parse_line('change document "bir slayt daha"').args["text"] == "change document bir slayt daha"
    for text, wanted in {"güneş hakkında sunum hazırla": True, "ödevimi yap": True, "izin dilekçesi yaz": True, "excelde bütçe tablosu yap": True,
                         "sunumu kapat": False, "raporu aç": False, "anneme mesaj yaz": False, "word aç": False}.items():
        assert bool(strong.PAPERS.search(winapps.fold(text))) == wanted, text
    monkeypatch.setattr(papers, "folder", lambda: str(tmp_path))
    monkeypatch.setattr(papers, "_last", None)
    monkeypatch.setattr(papers, "STORE", tmp_path / "store")
    replies = [SLIDES, "<<<<\n# Son\n====\n# Teşekkürler\n>>>>"]

    async def write(provider, ask, tell, images=()):
        tell(replies[0])
        return replies.pop(0)

    async def picture(*a):
        return None
    monkeypatch.setattr(papers._desk, "write", write)
    monkeypatch.setattr(papers, "_picture", picture)
    told = []

    def run(line):
        return asyncio.run(papers.run(papers.LINE.fullmatch(line), "istek", None, None, None, "x", told.append))
    said, first = run("write document kahve")
    assert os.path.basename(first) == "Güneş & Rüzgâr 1.pptx" and "8 slides" in said and "Kapak resmi" in told
    said, second = run("change document son slayt teşekkür olsun")
    assert second != first and "Teşekkürler" in "".join(_parts(open(second, "rb").read())[1].values())
    # The next day, with Kuzgun started anew.
    monkeypatch.setattr(papers, "_last", None)
    assert papers.known() == "" and f'"{papers.written()[0][0]}" (' in papers.known(True)
    replies.append("<<<<\n# Teşekkürler\n====\n# Bitti\n>>>>")
    said, third = run(f"change document {papers.written()[0][0]} | son slayt bitti olsun")
    assert "Bitti" in "".join(_parts(open(third, "rb").read())[1].values()) and len(papers.written()) == 3
    monkeypatch.setattr(papers, "KEPT", 2)
    papers._remember(papers._last)
    assert len(papers.written()) == 2
    second = third
    os.utime(second, (2e9, 2e9))  # the user worked on it
    with pytest.raises(OSError, match="must stay"):
        run("change document x")


def test_a_desk_is_kept_and_set_up_again(monkeypatch, tmp_path):
    import desks
    import winapps
    from freefall.commands import parse_line
    monkeypatch.setattr(desks, "FILE", tmp_path / "desks.json")
    monkeypatch.setattr(desks.time, "sleep", lambda s: None)
    monkeypatch.setattr(winapps, "start_apps", lambda refresh=False: [("Not Defteri", "id.notepad"), ("Discord", "com.discord")])
    there = {1: ("a.txt - Not Defteri", "notepad.exe"), 2: ("belgeler", "explorer.exe"), 3: ("#genel - Discord", "discord.exe")}
    places, shown, started = {1: (1, [0, 0, 5, 5]), 2: (3, [1, 1, 9, 9]), 3: (2, [2, 2, 8, 8])}, [], []
    monkeypatch.setattr(desks, "_windows", lambda: [(h, t, e, h) for h, (t, e) in there.items()])
    monkeypatch.setattr(desks, "_folders", lambda: {h: r"C:\belgeler" for h, (_, e) in there.items() if e == "explorer.exe"})
    monkeypatch.setattr(desks, "_path", lambda pid: "C:\\" + there[pid][1])
    monkeypatch.setattr(desks, "_place", places.get)
    monkeypatch.setattr(desks, "_put", lambda h, show, box: places.__setitem__(h, (show, box)))
    monkeypatch.setattr(winapps, "bring_front", lambda h, w=0: shown.append(h))
    monkeypatch.setattr(desks, "user32", type("U", (), {"ShowWindow": staticmethod(lambda h, how: shown.append((h, how)))}))

    def start(one):
        started.append(one["exe"])
        there[len(started) + 10] = (one["title"], one["exe"])
        return one["exe"] != "discord.exe" or there.popitem() is None
    monkeypatch.setattr(desks, "_start", start)

    def say(line):
        return desks.run(desks.LINE.fullmatch(parse_line(line).args["text"]))
    assert say('desk save "İş düzeni"') == '"İş düzeni" düzeni kaydedildi: Not Defteri, belgeler, Discord'
    assert [o.get("app") for o in desks.kept()["İş düzeni"]] == ["id.notepad", None, "com.discord"]
    del there[1], there[3]  # two were closed, another one is open, the third was moved
    there[4] = ("Oyun", "oyun.exe")
    places[2] = (1, [7, 7, 7, 7])
    monkeypatch.setattr(desks, "START_S", .1)
    assert say('desk open "iş"') == '"İş düzeni" düzeni açık: Not Defteri, belgeler. Açılmayan: Discord'
    assert started == ["notepad.exe", "discord.exe"] and places[2] == (3, [1, 1, 9, 9]) and places[11] == (1, [0, 0, 5, 5])
    assert (4, 7) in shown and shown[-1] == 11  # the other one is out of the way, what was in front is in front
    assert say("desk list").startswith("İş düzeni: ") and say('desk delete "iş düzeni"').endswith("silindi") and desks.kept() == {}
    with pytest.raises(ValueError, match="nothing yet"):
        say('desk open "oyun"')


def test_what_the_words_call_for():
    import bridge
    import winapps
    for text, slow, gone, timed in (("bu bilgisayar kasıyor", 1, 0, 0), ("pc'yi hızlandır", 1, 0, 0), ("yavaş yavaş anlat", 0, 0, 0), ("avastı sil", 0, 1, 0),
                                    ("discordu kaldırsana", 0, 1, 0), ("son mesajı sil", 0, 0, 0), ("silgi al", 0, 0, 0), ("hafızandakileri sil", 0, 0, 0), ("alarmı sil", 0, 0, 0), ("remove spotify", 0, 1, 0), ("spotifyı kaldır şu pcden", 0, 1, 0), ("kaldırım taşı", 0, 0, 0),
                                    ("akşam 8de anneme yaz", 0, 0, 1), ("saat 6'da uyut", 0, 0, 1), ("her cuma 5te aç", 0, 0, 1), ("saat kaç", 0, 0, 0),
                                    ("sesi 40'a getir", 0, 0, 0), ("10 dakika sonra haber ver", 0, 0, 1), ("ddr4 de olur mu", 0, 0, 0), ("3 dosyayı sil", 0, 0, 0)):
        said = winapps.fold(text)
        assert (bool(bridge.SLOW.search(said)), bool(bridge.REMOVES.match(said)), bool(bridge.TIMED.search(said))) == (bool(slow), bool(gone), bool(timed)), text


def test_the_folders_are_measured_only_when_they_are_asked_for():
    import bridge
    import winapps
    for text, measured in (("bilgisayarda ne kadar boş yer kaldı", 0), ("kaç gb alanım var", 0), ("diskimi ne dolduruyor", 1), ("disk neden dolu", 1),
                           ("en çok ne yer kaplıyor", 1), ("c diskinde yer aç", 1), ("en büyük klasörler hangileri", 1), ("what takes up space", 1),
                           ("how much space is left", 0), ("ram kaç gb", 0), ("ekran kartım ne", 0), ("diskte yer var mı oyun yüklicem", 0)):
        assert bool(bridge.ROOM.search(winapps.fold(text))) == bool(measured), text


def test_all_of_them_is_said_in_many_ways(monkeypatch, tmp_path):
    import doctor
    import memory
    from freefall.commands import parse_line
    for line, meant in (("routine off all", "routine off"), ('routine off "all"', "routine off"), ("routine off her gün 09:00", "routine off her gün 09:00"),
                        ("remind off all", "remind off"), ("remind list", "remind list"), ("routine list", "routine list"), ("desk list", "desk list"),
                        ("forget all", "forget all"), ("virus scan", "care virus scan"), ('open "contents of clean up"', "care clean up")):
        assert parse_line(line).args["text"] == meant, line
    monkeypatch.setattr(memory, "FILE", tmp_path / "memory.txt")
    memory.remember("Adım Deniz")
    memory.remember("Tarayıcım Edge")
    assert memory.forget("tarayıcı edge") and memory.lines() == ["Adım Deniz"]
    assert memory.forget("all") and memory.lines() == [] and not memory.forget("all")
    started = []

    class Scan:
        code = None

        def __init__(self, line, **how):
            started.append(line)

        def wait(self, timeout):
            if self.code is None:
                raise doctor.subprocess.TimeoutExpired("x", timeout)
            return self.code
    monkeypatch.setattr(doctor.subprocess, "Popen", Scan)
    scan = doctor.LINE.fullmatch("care virus scan")
    assert "arkada başladı" in doctor.run(scan) and started[0][0].endswith("MpCmdRun.exe")
    Scan.code = 2
    with pytest.raises(OSError, match="another antivirus"):
        doctor.run(scan)


def test_nothing_else_is_taken_for_what_was_named(monkeypatch, tmp_path):
    import art
    import chess_play
    import desks
    import doctor
    import memory
    import papers
    import routines
    import winapps
    with pytest.raises(doctor.Unclear, match="SteamVR"):
        doctor.pick("Steam", {"SteamVR": 1, "Paint": 1})
    # A page is not the program it is called after, and a Store app is not its frame.
    ended = []
    monkeypatch.setattr(doctor.subprocess, "run", lambda line, **how: ended.append(line))
    monkeypatch.setattr(doctor.time, "sleep", lambda s: ended and running.pop(7, None))
    running = {5: ("chrome", 1), 6: ("ApplicationFrameHost", 1), 7: ("CalculatorApp", 1)}
    monkeypatch.setattr(doctor, "_running", lambda: dict(running))
    monkeypatch.setattr(winapps, "windows", lambda: [(1, "WhatsApp Web - Google Chrome", "chrome.exe", 5), (2, "Hesap Makinesi", "applicationframehost.exe", 6)])
    monkeypatch.setattr(winapps, "framed", lambda hwnd: "calculatorapp.exe")
    with pytest.raises(doctor.Unclear):
        doctor._stop("WhatsApp")
    assert not ended
    doctor._stop("Hesap Makinesi")
    assert ended == [["taskkill", "/F", "/PID", "7"]]
    assert desks._named("iş", {"kişisel": []}) is None and desks._named("iş", {"iş masam": []}) == "iş masam"
    monkeypatch.setattr(memory, "FILE", tmp_path / "memory.txt")
    memory.remember("Adım Deniz")
    assert not memory.forget("...") and memory.lines() == ["Adım Deniz"]
    # Documents: another title is never guessed, and the older ones are told of beside the last.
    monkeypatch.setattr(papers, "STORE", tmp_path / "documents")
    file = tmp_path / "a.pptx"
    file.write_bytes(b"x")
    for title in ("Kahve", "Bütçe"):
        papers._last = (title, "slides\n", str(file), papers.time.time(), None)
        papers._remember(papers._last)
    assert papers._meant("Kahve | bir slayt ekle")[0][0] == "Kahve" and papers._meant("daha kısa")[0][0] == "Bütçe"
    with pytest.raises(OSError, match="Kahve"):
        papers._meant("Tarih | bir slayt ekle")
    assert "Kahve" in papers.known(True) and "Kahve" not in papers.known()
    monkeypatch.setattr(papers, "_last", None)
    assert max(len(s["name"]) for s in papers.sheets([line for _ in range(12) for line in ("== " + "uzun " * 9, "| a | b |", "| 1 | 2 |")], "x")) <= 31
    assert "ExecutionTimeLimit" in routines.script([dict(days=[1], clock="09:00", next="2027-01-01T09:00:00", text="x")], "k.exe")
    # Nothing is pasted while the clipboard is somebody else's.
    pressed = []

    class Typist:
        class clipboard:
            lend_picture = staticmethod(lambda image: False)
        chord = staticmethod(lambda *keys: pressed.append(keys))
    monkeypatch.setattr(art.time, "sleep", lambda s: None)
    monkeypatch.setattr(winapps, "same_app", lambda hwnd: True)
    assert art.Front(Typist, 1).put(None, True) is False and not pressed

    class Room:
        link, theirs, over = "x", "white", chess_play.threading.Event()
    monkeypatch.setattr(chess_play, "_room", Room)
    assert chess_play.invite(None) == "x" and Room.theirs == "white"
    chess_play.invite(None, "black")
    assert Room.theirs == "black"


def test_the_way_of_talking_is_not_noted_down_unasked():
    import tone
    from winapps import fold
    note = fold("Kullanıcı aga diye hitap ediliyor, sokak ağzıyla konuş")
    for said in ("aga masamı iş diye kaydet", "kanka spotify'ı aç", "lan sesi kıs"):
        assert tone.unasked(note, fold(said)), said
    for said in ("bundan sonra bana reis de", "benimle hep samimi konuş", "bana aga diye hitap et", "always talk like a friend"):
        assert not tone.unasked(note, fold(said)), said
    for said in ("Bundan sonra benimle sokak ağzıyla konuş", "Benim adım Deniz", "Artık bana İsmail diye seslen", "beni kanka diye kaydet"):
        assert not tone.unasked(note, fold(said)), said
    # A plain fact is kept whatever words are in it.
    for kept, said in (("Adresi Gül Sokak 12", "Adresim Gül Sokak 12, kaydet"), ("Lives at 221B Baker Street", "note that I live on Baker Street"),
                       ("Samimi bir restoran arıyor", "samimi bir yer olsun"), ("Ringtone olarak Marimba kullan", "zil sesim marimba"),
                       ("Adım Deniz", "adım deniz"), ("Tarayıcı olarak Edge kullan", "edge aç")):
        assert not tone.unasked(fold(kept), fold(said)), kept
