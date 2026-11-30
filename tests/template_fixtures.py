"""Realistic customer templates, built with python-pptx / python-docx (no AI).

SECRET is sample text that sits ON the template's own slides and body. It must
never reach an AI request body (tests/test_templates.py)."""
from __future__ import annotations

import copy
import io
import os
import re
import zipfile

SECRET = "ZEBRA-CONFIDENTIAL-7731"
NAVY, TEAL, ORANGE = "0B2545", "13A89E", "EF8354"
HEAD_FONT, BODY_FONT = "Liberation Serif", "Liberation Sans"
FOOT = "Acme Ltd - Confidential"


def logo_png(path: str):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (240, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 239, 79), 12, fill=(19, 168, 158, 255))
    d.ellipse((14, 14, 66, 66), fill=(255, 255, 255, 255))
    d.rectangle((84, 28, 220, 52), fill=(11, 37, 69, 255))
    im.save(path)
    return path


def _set_theme(prs):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    part = prs.slide_master.part.part_related_by(RT.THEME)
    s = part.blob.decode("utf-8")
    s = re.sub(r'(<a:majorFont><a:latin typeface=")[^"]*', r"\g<1>" + HEAD_FONT, s)
    s = re.sub(r'(<a:minorFont><a:latin typeface=")[^"]*', r"\g<1>" + BODY_FONT, s)
    for tag, val in (("dk2", NAVY), ("accent1", TEAL), ("accent2", ORANGE)):
        s = re.sub(rf'(<a:{tag}>)<a:srgbClr val="[0-9A-Fa-f]{{6}}"\s*/>', rf'\g<1><a:srgbClr val="{val}"/>', s)
    part._blob = s.encode("utf-8")


def _drop_layouts(prs, keep):
    lst = prs.slide_master._element.find(
        "{http://schemas.openxmlformats.org/presentationml/2006/main}sldLayoutIdLst")
    for i, lay in reversed(list(enumerate(prs.slide_layouts))):
        if i not in keep:
            rid = lst[i].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            prs.slide_master.part.drop_rel(rid)
            lst.remove(lst[i])


def branded_pptx(path: str, tmp: str, slides: int = 3, potx: bool = False) -> str:
    """Dark title slide with logo, footer, 3 layouts (Title Slide, Title and
    Content, Title Only), Georgia-like heading font, teal accent, sample slides."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    from lxml import etree
    prs = Presentation()
    ratio = Inches(13.333) / prs.slide_width
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for holder in [prs.slide_master, *prs.slide_layouts]:
        for sh in holder.shapes:
            if sh._element.xpath("./p:spPr/a:xfrm") and sh.left is not None and sh.width is not None:
                sh.left, sh.width = int(sh.left * ratio), int(sh.width * ratio)
    _set_theme(prs)
    m = prs.slide_master
    # master: navy bold title, logo top right, footer text
    ts = m._element.find(".//{*}titleStyle/{*}lvl1pPr/{*}defRPr")
    for ch in list(ts):
        if ch.tag.endswith("solidFill"):
            ts.remove(ch)
    ts.set("b", "1")
    sf = etree.SubElement(ts, "{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill")
    etree.SubElement(sf, "{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr", val=NAVY)
    ts.insert(0, sf)
    logo = logo_png(os.path.join(tmp, "acme_logo.png"))
    from pptx.oxml.shapes.picture import CT_Picture
    _, rid = m.part.get_or_add_image_part(logo)
    m.shapes._spTree.append(CT_Picture.new_pic(99, "Acme logo", "logo", rid,
                                               Inches(11.4), Inches(0.25), Inches(1.65), Inches(0.55)))
    for holder in [m, *prs.slide_layouts]:
        for ph in holder.placeholders:
            if ph.placeholder_format.type is not None and ph.placeholder_format.type.name == "FOOTER":
                ph.text_frame.text = FOOT
    # layout 0: dark background, white title
    lay0 = prs.slide_layouts[0]
    cSld = lay0._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
    bg = etree.fromstring(
        '<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:bgPr><a:solidFill>'
        f'<a:srgbClr val="{NAVY}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
    cSld.insert(0, bg)
    for ph in lay0.placeholders:
        n = ph.placeholder_format.type.name
        if n in ("CENTER_TITLE", "SUBTITLE"):
            ph.text_frame.text = ph.text_frame.text   # keep prompt text
            for p in ph.text_frame.paragraphs:
                for r in p.runs:
                    r.font.color.rgb = RGBColor(255, 255, 255)
            A_ = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            lst = ph._element.txBody.find("{*}lstStyle")
            l1 = lst.find(A_ + "lvl1pPr")
            if l1 is None:
                l1 = etree.SubElement(lst, A_ + "lvl1pPr")
            if n == "SUBTITLE" and l1.find(A_ + "buNone") is None:
                l1.insert(0, etree.Element(A_ + "buNone"))
            for old in l1.findall(A_ + "defRPr"):
                l1.remove(old)
            d = etree.SubElement(l1, A_ + "defRPr")
            f = etree.SubElement(d, "{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill")
            etree.SubElement(f, "{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr", val="FFFFFF")
    lay0._element.set("showMasterSp", "1")
    _drop_layouts(prs, keep={0, 1, 5})
    for i in range(slides):
        lay = prs.slide_layouts[0 if i == 0 else 1]
        s = prs.slides.add_slide(lay)
        s.shapes.title.text = f"{SECRET} sample title {i}"
        if i:
            s.placeholders[1].text_frame.text = f"{SECRET} sample body text"
        else:
            s.placeholders[1].text_frame.text = f"{SECRET} sample subtitle"
    out = os.path.join(tmp, "x.pptx")
    prs.save(out)
    if potx:
        _retype(out, path, "presentationml.presentation.main+xml", "presentationml.template.main+xml")
    else:
        os.replace(out, path)
    return path


def _retype(src, dst, a, b):
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            d = zi.read(i.filename)
            if i.filename == "[Content_Types].xml":
                d = d.decode().replace(a, b).encode()
            zo.writestr(i.filename, d)
    if src != dst and os.path.exists(src):
        os.remove(src)


def plain_pptx(path: str) -> str:
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = SECRET + " plain"
    prs.save(path)
    return path


def letterhead_docx(path: str, tmp: str, dotx: bool = False) -> str:
    import docx
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    d = docx.Document()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.5)
    sec.top_margin, sec.bottom_margin = Cm(3.2), Cm(2.4)
    st = d.styles
    st["Normal"].font.name, st["Normal"].font.size = BODY_FONT, Pt(10.5)
    for name, size, col, font in (("Heading 1", 20, NAVY, HEAD_FONT), ("Heading 2", 14, TEAL, HEAD_FONT)):
        s = st[name]
        s.font.name, s.font.size, s.font.bold = font, Pt(size), True
        s.font.color.rgb = RGBColor.from_string(col)
        rpr = s.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf is not None and rf.get(qn(a)):
                del rf.attrib[qn(a)]
        if rf is not None:
            rf.set(qn("w:hAnsi"), font)
    ts = st.add_style("Acme Table", WD_STYLE_TYPE.TABLE)
    ts.base_style = st["Table Grid"]
    # header: logo + company name in a table
    t = sec.header.add_table(1, 2, Cm(16))
    t.cell(0, 0).paragraphs[0].add_run().add_picture(logo_png(os.path.join(tmp, "lh_logo.png")), height=Cm(1.3))
    r = t.cell(0, 1).paragraphs[0].add_run("ACME LTD\n12 Industrial Road, Pune 411001")
    r.font.size = Pt(9)
    sec.header.paragraphs[0].text = ""
    fp = sec.footer.paragraphs[0]
    fp.text = "Acme Ltd | GSTIN 27AAAAA0000A1Z5 | Page "
    for kind, txt in (("begin", None), (None, " PAGE "), ("end", None)):
        run = fp.add_run()
        if kind:
            e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), kind); run._r.append(e)
        else:
            e = OxmlElement("w:instrText"); e.set(qn("xml:space"), "preserve"); e.text = txt; run._r.append(e)
    d.add_paragraph(f"Dear Sir, {SECRET} sample letter body.")
    d.add_heading(f"{SECRET} heading", 1)
    d.save(path if not dotx else os.path.join(tmp, "y.docx"))
    if dotx:
        _retype(os.path.join(tmp, "y.docx"), path, "wordprocessingml.document.main+xml",
                "wordprocessingml.template.main+xml")
    return path


def corrupt_file(path: str, ext=".pptx"):
    with open(path, "wb") as f:
        f.write(b"PK\x03\x04 this is not really a zip" + os.urandom(200))
    return path


def zip_bomb(path: str):
    """A zip whose entry unpacks to ~600 MB from a few hundred KB."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("ppt/presentation.xml", "<p/>")
        z.writestr("ppt/big.bin", b"\0" * (600 * 1024 * 1024))
    return path
