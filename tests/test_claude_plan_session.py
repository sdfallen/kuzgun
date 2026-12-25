"""The user's Claude plan in the app's brain: one Claude Code conversation per
session. A provider per task left one process behind for every task, and each
task waited 1.5 s for a new one (measured)."""

from __future__ import annotations

import asyncio
import os
import stat
import sys

import pytest

from brain_host import as_brain_host
from freefall.config import Config
from freefall.providers import claude_cli
from freefall.server.session import Session

SPEC = "claude-cli:claude-haiku-5-5"


class Claude:
    """Stands for ClaudeCLIProvider: counts what the session asks of it."""

    name, timing = SPEC, None

    def __init__(self):
        self.calls = []

    async def warm(self, system):
        self.calls.append(("warm", system))

    async def rest(self, system):
        self.calls.append(("rest", system))

    def close(self):
        self.calls.append(("close", ""))


def test_one_claude_serves_the_session_and_ends_with_it(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    made = []

    def make(spec, cfg):
        made.append(Claude())
        return made[-1]

    monkeypatch.setattr("freefall.server.session.get_provider", make)

    async def run():
        s = Session(Config(provider=SPEC, decider="local"))
        s.platform = "macos"
        await s.warm_provider()
        b = s.brain(planning=True)
        assert s.brain(planning=True).provider is b.provider
        s.job = asyncio.create_task(asyncio.sleep(60))  # the next task is already asking
        s.rest_soon(b)
        assert s.resting is None
        s.job.cancel()
        await asyncio.gather(s.job, return_exceptions=True)
        s.rest_soon(b)
        await s.resting
        await s.close()
        s.rest_soon(b)  # a task cancelled by the close must not start another process
        return b.planner_prompt()

    prompt = asyncio.run(run())
    assert len(made) == 1
    assert made[0].calls == [("warm", prompt), ("rest", prompt), ("close", "")]


@pytest.mark.skipif(sys.platform == "win32", reason="the Mac's install folders and file modes")
@pytest.mark.parametrize("installer", ["official", "npm"])
def test_claude_is_found_without_a_shell_path(monkeypatch, tmp_path, installer):
    """An app opened from the Finder gets /usr/bin:/bin:/usr/sbin:/sbin."""
    folder = tmp_path / (".local" if installer == "official" else ".npm-global") / "bin"
    folder.mkdir(parents=True, mode=0o755)
    exe = folder / "claude"
    # install.sh leaves a link to the version it downloaded
    real = tmp_path / ".local/share/claude/versions/2.1.0" if installer == "official" else exe
    real.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
    real.write_text("#!/bin/sh\n")
    real.chmod(stat.S_IRWXU)
    if real != exe:
        exe.symlink_to(real)
    monkeypatch.setattr(claude_cli.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/bin"]))
    assert claude_cli.find_claude() == str(exe)
