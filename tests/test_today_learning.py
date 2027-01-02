"""Prism Today, stage 7: ask once, remember, and take "that was wrong" to heart."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication, QFrame  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import jobs, learning  # noqa: E402
from addons.inquiry.agent import AGENT  # noqa: E402
from agentkit.contracts import Mode  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from today_demo import _demo_old_quote, sample_data  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

FLANGE = "price:16mmflange"


class _World(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.cfg = sample_data(os.path.join(self.base, "inquiries"))
        self.sent = []
        self.saved = mock.Mock()
        for patch in (mock.patch.object(jobs, "deliver", self.deliver),
                      mock.patch.object(CB.config, "save", self.saved),
                      mock.patch.object(CB.config, "save_artifact")):
            patch.start()
            self.addCleanup(patch.stop)

    def deliver(self, cfg, recipients, subject, body, files):
        self.sent.append((recipients[0]["email"], body))
        return [recipients[0]["email"]], []

    def question(self, key: str):
        return next((q for q in AGENT.questions(self.cfg) if q.key == key), None)

    def quote_for(self, inquiry: str):
        return next((p for p in jobs.proposals(self.cfg, date.today())
                     if p.action.idempotency_key == f"quote:{inquiry}"), None)

    def add_enquiry(self, number: str, product: str):
        register = CB.get_register()
        path = jobs._register_path(self.cfg)
        rows = register.load(path)
        row = register.blank_row()
        row.update({"Inquiry no": number, "Customer": "Jay Industries", "Email": "buy@jayind.example",
                    "Product asked": product, "Quantity": "10", "Status": register.NEW})
        register.save(rows + [row], path)


class Asking(_World):

    def test_a_price_nothing_knows_is_asked_for(self):
        self.assertIn("16 mm flange", self.question(FLANGE).text)
        self.assertIsNone(self.quote_for("INQ-0146"))

    def test_once_told_the_quotation_is_ready_and_nothing_has_been_sent(self):
        AGENT.answer(self.cfg, self.question(FLANGE), "480")
        quote = self.quote_for("INQ-0146")
        self.assertEqual(quote.action.amount, Decimal("28320"))          # 50 x 480, plus 18% GST
        self.assertEqual(quote.action.facts_used, (FLANGE,))
        self.assertEqual(self.sent, [])

    def test_it_is_asked_only_once_even_for_the_next_customer(self):
        AGENT.answer(self.cfg, self.question(FLANGE), "Rs. 480")
        self.add_enquiry("INQ-0150", "16 mm flange")
        self.assertIsNone(self.question(FLANGE))
        self.assertIsNotNone(self.quote_for("INQ-0150"))

    def test_nonsense_is_not_kept(self):
        for typed in ("", "abc", "0", "-5"):
            with self.assertRaises(ValueError, msg=typed):
                AGENT.answer(self.cfg, self.question(FLANGE), typed)
        self.assertIsNotNone(self.question(FLANGE))

    def test_last_times_price_is_offered_but_not_used_until_saved(self):
        _demo_old_quote(self.cfg["inquiry"]["folder"])
        question = self.question(FLANGE)
        self.assertEqual(question.suggestion, "480.00")
        self.assertIn("APW/25-26/0087", question.hint)
        self.assertIsNone(self.quote_for("INQ-0146"))

    def test_business_details_are_asked_and_saved_where_inquiry_keeps_them(self):
        self.assertIsNotNone(self.question("company.gstin"))
        self.assertIsNone(self.question("company.name"))                 # already typed once
        with self.assertRaises(ValueError):
            AGENT.answer(self.cfg, self.question("company.gstin"), "12345")
        AGENT.answer(self.cfg, self.question("company.gstin"), "24abcde1234f1z5")
        self.assertEqual(self.cfg["inquiry"]["profile"]["gstin"], "24ABCDE1234F1Z5")
        self.assertEqual(self.cfg["inquiry"]["profile"]["state"], "Gujarat")
        self.assertIsNone(self.question("company.gstin"))
        self.saved.assert_called()

    def test_without_a_company_name_nothing_can_be_sent(self):
        self.cfg["inquiry"]["company"] = ""
        self.assertIn("your company name", jobs.missing(self.cfg))


class OnTheScreen(_World):

    def setUp(self):
        super().setUp()
        self.panel = TodayPanel(self.cfg, owns=lambda f: True, desk=Desk(os.path.join(self.base, "today")))
        self.panel._start = lambda worker: worker.run()

    def ready(self) -> list:
        return [i.proposal.action.idempotency_key for _a, _g, i in self.panel.ready()]

    def test_typing_the_price_on_the_card_makes_the_quotation_ready(self):
        self.panel.show_page("quotes")
        card = self.panel.asking[FLANGE]
        card.box.setText("480")
        card.save.click()
        self.assertIn("quote:INQ-0146", self.ready())
        self.assertNotIn(FLANGE, self.panel.asking)

    def test_a_wrong_answer_is_explained_on_the_card(self):
        self.panel.show_page("quotes")
        card = self.panel.asking[FLANGE]
        card.box.setText("lots")
        card.save.click()
        self.assertIn("like 480", card.problem.text())

    def test_what_i_know_can_be_forgotten(self):
        AGENT.answer(self.cfg, self.question(FLANGE), "480")
        self.panel.show_know()
        self.panel.forgets[FLANGE].click()
        self.assertIsNotNone(self.question(FLANGE))

    def test_that_was_wrong_makes_it_ask_again(self):
        AGENT.answer(self.cfg, self.question(FLANGE), "480")
        self.panel.desk.set_mode(jobs.SEND_QUOTE, Mode.JUST_DO)
        card = next(item for item in self.panel.ready("quotes")
                    if item[2].proposal.action.idempotency_key == "quote:INQ-0146")
        self.panel.send(card[0], card[1], card[2].proposal)
        self.assertEqual(len(self.sent), 1)
        self.panel.show_done()
        self.panel.wrongs["quote:INQ-0146"].click()
        self.assertEqual(self.panel.desk.automatic_jobs(), set())        # back to Ask me first
        self.assertEqual(CB.get_register().find(jobs.rows(self.cfg), "INQ-0146")["Status"], "Quoted")
        self.assertEqual(learning.store(self.cfg).get(FLANGE).status, "forgotten")
        self.assertNotIn("quote:INQ-0146", self.panel.wrongs)            # said once


if __name__ == "__main__":
    unittest.main()
