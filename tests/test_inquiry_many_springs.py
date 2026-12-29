"""Inquiry: an enquiry that describes several springs (competitor gap G11, 23-Dec-2026).

Springs3d and Setell read a list. Prism read the whole mail as ONE spring, mixing the first number it met per field. read_many() cuts the mail into one piece per
spring (blank line, numbering, "Spring 3", bullet), keeps pieces that state at least two sizes, shares what was said once for all, and the sizes box lets the owner
pick which spring is being priced. A single spring behaves exactly as before. No network, no real ~/.prism."""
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

THREE = """Dear Sir, please quote these compression springs, all in SS 304:

1. wire 2.0 mm, OD 20 mm, free length 50 mm, total coils 10, qty 500
2. wire 3 mm OD 30 free length 80 total coils 8 qty 200
3) wire dia 1.5, OD 15, FL 40, coils 12, qty 1000
Thanks"""


def value(readings, key):
    return readings[key].value if key in readings else None


class TheCutting(unittest.TestCase):
    def test_a_numbered_list_gives_one_reading_per_spring(self):
        many = S.read_many(THREE)
        self.assertEqual(len(many), 3)
        self.assertEqual([str(value(m, "od")) for m in many], ["20", "30", "15"])
        self.assertEqual([str(value(m, "wire")) for m in many], ["2.0", "3", "1.5"])
        self.assertEqual([str(value(m, "free_length")) for m in many], ["50", "80", "40"])

    def test_what_is_said_once_is_shared(self):
        many = S.read_many(THREE)
        self.assertTrue(all("material" in m for m in many))
        self.assertTrue(all(m["material"].value == many[0]["material"].value for m in many))

    def test_blank_line_separated_blocks_work_too(self):
        text = "Spring A\nwire 2 mm\nOD 20 mm\nfree length 50\n\nSpring B\nwire 3 mm\nOD 30 mm\nfree length 80"
        many = S.read_many(text)
        self.assertEqual([str(value(m, "od")) for m in many], ["20", "30"])

    def test_bullets_and_spring_n_start_a_piece(self):
        text = "- wire 2 OD 20 free length 50\n- wire 3 OD 30 free length 80\nSpring 3 wire 4 OD 40 free length 90"
        self.assertEqual(len(S.read_many(text)), 3)

    def test_a_single_spring_is_read_exactly_as_before(self):
        text = "compression spring wire 2 mm OD 20 free length 50 total coils 10 spring steel"
        many = S.read_many(text)
        self.assertEqual(len(many), 1)
        self.assertEqual({k: v.value for k, v in many[0].items()}, {k: v.value for k, v in S.read_specs(text).items()})

    def test_a_one_spring_enquiry_with_a_numbered_note_is_still_one_spring(self):
        text = "Please quote:\n1. wire 2 mm, OD 20 mm, free length 50\n2. delivery to Vadodara\n3. payment 30 days"
        self.assertEqual(len(S.read_many(text)), 1)

    def test_a_piece_with_one_size_is_not_a_spring(self):
        text = "1. wire 2 mm OD 20 free length 50\n2. OD 30\n3. wire 3 OD 30 free length 80"
        many = S.read_many(text)
        self.assertEqual([str(value(m, "od")) for m in many], ["20", "30"])

    def test_a_missing_size_stays_empty_not_borrowed_from_another_spring(self):
        text = "1. wire 2 mm OD 20 mm free length 50 total coils 10\n2. wire 3 mm OD 30 mm free length 80"
        many = S.read_many(text)
        self.assertIn("total_coils", many[0])
        self.assertNotIn("total_coils", many[1])

    def test_nothing_and_nonsense(self):
        self.assertEqual(S.read_many(""), [{}])
        self.assertEqual(S.read_many(None), [{}])
        self.assertEqual(len(S.read_many("hello there\n\nplease send rates")), 1)


class TheBox(unittest.TestCase):
    def box(self, text):
        many = S.read_many(text)
        box = SpecBox(S.SPRINGS, many[0], variants=many)
        self.addCleanup(box.deleteLater)
        return box

    def test_one_spring_has_no_picker(self):
        box = self.box("compression spring wire 2 mm OD 20 free length 50")
        self.assertIsNone(box.which)

    def test_several_springs_get_a_picker_that_says_what_each_is(self):
        box = self.box(THREE)
        self.assertEqual(box.which.count(), 3)
        self.assertIn("Item 2", box.which.itemText(1))
        self.assertIn("od 30", box.which.itemText(1).lower())
        self.assertEqual(box.edits["od"].text(), "20")

    def test_picking_another_spring_fills_the_boxes_from_it(self):
        box = self.box(THREE)
        box.which.setCurrentIndex(1)
        self.assertEqual((box.edits["wire"].text(), box.edits["od"].text(), box.edits["free_length"].text()), ("3", "30", "80"))
        self.assertEqual(box.figures().od, 30)

    def test_the_figures_follow_the_pick_and_the_signal_fires(self):
        box = self.box(THREE)
        seen = []
        box.changed.connect(lambda: seen.append(1))
        w1 = box.figures().weight_kg
        box.which.setCurrentIndex(2)
        self.assertTrue(seen)
        self.assertNotEqual(box.figures().weight_kg, w1)

    def test_a_size_the_next_spring_lacks_is_cleared_not_left_over(self):
        box = self.box("1. wire 2 mm OD 20 mm free length 50 total coils 10\n2. wire 3 mm OD 30 mm free length 80")
        self.assertEqual(box.edits["total_coils"].text(), "10")
        box.which.setCurrentIndex(1)
        self.assertEqual(box.edits["total_coils"].text(), "")

    def test_the_warning_follows_the_pick(self):
        box = self.box("1. wire 2 mm OD 20 mm free length 50 total coils 10\n2. wire 2 mm OD 20 mm free length 20 total coils 10")
        self.assertTrue(box.warning.isHidden())
        box.which.setCurrentIndex(1)
        self.assertFalse(box.warning.isHidden())


if __name__ == "__main__":
    unittest.main()


class TheQuoteWindow(unittest.TestCase):
    def test_picking_another_spring_re_prices_and_takes_its_quantity(self):
        import tempfile
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import core_bridge as CB
        from core import mailflow, register
        from addons.inquiry import dialog as UI
        from test_inquiry_ui import message, ready_cfg
        folder = tempfile.mkdtemp()
        sheet = os.path.join(folder, "springs.xlsx")
        S.write_formula_sheet(sheet)
        cfg = ready_cfg(folder)
        cfg["inquiry"].update(cost_sheet=sheet, spec_pack="springs")
        row = register.from_message(message(body=THREE))
        row["Notes"] = THREE
        register.save([row], mailflow.Paths(folder).register_csv)
        parent = UI.InquiryDialog(cfg)
        self.addCleanup(parent.deleteLater)
        parent._refresh_register()
        win = UI.QuotationDialog(cfg, parent._register_rows[0], [], parent, cost_lines=CB.get_quoting().load_cost_lines(sheet))
        self.addCleanup(win.deleteLater)
        self.assertEqual(win.spec_box.which.count(), 3)
        first_weight = win.weight.text()
        self.assertEqual(win.quantity.text(), "500")
        win.spec_box.which.setCurrentIndex(1)
        self.assertEqual(win.quantity.text(), "200")
        self.assertNotEqual(win.weight.text(), first_weight)
        self.assertIn("OD 30", win.description.text())
        win.spec_box.which.setCurrentIndex(2)
        self.assertEqual(win.quantity.text(), "1000")


class TheRepeats(unittest.TestCase):
    def test_the_same_mail_quoted_twice_is_not_six_springs(self):
        self.assertEqual(len(S.read_many(THREE + "\n" + THREE)), 3)

    def test_two_springs_with_the_same_sizes_but_different_quantities_are_two(self):
        text = "1. wire 2 OD 20 free length 50 qty 100\n2. wire 2 OD 20 free length 50 qty 900"
        self.assertEqual(len(S.read_many(text)), 2)
