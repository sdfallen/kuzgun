"""Plays Tetris on the open-source page chvin.github.io/react-tetris from the screen.

The page shows the coming piece and takes all keys of a piece at once, so a piece is
turned, moved and dropped in one go as soon as it appears. The place is chosen by the
six measures of Pierre Dellacherie's player, in El-Tetris' weights."""
from __future__ import annotations

import time

from puzzles import GameError

WIDE, HIGH = 10, 20
# As the page has them: the shape, where it starts (row, column), and how it shifts at each turn.
PIECES = {
    "I": (((1, 1, 1, 1),), (0, 3), ((-1, 1), (1, -1))),
    "L": (((0, 0, 1), (1, 1, 1)), (-1, 4), ((0, 0),)),
    "J": (((1, 0, 0), (1, 1, 1)), (-1, 4), ((0, 0),)),
    "Z": (((1, 1, 0), (0, 1, 1)), (-1, 4), ((0, 0),)),
    "S": (((0, 1, 1), (1, 1, 0)), (-1, 4), ((0, 0),)),
    "O": (((1, 1), (1, 1)), (-1, 4), ((0, 0),)),
    "T": (((0, 1, 0), (1, 1, 1)), (-1, 4), ((0, 0), (1, 0), (-1, 1), (0, -1))),
}
FULL = (1 << WIDE) - 1
GROUND, INK = (158, 173, 134), 60  # the display's green; a block is darker than INK
FRAME, CELL, FIRST = 228, 22, 15  # the page's own pixels: the board's black frame, a cell, from the frame to the first cell's middle
NEXT = (262.5, 285.5)  # from the first cell's middle to that of the coming piece
LOST_S = 3.0
LINES = 100


def turn(shape):
    return tuple(tuple(row[len(shape[0]) - 1 - i] for row in shape) for i in range(len(shape[0])))


def places(kind: str):
    """(turns, moves to the right, rows of the shape as bits, column) of every way to drop a piece."""
    shape, (_, column), shifts = PIECES[kind]
    seen = set()
    for turns in range(4):
        rows = [sum(on << i for i, on in enumerate(row)) for row in shape]
        for x in range(WIDE - len(shape[0]) + 1):
            if (tuple(rows), x) not in seen:
                seen.add((tuple(rows), x))
                yield turns, x - column, [r << x for r in rows], x
        column += shifts[turns % len(shifts)][1]
        shape = turn(shape)


def drop(board: list[int], rows: list[int]):
    """(the board after it, lines cleared, landing height); None when it does not fit in."""
    n, y = len(rows), 0
    if any(board[i] & r for i, r in enumerate(rows)):
        return None
    while y + n < HIGH and not any(board[y + 1 + i] & r for i, r in enumerate(rows)):
        y += 1
    after = board[:]
    for i, r in enumerate(rows):
        after[y + i] |= r
    left = [r for r in after if r != FULL]
    cleared = HIGH - len(left)
    return [0] * cleared + left, cleared, HIGH - y - n + (n - 1) / 2


def worth(board: list[int], cleared: int, height: float) -> float:
    across = down = holes = wells = 0
    above = roof = 0
    for r in board:
        walled = r << 1 | 1 | 1 << WIDE + 1
        across += bin((walled ^ walled >> 1) & (1 << WIDE + 1) - 1).count("1")
        down += bin(r ^ above).count("1")
        holes += bin(roof & ~r).count("1")
        roof |= r
        above = r
    down += bin(FULL ^ above).count("1")
    for x in range(WIDE):
        depth = 0
        for r in board:
            left = x == 0 or r >> x - 1 & 1
            right = x == WIDE - 1 or r >> x + 1 & 1
            if r >> x & 1:
                depth = 0
            elif left and right:
                depth += 1
                wells += depth
    return (-4.500158825082766 * height + 3.4181268101392694 * cleared - 3.2178882868487753 * across
            - 9.348695305445199 * down - 7.899265427351652 * holes - 3.3855972247263626 * wells)


def choose(board: list[int], kind: str, coming: str | None = None):
    """(turns, moves, the board after it, lines cleared) of the best place, with the next piece in mind."""
    found = []
    for turns, moves, rows, _ in places(kind):
        if (landed := drop(board, rows)) is not None:
            after, cleared, height = landed
            found.append((worth(after, cleared, height), turns, moves, after, cleared))
    if not found:
        return None
    found.sort(key=lambda f: -f[0])
    if coming:
        def ahead(f):
            then = [worth(*d) for _, _, rows, _ in places(coming) if (d := drop(f[3], rows)) is not None]
            return f[0] + max(then, default=-1e6)
        return max(found[:6], key=ahead)[1:]
    return found[0][1:]


def find_board(im):
    """(left, top, page scale) of the board's black frame on the green display."""
    grey, wide = im.convert("L").point(lambda v: 0 if v < 30 else 255).tobytes(), im.width
    line = bytes(110)
    at = -1
    while (at := grey.find(line, at + 1)) >= 0:
        x, y = at % wide, at // wide
        end = x
        while end < wide and grey[y * wide + end] == 0:
            end += 1
        long, down = end - x, 0
        while y + down < im.height and grey[(y + down) * wide + x] == 0:
            down += 1
        if abs(down / long - 446 / FRAME) < .04 and any(
                all(abs(a - b) < 14 for a, b in zip(im.getpixel((x + long // 2, y + i)), GROUND)) for i in range(1, 5)):
            return x, y, long / FRAME
        at = y * wide + end
    return None


def play(grab, click, press, stopped, step, lines=LINES):
    """Plays on until `lines` lines are gone or the game is over; returns how it went, for the user."""
    end = time.monotonic() + 8
    while (found := find_board(grab(None))) is None:
        if stopped() or time.monotonic() > end:
            raise GameError("no Tetris board of the page https://chvin.github.io/react-tetris/?lan=en is fully visible. "
                            "Open that page, close what covers it, then hand over again")
        time.sleep(.2)
    left, top, scale = found

    def look():
        """(the rows as bits, the piece that comes next)."""
        first = FIRST * scale
        im = grab((left, top, round(left + first + (NEXT[0] + 4 * CELL) * scale), round(top + 446 * scale))).convert("L")
        dark = lambda x, y: im.getpixel((round(first + x * scale), round(first + y * scale))) < INK
        rows = [sum(dark(CELL * x, CELL * y) << x for x in range(WIDE)) for y in range(HIGH)]
        shown = [[int(dark(NEXT[0] + CELL * x, NEXT[1] + CELL * y)) for x in range(4)] for y in range(2)]
        columns = [c for c in zip(*(r for r in shown if any(r))) if any(c)]  # the box is not centred the same for all
        return rows, next((kind for kind, (shape, *_) in PIECES.items() if tuple(zip(*columns)) == shape), None)

    def arrived(rows, kind):
        """Is the piece there, not turned or moved yet, over the ground as it should be?"""
        shape, (row, column), _ = PIECES[kind]
        piece = [sum(on << column + i for i, on in enumerate(r)) for r in shape]
        for down in range(HIGH):
            want = board[:]
            for i, r in enumerate(piece):
                if 0 <= row + down + i < HIGH:
                    if want[row + down + i] & r:
                        return False
                    want[row + down + i] |= r
            if want == rows:
                return True
        return False

    click(round(left + 114 * scale), round(top + 446 * scale + 40 * scale))  # the keys go to this page
    board = [0] * HIGH
    press("r")  # a game going on is given up
    end, kind, asked = time.monotonic() + 9, None, time.monotonic()
    while kind is None:
        left, top, scale = find_board(grab(None)) or (left, top, scale)  # the page still moves a little
        rows, _ = look()
        if sum(bin(r).count("1") for r in rows) == 4:  # all of the first piece is in the picture
            kind = next((k for k in PIECES if arrived(rows, k)), None)
        elif not rows[0] and time.monotonic() - asked > 1:  # the display ran its little show and waits
            asked = time.monotonic()
            press("space")
        if stopped() or time.monotonic() > end:
            raise GameError("the game does not start")
        time.sleep(.01)
    gone = pieces = 0
    began = told = time.monotonic()
    while True:
        waited = again = time.monotonic()
        while True:  # until the piece is there and the last one is part of the ground
            if stopped():
                press("p")
                raise GameError("stopped")
            rows, after = look()
            if after and arrived(rows, kind):
                break
            if time.monotonic() - again > .4:
                again = time.monotonic()
                left, top, scale = find_board(grab(None)) or (left, top, scale)
            if time.monotonic() - waited > LOST_S:
                if sum(r == FULL for r in rows) > 3 or not any(rows):
                    return f"Oyun bitti: {gone} satır, {pieces} parça."
                raise GameError("the board is not as expected. Hand over again: it starts a new game")
            time.sleep(.004)
        best = choose(board, kind, after)
        if best is None:
            return f"Oyun bitti: {gone} satır, {pieces} parça."
        turns, moves, board, cleared = best
        for key in ["up"] * turns + ["right" if moves > 0 else "left"] * abs(moves) + ["space"]:
            press(key)
        gone, pieces, kind = gone + cleared, pieces + 1, after
        if time.monotonic() - told > 1:
            told = time.monotonic()
            step(f"Tetris {gone}")
        if gone >= lines:
            time.sleep(1)
            press("p")
            return f"Tetris'te {gone} satır sildim: {pieces} parça, {time.monotonic() - began:.0f} saniye. Oyun duraklatıldı."
