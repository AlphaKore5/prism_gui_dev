"""Inquiry on Prism Today: the Quotes and Payments pages, and its records.

Read only. Everything comes from the same files the Inquiry screen writes: the
register, the worklist and the receivables book.
"""
from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

import core_bridge as CB
import email_config
import i18n
import inquiry_config
from addons.inquiry import jobs, learning, receivables
from addons.inquiry.service import followup, letters
from agentkit.contracts import Arrived
from agentkit.pages import Figure, Line, Page, PageSpec, Record, Step

ENQUIRY_FIELDS = ("Inquiry no", "Customer", "Contact person", "Email", "Phone", "Product asked", "Quantity",
                  "Quotation no", "Quotation date", "Quotation value", "PO number", "Status", "Notes")


def _sent_line(kind: str, who: str) -> str:
    words = {
        "quotation": i18n.t("Quotation sent to {who}"),
        "revised": i18n.t("Revised quotation sent to {who}"),
        "reminder": i18n.t("Reminder sent to {who}"),
        "winback": i18n.t("Win-back mail sent to {who}"),
        "payment": i18n.t("Payment reminder sent to {who}"),
    }.get(kind) or i18n.t("Mail sent to {who}")
    return words.replace("{who}", who)


def _folder(cfg: dict) -> str:
    return (inquiry_config.settings_of(cfg) or {}).get("folder", "")


def _rows(cfg: dict) -> list[dict]:
    """The register, oldest first. Raises if it is there but cannot be read."""
    register = CB.get_register()
    return register.load(CB.get_mailflow().Paths(_folder(cfg)).register_csv)


def _status(row: dict) -> str:
    return (row.get("Status") or "").strip() or CB.get_register().NEW


def _who(row: dict) -> str:
    return row.get("Customer") or row.get("Contact person") or row.get("Email") or row.get("Inquiry no", "")


def _this_month(shown: str, today: date) -> bool:
    day = receivables.parse_date(shown)
    return bool(day and (day.year, day.month) == (today.year, today.month))


class InquiryAgent:
    # what it can send once the owner says yes: addons/inquiry/jobs.py
    jobs = jobs.JOBS

    def proposals(self, cfg: dict, today: date):
        return jobs.proposals(cfg, today)

    def run(self, cfg: dict, action):
        return jobs.run(cfg, action)

    def missing(self, cfg: dict):
        return jobs.missing(cfg)

    # whether it may go by itself: agentkit/autopilot.py
    def taken(self, cfg: dict):
        return jobs.taken(cfg)

    def needs_mail(self, cfg: dict, now):
        return jobs.needs_mail(cfg, now)

    def hold(self, cfg: dict, proposal, now):
        return jobs.hold(cfg, proposal, now)

    def new_recipients(self, cfg: dict, action):
        return jobs.new_recipients(cfg, action)

    def setup_steps(self, cfg: dict) -> list:
        settings = inquiry_config.settings_of(cfg) or {}
        rates = settings.get("rate_list", "")
        return [
            Step("mail", i18n.t("Connect your mail"),
                 i18n.t("So enquiries are read, and what you say yes to can be sent."),
                 bool(_folder(cfg)) and email_config.can_send(cfg), "inquiry"),
            Step("prices", i18n.t("Give your price list"),
                 i18n.t("So an enquiry or a drawing can be priced without asking you."),
                 bool(rates) and os.path.exists(rates), "inquiry"),
        ]

    def arrived_files(self, cfg: dict) -> list:
        """What came with enquiries nobody has quoted yet. The screen hands
        these to the add-ons that can read drawings."""
        if not _folder(cfg):
            return []
        try:
            rows = _rows(cfg)
        except Exception:                                   # noqa: BLE001 — the page says what is wrong
            return []
        register, paths = CB.get_register(), CB.get_mailflow().Paths(_folder(cfg))
        found = []
        for r in rows:
            if _status(r) != register.NEW or (r.get("Quotation no") or "").strip():
                continue
            folder = r.get("Folder") or paths.folder_for(r.get("Inquiry no", ""))
            if not os.path.isdir(folder):
                continue
            found += [Arrived(entry.path, "inquiry:" + r.get("Inquiry no", ""), _who(r), r.get("Email", ""))
                      for entry in sorted(os.scandir(folder), key=lambda e: e.name) if entry.is_file()]
        return found

    # what it asks once: addons/inquiry/learning.py
    def questions(self, cfg: dict) -> list:
        if not _folder(cfg):
            return []
        try:
            prices = learning.price_questions(cfg, jobs.rows(cfg), jobs.rate_items(cfg))
        except Exception:                                   # noqa: BLE001 — the page says what is wrong
            prices = []
        return prices + learning.detail_questions(cfg)

    def answer(self, cfg: dict, question, value: str) -> None:
        product = ""
        if question.records:
            row = CB.get_register().find(jobs.rows(cfg), question.records[0].split(":", 1)[1])
            product = (row or {}).get("Product asked", "")
        learning.answer(cfg, question.key, value, product)

    def known(self, cfg: dict) -> list:
        return learning.known(cfg) if _folder(cfg) else []

    def forget(self, cfg: dict, key: str) -> None:
        learning.forget(cfg, key)

    def never_remind(self, cfg: dict, name: str) -> None:
        learning.never_remind(cfg, name)

    def tell_price(self, cfg: dict, product: str, value: str) -> None:
        learning.answer(cfg, learning.price_key(product), value, product)

    def job_names(self) -> dict:
        return {jobs.SEND_QUOTE: i18n.t("Send a quotation when your rate list has the price"),
                jobs.FOLLOW_UP: i18n.t("Follow up on a quotation that has gone quiet"),
                jobs.PAYMENT_REMINDER: i18n.t("Remind a customer whose payment is late")}

    pages = (
        PageSpec("quotes", "Quotes and enquiries", "Quotes",
                 ("quote", "quotes", "quotation", "quotations", "enquiry", "enquiries", "inquiry", "inquiries")),
        PageSpec("payments", "Payments", "Payments",
                 ("payment", "payments", "owe", "owes", "owed", "money", "overdue", "due", "paid", "bills")),
    )

    def asks(self) -> dict:
        """What the owner might say to open each page, offered above the bar."""
        return {"quotes": i18n.t("Which quotes are waiting?"), "payments": i18n.t("Who owes me money?")}

    def page(self, cfg: dict, key: str, today: date) -> Page:
        title, does = {
            "quotes": (i18n.t("Quotes and enquiries"),
                       i18n.t("Every enquiry in your register, and what is waiting for you.")),
            "payments": (i18n.t("Payments"),
                         i18n.t("What your customers still owe you, the latest first.")),
        }[key]
        if not _folder(cfg):
            return Page(title, does, problem=i18n.t(
                "Email inquiry automation is not set up yet. Open it once and connect your mailbox."))
        try:
            return (self._quotes if key == "quotes" else self._payments)(cfg, title, does, today)
        except Exception as e:                              # noqa: BLE001 — the screen must still draw
            return Page(title, does, problem=i18n.t("I could not read your files: {why}").replace("{why}", str(e)))

    # ── quotes ───────────────────────────────────────────────────────────
    def _quotes(self, cfg: dict, title: str, does: str, today: date) -> Page:
        register = CB.get_register()
        rows = _rows(cfg)
        settings = inquiry_config.settings_of(cfg)

        needs = [Line(i18n.t("Quote {who}").replace("{who}", _who(r)), r.get("Product asked", ""),
                      "inquiry:" + r.get("Inquiry no", ""))
                 for r in reversed(rows) if _status(r) == register.NEW]
        needs += [Line(i18n.t("Follow up with {who}").replace("{who}", _who(r)), r.get("Quotation no", ""),
                       "inquiry:" + r.get("Inquiry no", ""))
                  for r in followup.due_rows(settings, rows)]

        figures = (
            Figure(i18n.t("Quoted this month"),
                   str(sum(1 for r in rows if _this_month(r.get("Quotation date", ""), today)))),
            Figure(i18n.t("Orders won"), str(sum(1 for r in rows if _status(r) == register.CONVERTED))),
            Figure(i18n.t("Waiting for a reply"),
                   str(sum(1 for r in rows if _status(r) in (register.QUOTED, register.FOLLOWING_UP)))),
        )
        table = []
        for r in list(reversed(rows))[:12]:
            value = letters.money(cfg, r.get("Quotation value", "")) if r.get("Quotation value") else ""
            value = value.replace("₹", "Rs. ")          # as the Payments page writes it; some fonts lack ₹
            what = r.get("Product asked", "")
            table.append(Line(_who(r) + (" · " + what if what else ""),
                              " · ".join(x for x in (value, i18n.t(_status(r))) if x),
                              "inquiry:" + r.get("Inquiry no", "")))
        sent = CB.get_worklist().load(_folder(cfg)).get("sent", [])
        done = [Line(_sent_line(e.get("kind", ""), e.get("to", "")),
                     " ".join(x for x in (receivables.shown_date(receivables.parse_date(e.get("date"))),
                                          e.get("time", "")) if x),
                     "inquiry:" + e.get("inquiry_no", "") if e.get("inquiry_no") else "")
                for e in sorted(sent, key=lambda e: (e.get("date", ""), e.get("time", "")), reverse=True)[:8]]
        return Page(title, does, tuple(needs), figures, i18n.t("Latest enquiries"), tuple(table), tuple(done),
                    "" if rows else i18n.t("No enquiries yet. They appear here after Prism checks your mail."))

    # ── payments ─────────────────────────────────────────────────────────
    def _payments(self, cfg: dict, title: str, does: str, today: date) -> Page:
        book = receivables.load(_folder(cfg))
        owed = sorted(book.open_invoices(), key=lambda i: i.days_late(today), reverse=True)
        month = today.strftime("%Y-%m")
        came_in = sum((receivables.money(p.get("amount")) for i in book.invoices for p in i.payments
                       if str(p.get("on", "")).startswith(month)), Decimal("0"))
        figures = (
            Figure(i18n.t("Owed to you"), receivables.rupees(sum((i.pending for i in owed), Decimal("0")))),
            Figure(i18n.t("Overdue"), receivables.rupees(
                sum((i.pending for i in owed if i.days_late(today) > 0), Decimal("0")))),
            Figure(i18n.t("Came in this month"), receivables.rupees(came_in)),
        )
        needs = [Line(i18n.t("{who} replied about bill {no}").replace("{who}", i.party).replace("{no}", i.ref_no),
                      i.replied, "invoice:" + i.id) for i in owed if i.replied]
        needs += [Line(i18n.t("A reminder to {who} did not arrive").replace("{who}", i.party),
                       i.server_note, "invoice:" + i.id) for i in owed if i.server_note]
        table = [Line(f"{i.party} · {i.ref_no}",
                      f"{receivables.rupees(i.pending)} · {receivables.status_text(i, today)}", "invoice:" + i.id)
                 for i in owed[:15]]
        reminded = sorted((i for i in book.invoices if i.last_reminded), key=lambda i: i.last_reminded, reverse=True)
        done = [Line(i18n.t("Reminded {who} about bill {no}").replace("{who}", i.party).replace("{no}", i.ref_no),
                     receivables.shown_date(i.last_reminded), "invoice:" + i.id) for i in reminded[:8]]
        return Page(title, does, tuple(needs), figures, i18n.t("Who owes you"), tuple(table), tuple(done),
                    "" if book.invoices else i18n.t(
                        "No bills yet. Bring in your Tally list, or add one in Payments."))

    # ── records, for search and the record page ──────────────────────────
    def records(self, cfg: dict, today: date) -> list[Record]:
        folder = _folder(cfg)
        if not folder:
            return []
        try:
            rows = _rows(cfg)
        except Exception:                                   # noqa: BLE001
            rows = []
        try:
            book = receivables.load(folder)
        except receivables.ReadError:
            book = receivables.Book()

        bills_of: dict[str, list[str]] = {}
        for i in book.invoices:
            bills_of.setdefault(receivables.party_key(i.party), []).append("invoice:" + i.id)
        rows_of: dict[str, list[str]] = {}
        for r in rows:
            rows_of.setdefault(receivables.party_key(_who(r)), []).append("inquiry:" + r.get("Inquiry no", ""))

        found = []
        for r in reversed(rows):
            own = "inquiry:" + r.get("Inquiry no", "")
            party = receivables.party_key(_who(r))
            found.append(Record(
                own, i18n.t("Enquiry"), _who(r),
                " · ".join(x for x in (r.get("Inquiry no", ""), r.get("Product asked", "")) if x),
                tuple((i18n.t(name), str(r.get(name))) for name in ENQUIRY_FIELDS if r.get(name)),
                tuple(x for x in rows_of.get(party, []) + bills_of.get(party, []) if x != own),
                who=_who(r)))
        for i in sorted(book.invoices, key=lambda i: i.date or date.min, reverse=True):
            own = "invoice:" + i.id
            party = receivables.party_key(i.party)
            facts = [(i18n.t("Customer"), i.party), (i18n.t("Bill amount"), receivables.rupees(i.amount)),
                     (i18n.t("Still owed"), receivables.rupees(i.pending)),
                     (i18n.t("Bill date"), receivables.shown_date(i.date)),
                     (i18n.t("Due"), receivables.shown_date(i.due)),
                     (i18n.t("Status"), receivables.status_text(i, today)),
                     (i18n.t("Reminders sent"), str(i.reminders)), (i18n.t("Email"), i.email),
                     (i18n.t("Phone"), i.phone)]
            found.append(Record(
                own, i18n.t("Bill"), i18n.t("Bill {no}").replace("{no}", i.ref_no), i.party,
                tuple((label, value) for label, value in facts if value),
                tuple(x for x in rows_of.get(party, []) + bills_of.get(party, []) if x != own),
                i.ref_no, who=i.party))
        return found


AGENT = InquiryAgent()
