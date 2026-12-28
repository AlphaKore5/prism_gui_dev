"""Inquiry: optional items and alternatives on a quotation (23-Dec-2026, "finish building these").

Setell, Broadn and Mercura quote options. A line marked optional is priced under the quotation and left out of its total, GST, quantities and tax-by-code; "Include again"
puts it back; the last line that counts cannot be made optional. Pinned in the window, on the PDF and in the mail summary. No network, no real ~/.prism."""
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
from addons.inquiry import documents  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
import theme  # noqa: E402
theme.load_fonts()                      # no system font offscreen: without Prism's own a PDF has no extractable text
quoting = CB.get_quoting()
BODY = "1128K x 40\n1129K x 10\nT-55 x 2"                  # 9,500 (237.50 after nothing) -> 40 x 250 + 10 x 400 + 2 x 9000


class _Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def window(self, body=BODY):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def pick(self, q, code):
        row = next(r for r in range(q.lines_table.rowCount()) if q.lines_table.item(r, 0).text() == code)
        q.lines_table.setCurrentCell(row, 0)
        return row

    def page(self, q):
        return documents.quotation_html(q.quote, {**self.cfg["inquiry"], "company": "Acme"})


class TheToggle(_Base):
    def test_all_lines_count_to_begin_with(self):
        q = self.window()
        self.assertEqual(q.quote.subtotal, Decimal("32000.00"))
        self.assertEqual(q.quote.optional_lines, [])
        self.assertEqual(q.optional_btn.text(), "Make optional")

    def test_an_optional_line_leaves_the_total_and_waits_under_the_quotation(self):
        q = self.window()
        self.pick(q, "T-55")
        q.optional_btn.click()
        self.assertEqual(q.quote.subtotal, Decimal("14000.00"))                         # 40 x 250 + 10 x 400
        self.assertEqual([l.description for l in q.quote.optional_lines], ["Meeting table 6 seat"])
        self.assertEqual(q.quote.optional_lines[0].amount, Decimal("18000.00"))
        self.assertEqual(q.quote.total, Decimal("16520.00"))                           # 14,000 + 18% GST
        self.assertEqual(q.optional_btn.text(), "Include again")
        self.assertIn("2 lines + 1 optional", q.quote_line_label.text())

    def test_including_it_again_restores_the_total(self):
        q = self.window()
        row = self.pick(q, "T-55")
        q.optional_btn.click()
        q.lines_table.setCurrentCell(row, 0)
        q.optional_btn.click()
        self.assertEqual(q.quote.subtotal, Decimal("32000.00"))
        self.assertEqual(q.quote.optional_lines, [])

    def test_the_row_says_so(self):
        q = self.window()
        row = self.pick(q, "T-55")
        q.optional_btn.click()
        self.assertTrue(q.lines_table.item(row, 1).font().italic())
        self.assertTrue(q.lines_table.item(row, 5).text().endswith("optional"))
        self.assertFalse(q.lines_table.item(0, 1).font().italic())
        q.lines_table.setCurrentCell(row, 0)
        q.optional_btn.click()
        self.assertFalse(q.lines_table.item(row, 5).text().endswith("optional"))

    def test_the_last_line_that_counts_cannot_be_made_optional(self):
        q = self.window()
        self.pick(q, "1128K")
        q.optional_btn.click()
        self.pick(q, "1129K")
        q.optional_btn.click()
        self.pick(q, "T-55")
        self.assertFalse(q.optional_btn.isEnabled())
        q._toggle_optional()
        self.assertEqual(len(q.quote.lines), 1)
        self.assertEqual(len(q.quote.optional_lines), 2)

    def test_an_optional_line_can_always_be_included_again(self):
        q = self.window()
        self.pick(q, "1128K")
        q.optional_btn.click()
        self.pick(q, "1129K")
        q.optional_btn.click()
        self.pick(q, "1128K")
        self.assertTrue(q.optional_btn.isEnabled())
        self.assertEqual(q.optional_btn.text(), "Include again")

    def test_editing_a_quantity_reprices_both_lists(self):
        q = self.window()
        row = self.pick(q, "T-55")
        q.optional_btn.click()
        q.lines_table.item(row, 2).setText("5")
        self.assertEqual(q.quote.optional_lines[0].amount, Decimal("45000.00"))
        self.assertEqual(q.quote.subtotal, Decimal("14000.00"))

    def test_removing_or_changing_an_optional_line_keeps_it_optional(self):
        q = self.window()
        row = self.pick(q, "T-55")
        q.optional_btn.click()
        with mock.patch.object(q, "_ask_item", return_value=next(i for i in self.items if i.code == "1129K")):
            q.lines_table.setCurrentCell(row, 0)
            q._change_item()
        self.assertEqual(len(q.quote.optional_lines), 1)
        self.assertEqual(q.quote.optional_lines[0].description, "Office chair leather")
        q.lines_table.setCurrentCell(row, 0)
        q._remove_line()
        self.assertEqual(q.quote.optional_lines, [])
        self.assertEqual(len(q.quote.lines), 2)

    def test_the_guardrail_total_limit_counts_only_what_counts(self):
        self.cfg["inquiry"]["guardrails"] = {"max_discount_percent": 10, "approve_above": 20000}
        q = self.window()
        self.assertEqual([f.kind for f in q._guardrail_findings()], ["big"])             # 32,000 + GST is over
        self.pick(q, "T-55")
        q.optional_btn.click()
        self.assertEqual(q._guardrail_findings(), [])                                      # 16,520 is under


class TheDocuments(_Base):
    def test_the_pdf_lists_them_under_the_items_and_counts_only_the_rest(self):
        q = self.window()
        self.pick(q, "T-55")
        q.optional_btn.click()
        page = self.page(q)
        self.assertIn("Optional items", page)
        self.assertIn("not included in the total above; GST extra", page)
        self.assertIn("Meeting table 6 seat", page)
        self.assertIn("18,000.00", page.split("Optional items")[1])
        before_optional = page.split("Optional items")[0]
        self.assertNotIn("Meeting table 6 seat", before_optional)
        self.assertIn("50 Nos", before_optional)
        self.assertIn("16,520.00", page)
        self.assertNotIn("34,", page.split("Amount Chargeable")[0].split("Optional items")[0])

    def test_the_hsn_table_ignores_them(self):
        q = self.window()
        for line in q.quote.lines:
            line.hsn = "9401"
        self.pick(q, "T-55")
        q.optional_btn.click()
        for line in q.quote.lines:
            line.hsn = "9401"
        page = self.page(q)
        hsn = page.split("Total Tax Amount")[1]
        self.assertIn("14,000.00", hsn)
        self.assertNotIn("32,000.00", hsn)

    def test_the_covering_mail_summary_lists_them_apart(self):
        q = self.window()
        self.pick(q, "T-55")
        q.optional_btn.click()
        text = documents.plain_summary(q.quote)
        self.assertIn("Optional items (not included in the total above; GST extra):", text)
        self.assertIn("- Meeting table 6 seat — 2 nos × ₹ 9,000.00 = ₹ 18,000.00", text)
        self.assertTrue(text.index("Total:") < text.index("Optional items"))

    def test_a_quotation_without_any_prints_no_block(self):
        q = self.window()
        self.assertNotIn("Optional items", self.page(q))
        self.assertNotIn("Optional items", documents.plain_summary(q.quote))


class TheSavedQuotation(_Base):
    def test_saving_keeps_the_optional_lines_in_the_pdf_file(self):
        q = self.window()
        self.pick(q, "T-55")
        q.optional_btn.click()
        with mock.patch.object(CB.config, "save_artifact"):
            q._finish(send=False)
        pdfs = [os.path.join(dp, f) for dp, _d, fs in os.walk(self.folder) for f in fs if f.endswith(".pdf")]
        self.assertTrue(pdfs)
        import pypdfium2 as pdfium
        text = " ".join(page.get_textpage().get_text_range() for page in pdfium.PdfDocument(pdfs[0]))
        self.assertIn("Optional items", text)


if __name__ == "__main__":
    unittest.main()
