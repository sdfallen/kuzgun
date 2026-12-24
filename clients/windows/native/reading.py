"""What is in a folder or a file, as text for the planner: it can then say what
the files are for, not only what they are called. Read from the disk, so no
window has to be opened, scrolled and photographed file by file.
"""
from __future__ import annotations

import contextlib
import os
import re
import time
import zipfile

TOTAL = 36_000       # characters in one answer to the model, about 10k tokens
WHOLE_FILE = 24_000  # one file asked for by itself
WALK_FILES, WALK_S, HEADS_S = 4000, 2.0, 3.0  # HEADS_S: PDFs that come from the disk for the first time are slow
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


def pdf_pages(source, limit_s: float = 15.0) -> list[str]:
    """The text of each page of a PDF (a path or a file object)."""
    import pypdfium2
    end, out = time.monotonic() + limit_s, []
    pdf = pypdfium2.PdfDocument(source)
    try:
        for page in pdf:
            out.append(page.get_textpage().get_text_bounded().replace("\r", ""))
            if time.monotonic() > end:
                break
    finally:
        pdf.close()
    return out if any(p.strip() for p in out) else []


def words_of(text: str) -> set[str]:
    from winapps import fold
    return {w for w in fold(text).split() if len(w) > 2 or any(c.isdigit() for c in w)}


def passages(pages: list[str], words: set[str], limit: int) -> str:
    """The parts of a long text that fit `words` best, in their order; rare
    words count most. The beginning is always kept: it says what the text is."""
    from winapps import fold
    parts = []
    for n, page in enumerate(pages, 1):
        text = re.sub(r"[ \t]*\n\s*", "\n", page).strip()
        while text:
            cut = len(text) if len(text) <= 1000 else (text.rfind("\n", 500, 1000) + 1 or 1000)
            parts.append((n, text[:cut]))
            text = text[cut:]
    folded = [fold(t) for _, t in parts]
    weight = {w: 1 / h for w in words if (h := sum(w in t for t in folded))}
    order = sorted(range(1, len(parts)), key=lambda i: -sum(v for w, v in weight.items() if w in folded[i]))
    keep, left = {0} if parts else set(), limit - (len(parts[0][1]) if parts else 0)
    for i in order:
        if len(parts[i][1]) <= left:
            keep.add(i)
            left -= len(parts[i][1])
    out, page = [], 0
    for i in sorted(keep):
        if len(pages) > 1 and parts[i][0] != page:
            page = parts[i][0]
            out.append(f"[page {page}]")
        out.append(parts[i][1])
    return "\n".join(out)


def text_of(path: str, limit: int) -> str | None:
    """The start of a file as clean text; None when it holds no text."""
    from freefall.redact import redact_provider_text
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            text = "\n".join(pdf_pages(path, 3 if limit < WHOLE_FILE else 15))
        except Exception:  # damaged or locked with a password
            return None
        if not text:
            return None
    elif ext in OFFICE:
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
        elif b"\0" in data:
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


def _walk(top: str):
    """os.walk that also hands over each file's time and size, which Windows lists with the names."""
    waiting = [top]
    while waiting:
        base, dirs, files = waiting.pop(), [], {}
        try:
            with os.scandir(base) as found:
                for entry in found:
                    with contextlib.suppress(OSError):
                        if entry.is_dir():
                            if not entry.is_junction():
                                dirs.append(entry.name)
                        else:
                            about = entry.stat(follow_symlinks=False)
                            files[entry.name] = about.st_mtime, about.st_size
        except OSError:
            continue
        yield base, dirs, files
        waiting += [os.path.join(base, d) for d in reversed(dirs)]


def folder(path: str) -> str:
    import winapps
    # Of Documents, Downloads... the names tell enough: what lies there has nothing in common.
    big = os.path.normcase(os.path.normpath(path)) in {os.path.normcase(os.path.normpath(winapps.known_folder(n)))
                                                       for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")}
    end, seen, files, lines, known = time.monotonic() + (WALK_S / 2 if big else WALK_S), 0, [], [], []
    for base, dirs, about in _walk(path):
        names = list(about)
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
        known += [(*about[n], n if depth == 0 else os.path.join(rel, n)) for n in names]
        if seen > WALK_FILES or time.monotonic() > end:
            lines.append("(a large folder: only the first part was listed)")
            break
    if len(known) > 5:
        lines.insert(0, "Newest files: " + "; ".join(
            f"{name} ({time.strftime('%d.%m.%Y %H:%M', time.localtime(at))})" for at, _, name in sorted(known, reverse=True)[:5]))
        lines.insert(1, "Largest files: " + "; ".join(
            f"{name} ({_size(size)})" for _, size, name in sorted(known, key=lambda k: -k[1])[:5]))
    end = time.monotonic() + HEADS_S
    out = [f'Folder "{path}"', *lines[:62]]
    if big:
        return "\n".join(out + ["(What is in the files was not read. For one of them or a folder in here: open its contents.)"])
    left = TOTAL - sum(map(len, out))
    for data, depth, _, _, file in sorted(files):
        if left < 200 or time.monotonic() > end:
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


def contents(path: str, words: set[str] = frozenset()) -> str:
    """For the planner; of a long PDF the pages that fit `words`. Raises OSError when `path` cannot be read."""
    if os.path.isdir(path):
        return folder(path)
    if KEYS.search(os.path.basename(path)):
        return f'File "{path}" holds keys or passwords: not read.'
    if path.lower().endswith(".pdf"):
        try:
            pages = pdf_pages(path)
        except Exception:
            pages = []
        if sum(map(len, pages)) > WHOLE_FILE // 2:
            return f'PDF "{path}", {len(pages)} pages. Passages that fit the request:\n{passages(pages, words, WHOLE_FILE // 2)}'
    text = text_of(path, WHOLE_FILE)
    if text is None:
        return f'File "{path}" ({_size(os.path.getsize(path))}) holds no plain text: open it and look at the screen.'
    more = "\n(the rest of the file is not shown)" if len(text) > WHOLE_FILE else ""
    return f'File "{path}"\n{text[:WHOLE_FILE]}{more}'
