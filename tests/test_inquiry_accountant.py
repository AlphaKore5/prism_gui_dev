"""Inquiry: a file for the accountant (competitor gap G12, 23-Dec-2026).

Prism does not write into Tally. It hands over orders, quotations and pending bills in plain Excel columns, with real dates, rupee amounts as numbers and a note
saying amounts include GST. Pinned: which rows count, the date each uses, the order, the period, the pending-bills sheet, the file, and the button in Reports.
No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from addons.inquiry import accountant as A  # noqa: E402
from addons.inquiry import receivables as RC  # noqa: E402
from addons.inquiry.reports_dialog import ReportsDialog  # noqa: E402
from test_inquiry_reports import ROWS, TODAY  # noqa: E402

_app = QApplication.instance() or QApplication([])


def book():
    b = RC.Book()
    b.invoices = [RC.Invoice("Shakti", "B2", Decimal(2000), Decimal(2000), date(2026, 11, 20), date(2026, 12, 5)),
                  RC.Invoice("Shakti", "B1", Decimal(1000), Decimal(0), date(2026, 11, 1), date(2026, 12, 1), paid_on=date(2026, 11, 21)),
                  RC.Invoice("Acme", "B3", Decimal(500), Decimal("250.50"), date(2026, 12, 20), date(2027, 1, 20))]
    return b


class TheSheets(unittest.TestCase):
    def test_sales_orders_are_the_converted_inquiries_oldest_first(self):
        rows = A.sales_orders(ROWS)
        self.assertEqual([r[3] for r in rows], ["INQ/26-27/0007", "INQ/26-27/0001"])
        self.assertEqual(rows[1], [date(2026, 12, 3), "Shakti", "", "INQ/26-27/0001", "Q1", Decimal("90000.00")])

    def test_the_po_date_wins_then_the_quotation_date_then_the_received_date(self):
        base = {"Status": "Converted", "Customer": "A", "Inquiry no": "1", "Date received": "01-12-2026"}
        self.assertEqual(A.sales_orders([{**base, "PO date": "09-12-2026", "Quotation date": "05-12-2026"}])[0][0], date(2026, 12, 9))
        self.assertEqual(A.sales_orders([{**base, "Quotation date": "05-12-2026"}])[0][0], date(2026, 12, 5))
        self.assertEqual(A.sales_orders([base])[0][0], date(2026, 12, 1))

    def test_an_order_value_beats_the_quotation_value(self):
        r = {"Status": "Converted", "Inquiry no": "1", "Order value": "70,000", "Quotation value": "80000"}
        self.assertEqual(A.sales_orders([r])[0][5], Decimal("70000"))
        r.pop("Order value")
        self.assertEqual(A.sales_orders([r])[0][5], Decimal("80000"))

    def test_quotations_sent_include_decided_ones_and_exclude_unquoted(self):
        rows = A.quotations_sent(ROWS)
        self.assertEqual(sorted(r[3][-1] for r in rows), ["1", "2", "3", "4", "7"])
        self.assertEqual([r[5] for r in rows if r[3].endswith("0004")], ["Quoted"])

    def test_a_row_with_no_date_sorts_last_and_is_kept(self):
        rows = A.quotations_sent([{"Quotation no": "Q", "Inquiry no": "9", "Quotation value": "5"},
                                  {"Quotation no": "Q2", "Inquiry no": "8", "Quotation date": "01-12-2026", "Quotation value": "5"}])
        self.assertEqual([r[2] for r in rows], ["Q2", "Q"])

    def test_pending_bills_are_only_unpaid_ones_by_due_date(self):
        rows = A.invoices_pending(book())
        self.assertEqual([r[2] for r in rows], ["B2", "B3"])
        self.assertEqual(rows[1][5], Decimal("250.50"))
        self.assertEqual(A.invoices_pending(None), [])


class TheFile(unittest.TestCase):
    def test_three_sheets_a_note_real_dates_and_numbers(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "a.xlsx")
        A.to_excel(ROWS, book(), path, today=TODAY)
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames, ["Sales orders", "Quotations sent", "Invoices pending", "Read me"])
        so = wb["Sales orders"]
        self.assertEqual([c.value for c in so[1]][:3], ["Date", "Party name", "Customer PO no"])
        self.assertIsInstance(so["A3"].value, datetime)
        self.assertEqual(so["A3"].number_format, "dd-mm-yyyy")
        self.assertEqual(so["F3"].value, 90000.0)
        self.assertEqual(so["F3"].number_format, "#,##0.00")
        self.assertIn("including GST", wb["Read me"]["A1"].value)
        self.assertIn("Nothing here was sent to Tally", wb["Read me"]["A1"].value)
        self.assertEqual(wb["Invoices pending"]["F3"].value, 250.5)

    def test_the_period_limits_orders_but_not_pending_bills(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "a.xlsx")
        A.to_excel(ROWS, book(), path, key="30", today=TODAY)
        wb = load_workbook(path)
        self.assertEqual(wb["Sales orders"].max_row, 2)                      # the April order is out
        self.assertEqual(wb["Invoices pending"].max_row, 3)

    def test_no_book_no_pending_rows_but_the_sheet_is_there(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "a.xlsx")
        A.to_excel([], None, path)
        wb = load_workbook(path)
        self.assertEqual(wb["Invoices pending"].max_row, 1)


class TheButton(unittest.TestCase):
    def test_reports_can_save_for_the_accountant(self):
        d = ReportsDialog(list(ROWS), {}, "", today=TODAY)
        self.addCleanup(d.deleteLater)
        out = os.path.join(tempfile.mkdtemp(), "acc")
        with mock.patch.object(d, "_ask_path", return_value=out), mock.patch("addons.inquiry.reports_dialog.C.show_toast"):
            d._save_for_accountant()
        self.assertTrue(os.path.getsize(out + ".xlsx") > 1000)

    def test_cancel_writes_nothing(self):
        d = ReportsDialog(list(ROWS), {}, "", today=TODAY)
        self.addCleanup(d.deleteLater)
        with mock.patch.object(d, "_ask_path", return_value=""), mock.patch.object(A, "to_excel") as write:
            d._save_for_accountant()
        write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
