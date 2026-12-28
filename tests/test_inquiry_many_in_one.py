"""Inquiry: several items priced one at a time into ONE quotation (23-Dec-2026, "finish building these").

An enquiry for three springs is priced spring by spring (the sizes box has an item picker); "Add to the quotation, price another" keeps the one on screen and loads the
next, and the quotation carries them all with one number, one total and the right quantities. Pinned on the rate-list form (items) and on the spring pack with a cost
sheet. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import spec_packs as S  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()
THREE = ("Dear Sir, please quote these compression springs, all in SS 304:\n\n1. wire 2.0 mm, OD 20 mm, free length 50 mm, total coils 10, qty 500\n"
         "2. wire 3 mm OD 30 free length 80 total coils 8 qty 200\n3) wire dia 1.5, OD 15, FL 40, coils 12, qty 1000\nThanks")


class TheRateListForm(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def window(self, body="please quote office chair"):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def choose(self, q, code, qty):
        q.item_picker.setCurrentIndex(q.item_picker.findData(next(i for i in self.items if i.code == code)))
        q.quantity.setText(str(qty))

    def test_two_items_one_quotation(self):
        q = self.window()
        self.choose(q, "1128K", 40)
        number = q.quote.number
        q.add_item_btn.click()
        self.assertEqual(len(q._added), 1)
        self.choose(q, "T-55", 2)
        self.assertEqual([l.description for l in q.quote.lines], ["Office chair mesh back", "Meeting table 6 seat"])
        self.assertEqual(q.quote.subtotal, Decimal("28000.00"))                         # 40 x 250 + 2 x 9000
        self.assertEqual(q.quote.number, number)
        self.assertIn("2 items in this quotation", q.quote_line_label.text())

    def test_the_added_ones_are_listed_and_can_be_taken_back(self):
        q = self.window()
        self.choose(q, "1128K", 40)
        q.add_item_btn.click()
        self.assertFalse(q.added_note.isHidden())
        self.assertIn("1. Office chair mesh back — 40", q.added_note.text())
        self.assertFalse(q.undo_add_btn.isHidden())
        self.choose(q, "1129K", 3)
        q.undo_add_btn.click()
        self.assertEqual(len(q._added), 0)
        self.assertTrue(q.added_note.isHidden())
        self.assertEqual(len(q.quote.lines), 1)

    def test_it_is_ignored_when_nothing_is_priced_yet(self):
        q = self.window()
        q.quote = None
        q.add_item_btn.click()
        self.assertEqual(q._added, [])

    def test_the_other_blocks_follow_the_added_items(self):
        with open(os.path.join(self.folder, "availability.csv"), "w", encoding="utf-8") as f:
            f.write("Code,In stock,Lead time\n1128K,100,\nT-55,0,3 weeks\n")
        q = self.window()
        self.choose(q, "1128K", 40)
        q.add_item_btn.click()
        self.choose(q, "T-55", 2)
        self.assertEqual(q.quote.terms.notes, "Office chair mesh back: Ready stock\nMeeting table 6 seat: Not in stock · 3 weeks")

    def test_hsn_codes_stay_with_their_lines(self):
        with open(os.path.join(self.folder, "product_terms.csv"), "w", encoding="utf-8") as f:
            f.write("Group,HSN\nChairs,9401\nTables,9403\n")
        with open(self.cfg["inquiry"]["rate_list"], "w", encoding="utf-8") as f:
            f.write("Code,Description,Unit,Rate,Group\n1128K,Office chair mesh back,nos,250,Chairs\nT-55,Meeting table 6 seat,nos,9000,Tables\n")
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])
        q = self.window()
        self.choose(q, "1128K", 40)
        q.add_item_btn.click()
        self.choose(q, "T-55", 2)
        self.assertEqual([l.hsn for l in q.quote.lines], ["9401", "9403"])

    def test_it_does_not_show_for_a_lines_table(self):
        q = self.window("1128K x 40\n1129K x 10")
        self.assertTrue(q.add_actions.isHidden())

    def test_the_total_and_the_saved_quotation_carry_all_of_them(self):
        q = self.window()
        self.choose(q, "1128K", 40)
        q.add_item_btn.click()
        self.choose(q, "T-55", 2)
        with mock.patch.object(CB.config, "save_artifact"):
            q._finish(send=False)
        csvs = [os.path.join(dp, f) for dp, _d, fs in os.walk(self.folder) for f in fs if f.startswith("QTN-") and f.endswith(".csv")]
        self.assertTrue(csvs)
        with open(csvs[0], encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Office chair mesh back", text)
        self.assertIn("Meeting table 6 seat", text)


class TheSprings(unittest.TestCase):
    def test_three_springs_become_one_quotation_with_their_own_quantities(self):
        folder = tempfile.mkdtemp()
        sheet = os.path.join(folder, "springs.xlsx")
        S.write_formula_sheet(sheet)
        cfg = ready_cfg(folder)
        cfg["inquiry"].update(cost_sheet=sheet, spec_pack="springs")
        row = register.from_message(message(body=THREE))
        row["Notes"] = THREE
        register.save([row], mailflow.Paths(folder).register_csv)
        with _NoSave():
            parent = UI.InquiryDialog(cfg)
            parent._refresh_register()
            win = UI.QuotationDialog(cfg, parent._register_rows[0], [], parent, cost_lines=quoting.load_cost_lines(sheet))
        self.addCleanup(parent.deleteLater)
        self.addCleanup(win.deleteLater)
        self.assertEqual(win.spec_box.which.count(), 3)
        self.assertEqual(win.quantity.text(), "500")
        win.add_item_btn.click()
        self.assertEqual(win.spec_box.which.currentIndex(), 1)
        self.assertEqual(win.quantity.text(), "200")
        win.add_item_btn.click()
        self.assertEqual(win.spec_box.which.currentIndex(), 2)
        self.assertEqual(win.quantity.text(), "1000")
        self.assertEqual(len(win._added), 2)
        self.assertEqual(len(win.quote.lines), 3)
        self.assertEqual([str(l.quantity) for l in win.quote.lines], ["500", "200", "1000"])
        self.assertTrue(all("OD" in l.description for l in win.quote.lines))
        self.assertEqual(len({l.description for l in win.quote.lines}), 3)
        self.assertEqual(win.quote.subtotal, sum((l.amount for l in win.quote.lines), Decimal(0)))


if __name__ == "__main__":
    unittest.main()
