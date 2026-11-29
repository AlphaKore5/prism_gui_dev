"""Deadline reminders sent by Prism's server, so Prism can be closed.

Each person becomes one send of their own on the server (server_send.py),
starting the morning after their deadline. One each, so that a Done tick, a new
date or a removal can stop exactly that person's mail.

The rule is the same as for sending from this computer: nobody is mailed twice.

  - a person is written down as "handing over", with a tag of their own,
    BEFORE the server is asked. If the answer is lost, the tag is looked for
    among the server's sends; it is only asked again when it is certainly not
    there.
  - a send is stopped and then read back: if the mail had already gone, the
    person is marked sent, not put back in the queue.

Qt-free.
"""
from __future__ import annotations

import datetime as _dt
import time
import uuid

from addons.email import reminders as R
from addons.email import server_send

SEND_FROM_HOUR, SEND_TO_HOUR = 9, 18
PER_RUN = 50                    # the licence server allows 120 calls a minute
LIST_LIMIT = 200                # the most sends the server will list at once
_WENT = ("sent", "replied", "unsubscribed", "following up")
# How long a hand-over may still be on its way (the server call allows 60 s).
LOST_AFTER = 180
# Answers that say for certain that no send was made. Anything else (no
# answer, a gateway error) may have happened after the server acted.
_REFUSED = (
    "bad_address", "bad_file", "bad_followup", "bad_port", "bad_schedule",
    "bad_setting", "bad_time", "empty", "files_too_big", "login_refused",
    "need_server", "no_password", "nobody", "too_many", "unknown_mailbox",
    "outdated", "RATE_LIMITED", "FEATURE_NOT_LICENSED",
    "OUTREACH_NOT_CONFIGURED")


def sync(cfg: dict, account: dict | None, timezone: str,
         should_stop=lambda: False, cancel_only: bool = False,
         today: _dt.date | None = None, now: float | None = None) -> dict:
    """Bring the list and the server into step. The caller holds the send
    lock. Returns the same shape as reminder_workers.send_due."""
    result = {"sent": 0, "failed": 0, "held": 0, "error": "", "detail": ""}
    today = today or _dt.date.today()
    now = time.time() if now is None else now
    try:
        _find_lost(cfg, now)
        _queue_if_off(cfg)
        _cancel(cfg, today)
        if cancel_only:
            return result
        _read_back(cfg, today, result)
        data = R.load(cfg)
        if (data["on"] and data["where"] == "server"
                and not R.message_problems(data["subject"], data["body"])):
            _hand_over(cfg, account, timezone, should_stop, today, now, result)
    except server_send.ServerSendError as e:
        result.update(error="server", detail=str(e))
    return result


def _set(cfg: dict, person_id: str, **fields) -> None:
    def change(d):
        person = R.find(d, person_id)
        if person is not None:
            person.update(fields)

    R.update(cfg, change)


def _find_lost(cfg: dict, now: float) -> None:
    """People whose hand-over got no answer."""
    lost = [p for p in R.load(cfg)["people"] if p["state"] == R.HANDING]
    if not lost:
        return
    found = server_send.blasts(LIST_LIMIT)
    by_tag = {b.get("list_name"): b.get("id") for b in found}
    for person in lost:
        blast = by_tag.get(person.get("tag"))
        if blast:
            _set(cfg, person["id"], state=R.SERVER, server_id=blast, error="")
        elif now - person.get("last_try", 0) < LOST_AFTER:
            continue                        # it may still be arriving
        elif len(found) < LIST_LIMIT:       # the whole list: it never arrived
            _set(cfg, person["id"], state=R.WAITING, tag="")
        else:
            _set(cfg, person["id"], state=R.CHECK)


def _queue_if_off(cfg: dict) -> None:
    def change(d):
        if d["on"] and d["where"] == "server":
            return
        for person in d["people"]:
            if person["state"] == R.SERVER:
                R.queue_cancel(d, person)

    R.update(cfg, change)


def _cancel(cfg: dict, today: _dt.date) -> None:
    for entry in list(R.load(cfg).get("cancel") or []):
        try:
            try:
                server_send.stop(entry["blast"])
            except server_send.ServerSendError as e:
                if e.reason != "wrong_state":   # already finished or stopped
                    raise
            went = any(p.get("status") in _WENT
                       for p in server_send.people(entry["blast"]))
        except server_send.ServerSendError as e:
            if e.reason != "unknown_blast":
                raise
            _forget(cfg, entry)
            continue

        def change(d, entry=entry, went=went):
            person = R.find(d, entry.get("person", ""))
            # Only if the row still points at that send: a changed date has
            # already made it a new reminder.
            if person is not None and person.get("server_id") == entry["blast"]:
                if went:
                    person.update(state=R.SENT, sent_on=today.isoformat())
                else:
                    person.update(state=R.WAITING)
                person.update(server_id="", tag="", error="")
            d["cancel"] = [c for c in d["cancel"] if c != entry]

        R.update(cfg, change)


def _forget(cfg: dict, entry: dict) -> None:
    """The server no longer knows this send: nobody can say whether it went."""
    def change(d):
        person = R.find(d, entry.get("person", ""))
        if person is not None and person.get("server_id") == entry["blast"]:
            person.update(state=R.CHECK, server_id="", tag="")
        d["cancel"] = [c for c in d["cancel"] if c != entry]

    R.update(cfg, change)


def _read_back(cfg: dict, today: _dt.date, result: dict) -> None:
    """What became of the ones waiting on the server."""
    waiting = [p for p in R.load(cfg)["people"] if p["state"] == R.SERVER]
    if not waiting:
        return
    listed = {b.get("id"): b for b in server_send.blasts(LIST_LIMIT)}
    for person in waiting:
        try:
            blast = (listed.get(person["server_id"])
                     or server_send.get(person["server_id"]))
        except server_send.ServerSendError as e:
            if e.reason != "unknown_blast":
                raise
            _set(cfg, person["id"], state=R.CHECK, server_id="", tag="")
            continue
        state = blast.get("state")
        if state not in ("done", "stopped"):
            continue
        found = server_send.people(person["server_id"])
        status = found[0].get("status", "") if found else ""
        if status in _WENT:
            _set(cfg, person["id"], state=R.SENT, sent_on=today.isoformat(), error="")
            result["sent"] += 1
        else:
            # Bounced, refused, or stopped on the server by hand: not repeated
            # unless the person asks for it.
            error = (found[0].get("error") if found else "") or status or state
            _set(cfg, person["id"], state=R.FAILED, attempts=R.MAX_ATTEMPTS,
                 error=error)
            result["failed"] += 1


def _waiting_to_go(data: dict, now: float) -> list:
    out = []
    for p in data["people"]:
        if p.get("done") or not R.complete(p) or R.cancelling(data, p["id"]):
            continue
        retry = (p["state"] == R.FAILED and p.get("attempts", 0) < R.MAX_ATTEMPTS
                 and now - p.get("last_try", 0) >= R.RETRY_AFTER)
        if p["state"] == R.WAITING or retry:
            out.append(p["id"])
    return out


def start_of(person: dict) -> float:
    """09:00 on this computer's clock, the day after the deadline."""
    day = _dt.date.fromisoformat(person["deadline"]) + _dt.timedelta(days=1)
    return _dt.datetime.combine(day, _dt.time(SEND_FROM_HOUR)).timestamp()


def _hand_over(cfg, account, timezone, should_stop, today, now, result) -> None:
    queue = _waiting_to_go(R.load(cfg), now)
    if not queue:
        return
    if not account:
        result.update(error="no_account")
        return
    result["held"] = max(0, len(queue) - PER_RUN)
    mailbox = server_send.connect(account)
    for person_id in queue[:PER_RUN]:
        if should_stop():
            break
        claimed = {}

        def claim(d, person_id=person_id):
            person = R.find(d, person_id)
            if not (d["on"] and person and person_id in _waiting_to_go(d, now)):
                return
            starts = start_of(person)
            # The day it will say it is: the planned one, or today if later.
            goes = max(_dt.date.fromtimestamp(starts), today)
            tag = f"Reminder {person_id[:8]} {uuid.uuid4().hex[:8]}"
            claimed.update(
                person=dict(person), tag=tag, starts=starts,
                subject=R.render(d["subject"], person, goes),
                body=R.render(d["body"], person, goes))
            person.update(state=R.HANDING, tag=tag, last_try=now)

        R.update(cfg, claim)                    # on disk BEFORE the server hears
        if not claimed:
            continue
        person = claimed["person"]
        try:
            answer = server_send.create(
                mailbox_id=mailbox["id"], subject=claimed["subject"],
                body=claimed["body"],
                recipients=[{"email": person["email"], "name": person["name"]}],
                files=[], list_name=claimed["tag"],
                start_at=_dt.datetime.fromtimestamp(
                    claimed["starts"], tz=_dt.timezone.utc).isoformat(),
                timezone=timezone, days=list(range(7)),
                start_hour=SEND_FROM_HOUR, end_hour=SEND_TO_HOUR, followups=[],
                one_click_unsubscribe=False,
                copy_to_sent=bool((cfg.get("email") or {}).get("save_to_sent", True)))
        except server_send.ServerSendError as e:
            if e.reason not in _REFUSED:        # it may have arrived: look later
                raise
            if e.reason == "nobody":            # the server will never mail them
                _set(cfg, person_id, state=R.FAILED, attempts=R.MAX_ATTEMPTS,
                     error=str(e), tag="")
                result["failed"] += 1
                continue
            _set(cfg, person_id, state=person["state"], tag="",
                 last_try=person["last_try"])
            raise
        blast = (answer.get("blast") or {}).get("id")
        if not blast:
            continue                            # stays "handing": looked up later
        _set(cfg, person_id, state=R.SERVER, server_id=blast, error="")
