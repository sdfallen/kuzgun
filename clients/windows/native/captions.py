"""Live subtitles of what the PC is playing (or the microphone hears), translated
as they come, and the words kept for "what was said?" - all in memory, by the
browser's own recognizer and translator (ear.py): no model is asked meanwhile."""
from __future__ import annotations

import re
import subprocess
import textwrap
import threading
import time
from pathlib import Path

CHUNK = 3200  # bytes: 100 ms
WIDTH, LINES = 58, 2  # characters, rows on the screen
KEPT = 60000  # characters of what was said
RETRY_S = 5
REGION = dict(en="en-US", ja="ja-JP", ko="ko-KR", zh="zh-CN", ar="ar-EG", uk="uk-UA", da="da-DK", sv="sv-SE", cs="cs-CZ",
              el="el-GR", hi="hi-IN", fa="fa-IR", he="he-IL")
WANTED = re.compile(r"(?P<how>captions|notes) (?:(?P<off>off)|(?P<said>[a-z]{2})(?:-[a-z]{2})?(?: (?:to |in |> ?)?(?P<shown>[a-z]{2})(?:-[a-z]{2})?)?"
                    r"(?P<mic> (?:from|of) the microphone)?)", re.I)


def locale(language: str) -> str:
    return REGION.get(language) or f"{language}-{language.upper()}"


class Captions:
    def __init__(self):
        self.running, self.words = None, []  # words: (time of day, text, translation)

    def start(self, show, said: str, shown: str | None = None, mic=False) -> None:
        """show(text): what the subtitle says now, "" when it goes away."""
        self.stop()
        self.words, self.running = [], threading.Event()
        to = shown.lower() if shown and shown.lower() != said.lower() else None
        threading.Thread(target=self._work, args=(self.running, show, locale(said.lower()), to, mic), daemon=True).start()

    def stop(self) -> bool:
        if not self.running or self.running.is_set():
            return False
        self.running.set()
        return True

    @property
    def on(self) -> bool:
        return self.running is not None and not self.running.is_set()

    def transcript(self) -> str:
        """With the minute each part was said in."""
        out, minute = [], None
        for at, text, translated in self.words:
            if at != minute:
                minute = at
                out.append(f"[{at}]")
            out.append(text)
        return " ".join(out)[-KEPT:]

    def _work(self, over, show, language, to, mic):
        import ear
        failed = None
        while not over.is_set():
            told, shown = [0, 0], []  # characters of `done` and of its translation that are kept already; the sentences

            def on_text(done, open, translated=("", "")):
                fresh = done[told[0]:].strip()
                if fresh:
                    self.words.append((time.strftime("%H:%M"), fresh, translated[0][told[1]:].strip()))
                    shown.append(self.words[-1][2 if to else 1])
                    told[:] = len(done), len(translated[0])
                if not over.is_set():
                    rows = [row for part in (*shown[-LINES:], translated[1] if to else open) for row in textwrap.wrap(part, WIDTH)]
                    show("\n".join(rows[-LINES:]))
            try:
                session = ear.ear.listen(language, on_text, to)
                source = (_microphone if mic else _speakers)(lambda: over.is_set() or session.over.is_set())
                for pcm in source:
                    session.feed(pcm)
                session.feed(None)
                if session.error not in (None, "no-speech", "aborted"):
                    raise ear.Deaf(session.error)
                failed = None
            except (ear.Deaf, OSError, RuntimeError) as exc:
                if failed:  # twice in a row
                    show(f"Altyazı durdu: {exc}")
                    over.set()
                    return
                failed = exc
                over.wait(RETRY_S)
        show("")


def _speakers(over):
    exe = Path(__file__).resolve().parent / "kuzgun-uia.exe"
    if not exe.exists():
        exe = exe.parent / "uia" / exe.name
    helper = subprocess.Popen([str(exe), "sound"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        while not over():
            pcm = helper.stdout.read(CHUNK)
            if not pcm:
                raise RuntimeError("bilgisayarın sesi alınamıyor")
            yield pcm
    finally:
        helper.stdin.close()
        try:
            helper.wait(2)
        except subprocess.TimeoutExpired:
            helper.kill()


def _microphone(over):
    from speech import sound_library
    with sound_library().RawInputStream(samplerate=16000, channels=1, dtype="int16", blocksize=CHUNK // 2) as stream:
        while not over():
            yield bytes(stream.read(CHUNK // 2)[0])


captions = Captions()
