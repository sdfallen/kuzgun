"""Cuts and joins videos as a sentence says, without a window; kuzgun-video.exe renders them
with Windows' own editor.

    edit "Videolar\\tatil.mp4": keep 0:10-0:25, vertical, title "Tatil 2026"
    edit "a.mp4" "b.mp4": join, music "Müzik\\deniz.mp3"
    edit "ders.mp4": no silence            edit "ders.mp4": split 5
    edit "a.jpg" "b.jpg" "c.jpg": video, 3 seconds each, music "x.mp3"
    edit "konser.mp4": sound only          edit "konser.mp4": photo at 1:12

The videos themselves are never written to: the result is a new file beside the first.
"""
from __future__ import annotations

import array
import json
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import files

# As parse_line writes it: the paths apart by |, which no file name can hold.
LINE = re.compile(r"edit (.+?) > (.+)", re.S)
HERE = Path(__file__).resolve().parent
EXE = next((p for p in (HERE / "kuzgun-video.exe", HERE / "video" / "kuzgun-video.exe") if p.exists()), HERE / "kuzgun-video.exe")
VIDEOS = {".mp4", ".mov", ".m4v", ".avi", ".wmv", ".mkv", ".webm", ".3gp", ".mts"}
TIME = r"\d+(?::\d+){0,2}(?:\.\d+)?"
SPANS = rf"{TIME} ?- ?(?:{TIME}|end)(?: (?:and )?{TIME} ?- ?(?:{TIME}|end))*"
SHAPES = {"vertical": (9, 16), "square": (1, 1), "wide": (16, 9)}
SPOKEN_S, PAD_S, BLOCK_S = .55, .14, .05  # a pause this long goes; this much air stays at each side
WISH = re.compile(rf'\s*(?:keep (?P<keep>{SPANS})|remove (?P<drop>{SPANS})|(?P<shape>vertical|square|wide)|(?P<mute>mute|no sound)|'
                  r'(?P<louder>louder)|(?P<quieter>quieter)|volume (?P<volume>\d+)%?|music "(?P<music>[^"]+)"|title "(?P<title>[^"]+)"|'
                  r"(?P<silence>no silence)|split (?P<split>\d+)|(?P<sound>sound only)|photo at (?P<photo>" + TIME + r")|"
                  r"(?P<each>\d+(?:\.\d+)?) seconds each|(?P<plain>join|video))\s*(?:,|$)", re.I)


def seconds(text: str) -> float:
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def _spans(text: str, length: float) -> list[tuple[float, float]]:
    found = []
    for a, b in re.findall(rf"({TIME}) ?- ?({TIME}|end)", text, re.I):
        start, end = seconds(a), length if b.lower() == "end" else min(length, seconds(b))
        if start < end:
            found.append((start, end))
    return found


def _without(drop: list[tuple[float, float]], length: float) -> list[tuple[float, float]]:
    kept, at = [], 0.0
    for start, end in sorted(drop):
        if start - at > .05:
            kept.append((at, start))
        at = max(at, end)
    if length - at > .05:
        kept.append((at, length))
    return kept


_running, _stopped = None, False


def stop() -> None:
    """The user has stopped the task: nothing more is rendered."""
    global _stopped
    _stopped = True
    if _running and _running.poll() is None:
        _running.kill()


def _ask(plan: dict, tell=lambda percent: None) -> dict:
    """One plan to the helper; its answer. Raises OSError with its reason."""
    if not EXE.exists():
        raise OSError("the video helper is missing")
    if _stopped:
        raise OSError("stopped")
    global _running
    process = _running = subprocess.Popen([str(EXE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          creationflags=0x08000000 | 0x4000)  # no window, below normal: the PC stays quick
    try:
        process.stdin.write(json.dumps(plan).encode() + b"\n")
        process.stdin.close()
        last = {}
        for line in process.stdout:
            last = json.loads(line)
            if "done" in last:
                tell(last["done"])
        process.wait(10)
    finally:
        if process.poll() is None:
            process.kill()
    if "error" in last or not last or _stopped:
        raise OSError(last.get("error") or "the video could not be read")
    return last


def pauses(sound: str) -> list[tuple[float, float]]:
    """Where nothing is said or heard in a 16 kHz mono wav: from the loudness of the recording itself."""
    with wave.open(sound) as f:
        samples = array.array("h", f.readframes(f.getnframes()))
        rate = f.getframerate()
    size = int(rate * BLOCK_S)
    loud = [max(max(block), -min(block)) for i in range(0, len(samples), size) if (block := samples[i:i + size])]
    if not loud:
        return []
    ranked = sorted(loud)
    low, high = ranked[len(ranked) // 10], ranked[len(ranked) * 9 // 10]
    limit = max(200, low + (high - low) * .12)
    quiet, start = [], None
    for i, level in enumerate([*loud, 1 << 16]):
        if level <= limit:
            start = i if start is None else start
        elif start is not None:
            if (i - start) * BLOCK_S >= SPOKEN_S:
                quiet.append((max(0.0, start * BLOCK_S + PAD_S) if start else 0.0, i * BLOCK_S - PAD_S if i < len(loud) else i * BLOCK_S))
            start = None
    return quiet


def _size(w: int, h: int, shape: tuple[int, int] | None) -> tuple[int, int]:
    if shape:
        a, b = shape
        short = max(480, min(1080, min(w, h)))
        w, h = (short * a / b, short) if a >= b else (short, short * b / a)
    if (over := max(w, h) / 1920) > 1:
        w, h = w / over, h / over
    return round(w / 2) * 2, round(h / 2) * 2


def _slide(path: str, size: tuple[int, int], folder: str, n: int) -> str:
    """A photo in the video's shape: whole, over itself out of focus where it does not reach."""
    from PIL import Image, ImageFilter, ImageOps
    with Image.open(path) as p:
        picture = ImageOps.exif_transpose(p).convert("RGB")
    back = ImageOps.fit(picture, size).filter(ImageFilter.GaussianBlur(max(size) / 40)).point(lambda v: v * 6 // 10)
    whole = ImageOps.contain(picture, size, Image.LANCZOS)
    back.paste(whole, ((size[0] - whole.width) // 2, (size[1] - whole.height) // 2))
    out = os.path.join(folder, f"slide{n}.jpg")
    back.save(out, quality=93)
    return out


def _title(text: str, size: tuple[int, int], folder: str) -> str:
    from PIL import Image

    import photo
    path = os.path.join(folder, "title.png")
    photo.words(Image.new("RGBA", size), text, "middle", None).save(path)
    return path


def edit(paths: list[str], wishes: str, tell=lambda percent: None) -> tuple[list[str], str]:
    """The new files, and the wishes nobody could read."""
    want, unread, at = {}, [], 0
    while at < len(wishes):
        wish = WISH.match(wishes, at)
        if wish:
            want.update({k: v for k, v in wish.groupdict().items() if v})
            at = wish.end()
            continue
        end = wishes.find(",", at)
        end = len(wishes) if end < 0 else end
        unread += [wishes[at:end].strip()] if wishes[at:end].strip() else []
        at = end + 1
    if unread and not want:
        raise OSError(f"not understood: {', '.join(unread)}. What there is: keep 0:10-0:25, remove 0:30-0:40, join, split 5, no silence, vertical, "
                      'square, wide, mute, louder, quieter, music "file", title "words", sound only, photo at 1:12')
    music = files._sources(want["music"])[0] if want.get("music") else ""
    pictures = [os.path.splitext(p)[1].lower() in files.PICTURES for p in paths]
    stem = os.path.splitext(paths[0])[0]
    if want.get("sound"):
        out = files._free(stem + ".mp3")
        _ask({"op": "sound", "path": paths[0], "out": out}, tell)
        return _made([out]), ", ".join(unread)
    if want.get("photo"):
        out = files._free(f"{stem} ({want['photo'].replace(':', '.')}).jpg")
        _ask({"op": "frame", "path": paths[0], "at": seconds(want["photo"]), "out": out})
        return _made([out]), ", ".join(unread)
    with tempfile.TemporaryDirectory(prefix="freefall-video-", ignore_cleanup_errors=True) as folder:
        clips, first = [], None
        for path, picture in zip(paths, pictures, strict=True):
            if picture:
                clips.append({"path": path, "from": 0, "to": float(want.get("each") or 3), "picture": True})
                continue
            about = _ask({"op": "look", "path": path})
            first, length = first or about, about["seconds"]
            parts = [(0.0, length)]
            if want.get("keep"):
                parts = _spans(want["keep"], length)
            elif want.get("drop"):
                parts = _without(_spans(want["drop"], length), length)
            elif want.get("silence"):
                if not about["sound"]:
                    raise OSError("this video has no sound")
                sound = os.path.join(folder, f"{len(clips)}.wav")
                _ask({"op": "sound", "path": path, "out": sound})
                parts = _without(pauses(sound), length)
            clips += [{"path": path, "from": a, "to": b} for a, b in parts]
        if not clips:
            raise OSError("nothing of the video would be left; it is shorter than that")
        shape = SHAPES.get((want.get("shape") or "").lower()) or (None if first else (16, 9))
        size = _size(int((first or {}).get("w") or 1920), int((first or {}).get("h") or 1080), shape)
        for n, clip in enumerate(clips):
            if clip.get("picture"):
                clip["path"] = _slide(clip["path"], size, folder, n)
        plan = {"op": "render", "w": size[0], "h": size[1], "fill": bool(shape), "clips": clips,
                "volume": 0 if want.get("mute") else 2 if want.get("louder") else .4 if want.get("quieter") else int(want.get("volume") or 100) / 100}
        if music:  # under what is said, or alone
            plan |= {"music": music, "under": 1 if want.get("mute") or not first else .3}
        if want.get("title"):
            plan |= {"title": _title(want["title"].replace("\\n", "\n"), size, folder), "shown": 4}
        made = []
        try:
            if n := min(50, int(want.get("split") or 0)):
                whole = sum(c["to"] - c["from"] for c in clips)
                for i in range(n):
                    part = _piece(clips, whole * i / n, whole * (i + 1) / n)
                    made.append(files._free(f"{stem} ({i + 1} - {n}).mp4"))
                    _ask(plan | {"clips": part, "out": made[-1]}, lambda p, i=i: tell(round((i * 100 + p) / n)))
            else:
                made.append(files._free(f"{stem} (düzenlendi).mp4"))
                _ask(plan | {"out": made[0]}, tell)
        except OSError:
            if os.path.exists(made[-1]):
                os.remove(made[-1])  # what it had begun: this name was free before
            raise
    return _made(made), ", ".join(unread)


def _piece(clips: list[dict], start: float, end: float) -> list[dict]:
    """The clips from `start` to `end` of all of them in a row."""
    found, at = [], 0.0
    for clip in clips:
        length = clip["to"] - clip["from"]
        a, b = max(start - at, 0), min(end - at, length)
        if b - a > .03:
            found.append(clip | {"from": clip["from"] + a, "to": clip["from"] + b})
        at += length
    return found


def _made(paths: list[str]) -> list[str]:
    files._did.append([(p, "") for p in paths])  # "geri al" takes them away
    return paths


def do(line: re.Match, tell=lambda percent: None) -> tuple[str, str, str]:
    """What an edit line asks for, photo or video: (what was done, for the model; the same for the user;
    the first new file). Raises OSError with a reason."""
    global _stopped
    _stopped = False
    paths, wishes = files._sources(line[1]), line[2]
    if not paths:
        raise OSError("no such file is there")
    kinds = {os.path.splitext(p)[1].lower() for p in paths}
    if odd := kinds - VIDEOS - files.PICTURES:
        raise OSError(f"{odd.pop()} is neither a picture nor a video")
    if kinds & VIDEOS or re.search(r"\b(video|join|seconds each|music)\b", wishes, re.I):
        made, unread = edit(paths, wishes, tell)
    else:
        import photo
        one, unread = photo.edit(paths, wishes)
        made = [one]
    done = f"made {', '.join(f'\"{p}\"' for p in made[:12])}, and it is open; what it was made of is as it was"
    return done + (f". Not understood and left out: {unread}" if unread else ""), f"Hazır: {files._names(made[:2])}", made[0]
