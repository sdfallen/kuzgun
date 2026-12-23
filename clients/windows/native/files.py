"""Moves, copies, renames and tidies files as the planner's line says, without a window.

    new folder "Belgeler\\Faturalar"
    move "İndirilenler\\*.jpg" "İndirilenler\\*.png" to "Resimler\\Telefon"
    copy "Masaüstü\\not.txt" to "Belgeler"         rename "Masaüstü\\a.txt" to "b.txt"
    recycle "İndirilenler\\eski.zip"                undo files
    zip "Belgeler\\Faturalar" to "faturalar.zip"     unzip "İndirilenler\\oyun.zip"
    convert "Masaüstü\\*.png" to "albüm.pdf"          convert "Belgeler\\rapor.docx" to "rapor.pdf"
    wallpaper "Resimler\\deniz.jpg"                  save screenshot to "Masaüstü\\ekran.png"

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
LINE = re.compile(r"files (?:(move|copy|rename|zip|convert) (.+?) > (.+)|(unzip) (.+?)(?: > (.+))?|"
                  r"(new folder|recycle|wallpaper|save screenshot) (.+)|(undo))")
PICTURES = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".ico"}
# What Office itself turns into a PDF, and a PDF into a document to write in. Its own hidden copy does it.
OFFICE = """$ErrorActionPreference='Stop'
$old=@(Get-Process winword,excel,powerpnt -ErrorAction SilentlyContinue|% Id)
function Show-New{Get-Process winword,excel,powerpnt -ErrorAction SilentlyContinue|?{$old -notcontains $_.Id}|%{[Console]::WriteLine($_.Id)}}
switch('KIND'){
 'word'{$k='HKCU:\\Software\\Microsoft\\Office\\16.0\\Word\\Options';$n='DisableConvertPdfWarning';$was=(Get-ItemProperty $k -ErrorAction SilentlyContinue).$n
   if(Test-Path $k){Set-ItemProperty $k $n 1 -Type DWord}
   $a=New-Object -ComObject Word.Application;Show-New;try{$a.DisplayAlerts=0;$d=$a.Documents.Open($env:FF_FROM,$false,$true,$false)
   $d.SaveAs2($env:FF_TO,FORMAT);$d.Close([ref]0)}finally{$a.Quit([ref]0);if(Test-Path $k){if($null -eq $was){Remove-ItemProperty $k $n}else{Set-ItemProperty $k $n $was}}}}
 'excel'{$a=New-Object -ComObject Excel.Application;Show-New;try{$a.DisplayAlerts=$false;$d=$a.Workbooks.Open($env:FF_FROM,0,$true)
   $d.ExportAsFixedFormat(0,$env:FF_TO);$d.Close($false)}finally{$a.Quit()}}
 'powerpoint'{$a=New-Object -ComObject PowerPoint.Application;Show-New;$n=$a.Presentations.Count
   try{$d=$a.Presentations.Open($env:FF_FROM,-1,0,0);$d.SaveAs($env:FF_TO,32);$d.Close()}finally{if(!$n){$a.Quit()}}}}"""
WALL = "\0wallpaper"  # stands for a path in _did: the picture behind the desktop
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
    here = os.path.join(winapps.known_folder("Desktop"), head)
    if tail and not os.path.isdir(here) and os.path.isdir(found := winapps.path_of(head) or ""):
        here = found  # a folder named without its place
    return os.path.normpath(os.path.join(here, tail))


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


def _free(path: str) -> str:
    """`path`, or with a number when something is there: nothing is overwritten."""
    stem, kind, n = *os.path.splitext(path), 1
    while os.path.exists(path):
        path = f"{stem} ({(n := n + 1)}){kind}"
    return path


def _beside(target: str, source: str, kind: str = "") -> str:
    """Where a new file goes: beside its source when only a name is given."""
    target = target.strip().strip('"')
    path = _place(target) if re.search(r"[\\/]", target) else os.path.join(os.path.dirname(source), target)
    return path if not kind or os.path.splitext(path)[1] else path + kind


def _zip(sources: list[str], target: str) -> str:
    import zipfile
    path = _free(_beside(target, sources[0], ".zip"))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for source in sources:
            top = os.path.dirname(source)
            out.write(source, os.path.relpath(source, top))
            for base, folders, names in os.walk(source) if os.path.isdir(source) else ():
                for name in folders + names:
                    out.write(os.path.join(base, name), os.path.relpath(os.path.join(base, name), top))
    return path


def _unzip(source: str, target: str | None) -> tuple[str, list[str]]:
    import subprocess
    import zipfile
    folder = _place(target) if target else _free(os.path.splitext(source)[0])
    os.makedirs(folder, exist_ok=True)
    before = set(os.listdir(folder))
    if zipfile.is_zipfile(source):
        try:
            with zipfile.ZipFile(source, metadata_encoding="cp857") as packed:  # old Turkish archives name files so
                if any(p.flag_bits & 1 for p in packed.infolist()):
                    raise OSError("the archive has a password")
                for part in packed.infolist():
                    if not os.path.exists(os.path.join(folder, part.filename)) or part.is_dir():
                        packed.extract(part, folder)
        except zipfile.BadZipFile as exc:
            raise OSError(f"the archive is damaged ({exc})") from None
    else:  # 7z, rar, tar, gz: Windows' own tar reads them
        done = subprocess.run(["tar", "-xkf", source, "-C", folder], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              creationflags=0x08000000, timeout=600)
        if done.returncode and not set(os.listdir(folder)) - before:
            os.rmdir(folder) if not before else None
            raise OSError("this kind of archive cannot be opened here, or it has a password")
    return folder, [n for n in os.listdir(folder) if n not in before]


def _convert(sources: list[str], target: str) -> list[str]:
    from PIL import Image, ImageOps
    kind = "." + re.split(r"[.*]", target.strip().strip('"'))[-1].lower()
    many = len(sources) > 1 or re.search(r"[*?]", target) or "." not in target
    if all(os.path.splitext(s)[1].lower() in PICTURES for s in sources):
        pictures = (ImageOps.exif_transpose(Image.open(s)) for s in sources)
        flat = kind in (".jpg", ".jpeg", ".pdf", ".bmp")
        if flat:  # these hold nothing see-through: white is behind it
            pictures = (Image.alpha_composite(Image.new("RGBA", p.size, "white"), p.convert("RGBA")).convert("RGB") for p in pictures)
        if kind == ".pdf" and "*" not in target and "." in target:
            path = _free(_beside(target, sources[0]))
            first, *more = pictures
            first.save(path, save_all=True, append_images=more, resolution=150)
            return [path]
        if kind not in PICTURES | {".pdf"}:
            raise OSError(f"a picture cannot become {kind}")
        made = []
        for source, picture in zip(sources, pictures, strict=True):
            made.append(_free(os.path.splitext(source)[0] + kind if many else _beside(target, source)))
            picture.save(made[-1], **({"quality": 92} if kind in (".jpg", ".jpeg", ".webp") else {}))
        return made
    made = []
    for source in sources:
        made.append(_free(os.path.splitext(source)[0] + kind if many else _beside(target, source)))
        _office(source, made[-1], kind)
    return made


def _office(source: str, path: str, kind: str) -> None:
    import subprocess
    was = os.path.splitext(source)[1].lower()
    app = next((a for a, kinds in (("word", (".doc", ".docx", ".rtf", ".txt", ".odt", ".pdf", ".html")), ("excel", (".xls", ".xlsx", ".csv", ".ods")),
                                   ("powerpoint", (".ppt", ".pptx", ".odp"))) if was in kinds), None)
    formats = {".pdf": 17, ".docx": 16, ".rtf": 6, ".txt": 7} if app == "word" else {".pdf": 0}
    if not app or kind not in formats or kind == was:
        raise OSError(f"{was} cannot become {kind} here")
    script = OFFICE.replace("KIND", app).replace("FORMAT", str(formats[kind]))
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=60, env=dict(os.environ, FF_FROM=source, FF_TO=path))
    except subprocess.TimeoutExpired as exc:  # it asks something in a window nobody sees: that copy of it, started here, goes
        for pid in re.findall(rb"\d+", exc.stdout or b""):
            subprocess.run(["taskkill", "/F", "/PID", pid.decode()], capture_output=True, creationflags=0x08000000)
        raise OSError("Office waits for something there; open the file and save it as the other kind by hand") from None
    if not os.path.exists(path):
        raise OSError("Office could not do it: " + " ".join(done.stderr.split())[:160])


def _wallpaper(path: str | None = None) -> str:
    """The picture behind the desktop; with a path, that one from now on."""
    if path is None:
        now = ctypes.create_unicode_buffer(520)
        ctypes.windll.user32.SystemParametersInfoW(0x73, 520, now, 0)
        return now.value
    if not ctypes.windll.user32.SystemParametersInfoW(20, 0, path, 3):
        raise OSError("Windows did not take this picture")
    return path


def _screenshot(target: str) -> str:
    import mss
    path = _place(target if os.path.splitext(target)[1] else target + ".png")
    folder, name = os.path.split(path)
    if not os.path.isdir(folder) and os.path.isdir(known := winapps.path_of(os.path.basename(folder)) or ""):
        folder = known  # the folder is there, only not where the model thought
    os.makedirs(folder, exist_ok=True)
    path = _free(os.path.join(folder, name))
    with mss.mss() as screen:
        shot = screen.grab(screen.monitors[1])
    from PIL import Image
    Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX").save(path)
    return path


def _names(paths: list[str]) -> str:
    names = [os.path.basename(p) for p in paths]
    return ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")


def do(line: re.Match) -> tuple[str, str]:
    """(what was done, for the model; the same for the user). Raises OSError with a reason."""
    how, parts, target, packed, archive, into, alone, one, undo = line.groups()
    if undo:
        if not _did:
            raise OSError("nothing was moved, copied or renamed since Freefall started")
        back = 0
        for now, was in reversed(_did.pop()):
            with contextlib.suppress(OSError):
                if now == WALL:
                    _wallpaper(was)
                elif was:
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
    if alone == "save screenshot":
        path = _screenshot(one)
        _did.append([(path, "")])
        return f'the whole screen is saved as "{path}"', f"Ekran görüntüsü: {os.path.basename(path)}"
    sources = _sources(one or parts or archive)
    if not sources:  # no such kind of file there: no reason to stop at it
        return f'nothing there fits {one or parts}, so nothing was to do', "Uyan dosya yok"
    if alone == "wallpaper":
        before = _wallpaper()
        _wallpaper(sources[0])
        _did.append([(WALL, before)])
        return f'"{sources[0]}" is behind the desktop now', "Duvar kâğıdı değişti"
    if packed:
        made = []
        for source in sources:
            folder, came = _unzip(source, into)
            _did.append([(os.path.join(folder, n), "") for n in came] + ([] if into else [(folder, "")]))
            made.append(f'"{folder}": {_names(came)}')
        return "unpacked to " + "; ".join(made), f"Açıldı → {os.path.basename(folder)}"
    if how == "zip":
        path = _zip(sources, target)
        _did.append([(path, "")])
        return f'packed {_names(sources)} into "{path}"', f"Sıkıştırıldı → {os.path.basename(path)}"
    if how == "convert":
        made = _convert(sources, target)
        _did.append([(p, "") for p in made])
        return "made " + ", ".join(f'"{p}"' for p in made[:12]), f"Dönüştürüldü → {_names(made[:2])}"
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
