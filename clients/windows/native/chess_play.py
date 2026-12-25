"""Plays whole chess games: against a website's computer opponent, and against the user on their phone or a friend (Room).

The planner opens the page and starts the game; `open "chess engine"` then hands
the board to this module: it reads the board from the screen, lets the local
Stockfish pick the move and clicks it, about half a second per move. A vision
model needs 5-18 s for one move, and often plays an illegal one.

On such a page only against a computer: these sites forbid engine help against
people. The page's title must say so (COMPUTER_PAGES), and is checked again before
every move. A person is played in a Room: a private game on an open server made for
people and programs at one board, with whoever was given its link.

The board is read without knowing the site's pieces or colours: a square is
occupied when its middle has texture. All 64 squares must match the position
after exactly one legal move, so a popup or a half-finished animation is never
taken for a move.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import winapps

COMPUTER_PAGES = ("against the computer", "bilgisayara karsi")
THINK_MS = 300
REPLY_S = 90  # a strong bot may think this long
CELLS = range(36, 125)  # square size in px
START = "rnbqkbnrpppppppp" + "." * 32 + "PPPPPPPPRNBQKBNR"  # a8..h8, ..., a1..h1


class ChessError(Exception):
    """Why the engine cannot play (on); written for the planner."""


def sq(name: str) -> int:
    return "abcdefgh".index(name[0]) + 8 * (8 - int(name[1]))


def apply(board: str, move: str) -> str:
    """The board after a legal move (e2e4, e7e8q; castling is the king's move)."""
    b, a, z = list(board), sq(move[:2]), sq(move[2:4])
    piece, b[a] = b[a], "."
    if piece in "Pp" and a % 8 != z % 8 and b[z] == ".":
        b[a // 8 * 8 + z % 8] = "."  # en passant
    if piece in "Kk" and abs(a - z) == 2:
        rook = a // 8 * 8 + (7 if z > a else 0)
        b[(a + z) // 2], b[rook] = b[rook], "."
    b[z] = (move[4].upper() if piece == "P" else move[4]) if len(move) == 5 else piece
    return "".join(b)


class Engine:
    def __init__(self):
        exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stockfish", "stockfish.exe")
        if not os.path.isfile(exe):
            raise ChessError("the chess engine is not installed; play the moves yourself")
        self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        self._ask("isready", "readyok")

    def _ask(self, words, last):
        self.p.stdin.write(words + "\n")
        self.p.stdin.flush()
        out = []
        for line in self.p.stdout:
            out.append(line.strip())
            if line.startswith(last):
                return out
        raise ChessError("the chess engine stopped")

    def answer(self, fen):
        """The best move in a position, as the server reads it: Ng1f3, exd5 as e4d5, O-O, e7e8=Q."""
        move = self._ask(f"position fen {fen}\ngo movetime {THINK_MS}", "bestmove")[-1].split()[1]
        rows = re.sub(r"\d", lambda n: "." * int(n[0]), fen.split()[0]).replace("/", "")
        piece = rows[sq(move[:2])].upper()
        if piece == "K" and move[0] == "e" and move[2] in "gc":
            return "O-O" if move[2] == "g" else "O-O-O"
        return ("" if piece == "P" else piece) + move[:4] + ("=" + move[4].upper() if len(move) == 5 else "")

    def _position(self, moves):
        return "position startpos" + (" moves " + " ".join(moves) if moves else "") + "\n"

    def legal(self, moves):
        lines = self._ask(self._position(moves) + "go perft 1", "Nodes")
        return [m for m, sep, _ in (line.partition(":") for line in lines) if sep and len(m) in (4, 5) and m[1].isdigit()]

    def best(self, moves):
        move = self._ask(self._position(moves) + f"go movetime {THINK_MS}", "bestmove")[-1].split()[1]
        return None if move == "(none)" else move

    def in_check(self, moves):
        return bool(self._ask(self._position(moves) + "d", "Checkers")[-1].partition(":")[2].strip())

    def close(self):
        self.p.kill()


def _lines(im, vertical):
    """How strong an edge runs along each column (or row) of a gray image."""
    w, h = im.size
    moved = ImageChops.offset(im, 1, 0) if vertical else ImageChops.offset(im, 0, 1)
    size = (w, 1) if vertical else (1, h)
    edge = list(ImageChops.difference(im, moved).resize(size, Image.Resampling.BOX).tobytes())
    edge[0] = 0
    return [max(edge[max(0, i - 1):i + 2]) for i in range(len(edge))]


def _combs(lines, cells, keep):
    """(weakest line, start, cell) of the best 9 equally spaced lines. The two
    outer ones may be weak: a board can sit on a background like its own."""
    found = []
    for c in cells:
        for x in range(len(lines) - 8 * c):
            weakest = min(lines[x + c:x + 8 * c:c])
            if weakest > 3:
                found.append((weakest, x, c))
    found.sort(reverse=True)
    return found[:keep]


class Board:
    """Where the board is, which side is at the bottom, and what a piece looks like."""

    def __init__(self, x, y, cell):
        self.x, self.y, self.cell = x, y, cell
        self.white_below = True
        self.level = 0.0

    def centre(self, square):
        col, row = square % 8, square // 8
        if not self.white_below:
            col, row = 7 - col, 7 - row
        return self.x + col * self.cell + self.cell // 2, self.y + row * self.cell + self.cell // 2

    def patch(self, im, square):
        cx, cy = self.centre(square)
        r = self.cell * 3 // 10
        return im.crop((cx - r, cy - r, cx + r, cy + r))

    def texture(self, im):
        return [ImageStat.Stat(self.patch(im, s)).stddev[0] for s in range(64)]

    def occupied(self, im):
        return [t > self.level for t in self.texture(im)]

    def calibrate(self, im) -> bool:
        """True when the start position is on the board; learns the texture level."""
        tex = self.texture(im)
        empty, full = max(tex[16:48]), min(tex[:16] + tex[48:])
        if full < 8 or full < 1.5 * empty:
            return False
        mean = [ImageStat.Stat(self.patch(im, s)).mean[0] for s in range(64)]
        light = [mean[s] for s in range(16, 48) if (s // 8 + s) % 2 == 0]
        dark = [mean[s] for s in range(16, 48) if (s // 8 + s) % 2]
        if min(light) <= max(dark):
            return False
        self.level = (max(empty, 1) * full) ** .5
        self.white_below = sum(mean[48:]) > sum(mean[:16])
        return True


def find_board(im):
    """The board in its start position on a gray screenshot, or None."""
    w, h = im.size
    for _, x, c in _combs(_lines(im, True), CELLS, 60):
        strip = im.crop((x, 0, x + 8 * c, h))
        for _, y, _ in _combs(_lines(strip, False), (c,), 6):
            board = Board(x, y, c)
            if board.calibrate(im):
                return board
    return None


def seen_move(board, before, position, im, legal):
    """The one legal move that turns `position` into the board on `im`, or None."""
    now = board.occupied(im)
    fits = [m for m in legal if [p != "." for p in apply(position, m)] == now]
    if len(fits) > 1:
        # Captures by the same piece: the square whose picture changed. Promotions
        # look alike here; a queen is by far the usual one.
        def change(m):
            a, b = board.patch(before, sq(m[2:4])), board.patch(im, sq(m[2:4]))
            return ImageStat.Stat(ImageChops.difference(a, b)).mean[0], m.endswith("q")
        fits.sort(key=change, reverse=True)
    return fits[0] if fits else None


def play(grab, click, stopped, step, title=None):
    """Play until the game ends; returns how it ended, for the user. grab() -> gray screen
    image, click(x, y), stopped() -> bool, step(move) after each of ours."""
    title = title or (lambda: winapps._title(winapps.foreground()))

    def check():
        if stopped():
            raise ChessError("stopped")
        if not any(page in winapps.fold(title()) for page in COMPUTER_PAGES):
            raise ChessError("the chess engine only plays against the computer, with that page in front: open "
                             '"https://www.chess.com/play/computer" and start a game there first')
    check()
    end = time.monotonic() + 4  # the click that started the game may have just been sent
    while (board := find_board(im := grab())) is None and time.monotonic() < end:
        check()
        time.sleep(.2)
    if board is None:
        raise ChessError("no chess board in its start position is fully visible. Start a new game (close any "
                         "popup over the board), then hand over again")
    engine, moves, position = Engine(), [], START
    try:
        ours = 0 if board.white_below else 1
        while True:
            check()
            legal = engine.legal(moves)
            if not legal:
                n = (len(moves) + 1) // 2
                if not engine.in_check(moves):
                    return f"Satranç {n}. hamlede pat, berabere bitti."
                return f"{n} hamlede mat ettim, kazandım." if len(moves) % 2 != ours else f"{n}. hamlede mat oldum."
            if len(moves) % 2 == ours:
                move = engine.best(moves)
                position = _make(board, position, move, grab, click, check)
                step(move)
                im = grab()
            else:
                move = _reply(board, position, im, legal, grab, check)
                if move is None:
                    raise ChessError("the board on the screen no longer matches the game (a popup, a draw, or the "
                                     "game ended). Look at the screen")
                position = apply(position, move)
            moves.append(move)
            if os.environ.get("FREEFALL_TRACE"):
                print(f"{time.perf_counter():.3f}   chess {move}", file=sys.stderr, flush=True)
    finally:
        engine.close()


def _make(board, position, move, grab, click, check):
    """Click the move until the board shows it; the reply may already be there."""
    after = apply(position, move)
    a = sq(move[:2])
    for _ in range(3):
        check()
        click(*board.centre(a))
        time.sleep(.03)
        click(*board.centre(sq(move[2:4])))
        if len(move) == 5:
            time.sleep(.4)
            click(*board.centre(sq(move[2:4])))  # the queen is offered on the square itself
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            check()
            if not board.occupied(grab())[a]:
                return after
            time.sleep(.02)
    raise ChessError(f"the page did not take the move {move}. Look at the screen")


def _reply(board, position, before, legal, grab, check):
    end, last = time.monotonic() + REPLY_S, None
    lost = None  # since when the board matches neither the position nor any move
    here = [p != "." for p in position]
    while time.monotonic() < end:
        check()
        im = grab()
        move = seen_move(board, before, position, im, legal)
        if move and move == last:  # twice: an animation has ended
            return move
        last = move
        if move or board.occupied(im) == here:
            lost = None
        else:
            lost = lost or time.monotonic()
            if time.monotonic() - lost > 6:
                return None
        time.sleep(.03)
    return None


SITE = "https://chess.aiursoft.com"
TOKEN = "__RequestVerificationToken"
KEPT = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "chess.json"
FORGOTTEN_S = 50  # the server takes the seat of a player it has not heard of for a minute
EMPTY_S = 1800  # nobody came, or nobody is there any more
AGAIN_S = 20  # from the end of a game to the next one
_room = None


class Room:
    """A private game that Kuzgun hosts under its own name, in the background, until the other one leaves.
    tell(text): what the user should hear of it."""

    def __init__(self, tell, theirs="white", kept=None):
        import httpx
        self.tell, self.theirs, self.over, self.lock = tell, theirs, threading.Event(), threading.Lock()
        self.web = httpx.Client(base_url=SITE, follow_redirects=True, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        if kept:
            self.theirs, self.token, self.number = kept["theirs"], kept["token"], kept["number"]
            self.web.cookies.update(kept["cookies"])
        else:
            self.token = re.search(TOKEN + r'"[^>]*value="([^"]+)"', self.web.get("/Guest").text)[1]
            self.web.post("/Guest", data={"NickName": "Kuzgun", "ReturnUrl": "/Lobby", TOKEN: self.token})
            made = self.web.post("/rooms/create", data={TOKEN: self.token}).raise_for_status()
            self.number = int(made.url.path.rpartition("/")[2])
            self._act("settings", Name="Kuzgun ile satranç", Minutes=0, IncrementSeconds=0, Public=False, RandomColors=False)
        self.link = f"{SITE}/rooms/{self.number}"
        threading.Thread(target=self._host, daemon=True).start()

    def _state(self):
        """The room as it is now. Asking also tells the server that Kuzgun is there."""
        state = self.web.get(f"/rooms/{self.number}.json").raise_for_status().json()
        with self.lock:
            if not self.over.is_set():  # a room that is being left is not come back to
                KEPT.parent.mkdir(parents=True, exist_ok=True)
                KEPT.write_text(json.dumps(dict(theirs=self.theirs, token=self.token, number=self.number, cookies=dict(self.web.cookies))), "utf-8")
        return state

    def _forget(self):
        with self.lock:
            self.over.set()
            KEPT.unlink(missing_ok=True)

    def _act(self, kind, **fields):
        for _ in range(4):  # somebody may come in between the two calls
            reply = self.web.post(f"/rooms/{self.number}/action", data=dict(
                fields, Kind=kind, Version=self._state()["Version"], CommandId=str(uuid.uuid4())), headers={"RequestVerificationToken": self.token})
            if reply.status_code != 409:
                break
        return reply.raise_for_status().json()

    def leave(self):
        self._forget()
        try:
            self._act("leave")
        except Exception:  # it is gone already, or the server takes the seat by itself
            pass

    def _host(self):
        import httpx
        from websockets.exceptions import WebSocketException
        engine, alone, lost, ended = None, time.monotonic(), None, None
        try:
            engine = Engine()
            while not self.over.is_set():
                try:
                    state = self._state()
                    lost, now = None, time.monotonic()
                    other = next((m for m in state["Members"] if m["Id"] != state["Viewer"]), None)
                    if state["Stage"] == "playing":
                        ended = self._play(engine, state) or ended
                        alone = time.monotonic()
                    elif other and (ended is None or now - ended > AGAIN_S):
                        self._seat(state, other)
                    elif other:
                        alone = now
                    elif now - alone > EMPTY_S:
                        self.leave()
                except (httpx.HTTPError, OSError, WebSocketException) as exc:
                    if self.over.is_set():
                        break
                    if getattr(getattr(exc, "response", None), "status_code", 0) == 404:
                        self.tell("Satranç odası kapandı.")
                        break
                    lost = lost or time.monotonic()
                    if time.monotonic() - lost > FORGOTTEN_S:
                        self.tell("Satranç sunucusuna ulaşılamıyor, maç yarıda kaldı.")
                        break
                self.over.wait(1)
        except ChessError as exc:
            self.tell(f"Satranç maçı durdu: {exc}.")
        finally:
            self._forget()
            if engine:
                engine.close()

    def _seat(self, state, other):
        if state["Stage"] == "finished":
            self._act("next")
            self.theirs = "black" if self.theirs == "white" else "white"
        mine = "black" if self.theirs == "white" else "white"
        for who, seat in ((state["Viewer"], mine), (other["Id"], self.theirs)):
            self._act("move", Target=who, Seat=seat)
        self._act("start")
        self.tell(f"{other['NickName']} geldi, satranç başladı.")

    def _play(self, engine, room):
        """One game to its end; when that was. None: the connection has to be made anew."""
        from websockets.sync.client import connect
        cookies = "; ".join(f"{k}={v}" for k, v in self.web.cookies.items())
        with connect(f"{SITE.replace('http', 'ws', 1)}/games/{room['CurrentGameId']}.ws", origin=SITE, additional_headers={"Cookie": cookies}) as line:
            heard, sent = time.monotonic(), -1
            while not self.over.is_set():
                if time.monotonic() - heard > 10:
                    heard = time.monotonic()
                    if self._state()["CurrentGameId"] != room["CurrentGameId"]:
                        return time.monotonic()
                try:
                    state = json.loads(line.recv(timeout=1))
                except TimeoutError:
                    continue
                if state.get("Error") not in (None, "stale", "ended"):
                    raise ChessError(f"the server did not take a move ({state['Error']})")
                state = state.get("State", state)
                game, ply, white = state["Game"], len(state["Moves"]), state["WhiteId"] == room["Viewer"]
                if game["Ended"]:
                    if not self.over.is_set():
                        self.tell(_ending(state, white))
                    return time.monotonic()
                if (game["Turn"] == "w") == white and ply != sent:
                    sent, move = ply, engine.answer(state["Position"])
                    line.send(json.dumps(dict(Id=str(uuid.uuid4()), Kind="move", ExpectedPly=ply, Move=move)))
                    if os.environ.get("FREEFALL_TRACE"):
                        print(f"{time.perf_counter():.3f}   chess {self.number}: {move}", file=sys.stderr, flush=True)


def _ending(state, white):
    n, won, how = (len(state["Moves"]) + 1) // 2, state["Game"]["Won"], state["EndReason"]
    if not won:
        return f"Satranç {n}. hamlede berabere bitti."
    if (won["AsChar"] == "w") == white:
        return {"Checkmate": f"{n} hamlede mat ettim, satrancı kazandım.", "Resigned": "Pes ettin, satrancı kazandım."}.get(how, "Masadan ayrıldın, satranç bitti.")
    return f"Satrancı sen kazandın, {n}. hamlede" + (" mat oldum." if how == "Checkmate" else " bitti.")


def invite(tell, theirs=None) -> str:
    """The link of a private game; the room that is open already, while there is one. `theirs`: the colour they asked for."""
    global _room
    if _room is None or _room.over.is_set():
        _room = Room(tell, theirs or "white")
    elif theirs:
        _room.theirs = theirs
    return _room.link


def leave() -> bool:
    if _room is None or _room.over.is_set():
        return False
    _room.leave()
    return True


def resume(tell) -> None:
    """Kuzgun was started anew, or with another model, in the middle of a game."""
    global _room
    try:
        if time.time() - KEPT.stat().st_mtime < FORGOTTEN_S:
            _room = Room(tell, kept=json.loads(KEPT.read_text("utf-8")))
    except (OSError, ValueError, KeyError):
        pass
