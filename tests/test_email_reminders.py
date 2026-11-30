"""Email Outreach's deadline reminders.

The failure that matters is mailing somebody twice, or mailing somebody nobody
agreed to mail. Most of this file is about that. No mail is sent: the mailer's
`send_bulk` is replaced, and the list lives in a temp folder.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.email import reminder_workers as W  # noqa: E402
from addons.email import reminders as R  # noqa: E402
from addons.email import sent_log  # noqa: E402
from addons.email.panel import EmailPanel  # noqa: E402
from addons.email.reminder_dialog import DONE, DATE, ReminderDialog  # noqa: E402

_app = QApplication.instance() or QApplication([])

TODAY = datetime.date(2026, 12, 10)
NOW = 1_000_000.0


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.cfg = {"email": {
            "address": "accounts@example.com", "password": "not-a-real-one",
            "host": "smtp.example.com", "port": 465, "folder": self.folder}}
        self.mailed = []

    def store(self, *people, on=True, **extra):
        def change(d):
            d.update(on=on, subject="Reminder, due {deadline}",
                     body="Dear {name}, {days_late} days late.", **extra)
            R.add_people(d, list(people))
        return R.update(self.cfg, change)

    def states(self):
        return {p["email"]: p["state"] for p in R.load(self.cfg)["people"]}

    def mailer(self, ok=True, error="", raises_before=None, raises_after=None):
        def send_bulk(cfg, recipients, subject, body, files, on_progress=None,
                      should_stop=None, **_kw):
            if raises_before:
                raise raises_before
            email = recipients[0]["email"]
            # What is on disk at the moment the mail leaves.
            self.mailed.append((email, subject, body, self.states()[email]))
            on_progress(1, 1, email, ok, error)
            if raises_after:
                raise raises_after
            return ([email], []) if ok else ([], [(email, error)])
        return mock.patch.object(CB.mailer, "send_bulk", send_bulk)

    def send(self, today=TODAY, now=NOW, **kw):
        return W.send_due(self.cfg, wait=lambda _s: None, today=today, now=now, **kw)


def person(email="a@example.com", deadline="01/12/2026", name="Asha"):
    return R.new_person(name, email, deadline)


class Dates(unittest.TestCase):
    def test_day_comes_first(self):
        for text in ("2026-12-05", "05/12/2026", "5-12-26", "05.12.2026",
                     "5 Dec 2026", "05-Dec-2026", "5th December, 2026",
                     "Dec 5, 2026", "2026-12-05 10:30:00"):
            self.assertEqual(R.parse_deadline(text), "2026-12-05", text)

    def test_not_a_date_is_empty(self):
        for text in ("", "soon", "31/02/2026", "12/31/2026", "5 Foo 2026", "30 days"):
            self.assertEqual(R.parse_deadline(text), "", text)

    def test_shown_so_it_cannot_be_misread(self):
        self.assertEqual(R.show_date("2026-12-05"), "05 Dec 2026")


class Csv(unittest.TestCase):
    def read(self, text, encoding="utf-8"):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "list.csv")
            with open(path, "w", encoding=encoding, newline="") as f:
                f.write(text)
            return R.read_csv(path)

    def test_headed_file_in_any_column_order(self):
        people, skipped = self.read(
            "﻿Invoice date,Due Date,Email,Customer Name\r\n"
            "01/11/2026,01/12/2026,A@Example.com,Asha Traders\r\n"
            "02/11/2026,soon,b@example.com,Bina\r\n"
            "03/11/2026,03/12/2026,,Nobody\r\n")
        self.assertEqual(skipped, 1)
        self.assertEqual([(p["name"], p["email"], p["deadline"]) for p in people],
                         [("Asha Traders", "a@example.com", "2026-12-01"),
                          ("Bina", "b@example.com", "")])
        self.assertEqual(people[1]["deadline_text"], "soon")

    def test_no_header_and_semicolons(self):
        people, _ = self.read("Asha;a@example.com;5 Dec 2026\n")
        self.assertEqual((people[0]["name"], people[0]["deadline"]),
                         ("Asha", "2026-12-05"))

    def test_a_windows_excel_file(self):
        people, _ = self.read("name,email,deadline\nJosé,j@example.com,01/12/2026\n",
                              encoding="cp1252")
        self.assertEqual(people[0]["name"], "José")


class TheList(Case):
    def test_the_deadline_day_itself_is_not_late(self):
        p = person(deadline="10/12/2026")
        self.assertFalse(R.is_due(p, TODAY, NOW))
        self.assertTrue(R.is_due(p, TODAY + datetime.timedelta(days=1), NOW))

    def test_same_address_two_dates_is_two_reminders(self):
        d = R.default()
        self.assertEqual(R.add_people(d, [person(), person(),
                                          person(deadline="02/12/2026")]), 2)

    def test_a_new_date_is_a_new_reminder_but_a_new_name_is_not(self):
        d = R.default()
        R.add_people(d, [person()])
        p = d["people"][0]
        p.update(state=R.SENT, sent_on="2026-12-02")
        R.edit_person(d, p["id"], "name", "Asha B")
        R.edit_person(d, p["id"], "deadline", "01 Dec 2026")      # same day, retyped
        self.assertEqual(p["state"], R.SENT)
        R.edit_person(d, p["id"], "deadline", "20/12/2026")
        self.assertEqual(p["state"], R.WAITING)

    def test_a_row_being_sent_cannot_be_changed_or_removed(self):
        d = R.default()
        R.add_people(d, [person()])
        p = d["people"][0]
        p["state"] = R.SENDING
        self.assertFalse(R.edit_person(d, p["id"], "email", "x@example.com"))
        R.remove(d, {p["id"]})
        self.assertEqual(len(d["people"]), 1)

    def test_a_damaged_file_is_never_overwritten(self):
        with open(R.path(self.cfg), "w", encoding="utf-8") as f:
            f.write("{ half a file")
        with self.assertRaises(R.StoreError):
            R.update(self.cfg, lambda d: d.update(on=True))
        with open(R.path(self.cfg), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{ half a file")

    def test_message_must_be_finished(self):
        self.assertEqual(R.message_problems("Due {deadline}", "Dear {name}"), [])
        codes = R.message_problems("", "Pay {amount} to [Your Company]")
        self.assertEqual([c for c, _ in codes], ["no_subject", "unknown", "blank"])


class Sending(Case):
    def test_only_the_late_ones_and_only_once(self):
        self.store(person(), person("b@example.com", "10/12/2026"))
        with self.mailer():
            self.assertEqual(self.send()["sent"], 1)
            self.assertEqual(self.send()["sent"], 0)
        self.assertEqual([m[0] for m in self.mailed], ["a@example.com"])
        self.assertEqual(self.states(), {"a@example.com": R.SENT,
                                         "b@example.com": R.WAITING})

    def test_it_is_written_down_as_sending_before_the_mail_leaves(self):
        self.store(person())
        with self.mailer():
            self.send()
        _email, subject, body, on_disk = self.mailed[0]
        self.assertEqual(on_disk, R.SENDING)
        self.assertEqual(subject, "Reminder, due 01 Dec 2026")
        self.assertEqual(body, "Dear {name}, 9 days late.")   # the mailer fills it

    def test_it_appears_in_the_sent_log(self):
        self.store(person())
        with self.mailer():
            self.send()
        entry = sent_log.load(self.cfg)[0]
        self.assertEqual(entry["sent"], ["a@example.com"])
        self.assertEqual(entry["from"], "accounts@example.com")

    def test_nothing_when_off_done_or_unfinished(self):
        self.store(person(), on=False)
        with self.mailer():
            self.send()
            R.update(self.cfg, lambda d: (d.update(on=True),
                                          d["people"][0].update(done=True)))
            self.send()
            R.update(self.cfg, lambda d: (d["people"][0].update(done=False),
                                          d.update(body="[amount]")))
            self.send()
        self.assertEqual(self.mailed, [])

    def test_interrupted_is_never_sent_again_by_itself(self):
        self.store(person())
        R.update(self.cfg, lambda d: d["people"][0].update(state=R.SENDING))
        with self.mailer():
            self.send()
        self.assertEqual(self.mailed, [])
        self.assertEqual(self.states()["a@example.com"], R.CHECK)

    def test_sign_in_failure_sends_nothing_and_costs_no_try(self):
        self.store(person(), person("b@example.com"))
        with self.mailer(raises_before=OSError("authentication failed")):
            result = self.send()
        self.assertEqual(result["error"], "sign_in")
        self.assertEqual(set(self.states().values()), {R.WAITING})
        self.assertEqual(R.load(self.cfg)["people"][0]["attempts"], 0)

    def test_an_error_after_the_mail_went_still_counts_as_sent(self):
        self.store(person())
        with self.mailer(raises_after=OSError("could not close")):
            self.send()
        self.assertEqual(self.states()["a@example.com"], R.SENT)

    def test_refused_is_tried_again_later_and_then_given_up(self):
        self.store(person())
        with self.mailer(ok=False, error="550 no such user"):
            for n in range(6):
                self.send(now=NOW + n * R.RETRY_AFTER)
            self.assertEqual(len(self.mailed), R.MAX_ATTEMPTS)
        self.assertEqual(self.states()["a@example.com"], R.FAILED)

    def test_not_retried_within_the_hour(self):
        self.store(person())
        with self.mailer(ok=False, error="550 no"):
            self.send()
            self.send(now=NOW + 60)
        self.assertEqual(len(self.mailed), 1)

    def test_a_timeout_is_left_for_the_person_to_check(self):
        self.store(person())
        with self.mailer(ok=False, error="The read operation timed out"):
            self.send()
            self.send(now=NOW + 10 * R.RETRY_AFTER)
        self.assertEqual(len(self.mailed), 1)
        self.assertEqual(self.states()["a@example.com"], R.CHECK)

    def test_the_daily_limit_holds_the_rest(self):
        self.cfg["email"]["send"] = {"max_per_day": 1}
        self.store(person(), person("b@example.com"))
        with self.mailer():
            result = self.send()
            self.assertEqual((result["sent"], result["held"]), (1, 1))
            self.assertEqual(self.send()["sent"], 0)
        self.assertEqual(len(self.mailed), 1)

    def test_a_removed_sending_account_sends_nothing(self):
        self.store(person(), sender="old@example.com")
        with self.mailer():
            self.assertEqual(self.send()["error"], "no_account")
        self.assertEqual(self.mailed, [])
        self.assertEqual(R.load(self.cfg)["last_error"], "no_account")

    def test_stop_leaves_the_rest_waiting(self):
        self.store(person(), person("b@example.com"))
        with self.mailer():
            self.send(should_stop=lambda: bool(self.mailed))
        self.assertEqual(self.states()["b@example.com"], R.WAITING)


class Clock(Case):
    def clock(self):
        clock = W.ReminderClock(load_config=lambda: self.cfg)
        patch = mock.patch.object(W.ReminderSendWorker, "start")
        self.started = patch.start()
        self.addCleanup(patch.stop)
        return clock

    def test_starts_only_when_on_licensed_and_not_paused(self):
        clock = self.clock()
        self.store(person(), on=False)
        with mock.patch.object(W.licensing, "has", return_value=True):
            self.assertFalse(clock.check())
            R.update(self.cfg, lambda d: d.update(on=True))
            clock.pause()
            self.assertFalse(clock.check())
            self.assertTrue(clock.check(asked=True))
            clock.resume()
            clock.worker = None
            self.assertTrue(clock.check())
        clock.worker = None
        with mock.patch.object(W.licensing, "has", return_value=False):
            self.assertFalse(clock.check(asked=True))

    def test_the_worker_sends_under_its_lock(self):
        self.store(person(deadline="01/01/2020"))
        seen = []
        worker = W.ReminderSendWorker(self.cfg)
        worker.done.connect(seen.append)
        with self.mailer():
            worker.run()
        self.assertEqual(seen[0]["sent"], 1)

    def test_a_second_prism_does_not_send_at_the_same_time(self):
        from PySide6.QtCore import QLockFile
        self.store(person(deadline="01/01/2020"))
        other = QLockFile(R.path(self.cfg) + ".lock")
        other.setStaleLockTime(0)
        self.assertTrue(other.tryLock(0))
        self.addCleanup(other.unlock)
        seen = []
        worker = W.ReminderSendWorker(self.cfg)
        worker.done.connect(seen.append)
        with self.mailer():
            worker.run()
        self.assertEqual(seen, [{"busy": True}])
        self.assertEqual(self.mailed, [])


class _Clock:
    """What the window needs of the clock."""
    def __init__(self):
        self.checks, self.paused = [], False
        self.changed = mock.Mock()

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def check(self, asked=False):
        self.checks.append(asked)
        return True

    def busy(self):
        return False


def answer(button):
    return mock.patch.object(QMessageBox, "question", return_value=button)


class Window(Case):
    def open(self):
        self.clock = _Clock()
        dialog = ReminderDialog(self.cfg, self.clock)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def add(self, dialog, email="a@example.com", date="01/01/2020"):
        dialog.name_edit.setText("Asha")
        dialog.email_edit.setText(email)
        dialog.date_edit.setText(date)
        dialog._add_one()

    def message(self, dialog):
        dialog.subject_edit.setText("Reminder")
        dialog.body_edit.setPlainText("Dear {name}")

    def test_people_are_listed_with_their_dates_and_editable(self):
        dialog = self.open()
        self.add(dialog)
        self.assertEqual(dialog.table.item(0, DATE).text(), "01 Jan 2020")
        dialog.table.item(0, DATE).setText("03/02/2027")
        self.assertEqual(R.load(self.cfg)["people"][0]["deadline"], "2027-02-03")
        dialog.table.item(0, DONE).setCheckState(Qt.Checked)
        self.assertTrue(R.load(self.cfg)["people"][0]["done"])

    def test_a_bad_address_or_date_is_not_added(self):
        dialog = self.open()
        self.add(dialog, email="asha")
        self.add(dialog, date="next week")
        self.assertEqual(R.load(self.cfg)["people"], [])

    def test_csv_fills_the_table(self):
        path = os.path.join(self.folder, "in.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("name,email,deadline\nAsha,a@example.com,01/12/2026\n"
                    "Bina,b@example.com,whenever\n")
        dialog = self.open()
        dialog._load_csv(path)
        self.assertEqual(dialog.table.rowCount(), 2)
        self.assertIn("1 need their date fixed", dialog.status.text())

    def test_switching_on_asks_first_and_no_means_no(self):
        dialog = self.open()
        self.message(dialog)
        self.add(dialog)
        with answer(QMessageBox.No):
            dialog._switch()
        self.assertFalse(R.load(self.cfg)["on"])
        self.assertEqual(self.clock.checks, [])
        with answer(QMessageBox.Yes) as asked:
            dialog._switch()
        self.assertIn("1 are past their deadline", asked.call_args[0][2])
        self.assertTrue(R.load(self.cfg)["on"])
        self.assertEqual(self.clock.checks, [True])

    def test_the_message_is_fixed_while_on(self):
        self.store(person(deadline="01/01/2099"))
        dialog = self.open()
        self.assertTrue(dialog.body_edit.isReadOnly())
        self.assertFalse(dialog.write_btn.isEnabled())
        dialog._switch()
        self.assertFalse(dialog.body_edit.isReadOnly())
        self.assertFalse(R.load(self.cfg)["on"])

    def test_an_unfinished_message_cannot_be_switched_on(self):
        dialog = self.open()
        dialog.subject_edit.setText("Reminder")
        dialog.body_edit.setPlainText("Regards, [Your Name]")
        self.add(dialog)
        dialog._switch()
        self.assertIn("[Your Name]", dialog.status.text())
        self.assertFalse(R.load(self.cfg)["on"])

    def test_someone_late_added_while_on_is_asked_about_on_closing(self):
        self.store(person(deadline="01/01/2099"))
        dialog = self.open()
        self.assertTrue(self.clock.paused)
        self.add(dialog, email="late@example.com")
        with answer(QMessageBox.No):
            dialog.reject()
        self.assertFalse(R.load(self.cfg)["on"])
        self.assertFalse(self.clock.paused)

    def test_closing_with_nothing_new_asks_nothing(self):
        self.store(person(deadline="01/01/2020"))
        dialog = self.open()
        with answer(QMessageBox.No) as asked:
            dialog.reject()
        asked.assert_not_called()
        self.assertTrue(R.load(self.cfg)["on"])

    def test_the_ai_draft_is_asked_once_and_filled_in(self):
        dialog = self.open()
        dialog.details_edit.setPlainText("Payment of our invoice")
        with mock.patch("addons.email.reminder_dialog.DraftWorker") as worker:
            dialog._write_with_ai()
        prompt = worker.call_args[0][1]
        self.assertIn("Payment of our invoice", prompt)
        self.assertIn("{days_late}", prompt)
        dialog._on_draft(CB.get_drafting().Draft(
            text="TITLE: Due {deadline}\nBODY:\nDear {name}, please pay.\nRegards"))
        saved = R.load(self.cfg)
        self.assertEqual(saved["subject"], "Due {deadline}")
        self.assertTrue(saved["body"].startswith("Dear {name}"))
        self.assertFalse(saved["on"])

    def test_the_engine_does_not_strip_the_title_line(self):
        cleaned = CB.get_drafting().clean_reply(
            "TITLE: Due {deadline}\nBODY:\nDear {name}\nRegards")
        self.assertTrue(cleaned.startswith("TITLE:"))

    def test_a_list_damaged_while_open_does_not_stop_the_window_closing(self):
        dialog = self.open()
        with open(R.path(self.cfg), "w", encoding="utf-8") as f:
            f.write("{ half a file")
        dialog.reject()
        self.assertFalse(self.clock.paused)
        with open(R.path(self.cfg), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{ half a file")

    def test_a_damaged_list_is_shown_and_left_alone(self):
        with open(R.path(self.cfg), "w", encoding="utf-8") as f:
            json.dump(["not", "a", "list", "of", "ours"], f)
        dialog = self.open()
        self.assertFalse(dialog.switch_btn.isEnabled())
        dialog.reject()
        with open(R.path(self.cfg), encoding="utf-8") as f:
            self.assertEqual(json.load(f)[0], "not")


class Screen(Case):
    def test_the_email_screen_says_where_reminders_stand(self):
        self.store(person(), person("b@example.com"))
        panel = EmailPanel(self.cfg)
        self.addCleanup(panel.deleteLater)
        self.assertEqual(panel.reminders_btn.text(), "Open reminders")
        self.assertIn("On. 2 listed, 0 mailed.", panel.reminders_line.text())


if __name__ == "__main__":
    unittest.main()
