"""Inquiry: every quote line says where its price came from (competitor gap G8, 23-Dec-2026).

Setell prints "from your quotes" beside each line and QuotifAI says the price is always the customer's own list. Ours had the information
(QuoteLine.basis) but the quote window did not show it. Pinned:

  · the phrase for a rate-list row, a slab, a rate typed over by hand and a row with no list entry;
  · how the row was tied to the list (code in the mail / wording / AI) is part of the phrase;
  · the quote window's lines table has a read-only "Price from" column that follows the quantity and rate the owner edits.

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
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import price_source as P  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()


class _Item:
    """A rate-list row as price_source sees it: rate, slabs, rate_for()."""

    def __init__(self, rate, slabs=()):
        self.rate = Decimal(rate)
        self.slabs = [(Decimal(q), Decimal(r)) for q, r in slabs]

    def rate_for(self, quantity):
        rate = self.rate
        for minimum, slab_rate in sorted(self.slabs):
            if Decimal(str(quantity)) >= minimum:
                rate = slab_rate
        return rate


class ThePhrase(unittest.TestCase):
    def test_a_plain_rate_list_row(self):
        self.assertEqual(P.source_of(_Item(250), 40, 250), "Rate list")

    def test_a_slab_names_the_break_that_applied(self):
        item = _Item(250, slabs=[(100, 230), (500, 210)])
        self.assertEqual(P.source_of(item, 99, 250), "Rate list")
        self.assertEqual(P.source_of(item, 100, 230), "Rate list · 100+ slab")
        self.assertEqual(P.source_of(item, 750, 210), "Rate list · 500+ slab")

    def test_a_rate_typed_over_says_what_the_list_gives(self):
        self.assertEqual(P.source_of(_Item(250), 40, 240), "By hand — list says ₹250")
        self.assertTrue(P.changed_by_hand(_Item(250), 40, 240))
        self.assertFalse(P.changed_by_hand(_Item(250), 40, 250))

    def test_no_list_row_is_entered_by_hand(self):
        self.assertEqual(P.source_of(None, 1, 99), "Entered by hand")
        self.assertTrue(P.changed_by_hand(None, 1, 99))

    def test_how_the_row_was_matched_is_part_of_it(self):
        item = _Item(250)
        self.assertEqual(P.source_of(item, 1, 250, P.BY_CODE), "Rate list · code in the mail")
        self.assertEqual(P.source_of(item, 1, 250, P.BY_WORDS), "Rate list · matched by wording")
        self.assertEqual(P.source_of(item, 1, 250, P.BY_AI), "Rate list · AI match, check it")

    def test_the_money_format_is_the_callers(self):
        self.assertEqual(P.source_of(_Item(125000), 1, 1, money=lambda v: "1,25,000"), "By hand — list says ₹1,25,000")

    def test_a_rate_with_commas_or_blank_does_not_crash(self):
        self.assertEqual(P.source_of(_Item(250), "1,0", "250"), "Rate list")
        self.assertEqual(P.source_of(_Item(250), "", ""), "By hand — list says ₹250")


class TheQuoteWindowColumn(unittest.TestCase):
    COLUMN = 6

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def _window(self, body: str):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_the_column_is_there_and_read_only(self):
        q = self._window("1128K x 40 and 1129K x 10")
        self.assertEqual(q.lines_table.columnCount(), 8)
        self.assertEqual(q.lines_table.horizontalHeaderItem(self.COLUMN).text(), "Price from")
        cell = q.lines_table.item(0, self.COLUMN)
        self.assertFalse(cell.flags() & Qt.ItemIsEditable)
        self.assertEqual(cell.text(), "Rate list · code in the mail")

    def test_typing_over_a_rate_changes_the_phrase(self):
        q = self._window("1128K x 40 and 1129K x 10")
        q.lines_table.item(0, 4).setText("240")
        self.assertEqual(q.lines_table.item(0, self.COLUMN).text(), "By hand — list says ₹250 · code in the mail")
        self.assertEqual(q.lines_table.item(1, self.COLUMN).text(), "Rate list · code in the mail")
        self.assertEqual(q.quote.lines[0].basis, "entered by hand")

    def test_a_single_line_quote_names_its_basis(self):
        q = self._window("please send 1129K x 10")
        self.assertIn("Price from: rate list", q.quote_line_label.text())


if __name__ == "__main__":
    unittest.main()


class TheBreaks(unittest.TestCase):
    def test_a_slab_item_lists_its_breaks(self):
        self.assertEqual(P.breaks_text(_Item(250, slabs=[(100, 230), (500, 210)])), "1+ ₹250 · 100+ ₹230 · 500+ ₹210")

    def test_a_flat_item_has_none(self):
        self.assertEqual(P.breaks_text(_Item(250)), "")
        self.assertEqual(P.breaks_text(None), "")

    def test_a_slab_from_one_is_not_repeated(self):
        self.assertEqual(P.breaks_text(_Item(250, slabs=[(1, 250), (50, 240)])), "1+ ₹250 · 50+ ₹240")
