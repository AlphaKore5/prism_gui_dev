"""Inquiry: Reports (competitor gap G15, 23-Dec-2026).

Adds up the register and the invoices: win rate, by customer, by person, why we lost, who has waited longest, who pays late. Pinned on a small book whose
figures can be checked by hand: the definitions (win rate counts decided inquiries only), the period filter, Decimal money, the optional tables, the window and the
Excel file. Nothing is written back to the register. No network, no real ~/.prism."""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import receivables as RC  # noqa: E402
from addons.inquiry import reports as R  # noqa: E402
from addons.inquiry.reports_dialog import ReportsDialog  # noqa: E402
from test_inquiry_board import cfg_for  # noqa: E402

_app = QApplication.instance() or QApplication([])
TODAY = date(2026, 12, 23)
_REAL_SAVE = CB.config.save


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


def row(no, customer, status, received, **kw):
    r = {"Inquiry no": f"INQ/26-27/{no:04d}", "Customer": customer, "Status": status, "Date received": received}
    r.update(kw)
    return r


ROWS = [
    row(1, "Shakti", "Converted", "01-12-2026", **{"Quotation no": "Q1", "Quotation date": "03-12-2026", "Quotation value": "1,00,000", "Order value": "90,000.00", "Assigned to": "Priya"}),
    row(2, "Shakti", "Not converted", "05-12-2026", **{"Quotation no": "Q2", "Quotation date": "05-12-2026", "Quotation value": "50000", "Reason if lost": "Price", "Assigned to": "Priya"}),
    row(3, "Acme", "Not converted", "06-12-2026", **{"Quotation date": "09-12-2026", "Quotation value": "20000", "Reason if lost": "Price", "Assigned to": "Ketan"}),
    row(4, "Acme", "Quoted", "10-12-2026", **{"Quotation no": "Q4", "Quotation date": "12-12-2026", "Quotation value": "30000"}),
    row(5, "Beta", "New", "10-12-2026", **{"Product asked": "chairs"}),
    row(6, "Beta", "New", "20-12-2026"),
    row(7, "Old Co", "Converted", "10-04-2026", **{"Quotation date": "20-04-2026", "Quotation value": "10000"}),
    row(8, "Acme", "Not converted", "01-11-2026", **{"Reason if lost": ""}),
]


def table(tables, title):
    return next(t for t in tables if t.title == title)


class TheDefinitions(unittest.TestCase):
    def setUp(self):
        self.rows = copy.deepcopy(ROWS)

    def test_overview(self):
        o = dict(map(tuple, R.overview(self.rows).rows))
        self.assertEqual((o["Inquiries"], o["Quoted"], o["Won"], o["Lost"], o["Still open"]), (8, 5, 2, 3, 3))
        self.assertEqual(o["Win rate"], Decimal(2) / Decimal(5))
        self.assertEqual(o["Quoted value"], Decimal("210000"))                       # 100000 + 50000 + 20000 + 30000 + 10000
        self.assertEqual(o["Won value"], Decimal("100000"))                          # order value 90000 + quotation value 10000

    def test_average_days_to_quote_skips_what_cannot_be_read(self):
        o = dict(map(tuple, R.overview(self.rows).rows))
        self.assertEqual(float(o["Average days to quote"]), 3.4)                     # (2 + 0 + 3 + 2 + 10) / 5; row 8 has no quotation date

    def test_a_win_rate_with_nothing_decided_is_blank(self):
        o = dict(map(tuple, R.overview([row(1, "A", "New", "01-12-2026")]).rows))
        self.assertEqual(o["Win rate"], "")

    def test_by_customer(self):
        t = R.by_customer(self.rows)
        by = {r[0]: r for r in t.rows}
        self.assertEqual(by["Shakti"][1:6], [2, 2, 1, 1, Decimal("0.5")])
        self.assertEqual((by["Shakti"][6], by["Shakti"][7]), (Decimal("150000"), Decimal("90000")))
        self.assertEqual(by["Acme"][1:5], [3, 2, 0, 2])
        self.assertEqual(by["Beta"][5], "")
        self.assertEqual([r[0] for r in t.rows][:2], ["Shakti", "Old Co"])           # best won value first

    def test_an_inquiry_with_no_customer_is_listed_by_its_address_or_a_placeholder(self):
        t = R.by_customer([row(1, "", "New", "01-12-2026", Email="x@y.in"), row(2, "", "New", "01-12-2026")])
        self.assertEqual(sorted(r[0] for r in t.rows), ["(no name)", "x@y.in"])

    def test_why_we_lost(self):
        t = R.why_lost(self.rows)
        self.assertEqual(t.rows, [["Price", 2, Decimal("70000")], ["(no reason written)", 1, Decimal("0")]])

    def test_waiting_longest_is_open_and_unquoted_oldest_first(self):
        t = R.waiting_longest(self.rows, TODAY)
        self.assertEqual([r[0] for r in t.rows], ["INQ/26-27/0005", "INQ/26-27/0006"])
        self.assertEqual([r[3] for r in t.rows], [13, 3])

    def test_waiting_is_capped(self):
        many = [row(i, f"C{i}", "New", "01-12-2026") for i in range(1, 60)]
        self.assertEqual(len(R.waiting_longest(many, TODAY).rows), R.WAITING_TOP)

    def test_by_person_needs_a_team_or_an_assignment(self):
        self.assertIsNone(R.by_person([row(1, "A", "New", "01-12-2026")], {}))
        t = R.by_person(self.rows, {})
        by = {r[0]: r for r in t.rows}
        self.assertEqual(by["Priya"][1:6], [2, 2, 1, 1, Decimal("0.5")])
        self.assertEqual(by["Ketan"][3:5], [0, 1])
        self.assertIn("(not given to anyone)", by)

    def test_by_person_lists_team_members_with_nothing_yet(self):
        cfg = {"inquiry": {"team": {"members": ["Priya", "Dev"], "me": ""}}}
        by = {r[0]: r for r in R.by_person(self.rows, cfg).rows}
        self.assertEqual(by["Dev"][1], 0)


class ThePeriod(unittest.TestCase):
    def test_all_time_keeps_everything(self):
        self.assertEqual(len(R.in_period(ROWS, "all", TODAY)), 8)

    def test_this_financial_year_starts_in_april(self):
        self.assertEqual(R.period_start("fy", date(2026, 12, 23)), date(2026, 4, 1))
        self.assertEqual(R.period_start("fy", date(2027, 2, 1)), date(2026, 4, 1))
        self.assertEqual(len(R.in_period(ROWS, "fy", TODAY)), 8)

    def test_the_last_n_days(self):
        kept = [r["Inquiry no"][-1] for r in R.in_period(ROWS, "30", TODAY)]
        self.assertEqual(kept, ["1", "2", "3", "4", "5", "6"])                         # 7 (April) and 8 (1 Nov) are older than 30 days
        self.assertEqual(len(R.in_period(ROWS, "90", TODAY)), 7)

    def test_a_row_with_no_readable_date_is_never_dropped_silently(self):
        self.assertEqual(len(R.in_period([row(1, "A", "New", "garbage")], "30", TODAY)), 1)


class ThePayers(unittest.TestCase):
    def book(self):
        b = RC.Book()
        b.invoices = [
            RC.Invoice("Shakti", "B1", Decimal(1000), Decimal(0), date(2026, 11, 1), date(2026, 12, 1), paid_on=date(2026, 11, 21)),
            RC.Invoice("Shakti", "B2", Decimal(2000), Decimal(2000), date(2026, 11, 20), date(2026, 12, 5)),
            RC.Invoice("Acme", "B3", Decimal(500), Decimal(500), date(2026, 12, 20), date(2027, 1, 20)),
        ]
        return b

    def test_nothing_without_invoices(self):
        self.assertIsNone(R.who_pays_late(None, TODAY))
        self.assertIsNone(R.who_pays_late(RC.Book(), TODAY))

    def test_days_to_pay_owed_and_overdue(self):
        t = R.who_pays_late(self.book(), TODAY)
        by = {r[0]: r for r in t.rows}
        self.assertEqual(by["Shakti"][1:], [2, 1, Decimal(20), Decimal(2000), Decimal(2000)])
        self.assertEqual(by["Acme"][1:], [1, 0, "", Decimal(500), Decimal(0)])
        self.assertEqual(t.rows[0][0], "Shakti")                                         # most overdue first

    def test_build_adds_it_only_with_a_book(self):
        titles = [t.title for t in R.build(ROWS, book=self.book(), today=TODAY)]
        self.assertEqual(titles, ["Overview", "By customer", "By person", "Why we lost", "Waiting longest", "Who pays late"])
        self.assertNotIn("Who pays late", [t.title for t in R.build(ROWS, today=TODAY)])


class TheExcel(unittest.TestCase):
    def test_a_sheet_per_table_with_numbers_as_numbers(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "r.xlsx")
        R.to_excel(R.build(ROWS, today=TODAY), path)
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames[:2], ["Overview", "By customer"])
        sheet = wb["By customer"]
        self.assertEqual([c.value for c in sheet[1]][:3], ["Customer", "Inquiries", "Quoted"])
        self.assertEqual(sheet["A2"].value, "Shakti")
        self.assertEqual(sheet["H2"].value, 90000.0)
        self.assertEqual(sheet["H2"].number_format, "#,##0.00")
        self.assertEqual(sheet["F2"].number_format, "0%")
        ov = wb["Overview"]
        win = next(r for r in ov.iter_rows(min_row=2) if r[0].value == "Win rate")
        self.assertAlmostEqual(win[1].value, 0.4)
        self.assertEqual(win[1].number_format, "0%")

    def test_an_empty_book_still_makes_a_file(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "e.xlsx")
        R.to_excel(R.build([], today=TODAY), path)
        self.assertIn("Overview", load_workbook(path).sheetnames)


class TheWindow(unittest.TestCase):
    def make(self, rows=ROWS, **kw):
        d = ReportsDialog(copy.deepcopy(rows), kw.get("cfg"), kw.get("folder", ""), today=TODAY)
        self.addCleanup(d.deleteLater)
        return d

    def test_one_tab_per_table_with_figures_in_rupees(self):
        d = self.make()
        self.assertEqual([d.tabs.tabText(i) for i in range(d.tabs.count())][:3], ["Overview", "By customer", "By person"])
        widget = d.tabs.widget(1)
        self.assertEqual(widget.item(0, 0).text(), "Shakti")
        self.assertEqual(widget.item(0, 5).text(), "50%")
        self.assertEqual(widget.item(0, 7).text(), "₹90,000.00")

    def test_the_overview_reads_in_words_and_rupees(self):
        d = self.make()
        ov = d.tabs.widget(0)
        cells = {ov.item(r, 0).text(): ov.item(r, 1).text() for r in range(ov.rowCount())}
        self.assertEqual((cells["Win rate"], cells["Inquiries"], cells["Won value"]), ("40%", "8", "₹1,00,000.00"))

    def test_changing_the_period_changes_the_figures_and_keeps_the_tab(self):
        d = self.make()
        d.tabs.setCurrentIndex(1)
        d.period.setCurrentIndex(d.period.findData("30"))
        self.assertEqual(d.tabs.currentIndex(), 1)
        names = [d.tabs.widget(1).item(r, 0).text() for r in range(d.tabs.widget(1).rowCount())]
        self.assertNotIn("Old Co", names)

    def test_it_is_read_only(self):
        d = self.make()
        from PySide6.QtWidgets import QAbstractItemView
        self.assertEqual(d.tabs.widget(0).editTriggers(), QAbstractItemView.NoEditTriggers)

    def test_save_as_excel_writes_the_file_the_owner_chose(self):
        d = self.make()
        out = os.path.join(tempfile.mkdtemp(), "mine")
        with mock.patch.object(d, "_ask_path", return_value=out), mock.patch("addons.inquiry.reports_dialog.C.show_toast"):
            d._save()
        self.assertTrue(os.path.getsize(out + ".xlsx") > 1000)

    def test_cancelling_the_file_dialog_writes_nothing(self):
        d = self.make()
        with mock.patch.object(d, "_ask_path", return_value=""), mock.patch.object(R, "to_excel") as write:
            d._save()
        write.assert_not_called()

    def test_an_empty_register_still_opens(self):
        d = self.make(rows=[])
        self.assertGreaterEqual(d.tabs.count(), 4)

    def test_the_menu_action_opens_it_over_the_registers_rows_and_never_changes_them(self):
        folder = tempfile.mkdtemp()
        register.save([register.blank_row() | {"Inquiry no": "INQ/26-27/0001", "Customer": "Z", "Status": "New", "Date received": "20-12-2026"}],
                      mailflow.Paths(folder).register_csv)
        main = UI.InquiryDialog(cfg_for(folder))
        main.show_view("pipeline")
        before = copy.deepcopy(main._register_rows)
        with mock.patch("addons.inquiry.reports_dialog.ReportsDialog.exec", return_value=0) as run:
            main._open_reports()
        run.assert_called_once()
        self.assertEqual(main._register_rows, before)


if __name__ == "__main__":
    unittest.main()
