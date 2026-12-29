"""Inquiry's work without its window (addons/inquiry/service).

The agent of Prism Today calls these with no screen open, so each job has to be
doable from here alone. Nothing is sent: these build the mail and record what
happened to it.
"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
import types
import unittest
from datetime import datetime
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402  (the PDF writer needs one)

import core_bridge as CB  # noqa: E402
import email_config  # noqa: E402
from core import register  # noqa: E402
from addons.inquiry import customer_prices, jobs  # noqa: E402
from addons.inquiry.service import followup, letters, quote_by_code  # noqa: E402
from agentkit.contracts import Action  # noqa: E402
from test_inquiry_ui import ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])


def _row(**over) -> dict:
    row = register.blank_row()
    row.update({"Inquiry no": "INQ-1", "Customer": "Mehta Engineering", "Contact person": "Nilesh",
                "Email": "purchase@mehta.example"})
    row.update(over)
    return row


def _mail_check(*items):
    return [types.SimpleNamespace(inquiry_no=no, message=types.SimpleNamespace(subject="Chairs", body=body))
            for no, body in items]


class QuotingByCode(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        rates = os.path.join(self.folder, "rates.csv")
        with open(rates, "w", encoding="utf-8") as f:
            f.write("Code,Description,Unit,Rate\n1128K,Office chair mesh back,nos,250\n")
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"].update(auto_quote=True, rate_list=rates)
        self.settings = self.cfg["inquiry"]
        self.rows = [_row(Folder=os.path.join(self.folder, "INQ-1")),
                     _row(**{"Inquiry no": "INQ-2", "Folder": os.path.join(self.folder, "INQ-2")})]
        self.arrived = _mail_check(("INQ-1", "need 40 pcs 1128K"), ("INQ-2", "price of 1128K?"))

    def test_the_whole_job_runs_with_no_window(self):
        chosen = quote_by_code.pick(self.cfg, self.settings, self.arrived, self.rows)
        self.assertEqual([row["Inquiry no"] for row, _plan in chosen], ["INQ-1"])
        self.assertIn("held", self.rows[1]["Notes"])           # no quantity: left for a person

        row, plan = chosen[0]
        with mock.patch.object(CB.config, "save_artifact"):
            quote, written, pdf = quote_by_code.write(self.cfg, self.settings, row, plan, self.rows,
                                                      self.folder, self.folder)
        self.assertTrue(os.path.exists(written))
        with mock.patch.object(email_config, "can_send", return_value=True):
            mail = quote_by_code.mail_for(self.cfg, self.settings, row, quote, written, pdf)
        self.assertEqual([r["email"] for r in mail.recipients], ["purchase@mehta.example"])
        self.assertIn(quote.number, mail.subject)
        self.assertEqual(len(mail.files), 1)

        quote_by_code.mark_sent(row, quote)
        self.assertEqual(row["Quotation no"], quote.number)

    def test_a_customers_own_price_and_the_amount_to_check_are_kept(self):
        rows = [_row(**{"Inquiry no": "INQ-1"})]
        plain = quote_by_code.pick(self.cfg, self.settings, self.arrived[:1], self.rows)[0][1].lines[0].rate
        with open(customer_prices.path_in(self.folder), "w", encoding="utf-8") as f:
            f.write("Customer,Code,Rate,Discount %\npurchase@mehta.example,,,10\n")
        self.rows[0]["Notes"] = ""
        row, plan = quote_by_code.pick(self.cfg, self.settings, self.arrived[:1], self.rows, self.folder)[0]
        self.assertLess(plan.lines[0].rate, plain)
        self.settings["guardrails"] = {"approve_above": 1}
        before = set(os.listdir(self.folder))
        with self.assertRaises(quote_by_code.Held):
            quote_by_code.write(self.cfg, self.settings, row, plan, rows, self.folder, self.folder)
        self.assertEqual(set(os.listdir(self.folder)), before)      # nothing written
        with mock.patch.object(CB.config, "save_artifact"):
            quote, _written, _pdf = quote_by_code.write(self.cfg, self.settings, row, plan, rows, self.folder, self.folder, approved=True)
        action = Action(jobs.SEND_QUOTE, "quote:INQ-1", "Send", amount=Decimal(str(quote.total)))
        self.assertTrue(jobs.hold(self.cfg, mock.Mock(action=action), datetime.now()))      # never by itself

    def test_switched_off_it_changes_nothing(self):
        self.settings["auto_quote"] = False
        before = [dict(r) for r in self.rows]
        self.assertIsNone(quote_by_code.pick(self.cfg, self.settings, self.arrived, self.rows))
        self.assertEqual(self.rows, before)

    def test_the_same_reason_is_not_written_twice(self):
        for _ in range(2):
            quote_by_code.pick(self.cfg, self.settings, self.arrived, self.rows)
        self.assertEqual(self.rows[1]["Notes"].count("held"), 1)

    def test_with_no_account_to_send_from_there_is_no_mail(self):
        with mock.patch.object(email_config, "can_send", return_value=False):
            self.assertIsNone(quote_by_code.mail_for(self.cfg, self.settings, self.rows[0], None, "", None))

    def test_a_failed_send_leaves_the_reason_on_the_row(self):
        quote_by_code.mark_send_failed(self.rows[0], "mailbox full")
        self.assertIn("mailbox full", self.rows[0]["Notes"])
        self.assertFalse(self.rows[0].get("Quotation no"))


class FollowingUp(unittest.TestCase):

    def test_nobody_is_chased_unless_the_owner_switched_it_on(self):
        self.assertIsNone(followup.next_due({}, [_row()]))

    def test_one_at_a_time_and_only_somebody_with_an_address(self):
        nobody, first, second = _row(Email=""), _row(), _row(**{"Inquiry no": "INQ-9"})
        self.assertIs(followup.next_due({"auto_followup": True}, [nobody, first, second]), first)

    def test_the_words_change_with_each_attempt(self):
        bodies = [followup.reminder_words({"company": "Aarav"}, _row(**{"Reminders sent": n}))[1]
                  for n in ("", "1", "2")]
        self.assertEqual(len(set(bodies)), 3)
        self.assertIn("last note", bodies[2])

    def test_a_reminder_is_counted_on_the_register_row_not_a_copy(self):
        kept = _row()
        followup.count_reminder([kept], dict(kept))
        self.assertEqual(str(kept["Reminders sent"]), "1")


class Letters(unittest.TestCase):

    def test_each_names_the_order_and_says_how_to_record_it(self):
        cfg = ready_cfg(tempfile.mkdtemp())
        row = _row(**{"PO number": "PO-889", "Quotation value": "84252"})
        self.assertIn("PO-889", letters.proforma(cfg, row).subject)
        self.assertIn("PO-889", letters.advance_reminder(row).body)
        self.assertIn("PO-889", letters.acknowledgement(cfg, row).body)
        self.assertEqual(letters.order_reminder(cfg, row).kind, "reminder")
        self.assertEqual(letters.details_reminder(cfg, row).kind, "details")

    def test_a_value_that_is_not_a_number_is_shown_as_typed(self):
        self.assertEqual(letters.money(ready_cfg(tempfile.mkdtemp()), "about 5 lakh each"),
                         "about 5 lakh each")


class TheServiceDrawsNothing(unittest.TestCase):

    def test_it_imports_no_widgets_and_no_screen(self):
        folder = os.path.join(ROOT, "addons", "inquiry", "service")
        offenders = []
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    wanted = [node.module or ""] + ["%s.%s" % (node.module, a.name) for a in node.names]
                elif isinstance(node, ast.Import):
                    wanted = [a.name for a in node.names]
                else:
                    continue
                offenders += ["%s imports %s" % (name, w) for w in wanted
                              if w.split(".")[0] in ("PySide6", "widgets", "dialogs", "workers")
                              or w.startswith("addons.inquiry.dialog")]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
