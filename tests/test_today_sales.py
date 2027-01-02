"""Prism Today, stage 11: Leads, E-mail outreach and WhatsApp each have a page,
and none of them can send or spend anything from it.

Files are real and made here; the WhatsApp server is replaced.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import paths  # noqa: E402
import send_ledger  # noqa: E402
from addons.email import reminders  # noqa: E402
from addons.email.agent import AGENT as EMAIL  # noqa: E402
from addons.leads import contacts, deals  # noqa: E402
from addons.leads.agent import AGENT as LEADS  # noqa: E402
from addons.whatsapp.agent import AGENT as WHATSAPP  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from prospector.models import Lead  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])


class _Sales(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = sample_data(os.path.join(self.folder, "inquiries"))
        self.cfg["email"]["folder"] = os.path.join(self.folder, "mail")
        patch = mock.patch.object(paths, "user_dir", lambda *parts: os.path.join(self.folder, "user", *parts))
        patch.start()
        self.addCleanup(patch.stop)
        self.leads = paths.user_dir("leads", "contacts")


class Leads(_Sales):
    def test_nothing_saved_says_how_to_start(self):
        page = LEADS.page(self.cfg, "leads", date.today())
        self.assertIn("No saved leads", page.problem)

    def test_a_task_due_today_and_a_stalled_deal_need_the_owner(self):
        anil = Lead(name="Anil Desai", company="Desai Fabricators", email="anil@desaifab.example")
        contacts.save(self.leads, [anil], via="save")
        contacts.add_task(self.leads, anil, "Call about the quote", date.today().isoformat())
        deals.add(self.leads, "L bracket order", "Desai Fabricators", 420000, stage="Proposal")
        page = LEADS.page(self.cfg, "leads", date.today())
        self.assertEqual([line.left for line in page.needs], ["Anil Desai · Desai Fabricators"])
        self.assertEqual([f.value for f in page.figures], ["1", "1", "1 · Rs. 4.2L"])
        self.assertEqual(len(LEADS.records(self.cfg, date.today())), 2)

    def test_it_has_no_way_to_send_or_spend(self):
        for name in ("proposals", "run", "jobs", "refresh"):
            self.assertFalse(hasattr(LEADS, name), name)

    def test_a_lot_of_follow_ups_do_not_fill_the_first_screen(self):
        people = [Lead(name=f"Person {n}", company=f"Firm {n}", email=f"p{n}@firm{n}.example") for n in range(12)]
        contacts.save(self.leads, people, via="save")
        for person in people:
            contacts.add_task(self.leads, person, "Call", date.today().isoformat())
        page = LEADS.page(self.cfg, "leads", date.today())
        self.assertEqual(len(page.needs), 5)
        self.assertEqual(page.figures[0].value, "12")


class Email(_Sales):
    def sent(self, subject, to="a@b.example"):
        send_ledger.record(self.cfg, to=[{"email": to, "name": ""}], subject=subject, body="", sent=[to],
                           failed=[], attachments=[])

    def test_nothing_sent_yet(self):
        self.assertIn("Nothing has been sent", EMAIL.page(self.cfg, "email", date.today()).problem)

    def test_what_went_out_is_counted_and_listed(self):
        self.sent("Our flanges")
        self.sent("Our brackets", "c@d.example")
        page = EMAIL.page(self.cfg, "email", date.today())
        self.assertEqual(page.figures[0].value, "2")
        self.assertEqual(len(page.rows), 2)
        self.assertEqual(page.needs, ())

    def test_a_reminder_that_did_not_go_needs_a_look(self):
        def add(data):
            person = reminders.new_person("Vishwa Valves", "accounts@vishwa.example", "05-12-2026")
            person["state"], person["error"] = reminders.FAILED, "refused"
            data["people"].append(person)

        reminders.update(self.cfg, add)
        [need] = EMAIL.page(self.cfg, "email", date.today()).needs
        self.assertIn("Vishwa Valves", need.left)

    def test_a_damaged_reminder_list_is_said_not_hidden(self):
        os.makedirs(self.cfg["email"]["folder"], exist_ok=True)
        with open(reminders.path(self.cfg), "w") as f:
            f.write("{ not json")
        self.assertIn("could not read your reminder list", EMAIL.page(self.cfg, "email", date.today()).problem)

    def test_it_has_no_way_to_send(self):
        for name in ("proposals", "run", "jobs"):
            self.assertFalse(hasattr(EMAIL, name), name)


class WhatsApp(_Sales):
    CHATS = [{"id": "c1", "status": "requesting", "contact_name": "Hiren Mehta", "contact_phone": "98250 12345",
              "last_text": "Can I talk to someone about my order?", "last_active_at": "2026-12-11"},
             {"id": "c2", "status": "bot", "contact_name": "Kiran", "last_text": "Thanks!"}]

    def setUp(self):
        super().setUp()
        patch = mock.patch("addons.whatsapp.license_client.platform", return_value={"conversations": self.CHATS})
        self.server = patch.start()
        self.addCleanup(patch.stop)

    def test_before_the_first_look_it_says_so(self):
        self.assertIn("not looked", WHATSAPP.page(self.cfg, "whatsapp", date.today()).problem)

    def test_a_chat_asking_for_a_person_needs_the_owner(self):
        WHATSAPP.refresh(self.cfg)
        page = WHATSAPP.page(self.cfg, "whatsapp", date.today())
        self.assertEqual([n.left for n in page.needs], ["Hiren Mehta needs a person"])
        self.assertEqual([f.value for f in page.figures[:2]], ["1", "2"])
        self.assertEqual(len(WHATSAPP.records(self.cfg, date.today())), 2)

    def test_an_unreachable_server_keeps_what_was_last_seen(self):
        WHATSAPP.refresh(self.cfg)
        self.server.side_effect = RuntimeError("no internet")
        WHATSAPP.refresh(self.cfg)
        page = WHATSAPP.page(self.cfg, "whatsapp", date.today())
        self.assertIn("could not reach WhatsApp", page.problem)
        self.assertEqual(len(page.needs), 1)

    def test_it_is_asked_again_only_after_a_few_minutes(self):
        with mock.patch("licensing.state") as state:
            state.return_value.license_id = "lic_x"
            WHATSAPP.refresh(self.cfg)
            self.assertFalse(WHATSAPP.refresh_due(self.cfg))
            self.assertTrue(WHATSAPP.refresh_due(self.cfg, time.time() + 600))

    def test_without_a_licence_the_server_is_never_asked(self):
        with mock.patch("licensing.state") as state:
            state.return_value.license_id = ""
            self.assertFalse(WHATSAPP.refresh_due(self.cfg))

    def test_it_has_no_way_to_send(self):
        for name in ("proposals", "run", "jobs"):
            self.assertFalse(hasattr(WHATSAPP, name), name)


class OnTheScreen(_Sales):
    def test_the_three_pages_are_there_and_a_waiting_chat_is_counted(self):
        with mock.patch("addons.whatsapp.license_client.platform", return_value={"conversations": WhatsApp.CHATS}):
            WHATSAPP.refresh(self.cfg)
        panel = TodayPanel(self.cfg, owns=lambda feature: True, desk=Desk(os.path.join(self.folder, "today")))
        self.addCleanup(panel.deleteLater)
        panel._start = lambda worker: worker.run()
        keys = {spec.key for _a, _g, spec in panel._specs()}
        self.assertTrue({"leads", "email", "whatsapp"} <= keys)
        panel.show_page("whatsapp")
        self.assertEqual(panel._where[:2], ("page", "whatsapp"))
        panel.show_home()
        self.assertIn("need", panel.waiting.accessibleName())

    def test_looking_for_new_work_never_asks_the_server_without_a_licence(self):
        panel = TodayPanel(self.cfg, owns=lambda feature: True, desk=Desk(os.path.join(self.folder, "today")))
        self.addCleanup(panel.deleteLater)
        panel._start = lambda worker: worker.run()
        with mock.patch("addons.whatsapp.license_client.platform") as ask, \
                mock.patch("licensing.state") as state:
            state.return_value.license_id = ""
            panel.look_for_drawings()
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
