"""Plans with the user's own Claude subscription through their Claude Code CLI.

`claude -p --input-format stream-json --output-format stream-json` holds one
conversation per process with no tools, no MCP servers, no settings files and no
session on disk; the planner prompt replaces Claude Code's own system prompt.
A task is one conversation: each turn adds only its new screenshot and state to
what the model has already read, so a turn costs the model's own latency and
nothing else (a process per turn added 0.2 to 0.7 s and used up a small CPU).
The next task's process is started ahead of time and waits on stdin. Text
deltas are yielded as they arrive (`--include-partial-messages`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator, Sequence

from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec

_LIVE: set[asyncio.subprocess.Process] = set()

# A process that has answered once skips the CLI's own first-turn set-up and has
# its connection open: the next reply starts about 0.3 s sooner (measured).
PRIME = "Warm-up: no task and no screen yet. Reply with only: wait 1"
PRIME_FRESH_S = 240  # after this long idle the connection is likely closed again
PRIME_WAIT_S = 4.0
CUT_WAIT_S = 1.5
MAX_TURNS = 30  # of one conversation: each keeps its screenshot in the model's context


def find_claude() -> str | None:
    """The user's Claude Code CLI: the native installer's place first, then PATH."""
    home = Path.home()
    for p in (home / ".local" / "bin" / ("claude.exe" if sys.platform == "win32" else "claude"),):
        if p.is_file():
            return str(p)
    found = shutil.which("claude")
    return found if found and not found.lower().endswith((".cmd", ".bat", ".ps1")) else None


_HOST_PREFIXES = ("CLAUDE", "ANTHROPIC_", "_CLAUDE", "CCD_", "MCP_")


def clean_env(environ) -> dict[str, str]:
    """The planner CLI must be a standalone, unattached process. A Claude Code
    session's variables (host session id, messaging socket, child-session flag,
    entrypoint) would register it as a session of that host app, where it can
    show up in the session list and change other sessions. API keys stay out
    too: the CLI uses the user's own sign-in."""
    return {k: v for k, v in environ.items()
            if not k.upper().startswith(_HOST_PREFIXES) and not k.upper().endswith("_API_KEY")}


def user_turn(messages: Sequence[Message], images: Sequence[Frame]) -> tuple[str, dict]:
    """(system prompt, one stream-json user message with the frames inline)."""
    system = "\n\n".join(m.content for m in messages if m.role == "system" and m.content)
    convo = [m for m in messages if m.role != "system" and m.content]
    text = convo[0].content if len(convo) == 1 else "\n\n".join(f"[{m.role}]\n{m.content}" for m in convo)
    content: list[dict[str, Any]] = [
        {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
    ]
    content.append({"type": "text", "text": text or "Look at the screen and choose the next commands."})
    return system, {"type": "user", "message": {"role": "user", "content": content}}


class Talk:
    """One CLI process and the conversation in it."""

    def __init__(self, proc: asyncio.subprocess.Process, key: str):
        self.proc = proc
        self.key = key  # of its system prompt
        self.turns = 0
        self._ending: asyncio.Task | None = None  # reading out a reply nobody wants any more

    @property
    def alive(self) -> bool:
        return self.proc.returncode is None

    async def _send(self, message: dict) -> None:
        assert self.proc.stdin
        self.proc.stdin.write((json.dumps(message) + "\n").encode())
        await self.proc.stdin.drain()

    async def ask(self, turn: dict) -> AsyncIterator[dict]:
        """The CLI's events for one message, the result last. Left early, the
        reply is cut off, and the conversation can go on at once."""
        assert self.proc.stdout
        if self._ending is not None:
            await self._ending
        await self._send(turn)
        self.turns += 1
        ended = False
        try:
            async for raw in self.proc.stdout:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                ended = event.get("type") == "result"
                yield event
                if ended:
                    return
            ended = True
            raise ProviderError("Claude CLI ended without a reply (is `claude` signed in?)")
        finally:
            if not ended and self.alive:
                self._ending = asyncio.ensure_future(self._cut())

    async def _cut(self) -> None:
        """Interrupt the running reply (about 10 ms) and read up to its result."""
        try:
            await self._send({"type": "control_request", "request_id": f"cut-{self.turns}",
                              "request": {"subtype": "interrupt"}})
            async with asyncio.timeout(CUT_WAIT_S):
                while raw := await self.proc.stdout.readline():
                    if b'"type":"result"' in raw and json.loads(raw).get("type") == "result":
                        return
        except (TimeoutError, OSError, ValueError):
            pass
        _kill(self.proc)


class ClaudeCLIProvider:
    supports_images = True
    supports_audio_in = False
    coordinate_space = "pixels"

    def __init__(self, model: str, *, exe: str | None, workdir: str, effort: str | None = None):
        if not model:
            raise ProviderError("claude-cli needs a model, e.g. claude-cli:claude-haiku-5-5")
        self.model = model
        self.name = f"claude-cli:{model}"
        self.exe = exe
        self.workdir = Path(workdir)
        self.effort = effort
        self.timing = StreamTiming()
        self._talk: Talk | None = None  # this task's conversation
        self._spare: Talk | None = None  # the next task's, nothing said in it yet
        self._priming: asyncio.Task | None = None
        self._primed_at = 0.0

    def _prompt_file(self, system: str) -> tuple[Path, str]:
        key = hashlib.sha256(system.encode()).hexdigest()[:16]
        return self.workdir / f"system-{key}.txt", key

    async def _spawn(self, system: str) -> Talk:
        if not self.exe:
            raise ProviderError("Claude Code CLI not found. Install it and sign in with `claude`.")
        self.workdir.mkdir(parents=True, exist_ok=True)
        path, key = self._prompt_file(system)
        if not path.exists():
            path.write_text(system, encoding="utf-8")
        argv = [
            self.exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
            "--verbose", "--include-partial-messages", "--model", self.model,
            "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence",
            "--disable-slash-commands", "--system-prompt-file", str(path),
        ]
        if self.effort:
            argv += ["--effort", self.effort]
        env = clean_env(os.environ)
        # Before each request the CLI looks for files and @mentions to attach: up to
        # 0.4 s for a planner that has none (the screenshot is in the message).
        env["CLAUDE_CODE_DISABLE_ATTACHMENTS"] = "1"
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=str(self.workdir), env=env, limit=1 << 24,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            creationflags=0x08000000 if sys.platform == "win32" else 0,  # CREATE_NO_WINDOW
        )
        _LIVE.add(proc)
        return Talk(proc, key)

    async def warm(self, system: str) -> None:
        """Start the next task's process now, with the planner prompt it will be asked with."""
        if self._spare is None or not self._spare.alive or self._spare.key != self._prompt_file(system)[1]:
            old, self._spare, self._primed_at = self._spare, None, 0.0
            if old is not None:
                _kill(old.proc)
            self._spare = await self._spawn(system)

    async def rest(self, system: str) -> None:
        """The task is over: its conversation ends and the next one's process starts."""
        talk, self._talk = self._talk, None
        if talk is not None:
            _kill(talk.proc)
        await self.warm(system)

    def prime(self) -> None:
        """The user is about to send a task: have the waiting process answer one
        tiny message now. Costs one short model call; does nothing when the
        process was primed recently or there is none."""
        if self._spare is None or (self._priming and not self._priming.done()):
            return
        if self._primed_at and time.monotonic() - self._primed_at < PRIME_FRESH_S:
            return
        self._priming = asyncio.ensure_future(self._prime(self._spare))

    async def _prime(self, talk: Talk) -> None:
        turn = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": PRIME}]}}
        async for event in talk.ask(turn):
            if event.get("type") == "result" and event.get("is_error"):
                raise ProviderError("Claude CLI did not answer the warm-up")
        self._primed_at = time.monotonic()
        _trace("claude-cli: primed")

    async def _take(self, system: str) -> Talk:
        """The conversation this turn belongs to: the task's own, else the waiting process."""
        _, key = self._prompt_file(system)
        talk = self._talk
        if talk is not None and talk.alive and talk.key == key and talk.turns < MAX_TURNS:
            return talk
        if talk is not None:
            _kill(talk.proc)
        priming, self._priming, self._primed_at = self._priming, None, 0.0
        if priming is not None:
            try:  # its reply must be read before the turn's own
                await asyncio.wait_for(priming, PRIME_WAIT_S)
            except Exception as exc:
                _trace(f"claude-cli: warm-up failed ({exc!r})")
                if self._spare is not None:
                    _kill(self._spare.proc)
                self._spare = None
        spare, self._spare = self._spare, None
        if spare is not None and spare.alive and spare.key == key:
            _trace("claude-cli: warm process used")
            self._talk = spare
            return spare
        why = "none" if spare is None else "exited" if not spare.alive else "other prompt"
        _trace(f"claude-cli: cold start (spare={why})")
        if spare is not None:
            _kill(spare.proc)
        self._talk = await self._spawn(system)
        return self._talk

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        timing = self.timing = StreamTiming()
        system, turn = user_turn(messages, images)
        talk = await self._take(system)
        timing.mark_headers()
        events = talk.ask(turn)
        try:
            async for event in events:
                kind = event.get("type")
                if kind == "system" and event.get("status") == "requesting":
                    _trace("claude-cli: request sent")
                elif kind == "stream_event":
                    inner = event.get("event") or {}
                    step, delta = inner.get("type"), inner.get("delta") or {}
                    if step == "message_start":
                        used = (inner.get("message") or {}).get("usage") or {}
                        _trace(f"claude-cli: reply started, cached {used.get('cache_read_input_tokens')}, "
                               f"new {used.get('cache_creation_input_tokens')}")
                    elif step == "content_block_start":
                        _trace(f"claude-cli: {(inner.get('content_block') or {}).get('type')} block")
                    elif step == "content_block_delta" and delta.get("type") == "text_delta" and delta.get("text"):
                        timing.mark_token()
                        yield delta["text"]
                    elif step == "message_delta" and delta.get("stop_reason") == "max_tokens":
                        timing.truncated = True
                elif kind == "result":
                    usage = event.get("usage") or {}
                    timing.input_tokens = usage.get("input_tokens")
                    timing.output_tokens = usage.get("output_tokens")
                    if event.get("is_error") or event.get("subtype") not in (None, "success"):
                        # The next try starts a new conversation: every turn's message says all it needs.
                        self._talk = None
                        _kill(talk.proc)
                        raise ProviderError(f"Claude CLI: {str(event.get('result') or event.get('subtype'))[:300]}")
            timing.mark_done()
        finally:
            await events.aclose()


def _trace(line: str) -> None:
    if os.environ.get("FREEFALL_TRACE"):
        print(f"{time.perf_counter():.3f} {line}", file=sys.stderr, flush=True)


def _kill(proc: asyncio.subprocess.Process) -> None:
    """End a CLI process the way it expects: close its input so it exits by itself
    (and removes its own session registration); force it only if it lingers."""
    _LIVE.discard(proc)
    try:
        if proc.stdin and not proc.stdin.is_closing():
            proc.stdin.close()
    except (ProcessLookupError, OSError):
        pass

    async def reap() -> None:
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except Exception:
            try:
                proc.kill()
            except (ProcessLookupError, OSError):
                pass
    try:
        asyncio.get_running_loop().create_task(reap())
    except RuntimeError:
        pass


async def close_all() -> None:
    """Stop every CLI process this process started (the waiting spares included)."""
    procs = list(_LIVE)
    for proc in procs:
        _kill(proc)
    for proc in procs:
        try:
            await asyncio.wait_for(proc.wait(), 6)
        except Exception:
            try:
                proc.kill()
            except (ProcessLookupError, OSError):
                pass


def create(model: str, config: Any) -> ClaudeCLIProvider:
    data = Path(getattr(config, "data_dir", "") or Path.home() / ".freefall").expanduser()
    return ClaudeCLIProvider(
        model,
        exe=find_claude(),
        workdir=str(data / "claude-cli"),
        effort=getattr(config, "claude_effort", None),
    )
