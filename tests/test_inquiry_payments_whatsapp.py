"""Inquiry — payment reminders on WhatsApp with a UPI QR (phase 3: payment_server.py, receivables.py, the Payments view, Reminder settings).

What must hold (1-Dec-2026):
  * with WhatsApp off nothing changes: no number, no UPI, no WhatsApp rung goes to the server;
  * with it on, an invoice carries the UPI request (the amount PENDING, not billed) and, when the customer's number is known, the
    WhatsApp rungs the owner ticked; every e-mail says "Pay by UPI: {pay_link}" for the server to fill;
  * a customer with only a WhatsApp number still gets reminders; with neither address nor number, none;
  * what the server sent on WhatsApp comes back into the timeline once; a failed one is shown; the next reminder is the earlier channel;
  * the number comes from the register's Phone, or is asked once and remembered for every invoice of that customer;
  * "Copy pay link" copies the invoice's pay page, or before the server made one, a plain upi:// link for the amount pending;
  * Reminder settings refuses WhatsApp without the server, without a real UPI ID, or with no ticked reminder, and asks the server
    whether WhatsApp is ready.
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
PHONE = "919812345678"


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE
    hosted_mail.set_transport(None)


def settings(server=True, whatsapp=True, **payments) -> dict:
    return {"company": "Acme Springs", "signature": "Sales, Acme", "profile": {"upi_id": "acme@okhdfc"},
            "payments": {"server": server, "sender": "accounts@acme.example", "hour": 10, "whatsapp": whatsapp, **payments}}


def invoice(**kw) -> R.Invoice:
    base = dict(party="Shree Ganesh Springs", ref_no="INV-12", amount=Decimal("125000"), pending=Decimal("100000"),
                date=DUE - timedelta(days=30), due=DUE, email="accounts@sgs.example", phone=PHONE, source="tally")
    base.update(kw)
    return R.Invoice(**base)


def payload(inv, s=None):
    s = s or settings()
    return PS.payload(inv, PS.settings_of(s), s, TODAY)


class Settings(unittest.TestCase):
    def test_defaults(self):
        ps = PS.settings_of({"company": "Acme Springs", "profile": {"upi_id": " acme@okhdfc "}})
        self.assertFalse(ps["whatsapp"])
        self.assertEqual((ps["upi_vpa"], ps["upi_name"]), ("acme@okhdfc", "Acme Springs"))       # from Quotation details
        self.assertEqual([r["wa"] for r in ps["rungs"]], [False, True, True, True, False])
        own = PS.settings_of(settings(upi_vpa="pay@ybl", upi_name="Acme", rungs=[{"key": "before", "wa": True}]))
        self.assertEqual((own["upi_vpa"], own["upi_name"], own["rungs"][0]["wa"]), ("pay@ybl", "Acme", True))

    def test_upi_ids(self):
        for good in ("acme@okhdfc", "acme.springs-1@ybl", "9812345678@paytm"):
            self.assertTrue(PS.upi_ok(good), good)
        for bad in ("", "acme", "acme@", "@okhdfc", "acme springs@okhdfc", "acme@1bank"):
            self.assertFalse(PS.upi_ok(bad), bad)


class Payload(unittest.TestCase):
    def test_off_changes_nothing(self):
        p = payload(invoice(), settings(whatsapp=False))
        self.assertNotIn("upi", p)
        self.assertNotIn("to_phone", p)
        self.assertFalse(any("wa" in r or "{pay_link}" in r["body"] for r in p["rungs"]))

    def test_on_carries_upi_number_and_ticked_rungs(self):
        p = payload(invoice())
        self.assertEqual(p["upi"], {"vpa": "acme@okhdfc", "name": "Acme Springs", "amount": "100000", "note": "INV-12",
                                    "invoice": "INV-12", "due": "10-12-2026"})                 # the amount pending, not billed
        self.assertEqual(p["to_phone"], PHONE)
        self.assertEqual([r["wa"] for r in p["rungs"]], [False, True, True, True, False])
        self.assertTrue(all("Pay by UPI: {pay_link}" in r["body"] for r in p["rungs"]))
        self.assertFalse(any(r.get("email") is False for r in p["rungs"]))

    def test_no_number_still_gets_the_pay_link_by_email(self):
        p = payload(invoice(phone=""))
        self.assertIn("upi", p)
        self.assertNotIn("to_phone", p)
        self.assertFalse(any("wa" in r for r in p["rungs"]))
        self.assertIn("{pay_link}", p["rungs"][1]["body"])

    def test_whatsapp_only_customer(self):
        p = payload(invoice(email=""))
        self.assertTrue(p["active"])
        self.assertTrue(all(r["email"] is False for r in p["rungs"]))
        self.assertEqual(payload(invoice(email="", phone=""))["reason"], "no_address")
        self.assertEqual(payload(invoice(email=""), settings(whatsapp=False))["reason"], "no_address")

    def test_a_bad_upi_id_keeps_whatsapp_off(self):
        p = payload(invoice(), settings(upi_vpa="not a upi id"))
        self.assertNotIn("upi", p)
        self.assertNotIn("to_phone", p)

    def test_a_part_payment_changes_the_qr_amount(self):
        inv = invoice()
        book = R.Book(invoices=[inv])
        PS.apply_results(book, PS.plan_sync(book, settings(), TODAY), {}, TODAY)
        R.record_payment(inv, "40000", TODAY)
        pushed = PS.plan_sync(book, settings(), TODAY).push
        self.assertEqual(pushed[0]["upi"]["amount"], "60000")


class ReadBack(unittest.TestCase):
    def view(self, inv, **wa):
        return {"key": inv.id, "state": "active", "sent": [], "reply": "", "next": {"key": "late", "at": "2026-12-17T04:30:00+00:00"},
                "pay_url": "https://wa.prism.test/pay/tok", "wa": {"to_phone": PHONE, "sent": [], "next": None, "note": "", **wa}}

    def test_sent_once_failed_shown_note_and_pay_url(self):
        inv = invoice()
        book = R.Book(invoices=[inv])
        sent = [{"step": 1, "key": "due", "state": "delivered", "at": "2026-12-10T04:30:00+00:00"}]
        for _ in range(2):
            PS.apply_results(book, PS.SyncPlan(), {"ladders": [self.view(inv, sent=sent)]}, TODAY)
        self.assertEqual(sum(1 for h in inv.history if h["what"] == "WhatsApp reminder sent"), 1)
        self.assertEqual(inv.last_reminded, date(2026, 12, 10))
        self.assertEqual(inv.pay_url, "https://wa.prism.test/pay/tok")
        queued = [{"step": 2, "key": "late", "state": "queued", "at": "2026-12-17T04:30:00+00:00"}]
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [self.view(inv, sent=sent + queued)]}, TODAY)
        self.assertEqual(sum(1 for h in inv.history if h["what"] == "WhatsApp reminder sent"), 1)     # queued is not sent yet
        failed = [{"step": 2, "key": "late", "state": "failed", "error": "Message undeliverable", "at": "2026-12-17T04:30:00+00:00"}]
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [self.view(inv, sent=sent + failed, note="x")]}, TODAY)
        self.assertIn("WhatsApp", inv.server_note)
        self.assertEqual(inv.history[-1]["detail"], "Message undeliverable")
        self.assertEqual(inv.wa_note, "x")

    def test_the_next_reminder_is_the_earlier_channel(self):
        inv = invoice()
        book = R.Book(invoices=[inv])
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [self.view(inv, next={"key": "due", "at": "2026-12-10T04:30:00+00:00"})]},
                         TODAY)
        self.assertEqual(PS.next_reminder_text(inv), "10-12-2026 (On the due date)")
        only_wa = dict(self.view(inv, next={"key": "firm", "at": "2026-12-25T04:30:00+00:00"}), next=None)
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [only_wa]}, TODAY)
        self.assertEqual(PS.next_reminder_text(inv), "25-12-2026 (Two weeks late)")

    def test_a_whatsapp_answer_goes_on_call_today(self):
        inv = invoice()
        book = R.Book(invoices=[inv])
        answered = dict(self.view(inv), state="stopped", stop_reason="replied", reply='Tapped "Already paid" on WhatsApp', next=None)
        PS.apply_results(book, PS.SyncPlan(), {"ladders": [answered]}, date(2026, 12, 11))
        self.assertTrue(R.call_reason(inv, date(2026, 12, 11)).startswith('They replied: Tapped "Already paid"'))

    def test_status_words(self):
        self.assertIn("Ready", PS.whatsapp_text({"ready": True}))
        self.assertEqual(PS.whatsapp_text({"ready": False, "note": "Connect your WhatsApp number in Prism first."}),
                         "Connect your WhatsApp number in Prism first.")


class Numbers(unittest.TestCase):
    def test_clean_and_show(self):
        cases = {"98123 45678": PHONE, "+91 98123-45678": PHONE, "09812345678": PHONE, "0091 9812345678": PHONE,
                 "+44 7700 900123": "447700900123", "12345": "", "": "", "5812345678": ""}
        for raw, want in cases.items():
            self.assertEqual(R.clean_phone(raw), want, raw)
        self.assertEqual(R.shown_phone(PHONE), "+91 98123 45678")
        self.assertEqual(R.shown_phone("447700900123"), "+447700900123")

    def test_from_the_register_then_remembered_for_the_party(self):
        rows = [{"Customer": "Shree Ganesh Springs Pvt Ltd", "Phone": "98123 45678", "Date received": "01-11-2026"},
                {"Customer": "Someone Else", "Phone": "9000000001"}]
        book = R.Book(invoices=[invoice(phone=""), invoice(phone="", ref_no="INV-13")])
        self.assertEqual(R.phone_for(book, "Shree Ganesh Springs", rows), PHONE)
        R.remember_phone(book, "Shree Ganesh Springs", "917000000001")
        self.assertEqual([i.phone for i in book.invoices], ["917000000001"] * 2)
        self.assertEqual(R.phone_for(book, "Shree Ganesh Springs", rows), "917000000001")

    def test_saved_and_read_back(self):
        folder = tempfile.mkdtemp()
        book = R.Book(invoices=[invoice(pay_url="https://x/pay/t", wa_note="n")], phones={"k": PHONE})
        R.save(folder, book)
        again = R.load(folder)
        inv = again.invoices[0]
        self.assertEqual((inv.phone, inv.pay_url, inv.wa_note, again.phones), (PHONE, "https://x/pay/t", "n", {"k": PHONE}))

    def test_tally_import_takes_the_register_phone(self):
        book = R.Book()
        bill = R.Invoice(party="Shree Ganesh Springs", ref_no="T-1", amount=Decimal("5000"), pending=Decimal("5000"), due=DUE,
                         source="tally")
        plan = R.plan_tally(book, [bill])
        R.apply_tally(book, plan, mark_gone_paid=False, register_rows=[{"Customer": "Shree Ganesh Springs", "Phone": "9812345678"}],
                      today=TODAY)
        self.assertEqual(book.invoices[0].phone, PHONE)

    def test_upi_link(self):
        self.assertEqual(R.upi_link("acme@okhdfc", "Acme Springs", Decimal("100000"), "INV-12"),
                         "upi://pay?pa=acme@okhdfc&pn=Acme%20Springs&am=100000.00&cu=INR&tn=INV-12")


def cfg_for(folder: str) -> dict:
    inquiry = {"account": {}, "accounts": [], "folder": folder, "company": "Acme Springs", "signature": "Sales", "terms": {},
               "local_only": True, "auto_minutes": 0, "state": {},
               "knowledge": {"own_domains": [], "customers": [], "vendors": [], "learned": {}}, **settings()}
    email = {"accounts": [{"address": "accounts@acme.example", "password": "pw", "host": "smtp.acme.example", "port": 465}]}
    return {"api_key": "", "inquiry": inquiry, "email": email}


class FakeServer:
    def __init__(self):
        self.calls, self.views, self.status = [], {}, {"numbers": 1, "template": "APPROVED", "public_url": True, "ready": True, "note": ""}

    def __call__(self, door, route, data):
        self.calls.append((door, route, data))
        if route == "email/mailboxes/connect":
            return {"mailbox": {"id": "mb-1"}}
        if route == "email/payments/sync":
            for inv in data["invoices"]:
                self.views[inv["key"]] = {"key": inv["key"], "state": "active", "sent": [], "reply": "", "next": None,
                                          "pay_url": "https://wa.prism.test/pay/tok-%s" % inv["key"],
                                          "wa": {"to_phone": inv.get("to_phone", ""), "sent": [], "next": None, "note": ""}}
            return {"ladders": [], "refused": []}
        if route == "email/payments/list":
            return {"ladders": [self.views[k] for k in data["keys"] if k in self.views]}
        if route in PS.WHATSAPP_ROUTES:
            return {"whatsapp": dict(self.status)}
        raise AssertionError(route)


class Page(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        hosted_mail.set_transport(self.server)
        self.addCleanup(hosted_mail.set_transport, None)
        self.folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(self.folder).register_csv)
        R.save(self.folder, R.Book(invoices=[invoice()]))
        self.dialog = UI.InquiryDialog(cfg_for(self.folder))
        self.page = self.dialog.payments
        self.page._start_worker = lambda w: w.run()
        self.copied = []
        self.page._copy = self.copied.append

    def test_sync_sends_the_number_and_the_panel_shows_it(self):
        self.dialog.show_view("payments")
        sync = next(x for _d, r, x in self.server.calls if r == "email/payments/sync")
        self.assertEqual(sync["invoices"][0]["to_phone"], PHONE)
        self.page.select(self.page.book.invoices[0].id)
        self.assertEqual(self.page.p_phone.text(), "WhatsApp: +91 98123 45678")
        self.assertIn("WhatsApp too", self.page.server_line.text())
        self.page.copy_pay_link()
        self.assertEqual(self.copied, ["https://wa.prism.test/pay/tok-%s" % self.page.book.invoices[0].id])

    def test_before_the_server_made_a_page_the_link_is_plain_upi(self):
        self.dialog.cfg["inquiry"]["payments"]["server"] = False
        self.dialog.show_view("payments")
        self.page.select(self.page.book.invoices[0].id)
        self.assertTrue(self.page.btn["link"].isEnabled())
        self.page.copy_pay_link()
        self.assertEqual(self.copied, ["upi://pay?pa=acme@okhdfc&pn=Acme%20Springs&am=100000.00&cu=INR&tn=INV-12"])

    def test_change_phone_is_remembered_and_a_bad_one_refused(self):
        self.dialog.show_view("payments")
        self.page.select(self.page.book.invoices[0].id)
        told = []
        self.page._tell = told.append
        self.page._run = lambda d: (d.value.setText("12"), True)[1]
        self.page.change_phone()
        self.assertTrue(told and "WhatsApp number" in told[0])
        self.page._run = lambda d: (d.value.setText("+91 70000 00001"), True)[1]
        self.page.change_phone()
        again = R.load(self.folder)
        self.assertEqual((again.invoices[0].phone, list(again.phones.values())), ("917000000001", ["917000000001"]))

    def test_a_whatsapp_problem_shows_on_the_invoice(self):
        self.dialog.show_view("payments")
        key = self.page.book.invoices[0].id
        self.server.views[key]["wa"]["note"] = "Connect your WhatsApp number in Prism to send WhatsApp reminders."
        self.page.refresh()
        self.page.select(key)
        self.assertIn("WhatsApp: Connect your WhatsApp number", self.page.p_status.text())


class SettingsWindow(unittest.TestCase):
    def dialog(self, **payments):
        from addons.inquiry.payments_settings import PaymentsSettingsDialog
        d = PaymentsSettingsDialog(settings(**payments), [{"address": "accounts@acme.example"}])
        d._start_worker = lambda w: w.run()
        return d

    def test_checks_and_values(self):
        d = self.dialog()
        self.assertEqual(d.problem(), "")
        v = d.value()
        self.assertEqual((v["whatsapp"], v["upi_vpa"], v["upi_name"]), (True, "acme@okhdfc", "Acme Springs"))
        self.assertEqual([r["wa"] for r in v["rungs"]], [False, True, True, True, False])
        d.upi_vpa.setText("acme")
        self.assertIn("UPI ID", d.problem())
        d.upi_vpa.setText("acme@okhdfc")
        for row in d.rows:
            row["wa"].setChecked(False)
        self.assertIn("at least one", d.problem())
        d.rows[1]["wa"].setChecked(True)
        d.server.setChecked(False)
        self.assertIn("from the server", d.problem())

    def test_asks_the_server_whether_whatsapp_is_ready(self):
        server = FakeServer()
        hosted_mail.set_transport(server)
        self.addCleanup(hosted_mail.set_transport, None)
        d = self.dialog()
        d.wa_check.click()
        self.assertTrue(d.wa_status.text().startswith("Ready"))
        server.status = {"numbers": 1, "template": "", "public_url": True, "ready": False, "note": "Submit the payment reminder message to Meta."}
        d.wa_check.click()
        self.assertEqual(d.wa_status.text(), "Submit the payment reminder message to Meta.")
        self.assertFalse(d.wa_submit.isHidden())
        d.wa_submit.click()
        self.assertEqual(server.calls[-1][1], "email/payments/whatsapp_setup")

    def test_a_licence_without_it_says_so(self):
        def refuse(door, route, data):
            raise hosted_mail.HostedMailError("no", "FEATURE_NOT_LICENSED")
        hosted_mail.set_transport(refuse)
        self.addCleanup(hosted_mail.set_transport, None)
        d = self.dialog()
        d.wa_check.click()
        self.assertIn("licence", d.wa_status.text())


if __name__ == "__main__":
    unittest.main()
