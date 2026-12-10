"""
Email Outreach — send from Prism's server
─────────────────────────────────────────
The owner, 28/29-Nov-2026: "the email outreach needs to be working even when the prism app is not turned on.. host it on render with
prism wa so that we could send the mails and burst even when prism is off".

A send from this computer stops when Prism closes ("keep Prism open until then"). Handed to the server instead, the same send — the
subject, the message ({name} filled for each person), the attachments, the list, the pace (gap plus random extra), the daily cap, the
start time and the Sent-folder copy — goes out from Render, with Prism closed, from the owner's own account:

    hand_over()   connect the account on the server (its login is tried there and its password kept encrypted; done on every hand-over,
                  so a password changed here is changed there too), then create the send with its schedule, speed, safety switches and
                  follow-ups (server_box.py). Nothing is sent from this computer
    send_test()   one mail to the owner now, exactly as the first person will get it
    estimate()    when the first e-mails will be done and how many go a day, from the same rules the server keeps
    blasts()      the sends on the server, with how far each has got; pause() / resume() / stop()
    sync()        a send that has finished is written into the sent log (~/Prism Email/sent.json) once, like a send from here, so "did
                  that go?" is still answered by looking. Which ones are written is kept in SYNCED_FILE beside it

Everything goes through Prism's licence server (/v1/outreach/<area>/<action>), which checks the seat and the Email Outreach licence and
names the workspace. Qt-free: the screens call it from a worker. `set_transport` lets tests answer instead of the server, and a source
run can talk straight to a local prism-wa (`direct()`), which an installed build never does.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from addons.email import sent_log

TIMEOUT = 60                        # connecting makes the server try a login; a send carries its attachments
RETRIES = 1
MAX_FILES_BYTES = 10 * 1024 * 1024  # the server's limit for one send's attachments, together
# Never repeated by itself: the answer may be lost after the server has already acted, and a repeat would mail people twice.
ONCE_ONLY = ("email/blasts/create", "email/blasts/test")
SYNCED_FILE = "server_sends.json"
_send: Optional[Callable] = None
_lock = threading.Lock()


class ServerSendError(Exception):
    """A refusal or a failure, in words for the owner; `reason` for the screen to act on (login_refused, FEATURE_NOT_LICENSED…)."""

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        self.reason = reason


def set_transport(fn: Optional[Callable]) -> None:
    """Tests: fn(route, data) -> dict answers instead of the licence server."""
    global _send
    _send = fn


def direct() -> Optional[tuple]:
    """Trying it on one PC (a source run only; an installed build ignores it): PRISM_OUTREACH_DIRECT=<a local prism-wa's address>,
    PRISM_OUTREACH_TOKEN=<its WA_INTERNAL_TOKEN>, PRISM_OUTREACH_TENANT=<a workspace id in its database>. The calls then go straight
    to that prism-wa, with no licence server in between. (url, token, tenant) or None."""
    import sys
    url = os.environ.get("PRISM_OUTREACH_DIRECT", "").strip().rstrip("/")
    if not url or getattr(sys, "frozen", False):
        return None
    return url, os.environ.get("PRISM_OUTREACH_TOKEN", ""), os.environ.get("PRISM_OUTREACH_TENANT", "")


def _direct_call(target: tuple, route: str, data: dict) -> dict:
    import urllib.error
    import urllib.request
    url, token, tenant = target
    req = urllib.request.Request(f"{url}/internal/{route}", data=json.dumps({**data, "tenant_id": tenant}).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "X-Internal-Token": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            out = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            out = {}
        raise ServerSendError(str(out.get("message") or f"The local prism-wa answered HTTP {e.code}."), str(out.get("error") or e.code)) from None
    except OSError as e:
        raise ServerSendError(f"Couldn't reach the local prism-wa at {url} ({e}).", "unreachable") from None
    return {k: v for k, v in out.items() if k != "ok"}


def call(route: str, **data) -> dict:
    if _send is not None:
        return _send(route, data)
    target = direct()
    if target is not None:
        return _direct_call(target, route, data)
    import app_meta
    import licensing
    from licensing.client import ServerError, Unreachable
    body = {"license_id": licensing.state().license_id, "device_fp": licensing.device_fingerprint(),
            "app_version": app_meta.VERSION, "data": data}
    try:
        return licensing.client.call("/v1/outreach/" + route, body, app_version=app_meta.VERSION, timeout=TIMEOUT,
                                     retries=0 if route in ONCE_ONLY else RETRIES)
    except ServerError as e:
        if e.code in ("http_404", "http_405", "http_501"):
            raise ServerSendError("Prism's server can't send e-mail yet. Ask Alphakore to update it.", "outdated") from e
        raise ServerSendError(e.message, str((e.detail or {}).get("reason") or e.code)) from e
    except Unreachable:
        raise ServerSendError("Couldn't reach Prism's server — check this computer's internet connection and try again.",
                              "unreachable") from None


# ── handing a send over ──────────────────────────────────────────────────────

def files_payload(files: list) -> list:
    """The attachments as the server takes them: name, type and the bytes in base64. Over 10 MB together is refused here, before
    anything is uploaded."""
    out, total = [], 0
    for f in files or ():
        path = f.get("path") or ""
        with open(path, "rb") as fh:
            data = fh.read()
        total += len(data)
        if total > MAX_FILES_BYTES:
            raise ServerSendError("Attachments over 10 MB together can't be sent from the server. Send them from this computer, or "
                                  "send a link instead.", "files_too_big")
        name = f.get("name") or os.path.basename(path)
        mime = f.get("mime") or mimetypes.guess_type(name)[0] or "application/octet-stream"
        out.append({"name": name, "mime": mime, "data": base64.b64encode(data).decode("ascii")})
    return out


def connect(sender: dict) -> dict:
    """The sending account on the server: its address, password and outgoing server, as Email Outreach keeps them."""
    port = int(sender.get("port") or 465)
    data = {"address": (sender.get("address") or "").strip(), "password": sender.get("password") or "",
            "smtp_host": (sender.get("host") or "").strip(), "smtp_port": port if port in (465, 587) else 465,
            "from_name": (sender.get("name") or sender.get("from_name") or "").strip()}
    return dict(call("email/mailboxes/connect", **data).get("mailbox") or {})


SETTING_KEYS = ("timezone", "days", "start_hour", "end_hour", "daily_cap", "gap_min_seconds", "gap_max_seconds", "bounce_pause_percent",
                "one_click_unsubscribe", "copy_to_sent", "stop_on_auto_reply", "followups")


def hand_over(sender: dict, recipients: list, subject: str, body: str, files: list, settings: dict, *, list_name: str = "") -> dict:
    """Give one send to the server with its settings (server_box.ServerSendBox.values()). Returns {"blast", "skipped", "mailbox"}."""
    payload = files_payload(files)                          # refused before the account is touched
    mailbox = connect(sender)
    start_at = float(settings.get("start_at") or 0)
    when = datetime.fromtimestamp(start_at, tz=timezone.utc).isoformat() if start_at else ""
    out = call("email/blasts/create", mailbox_id=mailbox["id"], subject=subject, body=body,
               recipients=[{"email": r.get("email", ""), "name": r.get("name", "")} for r in recipients], files=payload,
               start_at=when, list_name=list_name, **{k: settings[k] for k in SETTING_KEYS if k in settings})
    return {**out, "mailbox": mailbox}


def plan() -> Optional[dict]:
    """This licence's Email Outreach plan from the console (app/module_plans.py on the licence server): {"plan_name", "limits":
    {"addresses", "deep_checks", "versions", "followups"}, ...}, or None when it has none (nothing is limited). A server from before
    plans answers 404, which is the same as no plan."""
    try:
        return call("plan/get").get("plan") or None
    except ServerSendError as e:
        if e.reason in ("outdated", "NOT_FOUND", "http_404", "404"):
            return None
        raise


def hand_over_many(senders: list, recipients: list, subject: str, body: str, files: list, settings: dict, *,
                   versions: Optional[list] = None, mode: str = "turns", list_name: str = "", seed: Optional[int] = None) -> dict:
    """One send split over several addresses (10-Dec-2026). `senders` is [(account, per_day)]: each address gets its share of the list
    (campaign.groups, "turns" or "random") as its own send on the server, at its own daily number. `versions` is [{"subject", "body"}]
    with the original first; each person gets one, balanced over the list.

    Every address is connected (its login tried) BEFORE anything is created, so a wrong password stops the whole send rather than half
    of it. Returns {"blasts": [...], "skipped": [...], "failed": [{"address", "message"}], "versions_ignored": bool}."""
    from addons.email import campaign
    versions = [v for v in (versions or []) if (v.get("subject") or "").strip() and (v.get("body") or "").strip()]
    payload = files_payload(files)
    groups = campaign.groups(recipients, len(senders), max(1, len(versions)), mode, seed)
    boxes = [connect(account) for account, _cap in senders]
    start_at = float(settings.get("start_at") or 0)
    when = datetime.fromtimestamp(start_at, tz=timezone.utc).isoformat() if start_at else ""
    out = {"blasts": [], "skipped": [], "failed": [], "versions_ignored": False}
    for i, ((account, per_day), box) in enumerate(zip(senders, boxes)):
        people = groups.get(i) or []
        if not people:
            continue
        extra = {k: settings[k] for k in SETTING_KEYS if k in settings}
        extra["daily_cap"] = int(per_day or 0)
        data = dict(mailbox_id=box["id"], subject=subject, body=body, files=payload, start_at=when, list_name=list_name,
                    recipients=[{"email": r.get("email", ""), "name": r.get("name", ""), "version": r.get("version", 0)} for r in people],
                    **extra)
        if len(versions) > 1:
            data["versions"] = [{"subject": v["subject"], "body": v["body"]} for v in versions]
        try:
            res = call("email/blasts/create", **data)
        except ServerSendError as e:
            out["failed"].append({"address": account.get("address", ""), "message": str(e), "people": len(people)})
            continue
        blast = res.get("blast") or {}
        if len(versions) > 1 and "versions" not in blast:
            out["versions_ignored"] = True          # a prism-wa from before versions sent the original to everyone
        out["blasts"].append({**blast, "address": account.get("address", "")})
        out["skipped"] += res.get("skipped") or []
    return out


def send_test(sender: dict, to: str, subject: str, body: str, files: list, as_name: str = "") -> dict:
    """One mail now to `to` (the owner), as `as_name` will get the first one. {"sent_to"}."""
    payload = files_payload(files)
    mailbox = connect(sender)
    return call("email/blasts/test", mailbox_id=mailbox["id"], to=to, subject=subject, body=body, files=payload, as_name=as_name)


# Windows Python has no time-zone database (no tzdata), so the estimate falls back to each zone's standard offset in minutes. It is an
# estimate ("around"); the server, on Linux, keeps the real zones, daylight saving included.
_OFFSETS = {"Asia/Kolkata": 330, "Asia/Dubai": 240, "Asia/Singapore": 480, "Europe/London": 0, "Europe/Berlin": 60,
            "America/New_York": -300, "America/Los_Angeles": -480, "Australia/Sydney": 600}


def _zone(name: str):
    try:
        return ZoneInfo(name)
    except Exception:                                    # noqa: BLE001 — ZoneInfoNotFoundError, or no tzdata at all
        return timezone(timedelta(minutes=_OFFSETS.get(name, 330)))


def estimate(n: int, settings: dict, *, now: Optional[datetime] = None, sent_today: int = 0) -> dict:
    """When the first e-mails to `n` people will be done, by the server's rules: only on the send's days and hours (in its time zone), at
    most the daily limit (today's already-sent count included), the average of the gap range apart. Follow-ups run on after that.
    {"finish": datetime (in the send's time zone), "per_day": int, "followups_until": datetime or None}."""
    zone = _zone(settings.get("timezone") or "Asia/Kolkata")
    days = set(settings.get("days") or range(7))
    start_h, end_h = int(settings.get("start_hour", 0)), int(settings.get("end_hour", 24))
    cap = int(settings.get("daily_cap") or 0)
    low = float(settings.get("gap_min_seconds") or 60)
    gap = (low + max(low, float(settings.get("gap_max_seconds") or low))) / 2.0
    t = (now or datetime.now(timezone.utc)).astimezone(zone)
    begin = float(settings.get("start_at") or 0)
    if begin:
        t = max(t, datetime.fromtimestamp(begin, tz=timezone.utc).astimezone(zone))
    today, count, left = t.date(), int(sent_today or 0), max(0, int(n))
    window = max(0.0, (end_h - start_h) * 3600.0)
    per_day = int(min(cap or 10 ** 9, window // gap + 1 if gap else 10 ** 9))
    for _ in range(200000):
        if left <= 0:
            break
        if t.date() != today:
            today, count = t.date(), 0
        if t.weekday() not in days or t.hour >= end_h or (cap and count >= cap):
            t = (t + timedelta(days=1)).replace(hour=start_h, minute=0, second=0, microsecond=0)
            continue
        if t.hour < start_h:
            t = t.replace(hour=start_h, minute=0, second=0, microsecond=0)
            continue
        left -= 1
        count += 1
        if left:
            t += timedelta(seconds=gap)
    followups = settings.get("followups") or []
    until = t + timedelta(days=sum(int(f.get("after_days") or 0) for f in followups)) if followups else None
    return {"finish": t, "per_day": max(1, per_day), "followups_until": until}


# ── the sends on the server ──────────────────────────────────────────────────

def blasts(limit: int = 20) -> list:
    return list(call("email/blasts/list", limit=limit).get("blasts") or [])


def mailboxes() -> list:
    return list(call("email/mailboxes/list").get("mailboxes") or [])


def pause(blast_id: str) -> dict:
    return dict(call("email/blasts/pause", blast_id=blast_id).get("blast") or {})


def resume(blast_id: str) -> dict:
    return dict(call("email/blasts/resume", blast_id=blast_id).get("blast") or {})


def stop(blast_id: str) -> dict:
    return dict(call("email/blasts/stop", blast_id=blast_id).get("blast") or {})


def _synced_path(cfg: dict) -> str:
    return os.path.join(sent_log.folder(cfg), SYNCED_FILE)


def synced(cfg: dict) -> set:
    try:
        with open(_synced_path(cfg), encoding="utf-8") as f:
            return set(json.load(f).get("ids") or [])
    except (OSError, ValueError, TypeError, AttributeError):
        return set()


def _mark_synced(cfg: dict, ids: set) -> None:
    os.makedirs(sent_log.folder(cfg), exist_ok=True)
    tmp = _synced_path(cfg) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ids": sorted(ids)}, f)
    os.replace(tmp, _synced_path(cfg))


def sync(cfg: dict) -> dict:
    """The sends on the server, and every one that has finished written into the sent log once. {"blasts": [...], "logged": n}."""
    if not _lock.acquire(blocking=False):
        return {"blasts": [], "logged": 0, "busy": True}
    try:
        found = blasts()
        done = synced(cfg)
        logged = 0
        for b in found:
            if b.get("state") not in ("done", "stopped") or b.get("id") in done:
                continue
            people = list(call("email/blasts/people", blast_id=b["id"]).get("people") or [])
            sent_log.record(cfg, to=[{"email": p.get("email", ""), "name": p.get("name", "")} for p in people],
                            subject=b.get("subject", ""), body=b.get("body", ""),
                            sent=[p["email"] for p in people if p.get("status") in ("sent", "replied", "unsubscribed", "following up")],
                            failed=[(p["email"], p.get("error") or p.get("status")) for p in people if p.get("status") in ("bounced", "failed")],
                            attachments=list(b.get("files") or []), list_name=b.get("list_name", ""),
                            stopped=b.get("state") == "stopped", sender=b.get("sender", ""))
            done.add(b["id"])
            _mark_synced(cfg, done)
            logged += 1
        return {"blasts": found, "logged": logged}
    finally:
        _lock.release()
