"""Inquiry — payment reminders sent from Prism's server (payment_server.py, the Payments view's sync, hosted_mail.py).

What must hold (30-Nov-2026):
  * each unpaid invoice's ladder is worked out here: dates from the due date at the owner's hour, a promise moves rungs after it, a
    reminder sent by hand skips the rungs up to it, a switched-off rung is skipped, "final" wording only after earlier reminders;
  * only what changed is handed over; paid / paused / removed invoices are stopped on the server, never left running;
  * what the server sent, and any reply, comes back into the invoice's timeline; a reply puts the customer on Call today, and only the
    owner restarts reminders (resume, once);
  * the mailbox is connected on the server only when needed, never on every sync.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
import hosted_mail  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import payment_server as PS  # noqa: E402
from addons.inquiry import receivables as R  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save
TODAY = date(2026, 12, 1)
DUE = date(2026, 12, 10)


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE
    hosted_mail.set_transport(None)


def settings(server=True, **payments) -> dict:
    return {"company": "Acme", "signature": "Sales, Acme", "profile": {"upi_id": "acme@okhdfc"},
            "payments": {"server": server, "sender": "accounts@acme.example", "hour": 10, **payments}}


def invoice(**kw) -> R.Invoice:
    base = dict(party="Shree Ganesh Springs", ref_no="INV-12", amount=Decimal("125000"), pending=Decimal("125000"),
                date=DUE - timedelta(days=30), due=DUE, email="accounts@sgs.example", source="tally")
    base.update(kw)
    return R.Invoice(**base)


class Ladder(unittest.TestCase):
    def test_defaults_and_order_check(self):
        ps = PS.settings_of({})
        self.assertEqual([(r["key"], r["days"], r["attach"]) for r in ps["rungs"]],
                         [("before", -3, False), ("due", 0, False), ("late", 7, False), ("firm", 15, True), ("final", 30, True)])
        self.assertFalse(ps["server"])
        rungs = ps["rungs"]
        rungs[2]["days"] = 0
        self.assertIn("after the one before", PS.rungs_problem(rungs))

    def test_dates_hour_wording_and_how_to_pay(self):
        rungs = PS.rungs_for(invoice(), PS.settings_of(settings()), settings(), TODAY)
        self.assertEqual([r["at"] for r in rungs], ["2026-12-07T10:00:00+05:30", "2026-12-10T10:00:00+05:30",
                                                    "2026-12-17T10:00:00+05:30", "2026-12-25T10:00:00+05:30",
                                                    "2027-01-09T10:00:00+05:30"])
        self.assertIn("INV-12", rungs[0]["subject"])
        self.assertIn("UPI: acme@okhdfc", rungs[1]["body"])
        self.assertTrue(rungs[1]["body"].startswith("Dear Sir,") and rungs[1]["body"].endswith("Sales, Acme"))
        self.assertIn("15 days overdue", rungs[3]["subject"])
        self.assertFalse(any(r["skip"] for r in rungs))

    def test_promise_manual_reminder_and_switched_off_rungs(self):
        s = settings(rungs=[{"key": "before", "on": False}])
        inv = invoice(promise=date(2026, 12, 19), last_reminded=date(2026, 12, 10), reminders=1)
        rungs = PS.rungs_for(inv, PS.settings_of(s), s, TODAY)
        self.assertEqual([r["at"][:10] for r in rungs[:3]], ["2026-12-20", "2026-12-20", "2026-12-20"])
        self.assertTrue(rungs[0]["skip"])                       # switched off
        self.assertFalse(rungs[1]["skip"])                      # moved past the promise, after the manual reminder

        inv = invoice(last_reminded=date(2026, 12, 10), reminders=1)
        rungs = PS.rungs_for(inv, PS.settings_of(s), s, TODAY)
        self.assertEqual([r["skip"] for r in rungs], [True, True, False, False, False])

    def test_final_wording_only_after_earlier_reminders(self):
        late = invoice(due=date(2026, 10, 1))                  # 61 days late, nothing ever sent
        final = PS.rungs_for(late, PS.settings_of(settings()), settings(), TODAY)[-1]
        self.assertNotIn("Final", final["subject"])
        reminded = invoice(due=date(2026, 10, 1), reminders=2)
        self.assertIn("Final", PS.rungs_for(reminded, PS.settings_of(settings()), settings(), TODAY)[-1]["subject"])

    def test_owners_own_wording(self):
        s = settings(rungs=[{"key": "due", "subject": "Payment due: {ref}", "body": "Please pay {amount} today."}])
        due = PS.rungs_for(invoice(), PS.settings_of(s), s, TODAY)[1]
        self.assertEqual(due["subject"], "Payment due: INV-12")
        self.assertIn("Please pay Rs. 1,25,000.00 today.", due["body"])


class Plan(unittest.TestCase):
    def test_only_changes_go_and_stops_are_sent(self):
        book = R.Book(invoices=[invoice()])
        self.assertEqual(PS.plan_sync(book, settings(server=False), TODAY).push, [])       # off and never handed over: nothing
        plan = PS.plan_sync(book, settings(), TODAY)
        self.assertEqual([p["key"] for p in plan.push], [book.invoices[0].id])
        PS.apply_results(book, plan, {"ladders": [], "refused": []}, TODAY)
        self.assertEqual(PS.plan_sync(book, settings(), TODAY).push, [])                    # nothing changed
        R.record_payment(book.invoices[0], "25000", TODAY)
        self.assertEqual(len(PS.plan_sync(book, settings(), TODAY).push), 1)                # part-paid: new amounts in the text
        R.record_payment(book.invoices[0], "100000", TODAY)
        stop = PS.plan_sync(book, settings(), TODAY).push[0]
        self.assertEqual((stop["active"], stop["reason"]), (False, "paid"))

    def test_removed_and_turned_off_are_stopped(self):
        inv = invoice(source="hand")
        book = R.Book(invoices=[inv])
        PS.apply_results(book, PS.plan_sync(book, settings(), TODAY), {}, TODAY)
        self.assertEqual(PS.plan_sync(book, settings(server=False), TODAY).push[0]["reason"], "off")
        R.remove_invoice(book, inv)
        plan = PS.plan_sync(book, settings(), TODAY)
        self.assertEqual(plan.push, [{"key": inv.id, "active": False, "reason": "removed"}])
        PS.apply_results(book, plan, {}, TODAY)
        self.assertEqual(book.removed, [])

    def test_a_refused_invoice_is_tried_again(self):
        book = R.Book(invoices=[invoice()])
        plan = PS.plan_sync(book, settings(), TODAY)
        notes = PS.apply_results(book, plan, {"refused": [{"key": book.invoices[0].id, "reason": "bad address"}]}, TODAY)
        self.assertTrue(notes and "bad address" in notes[0])
        self.assertEqual(len(PS.plan_sync(book, settings(), TODAY).push), 1)


class ReadBack(unittest.TestCase):
    def test_sent_reply_bounce_and_next(self):
        inv = invoice()
        book = R.Book(invoices=[inv])
        view = {"key": inv.id, "state": "active", "sent": [{"step": 0, "key": "before", "state": "sent",
                                                            "subject": "Invoice INV-12 is due on 10-12-2026",
                                                            "at": "2026-12-07T04:30:00+00:00"}],
                "next": {"key": "due", "at": "2026-12-10T04:30:00+00:00"}, "reply": ""}
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [view]}, TODAY)
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [view]}, TODAY)                     # read twice: written once
        self.assertEqual((inv.reminders, inv.last_reminded), (1, date(2026, 12, 7)))
        self.assertEqual(sum(1 for h in inv.history if h["what"] == "Reminder sent from Prism's server"), 1)
        self.assertEqual(PS.next_reminder_text(inv), "10-12-2026 (On the due date)")
        replied = dict(view, state="stopped", stop_reason="replied", reply="Paid by NEFT yesterday, UTR 1234", next=None)
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [replied]}, date(2026, 12, 8))
        self.assertEqual(inv.replied_on, date(2026, 12, 8))
        self.assertTrue(R.call_reason(inv, date(2026, 12, 8)).startswith("They replied: Paid by NEFT"))
        R.log_call(inv, "confirmed", date(2026, 12, 9))
        self.assertEqual(R.call_reason(inv, date(2026, 12, 9)), "")
        R.restart_after_reply(inv, date(2026, 12, 9))
        self.assertTrue(PS.payload(inv, PS.settings_of(settings()), settings(), TODAY)["resume"])
        bounced = dict(view, state="stopped", stop_reason="bounced", next=None)
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [bounced]}, TODAY)
        self.assertIn("bounced", inv.server_note)


def cfg_for(folder: str, server=True) -> dict:
    inquiry = {"account": {}, "accounts": [], "folder": folder, "company": "Acme", "signature": "Sales", "terms": {},
               "local_only": True, "auto_minutes": 0, "state": {},
               "knowledge": {"own_domains": [], "customers": [], "vendors": [], "learned": {}}, **settings(server)}
    email = {"accounts": [{"address": "accounts@acme.example", "password": "pw", "host": "smtp.acme.example", "port": 465}]}
    return {"api_key": "", "inquiry": inquiry, "email": email}


class FakeServer:
    def __init__(self):
        self.calls, self.views = [], {}

    def __call__(self, door, route, data):
        self.calls.append((door, route, data))
        if route == "email/mailboxes/connect":
            return {"mailbox": {"id": "mb-1"}}
        if route == "email/payments/sync":
            for inv in data["invoices"]:
                self.views.setdefault(inv["key"], {"key": inv["key"], "state": "active", "sent": [], "reply": "",
                                                    "next": {"key": "before", "at": "2026-12-07T04:30:00+00:00"}})
            return {"ladders": [], "refused": []}
        if route == "email/payments/list":
            return {"ladders": [self.views[k] for k in data["keys"] if k in self.views]}
        raise AssertionError(route)

    def routes(self):
        return [r for _d, r, _x in self.calls]


class PageSync(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        hosted_mail.set_transport(self.server)
        self.addCleanup(hosted_mail.set_transport, None)
        self.folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(self.folder).register_csv)
        self.book = R.Book(invoices=[invoice()])
        R.save(self.folder, self.book)
        self.dialog = UI.InquiryDialog(cfg_for(self.folder))
        self.page = self.dialog.payments
        self.page._start_worker = lambda w: w.run()

    def test_hands_over_once_connects_once_and_reads_back_a_reply(self):
        self.dialog.show_view("payments")
        self.assertEqual(self.server.routes(), ["email/mailboxes/connect", "email/payments/sync", "email/payments/list"])
        self.assertTrue(all(d == "payments" for d, _r, _x in self.server.calls))
        self.assertEqual(self.dialog.cfg["inquiry"]["payments"]["mailbox_id"], "mb-1")
        pushed = self.server.calls[1][2]
        self.assertEqual(pushed["mailbox_id"], "mb-1")
        self.assertEqual(len(pushed["invoices"][0]["rungs"]), 5)
        self.assertIn("files", pushed["invoices"][0])                       # the statement, for the +15 and +30 reminders
        self.server.calls.clear()
        self.page.refresh()
        self.assertEqual(self.server.routes(), ["email/payments/list"])      # nothing changed: no connect, no sync
        key = self.page.book.invoices[0].id
        self.server.views[key].update(state="stopped", stop_reason="replied", reply="Will pay Friday", next=None)
        self.page.refresh()
        inv = self.page.book.invoices[0]
        self.assertEqual(inv.replied, "Will pay Friday")
        self.assertEqual(R.load(self.folder).invoices[0].replied, "Will pay Friday")
        self.page.set_filter("call")
        self.assertEqual(self.page.table.rowCount(), 1)
        self.assertEqual(self.page.btn["pause"].text(), "Restart reminders")
        self.server.calls.clear()
        self.page.toggle_pause()
        sync = next(x for _d, r, x in self.server.calls if r == "email/payments/sync")
        self.assertTrue(sync["invoices"][0]["resume"])
        self.assertFalse(R.load(self.folder).invoices[0].resume)            # told once

    def test_paid_stops_the_ladder_and_off_shows_why(self):
        self.dialog.show_view("payments")
        self.server.calls.clear()
        self.page.select(self.page.book.invoices[0].id)
        self.page._run = lambda d: (d.amount.setText("125000"), True)[1]
        self.page.record_payment()
        sync = next(x for _d, r, x in self.server.calls if r == "email/payments/sync")
        self.assertEqual(sync["invoices"][0]["reason"], "paid")
        self.assertIn("Prism's server", self.page.server_line.text())

    def test_server_off_never_calls(self):
        self.dialog.cfg["inquiry"]["payments"]["server"] = False
        self.dialog.show_view("payments")
        self.assertEqual(self.server.calls, [])
        self.assertIn("Remind now", self.page.server_line.text())

    def test_a_licence_without_it_says_so(self):
        def refuse(door, route, data):
            raise hosted_mail.HostedMailError("no", "FEATURE_NOT_LICENSED")
        hosted_mail.set_transport(refuse)
        self.dialog.show_view("payments")
        self.assertIn("licence", self.page.server_line.text())
        self.assertEqual(R.load(self.folder).invoices[0].synced, "")        # nothing marked as handed over


class SettingsWindow(unittest.TestCase):
    def test_values_and_checks(self):
        from addons.inquiry.payments_settings import PaymentsSettingsDialog
        d = PaymentsSettingsDialog(settings(server=False), [{"address": "accounts@acme.example"}])
        d.server.setChecked(True)
        d.rows[2]["days"].setValue(-5)
        self.assertIn("after the one before", d.problem())
        d.rows[2]["days"].setValue(7)
        self.assertEqual(d.problem(), "")
        v = d.value()
        self.assertEqual((v["server"], v["sender"], v["hour"]), (True, "accounts@acme.example", 10))
        none = PaymentsSettingsDialog(settings(server=False), [])
        none.server.setChecked(True)
        self.assertIn("Email Outreach", none.problem())


if __name__ == "__main__":
    unittest.main()
