"""Drawing with the mouse in a paint program or on a whiteboard: whole strokes, as fast as the program follows."""
from __future__ import annotations

import ctypes
import math
import re
import time
from ctypes import wintypes

import winapps
from freefall.act.events import OSEvent

# Paint's own twenty, by the names a model gives them.
COLOURS = dict(black=(0, 0, 0), gray=(127, 127, 127), darkred=(136, 0, 21), red=(237, 28, 36), orange=(255, 127, 39),
               yellow=(255, 242, 0), green=(34, 177, 76), blue=(0, 162, 232), darkblue=(63, 72, 204), purple=(163, 73, 164),
               white=(255, 255, 255), lightgray=(195, 195, 195), brown=(185, 122, 87), pink=(255, 174, 201), gold=(255, 201, 14),
               beige=(239, 228, 176), lightgreen=(181, 230, 29), lightblue=(153, 217, 234), bluegray=(112, 146, 190),
               lavender=(200, 191, 231), grey=(127, 127, 127), lightgrey=(195, 195, 195))
LINE = re.compile(r"paint (?:(?P<colour>" + "|".join(sorted(COLOURS, key=len, reverse=True)) + r"|#[0-9a-f]{6}) )?"
                  r"(?P<filled>filled )?(?P<how>smooth |circle |ellipse |rect )?(?P<at>-?[\d.]+(?:[ ,]+-?[\d.]+)+)", re.I)
POINT_S = .012  # a web page sees the mouse once a frame or so
PAINT_S = .001  # Paint takes every point
FILL_S = .004  # but not every one of the long rows of a filling
MARGIN = 5  # pixels between Paint's picture and the edge of its view
EDGE, LOOKS = 10, 12  # pixels in a row that make a picture's edge; lines it is looked for along
STEP = 7  # pixels between the points of a curve
ROW = 2  # pixels between the rows of the filling
SWATCH = 12  # pixels of one colour in a row: a field of the palette
BRUSH = 19.3  # fields from the palette's first to the brushes


def points(how: str, numbers: list[float]) -> list[tuple[float, float]]:
    """The points a stroke goes through. ValueError: why there are none."""
    if how == "circle":
        if len(numbers) != 3:
            raise ValueError("write paint circle X Y R")
        x, y, r = numbers
        return _round(x, y, r, r)
    if how in ("ellipse", "rect"):
        if len(numbers) != 4:
            raise ValueError(f"write paint {how} X Y W H (its box)")
        x, y, w, h = numbers
        if how == "rect":
            return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        return _round(x + w / 2, y + h / 2, w / 2, h / 2)
    if len(numbers) < 4 or len(numbers) % 2:
        raise ValueError("a stroke needs two or more points, each X Y")
    through = list(zip(numbers[::2], numbers[1::2]))
    return _curve(through) if how == "smooth" and len(through) > 2 else through


def _round(x, y, rx, ry):
    n = max(12, int(math.pi * (rx + ry) / STEP))
    return [(x + rx * math.cos(2 * math.pi * i / n), y + ry * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


def _curve(p):
    """A smooth line through all of them (Catmull-Rom)."""
    closed = p[0] == p[-1]
    p = [p[-2] if closed else p[0], *p, p[1] if closed else p[-1]]
    out = [p[1]]
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        n = max(1, int(math.dist(b, c) / STEP))
        for i in range(1, n + 1):
            t = i / n
            out.append(tuple(.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                   + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out


def canvas(hwnd: int) -> tuple[int, int, int, int] | None:
    """The part of Paint's picture that shows, on the screen; None in another program."""
    view = winapps._class(hwnd) == "MSPaintApp" and winapps.user32.FindWindowExW(hwnd, None, "MSPaintView", None)
    inside = view and winapps.user32.FindWindowExW(view, None, None, None)
    if not inside:
        return None
    size = wintypes.RECT()
    winapps.user32.GetClientRect(wintypes.HWND(inside), ctypes.byref(size))  # without its scroll bars
    left, top = winapps.rect(inside)[:2]
    right, bottom = left + size.right, top + size.bottom

    import mss
    with mss.MSS() as screen:
        shot = screen.grab(dict(left=left, top=top, width=right - left, height=bottom - top))
    raw, wide, high = bytes(shot.raw), shot.width, shot.height

    def end(x, y, on, count):
        """Past the last pixels that are not of the bluish ground around the picture; the grips at its edge are smaller."""
        run, at = 0, ((y + on[1] * (count - 1)) * wide + x + on[0] * (count - 1)) * 4
        for i in range(count - 1, -1, -1):
            b, g, r = raw[at:at + 3]
            run = 0 if r < g < b and 8 < b - r < 40 else run + 1
            if run == EDGE:
                return i + EDGE
            at -= (on[1] * wide + on[0]) * 4
        return 0
    # Along many lines: a picture may have the ground's own colour where one of them ends.
    across = max(end(0, y, (1, 0), wide) for y in {2 * MARGIN, *range(2 * MARGIN, high, max(1, high // LOOKS))} if y < high)
    down = max(end(x, 0, (0, 1), high) for x in {2 * MARGIN, *range(2 * MARGIN, wide, max(1, wide // LOOKS))} if x < wide)
    return left + MARGIN, top + MARGIN, left + across, top + down


def shown(area, m) -> tuple[int, int, int, int]:
    """The same part in the screenshot. Its end lies past its last pixel, and may be the edge of the screen."""
    def on(x, y):
        return m.to_shot(min(max(x, m.origin_x), m.origin_x + m.width_pt - 1), min(max(y, m.origin_y), m.origin_y + m.height_pt - 1))
    return *on(*area[:2]), *on(area[2] - 1, area[3] - 1)


def rgb(name: str) -> tuple[int, int, int]:
    """The nearest of the twenty."""
    if not name.startswith("#"):
        return COLOURS[name.lower()]
    want = [int(name[i:i + 2], 16) for i in (1, 3, 5)]
    return min(COLOURS.values(), key=lambda c: sum((a - b) ** 2 for a, b in zip(c, want)))


def brush(box) -> tuple[int, int] | None:
    """Where Paint's brushes are: left of the palette, so many of its fields away."""
    one, two = swatch(COLOURS["black"], box), swatch(COLOURS["gray"], box)
    return (one[0] - round(BRUSH * (two[0] - one[0])), one[1]) if one and two else None


def swatch(colour, box) -> tuple[int, int] | None:
    """Where the palette above the canvas has the colour. Two fields beside each other give the places of their whole row: white,
    gray and black are also in the title bar, whose last white place is the button that closes the window."""
    import mss
    left, top, right, bottom = box
    with mss.MSS() as screen:
        shot = screen.grab(dict(left=left, top=top, width=right - left, height=bottom - top))
    raw, wide, twenty = bytes(shot.raw), shot.width * 4, list(COLOURS.values())
    row, column = divmod(twenty.index(colour), 10)

    def field(colour):  # the last one of it: the first shows the colour in use
        run, found = bytes((*reversed(colour), 255)) * SWATCH, None
        for y in range(shot.height):
            x = raw.rfind(run, y * wide, (y + 1) * wide)
            if x >= 0 and (found is None or x // 4 % shot.width > found[0] + SWATCH):
                found = x // 4 % shot.width, y
        return found
    one, two = field(twenty[row * 10 + 2]), field(twenty[row * 10 + 3])
    if not one or not two or one[1] != two[1] or not SWATCH < two[0] - one[0] < 5 * SWATCH:
        return None
    return left + one[0] + (column - 2) * (two[0] - one[0]) + SWATCH // 2, top + one[1] + SWATCH // 2


def rows(outline: list[tuple[float, float]], step: float | None = None) -> list[list[tuple[float, float]]]:
    """The strokes that fill a closed shape: to and fro, row under row."""
    step = step or ROW
    edges = [(a, b) for a, b in zip(outline, outline[1:] + outline[:1]) if a[1] != b[1]]
    done, open_ = [], []
    y, end = min(p[1] for p in outline) + step, max(p[1] for p in outline)
    while y < end:
        at = sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) for a, b in edges if min(a[1], b[1]) <= y < max(a[1], b[1]))
        spans = list(zip(at[::2], at[1::2]))
        if len(spans) != len(open_):
            done += open_
            open_ = [[] for _ in spans]
        for line, (x1, x2) in zip(open_, spans):
            line += [(x2, y), (x1, y)] if len(line) % 4 else [(x1, y), (x2, y)]
        y += step
    return [line for line in done + open_ if len(line) > 1]


def missed(filling, colour) -> list[list[tuple[float, float]]]:
    """The rows that did not get the colour all along: a busy program skips points of a quick stroke."""
    import mss
    at = [(round(min(a[0], b[0])) + ROW, round(a[1]), round(max(a[0], b[0])) - ROW)
          for line in filling for a, b in zip(line[::2], line[1::2])]
    at = [r for r in at if r[2] - r[0] > ROW]
    if not at:
        return []
    left, top = min(r[0] for r in at), min(r[1] for r in at)
    with mss.MSS() as screen:
        shot = screen.grab(dict(left=left, top=top, width=max(r[2] for r in at) - left + 1, height=max(r[1] for r in at) - top + 1))
    raw, dot = bytes(shot.raw), bytes((*reversed(colour), 255))

    def whole(x1, y, x2):
        start = ((y - top) * shot.width + x1 - left) * 4
        return raw[start:start + (x2 - x1) * 4] == dot * (x2 - x1)
    return [[(x1, y), (x2, y)] for x1, y, x2 in at if not whole(x1, y, x2)]


def stroke(post, through, pause, stopped) -> bool:
    """One stroke with the button held; False when it was broken off."""
    (x, y), whole = through[0], True
    post(OSEvent("mouse_move", x, y))
    time.sleep(POINT_S)
    post(OSEvent("mouse_down", x, y))
    try:
        time.sleep(POINT_S)
        for x, y in through[1:]:
            if stopped():
                whole = False
                break
            post(OSEvent("mouse_drag", x, y))
            time.sleep(pause)
    finally:
        post(OSEvent("mouse_up", x, y))
    time.sleep(POINT_S)
    return whole
