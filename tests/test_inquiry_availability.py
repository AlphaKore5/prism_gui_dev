"""Inquiry: stock and lead time beside each quote line (competitor gaps G13 and G9, 23-Dec-2026).

availability.csv (Code, In stock, Lead time) is an ordinary file in the inquiry folder. Pinned:

  · the file's reading, and what is said for ready / part / none, with and without a lead time;
  · a code the file does not list, or a stock that is not a number, says nothing (never a guess);
  · the quote window shows it per line, keeps it in step with the quantity, and prints it as the quotation's Availability note on the PDF;
  · no file, no change.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import availability as A  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import documents  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()


def write(folder, text):
    with open(os.path.join(folder, A.FILENAME), "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)


FILE = "Code,In stock,Lead time\n1128K,120,\n1129K,0,7 days\nT-55,20,3 weeks\nX-1,abc,5 days\nX-2,0,\n"


class TheFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_no_file_says_nothing(self):
        self.assertEqual(A.load(self.folder), {})
        self.assertEqual(A.load(""), {})
        self.assertIsNone(A.status({}, "1128K", 5))

    def test_the_template_is_made_once(self):
        path = A.ensure_template(self.folder)
        self.assertEqual(len(A.load(self.folder)), 3)
        write(self.folder, "Code,In stock\nA,5\n")
        self.assertEqual(A.ensure_template(self.folder), path)
        self.assertEqual(list(A.load(self.folder)), ["a"])

    def test_friendly_column_names_and_any_order(self):
        write(self.folder, "Delivery,Item,Stock\n2 days,Z9,\"1,500\"\n")
        entry = A.load(self.folder)["z9"]
        self.assertEqual((entry.stock, entry.lead), (Decimal("1500"), "2 days"))

    def test_a_file_without_a_code_column_or_with_bad_bytes_is_empty(self):
        write(self.folder, "Name,Stock\nx,1\n")
        self.assertEqual(A.load(self.folder), {})
        with open(os.path.join(self.folder, A.FILENAME), "wb") as f:
            f.write(b"\xff\xfe\x00 not csv \x80")
        self.assertEqual(A.load(self.folder), {})


class TheWords(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        write(self.folder, FILE)
        self.entries = A.load(self.folder)

    def test_ready(self):
        found = A.status(self.entries, "1128K", 40)
        self.assertEqual((found.kind, found.text), (A.READY, "Ready stock"))
        self.assertEqual(A.status(self.entries, "1128K", 120).kind, A.READY)            # exactly what is there

    def test_part(self):
        found = A.status(self.entries, "T-55", 50)
        self.assertEqual((found.kind, found.text), (A.PART, "Part stock: 20 ready, the rest 3 weeks"))

    def test_part_with_no_lead_time_asks(self):
        write(self.folder, "Code,In stock\nY,5\n")
        self.assertEqual(A.status(A.load(self.folder), "Y", 9).text, "Part stock: 5 ready, ask for the rest")

    def test_none(self):
        self.assertEqual(A.status(self.entries, "1129K", 3).text, "Not in stock · 7 days")
        self.assertEqual(A.status(self.entries, "X-2", 3).text, "Not in stock · confirm the lead time")

    def test_case_and_spaces_do_not_matter_for_the_code(self):
        self.assertEqual(A.status(self.entries, " t-55 ", 1).kind, A.READY)

    def test_unknown_code_or_unknown_stock_says_nothing(self):
        self.assertIsNone(A.status(self.entries, "NOPE", 1))
        self.assertIsNone(A.status(self.entries, "X-1", 1))

    def test_the_note_lists_only_what_the_file_covers(self):
        note = A.note([("Office chair mesh back", "1128K", 40), ("Mystery", "NOPE", 1), ("Table", "1129K", 2)], self.entries)
        self.assertEqual(note, "Office chair mesh back: Ready stock\nTable: Not in stock · 7 days")
        self.assertEqual(A.note([("Mystery", "NOPE", 1)], self.entries), "")


class TheQuoteWindow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def window(self, body="1128K x 40 and 1129K x 10"):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_no_file_no_change(self):
        q = self.window()
        self.assertEqual(q.lines_table.columnCount(), 8)
        self.assertEqual(q.lines_table.item(0, 7).text(), "")
        self.assertEqual(q.quote.terms.notes, "")

    def test_each_line_says_what_is_in_stock_and_it_is_read_only(self):
        write(self.folder, FILE)
        q = self.window()
        self.assertEqual(q.lines_table.horizontalHeaderItem(7).text(), "Availability")
        self.assertEqual([q.lines_table.item(r, 7).text() for r in range(2)], ["Ready stock", "Not in stock · 7 days"])
        self.assertFalse(q.lines_table.item(0, 7).flags() & Qt.ItemIsEditable)

    def test_it_follows_the_quantity(self):
        write(self.folder, FILE)
        q = self.window()
        q.lines_table.item(0, 2).setText("500")                                   # only 120 ready
        self.assertEqual(q.lines_table.item(0, 7).text(), "Part stock: 120 ready, ask for the rest")
        self.assertIn("Part stock: 120 ready", q.quote.terms.notes)

    def test_it_becomes_the_quotations_note_and_prints_on_the_pdf(self):
        write(self.folder, FILE)
        q = self.window()
        self.assertEqual(q.quote.terms.notes, "Office chair mesh back: Ready stock\nOffice chair leather: Not in stock · 7 days")
        self.assertIn("Note     : Office chair mesh back: Ready stock", quoting.render_text(q.quote))
        page = documents.full_quotation_html(q.quote, {"company": "Acme", "terms": {}, "profile": {}})
        self.assertIn("Availability", page)
        self.assertIn("Not in stock · 7 days", page)

    def test_a_quotation_without_a_note_prints_no_availability_block(self):
        q = self.window()
        self.assertNotIn("Availability", documents.full_quotation_html(q.quote, {"company": "Acme", "terms": {}, "profile": {}}))

    def test_a_removed_line_leaves_the_note(self):
        write(self.folder, FILE)
        q = self.window()
        q.lines_table.setCurrentCell(1, 0)
        q._remove_line()
        self.assertEqual(q.quote.terms.notes, "Office chair mesh back: Ready stock")

    def test_the_single_item_form_gets_the_note_too(self):
        write(self.folder, FILE)
        q = self.window("please send 1129K x 10")
        self.assertEqual(q.quote.terms.notes, "Office chair leather: Not in stock · 7 days")


if __name__ == "__main__":
    unittest.main()
