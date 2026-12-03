"""
Inquiry — payment reminders sent from Prism's server
────────────────────────────────────────────────────
Phase 2 of Payments (docs/INQUIRY_MODULE_PLAN.md §6): every unpaid invoice gets a reminder ladder that Prism's server sends from the
owner's own mailbox, on its dates, with Prism closed — before the due date, on it, then firmer at +7 / +15 / +30 days (the days, the
wording and which rungs go are the owner's, in Reminder settings). A reply from the customer stops their reminders and puts them on
Call today.

The desktop stays the only judge of money. It works out each ladder here and hands it over (prism-wa email_pay.py, through the licence
server's /v1/payments, hosted_mail.py); when an invoice is paid, part-paid, promised or paused, the new ladder (or "stop") goes over on
the next sync. The server never decides an invoice is paid. Back from the server come the reminders it sent and any reply, written into
the invoice's timeline.

Phase 3 (1-Dec-2026): the same reminders can also go to the customer's WhatsApp from the owner's WhatsApp number, as one approved
message with a UPI QR for the amount pending and three buttons (Pay by UPI, Already paid, Call me) -- prism-wa ladder_wa.py. Which rungs
go on WhatsApp is the owner's, in Reminder settings; the UPI ID defaults to the one in Quotation details. Every e-mail reminder then says
"Pay by UPI: <link>", the invoice's own pay page with the QR. A WhatsApp answer stops the reminders exactly like an e-mail reply.

Qt-free: payments_page.py builds the statements and runs `PaymentSyncWorker` (workers.py) with what `plan_sync` says.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from addons.inquiry import receivables as R

DOOR = "payments"
BATCH = 50                                  # invoices per sync call (each may carry a statement)
IST = "+05:30"
RUNGS = (                                   # key, days from the due date, on, statement attached, also on WhatsApp
    ("before", -3, True, False, False),
    ("due", 0, True, False, True),
    ("late", 7, True, False, True),
    ("firm", 15, True, True, True),
    ("final", 30, True, True, False),
)
_VPA = re.compile(r"^[A-Za-z0-9.\-_]{2,256}@[A-Za-z][A-Za-z0-9.\-]{1,63}$")      # the server's own check (ladder_wa.clean_upi)
WHATSAPP_ROUTES = ("email/payments/whatsapp", "email/payments/whatsapp_setup")
RUNG_NAMES = {"before": "Before it is due", "due": "On the due date", "late": "A week late", "firm": "Two weeks late",
              "final": "A month late"}


def settings_of(inquiry_settings: dict) -> dict:
    """The Payments block of the Inquiry settings, every key present."""
    p = dict((inquiry_settings or {}).get("payments") or {})
    profile = (inquiry_settings or {}).get("profile") or {}
    saved = {r.get("key"): r for r in (p.get("rungs") or []) if isinstance(r, dict)}
    rungs = []
    for key, days, on, attach, wa in RUNGS:
        r = saved.get(key, {})
        rungs.append({"key": key, "days": int(r.get("days", days)), "on": bool(r.get("on", on)),
                      "attach": bool(r.get("attach", attach)), "wa": bool(r.get("wa", wa)), "subject": str(r.get("subject") or ""),
                      "body": str(r.get("body") or "")})
    return {"server": bool(p.get("server")), "sender": str(p.get("sender") or ""), "hour": min(max(int(p.get("hour", 10)), 0), 23),
            "credit_days": int(p.get("credit_days", R.DEFAULT_CREDIT_DAYS)), "rungs": rungs,
            "mailbox_id": str(p.get("mailbox_id") or ""), "mailbox_for": str(p.get("mailbox_for") or ""),
            "whatsapp": bool(p.get("whatsapp")),
            "upi_vpa": str(p.get("upi_vpa") or profile.get("upi_id") or "").strip(),
            "upi_name": str(p.get("upi_name") or (inquiry_settings or {}).get("company") or "").strip()}


def upi_ok(vpa: str) -> bool:
    return bool(_VPA.match((vpa or "").strip()))


def upi_on(ps: dict) -> bool:
    """WhatsApp reminders are switched on and the UPI ID is usable: invoices then carry a pay page (QR)."""
    return ps["whatsapp"] and upi_ok(ps["upi_vpa"])


def on_whatsapp(inv: R.Invoice, ps: dict) -> bool:
    """This invoice's reminders can go to the customer's WhatsApp."""
    return upi_on(ps) and bool(inv.phone)


def rungs_problem(rungs: list) -> str:
    """"" when the ladder's days run forward; otherwise what is wrong, in words for the owner."""
    days = [r["days"] for r in rungs]
    if any(b <= a for a, b in zip(days, days[1:])):
        return "Each reminder must come after the one before it."
    if not any(r["on"] for r in rungs):
        return "Switch on at least one reminder, or turn sending from the server off."
    return ""


def _at(day: date, hour: int) -> str:
    return f"{day.isoformat()}T{hour:02d}:00:00{IST}"


def whatsapp_text(state: dict) -> str:
    """The server's answer to "can WhatsApp reminders go?" (prism-wa ladder_wa.status), in words for the owner."""
    if state.get("ready"):
        return "Ready: the ticked reminders go to WhatsApp from your number, with the UPI QR."
    return str(state.get("note") or "WhatsApp reminders are not ready yet.")


def why_inactive(inv: R.Invoice, ps: dict) -> str:
    """"" when this invoice should have a ladder on the server; otherwise the reason it stops (sent to the server as the stop reason)."""
    if not ps["server"]:
        return "off"
    if not inv.is_open:
        return "paid"
    if inv.paused:
        return "paused"
    if not inv.due:
        return "no_due_date"
    if not inv.email and not on_whatsapp(inv, ps):
        return "no_address"
    return ""


def rungs_for(inv: R.Invoice, ps: dict, inquiry_settings: dict, today: date) -> list:
    """The whole ladder for one invoice: each rung's time, subject and text (in the same letter as a reminder sent from here), and
    "skip" for a rung switched off, or on or before a reminder already sent by hand. A promise to pay moves every rung before it to the
    day after the promise."""
    signature = inquiry_settings.get("signature", "") or inquiry_settings.get("company", "")
    out = []
    reminded_before = inv.reminders > 0
    for n, r in enumerate(ps["rungs"]):
        day = inv.due + timedelta(days=r["days"])
        if inv.promise is not None:
            day = max(day, inv.promise + timedelta(days=1))
        step = r["key"]
        earlier_past = all(inv.due + timedelta(days=e["days"]) < today for e in ps["rungs"][:n])
        if step == "final" and not reminded_before and earlier_past:
            step = "firm"                                    # "despite our earlier reminders" only when there were some
        subject, opener = R.ladder_text(inv, step, max(r["days"], 0), inquiry_settings,
                                        {"subject": r["subject"], "body": r["body"]})
        pay = "\n\nPay by UPI: {pay_link}" if upi_on(ps) else ""          # the server puts the invoice's pay page here
        body = f"Dear Sir,\n\n{opener}{pay}\n\nRegards,\n{signature}".rstrip()
        skip = not r["on"] or (inv.last_reminded is not None and day <= inv.last_reminded)
        rung = {"key": r["key"], "at": _at(day, ps["hour"]), "subject": subject, "body": body, "attach": r["attach"], "skip": skip}
        if on_whatsapp(inv, ps):
            rung["wa"] = r["wa"]
            if not inv.email:
                rung["email"] = False
        out.append(rung)
    return out


def payload(inv: R.Invoice, ps: dict, inquiry_settings: dict, today: date) -> dict:
    reason = why_inactive(inv, ps)
    if reason:
        return {"key": inv.id, "active": False, "reason": reason}
    out = {"key": inv.id, "to_email": inv.email, "to_name": "", "company": inv.party,
           "rungs": rungs_for(inv, ps, inquiry_settings, today), "active": True}
    if upi_on(ps):
        out["upi"] = {"vpa": ps["upi_vpa"], "name": ps["upi_name"], "amount": str(inv.pending), "note": inv.ref_no[:50],
                      "invoice": inv.ref_no, "due": R.shown_date(inv.due)}
        if inv.phone:
            out["to_phone"] = inv.phone
    if inv.resume:
        out["resume"] = True
    return out


def fingerprint(p: dict) -> str:
    return hashlib.sha256(json.dumps(p, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def wants_statement(p: dict, today: date) -> bool:
    """Whether a rung still to come carries the statement."""
    return bool(p.get("active")) and any(r["attach"] and not r["skip"] for r in p["rungs"])


@dataclass
class SyncPlan:
    push: list = field(default_factory=list)          # payloads (without files) that differ from what the server holds
    keys: list = field(default_factory=list)          # every invoice the server has, to read back
    fingerprints: dict = field(default_factory=dict)  # key -> fingerprint of what is being pushed


def plan_sync(book: R.Book, inquiry_settings: dict, today: date) -> SyncPlan:
    ps = settings_of(inquiry_settings)
    plan = SyncPlan()
    for inv in book.invoices:
        p = payload(inv, ps, inquiry_settings, today)
        fp = fingerprint(p)
        if not p["active"] and not inv.synced:
            continue                                     # never on the server: nothing to stop
        if fp != inv.synced:
            plan.push.append(p)
            plan.fingerprints[inv.id] = fp
        if inv.synced or p["active"]:
            plan.keys.append(inv.id)
    for gone in book.removed:
        plan.push.append({"key": gone, "active": False, "reason": "removed"})
        plan.fingerprints[gone] = "removed"
    return plan


def apply_results(book: R.Book, plan: SyncPlan, result: dict, today: date) -> list:
    """Write what came back into the book: what was handed over (so it is not sent again), the reminders the server sent, a reply,
    a bounce, the next reminder. Returns lines for the status bar (refusals)."""
    refused = {str(r.get("key")): str(r.get("reason") or "") for r in result.get("refused") or []}
    notes = []
    for key, fp in plan.fingerprints.items():
        if key in refused:
            inv = book.find(key)
            notes.append(f"{inv.ref_no if inv else key}: {refused[key]}")
            continue
        if fp == "removed":
            book.removed = [k for k in book.removed if k != key]
            continue
        inv = book.find(key)
        if inv is not None:
            inv.synced = fp
            inv.resume = False
    for view in result.get("ladders") or []:
        inv = book.find(str(view.get("key") or ""))
        if inv is not None:
            _take_view(inv, view, today)
    return notes


def _day(value) -> date | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone().date() if value else None
    except ValueError:
        return None


def _take_view(inv: R.Invoice, view: dict, today: date) -> None:
    for s in view.get("sent") or []:
        key = str(s.get("key") or s.get("step"))
        if s.get("state") not in ("sent", "unknown") or key in inv.server_sent:
            continue
        inv.server_sent.append(key)
        on = _day(s.get("at")) or today
        inv.reminders += 1
        inv.last_reminded = max(inv.last_reminded or on, on)
        inv.log("Reminder sent from Prism's server", str(s.get("subject") or ""), on)
    reply = str(view.get("reply") or "").strip()
    if reply and view.get("stop_reason") == "replied" and not inv.replied and not inv.resume:
        last_reply = next((h for h in reversed(inv.history) if h.get("what") == "They replied"), None)
        if not (last_reply and last_reply.get("detail") == reply[:300]):
            inv.replied, inv.replied_on = reply[:300], today
            inv.log("They replied", reply[:300], today)
    if view.get("stop_reason") == "bounced" and not inv.server_note:
        inv.server_note = "The reminder bounced — check the e-mail address."
        inv.log("Reminder bounced", inv.email, today)
    wa = view.get("wa") or {}
    for s in wa.get("sent") or []:
        key = "wa:" + str(s.get("key") or s.get("step"))
        state = s.get("state")
        if state in ("sent", "delivered", "read") and key not in inv.server_sent:
            inv.server_sent.append(key)
            on = _day(s.get("at")) or today
            inv.last_reminded = max(inv.last_reminded or on, on)
            inv.log("WhatsApp reminder sent", R.shown_phone(inv.phone), on)
        elif state == "failed" and key + ":failed" not in inv.server_sent:
            inv.server_sent.append(key + ":failed")
            inv.server_note = "The WhatsApp reminder did not reach them — check the number."
            inv.log("WhatsApp reminder failed", str(s.get("error") or R.shown_phone(inv.phone)), today)
    inv.wa_note = str(wa.get("note") or "")
    inv.pay_url = str(view.get("pay_url") or "")
    coming = [n for n in (view.get("next"), wa.get("next")) if n and n.get("at")]
    nxt = min(coming, key=lambda n: _day(n.get("at")) or today) if coming else {}
    inv.next_reminder = f"{(_day(nxt.get('at')) or today).isoformat()}|{nxt.get('key') or ''}" if nxt else ""


def next_reminder_text(inv: R.Invoice) -> str:
    """'10-12-2026 (On the due date)' or ""."""
    if not inv.next_reminder:
        return ""
    day, _, key = inv.next_reminder.partition("|")
    shown = R.shown_date(R.parse_date(day))
    return f"{shown} ({RUNG_NAMES.get(key, key)})" if key else shown


def mailbox_tag(sender: dict) -> str:
    """What the connected mailbox on the server was made from; when it changes (a new password), connect again."""
    bits = [sender.get(k) or "" for k in ("address", "host", "port", "password")]
    return hashlib.sha256("|".join(str(b) for b in bits).encode("utf-8")).hexdigest()[:16]


def batches(items: list, size: int = BATCH):
    for i in range(0, len(items), size):
        yield items[i:i + size]
