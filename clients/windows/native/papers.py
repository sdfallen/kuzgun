"""Writes whole documents: the strong model writes what is in them as plain lines, and they become a real PowerPoint, Word or
Excel file in Documents\\Kuzgun\\Belgeler, laid out here (ooxml.py knows the file formats), and open in front of the user."""
from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import os
import re
import time
from datetime import date
from pathlib import Path

import maker
import ooxml

# As parse_line writes it.
LINE = re.compile(r"(write|change) document (.+)", re.I | re.S)
END = "\nend"
FONTS = {f.lower(): f for f in ("Calibri", "Cambria", "Georgia", "Segoe UI", "Trebuchet MS", "Verdana", "Arial", "Times New Roman", "Candara", "Corbel",
                                "Constantia", "Garamond", "Century Gothic", "Bahnschrift", "Franklin Gothic Medium", "Palatino Linotype", "Consolas")}
LOOK = dict(accent="C8553D", dark="1F2A44", soft="F3EFE8", ground="FFFFFF", ink="22262E", head="Georgia", body="Calibri")
PROMPT = """You write whole documents that become real PowerPoint, Word and Excel files. You reply with lines in exactly the form shown and nothing else: no word before or after, no code fence. The first line says which of the three it is, the last line is: end

What is in it is what an expert in the subject would hand in: true, specific, with numbers, names, years and examples you are sure of; never an invented figure, source, quotation or fact about the user. What only the user can know (a name, a date, a school, a phone number, their jobs) and has not said stands as a short gap in square brackets: [Ad Soyad]. The user's language, correct in every letter. As long as the user says; when they say nothing: 8 to 10 slides, or as many pages as such a paper has.
Second line: title. Third line: look, five colours RRGGBB and two fonts: accent (stands out on the ground), dark (for dark areas, white text on it), soft (a very light tint), ground, ink. Choose them for this subject so that it has a face of its own, calm and easy to read. Fonts: Calibri, Cambria, Georgia, Segoe UI, Trebuchet MS, Candara, Corbel, Constantia, Garamond, Century Gothic, Bahnschrift, Palatino Linotype, Times New Roman, Arial.

SLIDES. Each slide begins with == and its kind. Change between the kinds as the content asks; not every slide is points.
slides
title Kahvenin Yolculuğu
look B5542B 2B1D16 F5EEE6 FFFFFF 2A211C | Georgia | Calibri
== cover
# Kahvenin Yolculuğu
Etiyopya'dan fincana altı durak
picture: a steaming cup beside a branch with red coffee cherries, mountains far behind
notes: What the speaker says here, two to four spoken sentences.
== points
# A headline that says the message, not the topic
- Three to five points of 6 to 16 words, each a full thought
notes: ...
== numbers
# Headline
- %40 :: what this number means, up to 12 words (2 to 4 of them)
== steps
# Headline
- Kavurma :: what happens there, up to 14 words (3 to 5 of them)
== compare
# Headline
## Arabica
- point (2 to 4 in each of the two columns)
## Robusta
- point
== table
# Headline
| Ülke | Pay |
| Brezilya | %37 |
== quote
> one sentence that carries the thought
who said it, or nothing
== section
# Name of a new part (only in long talks)
== close
# The last thought
one line under it, or nothing
end
Only the cover has a picture line (English, what an illustrator should draw; leave it out for dry business subjects). Every slide but the section has notes. Tables: at most 5 columns and 7 rows.

PAPER, for Word: homework, essay, report, letter, petition, CV, contract, story.
paper
title Ayçiçeği Neden Güneşe Döner?
look 3F6B4F 21382B EEF3EC FFFFFF 222222 | Cambria | Calibri
cover Ayçiçeği Neden Güneşe Döner? | Biyoloji ödevi | [Ad Soyad] | [Sınıf, numara] | [Tarih]
# Heading
Text in whole paragraphs, one line each, with **bold** and *italic* where they help.
## Smaller heading
- bullet
1. numbered
| table | head |
| cell | cell |
> a quotation or an important sentence
>> text set to the right (date, signature)
<> centred text
--- (a new page)
end
A cover only for homework, reports and theses. Write flowing paragraphs, bullets only for real lists. Letters, petitions and CVs have the form that is customary in the user's country, no cover, one page (a CV: one or two), and a petition has black ink and Times New Roman. A CV begins with "# " and the name.

SHEET, for Excel. Row 1 of every sheet is its title, row 2 the head, the data begins in row 3: count on that in formulas.
sheet
title Aylık Bütçe
look 2E7D6B 1E3A34 EEF5F2 FFFFFF 1F2A28 | Calibri | Calibri
== Bütçe
formats B money, C money, D percent, E date
| Kalem | Plan | Gerçekleşen | Fark | Tarih |
| Kira | 15000 | 15000 | =C3/B3-1 | 2027-01-05 |
| Market | 8000 | 9200 | =C4/B4-1 | 2027-01-31 |
total | Toplam | =SUM(B3:B4) | =SUM(C3:C4) | =C5/B5-1 | |
chart bar | Plan ve gerçekleşen | A3:A4 | B3:B4, C3:C4
end
Formats: money (lira), usd, eur, number, whole, percent (0.12 is 12 %), date, text. Numbers plain, with a point and no unit. Formulas always with English names and commas, also in a Turkish Excel; everything that can be calculated is a formula. A sheet the user fills in has enough rows, with examples clearly meant to be replaced, and formulas that stay empty while the row is empty (=IF(B3="","",B3*C3)). A total only where adding up makes sense, right under the data. Charts: bar, line or pie (a pie for at most 6 parts), only where they show something; the names, then one or more columns of values. More sheets, each with ==, only when that helps; another sheet's cells: 'Bütçe'!B5.

Asked to CHANGE a document of yours, you get its lines. """ + maker.PIECES + """ When most of it has to change, reply with the whole new document instead."""
WAITS_S = 45  # for the picture on the cover, after the words are there
COVER = (620, 750)  # the picture's field, in hundredths of an inch
_desk = maker.Writer(PROMPT)
_last = None  # (title, lines, path, when it was written, the picture)
STORE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "documents"  # the lines of each, to change it another day
KEPT = 20


def wake(like, effort: str | None = None, name: str = ""):
    """A document is about to be wanted: its writer starts."""
    return _desk.wake(like, effort, name)


def known(asked_for: bool = False) -> str:
    """What the planner is told of the documents written so far. `asked_for`: the request speaks of one."""
    if _last and time.time() - _last[3] < 3600:
        return (f'The document "{_last[0]}" ("{_last[2]}") was written by you. A wish about it as a whole (longer, shorter, another look, a slide or a part more) '
                'is the one line change document "what to change", never document and not by keys.' + _others(asked_for))
    there = {title: (path, at) for title, _, path, at, _ in reversed(written())} if asked_for else {}
    if not there:
        return ""
    return ("Documents you wrote before, the newest first: " + "; ".join(f'"{title}" ({time.strftime("%d.%m. %H:%M", time.localtime(at))}, "{path}")' for title, (path, at)
            in sorted(there.items(), key=lambda t: -t[1][1])[:6]) + '. A wish about one of them as a whole (a slide more, shorter, another look) is the one line '
            'change document "its title | what to change", not by keys and nothing opened before; to see it: open "its path".')


def _others(asked_for: bool) -> str:
    """The older ones beside the last, when the request may be about one of them."""
    names = [t for t in dict.fromkeys(d[0] for d in written()) if t != _last[0]][:6] if asked_for else []
    return f' About an older one of yours ({", ".join(names)}): change document "its title | what to change".' if names else ""


def _remember(it: tuple) -> None:
    """Its lines, for a wish on another day. Without them the document is as good, so nothing here may fail it."""
    with contextlib.suppress(OSError):
        STORE.mkdir(parents=True, exist_ok=True)
        at = STORE / f"{time.time_ns()}.json"
        if it[4]:
            at.with_suffix(".png").write_bytes(it[4])
        at.write_text(json.dumps(it[:4], ensure_ascii=False), encoding="utf-8")
        for old in sorted(STORE.glob("*.json"))[:-KEPT]:
            old.with_suffix(".png").unlink(missing_ok=True)
            old.unlink(missing_ok=True)


def written() -> list[tuple]:
    """Those kept, the newest first: (title, lines, path, when, the file of the picture)."""
    out = []
    for at in sorted(STORE.glob("*.json"), reverse=True):
        with contextlib.suppress(OSError, ValueError):
            title, text, path, when = json.loads(at.read_text(encoding="utf-8"))
            if os.path.exists(path):
                out.append((title, text, path, when, at.with_suffix(".png")))
    return out


def _meant(what: str) -> tuple[tuple | None, str]:
    """(the document a wish is about, the wish). Named by its title before a bar, else the one written last."""
    title, bar, wish = what.partition(" | ")
    if not bar and _last:
        return _last, what
    named = [d for d in written() if maker.winapps.fold(d[0]) == maker.winapps.fold(title)] if bar else written()
    if bar and not named:
        if _last and maker.winapps.fold(_last[0]) == maker.winapps.fold(title):
            return _last, wish
        raise OSError(f'no document is called "{title}". There are: ' + ("; ".join(f'"{t}"' for t in dict.fromkeys(d[0] for d in written()[:12])) or "none")
                      + '. Write change document "its title | what to change"')
    if not named:
        return _last, what
    *it, picture = named[0]
    return (*it, picture.read_bytes() if picture.exists() else None), wish if bar else what


def folder() -> str:
    return os.path.join(maker.folder(), "Belgeler")


# ------------------------------------------------------------ The lines
def _look(line: str) -> dict:
    colours, *fonts = (p.strip() for p in line.split("|"))
    look = dict(LOOK)
    look.update(zip(("accent", "dark", "soft", "ground", "ink"), (c.upper() for c in re.findall(r"\b[0-9A-Fa-f]{6}\b", colours)), strict=False))
    for where, font in zip(("head", "body"), fonts, strict=False):
        look[where] = FONTS.get(font.lower(), look[where])
    # What cannot be read is set right here, whatever was chosen.
    look["ink"] = ooxml.readable(look["ink"], look["ground"], 7)
    if ooxml.apart(look["dark"], look["ground"]) < 7:
        look["dark"] = LOOK["dark"] if ooxml.light(look["ground"]) > .4 else "F2F2F2"
    if ooxml.apart(look["soft"], look["ink"]) < 7:
        look["soft"] = ooxml.mix(look["ground"], look["accent"], .08)
    if ooxml.apart(look["accent"], look["ground"]) < 2.2:
        look["accent"] = ooxml.mix(look["accent"], look["dark"], .5)
    return look


def _cells(line: str) -> list[str]:
    line = line.strip()
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.removeprefix("|").removesuffix("|"))]


def _rule(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{2,}:?", c) for c in cells)  # |---|---| under the head


def read(text: str) -> tuple[str, str, dict, list[str]]:
    """What kind, the title, the look, the lines after them. ValueError when it is no document."""
    lines = [line.rstrip() for line in text.replace("\r", "").strip().split("\n")]
    kind = lines[0].strip().lower() if lines else ""
    if kind not in ("slides", "paper", "sheet"):
        raise ValueError("no document was written")
    title, look, rest = "", dict(LOOK), []
    for line in lines[1:]:
        if not title and line.startswith("title "):
            title = line[6:].strip()
        elif line.startswith("look ") and not rest:
            look = _look(line[5:])
        elif line.strip().lower() == "end":
            break
        else:
            rest.append(line)
    return kind, title, look, rest


def plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text).strip()


def slides(lines: list[str]) -> list[dict]:
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("=="):
            out.append(dict(kind=s.strip("= ").lower() or "points", head="", says=[], items=[], parts=[], rows=[], notes="", picture=""))
            continue
        if not s or not out:
            continue
        one = out[-1]
        if re.match(r"(?i)notes?:", s):
            one["notes"] = plain(s.partition(":")[2])
        elif one["notes"] and not re.match(r"[#>|-]|picture:", s):
            one["notes"] += "\n" + plain(s)
        elif s.lower().startswith("picture:"):
            one["picture"] = s.partition(":")[2].strip()
        elif s.startswith("## "):
            one["parts"].append((plain(s[3:]), []))
        elif s.startswith("# "):
            one["head"] = plain(s[2:])
        elif s.startswith("|"):
            if not _rule(cells := _cells(s)):
                one["rows"].append([plain(c) for c in cells])
        elif re.match(r"[-*•] ", s):
            (one["parts"][-1][1] if one["parts"] else one["items"]).append(plain(s[2:]))
        else:
            one["says"].append(plain(s.removeprefix(">")))
    if not out:
        raise ValueError("no slide was written")
    return out


PT = 100 / 72  # a point, in hundredths of an inch


@functools.lru_cache(16)
def _font(name: str, bold: bool):
    """The font itself, 100 high, to measure with; None when this PC does not have it."""
    import winreg
    from PIL import ImageFont
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for says in (f"{name} Bold", name) if bold else (name, f"{name} Regular"):
                    with contextlib.suppress(OSError):
                        file = winreg.QueryValueEx(key, f"{says} (TrueType)")[0]
                        return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", file), 100)
        except OSError:
            continue
    return None


def _long(text: str, font: tuple[str, bool]) -> float:
    """How long the words are, in heights of the letters."""
    there = _font(*font)
    return there.getlength(text) / 100 if there else len(text) * (.62 if font[1] else .53)


def _tall(texts, size: float, wide: float, font: tuple[str, bool], spacing: float = 0.0) -> float:
    """How high the texts become at that size, broken into lines as PowerPoint does it. Infinite when a word is too long for a line."""
    room, gap, lines = wide / (size * PT) * .98, _long(" ", font), 0
    for text in texts:
        at, lines = 0.0, lines + 1
        for word in text.split():
            if (long := _long(word, font)) > room:
                return float("inf")
            if at and at + gap + long > room:
                at, lines = 0.0, lines + 1
            at += long + (gap if at else 0)
    return lines * size * PT * 1.22 + spacing * PT * (len(texts) - 1)


def _fits(texts, size: float, wide: float, high: float, font: tuple[str, bool], spacing: float = 0.0, least: float = 12) -> float:
    """The largest size up to `size` at which the texts fit into the field (hundredths of an inch)."""
    while size > least and _tall(texts, size, wide, font, spacing) > high:
        size -= 1
    return size


def deck(lines: list[str], look: dict, title: str, picture: bytes | None) -> tuple[bytes, int]:
    """The slides, laid out: (the file, how many)."""
    there, out = slides(lines), []
    on_dark = "bg1" if ooxml.apart(look["dark"], look["ground"]) >= 4.5 else "tx1"
    left, wide, bold, thin, strong = 80, ooxml.WIDE - 160, (look["head"], True), (look["body"], False), (look["body"], True)
    for n, one in enumerate(there, 1):
        kind, head, says, items = one["kind"].split()[0], one["head"], one["says"], one["items"]
        if kind in ("cover", "section", "close"):
            s = ooxml.Slide("tx2")
            field = 580 if picture and kind == "cover" else 1000
            if field == 580:
                s.picture((ooxml.WIDE - COVER[0], 0, *COVER), picture, one["picture"])
            size = _fits([head], 54 if kind == "cover" else 44, field, 330, bold, least=26)
            tall = min(_tall([head], size, field, bold), 380)
            top = max(110, (ooxml.HIGH - tall - (110 if says else 0)) / 2)  # all of it together stands in the middle
            s.block((left, top - 32, 90, 7), "accent1")
            s.text((left, top, field, tall), [head], size, on_dark, bold=True, head=True, holder="title", lines=.95)
            if says:
                s.text((left, top + tall + 22, field, 100), says[:2], _fits(says[:2], 22, field, 100, thin), on_dark)
        elif kind == "quote":
            s = ooxml.Slide("bg2")
            words = says or [head]
            s.text((left, 60, 200, 170), ["\u201c"], 130, "accent1", head=True)
            s.text((170, 210, 990, 300), [words[0]], _fits([words[0]], 38, 990, 300, (look["head"], False)), head=True, holder="title", anchor="ctr", lines=1.1)
            if len(words) > 1:
                s.text((170, 545, 990, 50), [words[1]], 20, "accent1", bold=True)
        else:
            s = ooxml.Slide()
            s.block((0, 0, 18, ooxml.HIGH), "accent1")
            s.text((left, 52, wide, 118), [head], _fits([head], 34, wide, 118, bold, least=22), "tx2", bold=True, head=True, holder="title", anchor="ctr", lines=.95)
            top, high = 200, 470
            pairs = [[p.strip() for p in i.partition("::")[::2]] for i in items]
            if kind == "numbers" and pairs:
                pairs, gap = pairs[:4], 30
                w = (wide - gap * (len(pairs) - 1)) / len(pairs)
                big = min(_fits([a], 60, w - 50, 105, strong, least=22) for a, _ in pairs)
                small = min(_fits([b], 20, w - 50, 190, thin) for _, b in pairs)
                tall = max(min(max(_tall([b], small, w - 50, thin) for _, b in pairs), 190) + 225, 270)
                for i, (a, b) in enumerate(pairs):
                    x = left + i * (w + gap)
                    s.block((x, top + 20, w, tall), "bg2")
                    s.block((x, top + 20, w, 7), "accent1")
                    s.text((x + 25, top + 55, w - 50, 110), [a], big, "accent1", bold=True, anchor="ctr")
                    s.text((x + 25, top + 190, w - 50, 195), [b], small)
            elif kind == "steps" and pairs:
                pairs, gap = pairs[:6], 26
                w = (wide - gap * (len(pairs) - 1)) / len(pairs)
                name = min(_fits([a], 22, w, 70, bold) for a, _ in pairs)
                small = min(_fits([b], 18, w, 230, thin) for _, b in pairs)
                s.block((left, top + 57, wide - w + 60, 4), "bg2")
                for i, (a, b) in enumerate(pairs):
                    x = left + i * (w + gap)
                    s.block((x, top + 30, 58, 58), "accent1", "ellipse")
                    s.text((x, top + 30, 58, 58), [str(i + 1)], 22, "bg1" if ooxml.apart(look["accent"], look["ground"]) >= 3 else "tx1", bold=True, align="ctr", anchor="ctr")
                    s.text((x, top + 115, w, 75), [a], name, "tx2", bold=True, head=True)
                    s.text((x, top + 198, w, 240), [b], small)
            elif kind == "compare" and one["parts"]:
                parts, gap = one["parts"][:3], 30
                w = (wide - gap * (len(parts) - 1)) / len(parts)
                size = min(_fits(points, 20, w - 94, 330, thin, 10) for _, points in parts)
                high = min(high, max(max(_tall(points, size, w - 94, thin, 10) for _, points in parts) + 165, 260))
                for i, (name, points) in enumerate(parts):
                    x = left + i * (w + gap)
                    s.block((x, top, w, high), "bg2")
                    s.block((x, top, w, 7), "accent1" if i % 2 == 0 else "tx2")
                    s.text((x + 30, top + 32, w - 60, 55), [name], _fits([name], 25, w - 60, 55, bold), "tx2", bold=True, head=True, anchor="ctr")
                    s.text((x + 30, top + 110, w - 60, 335), points, size, bullet="•", spacing=10)
            elif one["rows"]:
                rows = one["rows"][:9]
                size = 18 if len(rows) <= 6 and len(rows[0]) <= 4 else 15
                s.table((left, top, wide, min(high, 62 * len(rows))), rows, size)
            else:
                texts = [plain(i.replace(" :: ", ": ")) for i in items] or says or [p for name, points in one["parts"] for p in (name, *points)]
                size = _fits(texts, 26, wide - 94, high, thin, 16)
                free = (high - _tall(texts, size, wide - 94, thin)) / PT / max(len(texts), 1)
                s.text((left, top, wide - 60, high), texts, size, bullet="•" if len(texts) > 1 else "", spacing=min(max(free, 12), 30), holder="body", lines=1.05)
            s.text((ooxml.WIDE - 160, 697, 80, 28), [str(n)], 12, "tx1", align="r")
        s.notes = one["notes"]
        out.append(s)
    return ooxml.deck(out, look, title), len(out)


def paper(lines: list[str], look: dict, title: str) -> tuple[bytes, int]:
    """The Word file and how many words are in it."""
    parts, formal = [], look["body"] == "Times New Roman"
    for line in lines:
        s = line.strip()

        def also(kind, what):
            """One more of a list or a table that goes on."""
            if parts and parts[-1][0] == kind:
                parts[-1][1].append(what)
            else:
                parts.append((kind, [what]))
        if not s:
            if parts and parts[-1][0] in ("bullets", "numbers", "table"):
                parts.append(("gap", ""))
        elif s.startswith("cover "):
            name, *more = _cells(s[6:])
            parts.append(("cover", (name, more[0] if more else "", more[1:])))
        elif heads := re.match(r"(#{1,3}) (.+)", s):
            parts.append(("title" if len(heads[1]) == 1 and not parts and not formal else f"h{len(heads[1])}", plain(heads[2])))
        elif s.startswith(">>"):
            parts.append(("right", s[2:].strip()))
        elif s.startswith("<>"):
            parts.append(("centre", s[2:].strip()))
        elif s.startswith(">"):
            parts.append(("quote", s[1:].strip()))
        elif re.match(r"-{3,}", s):
            parts.append(("break", ""))
        elif s.startswith("|"):
            if not _rule(cells := _cells(s)):
                also("table", cells)
        elif re.match(r"[-*•] ", s):
            also("bullets", s[2:].strip())
        elif number := re.match(r"\d{1,3}[.)] (.+)", s):
            also("numbers", number[1])
        else:
            parts.append(("p", s))
    if not parts:
        raise ValueError("the paper is empty")
    parts = [p for p in parts if p[0] != "gap"]
    words = len(re.findall(r"\w+", " ".join(lines)))
    return ooxml.paper(parts, look, title, size=12 if formal else 11.5, numbered=words > 450), words


def _value(text: str, form: str):
    """A cell as Excel should have it: a number, a day, a formula or the words."""
    if text.startswith("="):
        out, inside = [], False
        for c in text:  # as the file wants it: commas between arguments, also when it was written for a Turkish Excel
            inside ^= c == '"'
            out.append("," if c == ";" and not inside else c)
        text = "".join(out)
        bare = re.sub(r'"[^"]*"', "", text)
        whole = text.count('"') % 2 == 0 and bare.count("(") == bare.count(")") and not re.search(r"[-+*/^&=<>,(]$", bare) and len(text) > 1
        return text if whole else " " + text  # Excel would not open a file with a broken one
    if form == "text":
        return text
    if day := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", text):
        try:
            return (date(*map(int, day.groups())) - date(1899, 12, 30)).days if form == "date" else text
        except ValueError:
            return text
    if re.fullmatch(r"-?\d{1,15}(\.\d+)?", text) and not re.match(r"-?0\d", text):
        return float(text) if "." in text else int(text)
    if form == "percent" and (part := re.fullmatch(r"%\s?(-?\d+(?:[.,]\d+)?)|(-?\d+(?:[.,]\d+)?)\s?%", text)):
        return float((part[1] or part[2]).replace(",", ".")) / 100
    return text


def sheets(lines: list[str], title: str) -> list[dict]:
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("=="):
            name = re.sub(r"[\[\]:*?/\\']", " ", s.strip("= ")).strip()[:31] or f"Sayfa{len(out) + 1}"
            while name.lower() in {o["name"].lower() for o in out}:
                end = f" ({len(out) + 1})"
                name = name[:31 - len(end)] + end
            out.append(dict(name=name, rows=[], formats={}, charts=[]))
            continue
        if not s:
            continue
        if not out:
            out.append(dict(name=re.sub(r"[\[\]:*?/\\']", " ", title)[:31].strip() or "Sayfa1", rows=[], formats={}, charts=[]))
        one = out[-1]
        if s.lower().startswith("formats "):
            for column, form in re.findall(r"\b([A-Z]{1,2}) (\w+)", s[8:]):
                if form in ooxml.FORMATS:
                    one["formats"][sum((ord(c) - 64) * 26 ** i for i, c in enumerate(reversed(column))) - 1] = form
        elif s.lower().startswith("chart "):
            kind, name, names, values, *_ = [c.strip() for c in s[6:].split("|")] + [""] * 4
            cells = re.findall(r"\b[A-Z]{1,2}\d+:[A-Z]{1,2}\d+\b", values)
            if kind in ("bar", "line", "pie") and re.fullmatch(r"[A-Z]{1,2}\d+:[A-Z]{1,2}\d+", names) and cells:
                one["charts"].append((kind, name, names, [(re.match("[A-Z]+", c)[0] + "2", c) for c in cells]))
        elif s.startswith("|") or s.lower().startswith("total"):
            kind = "total" if s[0] != "|" else "row" if any(k == "head" for k, _ in one["rows"]) else "head"
            cells = _cells(s[5:] if kind == "total" else s)
            if _rule(cells):
                continue
            if not one["rows"]:
                one["rows"].append(("title", [title if len(out) == 1 else one["name"]]))
            one["rows"].append((kind, [_value(plain(c), "text" if kind == "head" else one["formats"].get(i, "")) for i, c in enumerate(cells)]))
    out = [o for o in out if o["rows"]]
    names = {o["name"].lower() for o in out}
    for one in out:  # a sheet that is not there would make Excel repair the file
        for _, cells in one["rows"]:
            for i, cell in enumerate(cells):
                if isinstance(cell, str) and cell.startswith("=") and any(
                        (a or b).lower() not in names for a, b in re.findall(r"'([^']+)'!|([\w.]+)!", re.sub(r'"[^"]*"', "", cell))):
                    cells[i] = " " + cell
    if not out:
        raise ValueError("the table is empty")
    return out


def made(text: str, picture: bytes | None = None) -> tuple[str, str, bytes, str]:
    """(title, ending, the file, what it has) of the lines."""
    kind, title, look, lines = read(text)
    title = title or "Belge"
    if kind == "slides":
        data, n = deck(lines, look, title, picture)
        return title, ".pptx", data, f"{n} slides with speaker's notes"
    if kind == "paper":
        data, n = paper(lines, look, title)
        return title, ".docx", data, f"{n} words"
    there = sheets(lines, title)
    return title, ".xlsx", ooxml.book(there, look, title), "sheets " + ", ".join(f'"{s["name"]}" ({len(s["rows"]) - 2} rows)' for s in there)


# ------------------------------------------------------------ From the wish to the open file
async def _picture(what: str, like, effort, name) -> bytes | None:
    """The picture on the cover; none when it fails, the cover looks well without it."""
    import io
    import art
    try:
        writer, text = art.wake(like, effort, name), ""

        def tell(piece):
            nonlocal text
            text += piece
        high = round(art.WIDE * COVER[1] / COVER[0])
        await art._desk.write(writer, f"DRAW, W={art.WIDE} H={high}: {what}. It fills the whole field to its edges, with a background, no text.", tell)
        image = await asyncio.to_thread(art._easel.picture, art.begun(text), (992, 1200), None)
        if art.empty(image):
            return None
        out = io.BytesIO()
        image.convert("RGB").save(out, "PNG", optimize=True)
        return out.getvalue()
    except asyncio.CancelledError:
        raise
    except Exception:
        return None


async def run(line: re.Match, request: str, provider, like, effort, name, step=lambda text: None, spoken_to=lambda: False) -> tuple[str, str]:
    """(what was written, its path), for the model. Raises OSError with a reason."""
    return await maker.going_on(_run(line, request, provider, like, effort, name, step), spoken_to)


async def _run(line, request, provider, like, effort, name, step) -> tuple[str, str]:
    global _last
    began, new, what = time.monotonic(), line[1].lower() == "write", line[2].strip()
    if not new:
        it, what = await asyncio.to_thread(_meant, what)
        if not it:
            raise OSError('no document was written yet: use document "what it is"')
        if not os.path.exists(it[2]) or os.path.getmtime(it[2]) > it[3] + 2:
            raise OSError("the user has moved it or worked on it since: change it by hand in its program, what they did must stay")
    ask = f"{'WRITE' if new else 'CHANGE'}: {what}\nThe user's own words: {request}\nToday is {date.today():%d.%m.%Y}." + ("" if new else f"\n\nIts lines:\n{it[1]}")
    heard, told, drawing = "", 0, None

    def tell(piece):
        """The user sees how far it is, and the picture on the cover is begun as soon as it is known."""
        nonlocal heard, told, drawing
        heard += piece
        if not new:
            return
        if drawing is None and (cover := re.search(r"^picture: *(.+)\n", heard, re.M)):
            drawing = asyncio.ensure_future(_picture(cover[1], like, effort, name))
        heads = re.findall(r"^(?:#{1,2} |== (?!\w+$))(.+)\n", heard, re.M)
        if len(heads) > told:
            told = len(heads)
            step(plain(heads[-1])[:80])
    try:
        async with asyncio.timeout(maker.LONGEST_S):
            reply = await _desk.write(provider, ask, tell)
            text = _bare(reply) if new else maker.changed(it[1], reply + "\n", END)
            if not text:  # a piece was not copied exactly: once more, whole
                text = _bare(await _desk.write(provider, ask + "\n\nReply with the whole new document this time, not with pieces.", lambda piece: None))
        text = _bare(text)
        picture = None if new else it[4]
        if drawing:
            step("Kapak resmi")
            done, _ = await asyncio.wait({drawing}, timeout=WAITS_S)
            picture = drawing.result() if done else None
    finally:
        if drawing and not drawing.done():
            drawing.cancel()
    try:
        title, ending, data, has = await asyncio.to_thread(made, text, picture)
    except (ValueError, IndexError) as exc:
        raise OSError(str(exc)) from None
    path = await asyncio.to_thread(_keep, title, ending, data)
    _last = title, text, path, os.path.getmtime(path), picture
    await asyncio.to_thread(_remember, _last)
    gaps = list(dict.fromkeys(re.findall(r"\[[^\]\n]{2,40}\]", text)))[:8] if ending == ".docx" else []
    return (f'the document "{title}" is written and laid out ({time.monotonic() - began:.0f} s): {has}. It is "{path}"'
            + (f"; the user fills in {', '.join(gaps)}" if gaps else "") + '. A wish about it later: change document "what to change".'), path


def _bare(text: str) -> str:
    """The lines alone, without a fence or words around them."""
    start = re.search(r"^(slides|paper|sheet)[ \t]*\n", text.replace("\r", ""), re.M)
    lines = (text.replace("\r", "")[start.start():] if start else text).rstrip().removesuffix("```").rstrip()
    end = re.search(r"\nend[ \t]*(\n|$)", lines)
    return (lines[:end.start()] if end else lines) + END + "\n"


def _keep(title: str, ending: str, data: bytes) -> str:
    """Never over another one: the last may be open, and a file open in Office cannot be written."""
    os.makedirs(folder(), exist_ok=True)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    name = " ".join(name.split())[:60].strip(" .") or "Belge"
    path, n = os.path.join(folder(), name + ending), 1
    while True:
        try:
            with open(path, "xb") as out:
                out.write(data)
            return path
        except FileExistsError:
            path = os.path.join(folder(), f"{name} ({(n := n + 1)}){ending}")
