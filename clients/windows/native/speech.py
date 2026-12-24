"""The user's voice as Turkish text, while it is spoken. The browser's recognizer
(ear.py) listens first; without a browser or the internet, or when the user wants
the sound to stay here, a small offline model does. Audio lives in RAM only."""
import asyncio
import ctypes as c
import json
import queue
import sys
import threading
import time
from pathlib import Path

RATE = 16000
SECOND = RATE * 2  # bytes of 16-bit mono
LIMIT_S = 60
TAIL = SECOND // 5  # kept after the key goes up: people let go on the last syllable
DEAF_S = 120  # the browser's recognizer is not tried again so soon after it failed
CHUNK_MS = 30
OPEN_S = 3.0  # words that stay as they are for so long are said, even if the recognizer never closes the sentence
GONE_S = 1.0  # no sound at all for this long, not even silence: the microphone is gone
MUTE_S = 2.0  # nothing but zeros for this long: switched off at the headset; some send zeros on after it, too

_loaded = None  # (function, model): kept, loading takes longer than most sentences
_deaf_until = 0.0


def _model():
    global _loaded
    if _loaded:
        return _loaded
    lib = c.CDLL(str(Path(__file__).resolve().parent / "vosk/libvosk.dll"))

    def function(name, out, *args):
        fn = getattr(lib, "vosk_" + name)
        fn.restype, fn.argtypes = out, args
        return fn
    function("set_log_level", None, c.c_int)(-1)
    model = function("model_new", c.c_void_p, c.c_char_p)(b"vosk-model-small-tr-0.3")
    if not model:
        raise RuntimeError("Türkçe ses modeli açılamadı.")
    _loaded = function, model
    return _loaded


class Offline:
    """The small model, used like ear.Session: feed(pcm), then finish() for the words;
    on_text(done, open) as they come. A pause ends an utterance: it moves to `done`."""
    stuck = False

    def __init__(self, on_text=None):
        self.sound, self.on_text = queue.Queue(), on_text
        self.done = self.open = ""
        self.error, self.over = None, threading.Event()
        threading.Thread(target=self._work, daemon=True).start()

    @property
    def text(self):
        return " ".join(f"{self.done} {self.open}".split())

    def feed(self, pcm):
        self.sound.put(pcm)

    def finish(self):
        self.sound.put(None)
        self.over.wait(20)
        if self.error:
            raise self.error
        return self.text

    def _work(self):
        try:
            function, model = _model()
            ptr, string = c.c_void_p, c.c_char_p
            rec = function("recognizer_new", ptr, ptr, c.c_float)(model, RATE)
            if not rec:
                raise RuntimeError("Tanıyıcı hazır değil.")
            accept = function("recognizer_accept_waveform", c.c_int, ptr, string, c.c_int)
            result, final, so_far = (function(f"recognizer_{n}result", string, ptr) for n in ("", "final_", "partial_"))
            try:
                while (pcm := self.sound.get()) is not None:
                    heard = accept(rec, bytes(pcm), len(pcm))
                    if heard < 0:
                        raise RuntimeError("Ses çözümlenemedi.")
                    before = self.text
                    if heard:
                        self.done = f"{self.done} {json.loads(result(rec))['text']}".strip()
                    self.open = json.loads(so_far(rec))["partial"]
                    if self.on_text and (heard or self.text != before):
                        self.on_text(self.done, self.open)
                self.done, self.open = f"{self.done} {json.loads(final(rec))['text']}".strip(), ""
            finally:
                function("recognizer_free", None, ptr)(rec)
        except Exception as exc:  # told by finish()
            self.error = exc
        self.over.set()


class _Caps(c.Structure):  # WAVEINCAPSW
    _fields_ = [("ids", c.c_uint16 * 2), ("version", c.c_uint32), ("name", c.c_wchar * 32), ("formats", c.c_uint32),
                ("channels", c.c_uint16), ("reserved", c.c_uint16)]


def microphones() -> tuple:
    """Windows' sound inputs at this moment: the number of the preferred one, then their names."""
    winmm, caps, first, flags, names = c.WinDLL("winmm"), _Caps(), c.c_uint32(0xFFFFFFFF), c.c_uint32(), []
    for i in range(winmm.waveInGetNumDevs()):
        if winmm.waveInGetDevCapsW(c.c_void_p(i), c.byref(caps), c.sizeof(caps)) == 0:
            names.append(caps.name)
    winmm.waveInMessage(c.c_void_p(-1), 0x2015, c.byref(first), c.byref(flags))  # DRVM_MAPPER_PREFERRED_GET
    return first.value, *names


_known = None  # microphones() as the sound library knows them: it looks only when it starts


def sound_library(again=False):
    """sounddevice, knowing the microphones there are now. Looking anew ends the streams that are open."""
    global _known
    fresh, now = "sounddevice" not in sys.modules, microphones()
    import sounddevice
    if not fresh and (again or now != _known):
        sounddevice._terminate()
        sounddevice._initialize()
    _known = now
    return sounddevice


class Microphone:
    """The microphone Windows prefers, also after it was switched off and on, unplugged or replaced by another."""

    def __init__(self):
        self.stream, self.sound = None, asyncio.Queue()

    def open(self, again=False):
        """again: the library has to look for the microphones anew. Otherwise the stream so far goes on until the new one runs."""
        if again or microphones() != _known:
            self.close()
        library, old, loop = sound_library(again), self.stream, asyncio.get_running_loop()

        def heard(data, frames, at, status):
            loop.call_soon_threadsafe(self.sound.put_nowait, bytes(data))
        stream = library.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=RATE * CHUNK_MS // 1000, callback=heard)
        stream.start()
        self.stream = stream
        if old:
            old.close()

    def close(self):
        stream, self.stream = self.stream, None
        if stream:
            try:
                stream.close()
            except Exception as exc:  # its device is gone
                print(f"microphone: {exc}", file=sys.stderr, flush=True)

    async def chunks(self):
        """The sound; None now and then while there is none, so that the listener can stop."""
        looked = last = time.monotonic()
        mute, patience, again = 0.0, MUTE_S, False
        try:
            while True:
                try:
                    if self.stream is None:
                        self.open(again)
                        last = time.monotonic()
                    elif time.monotonic() - looked > 1:
                        looked = time.monotonic()
                        if microphones() != _known:
                            print(f"microphone: changed to {microphones()}", file=sys.stderr, flush=True)
                            self.open()
                    elif mute > patience:
                        mute, patience = 0.0, min(patience * 2, 16)
                        self.open()
                except Exception as exc:  # there is none now
                    if not again:
                        print(f"microphone: {exc}", file=sys.stderr, flush=True)
                    self.close()
                    again = True
                    yield None
                    await asyncio.sleep(.5)
                    continue
                try:
                    chunk = await asyncio.wait_for(self.sound.get(), .3)
                except asyncio.TimeoutError:
                    if time.monotonic() - last > GONE_S:
                        print("microphone: no sound comes from it", file=sys.stderr, flush=True)
                        self.close()
                        again = True
                    yield None
                    continue
                last, again = time.monotonic(), False
                if any(chunk):
                    mute, patience = 0.0, MUTE_S
                else:
                    mute += CHUNK_MS / 1000
                yield chunk
        finally:
            self.close()


def recognizer(on_text=None, offline=False, lang="tr-TR"):
    """The best one there is now."""
    global _deaf_until
    if not offline and time.monotonic() > _deaf_until:
        import ear
        try:
            return ear.ear.listen(lang, on_text)
        except (ear.Deaf, OSError):
            _deaf_until = time.monotonic() + DEAF_S
    return Offline(on_text)


def _restart() -> None:
    """The browser that listens hangs: the offline model stands in while a new one comes up later."""
    global _deaf_until
    import ear
    ear.ear.close()
    _deaf_until = time.monotonic() + DEAF_S


def _failed(session) -> bool:
    """The browser heard nothing because it could not (no internet, blocked), not because nothing was said."""
    global _deaf_until
    if isinstance(session, Offline) or session.text or session.error in (None, "no-speech", "aborted"):
        return False
    _deaf_until = time.monotonic() + DEAF_S
    return True


class Released(threading.Event):
    """Set when the key goes up. hands: the user only tapped it, so it goes on
    listening and every sentence counts by itself, until this is set."""
    hands = cancelled = False


def listen(emit, released: Released, partial, said, offline=False) -> str:
    """Record until the key goes up; the words said. Hands-free: said(text) after
    each sentence, and "" at the end. partial(text): the words so far."""
    told, heard, end, total, lost = 0, [], None, 0, False
    turn, came = 0, time.monotonic()  # which session is listened to; when its last words came

    def start(offline):
        nonlocal turn, told
        turn, told = turn + 1, 0
        mine = turn

        def on_text(done, open):
            nonlocal told, came
            if mine != turn:  # its words were taken as they were
                return
            came = time.monotonic()
            if not released.hands:
                partial(" ".join(f"{done} {open}".split()))
            elif fresh := done[told:].strip():
                told = len(done)
                said(fresh)
            elif open.strip():
                partial(open.strip())
        return recognizer(on_text, offline)
    session = start(offline)

    async def collect():
        nonlocal session, told, end, total, lost
        quiet = time.monotonic()
        async for chunk in Microphone().chunks():
            if chunk is None:
                if released.is_set():
                    return
                if not lost and time.monotonic() - quiet > GONE_S:
                    lost = True
                    emit("deaf")
                continue
            quiet = time.monotonic()
            if lost or not total:
                lost = False
                emit("listening")
            total += len(chunk)
            if released.hands and (session.over.is_set() or session.open.strip() and time.monotonic() - came > OPEN_S):
                # It ends by itself after a long silence, now and then with a sentence it never closed.
                rest = f"{session.done[told:]} {session.open}".strip()
                if session.error:
                    print(f"recognizer: {session.error}", file=sys.stderr, flush=True)
                if not _failed(session) and session.error and isinstance(session, Offline):
                    raise session.error
                session.feed(None)
                session = start(offline)
                if rest:
                    said(rest)
            elif released.hands and session.stuck:
                print("recognizer: the browser hangs, it is started anew", file=sys.stderr, flush=True)
                _restart()
                late, session = session, start(offline)
                while not late.sound.empty():
                    if pcm := late.sound.get():
                        session.feed(pcm)
            elif released.hands and not offline and isinstance(session, Offline) and not session.open and time.monotonic() > _deaf_until:
                session.feed(None)  # it only stood in for the better one: that is tried again between two sentences
                session = start(False)
            session.feed(bytes(chunk))
            if released.hands:
                heard.clear()
            else:
                heard.append(bytes(chunk))
            if released.is_set() and end is None:
                end = total + (0 if released.hands else TAIL)
            if end is not None and total >= end or not released.hands and total >= LIMIT_S * SECOND:
                return
    try:
        if not released.is_set():
            asyncio.run(collect())
    except BaseException:
        session.feed(None)
        raise
    if released.cancelled or released.hands:
        session.feed(None)
        return ""
    if total < SECOND // 5:
        session.feed(None)
        raise RuntimeError("Mikrofon bağlı değil. Kulaklığını kontrol et." if lost else "Ses alınamadı. Tuşu basılı tutup konuşun.")
    emit("decoding")
    try:
        text = session.finish()
    except RuntimeError:
        if isinstance(session, Offline):
            raise
        text = ""
    if _failed(session):
        session = Offline()
        for chunk in heard:
            session.feed(chunk)
        text = session.finish()
    return text
