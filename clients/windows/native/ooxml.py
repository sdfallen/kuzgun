"""PowerPoint, Word and Excel files written from plain data: the parts Office wants, and no more of them.
Nothing but a zip of XML, so it needs neither Office nor a library. papers.py says what is in them."""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape, quoteattr

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
KINDS = "application/vnd.openxmlformats-officedocument."


def _legal(text) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(text))


def x(text) -> str:
    """Text as XML may hold it."""
    return escape(_legal(text))


def quoted(text) -> str:
    """The same as an attribute, with its quotes."""
    return quoteattr(_legal(text))


class Package:
    """The files of one document, what kind each is, and which belongs to which."""

    def __init__(self):
        self.files, self.kinds, self.rels = {}, {}, {}

    def add(self, name: str, text, kind: str = "") -> None:
        self.files[name] = text if isinstance(text, bytes) else (HEAD + text).encode()
        if kind:
            self.kinds[name] = kind

    def tie(self, of: str, kind: str, to: str, outside: bool = False) -> str:
        """The id by which the part `of` names the part `to`."""
        there = self.rels.setdefault(of, [])
        there.append((f"rId{len(there) + 1}", kind if "://" in kind else f"{REL}/{kind}", to, outside))
        return there[-1][0]

    def bytes(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                       '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                       + "".join(f'<Override PartName="/{n}" ContentType="{k}"/>' for n, k in self.kinds.items()) + "</Types>")
            for of, ties in self.rels.items():
                folder, _, name = of.rpartition("/")
                z.writestr(f"{folder + '/' if folder else ''}_rels/{name}.rels", HEAD + f'<Relationships xmlns="{PKG}">' + "".join(
                    f'<Relationship Id="{i}" Type="{k}" Target={quoteattr(t)}{" TargetMode=" + chr(34) + "External" + chr(34) if o else ""}/>'
                    for i, k, t, o in ties) + "</Relationships>")
            for name, data in self.files.items():
                z.writestr(name, data)
        return out.getvalue()


def _about(package: Package, title: str) -> None:
    package.add("docProps/core.xml", '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{x(title)}</dc:title></cp:coreProperties>',
                "application/vnd.openxmlformats-package.core-properties+xml")
    package.tie("", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml")


def light(colour: str) -> float:
    """How light a colour RRGGBB is to the eye, 0 to 1 (WCAG)."""
    parts = [int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in parts)
    return .2126 * r + .7152 * g + .0722 * b


def apart(a: str, b: str) -> float:
    """The contrast of two colours, 1 to 21."""
    a, b = sorted((light(a), light(b)))
    return (b + .05) / (a + .05)


def readable(ink: str, ground: str, least: float = 4.5) -> str:
    """`ink`, or black or white when it cannot be read on `ground`."""
    return ink if apart(ink, ground) >= least else max(("111111", "FFFFFF"), key=lambda c: apart(c, ground))


def mix(a: str, b: str, part: float) -> str:
    return "".join(f"{round(int(a[i:i + 2], 16) * (1 - part) + int(b[i:i + 2], 16) * part):02X}" for i in (0, 2, 4))


def theme(look: dict) -> str:
    colours = dict(dk1=look["ink"], lt1=look["ground"], dk2=look["dark"], lt2=look["soft"], accent1=look["accent"], accent2=look["dark"],
                   accent3=mix(look["accent"], look["dark"], .5), accent4=mix(look["accent"], "FFFFFF", .4), accent5=mix(look["dark"], "FFFFFF", .4),
                   accent6=mix(look["accent"], "000000", .35), hlink=look["accent"], folHlink=look["dark"])
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="9525">{fill}</a:ln>'
    font = '<a:latin typeface={}/><a:ea typeface=""/><a:cs typeface=""/>'
    return (f'<a:theme xmlns:a="{A}" name="Kuzgun"><a:themeElements><a:clrScheme name="Kuzgun">'
            + "".join(f'<a:{n}><a:srgbClr val="{c}"/></a:{n}>' for n, c in colours.items())
            + f'</a:clrScheme><a:fontScheme name="Kuzgun"><a:majorFont>{font.format(quoteattr(look["head"]))}</a:majorFont>'
            f'<a:minorFont>{font.format(quoteattr(look["body"]))}</a:minorFont></a:fontScheme><a:fmtScheme name="Kuzgun"><a:fillStyleLst>{fill * 3}'
            f'</a:fillStyleLst><a:lnStyleLst>{line * 3}</a:lnStyleLst><a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}'
            f'</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


# ------------------------------------------------------------ PowerPoint
UNIT = 9144  # a hundredth of an inch: a slide is 1333 by 750
WIDE, HIGH = 1333, 750


class Slide:
    def __init__(self, ground: str = "bg1"):
        self.ground, self.shapes, self.pictures, self.notes, self.n = ground, [], [], "", 1

    def _id(self) -> int:
        self.n += 1
        return self.n

    @staticmethod
    def _at(x_, y, w, h) -> str:
        return f'<a:xfrm><a:off x="{round(x_ * UNIT)}" y="{round(y * UNIT)}"/><a:ext cx="{round(w * UNIT)}" cy="{round(h * UNIT)}"/></a:xfrm>'

    def text(self, box, paragraphs, size: float, colour: str = "tx1", *, bold=False, head=False, align="l", anchor="t", holder="", spacing=0.0,
             bullet="", lines=1.0) -> None:
        """`paragraphs`: each a string, or a list of (text, changes) runs. `holder`: title or body, as PowerPoint's outline knows them."""
        n, out = self._id(), []
        for i, p in enumerate(paragraphs):
            runs = [(p, {})] if isinstance(p, str) else p
            mark = (f'<a:buClr><a:schemeClr val="accent1"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="{bullet}"/>' if bullet else "<a:buNone/>")
            hang = f' marL="{34 * UNIT}" indent="-{34 * UNIT}"' if bullet else ' marL="0" indent="0"'
            gap = f'<a:spcBef><a:spcPts val="{round(spacing * 100) if i else 0}"/></a:spcBef>'
            out.append(f'<a:p><a:pPr algn="{align}"{hang}><a:lnSpc><a:spcPct val="{round(lines * 100000)}"/></a:lnSpc>{gap}{mark}</a:pPr>' + "".join(
                f'<a:r><a:rPr lang="tr-TR" sz="{round(k.get("size", size) * 100)}" b="{int(k.get("bold", bold))}" dirty="0"><a:solidFill>'
                f'<a:schemeClr val="{k.get("colour", colour)}"/></a:solidFill><a:latin typeface="+{"mj" if k.get("head", head) else "mn"}-lt"/></a:rPr>'
                f"<a:t>{x(t)}</a:t></a:r>" for t, k in runs) + "</a:p>")
        ph = {"title": '<p:ph type="title"/>', "body": '<p:ph type="body" idx="1"/>'}.get(holder, "")
        self.shapes.append(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{holder or "Yazı"} {n}"/><p:cNvSpPr{"" if ph else " txBox=" + chr(34) + "1" + chr(34)}/>'
                           f'<p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr>{self._at(*box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
                           f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr><a:lstStyle/>'
                           f'{"".join(out) or "<a:p/>"}</p:txBody></p:sp>')

    def block(self, box, colour: str, shape: str = "rect") -> None:
        n = self._id()
        self.shapes.append(f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="Şekil {n}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>{self._at(*box)}'
                           f'<a:prstGeom prst="{shape}"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr>'
                           '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="tr-TR"/></a:p></p:txBody></p:sp>')

    def picture(self, box, png: bytes, says: str) -> None:
        n = self._id()
        self.pictures.append(png)
        self.shapes.append(f'<p:pic><p:nvPicPr><p:cNvPr id="{n}" name="Resim {n}" descr={quoted(says)}/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr>'
                           f'<p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="PIC{len(self.pictures)}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                           f'<p:spPr>{self._at(*box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')

    def table(self, box, rows, size: float) -> None:
        n, (left, top, wide, high) = self._id(), box
        cols, tall = max(map(len, rows)), high / len(rows)

        def cell(text, first, odd):
            fill = "tx2" if first else "bg2" if odd else "bg1"
            return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="tr-TR" sz="{round(size * 100)}" b="{int(first)}" dirty="0"><a:solidFill>'
                    f'<a:schemeClr val="{"bg1" if first else "tx1"}"/></a:solidFill></a:rPr><a:t>{x(text)}</a:t></a:r></a:p></a:txBody>'
                    f'<a:tcPr anchor="ctr" marL="{14 * UNIT}" marR="{10 * UNIT}">{"".join(f"<a:ln{e} w={chr(34)}0{chr(34)}><a:noFill/></a:ln{e}>" for e in "LRTB")}<a:solidFill><a:schemeClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>')
        body = "".join(f'<a:tr h="{round(tall * UNIT)}">' + "".join(cell(r[c] if c < len(r) else "", not i, i % 2) for c in range(cols)) + "</a:tr>"
                       for i, r in enumerate(rows))
        self.shapes.append(f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{n}" name="Tablo {n}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/>'
                           f'</p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="{round(left * UNIT)}" y="{round(top * UNIT)}"/>'
                           f'<a:ext cx="{round(wide * UNIT)}" cy="{round(high * UNIT)}"/></p:xfrm><a:graphic><a:graphicData uri="{A[:-5]}/table"><a:tbl>'
                           f'<a:tblPr firstRow="1"/><a:tblGrid>{"".join(f"<a:gridCol w={chr(34)}{w}{chr(34)}/>" for w in shares(rows, round(wide * UNIT)))}</a:tblGrid>{body}'
                           '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')


TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
SPACE = f'xmlns:a="{A}" xmlns:r="{REL}" xmlns:p="{P}"'
MAP = ('<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
       'accent6="accent6" hlink="hlink" folHlink="folHlink"/>')


def _holder(kind: str, n: int, box, size: int) -> str:
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{kind}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{kind}"{"" if kind == "title" else " idx=" + chr(34) + "1" + chr(34)}/>'
            f'</p:nvPr></p:nvSpPr><p:spPr>{Slide._at(*box)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>'
            f'<a:p><a:r><a:rPr lang="tr-TR" sz="{size}"/><a:t>{"Başlık" if kind == "title" else "Metin"}</a:t></a:r></a:p></p:txBody></p:sp>')


def deck(slides: list[Slide], look: dict, title: str) -> bytes:
    p = Package()
    kind = KINDS + "presentationml."
    p.tie("", "officeDocument", "ppt/presentation.xml")
    _about(p, title)
    main = "ppt/presentation.xml"
    master = p.tie(main, "slideMaster", "slideMasters/slideMaster1.xml")
    p.tie(main, "theme", "theme/theme1.xml")
    p.add("ppt/theme/theme1.xml", theme(look), KINDS + "theme+xml")
    style = "".join(f'<a:lvl{i}pPr marL="0" indent="0"><a:buNone/><a:defRPr sz="{{}}"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+{{}}-lt"/>'
                    f"</a:defRPr></a:lvl{i}pPr>" for i in (1,))
    holders = _holder("title", 2, (80, 58, 1170, 90), 3200) + _holder("body", 3, (80, 190, 1170, 480), 2000)
    ground = '<p:bg><p:bgPr><a:solidFill><a:schemeClr val="{}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
    p.add("ppt/slideMasters/slideMaster1.xml", f'<p:sldMaster {SPACE}><p:cSld>{ground.format("bg1")}<p:spTree>{TREE}{holders}</p:spTree></p:cSld>{MAP}'
          f'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="{p.tie("ppt/slideMasters/slideMaster1.xml", "slideLayout", "../slideLayouts/slideLayout1.xml")}"/>'
          f'</p:sldLayoutIdLst><p:txStyles><p:titleStyle>{style.format(3200, "mj")}</p:titleStyle><p:bodyStyle>{style.format(2000, "mn")}</p:bodyStyle>'
          f'<p:otherStyle>{style.format(1800, "mn")}</p:otherStyle></p:txStyles></p:sldMaster>', kind + "slideMaster+xml")
    p.tie("ppt/slideMasters/slideMaster1.xml", "theme", "../theme/theme1.xml")
    p.add("ppt/slideLayouts/slideLayout1.xml", f'<p:sldLayout {SPACE} type="obj"><p:cSld name="Kuzgun"><p:spTree>{TREE}{holders}</p:spTree></p:cSld>'
          "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>", kind + "slideLayout+xml")
    p.tie("ppt/slideLayouts/slideLayout1.xml", "slideMaster", "../slideMasters/slideMaster1.xml")
    ids, pictures, noted = [], 0, any(s.notes for s in slides)
    if noted:
        notes = p.tie(main, "notesMaster", "notesMasters/notesMaster1.xml")
        p.add("ppt/theme/theme2.xml", theme(look), KINDS + "theme+xml")
        p.add("ppt/notesMasters/notesMaster1.xml", f'<p:notesMaster {SPACE}><p:cSld>{ground.format("bg1")}<p:spTree>{TREE}{_pages()}</p:spTree></p:cSld>{MAP}</p:notesMaster>',
              kind + "notesMaster+xml")
        p.tie("ppt/notesMasters/notesMaster1.xml", "theme", "../theme/theme2.xml")
    for i, s in enumerate(slides, 1):
        name, body = f"ppt/slides/slide{i}.xml", "".join(s.shapes)
        ids.append(f'<p:sldId id="{255 + i}" r:id="{p.tie(main, "slide", f"slides/slide{i}.xml")}"/>')
        p.tie(name, "slideLayout", "../slideLayouts/slideLayout1.xml")
        for n, png in enumerate(s.pictures, 1):
            pictures += 1
            p.add(f"ppt/media/image{pictures}.png", png)
            body = body.replace(f'"PIC{n}"', f'"{p.tie(name, "image", f"../media/image{pictures}.png")}"')
        p.add(name, f'<p:sld {SPACE}><p:cSld>{ground.format(s.ground)}<p:spTree>{TREE}{body}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
              '<p:transition spd="med"><p:fade/></p:transition></p:sld>', kind + "slide+xml")
        if s.notes:
            at = f"ppt/notesSlides/notesSlide{i}.xml"
            p.tie(name, "notesSlide", f"../notesSlides/notesSlide{i}.xml")
            p.tie(at, "notesMaster", "../notesMasters/notesMaster1.xml")
            p.tie(at, "slide", f"../slides/slide{i}.xml")
            p.add(at, f"<p:notes {SPACE}><p:cSld><p:spTree>{TREE}{_pages(s.notes)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>",
                  kind + "notesSlide+xml")
    p.add(main, f'<p:presentation {SPACE} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="{master}"/></p:sldMasterIdLst>'
          + (f'<p:notesMasterIdLst><p:notesMasterId r:id="{notes}"/></p:notesMasterIdLst>' if noted else "")
          + f'<p:sldIdLst>{"".join(ids)}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
          kind + "presentation.main+xml")
    return p.bytes()


def _pages(notes: str = "") -> str:
    """The little slide and the words under it, of a page of speaker's notes."""
    words = "".join(f'<a:p><a:r><a:rPr lang="tr-TR" sz="1200"/><a:t>{x(t)}</a:t></a:r></a:p>' for t in notes.split("\n")) if notes else "<a:p><a:endParaRPr lang=\"tr-TR\"/></a:p>"
    return ('<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slayt"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr>'
            '</p:nvSpPr><p:spPr><a:xfrm><a:off x="685800" y="1143000"/><a:ext cx="5486400" cy="3086100"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notlar"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr>'
            '<a:xfrm><a:off x="685800" y="4400550"/><a:ext cx="5486400" cy="3600450"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f"<p:txBody><a:bodyPr/><a:lstStyle/>{words}</p:txBody></p:sp>")


# ------------------------------------------------------------ Word
def _runs(text: str, more: str = "") -> str:
    """**bold** and *italic* as Word knows them."""
    out = []
    for piece in re.split(r"(\*\*[^*]+\*\*|(?<!\w)\*[^*\s][^*]*\*(?!\w))", text):
        if piece:
            how = "<w:b/>" if piece.startswith("**") and len(piece) > 4 else "<w:i/>" if piece.startswith("*") and piece.endswith("*") and len(piece) > 2 else ""
            words = piece.strip("*") if how else piece
            out.append(f'<w:r>{f"<w:rPr>{how}{more}</w:rPr>" if how or more else ""}<w:t xml:space="preserve">{x(words)}</w:t></w:r>')
    return "".join(out)


def shares(rows, whole: int) -> list[int]:
    """The widths of a table's columns by what is in them, together `whole`."""
    need = [min(max(max((len(r[c]) if c < len(r) else 0 for r in rows), default=0), 7), 38) for c in range(max(map(len, rows)))]
    return [whole * n // sum(need) for n in need]


def _style(name: str, says: str, para: str = "", run: str = "", base: str = "Normal", after: str = "Normal") -> str:
    return (f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{says}"/>' + (f'<w:basedOn w:val="{base}"/><w:next w:val="{after}"/>' if name != "Normal" else "")
            + f"<w:qFormat/><w:pPr>{para}</w:pPr><w:rPr>{run}</w:rPr></w:style>")


def paper(parts: list[tuple], look: dict, title: str, *, size: float = 11.5, spacing: float = 1.25, numbered: bool = True) -> bytes:
    """`parts`: (kind, content): cover (title, subtitle, lines), h1, h2, h3, p, right, centre, quote, bullets [..], numbers [..], table [[..]], break."""
    p = Package()
    kind, main = KINDS + "wordprocessingml.", "word/document.xml"
    p.tie("", "officeDocument", main)
    _about(p, title)
    p.tie(main, "styles", "styles.xml")
    p.tie(main, "numbering", "numbering.xml")
    p.tie(main, "theme", "theme/theme1.xml")
    p.add("word/theme/theme1.xml", theme({**look, "ground": "FFFFFF"}), KINDS + "theme+xml")
    accent, dark, ink = readable(look["accent"], "FFFFFF"), readable(look["dark"], "FFFFFF"), readable(look["ink"], "FFFFFF", 9)
    head = f'<w:rFonts w:ascii={quoteattr(look["head"])} w:hAnsi={quoteattr(look["head"])} w:cs={quoteattr(look["head"])}/>'
    gap = lambda before, after, more="": f'{more}<w:spacing w:before="{before}" w:after="{after}" w:line="{round(240 * (1.1 if more else spacing))}" w:lineRule="auto"/>'  # noqa: E731
    p.add("word/styles.xml", f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii={quoteattr(look["body"])} w:hAnsi={quoteattr(look["body"])} '
          f'w:cs={quoteattr(look["body"])}/><w:color w:val="{ink}"/><w:sz w:val="{round(size * 2)}"/><w:lang w:val="tr-TR"/></w:rPr></w:rPrDefault></w:docDefaults>'
          + _style("Normal", "Normal", gap(0, 140))
          + _style("Title", "Title", gap(0, 120, "<w:keepNext/>"), f'{head}<w:b/><w:color w:val="{dark}"/><w:sz w:val="56"/>')
          + _style("Subtitle", "Subtitle", gap(0, 240, "<w:keepNext/>"), f'<w:color w:val="{accent}"/><w:sz w:val="28"/>')
          + _style("Heading1", "heading 1", gap(360, 120, "<w:keepNext/>") + '<w:outlineLvl w:val="0"/>', f'{head}<w:b/><w:color w:val="{dark}"/><w:sz w:val="34"/>')
          + _style("Heading2", "heading 2", gap(280, 80, "<w:keepNext/>") + '<w:outlineLvl w:val="1"/>', f'{head}<w:b/><w:color w:val="{accent}"/><w:sz w:val="27"/>')
          + _style("Heading3", "heading 3", gap(200, 60, "<w:keepNext/>") + '<w:outlineLvl w:val="2"/>', f"{head}<w:b/><w:sz w:val=\"24\"/>")
          + _style("Quote", "Quote", f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="12" w:color="{accent}"/></w:pBdr>' + gap(160, 200) + '<w:ind w:left="480" w:right="480"/>', "<w:i/>")
          + "</w:styles>", kind + "styles+xml")
    numbers = [i for i, (k, _) in enumerate(parts) if k == "numbers"]
    levels = lambda form, text: f'<w:multiLevelType w:val="hybridMultilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{form}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="500" w:hanging="340"/></w:pPr><w:rPr><w:color w:val="{accent}"/></w:rPr></w:lvl>'  # noqa: E731,E501
    p.add("word/numbering.xml", f'<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="0">{levels("bullet", "•")}</w:abstractNum>'
          f'<w:abstractNum w:abstractNumId="1">{levels("decimal", "%1.")}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
          + "".join(f'<w:num w:numId="{n + 2}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>' for n in range(len(numbers)))
          + "</w:numbering>", kind + "numbering+xml")
    body = []

    def para(style, text, more="", run=""):
        look_ = (f'<w:pStyle w:val="{style}"/>' if style else "") + more
        body.append(f'<w:p>{f"<w:pPr>{look_}</w:pPr>" if look_ else ""}{_runs(text, run)}</w:p>')
    new_page = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    for i, (k, what) in enumerate(parts):
        if k == "cover":
            name, under, lines = what
            body.append('<w:p><w:pPr><w:spacing w:before="3400" w:after="0"/></w:pPr></w:p>')
            para("Title", name)
            under and para("Subtitle", under)
            body.append(f'<w:p><w:pPr><w:pBdr><w:top w:val="single" w:sz="24" w:space="1" w:color="{accent}"/></w:pBdr><w:spacing w:after="1200"/><w:ind w:right="6800"/></w:pPr></w:p>')
            for line in lines:
                para("", line, '<w:spacing w:after="60"/>')
            body.append(new_page)
        elif k in ("h1", "h2", "h3"):
            para("Heading" + k[1], what)
        elif k == "title":
            para("Title", what)
        elif k in ("right", "centre"):
            para("", what, f'<w:jc w:val="{"right" if k == "right" else "center"}"/>')
        elif k == "quote":
            para("Quote", what)
        elif k in ("bullets", "numbers"):
            n = 1 if k == "bullets" else numbers.index(i) + 2
            for line in what:
                para("", line, f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{n}"/></w:numPr><w:spacing w:after="60"/>')
        elif k == "table":
            cols, widths = max(map(len, what)), shares(what, 9070)
            edge = f'w:val="single" w:sz="4" w:space="0" w:color="{mix(dark, "FFFFFF", .7)}"'
            body.append(f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders><w:top {edge}/><w:bottom {edge}/><w:insideH {edge}/></w:tblBorders>'
                        f'<w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:left w:w="110" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tblCellMar></w:tblPr>'
                        f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{w}{chr(34)}/>" for w in widths)}</w:tblGrid>' + "".join(
                            f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if not r else ""}</w:trPr>' + "".join(
                                f'<w:tc><w:tcPr><w:tcW w:w="{widths[c]}" w:type="dxa"/>{f"<w:shd w:val={chr(34)}clear{chr(34)} w:color={chr(34)}auto{chr(34)} w:fill={chr(34)}{dark}{chr(34)}/>" if not r else ""}</w:tcPr>'
                                f'<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>{_runs((row[c] if c < len(row) else "") if r else "**" + (row[c] if c < len(row) else "").replace("*", "") + "**" if c < len(row) and row[c] else "", "<w:color w:val=" + chr(34) + readable("FFFFFF", dark) + chr(34) + "/>" if not r else "")}</w:p></w:tc>'
                                for c in range(cols)) + "</w:tr>" for r, row in enumerate(what)) + '</w:tbl><w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>')
        elif k == "break":
            body.append(new_page)
        else:
            para("", what)
    foot = ""
    if numbered:
        n = p.tie(main, "footer", "footer1.xml")
        p.add("word/footer1.xml", f'<w:ftr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
              '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>', kind + "footer+xml")
        foot = f'<w:footerReference w:type="default" r:id="{n}"/>'
    first = "<w:titlePg/>" if parts and parts[0][0] == "cover" else ""  # no number on the cover
    p.add(main, f'<w:document xmlns:w="{W}" xmlns:r="{REL}"><w:body>{"".join(body)}<w:sectPr>{foot}<w:pgSz w:w="11906" w:h="16838"/>'
          f'<w:pgMar w:top="1418" w:right="1418" w:bottom="1418" w:left="1418" w:header="709" w:footer="709" w:gutter="0"/>{first}</w:sectPr></w:body></w:document>',
          kind + "document.main+xml")
    return p.bytes()


# ------------------------------------------------------------ Excel
FORMATS = {"money": '#,##0.00\\ "₺"', "usd": '"$"#,##0.00', "eur": '#,##0.00\\ "€"', "number": "#,##0.##", "whole": "#,##0", "percent": "0.0%", "date": "dd\\.mm\\.yyyy", "text": "@"}


def letter(n: int) -> str:
    """The name of column n, from 0."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def book(sheets: list[dict], look: dict, title: str) -> bytes:
    """Each sheet: name, rows [(kind, cells)] with kind title, head, row or total, formats {column: name}, charts [(kind, title, names, values)]."""
    p = Package()
    kind, main = KINDS + "spreadsheetml.", "xl/workbook.xml"
    p.tie("", "officeDocument", main)
    _about(p, title)
    names, listed = list(FORMATS), []
    accent, dark = look["accent"], look["dark"]
    # fonts: plain, on the head, bold, title. fills: none, grey (Excel wants these two), head, total, every other row.
    cells = [(0, 0, 0, 0, "")]  # number format, font, fill, border, to which side

    def style(form, font, fill, border, side="") -> int:
        one = (164 + names.index(form) if form in FORMATS else 0, font, fill, border, side)
        if one not in cells:
            cells.append(one)
        return cells.index(one)
    charts = 0
    for n, sheet in enumerate(sheets, 1):
        at, rows = f"xl/worksheets/sheet{n}.xml", sheet["rows"]
        listed.append(f'<sheet name={quoted(sheet["name"])} sheetId="{n}" r:id="{p.tie(main, "worksheet", f"worksheets/sheet{n}.xml")}"/>')
        cols, out, wide = max((len(c) for k, c in rows if k != "title"), default=1), [], {}
        head = next((i for i, (k, _) in enumerate(rows, 1) if k == "head"), 0)
        numbers = {c for c in range(cols) if any(k == "row" and c < len(row) and (isinstance(row[c], (int, float)) or str(row[c]).startswith("=")) for k, row in rows)}
        for r, (k, row) in enumerate(rows, 1):
            line = []
            for c in range(1 if k == "title" else cols):
                v = row[c] if c < len(row) else None
                form = sheet["formats"].get(c, "")
                s = style("", 3, 0, 0) if k == "title" else style("", 1, 2, 0, "right" if c in numbers else "") if k == "head" else style(form, 2, 3, 1) if k == "total" else style(form, 0, 4 if (r - head) % 2 == 0 else 0, 1)
                where = f'r="{letter(c)}{r}" s="{s}"'
                if v is None or v == "":
                    line.append(f"<c {where}/>")
                elif isinstance(v, (int, float)):
                    line.append(f"<c {where}><v>{v!r}</v></c>")
                elif v.startswith("=") and k in ("row", "total") and len(v) > 1:
                    line.append(f"<c {where}><f>{x(v[1:])}</f></c>")
                else:
                    line.append(f'<c {where} t="inlineStr"><is><t xml:space="preserve">{x(v)}</t></is></c>')
                if k != "title":
                    long = 11 if form == "date" else 13 if isinstance(v, str) and v.startswith("=") else len(f"{v:,.2f}") + 3 if isinstance(v, (int, float)) and form in ("money", "usd", "eur") else len(str(v or ""))
                    wide[c] = min(max(wide.get(c, 9), long + 3), 55)
            tall = ' ht="30" customHeight="1"' if k == "title" else ' ht="22" customHeight="1"' if k == "head" else ""
            out.append(f'<row r="{r}"{tall}>{"".join(line)}</row>')
        last = max((i for i, (k, _) in enumerate(rows, 1) if k == "row"), default=0)
        freeze = (f'<pane ySplit="{head}" topLeftCell="A{head + 1}" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft"/>' if head else "")
        drawing = ""
        if sheet.get("charts"):
            drawing = f'<drawing r:id="{p.tie(at, "drawing", f"../drawings/drawing{n}.xml")}"/>'
            anchors = []
            for i, chart in enumerate(sheet["charts"]):
                charts += 1
                tie = p.tie(f"xl/drawings/drawing{n}.xml", "chart", f"../charts/chart{charts}.xml")
                p.add(f"xl/charts/chart{charts}.xml", _chart(sheet, *chart, look), KINDS + "drawingml.chart+xml")
                top = max(head - 1, 0) + i * 19
                anchors.append(f'<xdr:twoCellAnchor><xdr:from><xdr:col>{cols + 1}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{top}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
                               f'<xdr:to><xdr:col>{cols + 9}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{top + 18}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:graphicFrame macro="">'
                               f'<xdr:nvGraphicFramePr><xdr:cNvPr id="{i + 2}" name="Grafik {i + 1}"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr><xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
                               f'<a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" r:id="{tie}"/></a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>')
            p.add(f"xl/drawings/drawing{n}.xml", f'<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="{A}" xmlns:r="{REL}">{"".join(anchors)}</xdr:wsDr>',
                  KINDS + "drawing+xml")
        p.add(at, f'<worksheet xmlns="{S}" xmlns:r="{REL}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView showGridLines="0" workbookViewId="0"{" tabSelected=" + chr(34) + "1" + chr(34) if n == 1 else ""}>{freeze}</sheetView></sheetViews>'
              f'<cols>{"".join(f"<col min={chr(34)}{c + 1}{chr(34)} max={chr(34)}{c + 1}{chr(34)} width={chr(34)}{w}{chr(34)} customWidth={chr(34)}1{chr(34)}/>" for c, w in sorted(wide.items())) or "<col min=" + chr(34) + "1" + chr(34) + " max=" + chr(34) + "1" + chr(34) + " width=" + chr(34) + "20" + chr(34) + "/>"}</cols>'
              f'<sheetData>{"".join(out)}</sheetData>' + (f'<autoFilter ref="A{head}:{letter(cols - 1)}{last}"/>' if head and last > head else "")
              + '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/>'
              + drawing + "</worksheet>", kind + "worksheet+xml")
    p.tie(main, "styles", "styles.xml")
    p.tie(main, "theme", "theme/theme1.xml")
    p.add("xl/theme/theme1.xml", theme({**look, "ground": "FFFFFF", "ink": readable(look["ink"], "FFFFFF", 9)}), KINDS + "theme+xml")
    font = lambda size, colour, bold: f'<font>{"<b/>" if bold else ""}<sz val="{size}"/><color rgb="FF{colour}"/><name val={quoteattr(look["body"])}/></font>'  # noqa: E731
    fill = lambda colour: f'<fill><patternFill patternType="solid"><fgColor rgb="FF{colour}"/><bgColor indexed="64"/></patternFill></fill>'  # noqa: E731
    line = f'<bottom style="thin"><color rgb="FF{mix(dark, "FFFFFF", .8)}"/></bottom>'
    p.add("xl/styles.xml", f'<styleSheet xmlns="{S}"><numFmts count="{len(FORMATS)}">{"".join(f"<numFmt numFmtId={chr(34)}{164 + i}{chr(34)} formatCode={quoteattr(f)}/>" for i, f in enumerate(FORMATS.values()))}</numFmts>'
          f'<fonts count="4">{font(11, "222222", 0)}{font(11, readable("FFFFFF", dark), 1)}{font(11, "111111", 1)}{font(18, readable(dark, "FFFFFF"), 1)}</fonts>'
          f'<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>{fill(dark)}{fill(mix(accent, "FFFFFF", .75))}{fill(mix(dark, "FFFFFF", .95))}</fills>'
          f'<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/>{line}<diagonal/></border></borders>'
          f'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="{len(cells)}">' + "".join(
              f'<xf numFmtId="{f}" fontId="{a}" fillId="{b}" borderId="{c}" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"{" horizontal=" + quoted(d) if d else ""}/></xf>'
              for f, a, b, c, d in cells) + '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>', kind + "styles+xml")
    p.add(main, f'<workbook xmlns="{S}" xmlns:r="{REL}"><sheets>{"".join(listed)}</sheets><calcPr calcId="0" fullCalcOnLoad="1"/></workbook>', kind + "sheet.main+xml")
    return p.bytes()


def _cells_of(rows, cells: str) -> list:
    """What stands in the cells B3:B14."""
    (column, first), (_, last) = re.findall(r"([A-Z]+)(\d+)", cells)
    c = sum((ord(x_) - 64) * 26 ** i for i, x_ in enumerate(reversed(column))) - 1
    return [row[c] for _, row in rows[int(first) - 1:int(last)] if c < len(row)]


def _chart(there: dict, kind: str, title: str, names: str, values: list[tuple[str, str]], look: dict) -> str:
    """bar, line or pie of the cells `names` (A3:A14) and `values` [(cell of the name, cells)]."""
    sheet, shown = there["name"], [v for _, cells in values for v in _cells_of(there["rows"], cells)]
    if kind == "pie" and len(_cells_of(there["rows"], names)) > 7:
        kind = "bar"  # nobody can read so many slices
    # Bars begin at 0, else they lie about their lengths. Excel decides when some may go below it.
    zero = '<c:min val="0"/>' if kind == "bar" and not any("-" in str(v) for v in shown) else ""
    of = lambda cells: x("'" + sheet.replace("'", "''") + "'!" + re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", cells))  # noqa: E731
    colours = [look["accent"], look["dark"], mix(look["accent"], look["dark"], .5), mix(look["accent"], "FFFFFF", .45), mix(look["dark"], "FFFFFF", .45), "8C8C8C"]
    solid = lambda c: f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill>'  # noqa: E731
    series = []
    for i, (name, cells) in enumerate(values[:1] if kind == "pie" else values):
        paint = colours[i % len(colours)]
        looks = f'<c:spPr><a:ln w="31750">{solid(paint)}</a:ln></c:spPr><c:marker><c:symbol val="none"/></c:marker>' if kind == "line" else f"<c:spPr>{solid(paint)}</c:spPr>"
        if kind == "pie":
            a, b = (int(n) for n in re.findall(r"\d+", cells)[:2])
            looks = "".join(f'<c:dPt><c:idx val="{j}"/><c:bubble3D val="0"/><c:spPr>{solid(colours[j % len(colours)])}</c:spPr></c:dPt>' for j in range(min(b - a + 1, 40)))
            looks += ('<c:dLbls><c:dLblPos val="outEnd"/><c:showLegendKey val="0"/><c:showVal val="0"/><c:showCatName val="0"/><c:showSerName val="0"/><c:showPercent val="1"/><c:showBubbleSize val="0"/></c:dLbls>')
        elif kind == "bar":
            looks += '<c:invertIfNegative val="0"/>'
        series.append(f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx><c:strRef><c:f>{of(name)}</c:f></c:strRef></c:tx>{looks}<c:cat><c:strRef><c:f>{of(names)}</c:f></c:strRef></c:cat>'
                      f'<c:val><c:numRef><c:f>{of(cells)}</c:f></c:numRef></c:val>{"<c:smooth val=" + chr(34) + "0" + chr(34) + "/>" if kind == "line" else ""}</c:ser>')
    if kind == "pie":
        plot = f'<c:pieChart><c:varyColors val="1"/>{"".join(series)}<c:firstSliceAng val="0"/></c:pieChart>'
    else:
        body = ('<c:barDir val="col"/><c:grouping val="clustered"/><c:varyColors val="0"/>' if kind == "bar" else '<c:grouping val="standard"/><c:varyColors val="0"/>') + "".join(series)
        body += '<c:gapWidth val="70"/>' if kind == "bar" else '<c:marker val="1"/>'
        grid = f'<c:majorGridlines><c:spPr><a:ln w="6350">{solid("DDDDDD")}</a:ln></c:spPr></c:majorGridlines>'
        plot = (f'<c:{kind}Chart>{body}<c:axId val="111"/><c:axId val="222"/></c:{kind}Chart><c:catAx><c:axId val="111"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:delete val="0"/>'
                '<c:axPos val="b"/><c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="low"/><c:crossAx val="222"/></c:catAx>'
                f'<c:valAx><c:axId val="222"/><c:scaling><c:orientation val="minMax"/>{zero}</c:scaling><c:delete val="0"/><c:axPos val="l"/>{grid}<c:numFmt formatCode="#,##0" sourceLinked="0"/>'
                '<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/><c:crossAx val="111"/></c:valAx>')
    legend = '<c:legend><c:legendPos val="b"/><c:overlay val="0"/></c:legend>' if kind == "pie" or len(values) > 1 else ""
    return (f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}" xmlns:r="{REL}"><c:roundedCorners val="0"/><c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:p><a:pPr><a:defRPr sz="1400" b="1"/></a:pPr><a:r>'
            f'<a:rPr lang="tr-TR" sz="1400" b="1"/><a:t>{x(title)}</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title><c:autoTitleDeleted val="0"/><c:plotArea><c:layout/>{plot}</c:plotArea>'
            f'{legend}<c:plotVisOnly val="1"/></c:chart></c:chartSpace>')
