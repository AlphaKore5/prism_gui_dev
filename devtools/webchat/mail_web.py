"""Email Outreach on the web: the desktop screen, compose window, accounts and deadline reminders, as JSON calls.

The page (mail.html) asks; this answers from the same settings, sent log and reminder list the desktop uses.
The rules and most of the words are the desktop's own (server_box, dialog, campaign, listcheck, domaincheck,
reminders), borrowed rather than written again, so the two cannot disagree.

A send always goes in two steps: "ask" freezes exactly what would go and says it in words, "send" does that and
nothing else. A send from here runs on the server, so the page can be closed; one runs at a time, shared with the chat.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time

import core_bridge as CB
import email_config
import licensing
import send_ledger
import server_mail
from addons.email import campaign, domaincheck, listcheck, reminders as R, sent_log, server_send, versions as V
from addons.email import reminder_dialog as RD, server_box as SB
from addons.email.dialog import EmailComposeDialog as Desk
from addons.email.extras import RotationBox, VersionsBox, list_report_words
from addons.email.panel import SHOW_SENT, SHOW_SERVER, STATE_WORDS, server_line

FEATURE = "email"
LOG = logging.getLogger("prism.webchat")
DRAFT = "draft.json"                    # the mail being written on the page, kept until it is sent or cleared
DRAFT_KEYS = ("from", "to", "list", "list_name", "subject", "body", "goal", "files", "start_at", "versions", "mode", "version_note", "caps", "policy", "copy", "server", "box")
JOURNAL = "sending.json"                # the send under way, so one cut short is still written into the sent log
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_checking = threading.Lock()


class Problem(Exception):
    """Said to the owner as it is; `field` names the box on the page it is about."""

    def __init__(self, text: str, field: str = ""):
        super().__init__(text)
        self.field = field


def call(chat, route: str, data: dict, lock) -> dict:
    if not licensing.has(FEATURE):
        return {"ok": False, "error": "Email Outreach is not in your plan.", "reason": "plan_feature"}
    fn = ROUTES.get(route)
    if fn is None:
        return {"ok": False, "error": "Unknown request."}
    try:
        return {"ok": True, "reply": fn(Web(chat, lock), data)}
    except (Problem, server_send.ServerSendError) as e:
        return {"ok": False, "error": str(e), "reason": getattr(e, "reason", ""), "field": getattr(e, "field", "")}
    except R.StoreError as e:
        return {"ok": False, "error": f"The reminder list could not be read, so nothing will be sent or changed: {e}"}
    except CB.ai_client.AiError as e:
        return {"ok": False, "error": f"Could not write it: {e}"}


class Web:
    def __init__(self, chat, lock):
        self.chat, self.lock = chat, lock
        self.cfg = chat.cfg()
        for name, empty in (("mail_files", {}), ("mail_asks", {}), ("mail_server", {})):
            if not hasattr(chat, name):
                setattr(chat, name, empty)

    def change(self, fn) -> None:
        """Read the settings again, change them, save: never over something the chat saved meanwhile."""
        with self.lock:
            self.cfg = fn(self.chat.cfg()) or self.cfg
            self.chat.save(self.cfg)

    def files(self, ids) -> list:
        found = [self.chat.mail_files.get(i) for i in ids or ()]
        if any(f is None or not os.path.exists(f["path"]) for f in found):
            raise Problem("A file you attached is no longer here. Remove it and attach it again.")
        return found

    def writer(self) -> None:
        if not self.chat.has_ai():
            raise Problem("Prism needs your Prism key to write. Type the message yourself instead.")


# ── what is on the compose page, read once ───────────────────────────────
def _int(value, low, high, default=0) -> int:
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError, OverflowError):
        return default


def _float(value, low, high, default) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


class _Card:
    """The desktop's "Send from Prism's server" card without its window: the same summary, estimate and refusals."""
    summary, problem, estimate_words = SB.ServerSendBox.summary, SB.ServerSendBox.problem, SB.ServerSendBox.estimate_words

    def __init__(self, box: dict, recipients: list, server_today):
        self._recipients, self._server_today = recipients, server_today
        d, b = SB.DEFAULTS, box or {}
        low = _int(b.get("gap_min_seconds"), 30, 7200, d["gap_min_seconds"])
        self._v = {
            "start_at": _float(b.get("start_at"), 0, 4e9, 0.0),
            "timezone": b.get("timezone") if b.get("timezone") in [z for _l, z in SB.ZONES] else d["timezone"],
            "days": sorted({x for x in (b.get("days") if isinstance(b.get("days"), list) else d["days"]) if x in range(7)}),
            "start_hour": _int(b.get("start_hour"), 0, 23, d["start_hour"]), "end_hour": _int(b.get("end_hour"), 1, 24, d["end_hour"]),
            "daily_cap": _int(b.get("daily_cap"), 0, 10000, d["daily_cap"]),
            "gap_min_seconds": low, "gap_max_seconds": max(low, _int(b.get("gap_max_seconds"), 30, 7200, d["gap_max_seconds"])),
            "bounce_pause_percent": _int(b.get("bounce_pause_percent"), 0, 50, d["bounce_pause_percent"]),
            "one_click_unsubscribe": bool(b.get("one_click_unsubscribe", True)), "copy_to_sent": bool(b.get("copy_to_sent", True)),
            "stop_on_auto_reply": bool(b.get("stop_on_auto_reply", True)),
            "followups": [{"after_days": _int(f.get("after_days"), 1, 60, 3), "subject": str(f.get("subject") or "").strip(),
                           "body": str(f.get("body") or "").strip()} for f in (b.get("followups") or [])[:SB.MAX_FOLLOWUPS]]}
        if self._v["start_at"] <= time.time():
            self._v["start_at"] = 0.0

    def values(self) -> dict:
        return dict(self._v)

    def remembered(self) -> dict:
        return {k: v for k, v in self._v.items() if k != "start_at"}

    def followups(self) -> list:
        return self._v["followups"]


class _Rotation:
    problem = RotationBox.problem

    def __init__(self, rows, mode, limit):
        self._rows, self._mode, self._limit = rows, mode if mode in campaign.MODES else campaign.TURNS, limit

    def chosen(self) -> list:
        return self._rows

    def words(self, people: int) -> tuple[str, str]:
        n = len(self._rows)
        risky = [a["address"] for a, cap in self._rows if campaign.risky(cap)]
        warn = (f"Risky: {', '.join(risky)}. Above {campaign.RISKY_PER_DAY} cold emails a day from one address (or with no limit), Gmail and "
                "Outlook start sending them to spam and may block the address. You decide; Prism does not stop it.") if risky else ""
        out = [f"{n} of {self._limit} addresses your plan allows."] if self._limit else []
        if people and n:
            share = -(-people // n)
            days = campaign.days_to_finish([share] * n, [cap for _a, cap in self._rows])
            out.append(f"About {share} people per address; done in about {max(1, days)} sending day(s).")
        return " ".join(out), warn


class _Versions:
    problem = VersionsBox.problem

    def __init__(self, found, limit):
        self.found, self._limit = found, limit

    def count(self) -> int:
        return 1 + len(self.found)


class Compose:
    """One look at the page's boxes: who, what, when, from where. `policy`, `plan` and the words are the desktop's."""
    pace_words, pace_summary = Desk._pace_words, Desk._pace_summary

    def __init__(self, w: Web, d: dict):
        self.w, self.cfg = w, w.cfg
        senders = email_config.active_senders(w.cfg)
        wanted = str(d.get("from") or "").lower()
        self.sender = next((a for a in senders if a["address"].lower() == wanted), None) or email_config.default_sender(w.cfg)
        self.typed = str(d.get("to") or "")
        self.list = [{"email": str(r.get("email") or "").strip().lower(), "name": str(r.get("name") or "").strip()}
                     for r in d.get("list") or [] if isinstance(r, dict) and r.get("email")]
        self.list_name = str(d.get("list_name") or "")[:200] if self.list else ""
        seen, self.recipients = set(), []
        for r in self.list + [{"email": e.lower(), "name": ""} for e in _EMAIL.findall(self.typed)]:
            if r["email"] not in seen:
                seen.add(r["email"])
                self.recipients.append(r)
        never = w.chat.book.do_not_contact()
        self.never = [r["email"] for r in self.recipients if r["email"] in never]
        self.recipients = [r for r in self.recipients if r["email"] not in never]
        self.subject, self.body = " ".join(str(d.get("subject") or "").split()), str(d.get("body") or "").strip()
        self.goal, self.file_ids = str(d.get("goal") or "").strip(), list(d.get("files") or [])
        p = d.get("policy") or {}
        self._policy = {"gap_seconds": _float(p.get("gap_seconds"), 0.5, 3600, 2.0), "jitter_seconds": _float(p.get("jitter_seconds"), 0, 3600, 0.0),
                        "max_per_run": _int(p.get("max_per_run"), 0, 100000), "max_per_day": _int(p.get("max_per_day"), 0, 100000)}
        self.once = bool(d.get("once"))                         # this pace is for this send only
        self._start = _float(d.get("start_at"), 0, 4e9, 0.0)
        self._copy, self._server = bool(d.get("copy", True)), bool(d.get("server")) or server_mail.on()
        info = w.chat.mail_server
        limits = (info.get("plan") or {}).get("limits") or {}
        self.server_box = _Card(d.get("box"), self.recipients, (info.get("today") or {}).get(self.sender.get("address", "").lower()))
        caps = d.get("rotation") if isinstance(d.get("rotation"), dict) else {}
        rows = [(a, _int(caps[a["address"]], 0, 100000, 50)) for a in senders if a["address"] in caps]
        self.several = len(senders) > 1
        self.rotation = _Rotation(rows, d.get("mode"), int(limits.get("addresses") or 0))
        found = [{"subject": str(v.get("subject") or "").strip(), "body": str(v.get("body") or "").strip()} for v in (d.get("versions") or [])[:V.MAX_COUNT]]
        self.versions = _Versions([v for v in found if v["subject"] and v["body"]], int(limits.get("versions") or 0))
        self.followup_limit = limits.get("followups")

    def policy(self) -> dict:
        return dict(self._policy)

    def from_server(self) -> bool:
        return self._server

    def save_to_sent(self) -> bool:
        return self._copy

    def start_at(self) -> float:
        return self._start if self._start > time.time() else 0.0

    def _sent_today(self) -> int:
        return sent_log.sent_today(self.cfg, self.sender.get("address", ""))

    def plan(self) -> tuple:
        return email_config.plan_send(self._policy, len(self.recipients), self._sent_today())

    def missing(self) -> list:
        """(box on the page, short word, what to say under the box)."""
        return [(box, word, say) for box, word, say, ok in (
            ("to", "an address in To", self.left_out() or "Type an address or add a list.", self.recipients), ("subject", "a subject", "Write a subject.", self.subject),
            ("body", "the message", "Write the message.", self.body)) if not ok]

    def server_problem(self) -> tuple[str, str]:
        """(box on the page, why it cannot be handed over), or two empty words."""
        n, limit, card = len(self.server_box.followups()), self.followup_limit, self.server_box.values()
        empty = next((i for i, f in enumerate(card["followups"]) if not f["body"]), 0)
        where = "days" if not card["days"] else "hours" if card["start_hour"] >= card["end_hour"] else f"follow{empty}"
        for box, why in ((where, self.server_box.problem()), ("rotation", self.rotation.problem() if self.several else ""),
                         ("rotation", "Tick at least one address to send from." if self.several and not self.rotation.chosen() else ""),
                         ("versions", self.versions.problem()),
                         ("followups", f"Your plan allows {limit} follow-up(s). Remove {n - int(limit)}." if limit is not None and n > int(limit) else "")):
            if why:
                return box, why
        return "", ""

    def wrong(self) -> list:
        """[[box, words]]: everything that stops Send, for the page to show under each box."""
        found = [[box, say] for box, _word, say in self.missing()]
        if self._server:
            box, why = self.server_problem()
            return found + ([[box, why]] if why else [])
        return found + ([["per_day", "Today's limit for this address is used up. Raise it, or send tomorrow."]] if self.recipients and self.plan()[0] == 0 else [])

    def unread(self) -> str:
        """What was typed in To and is no address, so it would be left out without a word."""
        bad = [t.strip() for t in re.split(r"[,;\n]+", self.typed) if t.strip() and not _EMAIL.search(t)]
        return f"{', '.join(bad[:3])}{' …' if len(bad) > 3 else ''}: not a complete email address, so it is left out." if bad else ""

    def warnings(self) -> list:
        """Things the owner may want to change before a send that cannot be undone."""
        texts = [self.subject, self.body] + [f[k] for f in (self.server_box.followups() if self._server else []) for k in ("subject", "body")]
        nameless = sum(1 for r in self.recipients if not r["name"]) if any("{name}" in t for t in texts) else 0
        odd = sorted({m for t in texts for m in re.findall(r"\{[^{}\n]{1,30}\}", t)} - {"{name}"})
        return [x for x in (self.left_out(), self.unread() and "In To, " + self.unread(),
                            nameless and (f'{nameless} {"person has" if nameless == 1 else "people have"} no name in your list, so {{name}} becomes "there".'),
                            odd and f"{', '.join(odd)} is not filled in. It goes out exactly like that.") if x]

    def left_out(self) -> str:
        """The people marked do not contact in Leads: no mail goes to them from here."""
        n = len(self.never)
        return f"{', '.join(self.never[:3])}{' …' if n > 3 else ''}: left out, marked do not contact or removed in Leads." if n else ""

    def who(self) -> str:
        return " ".join(x for x in (self._going(), self.left_out()) if x)

    def _going(self) -> str:
        n = len(self.recipients)
        if n == 0:
            return ""
        if n == 1:
            r = self.recipients[0]
            return "Going to %s." % (f"{r['name']} <{r['email']}>" if r["name"] else r["email"])
        if self.list_name:
            return f"Going to {n} people — {len(self.list)} from {self.list_name}{', the rest typed above' if n > len(self.list) else ''}."
        return f"Going to {n} people."

    def button(self) -> tuple[str, bool, str]:
        """(words on Send, can it be pressed, why not)."""
        n, missing = len(self.recipients), self.missing()
        if missing:
            return "Send", False, "Still needed: " + ", ".join(word for _box, word, _say in missing)
        if not self.sender:
            return "Send", False, "Set up a sending account first."
        one = self.recipients[0]["email"]
        if self._server:
            why = self.server_problem()[1]
            return (f"Send to {one} from the server" if n == 1 else f"Send to {n} people from the server"), not why, why
        allowed, _why = self.plan()
        later = " later" if self.start_at() else ""
        if allowed == 0:
            return "Daily limit reached", False, "Today's limit for this address is used up. Raise it in Pace and limits, or send tomorrow."
        if n == 1:
            return f"Send to {one}{later}", True, ""
        return (f"Send to {allowed} of {n} people{later}" if allowed < n else f"Send to {n} people{later}"), True, ""


# ── the first screen ─────────────────────────────────────────────────────
def _job(w: Web) -> dict | None:
    j = w.chat.job
    if not j.get("total") or j.get("hidden"):
        return None
    left = max(0, int(j.get("start_at", 0) - time.time())) if j["running"] and not j["sent"] and not j["failed"] else 0
    return {**{k: j.get(k) for k in ("running", "sent", "failed", "total", "stop", "note", "subject", "last", "error", "id")},
            "wait": left, "left": len(j.get("left") or []), "bad": (j.get("bad") or [])[:50]}


def _row(i: int, e: dict) -> dict:
    failed, sent = e.get("failed"), e.get("sent")
    return {"id": i, "date": e.get("date", ""), "time": e.get("time", ""), "to": sent_log.describe_to(e), "subject": e.get("subject", ""),
            "result": sent_log.describe_result(e), "tone": "bad" if failed and not sent else "warn" if failed or e.get("stopped") else "good"}


def _entries(w: Web) -> list:
    """(its place in the log, the entry), newest first. The place never moves when a new mail goes out."""
    found = sent_log.load(w.cfg)
    return [(len(found) - 1 - i, e) for i, e in enumerate(found)]


def _reminder_words(cfg: dict) -> str:
    data = R.load(cfg)
    people = data["people"]
    if not people:
        return "No one is listed yet."

    def count(*states):
        return sum(1 for p in people if p.get("state") in states)
    words = [f"{'On' if data['on'] else 'Off'}. {len(people)} listed, {count(R.SENT)} mailed."]
    if count(R.FAILED, R.CHECK):
        words.append(f"{count(R.FAILED, R.CHECK)} need a look.")
    if count(R.SERVER):
        words.append(f"{count(R.SERVER)} waiting on the server.")
    if data.get("cancel"):
        words.append(f"{len(data['cancel'])} still to be cancelled there.")
    if data["on"] and data.get("last_check"):
        words.append(f"Last check {data['last_check']}.")
    return " ".join(words)


def _uses_server(cfg: dict) -> bool:
    return email_config.send_from_server(cfg) or os.path.exists(os.path.join(sent_log.folder(cfg), server_send.SYNCED_FILE))


def state(w: Web, data: dict) -> dict:
    senders = email_config.active_senders(w.cfg)
    entries = _entries(w)
    try:
        reminder_words = _reminder_words(w.cfg)
    except R.StoreError:
        reminder_words = "The reminder list could not be read. Nothing is sent."
    out = w.chat.out
    return {"senders": [{"address": a["address"], "host": a.get("host", "")} for a in senders],
            "sent": [_row(i, e) for i, e in entries[:5]], "sent_total": len(entries), "sent_today": send_ledger.sent_today(w.cfg),
            "reminders": reminder_words, "job": _job(w), "uses_server": _uses_server(w.cfg),
            "draft": _draft_line(w.cfg),
            "chat": {"people": len(out["recipients"]), "subject": out["subject"], "about": out["about"]}
            if out["recipients"] or out["body"] else None}


def server(w: Web, data: dict) -> dict:
    """The sends on Prism's server; a finished one is written into the sent log on the way."""
    if not _uses_server(w.cfg):
        return {"blasts": []}
    found = server_send.sync(w.cfg)
    if found.get("busy"):
        return {"busy": True}
    return {"blasts": [{"id": b.get("id"), "subject": b.get("subject", ""), "line": server_line(b), "state": b.get("state", ""), "waiting": b.get("waiting", 0),
                        "words": STATE_WORDS.get(b.get("state", ""), b.get("state", "")), "total": b.get("total", 0), "sent": b.get("sent", 0),
                        "why": b.get("paused_reason", "") if b.get("state") == "paused" else ""} for b in found["blasts"][:SHOW_SERVER]],
            "logged": found["logged"]}


def control(w: Web, data: dict) -> dict:
    fn = {"pause": server_send.pause, "resume": server_send.resume, "stop": server_send.stop}.get(data.get("do"))
    if fn is None:
        raise Problem("Unknown request.")
    fn(str(data.get("id") or ""))
    return {}


def sent(w: Web, data: dict) -> dict:
    q = str(data.get("q") or "").strip().lower()
    found = [(i, e) for i, e in _entries(w) if not q or q in " ".join(
        [e.get("subject", ""), e.get("list_name", ""), e.get("from", "")] + [f"{r.get('name', '')} {r.get('email', '')}" for r in e.get("to") or []]).lower()]
    n = _int(data.get("n"), 1, send_ledger.KEEP, SHOW_SENT)
    return {"rows": [_row(i, e) for i, e in found[:n]], "total": len(found)}


def sent_one(w: Web, data: dict) -> dict:
    e = next((e for i, e in _entries(w) if i == data.get("id")), None)
    if e is None:
        raise Problem("That mail is no longer in the record.")
    return {**e, "result": sent_log.describe_result(e), "log_path": sent_log.path(w.cfg)}


def sent_export(w: Web, data: dict) -> dict:
    out = io.StringIO()
    write = csv.writer(out)
    write.writerow(["Date", "Time", "From", "Name", "Email", "Subject", "Result", "Why", "List", "Files"])

    def safe(v):                                            # a spreadsheet would run a cell that starts like a formula
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
    for _i, e in _entries(w):
        why, gone = {str(a).lower(): r for a, r in e.get("failed") or []}, {str(a).lower() for a in e.get("sent") or []}
        for r in e.get("to") or []:
            a = r.get("email", "").lower()
            result = "Sent" if a in gone else "Failed" if a in why else "Not sent"
            write.writerow([safe(str(v)) for v in (e.get("date", ""), e.get("time", ""), e.get("from", ""), r.get("name", ""), a, e.get("subject", ""),
                                                   result, why.get(a, ""), e.get("list_name", ""), ", ".join(e.get("attachments") or []))])
    return {"csv": out.getvalue()}


# ── the sending accounts ─────────────────────────────────────────────────
def accounts(w: Web, data: dict) -> dict:
    return {"accounts": [{"was": a.get("address", ""), "address": a.get("address", ""), "host": a.get("host", ""), "port": a.get("port", ""),
                          "active": email_config.is_active(a), "saved": bool(a.get("password"))} for a in email_config.sending_accounts_of(w.cfg)]}


def smtp(w: Web, data: dict) -> dict:
    known = CB.mailer.smtp_for(str(data.get("address") or "").strip())
    return {"host": known[0], "port": known[1]} if known else {}


def _account(typed: dict, saved: list) -> dict:
    """One account as typed, checked in the desktop's words. A blank password keeps the saved one of the entry it was opened from."""
    address = str(typed.get("address") or "").strip()
    if not _EMAIL.fullmatch(address):
        raise Problem(f"{address or 'That'} doesn't look like an email address.", "address")
    old = next((a for a in saved if a.get("address", "").lower() == str(typed.get("was") or "").lower()), {}) if typed.get("was") else {}
    known = CB.mailer.smtp_for(address)
    host = str(typed.get("host") or "").strip() or (known[0] if known else "")
    password = CB.mailer.clean_password(str(typed.get("password") or ""))
    if not password and old.get("password"):
        if address.lower().rsplit("@", 1)[1] != old["address"].lower().rsplit("@", 1)[1] or host.lower() != str(old.get("host") or "").lower():
            raise Problem(f"Type the password for {address} again, because its address or server changed.", "password")    # never handed to another server unseen
        password = old["password"]
    if not password:
        raise Problem(f"Enter the app password for {address}.", "password")
    if not host:
        raise Problem(f"Enter an SMTP host for {address} — couldn't auto-detect one.", "host")
    try:
        port = int(str(typed.get("port") or "").strip() or (known[1] if known else 587))
    except ValueError:
        raise Problem("Port must be a number.", "port") from None
    return {**old, "address": address, "password": password, "host": host, "port": port, "active": bool(typed.get("active", True))}


def account_test(w: Web, data: dict) -> dict:
    account = _account(data, email_config.sending_accounts_of(w.cfg))
    error = CB.mailer.verify({"email": {k: account[k] for k in ("address", "password", "host", "port")}})
    return {"ok": not error, "say": error or "Signed in — this account can send."}


def accounts_save(w: Web, data: dict) -> dict:
    typed = [(i, a) for i, a in enumerate(data.get("accounts") or []) if str(a.get("address") or "").strip() or a.get("password")]

    def change(cfg):
        found = []
        for i, a in typed:
            try:
                found.append(_account(a, email_config.sending_accounts_of(cfg)))
            except Problem as e:
                raise Problem(str(e), f"{i}:{e.field}") from None            # which card, which box
            if found[-1]["address"].lower() in [b["address"].lower() for b in found[:-1]]:
                raise Problem(f"{found[-1]['address'].lower()} is listed twice.", f"{i}:address")
        if found and not any(email_config.is_active(a) for a in found):
            raise Problem("At least one address has to be in use, or Prism has nothing left to send from.")
        return {**cfg, "email": email_config.account_block(cfg, found)}
    w.change(change)
    return accounts(w, {})


def domain(w: Web, data: dict) -> dict:
    wanted = [str(a) for a in data.get("addresses") or []] or [email_config.default_sender(w.cfg).get("address", "")]
    domains = {}
    for a in wanted:
        if "@" in a:
            domains.setdefault(a.rsplit("@", 1)[1].lower(), a)
    if not domains:
        raise Problem("Set up a sending account first.")
    return {"results": [domaincheck.check(a) for a in list(domains.values())[:10]]}


# ── files and lists ──────────────────────────────────────────────────────
def upload(w: Web, data: dict) -> dict:
    """A file from the browser. A CSV is a list and is only read here; anything else goes with every email."""
    name = re.sub(r"[^\w.\- ()]", "_", os.path.basename(str(data.get("name") or "").replace("\\", "/"))).strip(". ")[:120] or "file"
    folder = os.path.join(w.chat.uploads, "mail-" + secrets.token_hex(6))
    os.makedirs(folder)
    path, keep = os.path.join(folder, name), False
    try:
        with open(path, "wb") as f:
            f.write(data["raw"])
        if data.get("kind") == "people":                    # the reminder list
            return _import_people(w, path, name, bool(data.get("ok")))
        if data.get("kind") == "list" or name.lower().endswith(".csv"):
            people = CB.mailer.parse_recipients(path)
            if not people:
                raise Problem(f"{name} has no email addresses in it.")
            return {"list": people, "name": name}
        ident = secrets.token_hex(8)
        w.chat.mail_files[ident] = CB.files.attach(path)
        keep = True
        return {"file": {"id": ident, "name": name, "size": os.path.getsize(path)}}
    finally:
        if not keep:
            shutil.rmtree(folder, ignore_errors=True)


def from_leads(w: Web, data: dict) -> dict:
    """The people Leads found, for this mail. Without `who`: what there is to choose from."""
    if not licensing.has("leads"):
        raise Problem("Leads is not in your plan.")
    w.chat.refresh_people()
    book, who = w.chat.book, data.get("who")
    if who is None:
        _at, last = book.newest_search()
        sets = [["all", "All my leads", book.leads()], ["new", "Leads I never wrote to", [r["id"] for r in book.rows(book.leads()) if not r["wrote"]]]]
        sets += [["search", "My last search", book.leads(ref=last)]] if last else []
        sets += [["list:" + g, "List: " + g, book.group(g)] for g in book.groups()]
        return {"sets": [{"who": key, "name": name, "people": sum(1 for r in book.rows(ids) if r["email"])} for key, name, ids in sets]}
    who = str(who)
    ids = book.group(who[5:]) if who.startswith("list:") else book.leads(ref=book.newest_search()[1]) if who == "search" else book.leads()
    people = [{"email": r["email"], "name": r["name"]} for r in book.rows(ids) if r["email"] and not (who == "new" and r["wrote"])]
    if not people:
        raise Problem("None of them has an e-mail address yet. Find their e-mails in Leads first.")
    return {"list": people, "name": "Leads"}


def list_check(w: Web, data: dict) -> dict:
    """The free check. `kept` is what stays if the bad ones are removed; the first of two duplicates stays."""
    c = Compose(w, data)
    typed = [t.strip() for t in re.split(r"[,;\s]+", c.typed) if t.strip()]
    rows = listcheck.check([p["email"] for p in c.list] + typed)
    if not rows:
        raise Problem("Add a list or type addresses first.")
    split = len(c.list)
    return {"words": list_report_words(listcheck.summary(rows), len(rows)), "bad": [{"email": r["email"], "why": r["words"]} for r in rows if r["remove"]],
            "kept": {"list": [p for p, r in zip(c.list, rows[:split]) if not r["remove"]],
                     "to": ", ".join(t for t, r in zip(typed, rows[split:]) if not r["remove"])}}


def from_chat(w: Web, data: dict) -> dict:
    """Carry on here with the list and mail started in Prism Today."""
    out, files = w.chat.out, []
    for path in out["files"]:
        if os.path.exists(path):
            ident = secrets.token_hex(8)
            w.chat.mail_files[ident] = CB.files.attach(path)
            files.append({"id": ident, "name": os.path.basename(path), "size": os.path.getsize(path)})
    return {"list": out["recipients"], "list_name": "From Prism Today" if out["recipients"] else "", "subject": out["subject"], "body": out["body"],
            "goal": out["about"], "files": files, "versions": [{"subject": s, "body": b, "ok": True, "missing": [], "added": []} for s, b in out["versions"]]}


# ── composing ────────────────────────────────────────────────────────────
def compose(w: Web, data: dict) -> dict:
    """What the page starts from: the saved pace, and the card's settings from last time."""
    saved = {**SB.DEFAULTS, "copy_to_sent": email_config.save_to_sent(w.cfg), "followups": [], **email_config.server_settings(w.cfg)}
    return {"senders": [a["address"] for a in email_config.active_senders(w.cfg)], "policy": email_config.send_policy(w.cfg),
            "copy": email_config.save_to_sent(w.cfg), "server": email_config.send_from_server(w.cfg) or server_mail.on(), "only_server": server_mail.on(), "box": saved,
            "pace_open": email_config.send_policy(w.cfg) != email_config.send_policy({}) or not email_config.save_to_sent(w.cfg),
            "zones": SB.ZONES, "days": SB.DAY_NAMES, "presets": SB.PRESETS, "max_followups": SB.MAX_FOLLOWUPS, "safe_a_day": SB.SAFE_A_DAY,
            "can_write": w.chat.has_ai()}


def server_info(w: Web, data: dict) -> dict:
    """This key's outreach plan and what each address already sent today on the server. No answer = no limits shown; the server keeps them anyway."""
    info = {}
    try:
        info["plan"] = server_send.plan()
        info["today"] = {(m.get("address") or "").lower(): int(m.get("sent_today") or 0) for m in server_send.mailboxes()}
    except Exception as e:                                  # noqa: BLE001
        info["error"] = str(e)
    w.chat.mail_server = info
    return info


def look(w: Web, data: dict) -> dict:
    """Everything the page says about itself: who it goes to, the pace in words, when it is done, and what Send may do."""
    c = Compose(w, data)
    label, ready, why = c.button()
    split, warn = c.rotation.words(len(c.recipients))
    n, limit = c.versions.count(), c.versions._limit
    said = f"Each person gets one of {n} versions (yours and {n - 1} more)." if n > 1 else ""
    today = c.server_box._server_today
    return {"wrong": c.wrong(), "unread": c.unread(), "people": len(c.recipients), "who": c.who(), "button": label, "ready": ready, "why": why, "summary": c.pace_summary(), "pace": c.pace_words(),
            "sent_today": c._sent_today(), "rotation": split, "rotation_warn": warn, "versions": " ".join(x for x in (said, f"Your plan allows {limit}." if limit else "") if x),
            "server_today": "" if today is None else f"{today} sent from it today on the server; they count toward today's limit."}


def _ask_ai(w: Web, prompt: str, files: list, timeout: int = 180) -> str:
    w.writer()
    block = CB.files.context_block(files) if files else ""
    return w.chat.ai("writer", block + prompt, timeout=timeout)


def write(w: Web, data: dict) -> dict:
    goal = str(data.get("goal") or "").strip()
    if not goal:
        raise Problem("Say what the email should say here first.", "goal")
    text = _ask_ai(w, CB.mailer.draft_question(goal[:2000]), w.files(data.get("files")))
    draft = None if CB.mailer.is_prompt_echo(text) else CB.mailer.parse_draft(text)
    if not draft:
        raise Problem("Could not read a finished draft back. Try again, or type the message yourself.")
    return {"subject": draft[0], "body": draft[1]}


def make_versions(w: Web, data: dict) -> dict:
    subject, body = str(data.get("subject") or "").strip(), str(data.get("body") or "").strip()
    if not subject or not body:
        raise Problem("Write this first; the versions are made from it.", "body" if subject else "subject")
    text = _ask_ai(w, V.question(subject, body, V.DEFAULT_COUNT), [])
    found = [] if CB.mailer.is_prompt_echo(text) else V.usable(subject, body, V.parse(text))
    if not found:
        raise Problem("Could not read the versions back. Try again, or send with your own wording.")
    return {"found": found, "say": f"{len(found)} versions ready; {sum(1 for f in found if f['ok'])} kept every fact. Untick any you don't like."}


def find_address(w: Web, data: dict) -> dict:
    who = str(data.get("who") or "").strip()
    if not who:
        raise Problem('Say who they are, for example "purchase manager at Acme Forgings, Rajkot".', "goal")
    w.writer()
    text = w.chat.ai("search", "Your ONLY task is: find the official, public contact email address for the recipient described here: "
                     f"{who[:500]}. Search the web. Reply with the 1-3 best addresses, one per line, each followed by a dash and what it is for (e.g. "
                     "partnerships, support, general). Prefer official domains over aggregator sites. If none can be found, reply exactly NONE.", timeout=180)
    found = []
    for line in text.splitlines():
        for address in _EMAIL.findall(line):
            if not address.lower().endswith("example.com") and address.lower() not in [f["email"] for f in found]:
                found.append({"email": address.lower(), "what": line.split(address, 1)[1].strip(" *-–—:.")[:120]})
    if not found:
        raise Problem("No address found — type one in To instead.")
    return {"found": found[:5]}


def preview(w: Web, data: dict) -> dict:
    """The first email and every follow-up exactly as one person will get them."""
    c = Compose(w, data)
    if not c.recipients:
        raise Problem("Add people first.", "to")
    person = c.recipients[_int(data.get("person"), 0, len(c.recipients) - 1)]
    name = person["name"] or "there"

    def fill(text):
        return text.replace("{name}", name)
    mails = [{"title": "First email", "subject": fill(c.subject), "body": fill(c.body)}]
    if c.from_server():
        mails += [{"title": f"Version {i + 2}", "subject": fill(v["subject"]), "body": fill(v["body"])} for i, v in enumerate(c.versions.found)]
        day = 0
        for i, f in enumerate(c.server_box.followups()):
            day += f["after_days"]
            mails.append({"title": f"Follow-up {i + 1} — {day} days after the first, if no reply", "subject": fill(f["subject"] or "Re: " + c.subject), "body": fill(f["body"])})
    return {"to": person["email"], "name": person["name"], "from": c.sender.get("address", ""), "files": [f["name"] for f in w.files(c.file_ids)], "mails": mails}


def test(w: Web, data: dict) -> dict:
    """One mail to the owner now, as the first person will get it."""
    c = Compose(w, data)
    if not c.sender:
        raise Problem("Set up a sending account first.")
    if not c.subject or not c.body:
        raise Problem("Write this before a test.", "body" if c.subject else "subject")
    to, name, files = c.sender["address"], c.recipients[0]["name"] if c.recipients else "", w.files(c.file_ids)
    if c.from_server():
        to = server_send.send_test(c.sender, to, c.subject, c.body, files, name).get("sent_to", to)
    else:
        try:
            _sent, failed = CB.mailer.send_bulk(email_config.cfg_for_sender(w.cfg, c.sender), [{"email": to, "name": name}], c.subject, c.body, files)
        except Exception as e:                              # noqa: BLE001
            raise Problem(CB.mailer.explain_error(str(e), to, c.sender.get("port", ""))) from None
        if failed:
            raise Problem(f"The test did not go: {failed[0][1]}")
    return {"say": f"Test sent to {to}. Check that inbox."}


# ── the mail being written, kept so a closed page loses nothing ──────────
def _keep_draft(w: Web, d: dict | None) -> None:
    path = os.path.join(sent_log.folder(w.cfg), DRAFT)
    try:
        with w.lock:
            if d is None:
                if os.path.exists(path):
                    os.remove(path)
                return
            os.makedirs(sent_log.folder(w.cfg), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
    except OSError:
        LOG.exception("the unfinished mail could not be kept")
        if d is None:
            return                                          # a send that has started must not look like one that failed
        raise Problem("This computer could not keep it.") from None


def _read_draft(cfg: dict) -> dict:
    try:
        with open(os.path.join(sent_log.folder(cfg), DRAFT), encoding="utf-8") as f:
            found = json.load(f)
        return found if isinstance(found, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        LOG.exception("the unfinished mail could not be read")
        return {}


def _draft_line(cfg: dict) -> dict | None:
    d = _read_draft(cfg)
    return {"subject": str(d.get("subject") or ""), "people": len(d.get("list") or []), "saved_at": d.get("saved_at", 0)} if d else None


def draft(w: Web, data: dict) -> dict:
    """Keep the unfinished mail ({"draft": {...}}), forget it ({"draft": null}), or read it back."""
    if "draft" in data:
        d = data["draft"]
        if not isinstance(d, dict):
            _keep_draft(w, None)
            return {}
        files = [f for f in d.get("files") or [] if isinstance(f, dict) and f.get("id") in w.chat.mail_files]
        _keep_draft(w, {**{k: d[k] for k in DRAFT_KEYS if k in d}, "files": files, "saved_at": time.time(),
                        "paths": {f["id"]: w.chat.mail_files[f["id"]]["path"] for f in files}})       # our own paths, never the page's
        return {}
    d, lost = _read_draft(w.cfg), []
    paths, kept = d.pop("paths", {}), []
    for f in d.get("files") or []:
        path = paths.get(f["id"], "")
        if not os.path.exists(path):
            lost.append(f["name"])
            continue
        if f["id"] not in w.chat.mail_files:                # Prism was restarted meanwhile
            w.chat.mail_files[f["id"]] = CB.files.attach(path)
        kept.append(f)
    return {"draft": {**d, "files": kept} if d else None, "lost": lost}


# ── sending ──────────────────────────────────────────────────────────────
def ask(w: Web, data: dict) -> dict:
    """Freeze this send and say it in words. Only "send" with the id given back can start it, once."""
    w.chat.refresh_people()                                 # someone marked "do not contact" a minute ago counts
    c = Compose(w, data)
    _label, ready, why = c.button()
    if not ready:
        raise Problem(why, (c.wrong() or [[""]])[0][0])
    if w.chat.job["running"] and not c.from_server():
        raise Problem("A send is already running. Wait for it, or stop it on the first screen.")
    files, sender = w.files(c.file_ids), c.sender["address"]
    shown = ", ".join(r["email"] for r in c.recipients[:5]) + (", …" if len(c.recipients) > 5 else "")
    names, lines = ", ".join(f["name"] for f in files) or "none", []
    if c.from_server():
        chosen = c.rotation.chosen() if c.several else []
        title = "Hand this to Prism's server?"
        lines = [["To", f"{shown} ({len(c.recipients)} people)"], ["Subject", c.subject], ["Files", names],
                 ["From", ", ".join(f"{a['address']} ({cap or 'no limit'} a day)" for a, cap in chosen) if len(chosen) > 1 else (chosen[0][0]["address"] if chosen else sender)],
                 ["How", c.server_box.summary()], ["When", c.server_box.estimate_words()]]
        if c.versions.count() > 1:
            lines.append(["Versions", f"Each person gets one of {c.versions.count()} versions of the message."])
        if c.server_box.followups():
            lines.append(["Follow-ups", f"{len(c.server_box.followups())} in the same thread to anyone who has not replied."])
        note = ("Each person gets their own copy, sent from your account even when Prism is closed. You can pause or stop it on the first screen. "
                "Your account's password is kept on Prism's server, encrypted.")
    else:
        allowed, _reasons = c.plan()
        people = c.recipients[:allowed]
        title = f"Send this email to {people[0]['email']}?" if len(people) == 1 else f"Send to {len(people)} people?"
        lines = [["To", ", ".join(r["email"] for r in people[:5]) + (", …" if len(people) > 5 else "")], ["Subject", c.subject], ["Files", names], ["From", sender],
                 ["Pace", c.pace_words()]]
        if allowed < len(c.recipients):
            lines.append(["Later", f"{len(c.recipients) - allowed} more stay in the list for next time."])
        note = "Each person gets their own copy. This cannot be undone. It keeps going if you close this page."
    ident = secrets.token_hex(8)
    w.chat.mail_asks = {ident: c}                           # only the last question asked can be answered
    return {"id": ident, "title": title, "lines": lines, "note": note, "warn": c.warnings()}


def _remember(w: Web, c: Compose) -> None:
    if c.once:
        return
    def change(cfg):
        cfg = email_config.with_send_policy(cfg, c.policy())
        cfg = email_config.with_save_to_sent(cfg, c.server_box.values()["copy_to_sent"] if c.from_server() else c.save_to_sent())
        cfg = email_config.with_send_from_server(cfg, c.from_server())
        return email_config.with_server_settings(cfg, c.server_box.remembered()) if c.from_server() else cfg
    w.change(change)


def send(w: Web, data: dict) -> dict:
    c = w.chat.mail_asks.pop(str(data.get("id") or ""), None)
    if c is None:
        raise Problem("That question is out of date. Press Send again.")
    files = w.files(c.file_ids)
    if c.from_server():
        return _hand_over(w, c, files)
    _remember(w, c)
    with w.lock:
        if w.chat.job["running"]:
            raise Problem("A send is already running. Wait for it, or stop it on the first screen.")
        allowed, _reasons = email_config.plan_send(c.policy(), len(c.recipients), c._sent_today())      # counted again now
        if allowed <= 0:
            raise Problem("Today's limit for this address is used up. Raise it in Pace and limits, or send tomorrow.")
        w.chat.job = job = {"running": True, "sent": 0, "failed": 0, "total": min(allowed, len(c.recipients)), "stop": False, "note": "", "id": secrets.token_hex(4),
                            "subject": c.subject, "start_at": c.start_at(), "bad": [], "last": "", "error": "", "left": [],
                            "letter": {"subject": c.subject, "body": c.body, "goal": c.goal, "from": c.sender["address"], "list_name": c.list_name, "files": c.file_ids}}
    threading.Thread(target=_run, args=(w, c, files, job), daemon=True, name="mail-send").start()
    _keep_draft(w, None)                                    # the page may be closed now: what was sent must not come back as unfinished
    return {"started": True}


def _journal(cfg: dict, entry: dict | None) -> None:
    path = os.path.join(sent_log.folder(cfg), JOURNAL)
    if entry is None:
        if os.path.exists(path):
            os.remove(path)
        return
    os.makedirs(sent_log.folder(cfg), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def recover(cfg: dict) -> None:
    """At the start: a send the last run did not finish is written down as stopped, so nobody on it is mailed twice by mistake."""
    try:
        with open(os.path.join(sent_log.folder(cfg), JOURNAL), encoding="utf-8") as f:
            entry = json.load(f)
        if entry.get("sent") or entry.get("failed"):
            sent_log.record(cfg, **{**entry, "stopped": True})
    except FileNotFoundError:
        return
    except (OSError, ValueError, TypeError):
        LOG.exception("the unfinished send could not be read")
    _journal(cfg, None)


def _run(w: Web, c: Compose, files: list, job: dict) -> None:
    people, address = c.recipients[:job["total"]], c.sender["address"]
    cfg, ok, bad = w.cfg, [], job["bad"]
    entry = {"to": people, "subject": c.subject, "body": c.body, "attachments": [f["name"] for f in files], "list_name": c.list_name, "sender": address}

    def progress(_i, _n, email, good, error):
        (ok.append(email) if good else bad.append([email, str(error)]))
        job.update(sent=len(ok), failed=len(bad), last=email)
        if not good:
            job["note"] = str(error)
        try:
            _journal(cfg, {**entry, "sent": ok, "failed": bad})
        except OSError:
            LOG.exception("the send's progress could not be written")
    policy = c.policy()
    try:
        done, failed = CB.mailer.send_bulk(
            email_config.cfg_for_sender(email_config.with_save_to_sent(cfg, c.save_to_sent()), c.sender), list(people), c.subject, c.body, files,
            delay=policy["gap_seconds"], jitter=policy["jitter_seconds"], start_at=c.start_at(), on_progress=progress, should_stop=lambda: job["stop"])
        ok[:], bad[:] = list(done), [[e, str(why)] for e, why in failed]
        job.update(sent=len(ok), failed=len(bad))
    except Exception as e:                                  # noqa: BLE001 — the sign-in failed: nothing went out
        job["error"] = job["note"] = CB.mailer.explain_error(str(e), address, c.sender.get("port", ""))
    try:
        if ok or bad:
            sent_log.record(cfg, **entry, sent=ok, failed=bad, stopped=job["stop"])
        _journal(cfg, None)
    except OSError as e:
        job["note"] = f"Sent, but could not write it down in {sent_log.path(cfg)}: {e}"
    try:
        if ok or bad:
            CB.config.save_run({"query": f"/email {c.goal or c.subject}", "routing": {}, "responses": {}, "links": {}, "attachments": entry["attachments"],
                                "email": {"subject": c.subject, "sent": ok, "failed": bad, "recipients": len(people)}})
    except Exception:                                       # noqa: BLE001
        LOG.exception("the send could not be saved to History")
    gone = {e.lower() for e in ok} | {e.lower() for e, _why in bad}
    job["left"] = [r for r in c.recipients if r["email"] not in gone]
    job["running"] = False
    _offer_list(w, [r for r in people if r["email"] in {e.lower() for e in ok}], f"Sent to {len(ok)} people.")


def _offer_list(w: Web, people: list, why: str) -> None:
    offer = w.chat.offer_list(people, why) if len(people) > 1 else {}
    if offer:
        w.chat.notes.append(offer)                          # Prism Today asks whether their replies count as enquiries


def _hand_over(w: Web, c: Compose, files: list) -> dict:
    settings = c.server_box.values()
    chosen = c.rotation.chosen() if c.several else []
    wordings = [{"subject": c.subject, "body": c.body}] + c.versions.found
    if len(chosen) > 1 or len(wordings) > 1:
        out = server_send.hand_over_many(chosen or [(c.sender, settings["daily_cap"])], c.recipients, c.subject, c.body, files, settings,
                                         versions=wordings, mode=c.rotation._mode, list_name=c.list_name)
        total = sum(int(b.get("total") or 0) for b in out["blasts"])
    else:
        sender = c.sender
        if chosen:                                          # one address ticked: it sends, at its own number
            sender, settings["daily_cap"] = chosen[0]
        out = server_send.hand_over(sender, c.recipients, c.subject, c.body, files, settings, list_name=c.list_name)
        total = int((out.get("blast") or {}).get("total") or 0)
    _remember(w, c)
    server_send._mark_synced(w.cfg, server_send.synced(w.cfg))          # from now on the first screen always asks the server, so this send can be stopped
    say, failed, skipped = [f"Handed to the server: {total} to send. It keeps going with Prism closed."], out.get("failed") or [], out.get("skipped") or []
    if len(out.get("blasts") or []) > 1:
        say.append(f"Shared between {len(out['blasts'])} addresses.")
    if out.get("versions_ignored"):
        say.append("Prism's server is not updated for versions yet, so everyone gets your own wording.")
    if skipped:
        say.append(f"{len(skipped)} left out: " + "; ".join(f"{s.get('email')} ({s.get('reason')})" for s in skipped[:3]) + ".")
    if failed:
        say.append(f"Not handed over from {', '.join(f['address'] for f in failed)}: {failed[0]['message']}." + (" The other addresses are sending." if total else ""))
    if total:
        _keep_draft(w, None)
        left_out = {str(s.get("email")).lower() for s in skipped}
        w.chat.book.mailed([r for r in c.recipients if r["email"].lower() not in left_out], c.subject)
        _offer_list(w, [r for r in c.recipients if r["email"] not in left_out], f"Handed over {total} mails.")
    return {"started": bool(total), "say": " ".join(say), "warn": bool(failed or skipped or out.get("versions_ignored"))}


def job(w: Web, data: dict) -> dict:
    j = w.chat.job
    if data.get("do") == "stop":
        j["stop"] = True
    elif data.get("do") == "hide" and not j["running"]:
        j["hidden"] = True
    elif data.get("do") == "rest" and not j["running"]:     # the people who are still to be mailed, back on the page
        letter = j.get("letter") or {}
        files = [{"id": i, "name": w.chat.mail_files[i]["name"], "size": w.chat.mail_files[i]["size"]} for i in letter.get("files") or [] if i in w.chat.mail_files]
        j["hidden"] = True
        return {"letter": {**letter, "files": files, "list": j.get("left") or []}}
    return {"job": _job(w)}


# ── deadline reminders ───────────────────────────────────────────────────
class _Late(Exception):
    pass


def _due_ids(data: dict) -> set:
    return {p["id"] for p in R.due(data, dt.date.today(), time.time())}


def _change(w: Web, change, ok: bool) -> dict:
    """Change the list. While reminders are on, someone who becomes late because of the change is not mailed unless the owner says so:
    without their yes nothing is saved."""
    late = []

    def guarded(data):
        before = _due_ids(data)
        change(data)
        late[:] = (_due_ids(data) - before) if data["on"] else []
        if late and not ok:
            raise _Late
    try:
        data = R.update(w.cfg, guarded)
    except _Late:
        return {"late": len(late)}
    if data.get("cancel"):
        _kick(w.chat, cancel_only=True)
    elif late:
        _kick(w.chat)
    return reminders(w, {})


def reminders(w: Web, data: dict) -> dict:
    d, today = R.load(w.cfg), dt.date.today()
    senders = [a["address"] for a in email_config.active_senders(w.cfg)]
    error = d.get("last_error") or ""
    status = "Last check: " + ("The sending account is not set up." if error == "no_account" else error) if error else ""
    if not d["on"] and d.get("cancel"):
        status = f"{len(d['cancel'])} on the server are not cancelled yet and will still go. Keep Prism running and online."
    return {**{k: d[k] for k in ("on", "about", "details", "subject", "body", "where", "last_check")}, "sender": d["sender"] or (senders[0] if senders else ""),
            "senders": senders, "abouts": [[k, RD.about_label(k)] for k in R.ABOUT], "status": status, "checking": _checking.locked(),
            "people": [{"id": p["id"], "name": p.get("name", ""), "email": p.get("email", ""), "deadline": R.show_date(p["deadline"]) if p.get("deadline") else p.get("deadline_text", ""),
                        "done": bool(p.get("done")), "busy": p.get("state") in R.BUSY, "retry": p.get("state") in (R.FAILED, R.CHECK),
                        "tone": "good" if p.get("state") == R.SENT else "bad" if p.get("state") in (R.FAILED, R.CHECK) or not R.complete(p) else "",
                        "status": RD.status_words(p, d["on"], today, R.cancelling(d, p["id"]))} for p in d["people"]]}


def rem_save(w: Web, data: dict) -> dict:
    senders = [a["address"] for a in email_config.active_senders(w.cfg)]

    def change(d):
        if d["on"]:
            raise Problem("Switch reminders off to change the message.")
        d.update(about=data.get("about") if data.get("about") in R.ABOUT else R.ABOUT[0], where="server" if data.get("where") == "server" else "pc",
                 sender=data.get("sender") if data.get("sender") in senders else (senders[0] if senders else ""),
                 **{k: str(data.get(k) or "").strip() for k in ("details", "subject", "body")})
    R.update(w.cfg, change)
    return {}


def rem_write(w: Web, data: dict) -> dict:
    details = str(data.get("details") or "").strip()
    if not details:
        raise Problem("Say what the mail is and why it is sent first.", "details")
    parsed = CB.mailer.parse_draft(_ask_ai(w, R.ai_prompt(data.get("about") or R.ABOUT[0], details[:2000]), []).replace("TITLE:", "SUBJECT:", 1))
    if not parsed:
        raise Problem("The answer was not a finished email. Try again, or type it.")
    return {"subject": parsed[0], "body": parsed[1]}


def rem_add(w: Web, data: dict) -> dict:
    person = R.new_person(str(data.get("name") or ""), str(data.get("email") or ""), str(data.get("deadline") or ""))
    if not R.valid_email(person["email"]):
        raise Problem("That email address is not complete.", "add_email")
    if not person["deadline"]:
        raise Problem("Write the deadline as a date, for example 05/12/2026.", "add_deadline")

    def change(d):
        if not R.add_people(d, [person]):
            raise Problem("That address with that deadline is already listed.", "add_email")
    return _change(w, change, bool(data.get("ok")))


def _import_people(w: Web, path: str, name: str, ok: bool) -> dict:
    try:
        people, skipped = R.read_csv(path)
    except (OSError, ValueError, csv.Error) as e:
        raise Problem(f"Could not read {name}: {e}") from None
    if not people:
        raise Problem(f"{name} has no email addresses in it.")
    added = []
    out = _change(w, lambda d: added.append(R.add_people(d, people)), ok)
    if "late" in out:
        return out
    unread = sum(1 for p in people if not p["deadline"])
    return {**out, "say": f"{added[-1]} people added from {name}." + (f" {unread} need their date fixed in the table." if unread else "")
            + (f" {skipped} rows had no email address." if skipped else "")}


def rem_edit(w: Web, data: dict) -> dict:
    ident, field, value = str(data.get("id") or ""), data.get("field"), data.get("value")

    def change(d):
        if field == "done":
            R.set_done(d, ident, bool(value))
        elif not R.edit_person(d, ident, str(field), str(value or "")):
            raise Problem("That mail is on its way, so it cannot be changed now.")
    return _change(w, change, bool(data.get("ok")))


def rem_remove(w: Web, data: dict) -> dict:
    return _change(w, lambda d: R.remove(d, set(data.get("ids") or [])), True)


def rem_retry(w: Web, data: dict) -> dict:
    n = []
    out = _change(w, lambda d: n.append(R.try_again(d, set(data.get("ids") or []))), bool(data.get("ok")))
    if not n[-1]:
        raise Problem("Select a failed or unsure row first.")
    return {**out, "say": f"{n[-1]} put back in the queue."}


def rem_switch(w: Web, data: dict) -> dict:
    """Off at once. On: first the question, then the same call with ok."""
    if not data.get("on"):
        d = R.update(w.cfg, lambda d: d.update(on=False))
        held = R.on_server(d)
        if held:
            _kick(w.chat, cancel_only=True)
        return {**reminders(w, {}), "say": "Reminders are off. Cancelling the ones on the server: keep Prism running and online." if held
                else "Reminders are off. Nothing will be sent."}
    d = R.load(w.cfg)
    problems = R.message_problems(d["subject"], d["body"])
    if problems:
        in_subject = any(code == "no_subject" or (word and word in d["subject"]) for code, word in problems)
        raise Problem(RD.problem_words(problems), "subject" if in_subject else "body")
    if not any(R.complete(p) and not p.get("done") for p in d["people"]):
        raise Problem("Add at least one person with an email address and a deadline.", "people")
    if not email_config.can_send(w.cfg):
        raise Problem("Set up the sending account first, under Sending accounts.")
    if not data.get("ok"):
        now = len(_due_ids(d))
        if d["where"] == "server":
            how = (f"{now} are past their deadline and will be mailed as soon as the server may. The others are mailed the day after their deadline, between "
                   "09:00 and 18:00, even with Prism closed. The account's password is sent to Prism's server and kept there encrypted. To stop a mail (Done, "
                   "a new date, Remove), Prism must be running and online.")
        else:
            how = (f"{now} are past their deadline and will be mailed now. The others are mailed the day after their deadline, while Prism is running; this page "
                   "can be closed. Each mail goes without asking you again.")
        return {"ask": {"from": d["sender"] or email_config.default_sender(w.cfg).get("address", ""), "subject": d["subject"], "how": how}}
    R.update(w.cfg, lambda d: d.update(on=True, last_error=""))
    _kick(w.chat)
    return {**reminders(w, {}), "say": "Reminders are on."}


def rem_check(w: Web, data: dict) -> dict:
    if _checking.locked():
        return {"say": "Already sending."}
    _kick(w.chat)
    return {"say": "Checking and sending…"}


def _kick(chat, cancel_only: bool = False) -> None:
    threading.Thread(target=reminder_round, args=(chat, cancel_only), daemon=True, name="reminders").start()


def reminder_round(chat, cancel_only: bool = False) -> None:
    """One look at who is due, as the desktop's clock does it: one sender at a time across every Prism that shares this folder."""
    from PySide6.QtCore import QLockFile
    from addons.email.reminder_workers import run_once
    with _checking:
        try:
            cfg = chat.cfg()
            if not licensing.has(FEATURE) or not os.path.exists(R.path(cfg)):
                return
            data = R.load(cfg)
            if not (data["on"] or R.on_server(data)):
                return
            lock = QLockFile(R.path(cfg) + ".lock")
            lock.setStaleLockTime(0)
            if not lock.tryLock(0):
                return
            try:
                run_once(cfg, lambda: False, cancel_only)
                chat.job_ok("reminders")
            finally:
                lock.unlock()
        except Exception as e:                              # noqa: BLE001 — the next round tries again
            LOG.exception("deadline reminders failed")
            chat.job_failed("reminders", str(e) or type(e).__name__)


def watch(chat) -> None:
    """The desktop's clock: 20 seconds after the start, then every 15 minutes, whether or not a page is open."""
    recover(chat.cfg())
    time.sleep(20)
    while True:
        reminder_round(chat)
        time.sleep(15 * 60)


ROUTES = {"state": state, "server": server, "control": control, "sent": sent, "sent_one": sent_one, "sent_export": sent_export,
          "accounts": accounts, "smtp": smtp, "account_test": account_test, "accounts_save": accounts_save, "domain": domain,
          "upload": upload, "list_check": list_check, "from_chat": from_chat, "from_leads": from_leads, "draft": draft, "compose": compose, "server_info": server_info, "look": look,
          "write": write, "versions": make_versions, "find": find_address, "preview": preview, "test": test, "ask": ask, "send": send, "job": job,
          "reminders": reminders, "rem_save": rem_save, "rem_write": rem_write, "rem_add": rem_add, "rem_edit": rem_edit, "rem_remove": rem_remove,
          "rem_retry": rem_retry, "rem_switch": rem_switch, "rem_check": rem_check}
