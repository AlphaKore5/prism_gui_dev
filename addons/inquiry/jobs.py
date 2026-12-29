"""What Inquiry can send for the owner, and doing it once they say yes.

Three jobs: a quotation for an enquiry that names rate-list codes, a follow-up
on a quiet quotation, and a reminder for an overdue bill.

`proposals` only reads. `run` is called after the owner's yes, and checks again
before anything leaves: if the files have moved on since the owner looked (the
customer answered, the price changed, a reminder already went from the Inquiry
screen) nothing is sent.

How a run ends matters more than anything here (agentkit/ledger.py):
  · NotSent    nothing left, so it may be tried again
  · any other  we cannot tell, so it is never retried by itself
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta
from decimal import Decimal

import core_bridge as CB
import email_config
import i18n
import inquiry_config
from addons.inquiry import autoquote, customer_prices, guardrail, learning, payment_server, receivables
from addons.inquiry.service import followup, quote_by_code
from agentkit.contracts import Action, JobSpec, NotSent, Outcome, Proposal, Risk

SEND_QUOTE = "inquiry.send_quote"
FOLLOW_UP = "inquiry.follow_up"
PAYMENT_REMINDER = "inquiry.payment_reminder"

JOBS = {
    SEND_QUOTE: JobSpec(SEND_QUOTE, "Send a quotation", Risk.SEND),
    FOLLOW_UP: JobSpec(FOLLOW_UP, "Follow up on a quotation", Risk.SEND),
    PAYMENT_REMINDER: JobSpec(PAYMENT_REMINDER, "Send a payment reminder", Risk.SEND),
}

# From this many days late the Payments screen attaches a statement of account,
# which Prism Today cannot make yet, so those are left to that screen.
STATEMENT_FROM_DAYS = 15
# Never two reminders for one bill closer together than this.
REMINDER_GAP_DAYS = 3
# Nothing goes by itself unless every mailbox was read this recently: a reply
# or a "we have paid" may be sitting there unread.
MAIL_FRESH = timedelta(minutes=30)
# A payment reminder does not go by itself to someone who wrote this recently.
WROTE_LATELY_DAYS = 14

_mail_read: dict[str, datetime] = {}        # inquiry folder -> when, this run of Prism

# A failure that does not say whether the mail left.
_UNSURE = ("timed out", "timeout", "disconnected", "connection reset", "unexpectedly closed", "broken pipe")


def _settings(cfg: dict) -> dict:
    return inquiry_config.settings_of(cfg) or {}


def _folder(cfg: dict) -> str:
    return _settings(cfg).get("folder", "")


def _register_path(cfg: dict) -> str:
    return CB.get_mailflow().Paths(_folder(cfg)).register_csv


def _rows(cfg: dict) -> list:
    return CB.get_register().load(_register_path(cfg))


def _find(rows: list, number: str) -> dict | None:
    return CB.get_register().find(rows, number)


def _status(row: dict) -> str:
    return (row.get("Status") or "").strip() or CB.get_register().NEW


def _signature(cfg: dict) -> str:
    s = _settings(cfg)
    return s.get("signature", "") or s.get("company", "")


def _money(value: Decimal) -> str:
    return receivables.rupees(value)


def _rate_items(cfg: dict) -> list:
    path = _settings(cfg).get("rate_list", "")
    if not path or not os.path.exists(path):
        return []
    try:
        return CB.get_quoting().load_rates(path)
    except Exception:                                       # noqa: BLE001 — the Inquiry screen explains it
        return []


def missing(cfg: dict) -> tuple[str, ...]:
    """What must be set up before anything can be sent."""
    found = () if email_config.can_send(cfg) else (i18n.t("an e-mail account to send from"),)
    if not _signature(cfg):
        found += (i18n.t("your company name"),)
    return found


def rate_items(cfg: dict) -> list:
    return _rate_items(cfg)


def rows(cfg: dict) -> list:
    return _rows(cfg)


# ── whether it may go by itself ──────────────────────────────────────────

def _key(folder: str) -> str:
    return os.path.normcase(os.path.abspath(folder))


def mail_checked(folder: str, when: datetime | None = None) -> None:
    """The Inquiry screen has just read every mailbox without an error."""
    if folder:
        _mail_read[_key(folder)] = when or datetime.now()


def needs_mail(cfg: dict, now: datetime) -> bool:
    last = _mail_read.get(_key(_folder(cfg))) if _folder(cfg) else None
    return last is None or now - last > MAIL_FRESH


def taken(cfg: dict) -> dict:
    """Jobs something else is already doing by itself. Two senders would send
    twice."""
    settings = _settings(cfg)
    already = i18n.t("Email Inquiries already does this by itself. Switch it off there to let me.")
    found = {}
    if autoquote.enabled(cfg):
        found[SEND_QUOTE] = already
    if settings.get("auto_followup"):
        found[FOLLOW_UP] = already
    if payment_server.settings_of(settings)["server"]:
        found[PAYMENT_REMINDER] = i18n.t("Prism's server already sends these.")
    return found


def _written_since(entries: list, address: str, since: date) -> bool:
    wanted = address.strip().lower()
    for entry in entries:
        if (entry.get("from_addr") or "").strip().lower() != wanted:
            continue
        day = receivables.parse_date(str(entry.get("date") or "")[:10])
        if day is None or day >= since:         # a date that cannot be read counts as recent
            return True
    return False


def hold(cfg: dict, proposal: Proposal, now: datetime) -> str:
    """Why this one needs the owner although its job may go by itself."""
    action = proposal.action
    if action.job == SEND_QUOTE:
        big = guardrail.big_order(guardrail.of(cfg), action.amount)
        return i18n.t("the total is above the amount you asked to check before sending") if big else ""
    data = CB.get_worklist().load(_folder(cfg))
    heard = [e for kind in ("replies", "orders", "arrived") for e in data.get(kind, [])]
    if action.job == FOLLOW_UP:
        row = _find(_rows(cfg), action.payload["inquiry"]) or {}
        since = receivables.parse_date(row.get("Last contact") or row.get("Quotation date") or "") or date.min
        number = action.payload["inquiry"]
        waiting = [e for kind in ("replies", "orders") for e in CB.get_worklist().pending(data, kind)]
        if any(e.get("inquiry_no") == number for e in waiting):
            return i18n.t("They have written to you. Read it first.")
    else:
        since = now.date() - timedelta(days=WROTE_LATELY_DAYS)
    if _written_since(heard, proposal.to, since):
        return i18n.t("They have written to you. Read it first.")
    return ""


def new_recipients(cfg: dict, action: Action) -> tuple[str, ...]:
    """Addresses nothing has ever been sent to, as far as Inquiry's files know."""
    known = {(e.get("to") or "").strip().lower() for e in CB.get_worklist().load(_folder(cfg)).get("sent", [])}
    known |= {(r.get("Email") or "").strip().lower() for r in _rows(cfg) if (r.get("Quotation no") or "").strip()}
    try:
        book = receivables.load(_folder(cfg))
        known |= {(i.email or "").strip().lower() for i in book.invoices if i.reminders}
    except receivables.ReadError:
        pass                    # fewer known addresses only means asking more
    return tuple(a for a in action.recipients if a.strip().lower() not in known)


# ── what is ready ────────────────────────────────────────────────────────

def _quote_for(cfg: dict, row: dict, rows: list, items: list):
    """The quotation the rate list, or a price the owner has told Prism, gives
    this enquiry. None when a person has to work it out."""
    plan = autoquote.plan(row, items, rules=customer_prices.load(_folder(cfg)))
    if not plan.requests:                       # the rate list says nothing about it
        line = learning.quote_line(cfg, row)
        if line is not None:
            plan = autoquote.Plan(lines=[line])
    if not plan.ok or not row.get("Email"):
        return None, None
    quote = autoquote.build_quotation(cfg, row, rows, plan.lines, autoquote.numbers_in_use(_folder(cfg)))
    quote_by_code.dress(cfg, row, quote, [r.item for r in plan.requests], _folder(cfg))
    return plan, quote


def _quotes(cfg: dict, rows: list) -> list[Proposal]:
    items = _rate_items(cfg)
    found = []
    for row in reversed(rows):
        if _status(row) != CB.get_register().NEW or (row.get("Quotation no") or "").strip():
            continue
        plan, quote = _quote_for(cfg, row, rows, items)
        if quote is None:
            continue
        told = tuple(learning.price_key(line.description) for line in plan.lines if line.basis == "your price")
        number, who = row.get("Inquiry no", ""), row.get("Customer") or row.get("Email", "")
        total = Decimal(str(quote.total))
        subject, body = autoquote.covering_mail(quote, _settings(cfg))
        found.append(Proposal(
            Action(SEND_QUOTE, f"quote:{number}",
                   i18n.t("Send {who} their quotation, {money}").replace("{who}", who)
                   .replace("{money}", _money(total)),
                   amount=total, recipients=(row.get("Email", ""),), facts_used=told,
                   payload={"inquiry": number, "total": str(total)}),
            "quotes", "inquiry:" + number, row.get("Email", ""), subject, body,
            i18n.t("The quotation goes with it.")))
    return found


def _follow_ups(cfg: dict, rows: list) -> list[Proposal]:
    found = []
    for row in followup.due_rows(_settings(cfg), rows):
        if not row.get("Email") or not learning.may_remind(cfg, row.get("Customer", "")):
            continue
        number, who = row.get("Inquiry no", ""), row.get("Customer") or row.get("Email", "")
        attempt = _count(row.get("Reminders sent")) + 1
        subject, body = followup.reminder_words(_settings(cfg), row)
        found.append(Proposal(
            Action(FOLLOW_UP, f"followup:{number}:{attempt}",
                   i18n.t("Follow up with {who}").replace("{who}", who),
                   recipients=(row.get("Email", ""),),
                   payload={"inquiry": number, "attempt": attempt, "subject": subject, "body": body}),
            "quotes", "inquiry:" + number, row.get("Email", ""), subject, body))
    return found


def _count(value) -> int:
    try:
        return int(str(value or "0").strip() or 0)
    except ValueError:
        return 0


def _reminder_for(cfg: dict, invoice, today: date) -> tuple[str, str]:
    subject, opener = receivables.reminder(invoice, today, _settings(cfg))
    body = (i18n.t("Dear Sir,\n\n{opener}\n\nRegards,\n{signature}")
            .replace("{opener}", opener).replace("{signature}", _signature(cfg)))
    return subject, body


def _may_remind(invoice, today: date) -> bool:
    if receivables.can_remind(invoice, today) or invoice.replied:
        return False
    if not 0 < invoice.days_late(today) < STATEMENT_FROM_DAYS:
        return False
    last = invoice.last_reminded
    return last is None or (today - last).days >= REMINDER_GAP_DAYS


def _payment_reminders(cfg: dict, rows: list, today: date) -> list[Proposal]:
    # With reminders switched to Prism's server, the server sends them: offering
    # them here too would send two.
    if payment_server.settings_of(_settings(cfg))["server"]:
        return []
    book = receivables.load(_folder(cfg))
    found = []
    for invoice in sorted(book.open_invoices(), key=lambda i: i.days_late(today), reverse=True):
        if not _may_remind(invoice, today) or not learning.may_remind(cfg, invoice.party):
            continue
        to = invoice.email or receivables.email_for(book, invoice.party, rows)
        if not to:
            continue
        attempt = invoice.reminders + 1
        subject, body = _reminder_for(cfg, invoice, today)
        found.append(Proposal(
            Action(PAYMENT_REMINDER, f"payment:{invoice.id}:{attempt}",
                   i18n.t("Remind {who} about {money}").replace("{who}", invoice.party)
                   .replace("{money}", _money(invoice.pending)),
                   recipients=(to,),
                   payload={"invoice": invoice.id, "attempt": attempt, "pending": str(invoice.pending),
                            "to": to, "subject": subject, "body": body}),
            "payments", "invoice:" + invoice.id, to, subject, body))
    return found


def proposals(cfg: dict, today: date) -> list[Proposal]:
    """Everything that could go now. Reads only. A file that cannot be read
    means nothing is offered from it: the page itself says what is wrong."""
    if not _folder(cfg):
        return []
    try:
        rows = _rows(cfg)
    except Exception:                                       # noqa: BLE001
        return []
    found = _quotes(cfg, rows) + _follow_ups(cfg, rows)
    try:
        found += _payment_reminders(cfg, rows, today)
    except receivables.ReadError:
        pass
    return found


# ── doing it, after the owner's yes ──────────────────────────────────────

def deliver(cfg: dict, recipients: list, subject: str, body: str, files: list) -> tuple[list, list]:
    """The one place a mail leaves from: (sent, [(address, why not)])."""
    return CB.mailer.send_bulk(cfg, recipients, subject, body, files)


def _send(cfg: dict, recipients: list, subject: str, body: str, files: list) -> None:
    try:
        sent, failed = deliver(cfg, recipients, subject, body, files)
    except Exception as e:                                  # noqa: BLE001
        if any(word in str(e).lower() for word in _UNSURE):
            raise
        raise NotSent(str(e)) from e
    if failed:
        why = str(failed[0][1])
        if any(word in why.lower() for word in _UNSURE):
            raise RuntimeError(why)
        raise NotSent(why)
    if not sent:
        raise NotSent(i18n.t("Nothing was sent."))


def _sending_cfg(cfg: dict) -> dict:
    if not email_config.can_send(cfg):
        raise NotSent(i18n.t("There is no e-mail account to send from."))
    return email_config.cfg_for_sender(cfg, email_config.default_sender(cfg))


def _changed(why: str) -> NotSent:
    return NotSent(why + " " + i18n.t("Nothing was sent."))


def _save_rows(cfg: dict, rows: list, seen: set) -> None:
    CB.get_register().save_merged(rows, _register_path(cfg), seen)


def run(cfg: dict, action: Action, today: date | None = None) -> Outcome:
    today = today or date.today()
    return {SEND_QUOTE: _run_quote, FOLLOW_UP: _run_follow_up,
            PAYMENT_REMINDER: _run_payment}[action.job](cfg, action, today)


def _run_quote(cfg: dict, action: Action, today: date) -> Outcome:
    register = CB.get_register()
    rows = _rows(cfg)
    seen = register.row_keys(rows)
    row = _find(rows, action.payload["inquiry"])
    if row is None or _status(row) != register.NEW or (row.get("Quotation no") or "").strip():
        raise _changed(i18n.t("This enquiry has been dealt with since you saw it."))
    plan, quote = _quote_for(cfg, row, rows, _rate_items(cfg))
    if quote is None or Decimal(str(quote.total)) != Decimal(str(action.payload["total"])):
        raise _changed(i18n.t("The price has changed since you saw it."))
    _sending_cfg(cfg)                                       # before any file is written
    settings = _settings(cfg)
    try:
        quote, written, pdf = quote_by_code.write(cfg, settings, row, plan, rows, _folder(cfg), _folder(cfg),
                                                  approved=True)      # hold() keeps a big one for the owner's own yes
        mail = quote_by_code.mail_for(cfg, settings, row, quote, written, pdf)
    except Exception as e:                                  # noqa: BLE001 — nothing has been sent yet
        raise NotSent(str(e)) from e
    _send(mail.cfg, mail.recipients, mail.subject, mail.body, mail.files)
    # It has gone. Writing it down must not turn that into "failed".
    register.mark_quoted(row, quote.number, quote.total)
    _after_sending(lambda: _save_rows(cfg, rows, seen),
                   lambda: followup.log_sent(_folder(cfg), "quotation", row, mail.subject, mail.body))
    return Outcome.DONE


def _run_follow_up(cfg: dict, action: Action, today: date) -> Outcome:
    register = CB.get_register()
    rows = _rows(cfg)
    seen = register.row_keys(rows)
    row = _find(rows, action.payload["inquiry"])
    if row is None or _status(row) not in (register.QUOTED, register.FOLLOWING_UP):
        raise _changed(i18n.t("They have answered since you saw this."))
    if _count(row.get("Reminders sent")) + 1 != action.payload["attempt"]:
        raise _changed(i18n.t("A reminder has already gone."))
    if not learning.may_remind(cfg, row.get("Customer", "")):
        raise _changed(i18n.t("You told me never to remind them."))
    _send(_sending_cfg(cfg), [{"email": row.get("Email", ""), "name": row.get("Contact person", "")}],
          action.payload["subject"], action.payload["body"], [])

    def write_down():
        followup.count_reminder(rows, row)
        _save_rows(cfg, rows, seen)

    _after_sending(write_down, lambda: followup.log_sent(
        _folder(cfg), "reminder", row, action.payload["subject"], action.payload["body"]))
    return Outcome.DONE


def _run_payment(cfg: dict, action: Action, today: date) -> Outcome:
    book = receivables.load(_folder(cfg))
    invoice = book.find(action.payload["invoice"])
    if (invoice is None or receivables.can_remind(invoice, today) or invoice.replied
            or str(invoice.pending) != action.payload["pending"]):
        raise _changed(i18n.t("This bill has changed since you saw it."))
    if invoice.reminders + 1 != action.payload["attempt"]:
        raise _changed(i18n.t("A reminder has already gone."))
    if not learning.may_remind(cfg, invoice.party):
        raise _changed(i18n.t("You told me never to remind them."))
    to, subject = action.payload["to"], action.payload["subject"]
    _send(_sending_cfg(cfg), [{"email": to, "name": ""}], subject, action.payload["body"], [])

    def write_down():
        again = receivables.load(_folder(cfg))              # as it is now, not as it was before sending
        found = again.find(invoice.id)
        if found is not None:
            receivables.note_reminded(found, subject, today)
            receivables.save(_folder(cfg), again)

    row = {"Email": to, "Customer": invoice.party, "Inquiry no": invoice.inquiry_no,
           "Folder": os.path.join(_folder(cfg), "payments")}
    _after_sending(write_down,
                   lambda: followup.log_sent(_folder(cfg), "payment", row, subject, action.payload["body"]))
    return Outcome.DONE


def _after_sending(*steps) -> None:
    """Record what happened. A file that is open in Excel right now must not
    make a mail that has left look as if it had not: the ledger already stops
    it going twice."""
    for step in steps:
        try:
            step()
        except Exception as e:                              # noqa: BLE001
            logging.getLogger("prism.today").warning("Sent, but could not write it down: %s", e)
