"""STEP, 7 Dec 2026 (customer meeting): the drawing also comes out as DXF,
each flat pattern as a 1:1 cut file, and the weight uses a material the
person picks (with its density) beside the K-factor.

Engine pieces only, no cadquery needed: a flat pattern is built by hand the
way core.stepfile.unfold returns one, and every DXF is read back with ezdxf.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "prism_terminal"))

from core import stepfile as SF  # noqa: E402

try:
    import ezdxf  # noqa: E402
except ImportError:                                       # pragma: no cover
    ezdxf = None


def _flat():
    """Two 50 x 20 panels a 90-degree bend apart, the gap between them the
    bend allowance unfold() leaves; a 4 mm hole in each; a 10 x 6 window in
    the first; and a 3 x 3 relief notch cut into one corner of the second,
    which joining the panels must not fill in."""
    k, t, r = 0.4133, 1.5, 1.0
    gap = round(1.5707963 * (r + k * t), 2)              # 2.54
    a = [(0, 0), (50, 0), (50, 20), (0, 20)]
    y0 = 20 + gap
    b = [(0, y0), (50, y0), (50, y0 + 17), (47, y0 + 17), (47, y0 + 20), (0, y0 + 20)]
    return {
        "flat_size_mm": (50.0, round(y0 + 20, 2)),
        "panels": [a, b],
        "cutouts": [[(20, 5), (30, 5), (30, 11), (20, 11)]],
        "holes": [{"dia_mm": 4.0, "x": 5.0, "y": 5.0},
                  {"dia_mm": 4.0, "x": 5.0, "y": y0 + 10}],
        "bend_lines": [{"x1": 0, "y1": 20, "x2": 50, "y2": 20,
                        "angle_deg": 90.0, "radius_mm": r}],
        "k_factor": k,
    }, t


class TheMaterialAPersonPicks(unittest.TestCase):
    def test_a_named_grade_brings_its_own_density(self):
        self.assertEqual(SF.material_for("metal", "SS 304"),
                         {"name": "SS 304", "density_g_cm3": 8.0})

    def test_a_typed_density_wins_and_keeps_the_name(self):
        self.assertEqual(SF.material_for("metal", "SS 304", 7.93)["density_g_cm3"], 7.93)
        self.assertEqual(SF.material_for("metal", "", 2.71),
                         {"name": "custom", "density_g_cm3": 2.71})

    def test_nothing_chosen_or_a_typo_is_no_choice(self):
        self.assertIsNone(SF.material_for("metal"))
        self.assertIsNone(SF.material_for("metal", "unobtainium"))
        self.assertIsNone(SF.material_for("metal", "", 785))     # 785 is a typo for 7.85
        self.assertIsNone(SF.material_for("metal", "", "abc"))

    def test_the_weight_uses_only_the_chosen_material(self):
        m = SF.material_for("metal", "aluminium")
        self.assertEqual(SF._weights(10.0, "metal", m), "aluminium 27.00 g (at 2.7 g/cm3)")

    def test_not_chosen_still_lists_the_usual_ones_as_before(self):
        self.assertEqual(SF._weights(10.0, "metal"),
                         "CRC steel 78.50 g · aluminium 27.00 g · SS 304 80.00 g")

    def test_the_sheet_names_the_chosen_material(self):
        self.assertEqual(SF._material_word({"material": SF.material_for("metal", "brass")}, "metal"),
                         "brass")
        self.assertEqual(SF._material_word({}, "metal"), "CRC")

    def test_every_grade_offered_has_a_plausible_density(self):
        for mode, rows in SF.MATERIALS.items():
            for name, dens in rows:
                self.assertIsNotNone(SF.material_for(mode, name), name)
                self.assertTrue(0.5 <= dens <= 25, name)


@unittest.skipIf(ezdxf is None, "ezdxf is not installed")
class TheFlatPatternCutFile(unittest.TestCase):
    def setUp(self):
        self.flat, self.t = _flat()
        self.dir = tempfile.mkdtemp(prefix="prism-test-dxf-")

    def test_the_panels_join_into_one_outline_the_flat_size_exactly(self):
        shape = SF._flat_outline(self.flat, self.t)
        self.assertEqual(shape.geom_type, "Polygon")
        minx, miny, maxx, maxy = shape.bounds
        self.assertEqual((round(minx, 2), round(miny, 2), round(maxx, 2), round(maxy, 2)),
                         (0.0, 0.0) + tuple(self.flat["flat_size_mm"]))

    def test_joining_does_not_fill_a_relief_notch(self):
        shape = SF._flat_outline(self.flat, self.t)
        fw, fh = self.flat["flat_size_mm"]
        self.assertAlmostEqual(shape.area, fw * fh - 3 * 3, places=1)

    def test_bend_reliefs_at_the_ends_of_a_bend_stay_open(self):
        """A 3 x 3 relief at each end of the bend on the second flange: the
        strip joining the panels spans only where both edges face each
        other, so each relief stays a notch right through the bend."""
        flat, t = dict(self.flat), self.t
        y0 = flat["panels"][1][0][1]
        flat["panels"] = [flat["panels"][0],
                          [(3, y0), (47, y0), (47, y0 + 3), (50, y0 + 3), (50, y0 + 20),
                           (0, y0 + 20), (0, y0 + 3), (3, y0 + 3)]]
        shape = SF._flat_outline(flat, t)
        gap = y0 - 20
        fw, fh = flat["flat_size_mm"]
        self.assertEqual(shape.geom_type, "Polygon")
        self.assertAlmostEqual(shape.area, fw * fh - 2 * 3 * 3 - 2 * 3 * gap, places=1)

    def test_the_file_is_1_to_1_mm_with_cut_and_bend_layers(self):
        part = {"name": "bracket", "thickness_mm": self.t, "flat": self.flat}
        path = SF.write_flat_dxf(part, os.path.join(self.dir, "bracket.dxf"))
        doc = ezdxf.readfile(path)
        self.assertEqual(doc.header["$INSUNITS"], 4)
        msp = doc.modelspace()
        outlines = [e for e in msp.query("LWPOLYLINE") if e.dxf.layer == "CUT"]
        self.assertEqual(len(outlines), 2)                # the outline and the window
        holes = [e for e in msp.query("CIRCLE") if e.dxf.layer == "CUT"]
        self.assertEqual(sorted(round(e.dxf.radius, 2) for e in holes), [2.0, 2.0])
        self.assertEqual(len(msp.query('LINE[layer=="BEND"]')), 1)
        xs = [p[0] for e in outlines for p in e.get_points()]
        self.assertEqual((min(xs), max(xs)), (0.0, 50.0))

    def test_the_file_name_matches_the_png_one(self):
        self.assertEqual(SF.flat_dxf_name("Assem1", "top", 1), "Assem1 - top - flat pattern.dxf")
        self.assertEqual(SF.names("Assem1")["dxf"], "Assem1 - drawing sheet.dxf")


@unittest.skipIf(ezdxf is None, "ezdxf is not installed")
class TheDrawingSheetAsDxf(unittest.TestCase):
    def test_every_kind_of_mark_on_the_page_reaches_the_dxf(self):
        sh = SF._DxfSheet()
        sh.text(100, 100, "HOLE Ø4", size=13)
        sh.text(200, 200, "23.69", size=13, anchor="middle", rotate=-90)
        sh.line(10, 10, 300, 10)
        sh.rect(20, 20, 100, 50)
        sh.polygon([(0, 0), (9, 3), (9, -3)], fill="#111", stroke="#111", sw=0)
        sh.circle(50, 50, 10)
        sh._ops.append(("polyline", [(0, 0), (10, 10), (20, 0)], "#8a8f94", 1.1, (3, 2)))
        path = sh.save_dxf(400, os.path.join(tempfile.mkdtemp(prefix="prism-test-dxf-"), "s.dxf"))
        msp = ezdxf.readfile(path).modelspace()
        texts = {e.dxf.text: e for e in msp.query("TEXT")}
        self.assertIn("23.69", texts)
        self.assertEqual(texts["23.69"].dxf.rotation, 90)   # reads upward, as on the PNG
        self.assertEqual(len(msp.query("HATCH")), 1)          # the filled arrowhead
        self.assertEqual(len(msp.query("CIRCLE")), 1)
        self.assertEqual(len(msp.query('LWPOLYLINE[layer=="HIDDEN"]')), 1)
        # y is flipped: a mark near the top of the page sits high in the DXF
        top_line = msp.query("LINE")[0]
        self.assertGreater(top_line.dxf.start.y, 60)


if __name__ == "__main__":
    unittest.main()
