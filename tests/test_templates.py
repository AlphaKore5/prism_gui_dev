"""Customer templates: read locally into a profile, kept in a library, used to
build the deck or document, and NEVER sent to the AI as a file or as text.

Real python-pptx / python-docx files (tests/template_fixtures.py), the real
engine, and real automation.run() against the fake AI server over HTTP.

Run on its own in a fresh HOME:
  HOME=$(mktemp -d) QT_QPA_PLATFORM=offscreen python -m pytest tests/test_templates.py
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                       # noqa: E402

import core_bridge as CB                                            # noqa: E402,F401
import template_fixtures as T                                       # noqa: E402
from core import deck as D                                          # noqa: E402
from core import files as FL                                        # noqa: E402
from core import filespec as F                                      # noqa: E402
from core import template_profile as P                              # noqa: E402
from core import templates as TPL                                   # noqa: E402
from test_ai_via_server import FakeAi, ai                           # noqa: E402,F401
from test_chrome_removed import no_chrome, _run                     # noqa: E402,F401
from test_deck_file import GOOD, extent_problems                    # noqa: E402
from test_structured_files import call                              # noqa: E402

pptx = pytest.importorskip("pptx")
docx = pytest.importorskip("docx")


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def package_text(path):
    """Every XML part of an Office file, as one string."""
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist()
                       if n.endswith((".xml", ".rels")))


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("tpl"))
    return {"dir": d,
            "deck": T.branded_pptx(os.path.join(d, "acme_template.pptx"), d),
            "potx": T.branded_pptx(os.path.join(d, "brand.potx"), d, potx=True),
            "plain": T.plain_pptx(os.path.join(d, "old deck.pptx")),
            "letter": T.letterhead_docx(os.path.join(d, "acme_letterhead.docx"), d),
            "dotx": T.letterhead_docx(os.path.join(d, "letter.dotx"), d, dotx=True)}


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    """The template library sits next to config.json: put both in tmp."""
    from core import config
    (tmp_path / "prism").mkdir()
    monkeypatch.setattr(config, "CONFIG_PATH", str(tmp_path / "prism" / "config.json"))
    yield str(tmp_path / "prism" / "templates")


# ── A. the profile ───────────────────────────────────────────────────────────

def test_pptx_profile_reads_layouts_theme_size_logo_and_footer(made):
    p = P.extract_profile(made["deck"])
    assert [l["name"] for l in p["layouts"]] == ["Title Slide", "Title and Content", "Title Only"]
    assert [l["fits"] for l in p["layouts"]] == ["title", "bullets", "title_only"]
    assert p["slide"] == {"width_in": 13.33, "height_in": 7.5}
    assert p["theme"]["colors"]["accent1"] == T.TEAL and p["theme"]["colors"]["dark2"] == T.NAVY
    assert p["theme"]["heading_font"] == T.HEAD_FONT and p["theme"]["body_font"] == T.BODY_FONT
    assert p["footer_text"] == T.FOOT and p["slide_numbers"] and p["logo"]
    assert p["layouts"][0]["background"] == "dark" and p["layouts"][1]["background"] == "light"
    roles = [x["role"] for x in p["layouts"][1]["placeholders"]]
    assert roles == ["title", "content"] and p["layouts"][1]["placeholders"][1]["w_in"] > 5
    assert p["sample_slides"] == {"count": 3, "layouts_used": ["Title Slide", "Title and Content"]}


def test_docx_profile_reads_styles_header_footer_logo_and_page(made):
    p = P.extract_profile(made["letter"])
    assert p["page"] == {"width_in": 8.27, "height_in": 11.69, "margins_in": [1.26, 0.98, 0.95, 0.98]}
    assert p["fonts"] == {"body": T.BODY_FONT, "heading": T.HEAD_FONT}
    assert p["styles"]["Heading 1"]["color"] == T.NAVY and p["styles"]["Heading 1"]["size_pt"] == 20
    assert "ACME LTD" in p["header_text"] and "GSTIN" in p["footer_text"]
    assert p["logo"] and p["page_numbers"] and "Acme Table" in p["table_styles"]


def test_no_profile_contains_the_template_sample_text(made):
    for k in ("deck", "potx", "plain", "letter", "dotx"):
        assert T.SECRET not in json.dumps(P.extract_profile(made[k])), k


def test_potx_and_dotx_are_accepted_and_the_originals_are_untouched(made):
    for k, kind in (("potx", "pptx"), ("dotx", "docx")):
        before = sha(made[k])
        assert P.extract_profile(made[k])["kind"] == kind
        assert sha(made[k]) == before


def _write(path, data):
    open(path, "wb").write(data)
    return path


@pytest.mark.parametrize("name,make,words", [
    ("broken.pptx", lambda p: T.corrupt_file(p), "damaged"),
    ("empty.docx", lambda p: _write(p, b""), "empty"),
    ("locked.pptx", lambda p: _write(p, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 100), "password"),
    ("bomb.pptx", lambda p: T.zip_bomb(p), "bomb"),
    ("macro.pptm", lambda p: _write(p, b"PK"), "macro"),
    ("notes.txt", lambda p: _write(p, b"hello"), "PowerPoint"),
])
def test_bad_files_are_refused_in_plain_words(tmp_path, name, make, words):
    p = str(tmp_path / name)
    make(p)
    with pytest.raises(P.TemplateError, match=words):
        P.extract_profile(p)


def test_a_wrong_kind_of_zip_and_an_oversize_file_are_refused(tmp_path, monkeypatch, made):
    z = str(tmp_path / "x.docx")
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("hello.txt", "hi")
    with pytest.raises(P.TemplateError, match="not an Office file"):
        P.extract_profile(z)
    monkeypatch.setattr(P, "MAX_FILE_BYTES", 1000)
    with pytest.raises(P.TemplateError, match="not accepted"):
        P.extract_profile(made["deck"])


def test_macros_are_not_carried_into_the_stored_copy(tmp_path, made):
    p = str(tmp_path / "m.pptx")
    with zipfile.ZipFile(made["deck"]) as zi, zipfile.ZipFile(p, "w") as zo:
        for i in zi.infolist():
            zo.writestr(i.filename, zi.read(i.filename))
        zo.writestr("ppt/vbaProject.bin", b"evil")
    data, _ = P.normalised_bytes(p)
    assert "ppt/vbaProject.bin" not in zipfile.ZipFile(io.BytesIO(data)).namelist()


# ── B. library and detection ─────────────────────────────────────────────────

def test_register_list_pick_default_remove(made, library):
    before = sha(made["deck"])
    a = TPL.register(made["deck"], "Acme deck")
    b = TPL.register(made["potx"], "Brand 2")
    TPL.register(made["letter"], "Acme letter")
    rows = {r["name"]: r for r in TPL.list_templates()}
    assert rows["Acme deck"]["default"] and not rows["Brand 2"]["default"]
    assert rows["Acme letter"]["default"] and rows["Acme deck"]["layouts"][0] == "Title Slide"
    assert os.path.isfile(os.path.join(library, a["id"] + ".profile.json"))
    assert sha(made["deck"]) == before
    assert TPL.choose(".pptx", "make a deck")[0]["name"] == "Acme deck"
    assert TPL.choose(".pptx", "make a deck with brand 2")[0]["name"] == "Brand 2"
    assert TPL.choose(".docx", "write a letter")[0]["name"] == "Acme letter"
    assert TPL.choose(".pptx", "make a deck without a template")[0] is None
    assert TPL.choose(".xlsx", "make a sheet")[0] is None
    assert TPL.set_default("Brand 2") and TPL.choose(".pptx", "deck")[0]["name"] == "Brand 2"
    assert TPL.remove(b["id"]) and TPL.choose(".pptx", "deck")[0]["name"] == "Acme deck"
    assert TPL.remove("nope") is False
    with pytest.raises(P.TemplateError, match="already have"):
        TPL.register(made["deck"], "acme DECK")


def test_a_tampered_stored_template_is_not_used(made, library):
    e = TPL.register(made["deck"], "Acme deck")
    with open(TPL.file_of(e), "ab") as f:
        f.write(b"x")
    chosen, notes = TPL.choose(".pptx", "deck")
    assert chosen is None and "changed on disk" in notes[0]


@pytest.mark.parametrize("query,files,roles", [
    ("make a 5 slide deck using my template", ["a.pptx"], ["template"]),
    ("make a deck in this format", ["a.pptx"], ["template"]),
    ("same style please, a presentation on Q3", ["a.pptx"], ["template"]),
    ("write a quotation on this letterhead", ["a.docx"], ["template"]),
    ("make it look like this deck", ["a.pptx"], ["reference"]),
    ("make a deck that looks like this", ["a.pdf"], ["reference"]),
    ("make a deck about cranes", ["brand.potx"], ["template"]),
    ("make a deck about cranes", ["acme_template.pptx"], ["template"]),
    ("summarise this deck", ["a.pptx"], ["material"]),
    ("make a deck from this report", ["report.docx"], ["material"]),
    ("translate this to Hindi in the same format", ["a.docx"], ["material"]),
    ("make a deck from the report using this template", ["report.docx", "corp.pptx"],
     ["material", "template"]),
    ("make a deck from these, using the template", ["notes.docx", "acme_template.docx"],
     ["material", "template"]),
    ("make a BOQ in our standard format as excel", ["boq format.docx"], ["material"]),
    ("make the BOQ as per our format", ["plan.pdf"], ["material"]),
    ("make a deck without any template from this", ["acme_template.pptx"], ["material"]),
])
def test_template_or_source_material(query, files, roles):
    assert TPL.classify_all(["/x/" + f for f in files], query) == roles


def test_a_template_is_never_pasted_or_uploaded(made):
    att = [FL.attach(made["letter"])]
    assert T.SECRET in att[0]["text"]           # what used to be sent
    TPL.mark_roles(att, "write a quotation on this letterhead")
    assert att[0]["role"] == "template" and not att[0]["text"]
    block = FL.context_block(att)
    assert T.SECRET not in block and "primary source material" not in block
    assert "NOT source material" in block
    assert FL.upload_paths(att) == []
    assert "NOT source material" in FL.routing_note(att)
    TPL.mark_roles(att, "make the second paragraph shorter")      # a follow-up
    assert att[0]["role"] == "template"


def test_material_files_keep_the_old_wording(made):
    att = [FL.attach(made["letter"])]
    TPL.mark_roles(att, "summarise this letter")
    assert "primary source material" in FL.context_block(att)
    assert T.SECRET in FL.context_block(att)


# ── C. the writers ───────────────────────────────────────────────────────────

def _design(path, name="Acme deck", kind=".pptx"):
    TPL.register(path, name)
    return TPL.choose(kind, name)[0]


def test_the_deck_is_built_on_the_template(made, tmp_path):
    design = _design(made["deck"])
    before = sha(made["deck"])
    rec = F.render(copy.deepcopy(GOOD), str(tmp_path), design=design)[0]
    assert rec["template"] == "Acme deck" and "failed" not in design
    prs = pptx.Presentation(rec["path"])
    assert [s.slide_layout.name for s in prs.slides] == [
        "Title Slide", "Title and Content", "Title and Content",
        "Title Only", "Title Only", "Title Only", "Title Only"]
    for s in prs.slides:
        lay = s.slide_layout
        # the logo comes with the master, which the slide's layout shows
        assert lay._element.get("showMasterSp") != "0"
        assert any(sh.shape_type == 13 for sh in lay.slide_master.shapes)
        assert s.shapes.title.text_frame.text
        # nothing sets its own font: the template's theme fonts apply
        assert "<a:latin" not in s._element.xml
    b = prs.slides[1]
    body = [p for p in b.placeholders if p.placeholder_format.idx == 1][0]
    assert [p.text for p in body.text_frame.paragraphs][:2] == ["Revenue up 12%", "Two new plants"]
    feet = {p.placeholder_format.type.name: p for p in b.placeholders}
    assert feet["FOOTER"].text_frame.text == "Acme Ltd" and 'type="slidenum"' in feet["SLIDE_NUMBER"]._element.xml
    assert not [p for p in prs.slides[0].placeholders if p.placeholder_format.type.name == "FOOTER"]
    assert any(sh.has_table for sh in prs.slides[3].shapes)
    assert any(sh.has_chart for sh in prs.slides[4].shapes)
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Mention the plants."
    assert 'schemeClr val="accent1"' in prs.slides[3]._element.xml
    text = package_text(rec["path"])
    assert T.SECRET not in text, "a sample slide's text travelled into the deck"
    assert len([n for n in zipfile.ZipFile(rec["path"]).namelist()
                if n.startswith("ppt/slides/slide")]) == 7
    assert sha(made["deck"]) == before
    assert not extent_problems(prs)


def test_the_template_footer_is_used_when_the_ai_gives_none(made, tmp_path):
    spec = copy.deepcopy(GOOD)
    spec["files"][0].pop("footer")
    rec = F.render(spec, str(tmp_path), design=_design(made["deck"]))[0]
    s = pptx.Presentation(rec["path"]).slides[1]
    assert T.FOOT in [p.text_frame.text for p in s.placeholders]


def test_the_ai_may_name_a_real_layout_and_a_wrong_name_is_ignored(made, tmp_path):
    spec = copy.deepcopy(GOOD)
    spec["files"][0]["slides"][1]["template_layout"] = "title only"
    spec["files"][0]["slides"][2]["template_layout"] = "No Such Layout"
    rec = F.render(spec, str(tmp_path), design=_design(made["deck"]))[0]
    prs = pptx.Presentation(rec["path"])
    assert prs.slides[1].slide_layout.name == "Title Only"
    assert prs.slides[2].slide_layout.name == "Title and Content"
    assert "Revenue up 12%" in " ".join(sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame)


def test_a_two_content_template_gets_two_columns_in_placeholders(tmp_path):
    p = str(tmp_path / "stock.pptx")
    pptx.Presentation().save(p)          # Office's 11 stock layouts, 4:3
    rec = F.render(copy.deepcopy(GOOD), str(tmp_path / "o"), design=_design(p, "Stock"))[0]
    prs = pptx.Presentation(rec["path"])
    two = prs.slides[2]
    assert two.slide_layout.name == "Two Content"
    texts = [ph.text_frame.text for ph in two.placeholders]
    assert any("Open Pune" in t for t in texts) and any("Hired 14" in t for t in texts)
    assert int(prs.slide_width / prs.slide_height * 100) == 133
    assert not extent_problems(prs)


def test_a_template_with_only_a_blank_layout_still_makes_every_slide(tmp_path):
    p = str(tmp_path / "blank.pptx")
    prs = pptx.Presentation()
    T._drop_layouts(prs, keep={6})
    prs.save(p)
    rec = F.render(copy.deepcopy(GOOD), str(tmp_path / "o"), design=_design(p, "Blank"))[0]
    out = pptx.Presentation(rec["path"])
    assert len(out.slides) == 7
    all_text = " ".join(sh.text_frame.text for s in out.slides for sh in s.shapes if sh.has_text_frame)
    assert "Q3 results" in all_text and "Open Pune" in all_text and "Photo of the Pune plant" in all_text


def test_long_text_is_shrunk_to_the_placeholder(made, tmp_path):
    spec = {"files": [{"name": "Long", "type": "pptx", "slides": [
        {"layout": "bullets", "title": "T" * 90, "bullets": ["word " * 39 for _ in range(8)]}]}]}
    rec = F.render(spec, str(tmp_path), design=_design(made["deck"]))[0]
    s = pptx.Presentation(rec["path"]).slides[0]
    body = [p for p in s.placeholders if p.placeholder_format.idx == 1][0]
    size = body.text_frame.paragraphs[0].runs[0].font.size
    assert size is not None and size.pt < 24
    fit = D.fit_size(["word " * 39] * 8, body.width / 914400 - 0.2, body.height / 914400 - 0.1,
                     (int(size.pt),), indent_in=0.4, gap_pt=6)
    assert fit == int(size.pt)


DOC = {"files": [{"name": "Quotation", "type": "docx", "blocks": [
    {"type": "heading", "level": 1, "text": "Quotation"},
    {"type": "paragraph", "text": "Dear Mr Shah,"},
    {"type": "heading", "level": 2, "text": "Items"},
    {"type": "table", "columns": ["Item", "Qty"], "rows": [["Tray", "10"]]},
    {"type": "bullets", "items": ["Two weeks"]},
    {"type": "numbered", "items": ["Send PO"]}]}]}


@pytest.mark.parametrize("key", ["letter", "dotx"])
def test_the_document_is_built_on_the_letterhead(made, tmp_path, key):
    design = _design(made[key], "Letter", ".docx")
    before = sha(made[key])
    rec = F.render(copy.deepcopy(DOC), str(tmp_path), design=design)[0]
    d = docx.Document(rec["path"])
    t = docx.Document(io.BytesIO(P.normalised_bytes(made[key])[0]))
    assert [p.style.name for p in d.paragraphs] == [
        "Heading 1", "Normal", "Heading 2", "List Bullet", "List Number"]
    assert d.tables[0].style.name == "Acme Table"
    assert d.styles["Heading 1"].font.name == T.HEAD_FONT
    s, ts = d.sections[0], t.sections[0]
    assert (s.page_width, s.left_margin, s.top_margin) == (ts.page_width, ts.left_margin, ts.top_margin)
    assert "ACME LTD" in s.header.tables[0].cell(0, 1).text and "GSTIN" in s.footer.paragraphs[0].text
    assert "<pic:pic" in s.header._element.xml and "PAGE" in s.footer._element.xml
    assert T.SECRET not in package_text(rec["path"])
    assert sha(made[key]) == before


def test_a_template_without_list_or_heading_styles_still_works(tmp_path):
    p = str(tmp_path / "bare.docx")
    d = docx.Document()
    for n in ("Heading 1", "Heading 2", "Title", "List Bullet", "List Number", "List Paragraph", "Table Grid"):
        d.styles[n].delete()
    d.save(p)
    rec = F.render(copy.deepcopy(DOC), str(tmp_path / "o"), design=_design(p, "Bare", ".docx"))[0]
    text = "\n".join(x.text for x in docx.Document(rec["path"]).paragraphs)
    assert "•  Two weeks" in text and "1. Send PO" in text and "Quotation" in text


def test_a_template_that_breaks_falls_back_to_the_plain_look_and_says_so(made, tmp_path):
    design = _design(made["deck"])
    design["path"] = T.corrupt_file(str(tmp_path / "gone.pptx"))
    rec = F.render(copy.deepcopy(GOOD), str(tmp_path / "o"), design=design)[0]
    assert "plain look" in design["failed"] and "template" not in rec
    assert len(pptx.Presentation(rec["path"]).slides) == 7


def test_the_prose_route_also_uses_the_letterhead(made, tmp_path):
    from core import contract
    design = _design(made["letter"], "Letter", ".docx")
    path, note = contract.document_from_text("# Offer\n- one\nThanks.", str(tmp_path), "offer",
                                             ".docx", design)
    d = docx.Document(path)
    assert "Letter" in note and "ACME LTD" in d.sections[0].header.tables[0].cell(0, 1).text
    assert [p.style.name for p in d.paragraphs] == ["Heading 1", "List Bullet", "Normal"]


# ── D. a style example (best effort) ─────────────────────────────────────────

def _example_pdf(path):
    from PySide6.QtCore import QMarginsF                      # noqa: F401
    from core import contract
    contract._write_pdf("# Example\n\nText", path)
    return path


def test_a_deck_example_gives_font_and_colours_on_the_theme_path(made, tmp_path):
    att = [FL.attach(made["deck"])]
    TPL.mark_roles(att, "make a presentation that looks like this")
    design, _ = TPL.choose(".pptx", "make a presentation that looks like this", att)
    assert design["mode"] == "reference" and design["profile"]["confidence"] == "best effort"
    assert design["path"] == ""
    theme = D.theme_from_profile(design["profile"])
    assert theme.accent == T.TEAL and theme.font == T.BODY_FONT
    rec = F.render(copy.deepcopy(GOOD), str(tmp_path), design=design)[0]
    xml = package_text(rec["path"])
    assert T.TEAL in xml and T.BODY_FONT in xml and T.SECRET not in xml
    assert "Acme logo" not in xml                   # a look, not the file


def test_a_pdf_example_gives_a_style_and_a_word_file_follows_it(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    page = w.add_blank_page(595, 842)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/ABCDEF+Georgia-Bold")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject(
        {NameObject("/F1"): w._add_object(font)})})
    s = DecodedStreamObject()
    s.set_data(b"0.8 0.1 0.1 rg 10 10 100 20 re f 0 0 0 rg BT /F1 12 Tf 20 800 Td (" + T.SECRET.encode() + b") Tj ET")
    page[NameObject("/Contents")] = w._add_object(s)
    p = str(tmp_path / "example.pdf")
    w.write(p)
    prof = P.reference_profile(p)
    assert prof["style"] == {"font": "Georgia", "accent": "CC1A1A", "accents": ["CC1A1A"], "ink": "000000"}
    assert T.SECRET not in json.dumps(prof)
    TPL.register(p, "Red example")
    design, _ = TPL.choose(".docx", "write a note like Red example")
    rec = F.render(copy.deepcopy(DOC), str(tmp_path / "o"), design=design)[0]
    st = docx.Document(rec["path"]).styles
    assert st["Normal"].font.name == "Georgia" and str(st["Heading 1"].font.color.rgb) == "CC1A1A"


# ── E. what leaves the computer, through the real flow ───────────────────────

def _answer(body):
    if body.get("json_mode"):
        wants_doc = "docx file" in json.dumps(body["messages"][-1])
        return call(DOC if wants_doc else GOOD, "Done.")
    return "Quotation text with a short table and the points to cover."


def _leaks(calls, path):
    """Anything of the template file inside any request body."""
    raw = open(path, "rb").read()
    blob = json.dumps([c["body"] for c in calls], ensure_ascii=False)
    found = []
    if T.SECRET in blob:
        found.append("sample text")
    b64 = base64.b64encode(raw).decode()
    if any(b64[i:i + 120] in blob for i in range(0, len(b64) - 120, 4000)):
        found.append("file bytes")
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            data = z.read(n)
            if len(data) > 200 and base64.b64encode(data).decode()[:160] in blob:
                found.append(n)
            if n.endswith(".xml") and data[200:360].decode("utf-8", "ignore") and \
                    json.dumps(data[200:360].decode("utf-8", "ignore"))[1:-1] in blob:
                found.append(n + " xml")
    return found


@pytest.mark.parametrize("attached", [True, False])
@pytest.mark.parametrize("key,query,ext", [
    ("deck", "make a 5 slide deck using my template", ".pptx"),
    ("letter", "write a quotation as a Word document using my template", ".docx"),
])
def test_end_to_end_the_template_is_used_and_never_sent(ai, no_chrome, made, key, query, ext, attached):
    ai.responder = _answer
    path, before = made[key], sha(made[key])
    if attached:
        kw = {"attachments": [FL.attach(path)]}
    else:
        TPL.register(path, "Acme " + key)
        kw = {}
        query = query.replace("using my template", "").strip()
    _r, events = _run([("content", "ChatGPT", ["Write it."])], query=query, use_templates=True, **kw)
    done = [p for k, p in events if k == "stage_done"][0]
    assert done["files"] and done["files"][0]["name"].endswith(ext) and not done["missing"], done
    assert "Using template: " in done["note"], done["note"]
    saved = done["files"][0]["saved"]
    if ext == ".pptx":
        prs = pptx.Presentation(saved)
        assert prs.slides[0].slide_layout.name == "Title Slide"
        assert any(sh.shape_type == 13 for sh in prs.slide_master.shapes)
    else:
        assert "ACME LTD" in docx.Document(saved).sections[0].header.tables[0].cell(0, 1).text
    assert T.SECRET not in package_text(saved) and sha(path) == before
    chats = ai.chats()
    assert chats and _leaks(ai.calls, path) == []
    tool = [c for c in chats if c["body"].get("json_mode")]
    assert len(tool) == 1
    system = tool[0]["body"]["messages"][0]["content"]
    assert "CUSTOMER TEMPLATE" in system and "TEMPLATE PROFILE" in system
    assert ("Title and Content" if ext == ".pptx" else "Heading 1") in system
    # the profile is all there is, and it is small
    assert len(system) - len(F.SYSTEM_PROMPT) < 9000


def test_an_attached_template_with_no_format_word_still_makes_the_file(ai, no_chrome, made):
    ai.responder = _answer
    _r, events = _run([("content", "ChatGPT", ["Write it."])], query="our Q3 story, use this template",
                      use_templates=True, attachments=[FL.attach(made["deck"])])
    done = [p for k, p in events if k == "stage_done"][0]
    assert done["files"][0]["name"].endswith(".pptx") and _leaks(ai.calls, made["deck"]) == []


def test_the_planner_never_sees_the_template_text(monkeypatch, made):
    from core import router
    sent = []

    def fake(key, model, prompt, *a, **k):
        sent.append(prompt)
        return '{"content": {"needed": true, "kind": "file", "questions": ["write"]}}'
    monkeypatch.setattr(router, "groq_chat", fake)
    router.route("write a quotation using my template", {"agents": {"content": "ChatGPT"}, "api_key": "k"},
                 [FL.attach(made["letter"])])
    assert sent and not any(T.SECRET in s for s in sent)
    assert any("not content" in s or "NOT source material" in s for s in sent)


def test_a_broken_attached_template_is_reported_and_a_plain_file_still_made(ai, no_chrome, tmp_path):
    ai.responder = _answer
    bad = T.corrupt_file(str(tmp_path / "bad.pptx"))
    _r, events = _run([("content", "ChatGPT", ["Write it."])], query="make a deck using this template",
                      use_templates=True, attachments=[FL.attach(bad)])
    done = [p for k, p in events if k == "stage_done"][0]
    assert done["files"] and "Using template" not in done["note"]


# ── add-on runs are untouched ────────────────────────────────────────────────

def test_an_add_on_run_reads_its_format_file_as_before(ai, no_chrome, made):
    """Without use_templates (every add-on): a "template" attachment is material,
    and the library is not applied."""
    ai.responder = _answer
    TPL.register(made["letter"], "Lib letter")
    att = [FL.attach(made["letter"])]
    _r, events = _run([("content", "ChatGPT", ["Write it."])],
                      query="write a quotation as a Word document using this template",
                      attachments=att)
    done = [p for k, p in events if k == "stage_done"][0]
    assert "role" not in att[0] and "Using template" not in done["note"]
    blob = json.dumps([c["body"] for c in ai.calls])
    assert T.SECRET in blob and "CUSTOMER TEMPLATE" not in blob


def test_only_the_main_window_turns_templates_on(monkeypatch):
    import workers
    from core import automation
    assert workers.AutomationWorker({}, {}, [], "q").use_templates is False
    seen = {}
    monkeypatch.setattr(automation, "run", lambda *a, **k: seen.update(k) or ({}, {}))
    w = workers.AutomationWorker({}, {}, [], "q", use_templates=True)
    w.run()
    assert seen["use_templates"] is True
    src = open(os.path.join(ROOT, "main_window.py"), encoding="utf-8").read()
    assert src.count("use_templates=True") == 2
