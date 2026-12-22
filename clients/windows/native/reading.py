"""What is in a folder or a file, as text for the planner: it can then say what
the files are for, not only what they are called. Read from the disk, so no
window has to be opened, scrolled and photographed file by file.
"""
from __future__ import annotations

import os
import re
import time
import zipfile

TOTAL = 36_000       # characters in one answer to the model, about 10k tokens
WHOLE_FILE = 24_000  # one file asked for by itself
WALK_FILES, WALK_S = 4000, 2.0
# Made by tools, not by the user: named in the list, never read.
SKIP = {"node_modules", "__pycache__", "venv", "env", "site-packages", "dist", "build", "target", "bin", "obj",
        "vendor", "$recycle.bin", "system volume information"}
# Files that exist to hold keys. The rest is scrubbed of key-like strings.
KEYS = re.compile(r"^\.env(?!\.example)|\.(pem|key|pfx|p12|kdbx|ppk)$|^id_(rsa|ed25519|ecdsa)|credential|secret|passw|parola|sifre|"
                  r"(^|[_.-])tokens?\b", re.I)
OFFICE = {".docx": r"word/document\.xml", ".pptx": r"ppt/slides/slide\d+\.xml", ".xlsx": r"xl/sharedStrings\.xml"}
FIRST = re.compile(r"^(readme|agents|claude|architecture|about|package\.json|pyproject|requirements|main|index|app)", re.I)
# Logs, data and settings say least about what a folder is for: last, and only their first lines.
DATA = re.compile(r"\.(log(\.\d+)?|json|jsonl|csv|tsv|xml|lock|ini|cfg|db|sqlite|map|min\.js|svg)$|^\.|^licen[sc]e", re.I)
OUTLINE = re.compile(r"^\s*(?:async def|def|class|export|public|function|interface|struct|fn|func)\b.*", re.M)


def _size(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} KB" if n < 1 << 20 else f"{n / (1 << 20):.1f} MB"


def text_of(path: str, limit: int) -> str | None:
    """The start of a file as clean text; None when it holds no text."""
    from freefall.redact import redact_provider_text
    ext = os.path.splitext(path)[1].lower()
    if ext in OFFICE:
        try:
            with zipfile.ZipFile(path) as z:
                parts = [n for n in sorted(z.namelist()) if re.fullmatch(OFFICE[ext], n)]
                xml = b" ".join(z.open(n).read(limit * 12) for n in parts[:20]).decode("utf-8", "replace")
        except (OSError, zipfile.BadZipFile, RuntimeError):
            return None
        text = re.sub(r"<[^>]*>?", "", re.sub(r"</(?:w:p|a:p|si)>", "\n", xml))
    else:
        with open(path, "rb") as f:
            data = f.read(limit * 4)
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            text = data.decode("utf-16", "replace")
        elif b"\0" in data or data[:5] == b"%PDF-":
            return None
        else:
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as exc:  # cut in the middle of a letter, or an old Turkish file
                text = data.decode("utf-8" if exc.start > len(data) - 4 else "cp1254", "replace")
    text = re.sub(r"\n\s*\n+", "\n", text.lstrip("\ufeff")).strip()
    return redact_provider_text(text[:limit * 3])


def _brief(path: str, limit: int) -> str | None:
    """The head of a file; for code also what it defines further down."""
    text = text_of(path, limit * 8)
    if not text:
        return text
    if len(text) <= limit:
        return text
    head = text[:limit * 2 // 3]
    names = [m.group(0).strip()[:70] for m in OUTLINE.finditer(text, len(head))]
    more = "\n… " + "; ".join(names) if names else ""
    return head + more[:limit - len(head)] if more else text[:limit]


def folder(path: str) -> str:
    end, seen, files, lines = time.monotonic() + WALK_S, 0, [], []
    for base, dirs, names in os.walk(path):
        rel = os.path.relpath(base, path)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        closed = [d for d in dirs if d.startswith((".", "$")) or d.lower() in SKIP]
        dirs[:] = sorted((d for d in dirs if d not in closed), key=str.lower)
        names.sort(key=str.lower)
        seen += len(names)
        if depth < 3:
            shown = ", ".join(names[:60 if depth == 0 else 15]) + (f" … {len(names)} files" if len(names) > 60 else "")
            extra = f"; folders not looked into: {', '.join(closed)}" if closed and depth == 0 else ""
            lines.append(f"{'.' if depth == 0 else rel}/ ({len(names)} files): {shown}{extra}"[:1800])
        files += [(not FIRST.match(n) and bool(DATA.search(n)), depth, not FIRST.match(n), n.lower(),
                   os.path.join(base, n)) for n in names]
        if seen > WALK_FILES or time.monotonic() > end:
            lines.append("(a large folder: only the first part was listed)")
            break
    out = [f'Folder "{path}"', *lines[:60]]
    left = TOTAL - sum(map(len, out))
    for data, depth, _, _, file in sorted(files):
        if left < 200:
            out.append("(the other files were not read)")
            break
        rel = os.path.relpath(file, path)
        try:
            size = os.path.getsize(file)
            limit = min(left, 200 if data else 900 if depth == 0 else 450)
            if KEYS.search(os.path.basename(file)):
                body = "(holds keys or passwords: not read)"
            elif not size:
                body = "(empty)"
            else:
                body = _brief(file, limit) or "(not text)"
        except OSError as exc:
            body = f"(could not be read: {exc.strerror})"
            size = 0
        out.append(f"--- {rel} ({_size(size)})\n{body}")
        left -= len(out[-1])
    return "\n".join(out)


def contents(path: str) -> str:
    """For the planner. Raises OSError when `path` cannot be read."""
    if os.path.isdir(path):
        return folder(path)
    if KEYS.search(os.path.basename(path)):
        return f'File "{path}" holds keys or passwords: not read.'
    text = text_of(path, WHOLE_FILE)
    if text is None:
        return f'File "{path}" ({_size(os.path.getsize(path))}) holds no plain text: open it and look at the screen.'
    more = "\n(the rest of the file is not shown)" if len(text) > WHOLE_FILE else ""
    return f'File "{path}"\n{text[:WHOLE_FILE]}{more}'
