"""The user's voice as Turkish text, while it is spoken. The browser's recognizer
(ear.py) listens first; without a browser or the internet, or when the user wants
the sound to stay here, a small offline model does. Audio lives in RAM only."""
import asyncio
import ctypes as c
import json
import queue
import threading
import time
from pathlib import Path

RATE = 16000
SECOND = RATE * 2  # bytes of 16-bit mono
LIMIT_S = 60
TAIL = SECOND // 5  # kept after the key goes up: people let go on the last syllable
DEAF_S = 120  # the browser's recognizer is not tried again so soon after it failed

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


def recognizer(on_text=None, offline=False, lang="tr-TR"):
    """The best one there is now."""
    if not offline and time.monotonic() > _deaf_until:
        import ear
        try:
            return ear.ear.listen(lang, on_text)
        except (ear.Deaf, OSError):
            pass
    return Offline(on_text)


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
    from freefall.audio.sources import mic_chunks
    told, heard, end, total = 0, [], None, 0

    def on_text(done, open):
        nonlocal told
        if not released.hands:
            partial(" ".join(f"{done} {open}".split()))
        elif fresh := done[told:].strip():
            told = len(done)
            said(fresh)
        elif open.strip():
            partial(open.strip())
    session = recognizer(on_text, offline)

    async def collect():
        nonlocal session, told, end, total
        async for chunk, _ in mic_chunks():
            if not total:
                emit("listening")
            total += len(chunk)
            if released.hands and session.over.is_set():  # it ends by itself after a long silence
                if not _failed(session) and session.error and isinstance(session, Offline):
                    raise session.error
                session, told = recognizer(on_text, offline), 0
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
        raise RuntimeError("Ses alınamadı. Tuşu basılı tutup konuşun.")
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
