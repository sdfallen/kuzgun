"""Offline Turkish push-to-talk. Audio lives in RAM only and is recognized while it is spoken."""
import asyncio
import ctypes as c
import json
import queue
import threading
from pathlib import Path

RATE = 16000
SECOND = RATE * 2  # bytes of 16-bit mono
LIMIT_S = 30
TAIL = SECOND // 4  # kept after the key goes up: people let go on the last syllable


_loaded = None  # (function, model): kept, loading takes longer than most sentences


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


def recognize(chunks, partial=None):
    """The words in an iterable of PCM chunks. A pause ends an utterance, so
    each finished one is collected and not only the last. `partial` is told
    the words so far each time there are new ones."""
    function, model = _model()
    ptr, string = c.c_void_p, c.c_char_p
    rec = function("recognizer_new", ptr, ptr, c.c_float)(model, RATE)
    if not rec:
        raise RuntimeError("Tanıyıcı hazır değil.")
    accept = function("recognizer_accept_waveform", c.c_int, ptr, string, c.c_int)
    result, final, so_far = (function(f"recognizer_{n}result", string, ptr) for n in ("", "final_", "partial_"))
    words, told = [], ""
    try:
        for pcm in chunks:
            heard = accept(rec, bytes(pcm), len(pcm))
            if heard < 0:
                raise RuntimeError("Ses çözümlenemedi.")
            if heard:
                words.append(json.loads(result(rec))["text"])
            if partial:
                now = " ".join(" ".join(words + [json.loads(so_far(rec))["partial"]]).split())
                if now and now != told:
                    told = now
                    partial(now)
        words.append(json.loads(final(rec))["text"])
        return " ".join(" ".join(words).split())
    finally:
        function("recognizer_free", None, ptr)(rec)


def listen(emit, released: threading.Event, partial=None) -> str:
    """Record until the key goes up (`released`); the words said."""
    from freefall.audio.sources import mic_chunks
    heard, out = queue.Queue(), {}

    def work():
        try:
            out["text"] = recognize(iter(heard.get, None), partial)
        except Exception as exc:  # reported on the caller's thread
            out["error"] = exc
    worker = threading.Thread(target=work, daemon=True)
    worker.start()

    async def collect():
        total, end = 0, None
        async with asyncio.timeout(LIMIT_S + 2):
            async for chunk, _ in mic_chunks():
                if not total:
                    emit("listening")
                heard.put(bytes(chunk))
                total += len(chunk)
                if released.is_set() and end is None:
                    end = total + TAIL
                if total >= (end or LIMIT_S * SECOND):
                    break
        return total
    try:
        total = 0 if released.is_set() else asyncio.run(collect())
    finally:
        heard.put(None)
    if getattr(released, "cancelled", False):
        return ""
    if total < SECOND // 5:
        raise RuntimeError("Ses alınamadı. Tuşu basılı tutup konuşun.")
    emit("decoding")
    worker.join(20)
    if "text" not in out:
        raise out.get("error") or RuntimeError("Ses çözümlenemedi.")
    return out["text"]
