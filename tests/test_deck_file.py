"""Slide decks: the model returns JSON (core/deck.py), Prism builds the .pptx.

Real code, no mocks of the writer: the strict validator, python-pptx building real
files that are then re-opened, shape extents measured against the slide, the tool
loop with a repair turn, a real automation.run() against the fake server over HTTP
(FakeAi, no browser), and what the packaged app is told to bundle.

Run on its own in a fresh HOME:
  HOME=$(mktemp -d) QT_QPA_PLATFORM=offscreen python -m pytest tests/test_deck_file.py
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import pkgutil
import socket
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                       # noqa: E402

import core_bridge as CB                                            # noqa: E402,F401
from core import deck as D                                          # noqa: E402
from core import filespec as F                                      # noqa: E402
from test_ai_via_server import FakeAi, ai                           # noqa: E402,F401
from test_chrome_removed import no_chrome, _run                     # noqa: E402,F401
from test_structured_files import Scripted, call                    # noqa: E402

pptx = pytest.importorskip("pptx")
from pptx.util import Emu                                           # noqa: E402

HINDI = "सौर ऊर्जा से बिजली की बचत"
GUJARATI = "સૌર ઊર્જાથી વીજળીની બચત"

GOOD = {"files": [{"name": "Q3 results", "type": "pptx", "footer": "Acme Ltd", "slides": [
    {"layout": "title", "title": "Q3 results", "subtitle": "Finance review",
     "notes": "Welcome.\nThank everyone."},
    {"layout": "bullets", "title": "Highlights",
     "bullets": ["Revenue up 12%", "- Two new plants", "• " + HINDI, GUJARATI],
     "notes": "Mention the plants."},
    {"layout": "two_column", "title": "Plan vs actual",
     "left": {"heading": "Plan", "bullets": ["Open Pune", "Hire 20"]},
     "right": {"heading": "Actual", "bullets": ["Opened in August", "Hired 14"]}},
    {"layout": "table", "title": "Orders", "columns": ["Customer", "Orders"],
     "rows": [["Acme", "12"], ["Globex", "7"]]},
    {"layout": "chart", "title": "Revenue", "chart": {
        "kind": "bar", "categories": ["Q1", "Q2"],
        "series": [{"name": "2026", "values": [10, 12.5]}]}},
    {"layout": "chart", "title": "Share", "chart": {
        "kind": "pie", "categories": ["N", "S"], "series": [{"name": "s", "values": [60, 40]}]}},
    {"layout": "image", "title": "Plant", "caption": "Photo of the Pune plant",
     "bullets": ["120 workers"]},
]}]}


def deck(**over):
    s = copy.deepcopy(GOOD)
    s["files"][0].update(over)
    return s


def slide_(i, **over):
    s = copy.deepcopy(GOOD)
    s["files"][0]["slides"][i].update(over)
    return s


@pytest.fixture
def out(tmp_path):
    return str(tmp_path / "out")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Building a deck must never reach beyond this computer (the fake server
    on 127.0.0.1 is the only thing the end-to-end tests talk to)."""
    real = socket.socket.connect

    def guarded(self, address, *a, **k):
        if not (isinstance(address, tuple) and address[0] in ("127.0.0.1", "localhost")):
            raise AssertionError(f"the deck writer reached {address!r}")
        return real(self, address, *a, **k)
    monkeypatch.setattr(socket.socket, "connect", guarded)


def titles(prs):
    return [s.shapes.title.text_frame.text if s.shapes.title is not None else None
            for s in prs.slides]


# ── validation ───────────────────────────────────────────────────────────────

def test_a_good_deck_validates_and_is_cleaned():
    entry = F.validate(GOOD)["files"][0]
    assert entry["type"] == "pptx" and len(entry["slides"]) == 7
    # bullet marks the model typed are removed: the slide draws its own
    assert entry["slides"][1]["bullets"] == ["Revenue up 12%", "Two new plants", HINDI, GUJARATI]


@pytest.mark.parametrize("mutate,words", [
    (lambda s: s["files"][0].update(slides=[]), "non-empty list"),
    (lambda s: s["files"][0].update(slides="x"), "non-empty list"),
    (lambda s: s["files"][0].pop("slides"), "non-empty list"),
    (lambda s: s["files"][0]["slides"].append({"layout": "poster", "title": "x"}), "layout must be one of"),
    (lambda s: s["files"][0]["slides"][1].update(title=""), "title must be a non-empty"),
    (lambda s: s["files"][0]["slides"][1].update(title="x" * 91), "limit is 90"),
    (lambda s: s["files"][0]["slides"][1].update(bullets=["a"] * 9), "at most 8"),
    (lambda s: s["files"][0]["slides"][1].update(bullets=["a" * 201]), "limit is 200"),
    (lambda s: s["files"][0]["slides"][1].update(bullets=[]), "non-empty list"),
    (lambda s: s["files"][0]["slides"][1].update(bullets=[{"a": 1}]), "must be a string"),
    (lambda s: s["files"][0]["slides"][1].update(bullets=[True]), "must be a string"),
    (lambda s: s["files"][0]["slides"][1].update(notes="n" * 2001), "limit is 2000"),
    (lambda s: s["files"][0]["slides"][2]["left"].update(bullets=["a"] * 7), "at most 6"),
    (lambda s: s["files"][0]["slides"][2].pop("right"), "right must be an object"),
    (lambda s: s["files"][0]["slides"][3].update(columns=["c"] * 7), "1 to 6"),
    (lambda s: s["files"][0]["slides"][3].update(rows=[["a", "b"]] * 11), "1 to 10"),
    (lambda s: s["files"][0]["slides"][3].update(rows=[["a", "b", "c"]]), "at most 2 cells"),
    (lambda s: s["files"][0]["slides"][3].update(rows=[["x" * 61, "b"]]), "limit is 60"),
    (lambda s: s["files"][0]["slides"][4]["chart"].update(kind="radar"), "kind must be one of"),
    (lambda s: s["files"][0]["slides"][4]["chart"]["series"][0].update(values=[1]), "2 JSON numbers"),
    (lambda s: s["files"][0]["slides"][4]["chart"]["series"][0].update(values=["1", "2"]), "JSON numbers"),
    (lambda s: s["files"][0]["slides"][4]["chart"]["series"][0].update(values=[1, float("nan")]), "JSON numbers"),
    (lambda s: s["files"][0]["slides"][4]["chart"]["series"][0].update(values=[True, 2]), "JSON numbers"),
    (lambda s: s["files"][0]["slides"][4]["chart"].update(categories=[]), "1 to 12"),
    (lambda s: s["files"][0]["slides"][5]["chart"]["series"].append(
        {"name": "t", "values": [1, 2]}), "exactly one series"),
    (lambda s: s["files"][0]["slides"][5]["chart"]["series"][0].update(values=[-1, 2]), "negative"),
    (lambda s: s["files"][0]["slides"][6].update(caption=""), "caption must be"),
    (lambda s: s["files"][0]["slides"][6].update(bullets=["a"] * 6), "at most 5"),
    (lambda s: s["files"][0].update(footer="f" * 81), "limit is 80"),
])
def test_bad_decks_are_rejected_with_the_reason(mutate, words):
    s = copy.deepcopy(GOOD)
    mutate(s)
    with pytest.raises(F.FileSpecError) as e:
        F.validate(s)
    assert words in str(e.value)


def test_too_many_slides_and_a_huge_spec_are_rejected():
    s = deck(slides=[{"layout": "bullets", "title": "t", "bullets": ["b"]}] * (D.MAX_SLIDES + 1))
    with pytest.raises(F.FileSpecError, match="limit is 40"):
        F.validate(s)
    huge = deck(slides=[{"layout": "bullets", "title": "t", "bullets": ["b" * 200] * 8,
                         "notes": "n" * 2000}] * 40)
    huge["pad"] = "x" * F.MAX_SPEC_CHARS
    with pytest.raises(F.FileSpecError):
        F.validate(huge)


def test_every_problem_is_listed_so_one_repair_turn_fixes_them_all():
    s = copy.deepcopy(GOOD)
    s["files"][0]["slides"][1]["title"] = ""
    s["files"][0]["slides"][3]["columns"] = ["c"] * 7
    s["files"][0]["slides"].append({"layout": "poster", "title": "x"})
    with pytest.raises(F.FileSpecError) as e:
        F.validate(s)
    assert len(e.value.problems) >= 3
    assert all(p.startswith("files[0]: ") for p in e.value.problems)


def test_not_json_and_wrong_shapes():
    with pytest.raises(F.FileSpecError, match="not valid JSON"):
        F.parse_json("Sure! Here is a deck.")
    for bad in ([], "x", 5, {"files": []}, {"files": "x"}, {"files": [{"type": "pptx"}]}):
        with pytest.raises(F.FileSpecError):
            F.validate(bad)


def test_control_characters_are_removed_and_lines_are_joined():
    s = slide_(1, title="Hi\x00 there\x07\n\tfriend ", bullets=["a\x1bb\nc", "\ud800ok￾"],
               notes="line1\r\nline2\x0b!")
    e = F.validate(s)["files"][0]["slides"][1]
    assert e["title"] == "Hi there friend ".replace(" ", "") or e["title"].startswith("Hi there friend")
    assert e["bullets"] == ["ab c", "ok"]
    assert e["notes"] == "line1\nline2!"


def test_a_stored_spec_revalidates():
    # the spec written next to the file is read back by convert()/preview()
    assert F.validate(F.validate(GOOD), stored=True)["files"][0]["slides"][0]["layout"] == "title"


# ── building: real files, re-opened ──────────────────────────────────────────

def test_the_deck_opens_with_slides_titles_notes_and_16_9(out):
    rec = F.render(GOOD, out)[0]
    assert rec["name"] == "Q3 results.pptx" and os.path.isfile(rec["spec"])
    assert open(rec["path"], "rb").read(2) == b"PK"
    prs = pptx.Presentation(rec["path"])
    assert len(prs.slides) == 7
    assert abs(prs.slide_width / prs.slide_height - 16 / 9) < 0.01
    assert titles(prs) == ["Q3 results", "Highlights", "Plan vs actual", "Orders",
                           "Revenue", "Share", "Plant"]
    assert prs.slides[0].notes_slide.notes_text_frame.text == "Welcome.\nThank everyone."
    assert prs.slides[1].notes_slide.notes_text_frame.text == "Mention the plants."
    assert prs.core_properties.title == "Q3 results" and prs.core_properties.author == "Prism"


def test_unicode_survives(out):
    prs = pptx.Presentation(F.render(GOOD, out)[0]["path"])
    text = " ".join(sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame)
    assert HINDI in text and GUJARATI in text


def test_content_slides_carry_a_real_slide_number_and_the_footer(out):
    prs = pptx.Presentation(F.render(GOOD, out)[0]["path"])
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    for n, slide in enumerate(prs.slides, start=1):
        fields = slide._element.xpath('.//a:fld[@type="slidenum"]')
        footer = [sh for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text == "Acme Ltd"]
        if n == 1:
            assert not fields and not footer          # the cover has neither
        else:
            assert len(fields) == 1 and fields[0].xpath("a:t")[0].text == str(n)
            assert len(footer) == 1


def test_a_chart_is_a_native_chart_with_the_data(out):
    prs = pptx.Presentation(F.render(GOOD, out)[0]["path"])
    charts = [sh.chart for sh in prs.slides[4].shapes if sh.has_chart]
    assert len(charts) == 1
    assert list(charts[0].plots[0].categories) == ["Q1", "Q2"]
    assert list(charts[0].plots[0].series[0].values) == [10, 12.5]
    pie = [sh.chart for sh in prs.slides[5].shapes if sh.has_chart][0]
    assert pie.has_legend and list(pie.plots[0].series[0].values) == [60, 40]


def test_the_table_has_the_cells_and_the_image_slide_a_labelled_frame(out):
    prs = pptx.Presentation(F.render(GOOD, out)[0]["path"])
    tbl = [sh.table for sh in prs.slides[3].shapes if sh.has_table][0]
    assert [c.text for c in tbl.rows[0].cells] == ["Customer", "Orders"]
    assert [c.text for c in tbl.rows[2].cells] == ["Globex", "7"]
    frame = [sh for sh in prs.slides[6].shapes if sh.has_text_frame
             and sh.text_frame.text == "Photo of the Pune plant"]
    assert frame and not any(sh.shape_type == 13 for sh in prs.slides[6].shapes)   # no picture inside


def _runs(prs):
    for slide in prs.slides:
        for sh in slide.shapes:
            frames = []
            if sh.has_text_frame:
                frames.append(sh.text_frame)
            if getattr(sh, "has_table", False) and sh.has_table:
                frames += [c.text_frame for r in sh.table.rows for c in r.cells]
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        yield r


def test_every_run_names_a_font_a_size_and_a_colour(out):
    prs = pptx.Presentation(F.render(GOOD, out)[0]["path"])
    runs = list(_runs(prs))
    assert runs
    for r in runs:
        assert r.font.name == D.DEFAULT_THEME.font and r.font.size and r.font.color.rgb is not None
        assert r.font.size.pt >= 11


def extent_problems(prs):
    """Every shape must sit inside the slide; returns what does not."""
    bad = []
    for n, slide in enumerate(prs.slides, start=1):
        for sh in slide.shapes:
            if sh.left is None:
                continue
            if (sh.left < 0 or sh.top < 0 or sh.left + sh.width > prs.slide_width
                    or sh.top + sh.height > prs.slide_height):
                bad.append((n, sh.name, Emu(sh.left).inches, Emu(sh.top).inches,
                            Emu(sh.width).inches, Emu(sh.height).inches))
    return bad


def test_no_shape_is_outside_the_slide(out):
    assert extent_problems(pptx.Presentation(F.render(GOOD, out)[0]["path"])) == []


def test_a_full_deck_at_every_limit_stays_inside_the_slide(out):
    """The largest deck the validator allows, in English, Hindi and Gujarati."""
    def pack(text):
        return {"layout": "bullets", "title": text[:90], "bullets": [(text * 40)[:200]] * 8,
                "notes": "n" * 2000}
    slides = [pack("The quick brown fox jumps over the lazy dog. "),
              pack(HINDI + " "), pack(GUJARATI + " ")]
    slides += [{"layout": "two_column", "title": "T" * 90,
                "left": {"heading": "H" * 40, "bullets": [("word " * 40)[:140]] * 6},
                "right": {"heading": "H" * 40, "bullets": [(HINDI * 10)[:140]] * 6}},
               {"layout": "table", "title": "T" * 90, "columns": ["c" * 60] * 6,
                "rows": [["cell " * 3] * 6] * 6},
               {"layout": "image", "title": "T", "caption": "c" * 120, "bullets": ["b" * 200] * 5},
               {"layout": "chart", "title": "C", "chart": {
                   "kind": "line", "categories": [f"cat{i}" for i in range(12)],
                   "series": [{"name": f"s{j}", "values": list(range(12))} for j in range(4)]}}]
    slides *= 5
    s = deck(slides=[{"layout": "title", "title": "x" * 90, "subtitle": "y" * 140}] + slides)
    rec = F.render(s, out)[0]
    prs = pptx.Presentation(rec["path"])
    assert len(prs.slides) == 36 and extent_problems(prs) == []
    for slide in prs.slides:                        # text boxes: estimate says it fits
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip() and sh.height:
                sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs]
                if not sizes:
                    continue            # the slide-number field
                size = min(sizes)
                paras = [p.text for p in sh.text_frame.paragraphs]
                needed = sum(D._lines(t, size, Emu(sh.width).inches * 72 - 29) for t in paras)
                assert needed * size * 1.2 <= Emu(sh.height).inches * 72 * 1.05 + 8 * len(paras) + 20, \
                    (sh.name, size, needed)


def test_a_table_too_tall_for_one_slide_is_rejected_not_cut():
    big = slide_(3, columns=["c" * 60] * 6, rows=[["cell " * 12] * 6] * 10)
    with pytest.raises(F.FileSpecError, match="too tall"):
        F.validate(big)


def test_longer_text_gets_a_smaller_size_never_overflows(out):
    short = D.fit_size(["Revenue up"], 12, 4.9, (26, 24, 22, 20, 18, 16, 14, 12), indent_in=0.4, gap_pt=8)
    long = D.fit_size(["w" * 190] * 8, 12, 4.9, (26, 24, 22, 20, 18, 16, 14, 12), indent_in=0.4, gap_pt=8)
    assert short == 26 and 12 <= long < 20


def test_file_names_are_safe_and_nothing_is_overwritten(out):
    for _ in range(3):
        F.render(GOOD, out)
    assert sorted(n for n in os.listdir(out) if n.endswith(".pptx")) == [
        "Q3 results (2).pptx", "Q3 results (3).pptx", "Q3 results.pptx"]
    for name in ("../evil", "a/b", "CON", "x" * 81, ""):
        with pytest.raises(F.FileSpecError):
            F.validate(deck(name=name))
    assert [r["name"] for r in F.render(deck(name="Deck.pptx"), out)] == ["Deck.pptx"]


def test_a_deck_has_no_conversion_and_nothing_converts_to_one(out):
    rec = F.render(GOOD, out)[0]
    assert F.convertible_to(rec["path"]) == [] and F.preview(rec["path"]) == {}
    with pytest.raises(F.FileSpecError, match="cannot be converted"):
        F.convert(rec["path"], ".docx")
    xlsx = F.render({"files": [{"name": "t", "type": "xlsx", "sheets": [{
        "name": "S", "columns": [{"key": "a", "title": "A", "type": "text"}], "rows": [["x"]]}]}]},
        out)[0]["path"]
    assert ".pptx" not in F.convertible_to(xlsx)
    with pytest.raises(F.FileSpecError, match="not a format"):
        F.convert(xlsx, ".pptx")


def test_no_template_or_image_file_is_ever_read(out, monkeypatch):
    opened = []
    real = open

    def spy(file, *a, **k):
        opened.append(str(file))
        return real(file, *a, **k)
    monkeypatch.setattr("builtins.open", spy)
    F.render(GOOD, out)
    outside = [p for p in opened if not p.startswith(out) and "site-packages" not in p
               and not p.endswith((".py", ".pyc", ".so"))]
    assert outside == []


# ── the tool loop ────────────────────────────────────────────────────────────

def test_loop_repairs_a_rejected_deck_then_builds(out):
    bad = copy.deepcopy(GOOD)
    bad["files"][0]["slides"][1]["bullets"] = ["a"] * 12
    chat = Scripted(call(bad), call(GOOD, "Deck made."))
    r = F.run_file_tool(chat, "make a 7 slide deck on Q3", "", out_dir=out, ext=".pptx")
    assert r.ok and r.turns == 2 and r.message == "Deck made."
    assert "at most 8" in chat.calls[1][1] and "rejected" in chat.calls[1][1]
    assert "The person asked for a pptx file." in chat.calls[0][1]
    assert r.files[0]["name"] == "Q3 results.pptx"


def test_loop_that_keeps_failing_makes_no_file(out):
    chat = Scripted("not json")
    r = F.run_file_tool(chat, "make a deck", "", out_dir=out, ext=".pptx")
    assert not r.ok and "nothing was saved" in r.message
    assert not [n for n in os.listdir(out)] if os.path.isdir(out) else True


def test_the_prompt_teaches_the_deck_schema():
    assert '"pptx"' in F.SYSTEM_PROMPT and "two_column" in F.SYSTEM_PROMPT
    assert "at most 8 bullets" in F.SYSTEM_PROMPT


# ── through the real flow: automation.run against the fake server ────────────

def _answer(body):
    if body.get("json_mode"):
        return call(GOOD, "Here is your deck.")
    return "Slides on Q3: highlights, plan vs actual, orders."


@pytest.mark.parametrize("query", [
    "make me a 5-slide deck on Q3 results",
    "make a presentation about our Q3 results",
    "create a PowerPoint on Q3",
    "make me a PPT on Q3",
    "prepare slides on Q3 results",
    "5 स्लाइड की पीपीटी बनाओ Q3 पर",
    "Q3 par ppt banao",
])
def test_a_deck_request_makes_a_real_pptx_through_the_server(ai, no_chrome, query):
    ai.responder = _answer
    _r, events = _run([("content", "ChatGPT", ["Write the deck."])], query=query)
    done = [p for k, p in events if k == "stage_done"][0]
    assert done["files"] and done["files"][0]["name"].endswith(".pptx") and not done["missing"]
    saved = done["files"][0]["saved"]
    assert len(pptx.Presentation(saved).slides) == 7
    chats = ai.chats()
    tool = [c for c in chats if c["body"].get("json_mode")]
    assert len(tool) == 1 and tool[0]["body"]["feature"] == "file_tool"
    assert "pptx" in tool[0]["body"]["messages"][0]["content"]
    assert all(c["path"] == "/v1/ai/chat" for c in chats)


def test_a_deck_the_ai_cannot_make_says_so_and_saves_nothing(ai, no_chrome):
    ai.responder = lambda b: "{}" if b.get("json_mode") else "Some prose."
    _r, events = _run([("content", "ChatGPT", ["Write it."])], query="make me a 5-slide deck")
    done = [p for k, p in events if k == "stage_done"][0]
    assert not done["files"] and "nothing was saved" in done["missing"]


# ── bundled in the packaged app, in every flavour ────────────────────────────

def test_python_pptx_is_in_every_requirements_file_and_pin():
    gui = open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read().split()
    engine = open(os.path.join(ROOT, "prism_terminal", "requirements.txt"), encoding="utf-8").read().split()
    assert "python-pptx" in gui and "python-pptx" in engine
    for plat in ("linux-x64", "windows-x64"):
        pins = open(os.path.join(ROOT, "constraints", plat + ".txt"), encoding="utf-8").read()
        assert "\npython-pptx==" in pins and "\nxlsxwriter==" in pins, plat


def test_the_spec_bundles_pptx_for_every_flavour():
    import flavour
    from test_spec_flavours import _spec
    for flav in flavour.FLAVOURS:
        out = _spec(flav, missing=flavour.package_excludes(flav))
        assert out["status"] == "built", (flav, out["status"])
        assert "pptx" in out["hidden"] and "xlsxwriter" in out["hidden"], flav
        assert "pptx" in out["collected"] and "pptx" in out["submodules"], flav   # data files + submodules
        assert not {"pptx", "xlsxwriter", "lxml"} & set(out["excludes"]), flav
        assert flavour.bundles("pptx", flav) and flavour.bundles("xlsxwriter", flav)
    # a runner without python-pptx refuses to build instead of shipping a broken app
    out = _spec("complete", missing=["pptx"])
    assert out["status"].startswith("refused") and "pptx" in out["status"]


def test_every_module_the_spec_collects_imports_and_the_template_is_on_disk():
    """What collect_submodules("pptx") and collect_data_files("pptx") would take
    into the bundle must import, and the default template (a data file) exists."""
    names = [m.name for m in pkgutil.walk_packages(pptx.__path__, "pptx.")]
    assert len(names) > 30
    for name in names + ["xlsxwriter", "lxml.etree", "PIL.Image"]:
        importlib.import_module(name)
    templates = os.path.join(os.path.dirname(pptx.__file__), "templates")
    assert os.path.isfile(os.path.join(templates, "default.pptx"))


def test_the_packaged_self_test_builds_a_real_deck():
    src = open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
    assert '("pptx", "making slide decks")' in src and "CB.filespec.render(" in src and '"type": "pptx"' in src


def test_a_text_only_default_writer_still_gets_its_deck_made_on_the_server(ai, no_chrome):
    """A fresh config puts Jasper (a text-only site) on the content stage; on
    the server Prism builds the file, so that must not stop it."""
    ai.responder = _answer
    _r, events = _run([("content", "Jasper", ["Write the deck."])], query="make me a 5-slide deck on Q3")
    done = [p for k, p in events if k == "stage_done"][0]
    assert done["files"] and done["files"][0]["name"].endswith(".pptx") and not done["missing"]
