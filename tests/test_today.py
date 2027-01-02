"""Prism Today, stage 3: the pages show what is really in the files, and with
the switch off nothing changes.

All on made-up data in a temporary folder (devtools/today_demo.sample_data).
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

from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import main_window  # noqa: E402
import plans  # noqa: E402
from addons import registry  # noqa: E402
from addons.inquiry.agent import AGENT  # noqa: E402
from agentkit import pages as P  # noqa: E402
from agentkit import switch  # noqa: E402
from test_gates import GateTest  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets.today_panel import Row, TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])
TODAY = date(2026, 12, 10)


def _figures(page):
    return {f.label: f.value for f in page.figures}


class WhatThePagesSay(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cfg = sample_data(tempfile.mkdtemp(), TODAY)

    def test_inquiry_says_where_its_pages_are(self):
        self.assertIs(registry.resolve(registry.by_key("inquiry").agent), AGENT)

    def test_quotes_counts_the_register_and_lists_what_waits(self):
        page = AGENT.page(self.cfg, "quotes", TODAY)
        self.assertEqual(page.problem, "")
        self.assertEqual(_figures(page), {"Quoted this month": "2", "Orders won": "2", "Waiting for a reply": "2"})
        waiting = [line.left for line in page.needs]
        self.assertIn("Quote Kiran Pumps", waiting)
        self.assertIn("Follow up with Narmada Pumps", waiting)
        self.assertEqual(len(page.rows), 6)
        self.assertTrue(page.rows[0].record.startswith("inquiry:"))

    def test_payments_adds_up_the_bills(self):
        page = AGENT.page(self.cfg, "payments", TODAY)
        self.assertEqual(_figures(page), {"Owed to you": "Rs. 1,86,700.00", "Overdue": "Rs. 64,200.00",
                                          "Came in this month": "Rs. 31,000.00"})
        self.assertTrue(page.rows[0].left.startswith("Shah Traders"))     # the latest payer first

    def test_with_nothing_set_up_it_says_so(self):
        for key in ("quotes", "payments"):
            page = AGENT.page({}, key, TODAY)
            self.assertIn("not set up", page.problem)
        self.assertEqual(AGENT.records({}, TODAY), [])

    def test_a_file_that_cannot_be_read_is_reported_not_raised(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "receivables.json"), "w", encoding="utf-8") as f:
            f.write("{ half")
        page = AGENT.page({"inquiry": {"folder": folder}}, "payments", TODAY)
        self.assertIn("could not read", page.problem)

    def test_anything_can_be_found(self):
        records = AGENT.records(self.cfg, TODAY)
        self.assertEqual(P.search(records, "2041")[0].title, "Bill 2041")
        self.assertEqual(P.search(records, "inq0146")[0].title, "Kiran Pumps")
        self.assertEqual({r.kind for r in P.search(records, "mehta")}, {"Enquiry", "Bill"})
        self.assertEqual(P.search(records, "nobody like this"), [])
        self.assertEqual(P.search(records, "  "), [])

    def test_a_record_leads_to_everything_else_about_that_customer(self):
        records = {r.id: r for r in AGENT.records(self.cfg, TODAY)}
        bill = next(r for r in records.values() if r.title == "Bill 2038")
        linked = {records[i].subtitle.split(" · ")[0] for i in bill.links}
        self.assertEqual(linked, {"INQ-0147", "INQ-0131"})


class TheScreen(unittest.TestCase):

    def setUp(self):
        self.cfg = sample_data(tempfile.mkdtemp())
        self.panel = TodayPanel(self.cfg, owns=lambda feature: True)

    def _rows(self):
        return [r.left for r in self.panel.scroll.widget().findChildren(Row)]

    def test_the_first_screen_is_a_bar_and_one_line_not_a_dashboard(self):
        self.assertIsNotNone(self.panel.bar)
        self.assertEqual(self._rows(), [])                  # no lists until something is asked
        self.assertIn("5 things need you", self.panel.waiting.accessibleName())     # four ready, one to price

    def test_the_one_line_opens_where_the_work_is(self):
        self.panel.waiting.click()
        self.assertEqual(self.panel._where[:2], ("page", "quotes"))

    def test_typing_payments_and_enter_opens_only_payments(self):
        self.panel.bar.setText("who owes me money?")
        self.panel.bar.returnPressed.emit()
        self.assertEqual(self.panel._where, ("page", "payments", "who owes me money?"))
        said = [label.text() for label in self.panel.scroll.widget().findChildren(QLabel)]
        self.assertIn("You asked: “who owes me money?”", said)
        self.assertTrue(any("Shah Traders" in text for text in self._rows()))

    def test_typing_a_bill_number_opens_that_bill_and_back_returns(self):
        self.panel.bar.setText("2041")
        self.panel.bar.returnPressed.emit()
        self.assertEqual(self.panel._where[0], "record")
        self.panel.back()
        self.assertEqual(self.panel._where, ("home",))

    def test_the_bar_stays_at_the_bottom_of_every_page(self):
        for go in (lambda: self.panel.show_page("quotes"), self.panel.show_done, self.panel.show_records):
            self.panel.show_home()
            go()
            self.assertFalse(self.panel.dock.isHidden())
            self.assertIsNotNone(self.panel.bar)
        self.panel.show_home()
        self.assertTrue(self.panel.dock.isHidden())         # on the first screen it is in the middle

    def test_the_next_thing_can_be_asked_from_a_page(self):
        self.panel.show_page("quotes")
        self.panel.bar.setText("2041")
        self.panel.bar.returnPressed.emit()
        self.assertEqual(self.panel._where[0], "record")
        self.panel.back()
        self.assertEqual(self.panel._where[:2], ("page", "quotes"))

    def test_all_records_lists_every_enquiry_and_bill(self):
        self.panel.show_records()
        self.assertEqual(len(self._rows()), len(self.panel._records))

    def without_pages(self):
        """Every shipped add-on has a page now, so pretend only Inquiry does:
        what is left is an add-on with nothing to show here yet."""
        only = [spec for spec in self.panel._specs() if spec[0].key == "inquiry"]
        self.panel._specs = lambda: only
        self.panel.refresh()

    def test_an_add_on_without_pages_opens_its_own_screen(self):
        self.without_pages()
        asked = []
        self.panel.open_addon.connect(asked.append)
        chips = [b for b in self.panel.scroll.widget().findChildren(QPushButton) if b.objectName() == "todayChip"]
        next(b for b in chips if b.text() == "Leads && Outreach").click()
        self.assertEqual(asked, ["leads"])

    def test_every_add_on_has_a_page_of_its_own(self):
        chips = [b for b in self.panel.scroll.widget().findChildren(QPushButton) if b.objectName() == "todayChip"]
        for name, key in (("BOQ", "boq"), ("Boards", "gerber"), ("3D parts", "step"), ("E-mail", "email"),
                          ("Leads", "leads"), ("WhatsApp", "whatsapp")):
            self.panel.show_home()
            chips = [b for b in self.panel.scroll.widget().findChildren(QPushButton) if b.objectName() == "todayChip"]
            next(b for b in chips if b.text() == name).click()
            self.assertEqual(self.panel._where[:2], ("page", key))

    def test_an_ampersand_is_shown_not_swallowed(self):
        self.without_pages()
        texts = [b.text() for b in self.panel.scroll.widget().findChildren(QPushButton)]
        self.assertIn("Leads && Outreach", texts)

    def test_what_is_not_bought_is_not_shown(self):
        panel = TodayPanel(self.cfg, owns=lambda feature: False)
        self.assertEqual(panel.matches("2041"), [])
        self.assertEqual(panel._specs(), [])

    def test_looking_changes_nothing_on_disk(self):
        folder = self.cfg["inquiry"]["folder"]

        def snapshot():
            return {os.path.relpath(os.path.join(d, f), folder): os.path.getmtime(os.path.join(d, f))
                    for d, _dirs, files in os.walk(folder) for f in files}

        before = snapshot()
        for key in ("quotes", "payments"):
            self.panel.show_page(key)
        self.panel.show_record(next(iter(self.panel._records)))
        self.panel.arrive()
        self.assertEqual(snapshot(), before)


class TheSwitch(unittest.TestCase):

    def test_it_is_off_unless_somebody_turns_it_on(self):
        with mock.patch.dict(os.environ, {"PRISM_TODAY": ""}):
            self.assertFalse(switch.is_on({}))
            self.assertFalse(switch.is_on(None))
            self.assertFalse(switch.is_on({"today": "yes"}))
            self.assertTrue(switch.is_on({"today": {"on": True}}))
        with mock.patch.dict(os.environ, {"PRISM_TODAY": "1"}):
            self.assertTrue(switch.is_on({}))


class InTheWindow(GateTest):
    """The other half, switched off, is in test_today_off.py: this app crashes
    on exit when one test process builds two main windows."""

    def test_switched_on_it_has_its_own_row_and_home_stays_home(self):
        self.grant(tuple(plans.FEATURES))
        with mock.patch.dict(os.environ, {"PRISM_TODAY": "1"}):
            win = self._window()
        self.assertIsNotNone(win.today_panel)
        self.assertIn("today", win.sidebar._nav)
        win._handle_command("today")
        self.assertEqual(win.screens.currentIndex(), main_window.TODAY)
        self.assertEqual(win.sidebar.current(), "today")
        win._handle_command("home")
        self.assertEqual(win.screens.currentIndex(), main_window.HOME)
        self.assertEqual(win.sidebar.current(), "home")


if __name__ == "__main__":
    unittest.main()
