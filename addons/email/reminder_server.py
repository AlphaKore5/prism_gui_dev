"""Deadline reminders sent by Prism's server, so Prism can be closed.

Each person becomes one keyed reminder on the server: prism-wa's schedules (email_pay.py, kind = 'reminder'), the same engine that
sends Email inquiry automation's payment reminders. One mail, on a fixed time: 09:00 the morning after the deadline (or the next
09:00-18:00 hour when that has passed). Reached through the licence server's /v1/outreach: email/reminders/sync and /list.

The key is the person's id plus their deadline and address (`key_for`), so a new date or address is a new reminder, and asking
again is harmless: the server keeps one reminder per key, replaces what has not gone, and never sends one that went. That is what
keeps "nobody is mailed twice" without searching the server for a lost hand-over:

  - a person is written down as "handing over", with their key, BEFORE the server is asked. If the answer is lost they stay
    "handing over" and are simply handed over again at the next check.
  - Done, a new date, Remove and switching off send that key as stopped. The answer says whether the mail had already gone: if it
    had, the person is marked sent, not put back in the queue.
  - what the server sent, bounced or could not send is read back by key, in one call.

Qt-free.
"""
from __future__ import annotations

import datetime as _dt
import time

from addons.email import reminders as R
from addons.email import server_send

SEND_FROM_HOUR, SEND_TO_HOUR = 9, 18
PER_RUN = 50                    # people handed over per call (and per check)
LIST_BATCH = 500
SYNC, LIST = "email/reminders/sync", "email/reminders/list"
_WENT = ("sent", "unknown")     # a mail that went, or may have (the server stopped mid-send): never repeated


def key_for(person: dict) -> str:
    return f"{person['id']}:{person.get('deadline', '')}:{person.get('email', '')}"


def sync(cfg: dict, account: dict | None, timezone: str = "",
         should_stop=lambda: False, cancel_only: bool = False,
         today: _dt.date | None = None, now: float | None = None) -> dict:
    """Bring the list and the server into step. The caller holds the send lock. Returns the same shape as
    reminder_workers.send_due. `timezone` is kept for the caller; each reminder carries its own time and offset."""
    result = {"sent": 0, "failed": 0, "held": 0, "error": "", "detail": ""}
    today = today or _dt.date.today()
    now = time.time() if now is None else now
    try:
        _queue_if_off(cfg)
        _cancel(cfg, today)
        if cancel_only:
            return result
        _read_back(cfg, today, result)
        data = R.load(cfg)
        if (data["on"] and data["where"] == "server"
                and not R.message_problems(data["subject"], data["body"])):
            _hand_over(cfg, account, should_stop, today, now, result)
    except server_send.ServerSendError as e:
        result.update(error="server", detail=str(e))
    return result


def _set(cfg: dict, person_id: str, **fields) -> None:
    def change(d):
        person = R.find(d, person_id)
        if person is not None:
            person.update(fields)

    R.update(cfg, change)


def _queue_if_off(cfg: dict) -> None:
    def change(d):
        if d["on"] and d["where"] == "server":
            return
        for person in d["people"]:
            if person["state"] in (R.SERVER, R.HANDING):
                R.queue_cancel(d, person)

    R.update(cfg, change)


def _went(view: dict) -> str:
    """The day the reminder went ("" when it has not)."""
    for s in view.get("sent") or []:
        if s.get("state") in _WENT:
            return str(s.get("at") or "")[:10] or "?"
    return ""


def _cancel(cfg: dict, today: _dt.date) -> None:
    entries = [c for c in R.load(cfg).get("cancel") or [] if c.get("blast")]
    for batch in _batches(entries, PER_RUN):
        answer = server_send.call(SYNC, invoices=[{"key": c["blast"], "active": False, "reason": "stopped_by_you"}
                                                  for c in batch])
        views = {v.get("key"): v for v in answer.get("ladders") or []}
        refused = {r.get("key") for r in answer.get("refused") or []}

        def change(d, batch=batch, views=views, refused=refused):
            for entry in batch:
                if entry["blast"] in refused:
                    continue                                # kept: asked again at the next check
                view = views.get(entry["blast"], {})
                person = R.find(d, entry.get("person", ""))
                # Only if the row still points at that key: a changed date has already made it a new reminder.
                if person is not None and person.get("server_id") == entry["blast"]:
                    went = _went(view)
                    if went:
                        person.update(state=R.SENT, sent_on=today.isoformat() if went == "?" else went)
                    else:
                        person.update(state=R.WAITING)
                    person.update(server_id="", tag="", error="")
                d["cancel"] = [c for c in d["cancel"] if c != entry]

        R.update(cfg, change)


def _read_back(cfg: dict, today: _dt.date, result: dict) -> None:
    """What became of the ones handed over."""
    waiting = [p for p in R.load(cfg)["people"] if p["state"] == R.SERVER and p.get("server_id")]
    if not waiting:
        return
    views = {}
    for batch in _batches([p["server_id"] for p in waiting], LIST_BATCH):
        for view in server_send.call(LIST, keys=batch).get("ladders") or []:
            views[view.get("key")] = view
    for person in waiting:
        view = views.get(person["server_id"])
        if view is None:
            # The server no longer knows it: nobody can say whether it went. Never repeated by itself.
            _set(cfg, person["id"], state=R.CHECK, server_id="", tag="")
            continue
        went = _went(view)
        if went:
            _set(cfg, person["id"], state=R.SENT, sent_on=today.isoformat() if went == "?" else went,
                 error="", reply=str(view.get("reply") or ""))
            result["sent"] += 1
        elif view.get("state") == "stopped" and view.get("stop_reason") in ("bounced", "failed"):
            # Bounced or refused for good: not repeated unless the person asks for it.
            _set(cfg, person["id"], state=R.FAILED, attempts=R.MAX_ATTEMPTS, error=view["stop_reason"])
            result["failed"] += 1


def _waiting_to_go(data: dict, now: float) -> list:
    out = []
    for p in data["people"]:
        if p.get("done") or not R.complete(p) or R.cancelling(data, p["id"]):
            continue
        retry = (p["state"] == R.FAILED and p.get("attempts", 0) < R.MAX_ATTEMPTS
                 and now - p.get("last_try", 0) >= R.RETRY_AFTER)
        # HANDING: the last hand-over got no answer. Asking again is harmless (one reminder per key on the server).
        if p["state"] in (R.WAITING, R.HANDING) or retry:
            out.append(p["id"])
    return out


def start_of(person: dict) -> float:
    """09:00 on this computer's clock, the day after the deadline."""
    day = _dt.date.fromisoformat(person["deadline"]) + _dt.timedelta(days=1)
    return _dt.datetime.combine(day, _dt.time(SEND_FROM_HOUR)).timestamp()


def planned(person: dict, now: float) -> _dt.datetime:
    """When the reminder goes: 09:00 the morning after the deadline, or, when that has passed, now if it is between 09:00 and
    18:00 here, else the next 09:00. Local time with its offset, so the server keeps the same moment."""
    when = _dt.datetime.fromtimestamp(max(start_of(person), now)).astimezone()
    if when.hour >= SEND_TO_HOUR:
        when = (when + _dt.timedelta(days=1)).replace(hour=SEND_FROM_HOUR, minute=0, second=0, microsecond=0)
    elif when.hour < SEND_FROM_HOUR:
        when = when.replace(hour=SEND_FROM_HOUR, minute=0, second=0, microsecond=0)
    return when


def _fill_name(text: str, name: str) -> str:
    """{name} as Email Outreach fills it, here, because the server sends the text as it is given."""
    return (text or "").replace("{name}", (name or "").strip() or "there")


def item_for(data: dict, person: dict, now: float) -> dict:
    when = planned(person, now)
    goes = when.date()
    return {"key": key_for(person), "to_email": person["email"], "to_name": person.get("name", ""),
            "rungs": [{"key": "after", "at": when.isoformat(), "attach": False,
                       "subject": _fill_name(R.render(data["subject"], person, goes), person.get("name", "")),
                       "body": _fill_name(R.render(data["body"], person, goes), person.get("name", ""))}],
            "active": True}


def _hand_over(cfg, account, should_stop, today, now, result) -> None:
    queue = _waiting_to_go(R.load(cfg), now)
    if not queue:
        return
    if not account:
        result.update(error="no_account")
        return
    result["held"] = max(0, len(queue) - PER_RUN)
    mailbox = server_send.connect(account)
    if should_stop():
        return
    claimed = []

    def claim(d):
        for person_id in queue[:PER_RUN]:
            person = R.find(d, person_id)
            if not (d["on"] and person and person_id in _waiting_to_go(d, now)):
                continue
            claimed.append(item_for(d, person, now))
            person.update(state=R.HANDING, server_id=key_for(person), tag="", last_try=now)

    R.update(cfg, claim)                    # on disk BEFORE the server hears
    if not claimed:
        return
    answer = server_send.call(SYNC, mailbox_id=mailbox["id"], invoices=claimed)
    handed = {v.get("key") for v in answer.get("ladders") or []}
    refused = {r.get("key"): r.get("reason", "") for r in answer.get("refused") or []}

    def settle(d):
        for item in claimed:
            person = next((p for p in d["people"] if p.get("server_id") == item["key"]), None)
            if person is None:
                continue
            if item["key"] in refused:      # certain: the server made nothing for it
                person.update(state=R.FAILED, attempts=R.MAX_ATTEMPTS, error=refused[item["key"]], server_id="")
                result["failed"] += 1
            elif item["key"] in handed:
                person.update(state=R.SERVER, error="")

    R.update(cfg, settle)


def _batches(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i:i + size]
