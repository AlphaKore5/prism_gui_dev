"""Calling (27-Dec-2026): the shared call history (call_log.py), the two windows (dialogs/call_dialog.py), and the Call buttons in Leads
and Inquiry. No test ever hands a number to the computer's calling app: `_dial` is replaced everywhere below."""
from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import call_log  # noqa: E402
from dialogs import call_dialog as CD  # noqa: E402

_app = QApplication.instance() or QApplication([])
TODAY = date(2026, 12, 27)


def _note(outcome="spoke", number="+919825011111", when="2026-12-27T11:00", **kw):
    return call_log.record(number=number, outcome=outcome, now=dt.datetime.fromisoformat(when), **kw)


class TheHistory(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        patch = mock.patch.object(call_log, "DEFAULT_DIR", self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_first_number_in_a_cell_is_the_one_dialled(self):
        self.assertEqual(call_log.dial_number("+91 98250 11111"), "+919825011111")
        self.assertEqual(call_log.dial_number("98250 11111 / 079-2345 6789"), "9825011111")
        self.assertEqual(call_log.dial_number("(079) 2345-6789"), "07923456789")
        for nothing in ("", None, "call the office", "12"):
            self.assertEqual(call_log.dial_number(nothing), "")

    def test_newest_first_and_the_same_phone_however_it_is_written(self):
        _note(name="Asha", when="2026-12-26T10:00")
        _note(name="Mia", number="+4915112345678")
        self.assertEqual([e["name"] for e in call_log.load()], ["Mia", "Asha"])
        self.assertTrue(call_log.same_number("+91 98250 11111", "09825011111"))
        self.assertFalse(call_log.same_number("", ""))

    def test_reaching_them_or_setting_a_new_date_closes_the_earlier_call_back(self):
        _note("no_answer", follow_up="2026-12-28")
        _note("busy")                                            # nothing decided: the call back stands
        self.assertEqual([e["follow_up"] for e in call_log.to_call_back(call_log.load())], ["2026-12-28"])
        _note("no_answer", number="09825011111", follow_up="2026-12-30")
        self.assertEqual([e["follow_up"] for e in call_log.to_call_back(call_log.load())], ["2026-12-30"])
        _note("spoke")
        self.assertEqual(call_log.to_call_back(call_log.load()), [])

    def test_a_call_back_can_be_ticked_off_once(self):
        entry = _note("no_answer", follow_up="2026-12-28")
        self.assertTrue(call_log.close_follow_up("", entry["id"]))
        self.assertFalse(call_log.close_follow_up("", entry["id"]))

    def test_a_damaged_file_is_kept_aside_and_a_newer_one_is_left_alone(self):
        with open(call_log.path(), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(call_log.load(), [])
        _note()
        self.assertEqual(len(call_log.load()), 1)
        self.assertTrue([n for n in os.listdir(self.folder) if n.startswith("calls.damaged-")])
        with open(call_log.path(), "w", encoding="utf-8") as f:
            f.write('{"schema": 99, "calls": []}')
        with self.assertRaises(call_log.CallLogError):
            _note()

    def test_an_outcome_nobody_offered_is_refused(self):
        with self.assertRaises(ValueError):
            _note("maybe")


class TheWindows(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(call_log, "DEFAULT_DIR", tempfile.mkdtemp())
        patch.start()
        self.addCleanup(patch.stop)
        self.dialled = []
        patch = mock.patch.object(CD, "_dial", self.dialled.append)
        patch.start()
        self.addCleanup(patch.stop)

    def test_nothing_to_dial_opens_nothing(self):
        self.assertIsNone(CD.start_call(None, number="ask at the desk"))
        self.assertEqual(self.dialled, [])

    def test_calling_dials_then_saves_what_was_said(self):
        saved = []
        window = CD.start_call(None, number="+91 98250 11111", name="Asha Rao", company="Acme", source="leads", on_saved=saved.append)
        self.assertEqual(self.dialled, ["+919825011111"])
        self.assertFalse(window.isModal())
        window.outcome.set_current("no_answer")
        window.when.set_current("3")
        window.note.setPlainText("asked for the price list")
        window.save()
        entry = call_log.load()[0]
        self.assertEqual((entry["outcome"], entry["follow_up"]), ("no_answer", (date.today() + timedelta(days=3)).isoformat()))
        self.assertEqual(saved, [entry])
        self.assertIn("No answer · call back ", CD.summary(entry))
        self.assertTrue(CD.summary(entry).endswith("— asked for the price list"))

    def test_a_chosen_date_and_no_date(self):
        window = CD.CallDialog(number="9825011111", today=TODAY)
        self.assertEqual(window.follow_up(), "")
        window.when.set_current("pick")
        self.assertEqual(window.follow_up(), "2026-12-29")

    def test_i_didnt_call_records_nothing(self):
        window = CD.start_call(None, number="9825011111")
        window.reject()
        self.assertEqual(call_log.load(), [])

    def test_a_history_that_cannot_be_written_says_so_and_stays_open(self):
        window = CD.CallDialog(number="9825011111")
        with mock.patch.object(call_log, "record", side_effect=call_log.CallLogError("Disk is full.")):
            window.save()
        self.assertEqual(window.error.text(), "Disk is full.")

    def test_the_history_window_lists_filters_and_ticks_off(self):
        _note("spoke", name="Mia", when="2026-12-26T09:00", source="leads")
        _note("no_answer", number="+919900000000", name="Asha", company="Acme", source="inquiry", follow_up="2026-12-28")
        window = CD.CallHistoryDialog(today=TODAY)
        self.assertEqual(window.list.count(), 2)
        self.assertIn("Asha · Acme", window.list.item(0).text())
        self.assertIn("call back tomorrow", window.list.item(0).text())
        window.tabs._pick("back")
        self.assertEqual(window.list.count(), 1)
        self.assertTrue(window.done_btn.isEnabled())
        window.mark_done()
        self.assertEqual(window.list.count(), 0)
        self.assertEqual(window.empty.text(), "Nobody is waiting for a call back.")

    def test_call_again_dials_the_same_number(self):
        _note("busy", name="Mia", source="leads")
        window = CD.CallHistoryDialog(today=TODAY)
        window.call_again()
        self.assertEqual(self.dialled, ["+919825011111"])


class FromLeads(unittest.TestCase):
    def setUp(self):
        from addons.leads import contacts as CT, workbench as WB
        from prospector.models import Lead
        self.CT = CT
        self.folder = tempfile.mkdtemp()
        patch = mock.patch.object(call_log, "DEFAULT_DIR", tempfile.mkdtemp())
        patch.start()
        self.addCleanup(patch.stop)
        for attr in ("_autosave_dir", "_sessions_dir", "_searches_dir", "_contacts_dir", "_imports_dir", "_accounts_dir", "_removed_dir"):
            patch = mock.patch.object(WB.LeadsWorkbench, attr, lambda _self: self.folder)
            patch.start()
            self.addCleanup(patch.stop)
        self.lead = Lead(name="Asha Rao", company="Acme Tooling", email="asha@acme.example", phone="+91 98250 11111")
        CT.save(self.folder, [self.lead], via="save")
        self.wb = WB.LeadsWorkbench({})
        self.wb._contacts = CT.list_contacts(self.folder)

    def _saved(self):
        return self.CT.find(self.CT.list_contacts(self.folder), self.lead)

    def test_the_call_lands_in_their_activities_and_due_today(self):
        entry = _note("no_answer", name="Asha Rao", source="leads", follow_up="2026-12-28")
        self.wb._call_noted(self.lead, entry)
        saved = self._saved()
        self.assertEqual(saved.history[-1]["kind"], "call")
        self.assertIn("No answer", saved.history[-1]["text"])
        self.assertEqual([(t["text"], t["due"], t["done"]) for t in saved.tasks], [("Call back", "2026-12-28", False)])
        self.wb._call_noted(self.lead, _note("spoke", source="leads"))
        self.assertEqual([t["done"] for t in self._saved().tasks], [True])

    def test_the_person_panels_button_asks_the_workbench(self):
        with mock.patch("dialogs.call_dialog.start_call") as start:
            self.wb._panel_call(self.lead)
        self.assertEqual(start.call_args.kwargs["number"], "+91 98250 11111")
        self.assertEqual(start.call_args.kwargs["source"], "leads")

    def test_a_company_call_lands_in_the_companys_activities(self):
        from addons.leads import accounts as AC
        AC.save(self.folder, [{"name": "Acme Tooling", "phone": "079 2345 6789"}], via="import")
        self.wb._reload_accounts()
        self.wb._rebuild_pool()
        control = self.wb._companies
        control.on_shown()
        company = next(c for c in control._pool if c.name == "Acme Tooling")
        control._call_noted(company, _note("spoke", number="07923456789", source="leads"))
        account = next(a for a in AC.list_accounts(self.folder) if a.name == "Acme Tooling")
        self.assertEqual(account.history[-1]["kind"], "call")


class FromInquiry(unittest.TestCase):
    def setUp(self):
        from core import mailflow, register
        from addons.inquiry import dialog as UI, receivables as R
        from test_inquiry_payments import cfg_for
        self.R = R
        patch = mock.patch.object(call_log, "DEFAULT_DIR", tempfile.mkdtemp())
        patch.start()
        self.addCleanup(patch.stop)
        folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(folder).register_csv)
        book = R.Book()
        R.add_invoice(book, party="Acme Tooling", ref_no="INV-1", amount="5000", on=TODAY - timedelta(days=60), credit_days=30)
        book.invoices[0].phone = "919825011111"
        R.save(folder, book)
        self.dialog = UI.InquiryDialog(cfg_for(folder))
        self.page = self.dialog.payments
        self.page._start_worker = lambda w: w.run()
        self.dialog.show_view("payments")
        self.page.select(self.page.book.invoices[0].id)

    def test_the_call_button_dials_the_customers_number(self):
        self.assertFalse(self.page.p_call_btn.isHidden())
        with mock.patch("dialogs.call_dialog.start_call") as start:
            self.page.call_customer()
        self.assertEqual(start.call_args.kwargs["number"], "+91 98250 11111")
        self.assertEqual(start.call_args.kwargs["ref"], self.page.book.invoices[0].id)

    def test_only_reaching_them_takes_the_invoice_off_call_today(self):
        invoice = self.page.book.invoices[0]
        self.page._call_noted(invoice.id, _note("no_answer", source="inquiry", ref=invoice.id))
        invoice = self.page.book.invoices[0]
        self.assertIsNone(invoice.last_call)
        self.assertEqual(invoice.history[-1]["what"], "Tried to call")
        self.page._call_noted(invoice.id, _note("spoke", source="inquiry", ref=invoice.id))
        self.assertIsNotNone(self.page.book.invoices[0].last_call)

    def test_the_enquiry_card_says_how_the_last_call_went(self):
        self.assertEqual(self.dialog.drawer._last_call("+91 98250 11111"), "")
        _note("busy", when=dt.datetime.now().isoformat(timespec="minutes"))
        self.assertEqual(self.dialog.drawer._last_call("09825011111"), "Last call today: Busy")


if __name__ == "__main__":
    unittest.main()
