"""Offline Turkish PTT. Audio lives in RAM only, and the worker exits after recognition."""
import asyncio
import ctypes as c
import json
import sys
import threading
from pathlib import Path


def transcribe(pcm):
    root = Path(__file__).resolve().parent
    lib = c.CDLL(str(root / "vosk/libvosk.dll"))
    ptr, string = c.c_void_p, c.c_char_p
    def function(name, out, *args):
        fn = getattr(lib, "vosk_" + name)
        fn.restype, fn.argtypes = out, args
        return fn
    function("set_log_level", None, c.c_int)(-1)
    model = function("model_new", ptr, string)(b"vosk-model-small-tr-0.3")
    if not model:
        raise RuntimeError("Türkçe ses modeli açılamadı.")
    try:
        rec = function("recognizer_new", ptr, ptr, c.c_float)(model, 16000)
        if not rec:
            raise RuntimeError("Tanıyıcı hazır değil.")
        try:
            if function("recognizer_accept_waveform", c.c_int, ptr, string, c.c_int)(rec, pcm, len(pcm)) < 0:
                raise RuntimeError("Ses çözümlenemedi.")
            return json.loads(function("recognizer_final_result", string, ptr)(rec))["text"].strip()
        finally:
            function("recognizer_free", None, ptr)(rec)
    finally:
        function("model_free", None, ptr)(model)


def listen(emit):
    from freefall.audio.sources import mic_chunks
    released = threading.Event()
    finished = []
    def read():
        try:
            finished.append(json.loads(sys.stdin.buffer.raw.readline(128)).get("op") == "release")
        finally:
            released.set()
    threading.Thread(target=read, daemon=True).start()

    async def collect():
        if released.is_set():
            return b""
        data = bytearray()
        async with asyncio.timeout(31):
            async for chunk, _ in mic_chunks():
                if released.is_set():
                    break
                if not data:
                    emit("listening")
                data.extend(chunk)
                if len(data) >= 30 * 32000:
                    break
        return bytes(data)
    pcm = asyncio.run(collect())
    if len(pcm) < 6400 or finished == [False]:
        raise RuntimeError("Ses alınamadı. Dinleniyor yazısını bekleyip konuşun.")
    emit("decoding")
    emit("transcript", text=transcribe(pcm))
