"""Games played on this PC, several moves a second: 2048 and Sudoku.

The board is found and followed on the screen, whatever colours the page gives
its tiles: every move's outcome is known beforehand, so only the one tile the
game adds has to be recognized."""
from __future__ import annotations

import os
import re
import sys
import time
from array import array
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

GOAL = 11  # 2 ** 11
SEARCH_S = .05  # one move's thinking, at most about this
SAME = 12  # see _apart
STILL_S, SETTLE_S, LOST_S = .07, .4, 3.0  # a key without effect is sent again; a board that fits nothing is given up


class GameError(RuntimeError):
    """Why the game cannot go on, for the planner."""


# 2048: a board is 16 nibbles (the exponents), row by row from the lowest bits.
# ---------------------------------------------------------------------------
class Rules:
    """Moves and scores of every possible row, made once and kept on disk."""

    def __init__(self):
        file = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Freefall" / "2048.bin"
        self.left, self.turned, self.score = array("H"), array("Q"), array("d")
        try:
            with open(file, "rb") as f:
                for table in (self.left, self.turned, self.score):
                    table.fromfile(f, 65536)
        except (OSError, EOFError):
            self.left, self.turned, self.score = array("H"), array("Q"), array("d")
            self._make()
            try:
                file.parent.mkdir(parents=True, exist_ok=True)
                with open(file, "wb") as f:
                    for table in (self.left, self.turned, self.score):
                        table.tofile(f)
            except OSError:
                pass
        self.seen = {}

    def _make(self):
        for row in range(65536):
            cells = [row >> 4 * i & 15 for i in range(4)]
            packed, out, i = [c for c in cells if c], [], 0
            while i < len(packed):
                if i + 1 < len(packed) and packed[i] == packed[i + 1] < 15:
                    out.append(packed[i] + 1)
                    i += 2
                else:
                    out.append(packed[i])
                    i += 1
            self.left.append(sum(c << 4 * i for i, c in enumerate(out)))
            self.turned.append(sum(c << 16 * i for i, c in enumerate(cells)))
            # Free cells and equal neighbours are good, big numbers away from an
            # edge bad (the weights of nneonneo's well-known 2048 player).
            merges = run = 0
            before = 0
            for c in cells:
                if c and c == before:
                    run += 1
                elif run:
                    merges += 1 + run
                    run = 0
                before = c or before
            merges += 1 + run if run else 0
            falls = sum(a ** 4 - b ** 4 for a, b in zip(cells, cells[1:]) if a > b)
            rises = sum(b ** 4 - a ** 4 for a, b in zip(cells, cells[1:]) if b > a)
            self.score.append(200000 + 270 * cells.count(0) + 700 * merges - 47 * min(falls, rises)
                              - 11 * sum(c ** 3.5 for c in cells))

    def turn(self, b):
        t = self.turned
        return t[b & 65535] | t[b >> 16 & 65535] << 4 | t[b >> 32 & 65535] << 8 | t[b >> 48] << 12

    def slide(self, b):
        t = self.left
        return t[b & 65535] | t[b >> 16 & 65535] << 16 | t[b >> 32 & 65535] << 32 | t[b >> 48] << 48

    def moves(self, b):
        """[(key, board after it)] of the moves that change something."""
        flip, t = self.mirror, self.turn(b)
        out = (("left", self.slide(b)), ("right", flip(self.slide(flip(b)))),
               ("up", self.turn(self.slide(t))), ("down", self.turn(flip(self.slide(flip(t))))))
        return [(key, after) for key, after in out if after != b]

    @staticmethod
    def mirror(b):
        """Every row back to front."""
        b = b >> 8 & 0x00FF00FF00FF00FF | (b & 0x00FF00FF00FF00FF) << 8
        return b >> 4 & 0x0F0F0F0F0F0F0F0F | (b & 0x0F0F0F0F0F0F0F0F) << 4

    def value(self, b):
        s, t = self.score, self.turn(b)
        return (s[b & 65535] + s[b >> 16 & 65535] + s[b >> 32 & 65535] + s[b >> 48]
                + s[t & 65535] + s[t >> 16 & 65535] + s[t >> 32 & 65535] + s[t >> 48])

    def chance(self, b, depth, likely):
        """The mean worth of `b` over the tiles the game may add."""
        if not depth or likely < .02:
            return self.value(b)
        if (known := self.seen.get((b, depth))) is not None:
            return known
        free = [s for s in range(0, 64, 4) if not b >> s & 15]
        total, part = 0.0, likely / len(free)
        for s in free:
            total += .9 * self.best(b | 1 << s, depth - 1, part * .9)
            if part > .02:
                total += .1 * self.best(b | 2 << s, depth - 1, part * .1)
            else:
                total += .1 * self.value(b | 2 << s)
        self.seen[b, depth] = total = total / len(free)
        return total

    def best(self, b, depth, likely):
        return max((self.chance(after, depth, likely) for _, after in self.moves(b)), default=0.0)

    def choose(self, b):
        """(key, board after it), or None when no move is left."""
        options, end = self.moves(b), time.monotonic() + SEARCH_S
        if not options:
            return None
        for depth in (1, 2, 3):
            self.seen.clear()
            began = time.monotonic()
            pick = max(options, key=lambda o: self.chance(o[1], depth, 1.0))
            if time.monotonic() + 12 * (time.monotonic() - began) > end:
                break
        return pick


def _cells(b):
    return [b >> 4 * i & 15 for i in range(16)]


def _like(im, colour, spread=9):
    """A mask (0/255) of the pixels close to `colour`."""
    mask = None
    for band, c in zip(im.split(), colour):
        near = band.point([255 * (abs(v - c) <= spread) for v in range(256)])
        mask = near if mask is None else ImageChops.darker(mask, near)
    return mask


def _areas(mask):
    """(x, y, w, h, pixels) of the connected parts of a small mask."""
    w, h = mask.size
    left = bytearray(mask.tobytes())
    at = left.find(255)
    while at >= 0:
        stack, count, x0, x1, y0, y1 = [at], 0, w, 0, h, 0
        left[at] = 0
        while stack:
            p = stack.pop()
            count += 1
            y, x = divmod(p, w)
            x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
            for near in (p - 1 if x else 0, p + 1 if x < w - 1 else 0, p - w if y else 0, p + w if y < h - 1 else 0):
                if left[near]:
                    left[near] = 0
                    stack.append(near)
        yield x0, y0, x1 - x0 + 1, y1 - y0 + 1, count
        at = left.find(255, at)


def find_grid(im):
    """(x, y, side) of a square with one frame colour around 4 x 4 cells, or None."""
    small, found = im.resize((im.width // 4, im.height // 4), Image.NEAREST), []
    coarse = small.point([v // 8 * 8 + 4 for v in range(256)] * 3)
    for n, colour in sorted(coarse.getcolors(1 << 16), reverse=True)[:24]:
        if n < 150:
            break
        mask = _like(small, colour)
        for x, y, w, h, count in _areas(mask):
            if w >= 40 and abs(w - h) <= w * .06 + 1 and .04 < count / w / h < .6:
                found.append((4 * x, 4 * y, 4 * max(w, h), colour))
    for x, y, side, colour in sorted(found, key=lambda f: -f[2]):
        frame, bars, inside = _like(im, colour), 0, 0

        def near(px, py):
            return frame.getpixel((min(max(int(px), 0), im.width - 1), min(max(int(py), 0), im.height - 1)))
        for i in range(4):
            b = side * (i + .5) / 4
            for k in (1, 2, 3):
                a = side * k / 4
                bars += any(near(x + a + d, y + b) for d in range(-6, 7)) and any(near(x + b, y + a + d) for d in range(-6, 7))
            inside += sum(not near(x + b, y + side * (j + .28) / 4) for j in range(4))
        if bars >= 10 and inside >= 14:
            return x, y, side
    return None


def _looks(im):
    """What each of the 16 cells shows: None for an empty one, else (its colour,
    its number cut out at the number's own edges and brought to one size)."""
    side, out = im.width / 4, []
    for i in range(16):
        x, y = i % 4 * side, i // 4 * side
        cell = im.crop((int(x + side * .2), int(y + side * .2), int(x + side * .8), int(y + side * .8)))
        ground = cell.getpixel((1, 1))
        ink = ImageChops.difference(cell, Image.new("RGB", cell.size, ground)).convert("L")
        edges = ink.point([255 * (v > 45) for v in range(256)]).getbbox()
        out.append((ground, ink.crop(edges).resize((12, 16), Image.BILINEAR), edges[2] - edges[0]) if edges else None)
    return out


def _apart(a, b):
    """0 for the same tile, more than 12 for another one."""
    return (max(abs(p - q) for p, q in zip(a[0], b[0])) + ImageStat.Stat(ImageChops.difference(a[1], b[1])).mean[0] / 2
            + abs(a[2] - b[2]))


def _trace(line):
    if os.environ.get("FREEFALL_TRACE"):
        print(f"{time.perf_counter():.3f}   {line}", file=sys.stderr, flush=True)


def play_2048(grab, click, press, stopped, step, numbers=()):
    """Play until the 2048 tile or until no move is left; returns how it ended, for
    the user. grab(box or None) -> RGB image, press(key). numbers: the 16 tiles of a
    game already going on, 0 for an empty cell."""
    rules, end = Rules(), time.monotonic() + 3
    while (grid := find_grid(grab(None))) is None:
        if stopped() or time.monotonic() > end:
            raise GameError("no 4 x 4 board of 2048 is fully visible. Open one (https://play2048.co/), close what "
                            "covers it, then hand over again")
        time.sleep(.2)
    x, y, side = grid
    box = (x, y, x + side, y + side)
    click(x + side // 2, y + side // 2)  # the keys go to this page
    shot = grab(box)
    looks, known = _looks(shot), {}  # known: what each tile looks like, learned while playing
    if numbers:
        cells = [n.bit_length() - 1 if n else 0 for n in numbers]
        if len(cells) != 16 or [bool(c) for c in cells] != [look is not None for look in looks]:
            raise GameError("these are not the 16 numbers on the board, row by row, 0 for an empty cell")
    else:
        shown = [look for look in looks if look is not None]
        kinds = []
        for look in shown:
            if all(_apart(look, k) > SAME for k in kinds):
                kinds.append(look)
        if not shown or len(kinds) > 2 or len(shown) > 4:
            raise GameError('a game is going on: hand it over with its 16 numbers, row by row, 0 for an empty cell '
                            '(open "2048 engine 0 2 0 0 4 0 0 2 0 0 0 0 0 0 0 0"), or start a new game first')
        kinds.sort(key=lambda k: -sum(k[0]))  # the 2 is the paler one
        cells = [0 if look is None else 1 + (len(kinds) > 1 and _apart(look, kinds[1]) < _apart(look, kinds[0]))
                 for look in looks]
    for c, look in zip(cells, looks):
        if c in (1, 2):
            known.setdefault(c, look)
    board, count, began, told = sum(c << 4 * i for i, c in enumerate(cells)), 0, time.monotonic(), 0
    while True:
        best = max(_cells(board))
        if best >= GOAL and not (numbers and max(numbers) >= 2 ** GOAL):
            return f"2048'i {count} hamlede yaptım!"
        move = rules.choose(board)
        if move is None:
            return f"Hamle kalmadı: en büyük taş {2 ** best}, {count} hamle."
        key, after = move
        press(key)
        count += 1
        if time.monotonic() - told > 1:
            told = time.monotonic()
            step(f"2048 {2 ** best}")
        want, sent, lost = _cells(after), time.monotonic(), time.monotonic() + LOST_S
        before = last = shot.tobytes()
        moved = sent
        while True:
            if stopped():
                raise GameError("stopped")
            shot = grab(box)
            now, looks = shot.tobytes(), _looks(shot)
            if now != last:
                last, moved = now, time.monotonic()
            still = time.monotonic() - moved > STILL_S  # several of the screen's own frames
            new = [i for i in range(16) if looks[i] and not want[i]]
            if now != before and len(new) == 1 and all(looks[i] for i in range(16) if want[i]):
                gaps = {c: _apart(looks[new[0]], known[c]) for c in (1, 2) if c in known}
                tile = min(gaps, key=gaps.get)
                # A tile known by sight counts while it still grows; a new sight when all is at rest.
                sure = len(gaps) == 2 and gaps[tile] < SAME / 2 and gaps[3 - tile] > 2 * SAME and all(
                    not want[i] or want[i] in known and _apart(looks[i], known[want[i]]) < SAME for i in range(16))
                if sure or still:
                    if gaps[tile] > SAME and len(gaps) == 1:
                        tile = 3 - tile
                    board = after | tile << 4 * new[0]
                    if still:
                        for c, look in zip(_cells(board), looks):
                            if c and (c not in known or _apart(look, known[c]) < SAME):
                                known[c] = look
                    break
            if still and now == before and time.monotonic() - sent > SETTLE_S:
                press(key)  # that one was lost
                sent = time.monotonic()
            if time.monotonic() > lost:
                _trace(f"2048 lost after {key}: want {want} seen {''.join('01'[bool(c)] for c in looks)} still {still}")
                read = [0 if look is None else min(known, key=lambda c: _apart(look, known[c])) for look in looks]
                if not still or not any(read) or any(look and _apart(look, known[c]) > SAME for c, look in zip(read, looks)):
                    raise GameError("the board no longer follows the moves (a popup lies over it, or the game ended). Look "
                                    "at the screen")
                board = sum(c << 4 * i for i, c in enumerate(read))  # as it lies there now
                break
        _trace(f"2048 {key} {count} {time.monotonic() - began:.1f}s")


# Sudoku
# ---------------------------------------------------------------------------
def _flat(im):
    low, high = im.getextrema()
    return high - low < 40


def solve(grid: list[int]) -> list[int]:
    """The one way to fill the 81 cells (0: empty). Raises GameError when there is none or more than one."""
    rows, cols, boxes = [0] * 9, [0] * 9, [0] * 9
    for i, n in enumerate(grid):
        if n:
            bit, r, c = 1 << n, i // 9, i % 9
            if (rows[r] | cols[c] | boxes[r // 3 * 3 + c // 3]) & bit:
                raise GameError(f"the {n} in row {r + 1}, column {c + 1} is there twice: a number was read wrong")
            rows[r] |= bit
            cols[c] |= bit
            boxes[r // 3 * 3 + c // 3] |= bit
    grid, answers = list(grid), []

    def fill():
        best = None
        for i in range(81):
            if not grid[i]:
                r, c = i // 9, i % 9
                left = [n for n in range(1, 10) if not (rows[r] | cols[c] | boxes[r // 3 * 3 + c // 3]) >> n & 1]
                if best is None or len(left) < len(best[1]):
                    best = i, left
                    if len(left) < 2:
                        break
        if best is None:
            answers.append(list(grid))
            return
        i, left = best
        r, c = i // 9, i % 9
        for n in left:
            grid[i] = n
            for unit, at in ((rows, r), (cols, c), (boxes, r // 3 * 3 + c // 3)):
                unit[at] |= 1 << n
            fill()
            for unit, at in ((rows, r), (cols, c), (boxes, r // 3 * 3 + c // 3)):
                unit[at] ^= 1 << n
            grid[i] = 0
            if len(answers) > 1:
                return
    fill()
    if len(answers) != 1:
        raise GameError("a number was read wrong: this Sudoku has " + ("no solution" if not answers else "many solutions"))
    return answers[0]


SEEN_S = .25  # a click or a digit shows on the page within this


def play_sudoku(text, to_screen, grab, click, press, stopped, step):
    """`text`: X Y W H of the grid in the screenshot, then its 81 cells row by row, 0 or . for an empty one.
    Each click and digit is seen on the screen before the next, so none lands in another cell."""
    parts = re.findall(r"\d+|[.]+", text)
    digits = re.sub(r"[^0-9]", "", "".join(parts[4:]).replace(".", "0"))
    if len(parts) < 5 or len(digits) != 81:
        raise GameError(f"write it as: sudoku X Y W H, then the 81 cells row by row with 0 for an empty one ({len(digits)} "
                        "were given)")
    x, y, w, h = map(int, parts[:4])
    given = [int(d) for d in digits]
    answer = solve(given)
    empty = [i for i in range(81) if not given[i]]

    def middle(i):
        """The part of cell i that holds its number."""
        c, r = i % 9, i // 9
        return tuple(int(v) for at in ((c + .25, r + .2), (c + .75, r + .8)) for v in to_screen(x + at[0] * w / 9, y + at[1] * h / 9))

    def changed(box, old):
        end = time.monotonic() + SEEN_S
        while time.monotonic() < end:
            if (now := grab(box).tobytes()) != old:
                return now
            time.sleep(.004)
        return None
    first, todo = {i: grab(middle(i)).convert("L") for i in empty}, empty
    for _ in range(3):
        for done, i in enumerate(todo):
            if stopped():
                raise GameError("stopped")
            box = middle(i)
            old = grab(box).tobytes()
            click(*to_screen(x + (i % 9 + .5) * w / 9, y + (i // 9 + .5) * h / 9))
            old = changed(box, old) or old  # most pages colour the chosen cell
            press(str(answer[i]))
            changed(box, old)
            if done % 12 == 0:
                step(f"sudoku {done}/{len(todo)}")
        # A number has edges, an empty cell has none: what is still empty is filled again.
        todo = [i for i in empty if _flat(grab(middle(i)).convert("L")) and _flat(first[i])]
        if not todo:
            break
    else:
        raise GameError(f"{len(todo)} cells stayed empty; is X Y W H the outer frame of the grid?")
    return f"Sudoku'yu çözdüm: {len(empty)} kutu dolduruldu."
