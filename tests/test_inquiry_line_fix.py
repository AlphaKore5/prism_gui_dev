"""Inquiry: fix a wrong match on the quote lines table (audit item A1, 23-Dec-2026).

The Code and Description columns were read-only and there was no way to drop a line, so a wrong AI or wording match could only be fixed by
quoting by hand. QuotifAI and QuoteTurn let the owner pick another item per line. Pinned:

  · "Change item…" gives the selected line another rate-list row: quantity stays, rate follows the new row, the "check this" highlight goes;
  · "Remove line" leaves a line out, never the last one; the quotation and the rows stay in step afterwards;
  · a line the owner corrected is remembered when the quotation is SENT (even when it was matched by code), a removed one is not;
  · the picker narrows the rate list as the owner types.

No network, no real ~/.prism."""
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
from addons.inquiry import match_memory as M  # noqa: E402
from addons.inquiry.quotation import _ItemPickerDialog  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()

WORDS = "Office chair mesh back :- 40\nMeeting table 6 seat :- 3"
CODES = "1128K x 40 and 1129K x 10"
CUSTOMER = "purchase@shaktiauto.in"


class _Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])
        self.by = {i.code: i for i in self.items}

    def window(self, body=WORDS):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def codes(self, q):
        return [q.lines_table.item(r, 0).text() for r in range(q.lines_table.rowCount())]

    def change(self, q, row, code):
        q.lines_table.setCurrentCell(row, 0)
        with mock.patch.object(q, "_ask_item", return_value=self.by[code] if code else None):
            q._change_item()

    def send(self, q):
        with mock.patch.object(CB.config, "save_artifact"), mock.patch("addons.inquiry.quotation.QMessageBox") as box:
            box.return_value.exec.return_value = box.Yes
            q._finish(send=True)


class TheButtons(_Base):
    def test_they_follow_the_selection(self):
        q = self.window()
        q.lines_table.setCurrentCell(-1, -1)
        q._sync_line_buttons()
        self.assertFalse(q.change_item_btn.isEnabled())
        q.lines_table.setCurrentCell(0, 0)
        self.assertTrue(q.change_item_btn.isEnabled() and q.remove_line_btn.isEnabled())

    def test_they_belong_to_the_lines_table(self):
        q = self.window(body="please send 1129K x 10")                  # one item: the single-item form, no table
        self.assertFalse(q.line_actions.isVisibleTo(q))
        q2 = self.window()
        self.assertTrue(q2.line_actions.isVisibleTo(q2))


class ChangingTheItem(_Base):
    def test_the_line_takes_the_new_row_and_keeps_its_quantity(self):
        q = self.window()
        row = next(r for r in range(2) if "chair" in q.lines_table.item(r, 1).text().lower())
        qty = q.lines_table.item(row, 2).text()
        self.change(q, row, "1129K")
        self.assertEqual(q.lines_table.item(row, 0).text(), "1129K")
        self.assertEqual(q.lines_table.item(row, 1).text(), "Office chair leather")
        self.assertEqual(q.lines_table.item(row, 2).text(), qty)
        self.assertEqual(Decimal(q.lines_table.item(row, 4).text()), Decimal("400"))
        self.assertEqual(q.quote.lines[row].rate, Decimal("400"))
        self.assertEqual(q.quote.lines[row].description, "Office chair leather")

    def test_the_total_follows(self):
        q = self.window()
        row = next(r for r in range(2) if "chair" in q.lines_table.item(r, 1).text().lower())
        before = q.quote.subtotal
        self.change(q, row, "1129K")                                   # 250 -> 400 on 40 pieces
        self.assertEqual(q.quote.subtotal - before, Decimal("6000.00"))
        self.assertEqual(q.lines_table.item(row, 5).text(), "16,000.00")

    def test_it_is_no_longer_marked_as_a_guess_and_says_who_chose_it(self):
        q = self.window()
        self.change(q, 0, "T-55" if q.lines_table.item(0, 0).text() != "T-55" else "1128K")
        self.assertTrue(q.requests[0].match_confident)
        self.assertEqual(q.lines_table.item(0, 6).text(), "Rate list · item chosen by you")
        self.assertEqual(q.lines_table.item(0, 1).toolTip(), "")

    def test_a_typed_rate_does_not_survive_a_different_item(self):
        q = self.window()
        q.lines_table.item(0, 4).setText("1")
        self.change(q, 0, "T-55" if q.lines_table.item(0, 0).text() != "T-55" else "1128K")
        self.assertNotEqual(q.lines_table.item(0, 4).text(), "1")
        self.assertNotIn("By hand", q.lines_table.item(0, 6).text())

    def test_cancel_changes_nothing(self):
        q = self.window()
        before = (self.codes(q), q.quote.subtotal)
        self.change(q, 0, None)
        self.assertEqual((self.codes(q), q.quote.subtotal), before)
        self.assertFalse(getattr(q.requests[0], "corrected", False))

    def test_picking_the_same_item_changes_nothing(self):
        q = self.window()
        same = q.requests[0].item.code
        self.change(q, 0, same)
        self.assertFalse(getattr(q.requests[0], "corrected", False))

    def test_a_code_matched_table_can_be_corrected_too(self):
        q = self.window(body=CODES)
        self.change(q, 0, "T-55")
        self.assertEqual(self.codes(q), ["T-55", "1129K"])
        self.assertEqual(q.quote.lines[0].rate, Decimal("9000"))


class RemovingALine(_Base):
    def test_the_line_goes_and_the_quotation_follows(self):
        q = self.window(body=CODES)                                    # 40 x 250 + 10 x 400
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        self.assertEqual(self.codes(q), ["1129K"])
        self.assertEqual(len(q.requests), 1)
        self.assertEqual(len(q.quote.lines), 1)
        self.assertEqual(q.quote.subtotal, Decimal("4000.00"))

    def test_rows_and_requests_stay_in_step_afterwards(self):
        q = self.window(body=CODES)
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        q.lines_table.item(0, 2).setText("20")                         # the remaining line is now row 0
        self.assertEqual(q.quote.subtotal, Decimal("8000.00"))
        self.assertEqual(q.lines_table.item(0, 6).text(), "Rate list · code in the mail")

    def test_the_last_line_cannot_be_removed(self):
        q = self.window(body=CODES)
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        q.lines_table.setCurrentCell(0, 0)
        self.assertFalse(q.remove_line_btn.isEnabled())
        q._remove_line()
        self.assertEqual(q.lines_table.rowCount(), 1)

    def test_nothing_selected_removes_nothing(self):
        q = self.window(body=CODES)
        q.lines_table.setCurrentCell(-1, -1)
        q._remove_line()
        self.assertEqual(q.lines_table.rowCount(), 2)


class LearningFromTheCorrection(_Base):
    def test_a_corrected_line_is_remembered_when_sent_even_if_matched_by_code(self):
        q = self.window(body=CODES)
        evidence = q.requests[0].evidence
        self.change(q, 0, "T-55")
        self.send(q)
        self.assertEqual(M.recall(self.folder, evidence, CUSTOMER), "T-55")

    def test_a_removed_line_is_not_remembered(self):
        q = self.window(body=CODES)
        gone = q.requests[0].evidence
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        self.send(q)
        self.assertEqual(M.recall(self.folder, gone, CUSTOMER), "")

    def test_nothing_is_learned_until_it_is_sent(self):
        q = self.window()
        self.change(q, 0, "T-55" if q.lines_table.item(0, 0).text() != "T-55" else "1128K")
        self.assertEqual(M.load(self.folder), {})

    def test_the_next_window_uses_the_correction(self):
        q = self.window()
        row = next(r for r in range(2) if "chair" in q.lines_table.item(r, 1).text().lower())
        self.change(q, row, "1129K")
        self.send(q)
        q2 = self.window()
        row2 = next(r for r in range(2) if q2.lines_table.item(r, 0).text() == "1129K")
        self.assertIn("remembered", q2.lines_table.item(row2, 6).text())


class ThePicker(_Base):
    def test_typing_narrows_the_list(self):
        dlg = _ItemPickerDialog(self.items, self.items[0])
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.listing.count(), 3)
        dlg.filter.setText("chair")
        self.assertEqual(dlg.listing.count(), 2)
        dlg.filter.setText("chair leather")
        self.assertEqual(dlg.listing.count(), 1)
        self.assertEqual(dlg.chosen().code, "1129K")
        dlg.filter.setText("nothing like this")
        self.assertEqual(dlg.listing.count(), 0)
        self.assertIsNone(dlg.chosen())

    def test_the_codes_count_for_the_filter_and_the_current_row_is_selected(self):
        dlg = _ItemPickerDialog(self.items, self.by["T-55"])
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.chosen().code, "T-55")
        dlg.filter.setText("t-55")
        self.assertEqual(dlg.listing.count(), 1)


if __name__ == "__main__":
    unittest.main()


class TheColumnsFit(_Base):
    """23-Dec-2026, from the owner's screenshot: the long "Price from" sentence squeezed Description to "Off…" and pushed Availability off the window."""

    def test_the_sentence_columns_have_a_fixed_width_and_the_description_keeps_the_rest(self):
        from PySide6.QtWidgets import QHeaderView
        q = self.window(body=CODES)
        q.show()
        q.resize(1075, 820)          # after show: a window wider than the test's small screen is fitted to it on opening
        head = q.lines_table.horizontalHeader()
        for column, width in q.SENTENCE_COLUMNS.items():
            self.assertEqual(head.sectionResizeMode(column), QHeaderView.Interactive)
            self.assertEqual(q.lines_table.columnWidth(column), width)
        self.assertGreater(q.lines_table.columnWidth(1), 200)
        self.assertEqual(q.lines_table.horizontalScrollBar().maximum(), 0)

    def test_the_whole_sentence_is_the_tooltip_and_the_text_does_not_wrap(self):
        q = self.window(body=CODES)
        self.assertFalse(q.lines_table.wordWrap())
        cell = q.lines_table.item(0, 6)
        self.assertEqual(cell.toolTip(), cell.text())
        q.lines_table.item(0, 4).setText("100")
        self.assertEqual(q.lines_table.item(0, 6).toolTip(), q.lines_table.item(0, 6).text())
        self.assertIn("By hand", q.lines_table.item(0, 6).toolTip())
