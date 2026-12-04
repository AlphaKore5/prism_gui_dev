"""STEP measured drawing sheet: real sheets from real (generated) STEP files,
checked for the things the owner saw go wrong on test1.step -- missing-glyph
boxes, a hole table wider than its frame, hole tags sitting on the outline
or on each other, and text running into text. The sheet is laid out onto
the real _Canvas and its recorded draw ops are inspected, then also
rasterised to a PNG so the whole path runs."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "prism_terminal"))
from core import stepfile as SF  # noqa: E402

HAVE = SF.available()[0]


def _box(path, w, d, h, pts, dia, depth=None):
    import cadquery as cq
    wp = cq.Workplane("XY").box(w, d, h).faces(">Z").workplane()
    wp = wp.pushPoints(pts)
    wp = wp.hole(dia, depth) if depth else wp.hole(dia)
    cq.exporters.export(wp, path)


def _bracket(path):
    """A 2 mm bent bracket with two holes: the sheet-metal path."""
    import cadquery as cq
    prof = (cq.Workplane("XZ").polyline(
        [(0, 0), (60, 0), (60, 2), (2, 2), (2, 30), (0, 30)]).close()
        .extrude(40))
    prof = prof.faces(">Z").workplane().pushPoints([(1, 10), (1, 30)]).hole(5)
    prof = prof.faces("<Z").workplane().pushPoints([(30, 20), (45, 20)]).hole(4)
    cq.exporters.export(prof, path)


def _grid(n, cols, dx, dy, x0, y0):
    return [(x0 + (i % cols) * dx, y0 + (i // cols) * dy) for i in range(n)]


def _ops(report):
    sh = SF._Canvas()
    SF._lay_out_sheet(sh, report)
    return sh


def _text_box(sh, op):
    _, x, y, s, size, anchor, bold, _fill, rotate = op
    w = sh.measure(s, size, "bold" if bold else "normal")
    if rotate:                                  # dim_v: centred on (x, y)
        return (x - size * 0.5, y - w / 2, x + size * 0.5, y + w / 2)
    x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
    return (x0, y - size * 0.8, x0 + w, y + size * 0.22)


def _hit(a, b, pad=0.0):
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0]
                or a[3] + pad <= b[1] or b[3] + pad <= a[1])


@unittest.skipUnless(HAVE, "cadquery not installed")
class TheSheetIsLegible(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.cases = {}
        specs = {
            "test1": (60, 40, 15, [(-20, -12), (20, -12), (-20, 12), (20, 12)], 4.2),
            "one": (50, 30, 10, [(0, 0)], 5),
            "twelve": (70, 40, 12, _grid(12, 4, 14.6, 10, -22, -10), 3),
            "thirty": (100, 50, 10, _grid(30, 10, 10, 14, -45, -14), 3),
            "tall": (20, 20, 90, [(-4, -4), (4, 4)], 3),
            "wide": (160, 20, 6, [(-60 + i * 30, 0) for i in range(5)], 4),
        }
        for name, (w, d, h, pts, dia) in specs.items():
            path = os.path.join(cls.dir, name + ".step")
            _box(path, w, d, h, pts, dia)
            cls.cases[name] = SF.analyse(path, mode="plastic")
        path = os.path.join(cls.dir, "bracket.step")
        _bracket(path)
        cls.cases["bracket"] = SF.analyse(path, mode="metal")

    def test_every_case_renders_a_real_png(self):
        for name, report in self.cases.items():
            drawn = SF.render_sheet(report, self.dir)
            self.assertGreater(os.path.getsize(drawn["png"]), 5000, name)

    def test_no_text_prints_as_a_missing_glyph_box(self):
        """With the bundled font, and again with NO font at all (Pillow's
        built-in one), every non-ASCII character left on the page is one the
        font really draws."""
        real = SF._step_font_path
        for label, path_fn in (("bundled", real), ("none", lambda b=False: "")):
            SF._step_font_path = path_fn
            try:
                for name, report in self.cases.items():
                    sh = _ops(report)
                    for op in sh._ops:
                        if op[0] != "text":
                            continue
                        font = sh._font(op[4], op[6])
                        for ch in op[3]:
                            self.assertTrue(
                                ch.isascii() or SF._glyph_ok(font, ch),
                                f"{label}/{name}: {ch!r} in {op[3]!r}")
                    texts = " ".join(o[3] for o in sh._ops if o[0] == "text")
                    self.assertIn("measured drawing sheet", texts)
            finally:
                SF._step_font_path = real

    def test_the_title_survives_a_font_with_no_dash(self):
        real = SF._step_font_path
        SF._step_font_path = lambda b=False: ""
        try:
            sh = SF._Canvas()
            self.assertNotIn("—", sh._safe("a — b × Ø ≈", 13, False))
        finally:
            SF._step_font_path = real

    def test_the_hole_table_fits_its_frame_and_lists_every_hole(self):
        for name, report in self.cases.items():
            sh = _ops(report)
            part = report["parts"][0]
            n = sum(h["count"] for h in part["holes"])
            rects = [o for o in sh._ops if o[0] == "rect"]
            frames = [r for r in rects if r[1] == 830 and r[4] > 40]
            if not n:
                continue
            self.assertTrue(frames, name)
            _, x, y, w, h, *_ = max(frames, key=lambda r: r[4])
            self.assertLessEqual(x + w, sh.W - sh.M + 0.01, name)
            inside = [o for o in sh._ops if o[0] == "text"
                      and x <= o[1] <= x + w and y <= o[2] <= y + h]
            for o in inside:
                b = _text_box(sh, o)
                self.assertGreaterEqual(b[0], x - 0.5, (name, o[3]))
                self.assertLessEqual(b[2], x + w + 0.5, (name, o[3]))
                self.assertLessEqual(b[3], y + h + 0.5, (name, o[3]))
            marks = [o[3] for o in inside if o[3].startswith("H")
                     and o[3][1:].isdigit()]
            self.assertEqual(sorted(marks, key=lambda t: int(t[1:])),
                             [f"H{i}" for i in range(1, n + 1)], name)
            heads = [o[3] for o in inside if o[2] < y + 22]
            for want in ("HOLE", "DIA", "DEPTH", "FACE", "X", "Y", "Z"):
                self.assertTrue(any(want in t for t in heads), (name, want))

    def test_no_text_overlaps_any_other_text(self):
        for name, report in self.cases.items():
            sh = _ops(report)
            texts = [o for o in sh._ops if o[0] == "text"]
            boxes = [(_text_box(sh, o), o[3]) for o in texts]
            for i, (a, ta) in enumerate(boxes):
                for b, tb in boxes[i + 1:]:
                    self.assertFalse(_hit(a, b, -0.5),
                                     f"{name}: {ta!r} overlaps {tb!r}")

    def test_hole_tags_sit_outside_the_outline_and_off_the_dimensions(self):
        """Up to 12 holes every tag is in the clear lane outside the part:
        none touches an outline/dimension line or another tag. (Thirty holes
        in one view run out of lane; there a tag may sit by its hole, which
        the text-overlap test still keeps clear of everything else.)"""
        for name in ("test1", "one", "tall", "wide", "twelve", "bracket"):
            sh = _ops(self.cases[name])
            tags = [o for o in sh._ops if o[0] == "text"
                    and o[6] and o[7] == "#1a5fb4" and o[3][0] == "H"
                    and o[3][1:].isdigit() and o[5] == "middle"]
            self.assertTrue(tags, name)
            ink = []
            for o in sh._ops:
                if o[0] == "polyline" and o[2] == "#111":
                    ink += list(zip(o[1], o[1][1:]))
                elif o[0] == "line" and o[6] == "#111":
                    ink.append(((o[1], o[2]), (o[3], o[4])))
            for t in tags:
                box = _text_box(sh, t)
                for p, q in ink:
                    self.assertFalse(
                        SF._seg_hits_box(p, q, box),
                        f"{name}: tag {t[3]} touches a drawn line {p}-{q}")

    def test_all_thirty_holes_are_still_numbered(self):
        sh = _ops(self.cases["thirty"])
        tags = {o[3] for o in sh._ops if o[0] == "text" and o[7] == "#1a5fb4"
                and o[5] == "middle"}
        self.assertEqual(tags, {f"H{i}" for i in range(1, 31)})

    def test_a_translator_banner_is_not_a_part_name(self):
        for banner in ("Open CASCADE STEP translator 7.9 1", "", "None"):
            self.assertEqual(SF._part_title({"name": banner}, "test1.step"),
                             "test1")
        self.assertEqual(SF._part_title({"name": "Base plate"}, "a.step"),
                         "Base plate")
        title = " ".join(o[3] for o in _ops(self.cases["test1"])._ops
                         if o[0] == "text")
        self.assertNotIn("CASCADE", title.upper())

    def test_a_long_weight_line_does_not_reach_the_next_column(self):
        sh = _ops(self.cases["test1"])
        for o in sh._ops:
            if o[0] == "text" and o[1] < 400 and 110 < o[2] < 700:
                self.assertLess(_text_box(sh, o)[2], 400, o[3])

    def test_blind_hole_reads_its_depth_and_through_reads_thru(self):
        path = os.path.join(self.dir, "blind.step")
        _box(path, 40, 30, 12, [(0, 0)], 4, depth=5)
        report = SF.analyse(path, mode="plastic")
        sh = _ops(report)
        texts = [o[3] for o in sh._ops if o[0] == "text"]
        self.assertIn("5.00 deep", texts)
        self.assertNotIn("Through", texts)
        self.assertIn("Through", [o[3] for o in _ops(self.cases["test1"])._ops
                                  if o[0] == "text"])

    def test_positions_start_at_the_red_corner_and_faces_are_named(self):
        """The owner, 4 Dec 2026: the hole table must say which face, where
        X/Y/Z start, depth in words and which holes are the same. test1 is
        a 60 x 40 x 15 box centred on 0,0,0 with four through holes at
        (+-20, +-12): measured from its corner they are 10/50 and 8/32."""
        sh = _ops(self.cases["test1"])
        texts = [o[3] for o in sh._ops if o[0] == "text"]
        for v in ("10.00", "50.00", "8.00", "32.00"):
            self.assertIn(v, texts)
        self.assertNotIn("-20.00", texts)
        self.assertIn("Bottom/Top", texts)
        reds = [o for o in sh._ops if o[0] == "circle" and o[5] == SF._ORIGIN_RED]
        self.assertEqual(len(reds), 3)                 # one corner mark per view
        self.assertIn("SAME HOLES", texts)
        self.assertIn("H1, H2, H3, H4", texts)          # four alike, one row
        self.assertIn("4", texts)

    def test_a_blind_hole_names_the_face_it_opens_on(self):
        path = os.path.join(self.dir, "blind_top.step")
        _box(path, 40, 30, 12, [(0, 0)], 4, depth=5)      # drilled from +Z
        texts = [o[3] for o in _ops(SF.analyse(path, mode="plastic"))._ops
                 if o[0] == "text"]
        self.assertIn("Top", texts)
        self.assertNotIn("Bottom", texts)


if __name__ == "__main__":
    unittest.main()
