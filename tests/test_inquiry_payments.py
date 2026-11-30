"""Inquiry — Payments (receivables.py, payments_page.py): invoices after the order, Tally's Bills Receivable import, ageing,
Call today, the reminder wording, and the rule that a paid invoice is never reminded."""
from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import drawer as DRAWER  # noqa: E402
from addons.inquiry import board as BOARD  # noqa: E402
from addons.inquiry import receivables as R  # noqa: E402
from addons.inquiry import payments_page as PP  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save
TODAY = date(2026, 11, 30)


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


def cfg_for(folder: str) -> dict:
    inquiry = {"account": {}, "accounts": [], "folder": folder, "rate_list": "", "cost_sheet": "", "company": "Acme",
               "signature": "Sales", "terms": {"gst_percent": 18}, "followup_days": 2, "max_reminders": 3,
               "local_only": True, "auto_minutes": 0,
               "knowledge": {"own_domains": [], "customers": [], "vendors": [], "learned": {}}, "state": {},
               "profile": {"upi_id": "acme@okhdfc", "bank_name": "HDFC Bank", "account_no": "5010001",
                           "ifsc": "HDFC0000001"}}
    return {"api_key": "", "inquiry": inquiry}


def won_row(no: int = 10) -> dict:
    r = register.blank_row()
    r.update({"Inquiry no": f"INQ/26-27/{no:04d}", "Customer": "Shree Ganesh Springs Pvt. Ltd.",
              "Email": "accounts@sgs.example", "Product asked": "Springs", "Date received": "10-10-2026",
              "Status": "Converted", "Quotation no": "QTN/26-27/0101", "Quotation value": "125000",
              "PO number": "PO-9", "Order value": "90000"})
    return r


def tally_xlsx(folder: str, rows: list, two_line_header: bool = True) -> str:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Acme Industries"])
    ws.append(["Bills Receivable"])
    ws.append(["1-Apr-2026 to 30-Nov-2026"])
    if two_line_header:
        ws.append(["Date", "Ref. No.", "Party's Name", "Pending", "Due on", "Overdue"])
        ws.append([None, None, None, "Amount", None, "by days"])
    else:
        ws.append(["Date", "Ref. No.", "Party's Name", "Opening Amount", "Pending Amount", "Due on", "Overdue by days"])
    for r in rows:
        ws.append(r)
    path = os.path.join(folder, "bills.xlsx")
    wb.save(path)
    return path


BILLS = [
    ["1-Sep-26", "INV/26-27/0012", "Shree Ganesh Springs Pvt. Ltd.", "1,25,000.00 Dr", "1-Oct-26", 60],
    ["15-Oct-26", "INV/26-27/0020", "Patel Engg", "40,000.00 Dr", "14-Nov-26", 16],
    ["20-Nov-26", "INV/26-27/0031", "Patel Engg", "10,000.00 Dr", "20-Dec-26", ""],
    ["15-Oct-26", "ADV-1", "Patel Engg", "5,000.00 Cr", "", ""],
    [None, None, "Grand Total", "1,70,000.00 Dr", None, None],
]


class Readers(unittest.TestCase):
    def test_money_reads_tally_and_people(self):
        self.assertEqual(R.money("1,25,000.00 Dr"), Decimal("125000.00"))
        self.assertEqual(R.money("5,000.00 Cr"), Decimal("-5000.00"))
        self.assertEqual(R.money("Rs. 1,000/-"), Decimal("1000"))
        self.assertEqual(R.money("(500)"), Decimal("-500"))
        self.assertEqual(R.money("junk"), Decimal("0"))

    def test_dates(self):
        self.assertEqual(R.parse_date("1-Apr-26"), date(2026, 4, 1))
        self.assertEqual(R.parse_date("01-04-2026"), date(2026, 4, 1))
        self.assertEqual(R.parse_date("2026-04-01"), date(2026, 4, 1))
        self.assertIsNone(R.parse_date("soon"))

    def test_rupees_in_lakh_grouping(self):
        self.assertEqual(R.rupees("12345678.5"), "Rs. 1,23,45,678.50")
        self.assertEqual(R.rupees("999"), "Rs. 999.00")

    def test_party_key_forgives_ms_and_ltd(self):
        self.assertEqual(R.party_key("M/s. Shree Ganesh Springs Pvt. Ltd."), R.party_key("shree ganesh springs"))


class TallyImport(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_reads_title_lines_two_line_header_dr_cr_and_totals(self):
        bills, notes = R.read_tally(tally_xlsx(self.folder, BILLS))
        self.assertEqual([b.ref_no for b in bills], ["INV/26-27/0012", "INV/26-27/0020", "INV/26-27/0031"])
        self.assertEqual(bills[0].pending, Decimal("125000.00"))
        self.assertEqual(bills[0].due, date(2026, 10, 1))
        self.assertTrue(any("credit" in n for n in notes))

    def test_reads_the_other_layout_with_opening_amount(self):
        rows = [["1-Sep-26", "INV-1", "Patel Engg", "50,000.00 Dr", "20,000.00 Dr", "1-Oct-26", 60]]
        bills, _ = R.read_tally(tally_xlsx(self.folder, rows, two_line_header=False))
        self.assertEqual((bills[0].amount, bills[0].pending), (Decimal("50000.00"), Decimal("20000.00")))

    def test_party_heading_with_bills_under_it_csv(self):
        path = os.path.join(self.folder, "group.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Particulars", "Date", "Ref No", "Pending Amount", "Due Date"])
            w.writerow(["Patel Engg", "", "", "", ""])
            w.writerow(["", "15-10-2026", "INV-20", "40000", "14-11-2026"])
            w.writerow(["", "20-11-2026", "INV-31", "10000", "20-12-2026"])
            w.writerow(["", "", "", "50000", ""])
        bills, _ = R.read_tally(path)
        self.assertEqual([(b.party, b.ref_no) for b in bills], [("Patel Engg", "INV-20"), ("Patel Engg", "INV-31")])

    def test_one_ledger_and_xls_and_junk_are_explained(self):
        path = os.path.join(self.folder, "ledger.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([["Date", "Ref No", "Pending Amount"], ["1-10-2026", "INV-1", "100"]])
        with self.assertRaises(R.ReadError) as e:
            R.read_tally(path)
        self.assertIn("Party", str(e.exception))
        with self.assertRaises(R.ReadError):
            R.read_tally(os.path.join(self.folder, "old.xls"))
        junk = os.path.join(self.folder, "junk.csv")
        with open(junk, "w", encoding="utf-8") as fh:
            fh.write("a,b\n1,2\n")
        with self.assertRaises(R.ReadError):
            R.read_tally(junk)

    def test_plan_then_apply_part_paid_and_gone_needs_consent(self):
        book = R.Book()
        bills, _ = R.read_tally(tally_xlsx(self.folder, BILLS))
        R.apply_tally(book, R.plan_tally(book, bills), mark_gone_paid=True, today=TODAY)
        self.assertEqual(len(book.open_invoices()), 3)
        later = [b for b in bills if b.ref_no != "INV/26-27/0020"]
        later[0].pending = Decimal("25000")
        plan = R.plan_tally(book, later)
        self.assertEqual((len(plan.part_paid), len(plan.gone), plan.unchanged), (1, 1, 1))
        R.apply_tally(book, plan, mark_gone_paid=False, today=TODAY)          # owner said "leave them"
        gone = book.by_key(R.party_key("Patel Engg") + "|INV/26-27/0020")
        self.assertTrue(gone.is_open)
        sgs = book.by_key(R.party_key("Shree Ganesh Springs") + "|INV/26-27/0012")
        self.assertEqual(sgs.pending, Decimal("25000"))
        self.assertEqual(sgs.payments[-1]["source"], "tally")
        R.apply_tally(book, R.plan_tally(book, later), mark_gone_paid=True, today=TODAY)
        self.assertFalse(gone.is_open)
        self.assertEqual(gone.paid_on, TODAY)

    def test_tally_wins_over_a_hand_entry(self):
        book = R.Book()
        R.add_invoice(book, party="Patel Engineering", ref_no="INV/26-27/0020", amount="45000", on=date(2026, 10, 15),
                      credit_days=30, today=TODAY)
        bills, _ = R.read_tally(tally_xlsx(self.folder, BILLS))
        R.apply_tally(book, R.plan_tally(book, bills), mark_gone_paid=False, today=TODAY)
        inv = book.by_key(R.party_key("Patel Engg") + "|INV/26-27/0020")
        self.assertIsNotNone(inv)
        # "Patel Engineering" and "Patel Engg" are different keys — no silent merge of different spellings.
        hand = book.by_key(R.party_key("Patel Engineering") + "|INV/26-27/0020")
        self.assertEqual(hand.source, "hand")
        same = R.Book()
        R.add_invoice(same, party="Patel Engg", ref_no="inv/26-27/0020", amount="45000", on=date(2026, 10, 15),
                      credit_days=30, today=TODAY)
        R.apply_tally(same, R.plan_tally(same, bills), mark_gone_paid=False, today=TODAY)
        one = [i for i in same.invoices if i.ref_no.upper() == "INV/26-27/0020"]
        self.assertEqual(len(one), 1)
        self.assertEqual((one[0].source, one[0].pending), ("tally", Decimal("40000.00")))

    def test_email_comes_from_the_register(self):
        book = R.Book()
        bills, _ = R.read_tally(tally_xlsx(self.folder, BILLS))
        R.apply_tally(book, R.plan_tally(book, bills), mark_gone_paid=False, today=TODAY,
                      register_rows=[won_row()])
        sgs = book.by_key(R.party_key("Shree Ganesh Springs") + "|INV/26-27/0012")
        self.assertEqual(sgs.email, "accounts@sgs.example")


class Book(unittest.TestCase):
    def test_save_load_roundtrip_and_damaged_file_is_not_overwritten(self):
        folder = tempfile.mkdtemp()
        book = R.Book()
        inv = R.add_invoice(book, party="A Co", ref_no="1", amount="1000", on=TODAY, credit_days=30,
                            email="a@a.example", today=TODAY)
        R.record_payment(inv, "400", TODAY, "UTR 1")
        R.save(folder, book)
        again = R.load(folder)
        self.assertEqual(again.invoices[0].pending, Decimal("600"))
        self.assertEqual(again.emails, {R.party_key("A Co"): "a@a.example"})
        with open(R.path_in(folder), "w", encoding="utf-8") as fh:
            fh.write("{broken")
        with self.assertRaises(R.ReadError):
            R.load(folder)

    def test_duplicate_and_empty_hand_entries_refused(self):
        book = R.Book()
        R.add_invoice(book, party="A Co", ref_no="INV-1", amount="10", on=TODAY, credit_days=0)
        with self.assertRaises(ValueError):
            R.add_invoice(book, party="a co", ref_no="inv-1", amount="10", on=TODAY, credit_days=0)
        with self.assertRaises(ValueError):
            R.add_invoice(book, party="A Co", ref_no="INV-2", amount="0", on=TODAY, credit_days=0)

    def test_tally_invoices_cannot_be_removed_by_hand(self):
        book = R.Book(invoices=[R.Invoice("A", "1", Decimal(1), Decimal(1), source="tally")])
        with self.assertRaises(ValueError):
            R.remove_invoice(book, book.invoices[0])


def inv_due(days_ago: int, pending="1000", **kw) -> R.Invoice:
    return R.Invoice(party=kw.pop("party", "A Co"), ref_no=kw.pop("ref_no", "INV-1"), amount=R.money(pending),
                     pending=R.money(pending), date=TODAY - timedelta(days=days_ago + 30),
                     due=TODAY - timedelta(days=days_ago), **kw)


class AgeingAndCalls(unittest.TestCase):
    def test_buckets(self):
        book = R.Book(invoices=[inv_due(-5), inv_due(10), inv_due(45), inv_due(75), inv_due(120),
                                inv_due(200, pending="0")])
        out = R.ageing(book, TODAY)
        self.assertEqual({k: n for k, (_a, n) in out.items()},
                         {"not_due": 1, "0_30": 1, "31_60": 1, "61_90": 1, "90_plus": 1})

    def test_call_today(self):
        late = inv_due(40, ref_no="late")
        fresh = inv_due(5, ref_no="fresh")
        promised_past = inv_due(10, ref_no="broken", promise=TODAY - timedelta(days=1))
        promised_ahead = inv_due(60, ref_no="ahead", promise=TODAY + timedelta(days=3))
        called = inv_due(60, ref_no="called", last_call=TODAY - timedelta(days=2))
        book = R.Book(invoices=[late, fresh, promised_past, promised_ahead, called])
        self.assertEqual([i.ref_no for i, _w in R.call_today(book, TODAY)], ["late", "broken"])

    def test_paid_paused_or_promised_is_never_reminded(self):
        self.assertTrue(R.can_remind(inv_due(10, pending="0"), TODAY))
        self.assertTrue(R.can_remind(inv_due(10, paused=True), TODAY))
        self.assertTrue(R.can_remind(inv_due(10, promise=TODAY + timedelta(days=2)), TODAY))
        self.assertEqual(R.can_remind(inv_due(10), TODAY), "")


class Wording(unittest.TestCase):
    def test_ladder_by_lateness(self):
        self.assertEqual([R.ladder_step(inv_due(d), TODAY) for d in (-3, 0, 7, 20, 40)],
                         ["before", "due", "late", "firm", "final"])

    def test_final_only_after_earlier_reminders_and_how_to_pay_is_added(self):
        first, _ = R.reminder(inv_due(40), TODAY, {})
        self.assertNotIn("Final", first)
        subject, opener = R.reminder(inv_due(40, reminders=2), TODAY,
                                     cfg_for("x")["inquiry"])
        self.assertIn("Final reminder", subject)
        self.assertIn("UPI: acme@okhdfc", opener)
        self.assertIn("IFSC HDFC0000001", opener)

    def test_statement_lists_open_bills_and_receipts(self):
        book = R.Book()
        inv = R.add_invoice(book, party="A & B Co", ref_no="INV-<1>", amount="1000", on=TODAY - timedelta(days=40),
                            credit_days=30, today=TODAY)
        R.record_payment(inv, "300", TODAY, "cheque")
        html = R.statement_html(book, "A & B Co", TODAY, cfg_for("x")["inquiry"])
        self.assertIn("INV-&lt;1&gt;", html)
        self.assertIn("Rs. 700.00", html)
        self.assertIn("cheque", html)


def make_dialog(rows=()):
    folder = tempfile.mkdtemp()
    register.save([dict(r) for r in rows], mailflow.Paths(folder).register_csv)
    return UI.InquiryDialog(cfg_for(folder)), folder


class PaymentsView(unittest.TestCase):
    def test_fourth_view_starts_empty_and_adds_an_invoice(self):
        dialog, folder = make_dialog()
        dialog.show_view("payments")
        page = dialog.payments
        self.assertIs(dialog.views.currentWidget(), page)
        self.assertEqual(page.stack.currentIndex(), 0)
        self.assertFalse(dialog.board_search.isVisible())

        def fill(d):
            d.party.setEditText("A Co")
            d.ref.setText("INV-7")
            d.on.setDate(QDate(2026, 10, 1))
            d.amount.setText("5000")
            d.credit.setValue(15)
            d.email.setText("a@a.example")
            return True
        page._run = fill
        inv = page.add_invoice()
        self.assertEqual(inv.due, date(2026, 10, 16))
        self.assertEqual(page.stack.currentIndex(), 1)
        self.assertEqual(page.table.rowCount(), 1)
        self.assertTrue(os.path.exists(R.path_in(folder)))
        self.assertIs(page.current().id, inv.id)

    def test_remind_now_goes_through_the_letter_window_and_counts(self):
        dialog, folder = make_dialog()
        book = R.Book(invoices=[inv_due(20, party="A Co", email="a@a.example")])
        R.save(folder, book)
        dialog.show_view("payments")
        page = dialog.payments
        page.today = TODAY
        page._fill()
        calls = []
        dialog._letter = lambda row, subject, opener, **kw: calls.append((row, subject, opener, kw)) or True
        with mock.patch.object(page, "statement_pdf", return_value=os.path.join(folder, "s.pdf")):
            page.remind_now()
        row, subject, opener, kw = calls[0]
        self.assertEqual(row["Email"], "a@a.example")
        self.assertIn("20 days overdue", subject)
        self.assertEqual(kw["kind"], "payment")
        self.assertEqual(kw["files"], [os.path.join(folder, "s.pdf")])       # 15+ days late: statement attached
        kw["on_sent"](row)
        self.assertEqual(R.load(folder).invoices[0].reminders, 1)

    def test_a_paid_invoice_never_reaches_the_letter_window(self):
        dialog, folder = make_dialog()
        R.save(folder, R.Book(invoices=[inv_due(20, pending="0", email="a@a.example")]))
        dialog.show_view("payments")
        page = dialog.payments
        page.set_filter("paid")
        dialog._letter = mock.Mock()
        page._tell = mock.Mock()
        page.remind_now()
        dialog._letter.assert_not_called()
        self.assertFalse(page.btn["remind"].isEnabled())

    def test_import_from_tally_asks_about_gone_bills(self):
        dialog, folder = make_dialog([won_row()])
        dialog.show_view("payments")
        page = dialog.payments
        path = tally_xlsx(tempfile.mkdtemp(), BILLS)
        page._ask_open_path = lambda: path
        asked = []
        page._ask_import = lambda summary, gone: asked.append((summary, gone)) or "keep"
        page.import_tally()
        self.assertEqual(len(R.load(folder).open_invoices()), 3)
        page._ask_open_path = lambda: tally_xlsx(tempfile.mkdtemp(), BILLS[:1])
        page.import_tally()
        self.assertEqual(asked[-1][1], 2)
        self.assertEqual(len(R.load(folder).open_invoices()), 3)               # "keep": nothing marked paid
        emails = {i.party: i.email for i in R.load(folder).invoices}
        self.assertEqual(emails["Shree Ganesh Springs Pvt. Ltd."], "accounts@sgs.example")

    def test_record_payment_promise_and_call(self):
        dialog, folder = make_dialog()
        R.save(folder, R.Book(invoices=[inv_due(40, email="a@a.example")]))
        dialog.show_view("payments")
        page = dialog.payments
        page.today = TODAY
        page._fill()

        def pay(d):
            d.amount.setText("400")
            return True
        page._run = pay
        page.record_payment()
        self.assertEqual(R.load(folder).invoices[0].pending, Decimal("600"))

        def promise(d):
            d.by.setDate(QDate(2026, 12, 5))
            return True
        page._run = promise
        page.promise()
        self.assertEqual(R.load(folder).invoices[0].promise, date(2026, 12, 5))
        self.assertFalse(page.btn["remind"].isEnabled())
        page.toggle_pause()
        self.assertTrue(R.load(folder).invoices[0].paused)

    def test_statement_pdf_is_written(self):
        dialog, folder = make_dialog()
        R.save(folder, R.Book(invoices=[inv_due(40, email="a@a.example")]))
        dialog.show_view("payments")
        out = dialog.payments.statement_pdf("A Co", os.path.join(folder, "st.pdf"))
        self.assertTrue(out and os.path.getsize(out) > 0)

    def test_won_card_offers_add_the_invoice_prefilled(self):
        p = BOARD.pipeline({})
        acts = DRAWER.drawer_actions("won", "", won_row(), p)
        self.assertIn("invoice", acts["secondary"])
        dialog, folder = make_dialog([won_row()])
        seen = {}

        def fill(d):
            seen.update(party=d.party.currentText(), amount=d.amount.text(), email=d.email.text())
            d.ref.setText("INV-90")
            return True
        dialog.payments._run = fill
        row = dialog._register_rows[0]
        dialog.act_on(row, "invoice")
        self.assertEqual(seen, {"party": "Shree Ganesh Springs Pvt. Ltd.", "amount": "90000",
                                "email": "accounts@sgs.example"})
        saved = R.load(folder).invoices[0]
        self.assertEqual((saved.inquiry_no, saved.amount), ("INQ/26-27/0010", Decimal("90000")))
        self.assertIs(dialog.views.currentWidget(), dialog.payments)


if __name__ == "__main__":
    unittest.main()
