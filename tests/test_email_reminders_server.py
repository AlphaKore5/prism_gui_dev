"""Deadline reminders sent by Prism's server. The server here is a stand-in
that keeps sends the way prism-wa does; nothing leaves the machine."""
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
NOW = 1_800_000_000.0


class Server:
    """email/* as the licence server answers them."""

    def __init__(self):
        self.blasts, self.calls = {}, []
        self.fail = {}                  # route -> (reason, happens after acting)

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

    def blasts_create(self, data):
        key = f"b{len(self.blasts) + 1}"
        self.blasts[key] = dict(data, id=key, state="sending", status="waiting")
        return {"blast": {"id": key}, "skipped": []}

    def blasts_list(self, data):
        return {"blasts": list(self.blasts.values())}

    def blasts_get(self, data):
        return {"blast": self._one(data)}

    def blasts_people(self, data):
        b = self._one(data)
        return {"people": [{"email": b["recipients"][0]["email"],
                            "status": b["status"], "error": ""}]}

    def blasts_stop(self, data):
        b = self._one(data)
        if b["state"] != "sending":
            raise server_send.ServerSendError("finished", "wrong_state")
        b.update(state="stopped", status="cancelled")
        return {"blast": b}

    def _one(self, data):
        if data["blast_id"] not in self.blasts:
            raise server_send.ServerSendError("no such send", "unknown_blast")
        return self.blasts[data["blast_id"]]

    def goes(self, key, status="sent"):
        self.blasts[key].update(state="done", status=status)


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


class HandingOver(Case):
    def test_one_send_each_starting_the_morning_after(self):
        self.store("20/12/2026", "01/12/2026")
        self.sync()
        self.assertEqual([p["state"] for p in self.people()], [R.SERVER, R.SERVER])
        first = self.server.blasts["b1"]
        start = datetime.datetime.fromisoformat(first["start_at"]).astimezone()
        self.assertEqual((start.date(), start.hour), (datetime.date(2026, 12, 21), 9))
        self.assertEqual(first["body"], "Dear {name}, 1 days late.")
        self.assertEqual(self.server.blasts["b2"]["body"], "Dear {name}, 9 days late.")
        self.assertEqual((first["start_hour"], first["end_hour"]), (9, 18))

    def test_never_handed_over_twice(self):
        self.store("20/12/2026")
        for _ in range(3):
            self.sync()
        self.assertEqual(len(self.server.blasts), 1)

    def test_a_lost_answer_is_found_again_not_repeated(self):
        self.store("20/12/2026")
        self.server.fail["email/blasts/create"] = ("unreachable", True)
        self.assertEqual(self.sync()["error"], "server")
        self.assertEqual(self.people()[0]["state"], R.HANDING)
        self.server.fail.clear()
        self.sync(now=NOW + 1)
        self.assertEqual(self.people()[0]["state"], R.SERVER)
        self.assertEqual(len(self.server.blasts), 1)

    def test_a_gateway_error_is_not_taken_as_a_refusal(self):
        self.store("20/12/2026")
        self.server.fail["email/blasts/create"] = ("OUTREACH_ERROR", True)
        self.sync()
        self.assertEqual(self.people()[0]["state"], R.HANDING)

    def test_one_that_never_arrived_is_only_repeated_after_a_wait(self):
        self.store("20/12/2026")
        self.server.fail["email/blasts/create"] = ("unreachable", False)
        self.sync()
        self.server.fail.clear()
        self.sync(now=NOW + 10)
        self.assertEqual(self.people()[0]["state"], R.HANDING)
        self.sync(now=NOW + S.LOST_AFTER + 1)
        self.assertEqual(self.people()[0]["state"], R.SERVER)
        self.assertEqual(len(self.server.blasts), 1)

    def test_a_server_that_is_not_ready_changes_nothing(self):
        self.store("20/12/2026")
        self.server.fail["email/mailboxes/connect"] = ("outdated", False)
        self.assertEqual(self.sync()["error"], "server")
        self.assertEqual(self.people()[0]["state"], R.WAITING)

    def test_this_computer_sends_nothing_in_server_mode(self):
        self.store("01/12/2026")
        self.assertEqual(W.send_due(self.cfg, today=TODAY)["sent"], 0)


class Stopping(Case):
    def handed(self):
        self.store("20/12/2026")
        self.sync()
        return self.people()[0]["id"]

    def test_done_cancels_that_send(self):
        who = self.handed()
        self.change(lambda d: R.set_done(d, who, True))
        self.sync(cancel_only=True)
        self.assertEqual(self.server.blasts["b1"]["state"], "stopped")
        self.assertEqual(self.people()[0]["state"], R.WAITING)
        self.sync()
        self.assertEqual(len(self.server.blasts), 1)    # done: not handed again

    def test_done_after_it_went_stays_sent(self):
        who = self.handed()
        self.server.goes("b1")
        self.change(lambda d: R.set_done(d, who, True))
        self.sync()
        self.change(lambda d: R.set_done(d, who, False))
        self.sync()
        self.assertEqual(self.people()[0]["state"], R.SENT)
        self.assertEqual(len(self.server.blasts), 1)

    def test_unticking_before_it_is_cancelled_keeps_the_send(self):
        who = self.handed()
        self.change(lambda d: R.set_done(d, who, True))
        self.change(lambda d: R.set_done(d, who, False))
        self.sync()
        self.assertEqual(self.server.blasts["b1"]["state"], "sending")

    def test_a_new_date_cancels_the_old_send_first(self):
        who = self.handed()
        self.change(lambda d: R.edit_person(d, who, "deadline", "25/12/2026"))
        self.sync()
        self.assertEqual(self.server.blasts["b1"]["state"], "stopped")
        self.assertEqual(self.server.blasts["b2"]["state"], "sending")

    def test_while_a_cancel_fails_no_second_send_is_made(self):
        who = self.handed()
        self.change(lambda d: R.edit_person(d, who, "deadline", "25/12/2026"))
        self.server.fail["email/blasts/stop"] = ("unreachable", False)
        self.sync()
        self.assertEqual(len(self.server.blasts), 1)
        self.assertEqual(len(R.load(self.cfg)["cancel"]), 1)

    def test_removing_and_switching_off_cancel(self):
        self.store("20/12/2026", "21/12/2026")
        self.sync()
        first = self.people()[0]["id"]
        self.change(lambda d: R.remove(d, {first}))
        self.change(lambda d: d.update(on=False))
        self.sync()
        self.assertEqual({b["state"] for b in self.server.blasts.values()}, {"stopped"})
        self.assertEqual(R.load(self.cfg)["cancel"], [])

    def test_the_clock_still_looks_when_off_with_sends_left(self):
        self.handed()
        self.change(lambda d: d.update(on=False))
        clock = W.ReminderClock(load_config=lambda: self.cfg)
        with mock.patch.object(W.licensing, "has", return_value=True), \
                mock.patch.object(W.ReminderSendWorker, "start"):
            self.assertTrue(clock.check())


class ReadingBack(Case):
    def test_sent_and_bounced(self):
        self.store("20/12/2026", "21/12/2026")
        self.sync()
        self.server.goes("b1")
        self.server.goes("b2", "bounced")
        self.sync()
        self.assertEqual([p["state"] for p in self.people()], [R.SENT, R.FAILED])
        self.sync(now=NOW + 10 * R.RETRY_AFTER)
        self.assertEqual(len(self.server.blasts), 2)

    def test_a_send_the_server_forgot_is_not_repeated(self):
        self.store("20/12/2026")
        self.sync()
        self.server.blasts.clear()
        self.sync()
        self.assertEqual(self.people()[0]["state"], R.CHECK)
        self.assertEqual(self.server.blasts, {})


class OnceOnly(unittest.TestCase):
    def test_creating_a_send_is_never_retried_by_itself(self):
        seen = {}
        with mock.patch("licensing.client.call",
                        side_effect=lambda ep, body, **kw: seen.update({ep: kw["retries"]}) or {}), \
                mock.patch.object(server_send, "direct", return_value=None):
            server_send.call("email/blasts/create")
            server_send.call("email/blasts/test")
            server_send.call("email/blasts/list")
        self.assertEqual(seen["/v1/outreach/email/blasts/create"], 0)
        self.assertEqual(seen["/v1/outreach/email/blasts/test"], 0)
        self.assertEqual(seen["/v1/outreach/email/blasts/list"], server_send.RETRIES)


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
