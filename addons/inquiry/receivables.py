"""
Inquiry — money owed after the order (the Payments view)
────────────────────────────────────────────────────────
Every unpaid invoice, how late it is, who to phone today and what to write. No Qt and no engine imports: the Payments page
(payments_page.py) draws it, the tests drive it directly.

Where invoices come from (docs/INQUIRY_MODULE_PLAN.md §6):
- Tally — the owner exports *Bills Receivable* to Excel and picks it. Each bill is matched by party + bill no; Tally's figures
  always win over a hand entry. A Tally bill that is gone from a later export is only marked paid after the owner confirms it
  (an export filtered to one group would otherwise "pay" everyone else).
- By hand — "Add an invoice", or "Add the invoice" on a Won card, for anyone not on Tally.

Stored as `receivables.json` next to the register: the same shared folder and the same "ordinary files that stay yours" rule.
Prism never invents a payment: money only moves when the owner records it or Tally's own list says so.
"""
from __future__ import annotations

import csv
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

FILENAME = "receivables.json"
DEFAULT_CREDIT_DAYS = 30
CALL_AFTER_DAYS = 30        # this late, the owner phones
CALL_QUIET_DAYS = 7         # after a logged call, off the list this long

BUCKETS = (("not_due", "Not due"), ("0_30", "0–30 days"), ("31_60", "31–60 days"),
           ("61_90", "61–90 days"), ("90_plus", "90+ days"))

# The wording ladder, keyed by how late the invoice is. Phase 2 sends these on a schedule from the server; phase 1 picks the
# one that fits today when the owner presses "Remind now". Placeholders: {ref} {amount} {due} {days} {date}.
LADDER = (
    ("before", "Invoice {ref} is due on {due}",
     "A friendly reminder that our invoice {ref} dated {date} for {amount} is due for payment on {due}."),
    ("due", "Invoice {ref} is due today",
     "Our invoice {ref} dated {date} for {amount} is due for payment today. We would be grateful if you could arrange it."),
    ("late", "Invoice {ref} is {days} days overdue",
     "Our invoice {ref} dated {date} for {amount} was due on {due} and is now {days} days overdue. Please arrange the "
     "payment at the earliest, or let us know if anything is holding it up."),
    ("firm", "Invoice {ref} — payment {days} days overdue",
     "Our invoice {ref} dated {date} for {amount} was due on {due}. It is now {days} days overdue and we have not yet "
     "received the payment. Please arrange it this week, or tell us the date we can expect it."),
    ("final", "Final reminder: invoice {ref}, {days} days overdue",
     "Despite our earlier reminders, our invoice {ref} dated {date} for {amount}, due on {due}, remains unpaid "
     "{days} days later. Please clear it immediately, or call us today so we can settle a date."),
)


class ReadError(Exception):
    """The file is not something Prism can read invoices from. The message says what to do instead."""


# ── small readers, forgiving of what Tally and people type ──────────────────

_SUFFIX = re.compile(r"\s*(dr|cr)\.?\s*$", re.I)


def money(value) -> Decimal:
    """'1,25,000.00 Dr' → 125000.00; '5,000.00 Cr' → -5000.00; '(500)' → -500; '' / junk → 0."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value or "").strip()
    if not text:
        return Decimal("0")
    sign = 1
    m = _SUFFIX.search(text)
    if m:
        sign = -1 if m.group(1).lower() == "cr" else 1
        text = text[:m.start()]
    if text.startswith("(") and text.endswith(")"):
        sign, text = -sign, text[1:-1]
    text = re.sub(r"(?i)rs\.?|inr|₹|/-", "", text).replace(",", "").replace(" ", "")
    if text.startswith("-"):
        sign, text = -sign, text[1:]
    try:
        return Decimal(text) * sign if text else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


_DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %b %y",
                 "%d-%m-%y", "%d/%m/%y", "%d-%B-%Y", "%d %B %Y")


def parse_date(value) -> date | None:
    """Tally's '1-Apr-26', '01-04-2026', an Excel date cell, or ISO. None when it is not a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def iso(day: date | None) -> str:
    return day.isoformat() if day else ""


def shown_date(day: date | None) -> str:
    """'05-12-2026', the way the register and the quotation print dates."""
    return day.strftime("%d-%m-%Y") if day else ""


def rupees(amount) -> str:
    """'Rs. 1,25,000.00' — Indian grouping. 'Rs.' rather than '₹': the PDF font draws the rupee sign as a box."""
    value = money(amount)
    sign = "-" if value < 0 else ""
    whole, _, paise = f"{abs(value):.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ",".join(re.findall(r"\d{1,2}", head[::-1]))[::-1] if head else ""
        whole = head + "," + tail
    return f"{sign}Rs. {whole}.{paise}"


_COMPANY_NOISE = {"m/s", "ms", "messrs", "pvt", "private", "ltd", "limited", "llp", "the", "co", "company", "and", "inc",
                  "corp", "corporation"}


def party_key(name: str) -> str:
    """'M/s. Shree Ganesh Springs Pvt. Ltd.' and 'shree ganesh springs' are the same party."""
    words = re.findall(r"[a-z0-9]+(?:/[a-z]+)?", (name or "").lower().replace("&", " and "))
    kept = [w for w in words if w not in _COMPANY_NOISE]
    return " ".join(kept or words)


def ref_key(ref: str) -> str:
    """'INV/26-27/0012' and 'inv-26-27-12'? No — only case and spacing are forgiven; a bill number is the bill's identity."""
    return re.sub(r"\s+", "", (ref or "").upper())


# ── the model ────────────────────────────────────────────────────────────────

@dataclass
class Invoice:
    party: str
    ref_no: str
    amount: Decimal                       # as billed
    pending: Decimal                      # still owed
    date: date | None = None
    due: date | None = None
    email: str = ""
    phone: str = ""                       # the customer's WhatsApp number, with the country code (phase 3)
    source: str = "hand"                  # "hand" or "tally"
    inquiry_no: str = ""
    promise: date | None = None           # they said they'd pay by this date: no reminders until then
    paused: bool = False
    last_call: date | None = None
    reminders: int = 0
    last_reminded: date | None = None
    paid_on: date | None = None
    # Prism's server (payment_server.py): what the customer answered, the next reminder it will send, and what was last handed over.
    replied: str = ""
    replied_on: date | None = None
    next_reminder: str = ""                  # "2026-12-10|due" — the date and the rung
    server_sent: list = field(default_factory=list)    # the rungs the server sent that are already in the timeline
    server_note: str = ""                    # a problem the server reported (a bounce)
    synced: str = ""                         # the hash of what the server holds
    resume: bool = False                     # the owner restarted reminders after a reply: tell the server once
    pay_url: str = ""                        # the invoice's pay page on Prism's server (a UPI QR), once the server made it
    wa_note: str = ""                        # why a WhatsApp reminder could not go (no number connected, message not approved...)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    payments: list = field(default_factory=list)   # {"on", "amount", "note", "source"}
    history: list = field(default_factory=list)    # {"on", "what", "detail"}

    @property
    def key(self) -> str:
        return party_key(self.party) + "|" + ref_key(self.ref_no)

    @property
    def is_open(self) -> bool:
        return self.pending > 0

    def days_late(self, today: date) -> int:
        """Days past the due date; 0 or less when not yet due (or no due date)."""
        return (today - self.due).days if self.due else 0

    def log(self, what: str, detail: str = "", on: date | None = None) -> None:
        self.history.append({"on": iso(on or date.today()), "what": what, "detail": detail})

    # ── storage ──
    def to_dict(self) -> dict:
        return {"id": self.id, "party": self.party, "ref_no": self.ref_no, "amount": str(self.amount),
                "pending": str(self.pending), "date": iso(self.date), "due": iso(self.due), "email": self.email, "phone": self.phone,
                "source": self.source, "inquiry_no": self.inquiry_no, "promise": iso(self.promise),
                "paused": self.paused, "last_call": iso(self.last_call), "reminders": self.reminders,
                "last_reminded": iso(self.last_reminded), "paid_on": iso(self.paid_on),
                "replied": self.replied, "replied_on": iso(self.replied_on), "next_reminder": self.next_reminder,
                "server_sent": self.server_sent, "server_note": self.server_note, "synced": self.synced, "resume": self.resume,
                "pay_url": self.pay_url, "wa_note": self.wa_note, "payments": self.payments, "history": self.history}

    @classmethod
    def from_dict(cls, d: dict) -> "Invoice":
        return cls(party=d.get("party", ""), ref_no=d.get("ref_no", ""), amount=money(d.get("amount")),
                   pending=money(d.get("pending")), date=parse_date(d.get("date")), due=parse_date(d.get("due")),
                   email=d.get("email", ""), phone=d.get("phone", ""), source=d.get("source", "hand"),
                   inquiry_no=d.get("inquiry_no", ""),
                   promise=parse_date(d.get("promise")), paused=bool(d.get("paused")),
                   last_call=parse_date(d.get("last_call")), reminders=int(d.get("reminders") or 0),
                   last_reminded=parse_date(d.get("last_reminded")), paid_on=parse_date(d.get("paid_on")),
                   replied=d.get("replied", ""), replied_on=parse_date(d.get("replied_on")),
                   next_reminder=d.get("next_reminder", ""), server_sent=list(d.get("server_sent") or []),
                   server_note=d.get("server_note", ""), synced=d.get("synced", ""), resume=bool(d.get("resume")),
                   pay_url=d.get("pay_url", ""), wa_note=d.get("wa_note", ""),
                   id=d.get("id") or uuid.uuid4().hex[:12], payments=list(d.get("payments") or []),
                   history=list(d.get("history") or []))


@dataclass
class Book:
    invoices: list = field(default_factory=list)
    emails: dict = field(default_factory=dict)        # party_key → address, asked once and remembered
    phones: dict = field(default_factory=dict)        # party_key → WhatsApp number (digits with the country code)
    credit_days: dict = field(default_factory=dict)   # party_key → days
    removed: list = field(default_factory=list)       # ids of invoices removed by hand whose server ladder must still be stopped

    def find(self, invoice_id: str) -> Invoice | None:
        return next((i for i in self.invoices if i.id == invoice_id), None)

    def by_key(self, key: str) -> Invoice | None:
        return next((i for i in self.invoices if i.key == key), None)

    def open_invoices(self) -> list:
        return [i for i in self.invoices if i.is_open]

    def parties(self) -> list:
        seen, out = set(), []
        for inv in self.invoices:
            k = party_key(inv.party)
            if k not in seen:
                seen.add(k)
                out.append(inv.party)
        return sorted(out, key=str.lower)


def path_in(folder: str) -> str:
    return os.path.join(folder, FILENAME)


def load(folder: str) -> Book:
    """The book in `folder`. No file is an empty book; a damaged file raises ReadError rather than being overwritten."""
    path = path_in(folder)
    if not os.path.exists(path):
        return Book()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise ReadError(f"{FILENAME} could not be read ({e}). Nothing was changed; fix or move the file.") from e
    return Book(invoices=[Invoice.from_dict(d) for d in data.get("invoices", [])],
                emails=dict(data.get("emails") or {}), phones=dict(data.get("phones") or {}),
                credit_days=dict(data.get("credit_days") or {}),
                removed=list(data.get("removed") or []))


def save(folder: str, book: Book) -> None:
    """Write the whole book atomically (temp file + replace, retried while another program holds it)."""
    os.makedirs(folder, exist_ok=True)
    data = {"version": 1, "invoices": [i.to_dict() for i in book.invoices], "emails": book.emails, "phones": book.phones,
            "credit_days": book.credit_days, "removed": book.removed}
    fd, tmp = tempfile.mkstemp(prefix=".receivables-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        for attempt in range(10):
            try:
                os.replace(tmp, path_in(folder))
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ── by hand ───────────────────────────────────────────────────────────────

def credit_days_for(book: Book, party: str, default: int = DEFAULT_CREDIT_DAYS) -> int:
    return int(book.credit_days.get(party_key(party), default))


def add_invoice(book: Book, *, party: str, ref_no: str, amount, on: date, credit_days: int, email: str = "",
                inquiry_no: str = "", today: date | None = None) -> Invoice:
    """A hand entry. The same party + bill no already in the book is refused (ValueError), never doubled."""
    party, ref_no = party.strip(), ref_no.strip()
    value = money(amount)
    if not party or not ref_no:
        raise ValueError("Give the customer and the invoice number.")
    if value <= 0:
        raise ValueError("Give the invoice amount.")
    inv = Invoice(party=party, ref_no=ref_no, amount=value, pending=value, date=on,
                  due=on + timedelta(days=max(int(credit_days), 0)), email=email.strip(), inquiry_no=inquiry_no)
    if book.by_key(inv.key) is not None:
        raise ValueError(f"Invoice {ref_no} for {party} is already in the list.")
    inv.log("Invoice added by hand", f"{rupees(value)}, due {shown_date(inv.due)}", today)
    book.invoices.append(inv)
    book.credit_days[party_key(party)] = int(credit_days)
    if inv.email:
        book.emails[party_key(party)] = inv.email
    return inv


def record_payment(inv: Invoice, amount, on: date, note: str = "", source: str = "hand") -> Decimal:
    """Take `amount` off what is owed (never below zero). Returns the amount actually applied."""
    value = min(money(amount), inv.pending)
    if value <= 0:
        raise ValueError("Give the amount received.")
    inv.pending -= value
    inv.payments.append({"on": iso(on), "amount": str(value), "note": note, "source": source})
    if inv.pending <= 0:
        inv.pending = Decimal("0")
        inv.paid_on = on
        inv.promise = None
        inv.log("Paid in full", f"{rupees(value)}" + (f" — {note}" if note else ""), on)
    else:
        inv.log("Part payment", f"{rupees(value)}, {rupees(inv.pending)} still owed" + (f" — {note}" if note else ""), on)
    return value


def promise_to_pay(inv: Invoice, by: date, note: str = "", today: date | None = None) -> None:
    if inv.replied:                         # the promise IS the answer to their reply: reminders carry on after it
        inv.resume = True
        inv.replied, inv.replied_on = "", None
    inv.promise = by
    inv.log("Promised to pay", f"by {shown_date(by)}" + (f" — {note}" if note else ""), today)


def log_call(inv: Invoice, note: str = "", today: date | None = None) -> None:
    inv.last_call = today or date.today()
    inv.log("Called", note, today)


def set_paused(inv: Invoice, paused: bool, today: date | None = None) -> None:
    inv.paused = paused
    inv.log("Reminders paused" if paused else "Reminders resumed", "", today)


def restart_after_reply(inv: Invoice, today: date | None = None) -> None:
    """The owner dealt with the customer's answer and wants the reminders to carry on."""
    inv.paused = False
    inv.resume = True
    inv.replied, inv.replied_on = "", None
    inv.log("Reminders restarted", "", today)


def note_reminded(inv: Invoice, subject: str, today: date | None = None) -> None:
    inv.reminders += 1
    inv.last_reminded = today or date.today()
    inv.log("Reminder sent", subject, today)


def remove_invoice(book: Book, inv: Invoice) -> None:
    """Only hand entries go: a Tally bill would come back with the next import."""
    if inv.source == "tally":
        raise ValueError("This invoice came from Tally — it leaves the list when Tally shows it paid.")
    book.invoices = [i for i in book.invoices if i.id != inv.id]
    if inv.synced:
        book.removed.append(inv.id)


# ── what the page shows ──────────────────────────────────────────────────

def bucket_of(inv: Invoice, today: date) -> str:
    late = inv.days_late(today)
    if late <= 0:
        return "not_due"
    if late <= 30:
        return "0_30"
    if late <= 60:
        return "31_60"
    if late <= 90:
        return "61_90"
    return "90_plus"


def ageing(book: Book, today: date) -> dict:
    """{bucket: (total pending, count)} over open invoices, every bucket present."""
    out = {key: [Decimal("0"), 0] for key, _label in BUCKETS}
    for inv in book.open_invoices():
        cell = out[bucket_of(inv, today)]
        cell[0] += inv.pending
        cell[1] += 1
    return {k: (v[0], v[1]) for k, v in out.items()}


def call_reason(inv: Invoice, today: date) -> str:
    """Why the owner should phone about this invoice today, or "" when not. A promise that fell due comes first; a
    promise still ahead keeps it off the list; a logged call keeps it off for a week."""
    if not inv.is_open:
        return ""
    if inv.replied and not (inv.last_call and inv.replied_on and inv.last_call >= inv.replied_on):
        return "They replied: " + " ".join(inv.replied.split())[:80]
    if inv.promise is not None:
        if inv.promise < today and not (inv.last_call and inv.last_call >= inv.promise):
            return f"Promised to pay by {shown_date(inv.promise)}"
        return ""
    if inv.last_call and (today - inv.last_call).days < CALL_QUIET_DAYS:
        return ""
    late = inv.days_late(today)
    if late >= CALL_AFTER_DAYS:
        return f"{late} days overdue"
    return ""


def call_today(book: Book, today: date) -> list:
    """(invoice, reason), most overdue money first."""
    found = [(inv, call_reason(inv, today)) for inv in book.open_invoices()]
    found = [(inv, why) for inv, why in found if why]
    return sorted(found, key=lambda p: (-p[0].days_late(today), -p[0].pending))


def status_text(inv: Invoice, today: date) -> str:
    if not inv.is_open:
        return f"Paid {shown_date(inv.paid_on)}".strip()
    if inv.promise is not None and inv.promise >= today:
        return f"Promised by {shown_date(inv.promise)}"
    late = inv.days_late(today)
    bits = []
    if inv.pending < inv.amount:
        bits.append("Part-paid")
    if late > 0:
        bits.append(f"{late} days overdue")
    elif late == 0 and inv.due:
        bits.append("Due today")
    else:
        bits.append("Not due")
    if inv.paused:
        bits.append("paused")
    return " · ".join(bits)


def can_remind(inv: Invoice, today: date) -> str:
    """"" when a reminder may go; otherwise why not. The guard every send path asks — a paid invoice is never reminded."""
    if not inv.is_open:
        return "This invoice is paid."
    if inv.paused:
        return "Reminders are paused for this invoice."
    if inv.promise is not None and inv.promise >= today:
        return f"They promised to pay by {shown_date(inv.promise)}."
    return ""


# ── the wording ──────────────────────────────────────────────────────────

def ladder_step(inv: Invoice, today: date) -> str:
    late = inv.days_late(today)
    if not inv.due or late < 0:
        return "before"
    if late == 0:
        return "due"
    if late < 15:
        return "late"
    if late < 30:
        return "firm"
    return "final"


def payment_details(settings: dict) -> str:
    """The lines that tell them how to pay, from 'Quotation details' (profile) when it is filled in."""
    p = settings.get("profile") or {}
    lines = []
    if (p.get("upi_id") or "").strip():
        lines.append(f"UPI: {p['upi_id'].strip()}")
    bank = [(p.get("bank_name") or "").strip(), (p.get("account_no") or "").strip(), (p.get("ifsc") or "").strip()]
    if bank[1]:
        text = f"Bank: {bank[0]}, A/c {bank[1]}" if bank[0] else f"A/c {bank[1]}"
        if bank[2]:
            text += f", IFSC {bank[2]}"
        lines.append(text)
    return "\n".join(lines)


def reminder(inv: Invoice, today: date, settings: dict | None = None) -> tuple[str, str]:
    """(subject, opener) for the step that fits today; the opener ends with how to pay when that is known."""
    step = ladder_step(inv, today)
    if step == "final" and inv.reminders == 0:     # "despite our earlier reminders" only after there were some
        step = "firm"
    return ladder_text(inv, step, max(inv.days_late(today), 0), settings)


def ladder_text(inv: Invoice, step: str, days_late: int, settings: dict | None = None,
                wording: dict | None = None) -> tuple[str, str]:
    """(subject, opener) of one rung of the ladder for this invoice. `wording` ({"subject", "body"}) is the owner's own text for the
    rung, from Reminder settings; the same placeholders are filled."""
    _key, subject, opener = next(s for s in LADDER if s[0] == step)
    if wording and (wording.get("subject") or "").strip() and (wording.get("body") or "").strip():
        subject, opener = wording["subject"].strip(), wording["body"].strip()
    fill = {"{ref}": inv.ref_no, "{amount}": rupees(inv.pending), "{due}": shown_date(inv.due) or "the agreed date",
            "{days}": str(max(days_late, 0)), "{date}": shown_date(inv.date) or "—"}
    for k, v in fill.items():
        subject, opener = subject.replace(k, v), opener.replace(k, v)
    if inv.pending < inv.amount:
        opener += f" (Of the {rupees(inv.amount)} billed, {rupees(inv.pending)} is still pending.)"
    how = payment_details(settings or {})
    if how:
        opener += "\n\n" + how
    opener += "\n\nIf you have already paid, please ignore this mail and send us the payment details so we can update our records."
    return subject, opener


# ── e-mail of each party ─────────────────────────────────────────────────

def email_for(book: Book, party: str, register_rows: list) -> str:
    """The address to write to: the one the owner gave before, else the latest enquiry from that customer in the register.
    "" when neither — the page asks once and remembers."""
    key = party_key(party)
    if book.emails.get(key):
        return book.emails[key]
    best, best_day = "", None
    for row in register_rows or []:
        address = (row.get("Email") or "").strip()
        name = party_key(row.get("Customer") or "")
        if not address or not name:
            continue
        if name == key or (min(len(name), len(key)) >= 6 and (name in key or key in name)):
            day = parse_date(row.get("Date received")) or date.min
            if best_day is None or day >= best_day:
                best, best_day = address, day
    return best


def clean_phone(text: str) -> str:
    """A WhatsApp number as digits with the country code ("919812345678"), or "" when it cannot be one. A 10-digit number is Indian."""
    raw = (text or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.startswith("00"):
        digits = digits[2:]
    elif not raw.startswith("+"):
        digits = digits.lstrip("0") if len(digits) > 10 else digits
        if len(digits) == 10:
            digits = "91" + digits
    if not 8 <= len(digits) <= 15 or (digits.startswith("91") and len(digits) == 12 and digits[2] not in "6789"):
        return ""
    return digits


def shown_phone(digits: str) -> str:
    """'+91 98123 45678' for an Indian mobile, '+<digits>' otherwise."""
    if len(digits) == 12 and digits.startswith("91"):
        return f"+91 {digits[2:7]} {digits[7:]}"
    return "+" + digits if digits else ""


def phone_for(book: Book, party: str, register_rows: list) -> str:
    """The customer's WhatsApp number: the one the owner gave, else the latest enquiry's phone in the register. "" when neither."""
    key = party_key(party)
    if book.phones.get(key):
        return book.phones[key]
    best, best_day = "", None
    for row in register_rows or []:
        number = clean_phone(row.get("Phone") or "")
        name = party_key(row.get("Customer") or "")
        if not number or not name:
            continue
        if name == key or (min(len(name), len(key)) >= 6 and (name in key or key in name)):
            day = parse_date(row.get("Date received")) or date.min
            if best_day is None or day >= best_day:
                best, best_day = number, day
    return best


def remember_phone(book: Book, party: str, number: str) -> None:
    key = party_key(party)
    book.phones[key] = number
    for inv in book.invoices:
        if party_key(inv.party) == key:
            inv.phone = number


def upi_link(vpa: str, name: str, amount: Decimal, note: str = "") -> str:
    """The UPI deep link (NPCI upi://pay) every UPI app reads; the same one the server's QR holds."""
    from urllib.parse import quote
    parts = [("pa", vpa.strip()), ("pn", (name or vpa).strip()), ("am", f"{amount:.2f}"), ("cu", "INR")]
    if note:
        parts.append(("tn", note.strip()))
    return "upi://pay?" + "&".join(f"{k}={quote(str(v), safe='@.-_')}" for k, v in parts)


def remember_email(book: Book, party: str, address: str) -> None:
    key = party_key(party)
    book.emails[key] = address.strip()
    for inv in book.invoices:
        if party_key(inv.party) == key:
            inv.email = address.strip()


# ── Tally's Bills Receivable ─────────────────────────────────────────────

@dataclass
class TallyBill:
    party: str
    ref_no: str
    date: date | None
    pending: Decimal
    due: date | None
    amount: Decimal | None = None          # "Opening Amount" when the export has it

    @property
    def key(self) -> str:
        return party_key(self.party) + "|" + ref_key(self.ref_no)


# Header words, as Tally versions and people write them → our field.
_HEADERS = {
    "date": "date", "billdate": "date", "invoicedate": "date", "voucherdate": "date",
    "refno": "ref", "ref": "ref", "reference": "ref", "referenceno": "ref", "billno": "ref", "billref": "ref",
    "invoiceno": "ref", "vchno": "ref", "voucherno": "ref", "billname": "ref",
    "partysname": "party", "partyname": "party", "party": "party", "ledger": "party", "ledgername": "party",
    "customer": "party", "customername": "party", "particulars": "party", "name": "party",
    "pendingamount": "pending", "pending": "pending", "balance": "pending", "outstanding": "pending",
    "closingbalance": "pending", "amountdue": "pending", "pendingbalance": "pending",
    "openingamount": "amount", "billamount": "amount", "originalamount": "amount", "invoiceamount": "amount",
    "dueon": "due", "duedate": "due", "due": "due",
    "overduebydays": "overdue", "overdue": "overdue", "overduedays": "overdue", "daysoverdue": "overdue",
}
_SKIP_PARTY = re.compile(r"^(grand\s+)?total\b|^sub\s*total|^on\s+account|^\(.*\)$", re.I)


def _norm_header(cell) -> str:
    return re.sub(r"[^a-z]", "", str(cell or "").lower())


def _rows_of(path: str) -> list:
    """The file's cells as rows of values, from .xlsx or .csv."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        try:
            from openpyxl import load_workbook
        except ImportError as e:                              # pragma: no cover — openpyxl ships with Prism
            raise ReadError("Excel files need openpyxl, which is missing from this install.") from e
        try:
            book = load_workbook(path, read_only=True, data_only=True)
        except Exception as e:                                # noqa: BLE001 — any unreadable workbook
            raise ReadError(f"Could not open the Excel file ({e}).") from e
        try:
            sheet = book.worksheets[0]
            return [list(r) for r in sheet.iter_rows(values_only=True)]
        finally:
            book.close()
    if ext == ".xls":
        raise ReadError("This is the old .xls format. Open it in Excel, save it as .xlsx, and pick that.")
    if ext in (".csv", ".txt"):
        for enc in ("utf-8-sig", "cp1252"):
            try:
                with open(path, encoding=enc, newline="") as fh:
                    return [row for row in csv.reader(fh)]
            except UnicodeDecodeError:
                continue
    raise ReadError("Pick the Excel (.xlsx) or CSV file Tally exported.")


def read_tally(path: str) -> tuple[list, list]:
    """(bills, notes) from a Bills Receivable export. Handles the company/title lines Tally puts on top, Dr/Cr amounts, a
    two-line header, party names on a line of their own with the bills under them (the group layout), and Total lines.
    Credits (advances, Cr balances) are left out and counted in the notes."""
    rows = _rows_of(path)
    header_at, cols = -1, {}
    for i, row in enumerate(rows[:40]):
        found = {}
        for j, cell in enumerate(row):
            name = _HEADERS.get(_norm_header(cell))
            if name and name not in found:
                found[name] = j
        if "ref" in found and "pending" in found:
            header_at, cols = i, found
            break
        if "ref" in found or "pending" in found:          # a header split over two lines ("Pending" / "Amount")
            if i + 1 < len(rows):
                below = rows[i + 1]
                for j in range(max(len(row), len(below))):
                    top = row[j] if j < len(row) else ""
                    low = below[j] if j < len(below) else ""
                    name = _HEADERS.get(_norm_header(f"{top or ''}{low or ''}"))
                    if name and name not in found:
                        found[name] = j
                if "ref" in found and "pending" in found:
                    header_at, cols = i + 1, found
                    break
    if header_at < 0:
        raise ReadError("No 'Ref. No.' and 'Pending Amount' columns found. In Tally open Display More Reports → "
                        "Statements of Accounts → Outstandings → Receivables, export to Excel, and pick that file.")
    if "party" not in cols:
        raise ReadError("This export has no 'Party's Name' column — it looks like one customer's ledger. Export "
                        "Receivables (all parties) instead.")

    def cell(row, name):
        j = cols.get(name)
        return row[j] if j is not None and j < len(row) else None

    bills, credits, carried = [], 0, ""
    for row in rows[header_at + 1:]:
        if not any(str(c or "").strip() for c in row):
            continue
        party = str(cell(row, "party") or "").strip()
        ref = str(cell(row, "ref") or "").strip()
        pending_raw = cell(row, "pending")
        if party and _SKIP_PARTY.search(party):
            continue
        if ref and _SKIP_PARTY.search(ref):
            continue
        if party and not ref and not str(pending_raw or "").strip():
            carried = party                                   # a party heading; its bills follow
            continue
        if not party and not ref:
            continue                                          # a subtotal line under a party
        party = party or carried
        if not party or not ref:
            continue
        pending = money(pending_raw)
        if pending <= 0:
            credits += 1 if pending < 0 else 0
            continue
        amount = money(cell(row, "amount")) if "amount" in cols else None
        due = parse_date(cell(row, "due"))
        day = parse_date(cell(row, "date"))
        if due is None and day is not None and "overdue" in cols:
            try:
                late = int(money(cell(row, "overdue")))
            except (ValueError, InvalidOperation):
                late = None
            if late is not None:
                due = date.today() - timedelta(days=late)
        bills.append(TallyBill(party=party, ref_no=ref, date=day, pending=pending, due=due,
                               amount=amount if amount and amount > 0 else None))
    notes = []
    if credits:
        notes.append(f"{credits} credit balance(s) (advances, credit notes) left out.")
    if not bills:
        raise ReadError("No unpaid bills found in this file.")
    return bills, notes


@dataclass
class ImportPlan:
    new: list = field(default_factory=list)          # TallyBill
    changed: list = field(default_factory=list)      # (Invoice, TallyBill)
    part_paid: list = field(default_factory=list)    # (Invoice, TallyBill) — pending went down
    gone: list = field(default_factory=list)         # Invoice from Tally, open, not in this export
    unchanged: int = 0


def plan_tally(book: Book, bills: list) -> ImportPlan:
    """What an import would do, before it does it — the page shows it and asks."""
    plan = ImportPlan()
    seen = set()
    for bill in bills:
        if bill.key in seen:
            continue
        seen.add(bill.key)
        inv = book.by_key(bill.key)
        if inv is None:
            plan.new.append(bill)
        elif bill.pending < inv.pending:
            plan.part_paid.append((inv, bill))
        elif (bill.pending != inv.pending or bill.due != inv.due or (bill.date and bill.date != inv.date)
              or inv.source != "tally"):
            plan.changed.append((inv, bill))
        else:
            plan.unchanged += 1
    plan.gone = [i for i in book.open_invoices() if i.source == "tally" and i.key not in seen]
    return plan


def apply_tally(book: Book, plan: ImportPlan, *, mark_gone_paid: bool, register_rows: list | None = None,
                today: date | None = None) -> None:
    """Carry out a plan. Tally's figures win; a drop in what is pending is recorded as a payment from Tally."""
    today = today or date.today()
    for bill in plan.new:
        inv = Invoice(party=bill.party, ref_no=bill.ref_no, amount=bill.amount or bill.pending, pending=bill.pending,
                      date=bill.date, due=bill.due, source="tally",
                      email=email_for(book, bill.party, register_rows or []),
                      phone=phone_for(book, bill.party, register_rows or []))
        if inv.amount > inv.pending:
            inv.payments.append({"on": "", "amount": str(inv.amount - inv.pending), "note": "Paid before import",
                                 "source": "tally"})
        inv.log("Imported from Tally", f"{rupees(inv.pending)} pending, due {shown_date(inv.due) or '—'}", today)
        book.invoices.append(inv)
    for inv, bill in plan.part_paid:
        record_payment(inv, inv.pending - bill.pending, today, "From Tally's outstanding", source="tally")
        _take_tally_figures(inv, bill, today)
    for inv, bill in plan.changed:
        _take_tally_figures(inv, bill, today)
    if mark_gone_paid:
        for inv in plan.gone:
            record_payment(inv, inv.pending, today, "No longer in Tally's outstanding", source="tally")


def _take_tally_figures(inv: Invoice, bill: TallyBill, today: date) -> None:
    changed = []
    if bill.pending != inv.pending:
        changed.append(f"pending {rupees(inv.pending)} → {rupees(bill.pending)}")
        if bill.pending > inv.amount:
            inv.amount = bill.pending
        inv.pending = bill.pending
        inv.paid_on = None
    if bill.due and bill.due != inv.due:
        changed.append(f"due {shown_date(inv.due) or '—'} → {shown_date(bill.due)}")
        inv.due = bill.due
    if bill.date and bill.date != inv.date:
        inv.date = bill.date
    if bill.amount and bill.amount != inv.amount:
        inv.amount = bill.amount
    if inv.source != "tally":
        inv.source = "tally"
        changed.append("now follows Tally")
    if changed:
        inv.log("Updated from Tally", ", ".join(changed), today)


# ── statement of account ─────────────────────────────────────────────────

def _esc(text) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def statement_html(book: Book, party: str, today: date, settings: dict | None = None) -> str:
    """One customer's open invoices and what was received against them, for a PDF the reminder can carry."""
    settings = settings or {}
    key = party_key(party)
    mine = [i for i in book.invoices if party_key(i.party) == key and (i.is_open or i.payments)]
    open_ones = sorted([i for i in mine if i.is_open], key=lambda i: (i.date or date.min, i.ref_no))
    company = settings.get("company", "") or ""
    profile = settings.get("profile") or {}
    rows = []
    total = Decimal("0")
    for inv in open_ones:
        total += inv.pending
        late = inv.days_late(today)
        rows.append(
            f"<tr><td>{_esc(shown_date(inv.date))}</td><td>{_esc(inv.ref_no)}</td>"
            f"<td align='right'>{_esc(rupees(inv.amount))}</td>"
            f"<td align='right'>{_esc(rupees(inv.amount - inv.pending))}</td>"
            f"<td align='right'>{_esc(rupees(inv.pending))}</td><td>{_esc(shown_date(inv.due))}</td>"
            f"<td align='right'>{late if late > 0 else ''}</td></tr>")
    paid_rows = []
    for inv in mine:
        for p in inv.payments:
            if p.get("on"):
                paid_rows.append((p["on"], inv.ref_no, money(p.get("amount")), p.get("note", "")))
    paid_rows.sort()
    received = "".join(
        f"<tr><td>{_esc(shown_date(parse_date(on)))}</td><td>{_esc(ref)}</td><td align='right'>{_esc(rupees(amt))}</td>"
        f"<td>{_esc(note)}</td></tr>" for on, ref, amt, note in paid_rows[-15:])
    how = payment_details(settings).replace("\n", "<br>")
    head = f"<p style='font-size:14pt'><b>{_esc(company)}</b></p>" if company else ""
    if (profile.get("address") or "").strip():
        head += f"<p>{_esc(profile['address']).replace(chr(10), '<br>')}</p>"
    if (profile.get("gstin") or "").strip():
        head += f"<p>GSTIN: {_esc(profile['gstin'])}</p>"
    style = ("<style>body{font-family:'Segoe UI',Arial;font-size:9.5pt} table{border-collapse:collapse;width:100%}"
             "th,td{border:1px solid #999;padding:4px 6px} th{background:#eee;text-align:left}</style>")
    return (
        f"<html><head>{style}</head><body>{head}"
        f"<p style='font-size:13pt'><b>Statement of account</b></p>"
        f"<p>To: <b>{_esc(party)}</b><br>As on {_esc(shown_date(today))}</p>"
        "<table><tr><th>Invoice date</th><th>Invoice no</th><th>Billed</th><th>Received</th><th>Pending</th>"
        "<th>Due on</th><th>Days overdue</th></tr>"
        + ("".join(rows) or "<tr><td colspan='7'>Nothing pending.</td></tr>")
        + f"<tr><td colspan='4' align='right'><b>Total pending</b></td><td align='right'><b>{_esc(rupees(total))}</b>"
          "</td><td colspan='2'></td></tr></table>"
        + (f"<p><b>Received</b></p><table><tr><th>Date</th><th>Invoice no</th><th>Amount</th><th>Note</th></tr>"
           f"{received}</table>" if received else "")
        + (f"<p><b>How to pay</b><br>{how}</p>" if how else "")
        + "<p>Please let us know of any difference within 7 days.</p></body></html>")
