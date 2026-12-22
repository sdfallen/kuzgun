"""Plans with the user's own Claude subscription through their Claude Code CLI.

`claude -p --input-format stream-json --output-format stream-json` runs one turn
per process with no tools, no MCP servers, no settings files and no session on
disk; the planner prompt replaces Claude Code's own system prompt. Starting the
CLI takes seconds, so the next turn's process is started ahead of time and waits
on stdin: a turn then costs only the model's own latency. Text deltas are
yielded as they arrive (`--include-partial-messages`).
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
        self._spare: asyncio.subprocess.Process | None = None
        self._spare_key = ""
        self._second: asyncio.Task | None = None  # turn 2's process, started before turn 1
        self._priming: asyncio.Task | None = None
        self._primed_at = 0.0

    def _prompt_file(self, system: str) -> tuple[Path, str]:
        key = hashlib.sha256(system.encode()).hexdigest()[:16]
        return self.workdir / f"system-{key}.txt", key

    async def _spawn(self, system: str) -> asyncio.subprocess.Process:
        if not self.exe:
            raise ProviderError("Claude Code CLI not found. Install it and sign in with `claude`.")
        self.workdir.mkdir(parents=True, exist_ok=True)
        path, key = self._prompt_file(system)
        if not path.exists():
            path.write_text(system, encoding="utf-8")
        else:
            os.utime(path)  # the newest file is the prompt the next run starts with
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
        self._spare_key = key
        return proc

    def _last_prompt(self) -> str | None:
        files = sorted(self.workdir.glob("system-*.txt"), key=lambda p: p.stat().st_mtime) if self.workdir.exists() else []
        return files[-1].read_text(encoding="utf-8") if files else None

    async def warm(self) -> None:
        """Start the first turn's process now, with the planner prompt the last run used."""
        if self._spare is None:
            system = self._last_prompt()
            if system is not None:
                self._spare = await self._spawn(system)

    def prime(self) -> None:
        """The user is about to send a task: have the waiting process answer one
        tiny message now. Costs one short model call; does nothing when the
        process was primed recently or there is none."""
        if self._spare is None or (self._priming and not self._priming.done()):
            return
        if self._primed_at and time.monotonic() - self._primed_at < PRIME_FRESH_S:
            return
        self._priming = asyncio.ensure_future(self._prime(self._spare))
        system = self._last_prompt()
        if self._second is None and system is not None:
            self._second = asyncio.ensure_future(self._spawn(system))

    async def _prime(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdin and proc.stdout
        turn = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": PRIME}]}}
        proc.stdin.write((json.dumps(turn) + "\n").encode())
        await proc.stdin.drain()
        async for raw in proc.stdout:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if event.get("type") == "result":
                if event.get("is_error"):
                    break
                self._primed_at = time.monotonic()
                _trace("claude-cli: primed")
                return
        raise ProviderError("Claude CLI did not answer the warm-up")

    def _same_prompt(self, started: asyncio.Task, system: str) -> bool:
        """Can the process started ahead serve this prompt? One that cannot is ended."""
        if started.done() and not started.cancelled() and started.exception() is None:
            proc = started.result()
            if proc.returncode is None and self._spare_key == self._prompt_file(system)[1]:
                return True
            _kill(proc)
        return False

    async def _take(self, system: str) -> asyncio.subprocess.Process:
        priming, self._priming, self._primed_at = self._priming, None, 0.0
        if priming is not None:
            try:  # its reply must be read before the turn's own
                await asyncio.wait_for(priming, PRIME_WAIT_S)
            except Exception as exc:
                _trace(f"claude-cli: warm-up failed ({exc!r})")
                if self._spare is not None:
                    _kill(self._spare)
                self._spare = None
        _, key = self._prompt_file(system)
        spare, self._spare = self._spare, None
        if spare is not None and spare.returncode is None and self._spare_key == key:
            _trace("claude-cli: warm process used")
            return spare
        _trace(f"claude-cli: cold start (spare={'none' if spare is None else 'exited' if spare.returncode is not None else 'other prompt'})")
        if spare is not None:
            _kill(spare)
        return await self._spawn(system)

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        self.timing = StreamTiming()
        system, turn = user_turn(messages, images)
        proc = await self._take(system)
        # The next turn's process starts while this one thinks, unless it is
        # already waiting: starting one slows this reply down.
        second, self._second = self._second, None
        if second is not None and not self._same_prompt(second, system):
            second = None
        next_proc = second or asyncio.ensure_future(self._spawn(system))
        try:
            assert proc.stdin and proc.stdout
            proc.stdin.write((json.dumps(turn) + "\n").encode())
            await proc.stdin.drain()
            self.timing.mark_headers()
            async for raw in proc.stdout:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "system" and event.get("status") == "requesting":
                    _trace("claude-cli: request sent")
                if kind == "stream_event":
                    inner = event.get("event") or {}
                    if inner.get("type") == "message_start":
                        used = (inner.get("message") or {}).get("usage") or {}
                        _trace(f"claude-cli: reply started, cached {used.get('cache_read_input_tokens')}, "
                               f"new {used.get('cache_creation_input_tokens')}")
                    delta = inner.get("delta") or {}
                    if inner.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                        text = delta.get("text") or ""
                        if text:
                            self.timing.mark_token()
                            yield text
                    elif inner.get("type") == "message_delta" and (delta.get("stop_reason") == "max_tokens"):
                        self.timing.truncated = True
                elif kind == "result":
                    usage = event.get("usage") or {}
                    self.timing.input_tokens = usage.get("input_tokens")
                    self.timing.output_tokens = usage.get("output_tokens")
                    if event.get("is_error") or event.get("subtype") not in (None, "success"):
                        raise ProviderError(f"Claude CLI: {str(event.get('result') or event.get('subtype'))[:300]}")
                    break
            else:
                raise ProviderError("Claude CLI ended without a reply (is `claude` signed in?)")
            self.timing.mark_done()
        finally:
            _kill(proc)
            try:
                self._spare = await next_proc
            except Exception:
                self._spare = None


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
