"""Moves, copies, renames and tidies files as the planner's line says, without a window.

    new folder "Belgeler\\Faturalar"
    move "İndirilenler\\*.jpg" "İndirilenler\\*.png" to "Resimler\\Telefon"
    copy "Masaüstü\\not.txt" to "Belgeler"         rename "Masaüstü\\a.txt" to "b.txt"
    recycle "İndirilenler\\eski.zip"                undo files

Windows' own shell does the work: nothing is overwritten (a second file of the same name
gets a number), what is thrown away lies in the recycle bin.
"""
from __future__ import annotations

import contextlib
import ctypes
import glob
import os
import re
import time
from ctypes import wintypes

import winapps

# As parse_line writes it: the parts apart by | and >, which no file name can hold.
LINE = re.compile(r"files (?:(move|copy|rename) (.+?) > (.+)|(new folder|recycle) (.+)|(undo))")
MOVE, COPY, DELETE, RENAME = 1, 2, 3, 4
QUIET = 0x4 | 0x8 | 0x10 | 0x40 | 0x200 | 0x400  # no window, no overwriting, no questions, recycle bin, folders made, no error box
_did: list[list[tuple[str, str]]] = []  # [(where it is now, where it was)] of the last lines, for undo


class _Operation(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("from_", ctypes.c_void_p), ("to", ctypes.c_void_p),
                ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("names", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]


def _shell(func: int, sources: list[str], target: str = "", tries: int = 4) -> None:
    listed = ctypes.create_unicode_buffer("\0".join(sources) + "\0")
    to = ctypes.create_unicode_buffer(target + "\0")
    op = _Operation(None, func, ctypes.addressof(listed), ctypes.addressof(to) if target else None, QUIET)
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.aborted:
        left = [s for s in sources if os.path.exists(s)]
        if tries and func != COPY and left:  # Explorer or the virus scanner has just opened one: for a moment
            time.sleep(.25)
            return _shell(func, left, target, tries - 1)
        raise OSError(f"Windows did not do it (code {code}): the file may be open in a program or protected")


def _place(text: str) -> str:
    """The full path `text` stands for, whether or not it is there: known folders by either name, else on the desktop."""
    text = os.path.expandvars(os.path.expanduser(text.strip().strip('"').strip())).replace("/", "\\").rstrip("\\")
    if os.path.isabs(text):
        return os.path.normpath(text)
    head, _, tail = text.partition("\\")
    if base := winapps.FOLDERS.get(winapps.fold(head)):
        return os.path.normpath(os.path.join(winapps.known_folder(base), tail))
    return os.path.normpath(os.path.join(winapps.known_folder("Desktop"), text))


def _sources(parts: str) -> list[str]:
    found = []
    for part in parts.split("|"):
        part = part.strip()
        path = _place(part)
        if re.search(r"[*?]", part):
            hits = [p for p in glob.glob(path) if not os.path.basename(p).lower() == "desktop.ini"]
        else:
            hits = [path] if os.path.exists(path) else [p for p in [winapps.path_of(part)] if p]
        if not hits and not re.search(r"[*?]", part):
            raise OSError(f'nothing is named "{part}"')
        found += [h for h in hits if h not in found]
    kept = {os.path.normcase(os.path.normpath(p)) for p in (
        os.path.expanduser("~"), os.environ.get("SystemRoot", r"C:\Windows"), os.environ.get("ProgramFiles", ""),
        *map(winapps.known_folder, ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")))}
    for path in found:
        if os.path.normcase(path) in kept or len(path) < 4:
            raise OSError(f'"{path}" is one of Windows\' own folders and stays; name what is inside it')
    return found


def _names(paths: list[str]) -> str:
    names = [os.path.basename(p) for p in paths]
    return ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")


def do(line: re.Match) -> tuple[str, str]:
    """(what was done, for the model; the same for the user). Raises OSError with a reason."""
    how, parts, target, alone, one, undo = line.groups()
    if undo:
        if not _did:
            raise OSError("nothing was moved, copied or renamed since Freefall started")
        back = 0
        for now, was in reversed(_did.pop()):
            with contextlib.suppress(OSError):
                if was:
                    os.makedirs(os.path.dirname(was), exist_ok=True)
                    os.rename(now, was)
                elif os.path.isdir(now) and not os.listdir(now):
                    os.rmdir(now)
                else:
                    _shell(DELETE, [now])
                back += 1
        return f"{back} items are where they were", f"{back} öğe geri alındı"
    if alone == "new folder":
        path = _place(one)
        if os.path.isdir(path):
            return f'the folder "{path}" was there already', f"Klasör zaten var: {os.path.basename(path)}"
        os.makedirs(path)
        _did.append([(path, "")])
        return f'made the folder "{path}"', f"Klasör açıldı: {os.path.basename(path)}"
    sources = _sources(one or parts)
    if not sources:  # no such kind of file there: no reason to stop at it
        return f'nothing there fits {one or parts}, so nothing was to do', "Uyan dosya yok"
    if alone:
        _shell(DELETE, sources)
        return (f"{len(sources)} items are in the recycle bin: {_names(sources)}",
                f"Çöp kutusuna taşındı: {len(sources)} öğe")
    if how == "rename":
        new = target.strip().strip('"')
        path = os.path.join(os.path.dirname(sources[0]), os.path.basename(new.replace("/", "\\")))
        if not os.path.splitext(path)[1] and os.path.isfile(sources[0]):
            path += os.path.splitext(sources[0])[1]  # "b" for a.txt means b.txt
        if len(sources) > 1:
            raise OSError("one name fits one file: write a rename line for each")
        if os.path.exists(path) and os.path.normcase(path) != os.path.normcase(sources[0]):
            raise OSError(f'"{os.path.basename(path)}" is there already')
        os.rename(sources[0], path)
        _did.append([(path, sources[0])])
        return f'"{os.path.basename(sources[0])}" is now "{path}"', f"Yeni adı: {os.path.basename(path)}"
    folder = _place(target)
    if not os.path.isdir(folder) and (known := winapps.path_of(target)) and os.path.isdir(known):
        folder = known
    if os.path.isfile(folder):
        raise OSError(f'"{folder}" is a file, not a folder')
    sources = [s for s in sources if os.path.normcase(s) != os.path.normcase(folder)]  # "everything here into a folder here"
    os.makedirs(folder, exist_ok=True)
    before = set(os.listdir(folder))
    _shell(MOVE if how == "move" else COPY, sources, folder)
    came = {n: "" for n in os.listdir(folder) if n not in before}
    if how == "move":
        came.update({os.path.basename(s): s for s in sources if os.path.basename(s) in came})
    _did.append([(os.path.join(folder, n), was) for n, was in came.items() if was or how == "copy"])
    del _did[:-20]
    where = os.path.basename(folder) or folder
    return (f'{"moved" if how == "move" else "copied"} {len(sources)} items to "{folder}": {_names(sources)}',
            f"{len(sources)} öğe {'taşındı' if how == 'move' else 'kopyalandı'} → {where}")
