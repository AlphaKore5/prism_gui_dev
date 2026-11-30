"""Deadline reminders sent by Prism's server, on prism-wa's keyed schedules (email/reminders/sync and /list). The server here is a
stand-in that keeps reminders the way prism-wa's email_pay.py does -- one per key, replaced while it has not gone, never sent
twice -- so nothing leaves the machine. The real engine is tested on Postgres in prism-wa (tests/test_email_payments.py)."""
from __future__ import annotations

import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.email import reminder_server as S  # noqa: E402
from addons.email import reminder_workers as W  # noqa: E402
from addons.email import reminders as R  # noqa: E402
from addons.email import server_send  # noqa: E402
from addons.email.reminder_dialog import ReminderDialog  # noqa: E402

_app = QApplication.instance() or QApplication([])

TODAY = datetime.date(2026, 12, 10)
NOW = datetime.datetime(2026, 12, 10, 11, 0).timestamp()       # 11:00 here, inside the sending hours


class Server:
    """email/* as the licence server answers them, the reminders kept as prism-wa keeps them."""

    def __init__(self):
        self.ladders, self.calls, self.mails = {}, [], []
        self.fail = {}                  # route -> (reason, happens after acting)
        self.refuse = set()             # keys the server refuses (a bad address)

    def __call__(self, route, data):
        self.calls.append(route)
        failure = self.fail.get(route)
        if failure and not failure[1]:
            raise server_send.ServerSendError("refused", failure[0])
        answer = getattr(self, route.replace("email/", "").replace("/", "_"))(data)
        if failure:
            raise server_send.ServerSendError("no answer", failure[0])
        return answer

    def mailboxes_connect(self, data):
        return {"mailbox": {"id": "box1"}}

    def _view(self, key):
        r = self.ladders[key]
        return {"key": key, "state": r["state"], "stop_reason": r.get("stop_reason"), "reply": r.get("reply", ""),
                "sent": [{"step": 0, "state": "sent", "at": r["went"]}] if r.get("went") else [],
                "next": {"key": "after", "at": r["rungs"][0]["at"]} if r["state"] == "active" else None}

    def reminders_sync(self, data):
        out, refused = [], []
        for item in data["invoices"]:
            key = item["key"]
            if key in self.refuse:
                refused.append({"key": key, "reason": "not an e-mail address"})
                continue
            if not item.get("active", True):
                if key in self.ladders and self.ladders[key]["state"] == "active":
                    self.ladders[key].update(state="stopped", stop_reason=item.get("reason"))
                out.append(self._view(key) if key in self.ladders else {"key": key, "state": "none"})
                continue
            assert data.get("mailbox_id") == "box1"
            r = self.ladders.setdefault(key, {"state": "active"})
            r["rungs"] = item["rungs"]
            if not r.get("went"):                       # what has not gone is replaced; what went never goes again
                r.update(state="active", stop_reason=None)
            out.append(self._view(key))
        return {"ladders": out, "refused": refused}

    def reminders_list(self, data):
        return {"ladders": [self._view(k) for k in data["keys"] if k in self.ladders]}

    def goes(self, key, status="sent"):
        r = self.ladders[key]
        if status == "sent":
            self.mails.append(r["rungs"][0])
            r.update(state="done", went="2026-12-11T03:30:00+00:00")
        else:
            r.update(state="stopped", stop_reason=status)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = {"email": {
            "address": "accounts@example.com", "password": "not-a-real-one",
            "host": "smtp.example.com", "port": 465, "folder": tmp.name}}
        self.server = Server()
        server_send.set_transport(self.server)
        self.addCleanup(server_send.set_transport, None)
        local = mock.patch.object(CB.mailer, "send_bulk",
                                  side_effect=AssertionError("sent from here"))
        local.start()
        self.addCleanup(local.stop)

    def store(self, *dates, on=True):
        def change(d):
            d.update(on=on, where="server", subject="Due {deadline}",
                     body="Dear {name}, {days_late} days late.")
            R.add_people(d, [R.new_person("Asha", f"p{i}@example.com", date)
                             for i, date in enumerate(dates)])
        R.update(self.cfg, change)

    def sync(self, now=NOW, **kw):
        return S.sync(self.cfg, self.cfg["email"], "Asia/Kolkata",
                      today=TODAY, now=now, **kw)

    def people(self):
        return R.load(self.cfg)["people"]

    def change(self, fn):
        R.update(self.cfg, fn)

    def only_key(self):
        (key,) = self.server.ladders
        return key


class HandingOver(Case):
    def test_one_reminder_each_the_morning_after_with_the_words_filled(self):
        self.store("2026-12-12", "2026-12-14")
        self.sync()
        self.assertEqual(len(self.server.ladders), 2)
        self.assertEqual({p["state"] for p in self.people()}, {R.SERVER})
        rung = self.server.ladders[S.key_for(self.people()[0])]["rungs"][0]
        when = datetime.datetime.fromisoformat(rung["at"])
        self.assertEqual((when.date(), when.hour), (datetime.date(2026, 12, 13), 9))
        self.assertEqual((rung["subject"], rung["body"]), ("Due 12 Dec 2026", "Dear Asha, 1 days late."))

    def test_a_late_hand_over_goes_in_the_sending_hours(self):
        self.store("2026-12-01")
        self.sync(now=datetime.datetime(2026, 12, 10, 20, 0).timestamp())
        when = datetime.datetime.fromisoformat(self.server.ladders[self.only_key()]["rungs"][0]["at"])
        self.assertEqual((when.date(), when.hour), (datetime.date(2026, 12, 11), 9))

    def test_never_handed_over_twice(self):
        self.store("2026-12-12")
        self.sync()
        self.sync()
        self.assertEqual(len(self.server.ladders), 1)
        self.assertEqual(self.server.calls.count("email/reminders/sync"), 1)

    def test_a_lost_answer_is_asked_again_harmlessly(self):
        self.store("2026-12-12")
        self.server.fail["email/reminders/sync"] = ("timeout", True)       # the server acted; the answer was lost
        out = self.sync()
        self.assertEqual(out["error"], "server")
        self.assertEqual(self.people()[0]["state"], R.HANDING)
        del self.server.fail["email/reminders/sync"]
        self.sync()
        self.assertEqual(len(self.server.ladders), 1)
        self.assertEqual(self.people()[0]["state"], R.SERVER)

    def test_one_that_went_while_the_answer_was_lost_is_not_sent_again(self):
        self.store("2026-12-01")
        self.server.fail["email/reminders/sync"] = ("timeout", True)
        self.sync()
        self.server.goes(self.only_key())
        del self.server.fail["email/reminders/sync"]
        self.sync()
        self.sync()
        self.assertEqual(len(self.server.mails), 1)
        self.assertEqual(self.people()[0]["state"], R.SENT)

    def test_a_refused_address_is_marked_and_not_repeated(self):
        self.store("2026-12-12")
        self.server.refuse.add(S.key_for(self.people()[0]))
        out = self.sync()
        self.assertEqual(out["failed"], 1)
        person = self.people()[0]
        self.assertEqual((person["state"], person["attempts"]), (R.FAILED, R.MAX_ATTEMPTS))
        self.sync()
        self.assertEqual(self.server.calls.count("email/reminders/sync"), 1)

    def test_a_server_that_is_not_ready_changes_nothing(self):
        self.store("2026-12-12")
        self.server.fail["email/mailboxes/connect"] = ("outdated", False)
        out = self.sync()
        self.assertEqual(out["error"], "server")
        self.assertEqual(self.people()[0]["state"], R.WAITING)

    def test_this_computer_sends_nothing_in_server_mode(self):
        self.store("2026-12-01")
        W.run_once(self.cfg)                         # CB.mailer.send_bulk would raise
        self.assertEqual(self.people()[0]["state"], R.SERVER)


class Stopping(Case):
    def setUp(self):
        super().setUp()
        self.store("2026-12-12")
        self.sync()

    def test_done_cancels_that_reminder(self):
        self.change(lambda d: R.set_done(d, d["people"][0]["id"], True))
        self.sync()
        self.assertEqual(self.server.ladders[self.only_key()]["state"], "stopped")
        self.assertEqual(self.people()[0]["state"], R.WAITING)
        self.assertEqual(R.load(self.cfg)["cancel"], [])

    def test_done_after_it_went_stays_sent(self):
        self.server.goes(self.only_key())
        self.change(lambda d: R.set_done(d, d["people"][0]["id"], True))
        self.sync()
        self.assertEqual((self.people()[0]["state"], self.people()[0]["sent_on"]), (R.SENT, "2026-12-11"))

    def test_unticking_before_it_is_cancelled_keeps_the_reminder(self):
        pid = self.people()[0]["id"]
        self.change(lambda d: R.set_done(d, pid, True))
        self.change(lambda d: R.set_done(d, pid, False))
        self.sync()
        self.assertEqual(self.server.ladders[self.only_key()]["state"], "active")

    def test_a_new_date_cancels_the_old_reminder_and_makes_a_new_one(self):
        old = self.only_key()
        pid = self.people()[0]["id"]
        self.change(lambda d: R.edit_person(d, pid, "deadline", "2026-12-20"))
        self.sync()
        self.assertEqual(self.server.ladders[old]["state"], "stopped")
        new = S.key_for(self.people()[0])
        self.assertNotEqual(new, old)
        self.assertEqual(self.server.ladders[new]["state"], "active")

    def test_while_a_cancel_fails_no_new_reminder_is_made(self):
        pid = self.people()[0]["id"]
        self.change(lambda d: R.edit_person(d, pid, "deadline", "2026-12-20"))
        self.server.fail["email/reminders/sync"] = ("timeout", False)
        self.sync()
        self.assertEqual(len(self.server.ladders), 1)
        self.assertTrue(R.load(self.cfg)["cancel"])

    def test_removing_and_switching_off_cancel(self):
        self.store("2026-12-13")
        self.sync()
        first, second = [S.key_for(p) for p in self.people()]
        self.change(lambda d: R.remove(d, {d["people"][0]["id"]}))
        self.change(lambda d: d.update(on=False))
        self.sync()
        self.assertEqual({self.server.ladders[first]["state"], self.server.ladders[second]["state"]}, {"stopped"})

    def test_done_while_a_hand_over_had_no_answer_still_stops_it(self):
        self.store("2026-12-13")
        self.server.fail["email/reminders/sync"] = ("timeout", True)
        self.sync()
        del self.server.fail["email/reminders/sync"]
        pending = next(p for p in self.people() if p["state"] == R.HANDING)
        self.change(lambda d: R.set_done(d, pending["id"], True))
        self.sync()
        self.assertEqual(self.server.ladders[pending["server_id"]]["state"], "stopped")

    def test_the_clock_still_looks_when_off_with_reminders_left(self):
        self.change(lambda d: d.update(on=False))
        self.assertTrue(R.on_server(R.load(self.cfg)))


class ReadingBack(Case):
    def test_sent_and_bounced(self):
        self.store("2026-12-12", "2026-12-13")
        self.sync()
        first, second = [S.key_for(p) for p in self.people()]
        self.server.goes(first)
        self.server.goes(second, status="bounced")
        out = self.sync()
        self.assertEqual((out["sent"], out["failed"]), (1, 1))
        states = [p["state"] for p in self.people()]
        self.assertEqual(states, [R.SENT, R.FAILED])

    def test_a_reminder_the_server_forgot_is_not_repeated(self):
        self.store("2026-12-12")
        self.sync()
        self.server.ladders.clear()
        self.sync()
        self.assertEqual(self.people()[0]["state"], R.CHECK)
        self.assertEqual(len(self.server.ladders), 0)


class OnceOnly(unittest.TestCase):
    def test_creating_a_send_is_never_retried_by_itself_and_a_keyed_sync_may_be(self):
        seen = {}
        with mock.patch("licensing.client.call",
                        side_effect=lambda ep, body, **kw: seen.update({ep: kw["retries"]}) or {}), \
                mock.patch.object(server_send, "direct", return_value=None):
            server_send.call("email/blasts/create")
            server_send.call("email/blasts/test")
            server_send.call("email/reminders/sync")
        self.assertEqual(seen["/v1/outreach/email/blasts/create"], 0)
        self.assertEqual(seen["/v1/outreach/email/blasts/test"], 0)
        # Keyed: asking again replaces the same reminder, so a retry is harmless.
        self.assertEqual(seen["/v1/outreach/email/reminders/sync"], server_send.RETRIES)


class Window(Case):
    def test_choosing_the_server_is_asked_about_in_words(self):
        clock = mock.Mock()
        dialog = ReminderDialog(self.cfg, clock)
        self.addCleanup(dialog.deleteLater)
        dialog.server_check.setChecked(True)
        dialog.subject_edit.setText("Due")
        dialog.body_edit.setPlainText("Dear {name}")
        dialog.name_edit.setText("Asha")
        dialog.email_edit.setText("a@example.com")
        dialog.date_edit.setText("01/01/2099")
        dialog._add_one()
        with mock.patch.object(QMessageBox, "question",
                               return_value=QMessageBox.Yes) as asked:
            dialog._switch()
        self.assertIn("password is sent to Prism's server", asked.call_args[0][2])
        self.assertEqual(R.load(self.cfg)["where"], "server")
        self.assertFalse(dialog.server_check.isEnabled())


if __name__ == "__main__":
    unittest.main()
