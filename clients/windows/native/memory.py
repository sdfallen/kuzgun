"""What the user asked Kuzgun to always keep in mind: one line each in a text
file the user can open from the app's menu and edit."""
from __future__ import annotations

import os
from pathlib import Path

import winapps

FILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "memory.txt"
MOST, LONGEST = 40, 300  # lines, characters


def lines() -> list[str]:
    try:
        text = FILE.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    return [" ".join(line.split())[:LONGEST] for line in text.splitlines() if line.strip()][-MOST:]


def _write(kept: list[str]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text("".join(line + "\n" for line in kept[-MOST:]), encoding="utf-8")


def remember(text: str) -> None:
    text = " ".join(text.split())[:LONGEST]
    _write([line for line in lines() if winapps.fold(line) != winapps.fold(text)] + [text])


def forget(text: str) -> bool:
    """Removes the line that shares the most words with `text`."""
    wanted, kept = set(winapps.fold(text).split()), lines()
    if not kept:
        return False
    if wanted and wanted <= {"all", "everything", "hepsi", "hepsini"}:
        _write([])
        return True
    shared = [len(wanted & set(winapps.fold(line).split())) for line in kept]
    if not max(shared):
        return False
    del kept[shared.index(max(shared))]
    _write(kept)
    return True
