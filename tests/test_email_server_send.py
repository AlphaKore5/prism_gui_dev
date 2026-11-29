"""Email Outreach — "Send from Prism's server" (addons/email/server_send.py, the compose window's switch, the Email screen's card).

The owner, 28/29-Nov-2026: the e-mail outreach must keep going when Prism is not turned on, sent from Render with prism-wa. What must hold
on this side:
  * ticked, Send hands the WHOLE send over — the list, the words, the files, the pace (gap plus random extra), the daily cap, the start
    time and the Sent-folder copy — from the same account, and nothing is sent from this computer;
  * attachments over the server's 10 MB are refused here, before the account is touched;
  * the Email screen shows each send on the server with how far it has got, and Pause / Resume / Stop;
  * a send that has finished on the server is written into the sent log once, so it is listed under Sent like any other;
  * an installed build never talks to a local prism-wa.

No network (the transport is replaced), no real ~/.prism or ~/Prism Email (temp folders), no event loop."""
from __future__ import annotations

import base64
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import email_config  # noqa: E402
from addons.email import dialog as ED  # noqa: E402
from addons.email import panel as EP  # noqa: E402
from addons.email import sent_log  # noqa: E402
from addons.email import server_box as SB  # noqa: E402
from addons.email import server_send as SS  # noqa: E402

_app = QApplication.instance() or QApplication([])
SENDER = {"address": "harsh@orena.in", "password": "app-pw", "host": "smtpout.secureserver.net", "port": 465}


def _cfg(folder: str, **email) -> dict:
    return {"email": {**SENDER, "folder": folder, **email}, "agents": {"content": "ChatGPT"}}


class Server:
    """Answers instead of the licence server; keeps what it was asked."""

    def __init__(self, answers=None):
        self.calls, self.answers = [], dict(answers or {})

    def __call__(self, route, data):
        self.calls.append((route, data))
        answer = self.answers.get(route, {})
        return answer(data) if callable(answer) else answer

    def asked(self, route):
        return [d for r, d in self.calls if r == route]


def _transport(test, server):
    SS.set_transport(server)
    test.addCleanup(SS.set_transport, None)


def _file(name="prices.pdf", data=b"%PDF the price list"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(data)
    return {"name": name, "path": p, "mime": "application/pdf"}


class HandOver(unittest.TestCase):
    def test_the_whole_send_goes_over_with_the_accounts_login_and_the_pace(self):
        server = Server({"email/mailboxes/connect": {"mailbox": {"id": "m1"}},
                         "email/blasts/create": {"blast": {"id": "b1", "total": 2}, "skipped": []}})
        _transport(self, server)
        settings = {"start_at": 1795000000.0, "timezone": "Asia/Kolkata", "days": [0, 1, 2, 3, 4], "start_hour": 9, "end_hour": 18,
                    "daily_cap": 0, "gap_min_seconds": 180, "gap_max_seconds": 360, "bounce_pause_percent": 5, "one_click_unsubscribe": True,
                    "copy_to_sent": False, "stop_on_auto_reply": True, "followups": [{"after_days": 3, "subject": "", "body": "Nudge"}]}
        out = SS.hand_over(SENDER, [{"email": "a@acme.in", "name": "Asha"}, {"email": "b@beta.in", "name": ""}], "Prices for {name}",
                           "Dear {name}", [_file()], settings, list_name="customers.csv")
        self.assertEqual(out["blast"]["id"], "b1")
        [login] = server.asked("email/mailboxes/connect")
        self.assertEqual((login["address"], login["password"], login["smtp_host"], login["smtp_port"]),
                         ("harsh@orena.in", "app-pw", "smtpout.secureserver.net", 465))
        [send] = server.asked("email/blasts/create")
        self.assertEqual((send["mailbox_id"], send["subject"], send["body"]), ("m1", "Prices for {name}", "Dear {name}"))
        self.assertEqual((send["gap_min_seconds"], send["gap_max_seconds"], send["daily_cap"], send["copy_to_sent"], send["list_name"]),
                         (180, 360, 0, False, "customers.csv"))
        self.assertEqual((send["days"], send["start_hour"], send["end_hour"], send["timezone"], send["bounce_pause_percent"]),
                         ([0, 1, 2, 3, 4], 9, 18, "Asia/Kolkata", 5))
        self.assertEqual(send["followups"], [{"after_days": 3, "subject": "", "body": "Nudge"}])
        self.assertTrue(send["start_at"].startswith("2026-11-18"))
        self.assertEqual(send["recipients"][1], {"email": "b@beta.in", "name": ""})
        self.assertEqual(base64.b64decode(send["files"][0]["data"]), b"%PDF the price list")

    def test_files_over_10_mb_are_refused_before_the_account_is_touched(self):
        server = Server()
        _transport(self, server)
        big = _file("big.zip", b"x" * (SS.MAX_FILES_BYTES + 1))
        with self.assertRaises(SS.ServerSendError) as e:
            SS.hand_over(SENDER, [{"email": "a@acme.in"}], "s", "b", [big], {"gap_min_seconds": 60})
        self.assertEqual(e.exception.reason, "files_too_big")
        self.assertEqual(server.calls, [])

    def test_an_installed_build_never_talks_to_a_local_prism_wa(self):
        env = {"PRISM_OUTREACH_DIRECT": "http://127.0.0.1:8090", "PRISM_OUTREACH_TOKEN": "t", "PRISM_OUTREACH_TENANT": "w"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(SS.direct(), ("http://127.0.0.1:8090", "t", "w"))
            with mock.patch.object(sys, "frozen", True, create=True):
                self.assertIsNone(SS.direct())


class IntoTheSentLog(unittest.TestCase):
    def setUp(self):
        self.cfg = _cfg(tempfile.mkdtemp(prefix="prism-email-"))
        done = {"id": "b1", "state": "done", "subject": "Prices", "body": "Dear {name}", "files": ["prices.pdf"], "list_name": "c.csv",
                "sender": "harsh@orena.in", "total": 2}
        going = {"id": "b2", "state": "sending", "subject": "Later", "total": 5}
        self.server = Server({"email/blasts/list": {"blasts": [done, going]},
                              "email/blasts/people": {"people": [
                                  {"email": "a@acme.in", "name": "Asha", "status": "sent"},
                                  {"email": "x@gone.in", "name": "", "status": "bounced", "error": "550 user unknown"}]}})
        _transport(self, self.server)

    def test_a_finished_send_is_written_once_and_one_still_going_is_not(self):
        self.assertEqual(SS.sync(self.cfg)["logged"], 1)
        [entry] = sent_log.load(self.cfg)
        self.assertEqual((entry["subject"], entry["sent"], entry["failed"], entry["attachments"], entry["from"]),
                         ("Prices", ["a@acme.in"], [["x@gone.in", "550 user unknown"]], ["prices.pdf"], "harsh@orena.in"))
        self.assertEqual(SS.sync(self.cfg)["logged"], 0)
        self.assertEqual(len(sent_log.load(self.cfg)), 1)
        self.assertEqual([d["blast_id"] for d in self.server.asked("email/blasts/people")], ["b1"])


class _Worker:
    """Runs the call at once, on this thread: tests never run an event loop."""
    made: list = []

    def __init__(self, fn, *a, **kw):
        self.fn, self.a, self.kw = fn, a, kw
        self._done, self._failed = [], []
        self.done = SimpleNamespace(connect=self._done.append)
        self.failed = SimpleNamespace(connect=self._failed.append)
        _Worker.made.append(self)

    def isRunning(self):
        return False

    def start(self):
        try:
            out = self.fn(*self.a, **self.kw)
        except Exception as e:                              # noqa: BLE001
            for f in self._failed:
                f(str(e), getattr(e, "reason", ""))
            return
        for f in self._done:
            f(out)


class TheComposeWindow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="prism-email-")
        self.dlg = ED.EmailComposeDialog(_cfg(folder), [], None, mode="list")
        self.addCleanup(self.dlg.deleteLater)
        self.dlg.to_edit.setText("a@acme.in, b@beta.in")
        self.dlg.subject_edit.setText("Prices")
        self.dlg.body_edit.setPlainText("Dear {name}")
        save = mock.patch.object(ED.CB.config, "save")             # never the real config
        save.start()
        self.addCleanup(save.stop)
        _transport(self, Server({"email/mailboxes/list": {"mailboxes": [{"address": "harsh@orena.in", "sent_today": 7}]},
                                 "email/mailboxes/connect": {"mailbox": {"id": "m1"}}, "email/blasts/test": {"sent_to": "harsh@orena.in"}}))
        _Worker.made = []
        worker = mock.patch.object(ED, "ServerSendWorker", _Worker)
        worker.start()
        self.addCleanup(worker.stop)

    def test_ticked_send_says_so_and_hands_everything_over_instead_of_sending_from_here(self):
        self.dlg.server_check.setChecked(True)
        self.assertEqual(self.dlg.send_btn.text(), "Send to 2 people from the server")
        self.assertTrue(self.dlg.pace_details.isHidden() and not self.dlg.server_box.isHidden())     # "Each press" and seconds are gone
        self.assertIn("from Prism's server", self.dlg._pace_summary())
        self.assertIn("7 sent from it today on the server", self.dlg.server_box.today_note.text())                 # the server's own count
        handed = []
        with mock.patch.object(ED.server_send, "hand_over", lambda *a, **kw: handed.append((a, kw)) or {"blast": {"total": 2}}), \
                mock.patch.object(self.dlg, "_confirm_server", lambda q: True), mock.patch.object(ED, "SendWorker") as local:
            self.dlg._send()
        local.assert_not_called()                                    # nothing leaves this computer
        (sender, people, subject, body, files, settings), kw = handed[0]
        self.assertEqual((sender["address"], [p["email"] for p in people], subject), ("harsh@orena.in", ["a@acme.in", "b@beta.in"], "Prices"))
        self.assertEqual((settings["days"], settings["start_hour"], settings["end_hour"], settings["daily_cap"]), ([0, 1, 2, 3, 4, 5], 9, 19, 20))
        self.assertEqual((settings["gap_min_seconds"], settings["gap_max_seconds"], settings["bounce_pause_percent"]), (180, 360, 5))
        self.assertTrue(settings["copy_to_sent"] and settings["one_click_unsubscribe"])
        self.assertEqual(self.dlg.send_btn.text(), "Handed over")

    def test_unticked_it_sends_from_this_computer_as_before(self):
        self.dlg.server_check.setChecked(False)
        self.assertEqual(self.dlg.send_btn.text(), "Send to 2 people")
        self.assertIn("has to stay open", self.dlg.keep_open_note.text())

    def test_a_refusal_is_said_and_send_comes_back(self):
        self.dlg.server_check.setChecked(True)
        warned = []

        def refuse(*a, **kw):
            raise SS.ServerSendError("smtpout.secureserver.net refused the address and password.", "login_refused")
        with mock.patch.object(ED.server_send, "hand_over", refuse), mock.patch.object(self.dlg, "_confirm_server", lambda q: True), \
                mock.patch.object(self.dlg, "_warn_server", warned.append):
            self.dlg._send()
        self.assertIn("refused the address and password", warned[0])
        self.assertTrue(self.dlg.send_btn.isEnabled())

    def test_the_switch_is_remembered(self):
        self.assertFalse(email_config.send_from_server({}))
        self.assertTrue(email_config.send_from_server(email_config.with_send_from_server({}, True)))
        kept = email_config.with_server_settings({}, {"daily_cap": 12})
        self.assertEqual(email_config.server_settings(kept), {"daily_cap": 12})

    def test_a_test_mail_goes_to_the_owner_as_the_first_person(self):
        self.dlg.server_check.setChecked(True)
        sent = []
        with mock.patch.object(ED.server_send, "send_test", lambda *a: sent.append(a) or {"sent_to": "harsh@orena.in"}):
            self.dlg.server_box.test_btn.click()
        sender, to, subject, body, files, as_name = sent[0]
        self.assertEqual((to, subject, as_name), ("harsh@orena.in", "Prices", ""))
        self.assertIn("Test sent to harsh@orena.in", self.dlg.status.text())

    def test_preview_shows_the_mail_and_each_follow_up_as_one_person_gets_them(self):
        self.dlg.to_edit.setText("")
        self.dlg._list = [{"email": "a@acme.in", "name": "Asha Shah"}]      # as a CSV list brings names
        self.dlg.server_check.setChecked(True)
        row = self.dlg.server_box.add_followup({"after_days": 3, "body": "Hi {name}, any thoughts?"})
        self.assertIsNotNone(row)
        shown = []
        with mock.patch.object(self.dlg, "_show_preview", lambda who, text: shown.append((who, text))):
            self.dlg.server_box.preview_btn.click()
        who, text = shown[0]
        self.assertIn("Dear Asha Shah", text)
        self.assertIn("Follow-up 1 — 3 days after the first, if no reply", text)
        self.assertIn("Subject: Re: Prices", text)
        self.assertIn("Hi Asha Shah, any thoughts?", text)

    def test_send_waits_until_the_card_makes_sense(self):
        self.dlg.server_check.setChecked(True)
        for box in self.dlg.server_box.day_checks:
            box.setChecked(False)
        self.assertFalse(self.dlg.send_btn.isEnabled())
        self.assertIn("at least one day", self.dlg.send_btn.toolTip())


class TheServerCard(unittest.TestCase):
    def setUp(self):
        self.box = SB.ServerSendBox({}, "harsh@orena.in")
        self.addCleanup(self.box.deleteLater)

    def test_it_starts_on_the_others_safe_defaults(self):
        v = self.box.values()
        self.assertEqual((v["timezone"], v["days"], v["start_hour"], v["end_hour"]), ("Asia/Kolkata", [0, 1, 2, 3, 4, 5], 9, 19))
        self.assertEqual((v["daily_cap"], v["gap_min_seconds"], v["gap_max_seconds"], v["bounce_pause_percent"]), (20, 180, 360, 5))
        self.assertTrue(v["one_click_unsubscribe"] and v["stop_on_auto_reply"])
        self.assertEqual((v["start_at"], v["followups"]), (0.0, []))
        self.assertTrue(self.box.cap_warning.isHidden())

    def test_presets_set_days_and_hours_and_editing_makes_it_custom(self):
        self.box.preset_box.setCurrentIndex(2)                       # any day, any time
        self.assertEqual((self.box.values()["days"], self.box.values()["start_hour"], self.box.values()["end_hour"]), (list(range(7)), 0, 24))
        self.box.day_checks[6].setChecked(False)
        self.assertEqual(self.box.preset_box.currentText(), "Custom")

    def test_more_than_thirty_a_day_or_no_limit_warns(self):
        self.box.cap.setValue(80)
        self.assertFalse(self.box.cap_warning.isHidden())
        self.box.cap.setValue(0)
        self.assertFalse(self.box.cap_warning.isHidden())

    def test_at_most_three_follow_ups_and_an_empty_one_is_a_problem(self):
        for _ in range(4):
            self.box.add_followup()
        self.assertEqual(len(self.box.rows), 3)
        self.assertFalse(self.box.add_btn.isEnabled())
        self.assertIn("Follow-up 1 has no text", self.box.problem())
        self.box._remove_followup(self.box.rows[0])
        self.assertEqual([r.title.text() for r in self.box.rows], ["Follow-up 1", "Follow-up 2"])

    def test_the_estimate_says_when_it_will_be_done(self):
        self.box.set_recipients([{"email": "p%d@a.in" % i, "name": ""} for i in range(40)])
        self.assertIn("40 people · about 20 a day · first e-mails done around", self.box.estimate.text())

    def test_the_estimate_follows_the_days_the_hours_and_the_cap(self):
        from datetime import datetime, timezone
        monday_10_ist = datetime(2026, 11, 30, 4, 30, tzinfo=timezone.utc)
        e = SS.estimate(40, {"timezone": "Asia/Kolkata", "days": [0, 1, 2, 3, 4, 5], "start_hour": 9, "end_hour": 19, "daily_cap": 20,
                             "gap_min_seconds": 180, "gap_max_seconds": 360, "followups": [{"after_days": 3}]}, now=monday_10_ist)
        self.assertEqual(e["finish"].strftime("%a %H:%M"), "Tue 10:25")          # 20 on Monday, 20 from 09:00 Tuesday
        self.assertEqual((e["per_day"], e["followups_until"].strftime("%a")), (20, "Fri"))
        late = SS.estimate(1, {"timezone": "Asia/Kolkata", "days": [0, 1, 2, 3, 4], "start_hour": 9, "end_hour": 18, "daily_cap": 20,
                               "gap_min_seconds": 60, "gap_max_seconds": 60}, now=datetime(2026, 11, 28, 14, 0, tzinfo=timezone.utc))
        self.assertEqual(late["finish"].strftime("%a %H:%M"), "Mon 09:00")       # Saturday evening: Monday morning


class TheEmailScreen(unittest.TestCase):
    BLASTS = [{"id": "b1", "state": "sending", "subject": "Prices", "total": 40, "sent": 12, "waiting": 27, "bounced": 1,
               "sender": "harsh@orena.in"},
              {"id": "b2", "state": "done", "subject": "Diwali", "total": 5, "sent": 5}]

    def setUp(self):
        self.panel = EP.EmailPanel(_cfg(tempfile.mkdtemp(prefix="prism-email-")))
        self.addCleanup(self.panel.deleteLater)
        _Worker.made = []
        worker = mock.patch.object(EP, "ServerSendWorker", _Worker)
        worker.start()
        self.addCleanup(worker.stop)

    def test_an_install_that_does_not_send_from_the_server_never_asks_it(self):
        self.panel._poll_server()
        self.assertEqual(_Worker.made, [])
        on = EP.EmailPanel(_cfg(tempfile.mkdtemp(prefix="prism-email-"), send_from_server=True))
        self.addCleanup(on.deleteLater)
        _transport(self, Server({"email/blasts/list": {"blasts": []}}))
        on._poll_server()
        self.assertEqual([w.fn for w in _Worker.made], [SS.sync])

    def test_nothing_is_shown_until_a_send_is_on_the_server(self):
        self.assertTrue(self.panel.server_card.isHidden())
        self.panel._on_server_failed("This licence doesn't include Email Outreach.")
        self.assertTrue(self.panel.server_card.isHidden())

    def test_each_send_shows_how_far_it_has_got_with_its_controls(self):
        self.panel._on_server_read({"blasts": self.BLASTS})
        self.assertFalse(self.panel.server_card.isHidden())
        self.assertEqual(EP.server_line(self.BLASTS[0]), "Sent 12 of 40 · 27 waiting · 1 bounced · from harsh@orena.in")
        self.assertEqual(EP.server_line({"state": "sending", "sent": 30, "total": 30, "in_followups": 25, "followups_sent": 12, "replied": 3,
                                         "unsubscribed": 1}),
                         "Sent 30 of 30 · 25 in follow-ups · 12 follow-ups sent · 3 replied · 1 unsubscribed")
        (going, buttons), (done, none) = self.panel.server_rows
        self.assertEqual([b.text().strip() for b in buttons], ["Pause", "Stop"])
        self.assertEqual(none, [])

    def test_pause_and_stop_go_to_the_server_and_stop_asks_first(self):
        self.panel._on_server_read({"blasts": self.BLASTS})
        server = Server({"email/blasts/pause": {"blast": {}}, "email/blasts/stop": {"blast": {}},
                         "email/blasts/list": {"blasts": []}})
        _transport(self, server)
        pause, stop = self.panel.server_rows[0][1]
        pause.click()
        self.assertEqual(server.asked("email/blasts/pause"), [{"blast_id": "b1"}])
        with mock.patch.object(self.panel, "_confirm_stop", lambda b: False):
            self.assertFalse(self.panel._stop(self.BLASTS[0]))
        self.assertEqual(server.asked("email/blasts/stop"), [])
        with mock.patch.object(self.panel, "_confirm_stop", lambda b: True):
            self.assertTrue(self.panel._stop(self.BLASTS[0]))
        self.assertEqual(server.asked("email/blasts/stop"), [{"blast_id": "b1"}])


if __name__ == "__main__":
    unittest.main()
