"""Inquiry: spring sizes that do not add up are said so (competitor gap G14, 23-Dec-2026).

Springs3d checks feasibility. A spring maker reads the same checks off the wire, OD and free length: OD − ID = 2 × wire, spring index 4–12, solid
height under the free length. Pinned: each warning's trigger and non-trigger, nothing said when a size is missing, and the quote window's sizes box showing
the warning without ever blocking. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from addons.inquiry import spec_packs as S  # noqa: E402
from addons.inquiry.spec_box import SpecBox  # noqa: E402

_app = QApplication.instance() or QApplication([])

GOOD = {"wire": "2", "od": "20", "free_length": "50", "total_coils": "10"}       # index 9, solid 20 mm


def say(**changes):
    return S.feasibility({**GOOD, **{k: v for k, v in changes.items() if v is not None}})


class ThePhysics(unittest.TestCase):
    def test_a_sound_spring_raises_nothing(self):
        self.assertEqual(say(), [])

    def test_index_below_four(self):
        found = say(od="7")                                    # mean 5 / wire 2 = 2.5
        self.assertEqual(len(found), 1)
        self.assertIn("Spring index 2.5", found[0])
        self.assertIn("below 4", found[0])

    def test_index_exactly_four_and_twelve_are_fine(self):
        self.assertEqual(say(od="10"), [])                     # mean 8 / 2 = 4
        self.assertEqual(say(od="26", free_length="500"), [])  # mean 24 / 2 = 12

    def test_index_above_twelve(self):
        found = say(od="40", free_length="500")                # mean 38 / 2 = 19
        self.assertEqual(len(found), 1)
        self.assertIn("above 12", found[0])

    def test_solid_height_not_below_free_length(self):
        found = say(free_length="20")                          # 10 coils x 2 = 20 mm = free length
        self.assertEqual(len(found), 1)
        self.assertIn("Solid height 20 mm", found[0])
        self.assertIn("could not move", found[0])
        self.assertEqual(say(free_length="21"), [])

    def test_od_id_and_wire_must_agree(self):
        found = S.feasibility({**GOOD, "id": "15"})            # 20 - 15 = 5, but 2 x wire = 4
        self.assertEqual(len(found), 1)
        self.assertIn("do not agree", found[0])
        self.assertEqual(S.feasibility({**GOOD, "id": "16"}), [])
        self.assertEqual(S.feasibility({**GOOD, "id": "16.04"}), [])       # inside the tolerance

    def test_wire_as_thick_as_the_hole(self):
        found = S.feasibility({"wire": "10", "od": "20", "free_length": "50", "total_coils": "5"})
        self.assertEqual(len(found), 1)
        self.assertIn("no hole", found[0])

    def test_missing_sizes_say_nothing(self):
        self.assertEqual(S.feasibility({}), [])
        self.assertEqual(S.feasibility({"wire": "2"}), [])
        self.assertEqual(S.feasibility({"od": "20", "total_coils": "10"}), [])
        self.assertEqual(S.feasibility({"wire": "2", "od": "20"}), [])      # no free length: no solid-height check

    def test_nonsense_numbers_do_not_crash(self):
        self.assertEqual(S.feasibility({"wire": "abc", "od": "x", "free_length": "-1", "total_coils": ""}), [])

    def test_several_problems_come_together(self):
        found = S.feasibility({"wire": "2", "od": "7", "id": "9", "free_length": "10", "total_coils": "10"})
        self.assertGreaterEqual(len(found), 3)


class TheSizesBox(unittest.TestCase):
    def box(self, text):
        box = SpecBox(S.SPRINGS, S.read_specs(text))
        self.addCleanup(box.deleteLater)
        return box

    def test_a_sound_enquiry_shows_no_warning(self):
        box = self.box("compression spring wire 2 mm OD 20 free length 50 total coils 10 spring steel")
        self.assertTrue(box.warning.isHidden())

    def test_a_bad_one_shows_it_and_correcting_clears_it(self):
        box = self.box("compression spring wire 2 mm OD 20 free length 20 total coils 10 spring steel")
        self.assertFalse(box.warning.isHidden())
        self.assertIn("could not move", box.warning.text())
        box.edits["free_length"].setText("60")
        self.assertTrue(box.warning.isHidden())

    def test_it_never_blocks_the_figures(self):
        box = self.box("compression spring wire 2 mm OD 20 free length 20 total coils 10 spring steel")
        self.assertIsNotNone(box.figures().weight_kg)


if __name__ == "__main__":
    unittest.main()
