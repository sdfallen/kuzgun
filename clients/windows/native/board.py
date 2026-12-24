"""Explains on the user's screen as a teacher does at a board: sentences one under the other, and beside them a
figure that grows with them. The model says what belongs there (a sentence, a curve, an angle); where it goes on the
screen, how large it is and where each line runs is worked out here.
"""
from __future__ import annotations

import ast
import io
import math
import operator
import re

# As parse_line hands them on.
LINE = re.compile(r"(board|plot|explain)\b[: ]*(.*)", re.S | re.I)
COLOURS = "red orange yellow green mint teal cyan blue indigo purple pink brown gray white black".split()
GRAY = "gray"
TILE = 20  # pixels of the screenshot: the grid free places are looked for in
QUIET = 14  # how much neighbouring pixels may differ where nothing is
BESIDE, UNDER, WORDS = (600, 235), (310, 430), (300, 130)  # the least room: figure beside the words, above them, words alone
MOST = {BESIDE: (880, 430), UNDER: (440, 640), WORDS: (520, 430)}
EDGE, SIDE = 30, 48  # pixels above and under the figure, and beside it, for its labels
NAMES = dict(pi=math.pi, π=math.pi, e=math.e, deg=math.pi / 180)
CALLS = dict(sin=math.sin, cos=math.cos, tan=math.tan, sqrt=math.sqrt, abs=abs, ln=math.log, exp=math.exp,
             log=lambda x, base=10: math.log(x, base), asin=math.asin, acos=math.acos, atan=math.atan,
             cot=lambda x: 1 / math.tan(x), sec=lambda x: 1 / math.cos(x), csc=lambda x: 1 / math.sin(x))
DOES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def formula(text: str):
    """A function of x. ValueError: it is none."""
    text = text.strip().lower().replace("^", "**").replace("√", "sqrt").replace("·", "*").replace("×", "*").replace("−", "-").replace("²", "**2").replace("³", "**3")
    text = re.sub(r"\|([^|]+)\|", r"abs(\1)", text)
    text = re.sub(r"(\d|\))\s*(?=[a-zπ(])", r"\1*", text)  # 2x, 3(x+1)
    text = re.sub(r"\b(x|pi|π)\s*(?=\()", r"\1*", text)
    try:
        tree = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError):
        raise ValueError(f"{text!r} is no formula") from None

    def build(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return lambda x: node.value
        if isinstance(node, ast.Name) and (node.id == "x" or node.id in NAMES):
            return (lambda x: x) if node.id == "x" else (lambda x: NAMES[node.id])
        if isinstance(node, ast.UnaryOp) and type(node.op) in DOES:
            of, does = build(node.operand), DOES[type(node.op)]
            return lambda x: does(of(x))
        if isinstance(node, ast.BinOp) and type(node.op) in DOES:
            a, b, does = build(node.left), build(node.right), DOES[type(node.op)]
            return lambda x: does(a(x), b(x))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CALLS and not node.keywords:
            call, of = CALLS[node.func.id], [build(a) for a in node.args]
            return lambda x: call(*(o(x) for o in of))
        raise ValueError(f"{text!r} is no formula of x")
    does = build(tree)

    def value(x):
        try:
            y = does(x)
            return float(y) if isinstance(y, (int, float)) and math.isfinite(y) else None
        except (ArithmeticError, ValueError, TypeError):
            return None
    return value


def number(text: str) -> float:
    value = formula(text)(0.0)
    if value is None or "x" in re.sub("exp", "", text.lower()):
        raise ValueError(f"{text!r} is no number")
    return value


def places(jpeg: bytes, taken=()) -> tuple[list[list[bool]], object]:
    """Which tiles of the screenshot have nothing in them, and the mean colour of each."""
    from PIL import Image, ImageChops
    shot = Image.open(io.BytesIO(jpeg)).convert("RGB")
    cols, rows = shot.width // TILE, shot.height // TILE
    gray = shot.convert("L")
    apart = ImageChops.lighter(ImageChops.difference(gray, ImageChops.offset(gray, 2, 0)), ImageChops.difference(gray, ImageChops.offset(gray, 0, 2)))
    busy = apart.point(lambda p: 255 if p > QUIET else 0).crop((0, 0, cols * TILE, rows * TILE)).resize((cols, rows), Image.BOX).load()
    free = [[busy[c, r] < 1 for c in range(cols)] for r in range(rows)]
    for x, y, w, h in taken:
        for r in range(max(0, int(y // TILE)), min(rows, int((y + h) // TILE) + 1)):
            for c in range(max(0, int(x // TILE)), min(cols, int((x + w) // TILE) + 1)):
                free[r][c] = False
    return free, shot.crop((0, 0, cols * TILE, rows * TILE)).resize((cols, rows), Image.BOX)


def largest(free, least, most) -> tuple[int, int, int, int] | None:
    """The free place that holds the most, no more than `most` of it counted. In pixels."""
    rows, cols = len(free), len(free[0])
    best, worth, high = None, 0, [0] * cols
    for r in range(rows):
        for c in range(cols):
            high[c] = high[c] + 1 if free[r][c] else 0
        for c in range(cols):
            low = high[c]
            for to in range(c, cols):
                low = min(low, high[to])
                w, h = (to - c + 1) * TILE, low * TILE
                if h < least[1]:
                    break
                if w < least[0]:
                    continue
                here = min(w, most[0]) * min(h, most[1])
                # Of two that hold the same, the one nearer the middle of the screen.
                here -= abs((c + to + 1) / 2 - cols / 2) + abs(r + 1 - low / 2 - rows / 2)
                if here > worth:
                    best, worth = (c * TILE, (r + 1) * TILE - h, w, h), here
    return best


def place(jpeg: bytes, size, taken=(), figure=True) -> dict:
    """Where a lesson goes: x y w h, whether the screen is calm there, the colour under it, how it is laid out."""
    free, colours = places(jpeg, taken)
    wide, high = size
    for least in (BESIDE, UNDER) if figure else (WORDS,):
        if not (at := largest(free, least, MOST[least])):
            continue
        x, y, w, h = at
        most = MOST[least]
        w2, h2 = min(w - 16, most[0]), min(h - 16, most[1])
        # As near to the middle of the screen as the place lets it.
        x = min(max(x + 8, (wide - w2) / 2), x + w - 8 - w2)
        y = min(max(y + 8, (high - h2) / 2), y + h - 8 - h2)
        ground = colours.crop((int(x // TILE), int(y // TILE), int((x + w2) // TILE), int((y + h2) // TILE))).resize((1, 1)).getpixel((0, 0))
        return dict(x=x, y=y, w=w2, h=h2, calm=True, ground="#%02x%02x%02x" % ground, beside=least == BESIDE)
    # The screen is full: a sheet of its own, where it hides the least.
    w, h = (700, 330) if figure else (440, 200)
    cols, rows = w // TILE, h // TILE

    def hides(at):
        c, r = at
        covered = sum(not free[r2][c2] for r2 in range(r, r + rows) for c2 in range(c, c + cols))
        return covered + 40 * sum(c * TILE < x2 + w2 and x2 < c * TILE + w and r * TILE < y2 + h2 and y2 < r * TILE + h for x2, y2, w2, h2 in taken)
    c, r = min(((c, r) for r in range(1, len(free) - rows - 1) for c in range(1, len(free[0]) - cols)), key=hides)
    return dict(x=c * TILE, y=r * TILE, w=w, h=h, calm=False, ground="#16161a", beside=figure)


def steps(low: float, high: float, by_pi: bool) -> list[tuple[float, str]]:
    """The marks on an axis, with their names."""
    if by_pi:
        unit = math.pi / 2
        while (high - low) / unit > 9:
            unit *= 2
        out = []
        for k in range(math.ceil(low / unit - 1e-9), math.floor(high / unit + 1e-9) + 1):
            halves = round(k * unit / (math.pi / 2))
            top = halves if halves % 2 else halves // 2
            name = ("-" if top < 0 else "") + ("" if abs(top) == 1 else str(abs(top))) + "π" + ("/2" if halves % 2 else "")
            out.append((k * unit, name if halves else "0"))
        return out
    rough = (high - low) / 7
    power = 10 ** math.floor(math.log10(rough))
    unit = next(n * power for n in (1, 2, 5, 10) if n * power >= rough)
    return [(k * unit, f"{k * unit:.6g}".replace(".", ",")) for k in range(math.ceil(low / unit - 1e-9), math.floor(high / unit + 1e-9) + 1)]


class Board:
    """The place of one lesson, and the figure in it. All in pixels of the screenshot."""

    def __init__(self, at: dict, figure: bool):
        self.at, self.curves, self.names, self.ink = at, 0, {}, []
        x, y, w, h = (at[k] for k in "xywh")
        self.figure = None
        self.words = (x + 4, y, w - 8, h)
        if figure and at["beside"]:
            part = min(w * .5, h * 1.45)
            self.figure, self.words = (x, y, part, h), (x + part + 26, y, w - part - 30, h)
        elif figure:
            part = min(h * .5, w * .8)
            self.figure, self.words = (x, y, w, part), (x + 4, y + part + 14, w - 8, h - part - 14)

    # ---------------------------------------------------------------- figure
    def axes(self, what: str) -> dict:
        """board x -4 4 y -2 2  |  board blank x 0 6 y 0 4"""
        blank = bool(re.match(r"\s*(blank|plain|empty|no axes)\b", what, re.I))
        found = re.search(r"x\s*[:=]?\s*(\S+?)(?:\s+to\s+|\s*\.\.\s*|[\s,]+)(\S+?)[\s,;]+y\s*[:=]?\s*(\S+?)(?:\s+to\s+|\s*\.\.\s*|[\s,]+)(\S+)", what, re.I)
        if not found:
            raise ValueError("write board x FROM TO y FROM TO")
        x0, x1, y0, y1 = (number(v) for v in found.groups())
        if not (x0 < x1 and y0 < y1):
            raise ValueError("each axis goes from the smaller number to the larger")
        x, y, w, h = self.figure
        w, h = w - 2 * SIDE, h - 2 * EDGE
        sx, sy = w / (x1 - x0), h / (y1 - y0)
        if blank or max(sx, sy) / min(sx, sy) < 1.8:  # circles stay round and angles true
            if not blank:  # the plane goes on where there is room
                if sx > sy:
                    more = w / sy - (x1 - x0)
                    x0, x1 = x0 - more / 2, x1 + more / 2
                else:
                    more = h / sx - (y1 - y0)
                    y0, y1 = y0 - more / 2, y1 + more / 2
            sx = sy = min(sx, sy)
        self.x0, self.x1, self.y0, self.y1, self.sx, self.sy = x0, x1, y0, y1, sx, sy
        self.left = x + SIDE + (w - sx * (x1 - x0)) / 2
        self.foot = y + EDGE + sy * (y1 - y0)  # beside the first sentence, when it is not as high as its place
        self.names, self.ink, self.seen = {}, [], []
        if blank:
            return dict(lines=[], notes=[])
        across, up = min(max(0, y0), y1), min(max(0, x0), x1)
        o = self.to(up, across)
        lines = [self.line([(self.to(x0, 0)[0] - 8, o[1]), (self.to(x1, 0)[0] + 12, o[1])], GRAY, 2, tip=True),
                 self.line([(o[0], self.to(0, y0)[1] + 8), (o[0], self.to(0, y1)[1] - 12)], GRAY, 2, tip=True)]
        notes = [self.note(self.to(x1, 0)[0] + 20, o[1] - 3, "x", GRAY), self.note(o[0], self.to(0, y1)[1] - 22, "y", GRAY)]
        for v, name in steps(x0, x1, bool(re.search("pi|π", found[1] + found[2], re.I))):
            if abs(v - up) > 1e-9 and x0 + (x1 - x0) * .02 <= v <= x1 - (x1 - x0) * .02:
                px = self.to(v, 0)[0]
                lines.append(self.line([(px, o[1] - 4), (px, o[1] + 4)], GRAY, 1.5))
                notes.append(self.note(px, o[1] + 14, name, GRAY, 12))
        for v, name in steps(y0, y1, bool(re.search("pi|π", found[3] + found[4], re.I))):
            if abs(v - across) > 1e-9 and y0 + (y1 - y0) * .02 <= v <= y1 - (y1 - y0) * .02:
                py = self.to(0, v)[1]
                lines.append(self.line([(o[0] - 4, py), (o[0] + 4, py)], GRAY, 1.5))
                notes.append(self.note(o[0] - 10 - 3.4 * len(name), py, name, GRAY, 12))
        return dict(lines=lines, notes=notes)

    def to(self, x: float, y: float) -> tuple[float, float]:
        return self.left + (x - self.x0) * self.sx, self.foot - (y - self.y0) * self.sy

    def line(self, points, colour, width=3.0, tip=False, dashed=False) -> dict:
        for (ax, ay), (bx, by) in zip(points, points[1:]):  # where labels had better not stand
            n = max(1, int(math.dist((ax, ay), (bx, by)) / 6))
            self.ink += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
        return dict(pts=[[round(x, 1), round(y, 1)] for x, y in points], color=colour, width=width, tip=tip, dashed=dashed)

    @staticmethod
    def box(x, y, text) -> tuple[float, float, float, float]:
        return x - 4 * len(text) - 3, y - 9, x + 4 * len(text) + 3, y + 9

    def note(self, x, y, text, colour, size=14, of="") -> dict:
        """`of`: what it names; a new name of the same thing takes the place of the old one."""
        of = of or f"{x:.0f} {y:.0f}"
        self.names[of] = self.box(x, y, text)
        return dict(x=round(x, 1), y=round(y, 1), text=text, color=colour, size=size, of=of)

    def name(self, text, colour, tries, of) -> list[dict]:
        """A label at the place that hides the least; the first ones are the better ones."""
        if not text:
            return []
        left, top, w, h = self.figure
        half = min(4 * len(text) + 3, w / 2)
        others = [b for what, b in self.names.items() if what != of]

        def hides(at):
            a = self.box(*at, text)
            return (12 * sum(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for b in others)
                    + sum(a[0] < x < a[2] and a[1] < y < a[3] for x, y in self.ink))
        inside = [(min(max(x, left + half), left + w - half), min(max(y, top + 9), top + h - 9)) for x, y in tries]
        return [self.note(*min(inside, key=hides), text, colour, of=of)]

    def plot(self, what: str) -> dict:
        """sin(x) "y = sin x" blue  |  point X Y "A"  |  line X1 Y1 X2 Y2 "5"  |  angle AX AY BX BY CX CY "30°"  |  circle X Y R"""
        if self.figure is None or not hasattr(self, "sx"):
            raise ValueError("write the board line first")
        what = what.strip()
        label = ""
        if quoted := re.search(r'"([^"]*)"', what):
            label, what = quoted[1].strip()[:40], (what[:quoted.start()] + " " + what[quoted.end():]).strip()
        words = what.split()
        colour, dashed, width = "", False, 3.0
        while words and (words[-1].lower() in COLOURS or re.fullmatch(r"dashed|dotted|thin|thick|filled|(color|colour)=\S+", words[-1], re.I)):
            word = words.pop().lower().split("=")[-1]
            dashed = dashed or word in ("dashed", "dotted")
            width = dict(thin=2.0, thick=4.5).get(word, width)
            colour = word if word in COLOURS else colour
        what = " ".join(words)
        kind = re.match(r"(point|dot|line|segment|polygon|triangle|shape|angle|circle|vector|arrow)\b(.*)", what, re.I)
        if not kind:
            return self.curve(what, label, colour, dashed, width)
        kind, rest = kind[1].lower(), re.sub(r"\(\s*([^(),]+),\s*([^(),]+)\)", r" \1 \2 ", kind[2])
        n = [number(v) for v in re.split(r"[\s,;]+", rest.strip()) if v]
        if kind in ("point", "dot"):
            if len(n) != 2:
                raise ValueError("write plot point X Y")
            x, y = self.to(*n)
            colour = colour or "red"
            mx, my = self.middle()
            out = math.copysign(1, x - mx or 1), math.copysign(1, y - my or -1)
            far = 10 + 4 * len(label)
            tries = [(x + a * far, y + b * d) for d in (13, 22) for a, b in (out, (out[0], -out[1]), (-out[0], out[1]), (-out[0], -out[1]), (0, out[1]), (0, -out[1]))]
            return dict(lines=[], dots=[dict(x=round(x, 1), y=round(y, 1), color=colour)], notes=self.name(label, colour, tries, f"point {x:.0f} {y:.0f}"))
        if kind == "circle":
            if len(n) != 3:
                raise ValueError("write plot circle X Y R")
            (x, y), r = self.to(*n[:2]), n[2]
            points = [(x + r * self.sx * math.cos(a / 40 * math.pi), y - r * self.sy * math.sin(a / 40 * math.pi)) for a in range(81)]
            colour = colour or "blue"
            return dict(lines=[self.line(points, colour, width, dashed=dashed)],
                        notes=self.name(label, colour, [(x + a * (r * self.sx * .72 + 10 + 4 * len(label)), y + b * (r * self.sy * .72 + 9)) for a, b in ((1, -1), (-1, -1), (1, 1), (-1, 1))],
                                        f"circle {x:.0f} {y:.0f} {r}"))
        if len(n) < 4 or len(n) % 2:
            raise ValueError(f"plot {kind} needs its points, each X Y")
        points = [self.to(*p) for p in zip(n[::2], n[1::2])]
        if kind == "angle":
            if len(points) != 3:
                raise ValueError("write plot angle with three points: on one side, the corner, on the other side")
            return self.angle(points, label, colour or "orange")
        if kind in ("polygon", "triangle", "shape") and points[0] != points[-1]:
            points.append(points[0])
        colour = colour or "ink"
        (ax, ay), (bx, by) = points[:2]
        mx, my = self.middle()
        self.seen += points
        long = math.dist((ax, ay), (bx, by)) or 1
        nx, ny = (by - ay) / long, (ax - bx) / long
        if ((ax + bx) / 2 - mx) * nx + ((ay + by) / 2 - my) * ny < 0:  # to the outside of the figure
            nx, ny = -nx, -ny
        far = 11 + 4 * len(label) * abs(nx)
        tries = [(ax + (bx - ax) * along + side * nx * far, ay + (by - ay) * along + side * ny * far)
                 for along in (.5, .35, .65, .2, .8) for side in (1, -1)]
        line = self.line(points, colour, width, tip=kind in ("vector", "arrow"), dashed=dashed)
        return dict(lines=[line], notes=self.name(label, colour, tries, "line " + " ".join(f"{x:.0f} {y:.0f}" for x, y in sorted(points[:2]))))

    def middle(self) -> tuple[float, float]:
        """The middle of the lines drawn so far, else of the figure."""
        if seen := self.seen:
            return (min(p[0] for p in seen) + max(p[0] for p in seen)) / 2, (min(p[1] for p in seen) + max(p[1] for p in seen)) / 2
        x, y, w, h = self.figure
        return x + w / 2, y + h / 2

    def angle(self, points, label, colour) -> dict:
        a, b, c = points
        one, two = math.atan2(a[1] - b[1], a[0] - b[0]), math.atan2(c[1] - b[1], c[0] - b[0])
        turn = (two - one + math.pi) % (2 * math.pi) - math.pi
        r = min(30, .45 * min(math.dist(a, b), math.dist(b, c)))
        if abs(abs(turn) - math.pi / 2) < .02:
            r *= .55
            u, v = (math.cos(one) * r, math.sin(one) * r), (math.cos(two) * r, math.sin(two) * r)
            arc = [(b[0] + u[0], b[1] + u[1]), (b[0] + u[0] + v[0], b[1] + u[1] + v[1]), (b[0] + v[0], b[1] + v[1])]
            if label in ("90°", "90"):
                label = ""  # the little square says it
        else:
            arc = [(b[0] + r * math.cos(one + turn * k / 14), b[1] + r * math.sin(one + turn * k / 14)) for k in range(15)]
        mid, far = one + turn / 2, r + 13 + 2.5 * len(label)
        if abs(turn) < .5:
            far += 14
        return dict(lines=[self.line(arc, colour, 2.5)],
                    notes=self.name(label, colour, [(b[0] + (far + d) * math.cos(mid + t), b[1] + (far + d) * math.sin(mid + t))
                                                    for d in (0, 12, 26) for t in (0, turn / 5, -turn / 5)], f"angle {b[0]:.0f} {b[1]:.0f} {mid:.1f}"))

    def curve(self, what, label, colour, dashed, width) -> dict:
        colour = colour or ("blue", "orange", "green", "purple", "pink")[self.curves % 5]
        if upright := re.fullmatch(r"x\s*=\s*(.+)", what):
            x = number(upright[1])
            points = [self.to(x, self.y0), self.to(x, self.y1)]
            return dict(lines=[self.line(points, colour, width, dashed=dashed)], notes=self.name(label, colour, [(points[1][0] + s * (10 + 4 * len(label)), points[1][1] + 6) for s in (1, -1)], what))
        value = formula(re.sub(r"^\s*(y|[a-z]\s*\(\s*x\s*\))\s*=\s*", "", what, flags=re.I))
        self.curves += 1
        many, runs, run, before = 220, [], [], None
        for i in range(many + 1):
            x = self.x0 + (self.x1 - self.x0) * i / many
            y = value(x)
            inside = y is not None and self.y0 <= y <= self.y1
            if y is not None and before is not None and (inside or run):
                # Where it leaves the board it is cut at the edge; a jump, as of the tangent, is no line.
                if inside != bool(run) and abs(y - before[1]) < (self.y1 - self.y0) * 2:
                    edge = self.y1 if (y if not inside else before[1]) > self.y1 else self.y0
                    part = (edge - before[1]) / (y - before[1])
                    if 0 <= part <= 1:
                        run.append((before[0] + (x - before[0]) * part, edge))
            if inside:
                run.append((x, y))
            elif run:
                runs.append(run)
                run = []
            before = (x, y) if y is not None else None
        runs = [r for r in [*runs, run] if len(r) > 1]
        if not runs:
            raise ValueError(f"nothing of {what!r} lies in this part of the plane")
        lines = [self.line([self.to(*p) for p in r[::2] + ([r[-1]] if len(r) % 2 == 0 else [])], colour, width, dashed=dashed) for r in runs]
        # Its name stands at a peak, or else near its end.
        whole = max(runs, key=len)
        top = max(whole, key=lambda p: p[1])
        half = 4 * len(label) + 6
        tries = []
        for p, side in ((top, 0), (whole[int(len(whole) * .85)], -1), (whole[int(len(whole) * .85)], 1), (whole[int(len(whole) * .15)], 1)):
            x, y = self.to(*p)
            tries.append((x + side * half, y - 15))
        return dict(lines=lines, notes=self.name(label, colour, tries, what))


def do(line: str, board: Board | None, jpeg: bytes, size, taken=()) -> tuple[Board, list[tuple[str, dict]]]:
    """The board after one more line, and what the client has to draw for it. ValueError: why nothing."""
    kind, rest = LINE.fullmatch(line.strip()).groups()
    kind, out = kind.lower(), []
    if kind == "board" or board is None:
        if kind == "plot":
            raise ValueError("write the board line first")
        if kind == "board" and board and board.figure:  # another figure in the place of the first
            out.append(("figure", dict(wipe=True)))
        else:
            if board:
                taken = [*taken, tuple(board.at[k] for k in "xywh")]
            board = Board(place(jpeg, size, taken, kind == "board"), kind == "board")
            x, y, w, h = board.words
            out.append(("sheet", dict(board.at, words=dict(x=x, y=y, w=w, h=h))))
    if kind == "board":
        out.append(("figure", board.axes(rest)))
    elif kind == "plot":
        out.append(("figure", board.plot(rest)))
    else:
        quoted = re.match(r'"(.*)"\s*(?:(?:color|colour)=)?(\w*)\s*$', rest.strip(), re.S)
        text, colour = (quoted[1], quoted[2].lower()) if quoted else (rest.strip(' "'), "")
        out.append(("explain", dict(text=text.replace("\\n", " ").replace('\\"', '"').strip(), color=colour if colour in COLOURS else "ink")))
    return board, out
