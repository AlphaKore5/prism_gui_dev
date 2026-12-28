"""Inquiry: notice new mail within a minute (audit item A6, 23-Dec-2026, "instant mail pickup").

Once a minute each mailbox is asked one cheap question (IMAP STATUS: the next message number); a higher number than last time means mail arrived and the normal check runs.
Pinned with a fake IMAP server: the question asked, that nothing is opened or marked, that the first answer is only remembered, that a refused password is never retried,
that failures back off, and the screen's timer, worker and Setup switch. No network, no real ~/.prism."""
from __future__ import annotations

import imaplib
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import mail_watch as W  # noqa: E402
from addons.inquiry.setup import InquirySetupDialog  # noqa: E402
from addons.inquiry.workers import MailWatchWorker  # noqa: E402
from test_inquiry_board import cfg_for  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


ERR = imaplib.IMAP4.error          # the real exception class, kept before the fakes replace imaplib.IMAP4
ACCOUNT = {"address": "Sales@Acme.co.in", "password": "S3cret!", "host": "mail.acme.co.in", "port": 993, "folder": "INBOX"}


class FakeIMAP:
    """Records every command; answers STATUS from `nxt`."""
    instances: list = []
    nxt = 10
    validity = 7
    login_error = None
    status_reply = None
    connect_error = None

    def __init__(self, host, port=993, timeout=None):
        if FakeIMAP.connect_error:
            raise FakeIMAP.connect_error
        self.host, self.port, self.timeout, self.calls = host, port, timeout, []
        FakeIMAP.instances.append(self)

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user))
        if FakeIMAP.login_error:
            raise ERR("LOGIN failed")

    def status(self, folder, what):
        self.calls.append(("status", folder, what))
        if FakeIMAP.status_reply is not None:
            return FakeIMAP.status_reply
        return "OK", [f"{folder} (UIDVALIDITY {FakeIMAP.validity} UIDNEXT {FakeIMAP.nxt})".encode()]

    def select(self, *a, **k):
        raise AssertionError("the watch must never open the folder")

    def fetch(self, *a, **k):
        raise AssertionError("the watch must never read mail")

    def store(self, *a, **k):
        raise AssertionError("the watch must never mark mail")

    def logout(self):
        self.calls.append("logout")


class _Fake(unittest.TestCase):
    def setUp(self):
        FakeIMAP.instances, FakeIMAP.nxt, FakeIMAP.validity = [], 10, 7
        FakeIMAP.login_error = FakeIMAP.status_reply = FakeIMAP.connect_error = None
        for name in ("IMAP4_SSL", "IMAP4"):
            patcher = mock.patch.object(imaplib, name, type(name, (FakeIMAP,), {"error": ERR}))
            patcher.start()
            self.addCleanup(patcher.stop)


class TheQuestion(_Fake):
    def test_it_asks_status_only_and_says_goodbye(self):
        self.assertEqual(W.status(ACCOUNT), (7, 10))
        calls = FakeIMAP.instances[0].calls
        self.assertEqual(calls[0], ("login", "Sales@Acme.co.in"))
        self.assertEqual(calls[1], ("status", '"INBOX"', "(UIDVALIDITY UIDNEXT)"))
        self.assertEqual(calls[-1], "logout")

    def test_the_connection_has_a_timeout_and_uses_ssl_or_starttls_by_port(self):
        W.status(ACCOUNT)
        self.assertEqual(FakeIMAP.instances[0].timeout, W.TIMEOUT)
        W.status({**ACCOUNT, "port": 143})
        self.assertIn("starttls", FakeIMAP.instances[1].calls)

    def test_a_refused_password_is_an_auth_error_that_does_not_carry_the_password(self):
        FakeIMAP.login_error = True
        with self.assertRaises(W.WatchError) as e:
            W.status(ACCOUNT)
        self.assertTrue(e.exception.auth)
        self.assertNotIn("S3cret", str(e.exception))
        self.assertEqual(FakeIMAP.instances[0].calls[-1], "logout")

    def test_other_failures_are_not_auth_and_say_nothing_private(self):
        for error in (OSError("boom S3cret!"), TimeoutError("slow")):
            FakeIMAP.connect_error = error
            with self.assertRaises(W.WatchError) as e:
                W.status(ACCOUNT)
            self.assertFalse(e.exception.auth)
            self.assertNotIn("S3cret", str(e.exception))

    def test_an_odd_answer_is_an_error(self):
        for reply in (("NO", [b"nope"]), ("OK", [None]), ("OK", [b"INBOX (MESSAGES 4)"])):
            FakeIMAP.status_reply = reply
            with self.assertRaises(W.WatchError):
                W.status(ACCOUNT)

    def test_no_host_is_an_error_before_any_connection(self):
        with self.assertRaises(W.WatchError):
            W.status({**ACCOUNT, "host": ""})
        self.assertEqual(FakeIMAP.instances, [])


class ThePolling(unittest.TestCase):
    def asks(self, answers):
        it = iter(answers)

        def ask(account):
            value = next(it)
            if isinstance(value, Exception):
                raise value
            return value
        return ask

    def test_the_first_answer_is_remembered_not_acted_on(self):
        w = W.Watch()
        self.assertEqual(w.poll([ACCOUNT], 0, self.asks([(7, 10)])), [])

    def test_a_higher_number_means_new_mail_and_the_same_does_not(self):
        w = W.Watch()
        w.poll([ACCOUNT], 0, self.asks([(7, 10)]))
        self.assertEqual(w.poll([ACCOUNT], 60, self.asks([(7, 10)])), [])
        self.assertEqual(w.poll([ACCOUNT], 120, self.asks([(7, 12)])), ["sales@acme.co.in"])
        self.assertEqual(w.poll([ACCOUNT], 180, self.asks([(7, 12)])), [])

    def test_a_renumbered_folder_is_not_new_mail(self):
        w = W.Watch()
        w.poll([ACCOUNT], 0, self.asks([(7, 100)]))
        self.assertEqual(w.poll([ACCOUNT], 60, self.asks([(8, 5)])), [])
        self.assertEqual(w.poll([ACCOUNT], 120, self.asks([(8, 6)])), ["sales@acme.co.in"])

    def test_a_lower_number_after_deleting_is_not_new_mail(self):
        w = W.Watch()
        w.poll([ACCOUNT], 0, self.asks([(7, 10)]))
        self.assertEqual(w.poll([ACCOUNT], 60, self.asks([(7, 9)])), [])

    def test_a_refused_password_is_never_tried_again_this_session(self):
        w = W.Watch()
        calls = []

        def ask(account):
            calls.append(1)
            raise W.WatchError("no", auth=True)
        w.poll([ACCOUNT], 0, ask)
        w.poll([ACCOUNT], 10_000, ask)
        self.assertEqual(len(calls), 1)

    def test_failures_back_off_then_recover(self):
        w = W.Watch()
        calls = []

        def bad(account):
            calls.append(1)
            raise W.WatchError("down")
        w.poll([ACCOUNT], 0, bad)
        w.poll([ACCOUNT], 30, bad)                       # too soon: not asked
        self.assertEqual(len(calls), 1)
        w.poll([ACCOUNT], 60, bad)                       # 1st wait was 60 s
        self.assertEqual(len(calls), 2)
        w.poll([ACCOUNT], 120, bad)                      # the next wait is 120 s: 60 s later is too soon
        self.assertEqual(len(calls), 2)
        w.poll([ACCOUNT], 180, bad)
        self.assertEqual(len(calls), 3)
        self.assertEqual(w.poll([ACCOUNT], 10_000, lambda a: (7, 10)), [])               # recovers: the first good answer is a baseline
        self.assertNotIn("sales@acme.co.in", w.failures)

    def test_the_wait_is_capped_at_ten_minutes(self):
        w = W.Watch()
        t = 0
        for _ in range(12):
            w.poll([ACCOUNT], t, lambda a: (_ for _ in ()).throw(W.WatchError("down")))
            gap = w.retry_at["sales@acme.co.in"] - t
            t = w.retry_at["sales@acme.co.in"]
        self.assertEqual(gap, W.BACKOFF_MAX)

    def test_each_mailbox_is_its_own(self):
        w = W.Watch()
        other = {**ACCOUNT, "address": "info@acme.co.in"}
        w.poll([ACCOUNT, other], 0, lambda a: (7, 10))
        got = w.poll([ACCOUNT, other], 60, lambda a: (7, 11) if a["address"] == "info@acme.co.in" else (7, 10))
        self.assertEqual(got, ["info@acme.co.in"])

    def test_an_account_with_no_address_is_skipped(self):
        w = W.Watch()
        self.assertEqual(w.poll([{"host": "x"}], 0, lambda a: (_ for _ in ()).throw(AssertionError("asked"))), [])


class TheScreen(unittest.TestCase):
    def dialog(self, watch=True):
        folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(folder).register_csv)
        cfg = cfg_for(folder)
        cfg["inquiry"]["account"] = dict(ACCOUNT)
        cfg["inquiry"]["watch"] = watch
        d = UI.InquiryDialog(cfg)
        self.addCleanup(d.close)
        return d

    def test_the_timer_runs_only_when_the_switch_is_on_and_stops_on_close(self):
        d = self.dialog(True)
        self.assertTrue(d._watcher.isActive())
        self.assertEqual(d._watcher.interval(), W.INTERVAL * 1000)
        d.close()
        self.assertFalse(d._watcher.isActive())
        self.assertFalse(self.dialog(False)._watcher.isActive())

    def test_new_mail_runs_the_same_check_the_timer_runs(self):
        d = self.dialog()
        with mock.patch.object(d, "_auto_check") as check:
            d._watch_done([])
            check.assert_not_called()
            d._watch_done(["sales@acme.co.in"])
            check.assert_called_once()

    def test_a_tick_while_a_check_is_running_asks_nothing(self):
        d = self.dialog()
        d._worker = mock.Mock(isRunning=lambda: True)
        with mock.patch("addons.inquiry.dialog.MailWatchWorker") as worker:
            d._watch_tick()
        worker.assert_not_called()

    def test_a_tick_starts_one_worker_with_the_mailboxes(self):
        d = self.dialog()
        d._worker = None
        with mock.patch("addons.inquiry.dialog.MailWatchWorker") as worker:
            d._watch_tick()
        worker.assert_called_once()
        self.assertEqual(worker.call_args.args[1][0]["address"], "Sales@Acme.co.in")
        worker.return_value.start.assert_called_once()

    def test_a_worker_that_fails_reports_a_quiet_minute(self):
        watch = mock.Mock()
        watch.poll.side_effect = RuntimeError("boom")
        got = []
        w = MailWatchWorker(watch, [ACCOUNT], 0)
        w.done.connect(got.append)
        w.run()
        self.assertEqual(got, [[]])


class TheSetupSwitch(unittest.TestCase):
    def test_it_is_off_by_default_and_saved_with_the_rest(self):
        from test_inquiry_ui import _NoSave, ready_cfg
        cfg = ready_cfg(tempfile.mkdtemp())
        with _NoSave() as saved:
            d = InquirySetupDialog(cfg)
            self.addCleanup(d.deleteLater)
            self.assertFalse(d.watch_box.isChecked())
            d.watch_box.setChecked(True)
            d._save()
        self.assertTrue(saved.saved[-1]["inquiry"]["watch"])
        with _NoSave() as saved:
            d2 = InquirySetupDialog(saved_cfg := {**cfg, "inquiry": {**cfg["inquiry"], "watch": True}})
            self.addCleanup(d2.deleteLater)
            self.assertTrue(d2.watch_box.isChecked())


if __name__ == "__main__":
    unittest.main()
