"""Build a private, isolated runtime from the reviewed Windows venv. No profile data."""
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
repo, out, cache = map(lambda s: Path(s).resolve(), sys.argv[1:])
base = Path(sys.base_prefix)
site = Path(sys.prefix) / "Lib/site-packages"
if sys.version_info[:3] != (3, 13, 17) or sys.maxsize < 2**32:
    raise SystemExit("Use the Windows x64 Python 3.13.17 venv.")
dest = out / "engine"
dest.mkdir(parents=True, exist_ok=True)
skip = shutil.ignore_patterns("__pycache__", "*.pyc", "test", "tests", "idlelib", "tkinter", "turtledemo",
                             "ensurepip", "site-packages", "venv", "_test*", "tcl*.dll", "tk*.dll", "_tkinter.pyd")
def tree(src, dst):
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=skip)

for file in ["python.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]:
    shutil.copy2(base/file, dest/file)
tree(base/"DLLs", dest/"DLLs")
tree(base/"Lib", dest/"Lib")
for name in ("PIL mss anyio httpx httpcore h11 certifi idna sniffio websockets dotenv msgpack "
              "typing_extensions.py _sounddevice_data _sounddevice.py sounddevice.py "
             "pypdfium2 pypdfium2_raw pypdfium2_cfg "
             "_cffi_backend.cp313-win_amd64.pyd cffi pycparser").split():
    p = site/name
    if not p.exists() and name == "sniffio":
        continue
    if p.is_dir():
        tree(p, dest/p.name)
    else:
        shutil.copy2(p, dest/p.name)
    for info in site.glob(name.split("/")[0].split(".")[0] + "-*.dist-info"):
        tree(info, dest/info.name)
for pkg in ("pywin32", "mss", "pillow", "python_dotenv"):
    for info in site.glob(pkg + "-*.dist-info"):
        tree(info, dest/info.name)
for rel in ["win32/win32gui.pyd", "win32/win32process.pyd", "win32/win32api.pyd",
            "pywin32_system32/pywintypes313.dll"]:
    shutil.copy2(site/rel, dest/Path(rel).name)
tree(repo/"src/freefall", dest/"freefall")
for name in ("bridge.py", "speech.py", "ear.py", "keys.py", "pen.py", "tetris.py", "files.py", "captions.py", "winapps.py", "uia.py", "quick.py", "puzzles.py", "memory.py", "chess_play.py", "finger.py", "signin.py", "reading.py", "pcinfo.py", "webpage.py"):
    shutil.copy2(here/name, dest/name)
(dest/"python313._pth").write_text("Lib\nDLLs\n.\n", encoding="ascii")
shutil.copy2(repo/"LICENSE", out/"Freefall-LICENSE.txt")
for name, digest in (
    ("tr.zip", "8c8d07cec1bce31add14967c16891c84152cdf76d391e33c08278119b9ea96e5"),
    ("vosk-0.3.45-py3-none-win_amd64.whl", "6994ddc68556c7e5730c3b6f6bad13320e3519b13ce3ed2aa25a86724e7c10ac"),
):
    file = cache/name
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError("Unexpected artifact: " + name)
    with zipfile.ZipFile(file) as z:
        for path in z.namelist():
            if name == "tr.zip" or path.endswith((".dll", "METADATA")):
                z.extract(path, dest)
# Stockfish 19 (GPL v3), run as a separate program; its licence and source go with it.
file = cache/"stockfish-windows-x86-64-universal.zip"
if hashlib.sha256(file.read_bytes()).hexdigest() != "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7":
    raise ValueError("Unexpected artifact: " + file.name)
with zipfile.ZipFile(file) as z:
    (dest/"stockfish").mkdir(exist_ok=True)
    for path in z.namelist():
        if path.endswith(".exe"):
            (dest/"stockfish/stockfish.exe").write_bytes(z.read(path))
        elif path.endswith(("Copying.txt", "AUTHORS")):
            (dest/"stockfish"/Path(path).name).write_bytes(z.read(path))
        elif path.startswith("stockfish/src/") and not path.endswith("/"):
            to = dest/"stockfish"/Path(path).relative_to("stockfish")
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(z.read(path))
shutil.copy2(here/"NOTICE.txt", out/"NOTICE.txt")
shutil.copy2(next(site.glob("cryptography-*.dist-info/licenses/LICENSE.APACHE")), out/"Apache-2.0.txt")
