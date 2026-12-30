"""What went wrong where nobody was looking: a send that may or may not have left, and a daily job that keeps failing.

A send that did not answer is "unsure", never "not sent": sending it again could send it twice. A job that fails more than
once or twice (or cannot sign in) is said in the chat, kept on Today's work, mailed to the owner's own address once a day,
and written to the server's log with the word ALERT.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timedelta

import email_config
from addons.inquiry import jobs as J
import core_bridge as CB

LOG = logging.getLogger("prism.webchat")
JOBS = {"mail": "Reading your mail", "leads": "The daily search for people", "posts": "Writing your posts",
        "report": "Your report", "work": "Looking at today's work", "reminders": "Your reminders"}
AFTER = {"work": 5}                                  # a file open in Excel clears by itself in a few minutes
TIMES = 3                                            # failures in a row before the others are said
STALE = timedelta(hours=24)                          # not seen failing for this long: no longer news
_SIGN_IN = re.compile(r"password|authenticat|credential|log ?in|sign(ing)?[ -]?in", re.I)
_FILE = "alerts.json"


def maybe_went(why) -> bool:
    """A failure that does not say whether the message left."""
    text = str(why).lower().replace("’", "'")
    return getattr(why, "reason", "") == "unreachable" or "couldn't reach" in text or any(word in text for word in J._UNSURE)


class Alerts:
    _alerts_lock = threading.Lock()

    def job_failed(self, job: str, why: str) -> None:
        why, now = " ".join(str(why).split())[:300] or "no reason given", datetime.now()
        with self._alerts_lock:
            state = self._read(_FILE)
            entry = state.get(job) or {}
            if not entry or now - datetime.fromisoformat(entry["last"]) > STALE:
                entry = {"n": 0, "since": now.isoformat(timespec="seconds"), "told": ""}
            entry.update(n=entry["n"] + 1, why=why, last=now.isoformat(timespec="seconds"))
            today = now.date().isoformat()
            tell = entry["told"] != today and (entry["n"] >= AFTER.get(job, TIMES) or bool(_SIGN_IN.search(why)))
            if tell:
                entry["told"] = today
            state[job] = entry
            self._write(_FILE, json.dumps(state))
        if not tell:
            return
        name = JOBS.get(job, job)
        LOG.warning("ALERT job=%s failures=%d why=%s", job, entry["n"], why)     # what the team searches the server's log for
        self.notes.append({"text": f"{name} is failing: {why}\nI keep trying. Please have a look.", "buttons": []})
        threading.Thread(target=self._mail_owner, args=(name, why), daemon=True).start()

    def job_ok(self, job: str) -> None:
        with self._alerts_lock:
            state = self._read(_FILE)
            entry = state.pop(job, None)
            if entry is None:
                return
            self._write(_FILE, json.dumps(state))
        if entry.get("told"):
            self.notes.append({"text": f"{JOBS.get(job, job)} is working again.", "buttons": []})

    def problems(self) -> list:
        """(job, its name, why) for what the owner has been told and is still failing."""
        now = datetime.now()
        return [(job, JOBS.get(job, job), entry["why"]) for job, entry in self._read(_FILE).items()
                if entry.get("told") and now - datetime.fromisoformat(entry["last"]) <= STALE]

    def _mail_owner(self, name: str, why: str) -> None:
        """To the owner's own address, from their own mailbox. If that mailbox is the trouble, the page still says it."""
        try:
            cfg = self.cfg()
            senders = email_config.active_senders(cfg)
            if not senders:
                return
            me = senders[0]["address"]
            body = f"{name} is failing in Prism.\n\nWhat it said: {why}\n\nOpen Prism to have a look. I keep trying."
            _sent, failed = CB.mailer.send_bulk(email_config.cfg_for_sender(cfg, senders[0]), [{"email": me, "name": ""}],
                                                f"Prism needs you: {name.lower()} is failing", body, [])
            if failed:
                LOG.warning("ALERT not mailed to the owner: %s", failed[0][1])
        except Exception:                            # noqa: BLE001 — telling must never break the job it tells about
            LOG.warning("ALERT could not be mailed to the owner", exc_info=True)
