"""Prism Today, stage 5: what goes by itself, and everything that stops it.

No mail server: jobs.deliver is replaced. The clock is the test's own.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication, QFrame, QLabel  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import jobs  # noqa: E402
from addons.inquiry.agent import AGENT  # noqa: E402
from agentkit import rules  # noqa: E402
from agentkit.contracts import Mode  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets import today_tray  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

QUOTE, CHASE, PAYMENT = jobs.SEND_QUOTE, jobs.FOLLOW_UP, jobs.PAYMENT_REMINDER


class Clock:
    def __init__(self):
        self.now = datetime.combine(date.today(), time(11, 0))

    def __call__(self):
        return self.now


class _World(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = sample_data(os.path.join(self.folder, "inquiries"))
        self.clock = Clock()
        self.sent = []
        self.answer = None
        self.real_good_time = rules._good_time
        for patch in (mock.patch.object(jobs, "deliver", self.deliver),
                      mock.patch.object(CB.config, "save_artifact"),
                      mock.patch.object(rules, "_good_time", lambda settings, moment: True),
                      mock.patch.dict(jobs._mail_read, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.read_mail()
        self.panel = self.open_prism()

    def deliver(self, cfg, recipients, subject, body, files):
        if isinstance(self.answer, Exception):
            raise self.answer
        if self.answer:
            return [], [(recipients[0]["email"], self.answer)]
        self.sent.append(recipients[0]["email"])
        return [recipients[0]["email"]], []

    def open_prism(self, owns=lambda feature: True):
        desk = Desk(os.path.join(self.folder, "today"), clock=self.clock)
        panel = TodayPanel(self.cfg, owns=owns, desk=desk)
        panel._start = lambda worker: worker.run()          # in place, no thread
        return panel

    def read_mail(self):
        jobs.mail_checked(self.cfg["inquiry"]["folder"], self.clock.now)

    def wait(self, minutes: int, *, mail: bool = True):
        self.clock.now += timedelta(minutes=minutes)
        if mail:
            self.read_mail()
        self.panel.tick()

    def going(self) -> set:
        return {q.job for q in self.panel.desk.queued()}

    def ready(self) -> list:
        return [item.proposal.action.summary for _a, _g, item in self.panel.ready()]

    def customer_writes(self, address: str):
        CB.get_worklist().append(self.cfg["inquiry"]["folder"], "arrived", [
            {"message_id": "<1@x>", "from_addr": address, "from_name": "", "subject": "Re: quotation", "body": "",
             "date": date.today().isoformat()}])

    def texts(self) -> list:
        return [label.text() for label in self.panel.scroll.widget().findChildren(QLabel)]


class GoingByItself(_World):

    def test_out_of_the_box_nothing_goes_by_itself(self):
        for _ in range(3):
            self.wait(60)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.panel.desk.automatic_jobs(), set())
        self.assertFalse(os.path.exists(self.panel.desk.folder))        # and nothing was written

    def test_just_do_it_waits_ten_minutes_then_sends_once(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.assertEqual(self.going(), {CHASE})
        self.wait(9)
        self.assertEqual(self.sent, [])
        self.wait(2)
        self.assertEqual(self.sent, ["stores@narmadapumps.example"])
        for _ in range(3):
            self.wait(60)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([alone for _what, _when, alone in self.panel.desk.done_today()], [True])

    def test_only_the_job_that_was_chosen_goes(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        for _ in range(5):
            self.wait(11)
        self.assertEqual(self.sent, ["stores@narmadapumps.example"])

    def test_one_at_a_time_never_a_burst(self):
        for job in (QUOTE, CHASE, PAYMENT):
            self.panel.choose(job, Mode.JUST_DO)
        self.wait(11)
        self.assertEqual(len(self.sent), 1)
        self.wait(1)
        self.assertEqual(len(self.sent), 2)
        self.wait(1)
        self.wait(1)
        self.assertEqual(len(self.sent), 3)

    # ── what it still asks about ─────────────────────────────────────────
    def test_someone_never_written_to_is_asked_about(self):
        self.panel.choose(PAYMENT, Mode.JUST_DO)
        for _ in range(3):
            self.wait(11)
        self.assertNotIn("accounts@jayind.example", self.sent)
        self.assertIn("Remind Jay Industries about Rs. 22,900.00", self.ready())
        self.panel.show_page("payments")
        self.assertTrue(any("never written to accounts@jayind.example" in t for t in self.texts()))

    def test_a_big_quotation_is_asked_about(self):
        with open(self.cfg["inquiry"]["rate_list"], "w", encoding="utf-8") as f:
            f.write("Code,Description,Unit,Rate\nBR-12,L bracket 12 mm,nos,900\n")
        self.panel.choose(QUOTE, Mode.JUST_DO)
        self.wait(11)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.going(), set())

    def test_a_customer_who_wrote_is_not_chased(self):
        self.customer_writes("stores@narmadapumps.example")
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(11)
        self.assertEqual(self.sent, [])
        self.panel.show_page("quotes")
        self.assertTrue(any("They have written to you" in t for t in self.texts()))

    def test_a_customer_who_writes_while_it_is_waiting_is_not_chased(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.customer_writes("stores@narmadapumps.example")
        self.wait(11)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.going(), set())
        self.assertIn("Follow up with Narmada Pumps", self.ready())

    # ── the mail ─────────────────────────────────────────────────────────
    def test_nothing_goes_until_the_mail_has_been_read(self):
        jobs._mail_read.clear()
        asked = []
        self.panel.check_mail.connect(lambda: asked.append(True))
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(30, mail=False)
        self.assertEqual((self.sent, self.going()), ([], set()))
        self.assertTrue(asked)

    def test_if_the_mail_has_not_been_read_lately_what_is_waiting_stays_put(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(40, mail=False)
        self.assertEqual(self.sent, [])
        self.wait(1)                        # the mail is read again
        self.assertEqual(len(self.sent), 1)

    # ── the owner stopping it ────────────────────────────────────────────
    def test_a_setting_changed_elsewhere_is_seen_at_once(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        changed = {**self.cfg, "inquiry": {**self.cfg["inquiry"], "auto_followup": True}}
        self.panel.current_cfg = lambda: changed            # Settings saved: a new dictionary
        self.wait(11)
        self.assertEqual(self.sent, [])

    def test_a_broken_file_stops_it_quietly(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        with mock.patch.object(AGENT.__class__, "needs_mail", side_effect=OSError("open in Excel")), \
                self.assertLogs("prism.today", "WARNING"):
            self.wait(11)
        self.assertEqual(self.sent, [])

    def test_stop_means_it_does_not_go(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.show_page("quotes")
        card = next(f for f in self.panel.scroll.widget().findChildren(QFrame)
                    if getattr(f, "proposal", None) is not None and "stop" in f.buttons)
        card.buttons["stop"].click()
        for _ in range(3):
            self.wait(60)
        self.assertEqual(self.sent, [])
        self.assertIn("Follow up with Narmada Pumps", self.ready())

    def test_send_now_sends_at_once_and_only_once(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        _queued, addon, agent, proposal = self.panel.queued()[0]
        self.panel.send(addon, agent, proposal)
        self.wait(60)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([alone for _what, _when, alone in self.panel.desk.done_today()], [False])

    def test_pause_holds_everything_and_starting_again_waits_again(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.pause(True)
        self.wait(60)
        self.assertEqual(self.sent, [])
        self.panel.pause(False)
        self.panel.tick()
        self.assertEqual(self.sent, [])     # not the moment it is switched back on
        self.wait(11)
        self.assertEqual(len(self.sent), 1)

    def test_back_to_ask_me_first_takes_it_off_the_queue(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.choose(CHASE, Mode.ASK_FIRST)
        self.wait(60)
        self.assertEqual((self.sent, self.going()), ([], set()))

    # ── other things that stop it ────────────────────────────────────────
    def test_if_email_inquiries_already_follows_up_prism_does_not(self):
        self.cfg["inquiry"]["auto_followup"] = True
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(60)
        self.assertEqual(self.sent, [])
        self.panel.show_rules()
        self.assertNotIn(CHASE, self.panel.choices)
        self.assertTrue(any("already does this by itself" in t for t in self.texts()))

    def test_outside_sending_hours_nothing_is_lined_up(self):
        self.clock.now = datetime.combine(date.today(), time(22, 0))
        self.read_mail()
        with mock.patch.object(rules, "_good_time", self.real_good_time):
            self.panel.choose(CHASE, Mode.JUST_DO)
            self.wait(11)
        self.assertEqual((self.sent, self.going()), ([], set()))

    def test_after_prism_restarts_it_waits_the_full_ten_minutes_again(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel._lock.unlock()
        self.clock.now += timedelta(hours=1)
        self.panel = self.open_prism()
        self.wait(1)
        self.assertEqual(self.sent, [])
        self.wait(11)
        self.assertEqual(len(self.sent), 1)

    def test_a_second_copy_of_prism_does_not_work_by_itself(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        second = self.open_prism()
        self.clock.now += timedelta(minutes=11)
        self.read_mail()
        second.tick()
        self.assertEqual(self.sent, [])

    def test_a_refused_mail_is_not_tried_again_by_itself(self):
        self.answer = "535 password not accepted"
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(11)
        self.answer = None
        for _ in range(3):
            self.wait(60)
        self.assertEqual(self.sent, [])
        self.assertIn("Follow up with Narmada Pumps", self.ready())

    def test_a_dropped_connection_is_never_tried_again_by_itself(self):
        self.answer = TimeoutError("the connection timed out")
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.wait(11)
        self.answer = None
        for _ in range(3):
            self.wait(60)
        self.assertEqual(self.sent, [])
        self.assertEqual([i.state for _a, _g, i in self.panel.ready("quotes") if i.state], ["unsure"])

    def test_what_is_not_bought_does_not_go(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel._lock.unlock()
        self.panel = self.open_prism(owns=lambda feature: False)
        self.wait(60)
        self.assertEqual(self.sent, [])

    def test_a_damaged_settings_file_means_ask_about_everything(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        with open(os.path.join(self.panel.desk.folder, "settings.json"), "w") as f:
            f.write("{ half a fi")
        self.wait(60)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.panel.desk.automatic_jobs(), set())


class OnTheScreen(_World):

    def test_every_job_starts_on_ask_me_first_and_one_click_changes_it(self):
        self.panel.show_rules()
        self.assertEqual(set(self.panel.choices), {QUOTE, CHASE, PAYMENT})
        self.assertTrue(all(c[Mode.ASK_FIRST].isChecked() for c in self.panel.choices.values()))
        self.panel.choices[CHASE][Mode.JUST_DO].click()
        self.assertEqual(self.panel.desk.automatic_jobs(), {CHASE})
        self.assertTrue(self.panel.choices[CHASE][Mode.JUST_DO].isChecked())
        self.assertTrue(any("above Rs. 1,00,000" in t for t in self.texts()))

    def test_the_first_screen_says_what_is_about_to_go(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.show_home()
        self.assertIn("Going by itself at", self.panel.going.text())
        self.assertIn("4 things need you", self.panel.waiting.accessibleName())     # the follow-up is not one

    def test_a_tick_never_wipes_what_is_being_typed(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.show_home()
        self.panel.bar.setText("meht")
        self.wait(11)
        self.assertEqual(self.panel.bar.text(), "meht")
        self.assertEqual(len(self.sent), 1)


class Closing(_World):

    def stays(self, *, by_the_owner: bool) -> bool:
        window = SimpleNamespace(today_panel=self.panel)
        event = SimpleNamespace(spontaneous=lambda: by_the_owner)
        with mock.patch.object(today_tray.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            return today_tray.should_stay(window, event)

    def test_it_closes_as_always_when_nothing_goes_by_itself(self):
        self.assertFalse(self.stays(by_the_owner=True))

    def test_it_stays_by_the_clock_when_it_has_work(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.assertTrue(self.stays(by_the_owner=True))

    def test_an_update_or_a_shutdown_still_closes_it(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.assertFalse(self.stays(by_the_owner=False))

    def test_paused_it_closes(self):
        self.panel.choose(CHASE, Mode.JUST_DO)
        self.panel.pause(True)
        self.assertFalse(self.stays(by_the_owner=True))


class ReadingTheMail(unittest.TestCase):
    """The Inquiry screen says the mail is known only after a clean, complete read."""

    def note(self, error: str, read: int, mailboxes: int) -> bool:
        from addons.inquiry import dialog
        folder = tempfile.mkdtemp()
        screen = SimpleNamespace(cfg={}, _partial=[None] * read, _root=lambda: folder)
        with mock.patch.dict(jobs._mail_read, clear=True), \
                mock.patch.object(dialog, "active_accounts_of", return_value=[{}] * mailboxes):
            dialog.InquiryDialog._note_mail_read(screen, SimpleNamespace(error=error))
            return not jobs.needs_mail({"inquiry": {"folder": folder}}, datetime.now())

    def test_a_clean_read_of_every_mailbox_counts(self):
        self.assertTrue(self.note("", 2, 2))

    def test_an_error_does_not_count(self):
        self.assertFalse(self.note("the server did not answer", 2, 2))

    def test_a_mailbox_that_was_skipped_does_not_count(self):
        self.assertFalse(self.note("", 1, 2))

    def test_inquiry_offers_everything_the_clock_asks_for(self):
        for name in ("taken", "needs_mail", "hold", "new_recipients", "job_names"):
            self.assertTrue(hasattr(AGENT, name))


if __name__ == "__main__":
    unittest.main()
