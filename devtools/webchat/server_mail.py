"""On the hosted website every mail leaves from Prism's paid server (prism-wa): Render's free plan blocks the mail ports.

`install()` puts these in place of the engine's `verify` and `send_bulk`, so each caller (quotations, replies, follow-ups, deadline
reminders) keeps its own code. One mail to one person uses the server's keyed schedules (email/reminders): asking twice with one key
never sends twice, and a copy goes to Sent. A send to a list goes as a blast instead (mail_web.py, chat.outreach_server).
Prism on a person's own computer has no gate and still sends directly.
"""
from __future__ import annotations

import os
import time
import uuid
from datetime import datetime, timezone

from addons.email import server_send
from addons.email.reminder_server import LIST, SYNC, _went

WAIT, EVERY = 60, 1.5               # seconds: a quotation is not left in a queue nobody watches
MAX_FILES_BYTES = 2 * 1024 * 1024   # prism-wa email_pay.MAX_FILE_BYTES
UNSURE = "the connection timed out, so it may have gone. Look in your Sent folder before you send it again."
_boxes: dict = {}                   # address -> (password, host, port, the server's id): the server allows 10 logins an hour


def on() -> bool:
    return bool(os.environ.get("PRISM_CHAT_GATE"))      # set by front.py


def install() -> None:
    if on():
        import core_bridge as CB
        CB.mailer.verify, CB.mailer.send_bulk = verify, send_bulk


def _mailbox(account: dict, fresh: bool = False) -> str:
    address, login = account["address"].strip().lower(), (account["password"], account.get("host"), account.get("port"))
    kept = _boxes.get(address)
    if fresh or not kept or kept[:3] != login:
        _boxes.pop(address, None)
        kept = _boxes[address] = (*login, server_send.connect(account)["id"])
    return kept[3]


def verify(cfg: dict) -> str:
    try:
        _mailbox(cfg["email"], fresh=True)
        return ""
    except server_send.ServerSendError as e:
        return str(e)


def _hand_over(account: dict, item: dict) -> dict:
    out = server_send.call(SYNC, mailbox_id=_mailbox(account), invoices=[item])
    if out.get("refused"):
        raise server_send.ServerSendError(out["refused"][0]["reason"], "refused")
    return out["ladders"][0]


def _leaving(view: dict) -> bool:
    return any(s.get("state") == "sending" for s in view.get("sent") or [])


def _why(address: str) -> str:
    box = next((m for m in server_send.mailboxes() if str(m.get("address")).lower() == address.lower()), {})
    _boxes.pop(address.lower(), None)                   # the next try signs in again, which also lifts a pause
    if box.get("paused_until") and box.get("last_error"):
        return f"the mail server refused it: {box['last_error']}"
    if box.get("daily_cap") and box.get("sent_today", 0) >= box["daily_cap"]:
        return f"{address} has reached its limit of {box['daily_cap']} mails today."
    if box.get("waiting"):
        return f"{address} is busy with a bulk send. Pause that send in Email Outreach, or try again when it is done."
    return "Prism's server could not send it in time. Try again."


def _send_one(account: dict, to: dict, subject: str, body: str, files: list) -> str:
    """"" when it went, else why not. Never leaves the mail waiting on the server."""
    name = (to.get("name") or "").strip() or "there"
    key = "web-" + uuid.uuid4().hex
    item = {"key": key, "to_email": to["email"], "to_name": to.get("name") or "", "files": files, "rungs": [
        {"at": datetime.now(timezone.utc).isoformat(), "subject": subject.replace("{name}", name), "body": body.replace("{name}", name), "attach": bool(files)}]}
    until, view, error = time.time() + WAIT, {}, ""
    try:
        _mailbox(account)
    except server_send.ServerSendError as e:
        return str(e)                                   # nothing was handed over yet
    try:
        try:
            view = _hand_over(account, item)
        except server_send.ServerSendError as e:
            if e.reason != "unknown_mailbox":           # removed on the server since: connect it again, once
                raise
            _mailbox(account, fresh=True)
            view = _hand_over(account, item)
        while time.time() < until and not _went(view) and view.get("state") == "active" and (_leaving(view) or not view.get("sent")):
            time.sleep(EVERY)
            view = (server_send.call(LIST, keys=[key]).get("ladders") or [{}])[0]
    except server_send.ServerSendError as e:
        view, error = {}, str(e)                        # it may have arrived all the same: take it back, and read what became of it
    try:
        if not _went(view) and view.get("state") != "stopped":
            view = server_send.call(SYNC, invoices=[{"key": key, "active": False, "reason": "stopped_by_you"}])["ladders"][0]
            until = time.time() + WAIT
            while _leaving(view) and time.time() < until:       # it was on its way out when it was taken back
                time.sleep(EVERY)
                view = server_send.call(LIST, keys=[key])["ladders"][0]
        if _went(view):
            return ""
        if _leaving(view):
            return UNSURE
        if view.get("stop_reason") == "bounced":
            return "that address does not exist."
        if view.get("stop_reason") == "failed":
            return "their mail server refused it."
        return error or _why(account["address"])
    except (server_send.ServerSendError, LookupError):
        return UNSURE


def send_bulk(cfg: dict, recipients: list, subject: str, body: str, files: list, *_pace, on_progress=None, should_stop=None, limit: int = 0, **_kw):
    """The engine's send_bulk, one person at a time through the server. ([addresses it went to], [(address, why not)])"""
    account, sent, failed = cfg["email"], [], []
    people = recipients[:limit] if limit else recipients
    if sum(os.path.getsize(f["path"]) for f in files or ()) > MAX_FILES_BYTES:
        payload, error = [], "the attachment is over 2 MB. Send a smaller file, or use Email Outreach, which takes 10 MB."
    else:
        payload, error = server_send.files_payload(files), ""
    for i, to in enumerate(people, 1):
        if should_stop and should_stop():
            break
        why = error or _send_one(account, to, subject, body, payload)
        failed.append((to["email"], why)) if why else sent.append(to["email"])
        if on_progress:
            on_progress(i, len(people), to["email"], not why, why)
    return sent, failed
