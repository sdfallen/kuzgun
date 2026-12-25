"""Writes the music the user describes: the strong model writes the notes, one part under the other, and they become MIDI
files in Documents\\Kuzgun\\Müzik, all parts in one and each on its own, for the music program the user works in."""
from __future__ import annotations

import asyncio
import os
import re
import time

import maker

# As parse_line writes it.
LINE = re.compile(r"(write|change) music (.+)", re.I | re.S)
TICKS = 480  # in a beat
MOST = 20000  # notes in one piece
END = "\nend"
PROMPT = """You are a music producer and composer. You reply with notes in exactly this form and nothing else: no word before or after it, no code fence, no comment.
tempo 140
key F# minor
track Drums drums
0 4 x7: 36 0 .5 118, 42 0 .25 92, 42 .5 .25 70, 38 1 .5 112
28 4: 36 0 .5 118, 38 1 .5 112, 38 3.5 .125 80, 38 3.75 .125 100
track Piano 0
0 16 x2: F#4 0 1.5 84, A4 1.5 .5 76
end
A track line has its name and its General MIDI program (0 to 127), or the word drums. Under it stand its phrases: the beat at which the phrase begins, its length in beats, how many times it is played one after the other (x1 may be left out), a colon, then its notes: pitch (a name with C4 = 60, or a number), beat within the phrase, length in beats, velocity 1 to 127. Drums by number: 36 kick, 38 snare, 39 clap, 37 rim, 42 closed hat, 46 open hat, 49 crash, 51 ride, 45 low tom, 50 high tom, 70 shaker. The last line is always end.

- Asked for a whole beat or piece: 4 to 7 parts that leave each other room (drums, bass or 808, chords, melody, a counter-melody or pad), 32 bars with an intro, a main part and one that lifts it, something new or missing every 4 or 8 bars, a fill before each change.
- Asked for one part (a melody, chords, drums): that part alone, 8 bars, unless the user says otherwise.
- The style is recognisable at once, by its own tempo, drum pattern and sounds: trap has rolling hats with triplets and 32nds, a snare on beat 3 of each bar in half time and an 808 that follows the kick; drill sliding 808s and a late snare; lofi swung, soft, with sevenths and ninths; house four on the floor. Follow every tempo, key, instrument and length the user names.
- A melody has a motif that comes back changed, rests to breathe, mostly small steps and a high point. Chords lead their voices by small steps. Everything stays in the key.
- It sounds played: velocities rise and fall, a few notes a hair late (.02), nothing at the same strength all along.
- What repeats is one phrase with xN, not written out.

Asked to CHANGE a piece of yours, you get its notes. """ + maker.PIECES + """ When most of it has to change, reply with the whole new piece instead, from tempo to end."""
NAMES = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
PHRASE = re.compile(r"(-?[\d.]+)\s+([\d.]+)(?:\s*x\s*(\d+))?\s*:\s*(.+)")
_desk = maker.Writer(PROMPT)
wake = _desk.wake
_last = None  # (title, notes as written, folder) of the piece written last


def pitch(word: str) -> int:
    m = re.fullmatch(r"([a-gA-G])([#b]?)(-?\d)|(\d+)", word)
    if not m:
        raise ValueError(f"no note {word!r}")
    n = int(m[4]) if m[4] else NAMES[m[1].lower()] + {"#": 1, "b": -1, "": 0}[m[2]] + 12 * (int(m[3]) + 1)
    if not 0 <= n < 128:
        raise ValueError(f"no note {word!r}")
    return n


def notes(text: str) -> tuple[float, list[tuple[str, int | None, list[tuple[float, float, int, int]]]]]:
    """(tempo, the parts: name, program or None for drums, notes as (beat, length, pitch, velocity)). A line that is no
    music is left out; ValueError when nothing is left."""
    tempo, parts, count = 120.0, [], 0
    for line in text.splitlines():
        line = line.strip()
        if m := re.fullmatch(r"tempo\s+([\d.]+).*", line, re.I):
            tempo = min(max(float(m[1]), 20), 400)
        elif m := re.fullmatch(r"track\s+(.+?)\s+(drums|\d+)", line, re.I):
            parts.append((m[1].strip('" '), None if m[2].lower() == "drums" else min(int(m[2]), 127), []))
        elif parts and (m := PHRASE.fullmatch(line)):
            start, length = float(m[1]), float(m[2])
            one = []
            for note in m[4].split(","):
                try:
                    what, at, long, force = note.split()
                    one.append((float(at), max(float(long), .03), pitch(what), min(max(round(float(force)), 1), 127)))
                except ValueError:
                    continue
            for n in range(min(int(m[3] or 1), 512)):
                if (count := count + len(one)) > MOST:
                    break
                parts[-1][2].extend((max(start + n * length + at, 0), long, what, force) for at, long, what, force in one)
    parts = [p for p in parts if p[2]]
    if not parts:
        raise ValueError("no notes were written")
    return tempo, parts


def _long(n: int) -> bytes:
    """A number as MIDI writes it: seven bits a byte."""
    out = [n & 127]
    while n := n >> 7:
        out.append(n & 127 | 128)
    return bytes(reversed(out))


def _track(events: list[tuple[int, int, bytes]]) -> bytes:
    body, now = b"", 0
    for at, _, what in sorted(events, key=lambda e: e[:2]):
        body += _long(at - now) + what
        now = at
    body += b"\0\xff\x2f\0"
    return b"MTrk" + len(body).to_bytes(4, "big") + body


def _name(text: str) -> bytes:
    raw = text.encode("latin-1", "replace")[:100]
    return b"\xff\x03" + _long(len(raw)) + raw


def midi(tempo: float, parts) -> bytes:
    """A MIDI file with a track for the tempo and one for each part."""
    tracks = [_track([(0, 0, b"\xff\x51\x03" + round(60_000_000 / tempo).to_bytes(3, "big")), (0, 1, b"\xff\x58\x04\x04\x02\x18\x08")])]
    free = [c for c in range(16) if c != 9]
    for i, (name, program, played) in enumerate(parts):
        channel = 9 if program is None else free[i % len(free)]
        events = [(0, 0, _name(name))] + ([] if program is None else [(0, 1, bytes((0xC0 | channel, program)))])
        ends = {}  # the same key again before it was let go: it is let go first
        for at, long, what, force in sorted(played):
            on, off = round(at * TICKS), max(round((at + long) * TICKS), round(at * TICKS) + 1)
            if (was := ends.get(what)) and was[0] > on:
                was[0] = on
            ends[what] = end = [off]
            events.append((on, 3, bytes((0x90 | channel, what, force))))
            events.append((end, 2, bytes((0x80 | channel, what, 0))))
        tracks.append(_track([(max(e[0]) if isinstance(e[0], list) else e[0], *e[1:]) for e in events]))
    return b"MThd\0\0\0\x06\0\x01" + len(tracks).to_bytes(2, "big") + TICKS.to_bytes(2, "big") + b"".join(tracks)


def folder() -> str:
    return os.path.join(maker.folder(), "Müzik")


def _keep(title: str, text: str) -> tuple[str, str, list[str]]:
    """Writes the files: (their folder, the one with all parts, the names of the single ones)."""
    tempo, parts = notes(text)
    slug = maker._slug(title)
    base, n = os.path.join(folder(), slug), 1
    while os.path.exists(base):
        base = os.path.join(folder(), f"{slug}-{(n := n + 1)}")
    os.makedirs(base)
    with open(os.path.join(base, "notalar.txt"), "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    whole = os.path.join(base, slug + ".mid")
    with open(whole, "wb") as out:
        out.write(midi(tempo, parts))
    single = []
    for part in parts if len(parts) > 1 else ():
        name = f"{len(single) + 1}-{maker._slug(part[0])}.mid"
        with open(os.path.join(base, name), "wb") as out:
            out.write(midi(tempo, [part]))
        single.append(name)
    return base, whole, single


async def run(line: re.Match, request: str, provider, program: str, spoken_to=lambda: False) -> str:
    """What was written and how it gets into `program` (its exe), for the model. Raises OSError with a reason."""
    return await maker.going_on(_run(line, request, provider, program), spoken_to)


async def _run(line, request, provider, program) -> str:
    global _last
    import apps
    began, new, what = time.monotonic(), line[1].lower() == "write", line[2].strip()
    if not new and not _last:
        raise OSError('no music was written yet: use music "what it is"')
    ask = f"{'WRITE' if new else 'CHANGE'}: {what}\nThe user's own words: {request}" + ("" if new else f"\n\nIts notes:\n{_last[1]}")
    async with asyncio.timeout(maker.LONGEST_S):
        reply = await _desk.write(provider, ask, lambda piece: None)
        text = maker._bare(reply + "\n", END) if new else maker.changed(_last[1], reply + "\n", END)
        if not text:  # a piece was not copied exactly: once more, whole
            text = maker.changed(_last[1], await _desk.write(provider, ask + "\n\nReply with the whole new piece this time, not with pieces.",
                                                             lambda piece: None) + "\n", END)
    title = re.split(r"\s*[:|\n,.]\s*", what)[0][:40].strip(" \"'") if new else _last[0]
    try:
        base, whole, single = await asyncio.to_thread(_keep, title or "Müzik", text or "")
        tempo, parts = notes(text)
    except ValueError as exc:
        raise OSError(str(exc)) from None
    _last = title, text, base
    bars = round(max(at + long for *_, played in parts for at, long, *_ in played) / 4 + .49)
    done = (f'the music is written ({time.monotonic() - began:.0f} s): tempo {tempo:g}, {bars} bars, parts {", ".join(p[0] for p in parts)}. '
            f'All parts are in "{whole}"' + (f'; each one alone beside it: {", ".join(single)}. ' if single else ". "))
    if apps.FL.fullmatch(program):
        done += (f'It is not in FL Studio yet. All parts: menu File, Import, the MIDI file entry; type the whole path into the file window, Enter; in the Import '
                 'MIDI data window choose the channel type FLEX, tick Create one channel per track, untick Start new project unless the project is empty, '
                 f'then Accept, and set the tempo to {tempo:g}. A single part into a channel that has its sound already: open that channel\'s piano '
                 "roll, ctrl+m, the path of that part, Accept.")
    elif apps.MUSIC_IN.fullmatch(program):
        done += f"It is not in the program yet: import this file through its File menu, and set the tempo to {tempo:g}."
    else:
        done += "No music program is in front. When the user wanted it in one, open that and import the file there; otherwise play it: open the file by its path."
    return done + ' A wish about it later: change music "what to change".'
