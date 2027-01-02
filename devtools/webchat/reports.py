"""Approvals, the calendar and the report: three looks at what the add-ons already saved.

Nothing is kept here and no AI is used, so these can never disagree with the manual screens. A yes given from
Approvals goes through the same button as everywhere else.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import core_bridge as CB
import licensing
import send_ledger

LOG = logging.getLogger("prism.webchat")
DAYS_AHEAD = 45
INDIA = timezone(timedelta(hours=5, minutes=30))       # the hour the owner chose, wherever the server stands
_APPROVE = re.compile(r"^(?:show |open |see )?(?:me )?(?:my |the |all )?(?:approvals?|pending approvals?)$|^what (?:needs|is waiting for) my (?:approval|yes)$|^what should i approve$", re.I)
_CALENDAR = re.compile(r"^(?:show |open |see )?(?:me )?(?:my |the )?(?:calendar|agenda)$|^what(?: is|'s|s)? (?:coming up|planned)(?: (?:this|next) (?:week|month))?$", re.I)
_REPORT = re.compile(r"^(?:please )?(?:show |give |send |make |open )?(?:me )?(?:my |the |a )?(?:(week|month)ly report|report (?:for|of) (?:the )?(this|last) (week|month)|(this|last) (week|month)'?s? report)$"
                     r"|^how (?:did|are) we (?:do|doing) (this|last) (week|month)$", re.I)


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


def period(kind: str, last: bool, today: date) -> tuple:
    """(first day, last day) of this or last week (Monday first) or month."""
    if kind == "month":
        first = today.replace(day=1)
        return ((first - timedelta(days=1)).replace(day=1), first - timedelta(days=1)) if last else (first, today)
    first = today - timedelta(days=today.weekday())
    return (first - timedelta(days=7), first - timedelta(days=1)) if last else (first, today)


class Reports:
    """Mixed into Chat."""

    def report_words(self, said: str) -> dict | None:
        plain = said.strip(" ?.!").replace("’", "'")
        if _APPROVE.match(plain):
            return self.approvals()
        if _CALENDAR.match(plain):
            return self.calendar()
        got = _REPORT.match(plain)
        if got:
            regular, when1, kind1, when2, kind2, when3, kind3 = got.groups()
            return self.report((regular or kind1 or kind2 or kind3).lower(), (when1 or when2 or when3 or ("last" if regular else "this")).lower() == "last")
        return None

    # ── everything that waits for a yes ──────────────────────────────────
    def approvals(self) -> dict:
        lines, buttons = [], []
        for g in self.work(full=True)["groups"]:
            if g["problem"]:
                lines.append(f"{g['title']}: {g['problem']}")
            mine = [t for t in g["tasks"] if t["state"] in ("yes", "failed") or t.get("priced")]
            if mine:
                lines += [f"{g['title']}:"] + [f"• {t['text']}" + (f" ({t['detail']})" if t["detail"] else "") for t in mine]
                buttons += [dict(b, label=f"{b['label']}: {t['text']}"[:60]) for t in mine for b in t["buttons"]]
        leads = self._state().get("leads") or {}
        if licensing.has("leads") and self._number("leads_daily") and not leads.get("agreed"):
            lines += ["Leads:", "• The price of your daily search"]
            buttons.append(_b("See the price", "daily_leads"))
        may = [_b("What may go without asking", "autonomy")] if licensing.has("inbox") else []
        if not lines:
            return _say("Nothing waits for your yes.", _b("Today's work", "work_report"), *may)
        return _say("Waiting for your yes.\n" + "\n".join(lines), *buttons[:20], *may)

    # ── one calendar ─────────────────────────────────────────────────────
    def dated(self, first: date, last: date) -> tuple:
        """([(day, add-on, words)], [what could not be read]) from every add-on, in date order."""
        cfg, out, bad = self.cfg(), [], []

        def add(day, title, words):
            if day and first <= day <= last:
                out.append((day, title, words))

        def inquiries():
            register, days = CB.get_register(), int((cfg["inquiry"].get("terms") or {}).get("validity_days") or 0)
            for row in self.rows():
                sent = register.parse_date(row.get("Quotation date", ""))
                if days and sent and (row.get("Status") or "").strip() in (register.QUOTED, register.FOLLOWING_UP, register.NEGOTIATING):
                    add(sent + timedelta(days=days), "Email Inquiries", f"Quotation {row.get('Quotation no', '')} for {self._name(row)} ends")
            for q in self.desk.queued():
                add(q.due.date(), "Email Inquiries", f"Goes by itself: {q.summary}")

        def outreach():
            from addons.email import reminders as R
            data = R.load(cfg)
            for p in data["people"] if data["on"] else ():
                if not p.get("done") and p.get("state") in (R.WAITING, R.HANDING, R.SERVER) and R.complete(p):
                    add(date.fromisoformat(p["deadline"]) + timedelta(days=1), "Email Outreach", f"Reminder mail to {p.get('name') or p.get('email')}")

        def leads():
            import leads_web
            from addons.leads import contacts
            for c in contacts.list_contacts(leads_web.folder(cfg, "contacts")):
                for t in c.tasks:
                    if not t["done"] and t["due"]:
                        try:
                            add(date.fromisoformat(t["due"][:10]), "Leads", f"{t['text']} ({c.lead.name or c.lead.company})")
                        except ValueError:              # a date typed by hand in the file
                            continue

        def posts():
            for f in self.coming((last - date.today()).days):
                add(f["date"], "Reels & Posts", f["name"])
            for p in self.posts():
                if p["day"] and p["state"] in ("new", "approved"):
                    add(date.fromisoformat(p["day"]), "Reels & Posts", f"{p['title']}: " + ("ready to post" if p["state"] == "approved" else "waiting for your yes"))
        def whatsapp():
            for c in self._wa("campaigns/list").get("campaigns") or []:
                if c.get("status") == "scheduled" and c.get("schedule_at"):
                    at = datetime.fromisoformat(str(c["schedule_at"]).replace("Z", "+00:00")).astimezone(INDIA)
                    add(at.date(), "WhatsApp", f"Campaign {c.get('name') or c.get('template_name')} goes at {at:%H:%M}")
        for feature, title, read in (("marketing", "WhatsApp", whatsapp), ("inbox", "Email Inquiries", inquiries), ("email", "Email Outreach", outreach), ("leads", "Leads", leads), ("reel", "Reels & Posts", posts)):
            if licensing.has(feature):
                try:
                    read()
                except Exception:                       # noqa: BLE001 — one add-on's bad file must not hide the others, but it is said
                    LOG.exception("%s could not be read for the calendar", title)
                    bad.append(title)
        return sorted(out, key=lambda x: x[0]), bad

    def calendar(self) -> dict:
        today = date.today()
        found, bad = self.dated(today, today + timedelta(days=DAYS_AHEAD))
        buttons = [_b("Festivals", "festival_list")] if licensing.has("reel") else []
        note = f"\nI could not read: {', '.join(bad)}." if bad else ""
        return _say((f"The next {DAYS_AHEAD} days." if found else f"Nothing has a date in the next {DAYS_AHEAD} days.") + note, *buttons, _b("Daily work", "routine_view"),
                    table={"columns": ["Day", "Where", "What"], "rows": [[d.strftime("%a %d %b"), title, words] for d, title, words in found[:200]]})

    # ── the report ───────────────────────────────────────────────────────
    def numbers(self, first: date, last: date) -> list:
        """[(what, number)] for the days first..last, each counted on its own date."""
        cfg, register, out = self.cfg(), CB.get_register(), []
        a, z = first.isoformat(), last.isoformat()

        def inside(text) -> bool:
            return a <= str(text or "")[:10] <= z
        if licensing.has("inbox"):
            rows = self.rows()

            def on(column):
                return [r for r in rows if (d := register.parse_date(r.get(column, ""))) and first <= d <= last]
            quoted = [r for r in on("Quotation date") if r.get("Quotation no")]
            won = [r for r in on("PO date") if (r.get("Status") or "").strip() == register.CONVERTED]
            total = lambda found, column: sum((register.money(r.get(column)) for r in found), Decimal(0))
            out += [("Enquiries received", len(on("Date received"))), ("Quotations sent", len(quoted)), ("Quoted value (Rs.)", total(quoted, "Quotation value")),
                    ("Orders won", len(won)), ("Order value (Rs.)", total(won, "Order value"))]
        if licensing.has("email"):
            out.append(("Mails sent to new people", sum(len(e.get("sent") or []) for e in send_ledger.load(cfg) if inside(e.get("date")))))
        if licensing.has("leads"):
            import leads_web
            from addons.leads import sessions
            out.append(("New people found", sum((s.get("counts") or {}).get("leads") or 0 for s in sessions.list_sessions(leads_web.folder(cfg, "sessions")) if inside(s.get("created_at")))))
        if licensing.has("reel"):
            out.append(("Posts written", sum(1 for p in self.posts() if p["state"] != "dropped" and inside(p["at"]))))
        return out

    def report(self, kind: str = "week", last: bool = False) -> dict:
        kind = "month" if kind == "month" else "week"
        today = date.today()
        first, end = period(kind, last, today)
        before = period(kind, True, first)
        if not last:                                    # part of a week is compared with the same part of the one before
            before = (before[0], min(before[1], before[0] + (end - first)))
        now, was = self.numbers(first, end), dict(self.numbers(*before))
        plain = lambda v: f"{v:,.0f}" if isinstance(v, Decimal) else str(v)
        words = lambda x: f"{x[0]:%d %b} to {x[1]:%d %b}"
        waiting = sum(1 for g in self.work(full=True)["groups"] for t in g["tasks"] if t["state"] in ("yes", "yours", "failed"))
        return _say(f"Your {kind}: {words((first, end))}\n" + (f"{waiting} thing{'s' if waiting != 1 else ''} wait{'s' if waiting == 1 else ''} for you now." if waiting else "Nothing is waiting for you."),
                    *([_b("See what waits", "work_report")] if waiting else []), _b("This week", "report", kind="week"), _b("Last week", "report", kind="week", last=True),
                    _b("This month", "report", kind="month"), _b("Last month", "report", kind="month", last=True),
                    table={"columns": ["", words((first, end)), words(before)], "rows": [[what, plain(n), plain(was[what])] for what, n in now]})

    def _report_round(self, now: datetime) -> None:
        """Last week's report, once, on the first working day it can be given."""
        week = period("week", True, now.date())[0].isoformat()
        told = self._state().get("report")
        if told == week:
            return
        self._put(report=week)
        if told:                                        # nothing on the very first day: there was no week with Prism yet
            self.notes.append(self.report("week", True))
