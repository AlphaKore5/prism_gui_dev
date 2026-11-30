"""Sending the deadline reminders, off the UI thread, and the clock that asks
for it every few minutes while Prism is open."""
from __future__ import annotations

import datetime as _dt
import os
import threading
import time

from PySide6.QtCore import (
    QCoreApplication, QLockFile, QObject, QTimeZone, QTimer, Signal)

import core_bridge as CB
import email_config
import licensing
from addons.email import reminder_server
from addons.email import reminders as R
from addons.email import sent_log
from workers import _Worker

FIRST_CHECK_MS = 20_000             # after Prism has finished opening
CHECK_EVERY_MS = 15 * 60_000

# A failure that does not say whether the mail left. Never retried by itself.
_UNSURE = ("timed out", "timeout", "disconnected", "connection reset",
           "unexpectedly closed", "broken pipe")


def send_due(cfg: dict, should_stop=lambda: False, wait=time.sleep,
             today: _dt.date | None = None, now: float | None = None) -> dict:
    """Mail everyone who is due, one message each. Returns
    {"sent": n, "failed": n, "held": n, "error": code, "detail": text}.

    The caller holds the send lock."""
    result = {"sent": 0, "failed": 0, "held": 0, "error": "", "detail": ""}
    today = today or _dt.date.today()
    now = time.time() if now is None else now
    data = R.update(cfg, R.recover_interrupted)
    if (not data["on"] or data["where"] != "pc"
            or R.message_problems(data["subject"], data["body"])):
        return result
    queue = [p["id"] for p in R.due(data, today, now)]
    if not queue:
        return _finish(cfg, result)

    account = chosen_account(cfg, data)
    if not account:
        result.update(error="no_account", detail=data.get("sender", ""))
        return _finish(cfg, result)
    address = account.get("address", "")
    policy = email_config.send_policy(cfg)
    allowed, _why = email_config.plan_send(
        policy, len(queue), sent_log.sent_today(cfg, address))
    result["held"] = len(queue) - allowed
    sender_cfg = email_config.cfg_for_sender(cfg, account)

    for position, person_id in enumerate(queue[:allowed]):
        if position:
            _pause(email_pause(policy), should_stop, wait)
        if should_stop():
            break
        claimed = {}

        def claim(d, person_id=person_id):
            person = R.find(d, person_id)
            # Looked at again at the last moment: switched off, marked done or
            # given a new date since the queue was made.
            if d["on"] and person and R.is_due(person, today, now):
                claimed.update(person=dict(person),
                               subject=R.render(d["subject"], person, today),
                               body=R.render(d["body"], person, today))
                person.update(state=R.SENDING, last_try=now)

        R.update(cfg, claim)                    # on disk BEFORE the mail leaves
        if not claimed:
            continue
        person = claimed["person"]
        outcome = {}

        def noted(_i, _n, _email, ok, error, outcome=outcome):
            outcome.update(ok=ok, error=error)

        broke = ""
        try:
            CB.mailer.send_bulk(
                sender_cfg, [{"email": person["email"], "name": person["name"]}],
                claimed["subject"], claimed["body"], [],
                on_progress=noted, should_stop=should_stop)
        except Exception as e:                              # noqa: BLE001
            broke = str(e)

        if not outcome:
            # No attempt was made: the sign-in failed, or Stop came first.
            _settle(cfg, person_id, state=person["state"],
                    last_try=person["last_try"], error=broke)
            if broke:
                result.update(error="sign_in", detail=CB.mailer.explain_error(
                    broke, address, account.get("port", "")))
            break

        if outcome["ok"]:
            _settle(cfg, person_id, state=R.SENT, sent_on=today.isoformat(), error="")
            result["sent"] += 1
        else:
            unsure = any(w in outcome["error"].lower() for w in _UNSURE)
            _settle(cfg, person_id, state=R.CHECK if unsure else R.FAILED,
                    attempts=person.get("attempts", 0) + 1, error=outcome["error"])
            result["failed"] += 1
        try:
            sent_log.record(
                cfg, to=[{"email": person["email"], "name": person["name"]}],
                subject=claimed["subject"].replace("{name}", person["name"] or "there"),
                body=claimed["body"],
                sent=[person["email"]] if outcome["ok"] else [],
                failed=[] if outcome["ok"] else [(person["email"], outcome["error"])],
                attachments=[], list_name="Deadline reminders", sender=address)
        except OSError as e:
            # The daily limit is counted off this log, so stop here.
            result.update(error="log", detail=str(e))
            break
    return _finish(cfg, result)


def chosen_account(cfg: dict, data: dict) -> dict | None:
    """The account the reminders go out from, if it is still set up."""
    wanted = (data.get("sender") or "").strip().lower()
    account = next((a for a in email_config.active_senders(cfg)
                    if (a.get("address") or "").strip().lower() == wanted),
                   None) if wanted else email_config.default_sender(cfg)
    return account if account and email_config.is_complete(account) else None


def run_once(cfg: dict, should_stop=lambda: False, cancel_only=False) -> dict:
    """One look: what is on the server first, then what this computer sends."""
    data = R.update(cfg, R.recover_interrupted)
    result = {"sent": 0, "failed": 0, "held": 0, "error": "", "detail": ""}
    if data["where"] == "server" or R.on_server(data):
        zone = bytes(QTimeZone.systemTimeZoneId()).decode("ascii", "ignore")
        result = reminder_server.sync(
            cfg, chosen_account(cfg, data), zone or "Asia/Kolkata",
            should_stop=should_stop, cancel_only=cancel_only)
        _finish(cfg, result)
    if not cancel_only and R.load(cfg)["where"] == "pc":
        result = send_due(cfg, should_stop)
    return result


def email_pause(policy: dict) -> float:
    return CB.mailer.pause_after_send(policy["gap_seconds"], policy["jitter_seconds"])


def _pause(seconds: float, should_stop, wait) -> None:
    left = seconds
    while left > 0 and not should_stop():
        step = min(0.25, left)
        wait(step)
        left -= step


def _settle(cfg: dict, person_id: str, **fields) -> None:
    def change(d):
        person = R.find(d, person_id)
        if person is not None:
            person.update(fields)

    R.update(cfg, change)


def _finish(cfg: dict, result: dict) -> dict:
    def change(d):
        d["last_check"] = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        d["last_error"] = ("no_account" if result["error"] == "no_account"
                           else result["detail"] or result["error"])

    R.update(cfg, change)
    return result


class ReminderSendWorker(_Worker):
    done = Signal(object)           # send_due's result, or {"busy": True}
    failed = Signal(str)

    def __init__(self, cfg: dict, cancel_only: bool = False):
        super().__init__()
        self.cfg = cfg
        self.cancel_only = cancel_only
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        try:
            os.makedirs(sent_log.folder(self.cfg), exist_ok=True)
            # One sender at a time, across every Prism that shares this folder.
            lock = QLockFile(R.path(self.cfg) + ".lock")
            lock.setStaleLockTime(0)        # only a dead process's lock is stale
            if not lock.tryLock(0):
                self.done.emit({"busy": True})
                return
            try:
                self.done.emit(run_once(self.cfg, self._stop.is_set,
                                        self.cancel_only))
            finally:
                lock.unlock()
        except Exception as e:                              # noqa: BLE001
            self.failed.emit(str(e))


class ReminderClock(QObject):
    """Looks every few minutes. Starts a send only when the reminders are
    switched on, Email Outreach is licensed and nobody is editing the list."""
    changed = Signal()

    def __init__(self, parent=None, load_config=None):
        super().__init__(parent)
        self._load_config = load_config or CB.config.load
        self._paused = False
        self.worker = None
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_EVERY_MS)
        self._timer.timeout.connect(self.check)
        self._first = QTimer(self)
        self._first.setSingleShot(True)
        self._first.timeout.connect(self.check)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)

    def start(self) -> None:
        self._first.start(FIRST_CHECK_MS)
        self._timer.start()

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def check(self, asked: bool = False, cancel_only: bool = False) -> bool:
        """True when a look was started. `asked` is the person pressing a
        button, which a pause (their own open window) does not block.
        `cancel_only` stops server sends and mails nobody."""
        if (self._paused and not asked) or self.busy():
            return False
        if not licensing.has("email"):
            return False
        cfg = self._load_config() or {}
        try:
            data = R.load(cfg)
            # Switched off is not the end of it while the server still holds
            # sends: those have to be cancelled.
            if not (data["on"] or R.on_server(data)):
                return False
        except R.StoreError:
            return False
        self.worker = ReminderSendWorker(cfg, cancel_only)
        self.worker.done.connect(self._finished)
        self.worker.failed.connect(self._finished)
        self.worker.start()
        self.changed.emit()
        return True

    def _finished(self, _result=None) -> None:
        self.changed.emit()

    def stop(self) -> None:
        self._first.stop()
        self._timer.stop()
        if self.busy():
            self.worker.stop()
            self.worker.wait(8000)
