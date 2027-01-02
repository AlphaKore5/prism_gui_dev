"""Prism Today, stage 4: it sends only after a yes, once, and only what is
still true.

No mail server: jobs.deliver, the one place a mail leaves from, is replaced.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication, QFrame  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import jobs, receivables  # noqa: E402
from addons.inquiry.agent import AGENT  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])


class Post:
    """Stands where the mail server would be."""

    def __init__(self):
        self.sent = []
        self.answer = None          # None: accept. An exception: raise it. A string: refuse with it.

    def __call__(self, cfg, recipients, subject, body, files):
        if isinstance(self.answer, Exception):
            raise self.answer
        to = [r["email"] for r in recipients]
        if self.answer:
            return [], [(to[0], self.answer)]
        self.sent.append({"to": to, "subject": subject, "body": body, "files": list(files)})
        return to, []


class _World(unittest.TestCase):
    """Made-up files, an empty ledger and a pretend mail server."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = sample_data(os.path.join(self.folder, "inquiries"))
        self.desk = Desk(os.path.join(self.folder, "today"))
        self.post = Post()
        for patch in (mock.patch.object(jobs, "deliver", self.post), mock.patch.object(CB.config, "save_artifact")):
            patch.start()
            self.addCleanup(patch.stop)

    def offered(self, job):
        items = self.desk.waiting(jobs.proposals(self.cfg, date.today()))
        return next((i for i in items if i.proposal.action.job == job), None)

    def send(self, proposal):
        return self.desk.send(proposal, jobs.JOBS[proposal.action.job], lambda a: jobs.run(self.cfg, a))

    def row(self, number):
        register = CB.get_register()
        return register.find(register.load(jobs._register_path(self.cfg)), number)

    def change_row(self, number, **values):
        register = CB.get_register()
        path = jobs._register_path(self.cfg)
        rows = register.load(path)
        register.find(rows, number).update(values)
        register.save(rows, path)


class Sending(_World):

    # ── what is offered ──────────────────────────────────────────────────
    def test_it_offers_a_quote_a_follow_up_and_the_overdue_reminders(self):
        found = [p.action.summary for p in jobs.proposals(self.cfg, date.today())]
        self.assertEqual(found, [
            "Send Mehta Engineering their quotation, Rs. 73,160.00",
            "Follow up with Narmada Pumps",
            "Remind Shah Traders about Rs. 41,300.00",
            "Remind Jay Industries about Rs. 22,900.00"])

    def test_looking_sends_nothing_and_writes_nothing(self):
        for _ in range(3):
            self.desk.waiting(jobs.proposals(self.cfg, date.today()))
        self.assertEqual(self.post.sent, [])
        self.assertFalse(os.path.exists(self.desk.folder))

    def test_when_prisms_server_sends_the_reminders_none_are_offered_here(self):
        self.cfg["inquiry"]["payments"] = {"server": True}
        self.assertIsNone(self.offered(jobs.PAYMENT_REMINDER))

    # ── after a yes ──────────────────────────────────────────────────────
    def test_a_quote_goes_to_the_customer_and_is_written_down(self):
        result = self.send(self.offered(jobs.SEND_QUOTE).proposal)
        self.assertTrue(result.sent, result.why)
        self.assertEqual(self.post.sent[0]["to"], ["purchase@mehtaeng.example"])
        self.assertEqual(len(self.post.sent[0]["files"]), 1)
        row = self.row("INQ-0147")
        self.assertEqual(row["Status"], "Quoted")
        self.assertIn("73", row["Quotation value"])
        logged = CB.get_worklist().load(self.cfg["inquiry"]["folder"])["sent"]
        self.assertIn("INQ-0147", [e["inquiry_no"] for e in logged])

    def test_pressing_send_twice_sends_once(self):
        proposal = self.offered(jobs.SEND_QUOTE).proposal
        self.assertTrue(self.send(proposal).sent)
        self.assertFalse(self.send(proposal).sent)
        self.assertEqual(len(self.post.sent), 1)

    def test_after_prism_restarts_it_is_still_not_sent_again(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        self.send(proposal)
        again = Desk(self.desk.folder)
        again.recover()
        self.assertFalse(again.send(proposal, jobs.JOBS[jobs.FOLLOW_UP], lambda a: jobs.run(self.cfg, a)).sent)
        self.assertEqual(len(self.post.sent), 1)

    def test_a_follow_up_is_counted_on_the_register(self):
        self.send(self.offered(jobs.FOLLOW_UP).proposal)
        self.assertEqual(str(self.row("INQ-0139")["Reminders sent"]), "1")

    def test_a_payment_reminder_is_written_on_the_bill_and_not_offered_again_at_once(self):
        proposal = self.offered(jobs.PAYMENT_REMINDER).proposal
        self.assertTrue(self.send(proposal).sent)
        self.assertIn("2041", self.post.sent[0]["subject"] + self.post.sent[0]["body"])
        bill = receivables.load(self.cfg["inquiry"]["folder"]).find(proposal.action.payload["invoice"])
        self.assertEqual(bill.reminders, 2)
        self.assertNotIn(proposal.record, [p.record for p in jobs.proposals(self.cfg, date.today())])

    def test_not_this_one_means_never(self):
        proposal = self.offered(jobs.SEND_QUOTE).proposal
        self.desk.skip(proposal)
        self.assertIsNone(self.offered(jobs.SEND_QUOTE))
        self.assertFalse(self.send(proposal).sent)
        self.assertEqual(self.post.sent, [])

    # ── things that changed while the owner was deciding ────────────────
    def test_if_the_customer_answered_meanwhile_nothing_goes(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        self.change_row("INQ-0139", Status="Negotiating")
        result = self.send(proposal)
        self.assertFalse(result.sent)
        self.assertIn("answered", result.why)
        self.assertEqual(self.post.sent, [])

    def test_if_a_reminder_already_went_from_the_inquiry_screen_nothing_goes(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        self.change_row("INQ-0139", **{"Reminders sent": "1"})
        self.assertFalse(self.send(proposal).sent)
        self.assertEqual(self.post.sent, [])

    def test_if_the_price_changed_the_old_quote_does_not_go(self):
        proposal = self.offered(jobs.SEND_QUOTE).proposal
        with open(self.cfg["inquiry"]["rate_list"], "w", encoding="utf-8") as f:
            f.write("Code,Description,Unit,Rate\nBR-12,L bracket 12 mm,nos,340\n")
        result = self.send(proposal)
        self.assertFalse(result.sent)
        self.assertIn("price has changed", result.why)
        self.assertEqual(self.post.sent, [])

    def test_if_the_bill_was_paid_meanwhile_nobody_is_reminded(self):
        proposal = self.offered(jobs.PAYMENT_REMINDER).proposal
        folder = self.cfg["inquiry"]["folder"]
        book = receivables.load(folder)
        receivables.record_payment(book.find(proposal.action.payload["invoice"]), "41300", date.today())
        receivables.save(folder, book)
        self.assertFalse(self.send(proposal).sent)
        self.assertEqual(self.post.sent, [])

    # ── when the mail does not go ───────────────────────────────────────
    def test_a_refused_mail_can_be_tried_again(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        self.post.answer = "535 password not accepted"
        result = self.send(proposal)
        self.assertEqual((result.sent, result.state), (False, "failed"))
        self.assertEqual(self.row("INQ-0139").get("Reminders sent") or "0", "0")
        item = self.offered(jobs.FOLLOW_UP)
        self.assertIn("password", item.why)
        self.post.answer = None
        self.assertTrue(self.send(item.proposal).sent)

    def test_a_dropped_connection_is_never_retried_by_itself(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        self.post.answer = TimeoutError("the connection timed out")
        self.assertEqual(self.send(proposal).state, "unsure")
        self.post.answer = None
        self.assertFalse(self.send(proposal).sent)          # not even with another click
        self.assertEqual(self.offered(jobs.FOLLOW_UP).state, "unsure")
        self.desk.resolve(proposal.action.idempotency_key, it_went=True)
        self.assertEqual(self.post.sent, [])

    def test_without_a_mailbox_nothing_is_tried(self):
        proposal = self.offered(jobs.FOLLOW_UP).proposal
        result = self.desk.send(proposal, jobs.JOBS[jobs.FOLLOW_UP], lambda a: jobs.run(self.cfg, a),
                                missing=("an e-mail account to send from",))
        self.assertFalse(result.sent)
        self.assertIn("e-mail account", result.why)
        self.assertEqual(self.post.sent, [])


class OnTheScreen(_World):
    """The same, through the buttons."""

    def setUp(self):
        super().setUp()
        self.panel = TodayPanel(self.cfg, owns=lambda feature: True, desk=self.desk)
        self.panel._start = lambda worker: worker.run()     # in place, no thread
        self.panel.show_page("quotes")

    def card(self, job):
        return next(f for f in self.panel.scroll.widget().findChildren(QFrame)
                    if getattr(f, "proposal", None) is not None and f.proposal.action.job == job)

    def test_the_whole_message_can_be_read_before_sending(self):
        card = self.card(jobs.SEND_QUOTE)
        self.assertFalse(card.preview.isVisibleTo(card))
        card.buttons["read"].click()
        self.assertTrue(card.preview.isVisibleTo(card))
        self.assertEqual(self.post.sent, [])

    def test_one_press_of_send_sends_that_one(self):
        self.card(jobs.SEND_QUOTE).buttons["send"].click()
        self.assertEqual([m["to"] for m in self.post.sent], [["purchase@mehtaeng.example"]])
        self.assertIn("Done:", self.panel._said)
        self.assertNotIn("quote:INQ-0147",
                         [i.proposal.action.idempotency_key for _a, _g, i in self.panel.ready()])

    def test_what_went_today_is_listed_only_after_it_went(self):
        self.assertEqual(self.desk.done_today(), [])
        self.card(jobs.FOLLOW_UP).buttons["send"].click()
        self.panel.show_done()
        self.assertEqual([what for what, _when, _alone in self.desk.done_today()], ["Follow up with Narmada Pumps"])

    def test_not_this_one_takes_it_off(self):
        self.card(jobs.FOLLOW_UP).buttons["skip"].click()
        self.assertEqual(self.post.sent, [])
        self.assertNotIn(jobs.FOLLOW_UP, [i.proposal.action.job for _a, _g, i in self.panel.ready()])

    def test_a_failure_is_said_in_words_with_a_way_to_try_again(self):
        self.post.answer = "mailbox full"
        self.card(jobs.FOLLOW_UP).buttons["send"].click()
        self.assertIn("mailbox full", self.panel._said)
        self.assertEqual(self.card(jobs.FOLLOW_UP).buttons["send"].text(), "Try again")

    def test_inquiry_hands_the_screen_everything_it_needs(self):
        for name in ("jobs", "proposals", "run", "missing"):
            self.assertTrue(hasattr(AGENT, name))


if __name__ == "__main__":
    unittest.main()
