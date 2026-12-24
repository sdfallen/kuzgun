"""Changes photos as a sentence says, without a window: the look, the background, the cut, words on them.

    edit "Masaüstü\\ben.jpg": cinematic, text "Tokyo 2026"
    edit "Resimler\\kedi.png": no background            (a see-through picture)
    edit "ben.jpg": background "Resimler\\sehir.jpg", neon
    edit "a.jpg" "b.jpg" "c.jpg": collage, border white

The photo itself is never written to: the result is a new picture beside it. What stands in
front is found by the installed PowerPoint's own background remover: no site gets the photo.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile

import files
import winapps

LONGEST = 4096  # pixels; a bigger photo is made smaller first
COLOURS = {"beyaz": "white", "siyah": "black", "kirmizi": "red", "mavi": "blue", "yesil": "green", "sari": "yellow",
           "turuncu": "orange", "mor": "purple", "pembe": "pink", "gri": "gray", "lacivert": "navy", "turkuaz": "turquoise"}
# PowerPoint keeps what it takes for the subject and leaves the rest see-through.
CUT = r"""param($from,$to)
$ErrorActionPreference='Stop'
$had=@(Get-Process powerpnt -ErrorAction SilentlyContinue).Count
$a=New-Object -ComObject PowerPoint.Application
try{
 $a.Visible=-1
 $d=$a.Presentations.Add(-1)
 try{
  $s=$d.Slides.Add(1,12);$p=$s.Shapes.AddPicture($from,0,-1,0,0,-1,-1)
  $a.Activate();$p.Select()
  $a.CommandBars.ExecuteMso('PictureBackgroundRemoval')
  for($i=0;$i -lt 80;$i++){Start-Sleep -m 60;try{if($a.CommandBars.GetEnabledMso('BackgroundRemovalClose')){break}}catch{}}
  Start-Sleep -m 500
  $s.Shapes.AddTextbox(1,0,0,10,10)|Out-Null  # going on to something else keeps the cut
  Start-Sleep -m 300
  $p.Export($to,2)
 }finally{$d.Saved=-1;$d.Close()}
}finally{if(!$had){$a.Quit()}}"""


def _colour(word: str):
    from PIL import ImageColor
    word = COLOURS.get(winapps.fold(word.strip()), word.strip())
    try:
        return ImageColor.getrgb(word)[:3]
    except ValueError:
        return None


def _curve(picture, points):
    """Each channel through its own curve, given as (from, to) pairs from 0 to 255."""
    table = []
    for channel in points:
        for v in range(256):
            (a, b), (c, d) = next(pair for pair in zip(channel, channel[1:], strict=False) if v <= pair[1][0])
            table.append(round(b + (d - b) * (v - a) / max(1, c - a)))
    return picture.point(table)


def _vignette(picture, strength=.55):
    from PIL import Image
    dark = Image.radial_gradient("L").resize(picture.size).point(lambda v: round(max(0, v - 90) / 165 * 255 * strength))
    return Image.composite(Image.new("RGB", picture.size), picture, dark)


def _glow(picture, amount=.45):
    from PIL import ImageChops, ImageFilter
    light = picture.point(lambda v: max(0, v - 120) * 2 * amount).filter(ImageFilter.GaussianBlur(max(picture.size) / 60))
    return ImageChops.screen(picture, light)


def _factor(kind, by):
    from PIL import ImageEnhance
    return lambda p: getattr(ImageEnhance, kind)(p).enhance(by)


def _cinematic(picture):
    from PIL import ImageDraw
    picture = _curve(_factor("Color", .92)(picture), [  # orange light, teal shadow
        [(0, 0), (70, 58), (180, 196), (255, 255)], [(0, 6), (128, 128), (255, 248)], [(0, 26), (90, 98), (190, 172), (255, 226)]])
    picture = _vignette(_glow(picture, .2), .5)
    w, h = picture.size
    if (bar := round(min((h - w / 2.39) / 2, h * .08))) > 0 and w > h:  # no head is cut off
        draw = ImageDraw.Draw(picture)
        draw.rectangle((0, 0, w, bar), "black")
        draw.rectangle((0, h - bar, w, h), "black")
    return picture


def _neon(picture):
    return _vignette(_glow(_curve(_factor("Contrast", 1.15)(_factor("Color", 1.5)(picture)), [
        [(0, 18), (120, 128), (255, 255)], [(0, 0), (128, 104), (255, 240)], [(0, 46), (120, 158), (255, 255)]]), .5), .6)


def _vintage(picture):
    return _vignette(_curve(_factor("Color", .7)(picture), [
        [(0, 34), (128, 144), (255, 250)], [(0, 24), (128, 130), (255, 236)], [(0, 30), (128, 110), (255, 200)]]), .45)


LOOKS = {
    "cinematic": _cinematic, "neon": _neon, "vintage": _vintage,
    "black and white": lambda p: p.convert("L").convert("RGB"),
    "warmer": lambda p: _curve(p, [[(0, 0), (128, 142), (255, 255)], [(0, 0), (255, 255)], [(0, 0), (128, 112), (255, 238)]]),
    "cooler": lambda p: _curve(p, [[(0, 0), (128, 114), (255, 240)], [(0, 0), (255, 255)], [(0, 0), (128, 142), (255, 255)]]),
    "brighter": _factor("Brightness", 1.2), "darker": _factor("Brightness", .8), "more contrast": _factor("Contrast", 1.25),
    "more colour": _factor("Color", 1.35), "less colour": _factor("Color", .65), "sharper": _factor("Sharpness", 2.2),
    "vignette": _vignette, "glow": _glow}


def _box(size, ratio):
    w, h = size
    cw, ch = (w, round(w / ratio)) if w / h < ratio else (round(h * ratio), h)
    return (w - cw) // 2, (h - ch) // 3 if ch < h else 0, cw, ch  # heads are nearer the top


def _crop(picture, ratio):
    x, y, w, h = _box(picture.size, ratio)
    return picture.crop((x, y, x + w, y + h))


def _font(size: int, black=True):
    from PIL import ImageFont
    for name in ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf") if black else ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts", name), size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def words(picture, text: str, where: str, colour):
    from PIL import Image, ImageDraw, ImageFilter
    w, h = picture.size
    size = min(h // 5, round(w * .86 / max(1, _font(100).getlength(max(text.split("\n"), key=len))) * 100))
    font, layer = _font(max(12, size)), Image.new("RGBA", picture.size)
    draw = ImageDraw.Draw(layer)
    box = draw.multiline_textbbox((0, 0), text, font=font, align="center")
    x = (w - box[2] - box[0]) / 2
    y = {"top": h * .06, "middle": (h - box[3]) / 2}.get(where, h * .94 - box[3])
    shade = Image.new("RGBA", picture.size)
    ImageDraw.Draw(shade).multiline_text((x, y), text, font=font, fill=(0, 0, 0, 210), align="center")
    draw.multiline_text((x, y), text, font=font, fill=(*(colour or (255, 255, 255)), 255), align="center")
    picture = picture.convert("RGBA")
    picture.alpha_composite(shade.filter(ImageFilter.GaussianBlur(max(2, size / 14))))
    picture.alpha_composite(layer)
    return picture


def _subject(picture):
    """`picture` with everything behind its subject see-through."""
    from PIL import Image
    folder = tempfile.mkdtemp(prefix="freefall-photo-")
    script, whole, out = (os.path.join(folder, n) for n in ("cut.ps1", "whole.jpg", "cut.png"))
    w, h = picture.size
    try:
        # The remover takes what touches an edge for background: the last rows go on for a while below.
        low = Image.new("RGB", (w, h + h // 7))
        low.paste(picture.convert("RGB"))
        low.paste(picture.convert("RGB").crop((0, h - 1, w, h)).resize((w, h // 7)), (0, h))
        low.save(whole, quality=95)
        with open(script, "w", encoding="utf-8-sig") as f:
            f.write(CUT)
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script, whole, out],
                              capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, creationflags=0x08000000, timeout=60)
        if not os.path.exists(out):
            raise OSError("the background could not be taken away: PowerPoint did not do it " + " ".join(done.stderr.split())[:160])
        with Image.open(out) as cut:
            cut = cut.convert("RGBA")
            cut = cut.crop((0, 0, cut.width, round(cut.height * h / (h + h // 7))))
        cut = cut.resize((w, h), Image.LANCZOS) if cut.size != (w, h) else cut
        if not cut.getbbox() or cut.getextrema()[3][0] == 255:
            raise OSError("nothing stands out from the background of this picture")
        return cut
    except subprocess.TimeoutExpired:
        raise OSError("the background could not be taken away in a minute") from None
    finally:
        for left in (script, whole, out):
            if os.path.exists(left):
                os.remove(left)
        os.rmdir(folder)


def _behind(cut, what: str):
    """The cut-out on a colour, a picture, or its own photo out of focus."""
    from PIL import Image, ImageFilter
    if colour := _colour(what):
        back = Image.new("RGB", cut.size, colour)
    else:
        with Image.open(files._sources(what)[0]) as other:
            back = _crop(other.convert("RGB"), cut.width / cut.height).resize(cut.size, Image.LANCZOS)
        back = back.filter(ImageFilter.GaussianBlur(max(cut.size) / 500))
    back = back.convert("RGBA")
    back.alpha_composite(cut)
    return back


def _collage(pictures):
    from PIL import Image
    n = len(pictures)
    across = 1 if n == 1 else 2 if n <= 4 else 3
    down, side, gap = -(-n // across), 1500 // across, 14
    sheet = Image.new("RGB", (across * side + gap * (across + 1), down * side + gap * (down + 1)), "white")
    for i, picture in enumerate(pictures):
        last = n % across and i >= n - n % across  # a short last row is filled
        width = (sheet.width - gap * (n % across + 1)) // (n % across) if last else side
        x = gap + (i % across) * (width + gap)
        sheet.paste(_crop(picture.convert("RGB"), width / side).resize((width, side), Image.LANCZOS), (x, gap + (i // across) * (side + gap)))
    return sheet


# Every wish and the words that mean it.
WISH = re.compile(r'\s*(?:(?P<text>text) "(?P<words>[^"]+)"(?: (?P<where>top|middle|bottom))?(?: (?P<ink>[\w#]+))?|'
                  r'(?P<none>no background)|(?P<blurred>blur(?:red)? background)|background "?(?P<back>[^",]+)"?|'
                  r"crop (?P<cw>\d+(?:\.\d+)?):(?P<ch>\d+(?:\.\d+)?)|(?:width|resize) (?P<width>\d+)|rotate (?P<turn>-?\d+)|"
                  r"(?P<flip>flip)|(?P<blur>blur)|(?P<collage>collage)|border (?P<border>[\w#]+)|(?P<look>" + "|".join(LOOKS) + r"))\s*(?:,|$)", re.I)


def edit(paths: list[str], wishes: str) -> tuple[str, str]:
    """Where the new picture is, and the wishes nobody could read."""
    from PIL import Image, ImageFilter, ImageOps
    pictures = []
    for path in paths:
        with Image.open(path) as p:
            p = ImageOps.exif_transpose(p)
            p.thumbnail((LONGEST, LONGEST))
            pictures.append(p.convert("RGBA" if "A" in p.getbands() or "transparency" in p.info else "RGB"))
    picture, unread, at = pictures[0], [], 0
    while at < len(wishes):
        wish = WISH.match(wishes, at)
        if not wish:
            end = wishes.find(",", at)
            end = len(wishes) if end < 0 else end
            unread += [wishes[at:end].strip()] if wishes[at:end].strip() else []
            at = end + 1
            continue
        at = wish.end()
        w = wish.groupdict()
        if w["collage"]:
            picture = _collage(pictures)
        elif w["none"] or w["back"] or w["blurred"]:
            whole, picture = picture.convert("RGB"), _subject(picture)
            if w["back"]:
                picture = _behind(picture, w["back"])
            elif w["blurred"]:
                back = whole.filter(ImageFilter.GaussianBlur(max(whole.size) / 70)).convert("RGBA")
                back.alpha_composite(picture)
                picture = back
        elif w["look"]:
            alpha = picture.getchannel("A") if picture.mode == "RGBA" else None
            picture = LOOKS[w["look"].lower()](picture.convert("RGB"))
            if alpha:
                picture.putalpha(alpha)
        elif w["text"]:
            picture = words(picture, w["words"].replace("\\n", "\n"), (w["where"] or "bottom").lower(), _colour(w["ink"]) if w["ink"] else None)
        elif w["cw"]:
            picture = _crop(picture, float(w["cw"]) / float(w["ch"]))
        elif w["width"]:
            width = min(LONGEST, max(8, int(w["width"])))
            picture = picture.resize((width, max(1, round(picture.height * width / picture.width))), Image.LANCZOS)
        elif w["turn"]:
            picture = picture.rotate(-int(w["turn"]), expand=True, resample=Image.BICUBIC)
        elif w["flip"]:
            picture = ImageOps.mirror(picture)
        elif w["blur"]:
            picture = picture.filter(ImageFilter.GaussianBlur(max(picture.size) / 120))
        elif w["border"]:
            picture = ImageOps.expand(picture.convert("RGB"), max(picture.size) // 40, _colour(w["border"]) or "white")
    clear = picture.mode == "RGBA" and picture.getextrema()[3][0] < 250
    stem = os.path.splitext(paths[0])[0]
    path = files._free(f"{stem} (düzenlendi){'.png' if clear else '.jpg'}")
    picture.save(path) if clear else picture.convert("RGB").save(path, quality=94)
    files._did.append([(path, "")])  # "geri al" takes it away
    return path, ", ".join(unread) and f"{', '.join(unread)} (there is: {', '.join(LOOKS)})"
