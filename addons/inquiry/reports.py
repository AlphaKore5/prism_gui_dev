"""
Inquiry — what the register says about the business

Setell calls it pricing memory and shows what wins and what loses; Pactle and Tally show who pays late (competitor gap G15, docs/INQUIRY_COMPETITOR_GAP.md).
Prism already holds the facts, one row per inquiry plus the invoices; this only adds them up, never changing anything:

  Overview · By customer · By person (when a team is set) · Why we lost · Waiting longest · Who pays late (when invoices are kept)

Definitions, so the numbers can be argued with: WON is Status "Converted" and LOST is "Not converted"; the win rate counts only inquiries that are decided
(won ÷ (won + lost)), because an open one is neither; a quotation's value is the register's Quotation value, an order's the Order value (the quotation's when
no order value was written). Days to quote is Quotation date − Date received. A date that cannot be read leaves that row out of that average, not out of the
counts. Qt-free and engine-free; `period()` filters on Date received.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from addons.inquiry import team

WON, LOST = "Converted", "Not converted"
QUOTED_STATUSES = ("Quoted", "Following up", "Negotiating", "Accepted", "Converted")
_DATES = ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y")
PERIODS = [("all", "All time"), ("fy", "This financial year"), ("90", "Last 90 days"), ("30", "Last 30 days")]
WAITING_TOP = 20


def day(text) -> date | None:
    text = str(text or "").strip()
    for fmt in _DATES:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def amount(text) -> Decimal:
    cleaned = re.sub(r"[^\d.\-]", "", str(text or "").replace(",", ""))
    try:
        return Decimal(cleaned) if cleaned not in ("", "-", ".") else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def period_start(key: str, today: date) -> date | None:
    if key == "fy":
        return date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    if key in ("90", "30"):
        return today - timedelta(days=int(key))
    return None


def in_period(rows: list, key: str, today: date) -> list:
    """Rows received on or after the period's start (rows with no readable date count as in, so nothing silently vanishes)."""
    start = period_start(key, today)
    if start is None:
        return list(rows)
    out = []
    for row in rows:
        received = day(row.get("Date received"))
        if received is None or received >= start:
            out.append(row)
    return out


@dataclass
class Table:
    title: str
    headers: list
    rows: list = field(default_factory=list)
    money_columns: tuple = ()
    percent_columns: tuple = ()
    note: str = ""


def _won_value(row) -> Decimal:
    return amount(row.get("Order value")) or amount(row.get("Quotation value"))


def _quoted(row) -> bool:
    """A quotation exists for it: a number, a date or a value written, or a status that only follows a quotation."""
    return (bool((row.get("Quotation no") or "").strip()) or bool((row.get("Quotation date") or "").strip())
            or amount(row.get("Quotation value")) > 0 or (row.get("Status") or "") in QUOTED_STATUSES)


def _rate(won: int, lost: int):
    return None if won + lost == 0 else Decimal(won) / Decimal(won + lost)


def _avg(values: list):
    return None if not values else Decimal(sum(values)) / Decimal(len(values))


def _days_to_quote(row):
    received, quoted = day(row.get("Date received")), day(row.get("Quotation date"))
    if received is None or quoted is None or quoted < received:
        return None
    return (quoted - received).days


def _group(rows: list, keyer) -> dict:
    out: dict = {}
    for row in rows:
        out.setdefault(keyer(row), []).append(row)
    return out


def _figures(rows: list) -> tuple:
    won = [r for r in rows if r.get("Status") == WON]
    lost = [r for r in rows if r.get("Status") == LOST]
    quoted = [r for r in rows if _quoted(r)]
    speeds = [d for d in (_days_to_quote(r) for r in quoted) if d is not None]
    return won, lost, quoted, speeds


def overview(rows: list) -> Table:
    won, lost, quoted, speeds = _figures(rows)
    rate = _rate(len(won), len(lost))
    t = Table("Overview", ["Figure", "Value"], money_columns=(), note="Win rate counts decided inquiries only: won ÷ (won + lost).")
    t.rows = [["Inquiries", len(rows)], ["Quoted", len(quoted)], ["Won", len(won)], ["Lost", len(lost)],
              ["Still open", len(rows) - len(won) - len(lost)], ["Win rate", rate if rate is not None else ""],
              ["Quoted value", sum((amount(r.get("Quotation value")) for r in quoted), Decimal(0))],
              ["Won value", sum((_won_value(r) for r in won), Decimal(0))],
              ["Average days to quote", round(_avg(speeds), 1) if speeds else ""]]
    return t


def by_customer(rows: list) -> Table:
    t = Table("By customer", ["Customer", "Inquiries", "Quoted", "Won", "Lost", "Win rate", "Quoted value", "Won value", "Avg days to quote"],
              money_columns=(6, 7), percent_columns=(5,))
    for name, group in _group(rows, lambda r: (r.get("Customer") or r.get("Email") or "(no name)").strip()).items():
        won, lost, quoted, speeds = _figures(group)
        rate = _rate(len(won), len(lost))
        t.rows.append([name, len(group), len(quoted), len(won), len(lost), rate if rate is not None else "",
                       sum((amount(r.get("Quotation value")) for r in quoted), Decimal(0)),
                       sum((_won_value(r) for r in won), Decimal(0)), round(_avg(speeds), 1) if speeds else ""])
    t.rows.sort(key=lambda r: (-r[7], -r[1], r[0].lower()))
    return t


def by_person(rows: list, cfg: dict | None = None) -> Table | None:
    """Only when a team is set or any inquiry has been given to someone."""
    if not team.on(cfg) and not any(team.of(r) for r in rows):
        return None
    t = Table("By person", ["Person", "Inquiries", "Quoted", "Won", "Lost", "Win rate", "Won value"], money_columns=(6,), percent_columns=(5,))
    names = {n.lower(): n for n in team.members(cfg)}
    groups = _group(rows, lambda r: team.of(r) or "(not given to anyone)")
    for name in list(names.values()) + [n for n in groups if n.lower() not in names]:
        group = groups.get(name, [])
        won, lost, quoted, _s = _figures(group)
        rate = _rate(len(won), len(lost))
        t.rows.append([name, len(group), len(quoted), len(won), len(lost), rate if rate is not None else "",
                       sum((_won_value(r) for r in won), Decimal(0))])
    t.rows.sort(key=lambda r: (-r[6], -r[1], r[0].lower()))
    return t


def why_lost(rows: list) -> Table:
    t = Table("Why we lost", ["Reason", "Count", "Quoted value"], money_columns=(2,))
    for reason, group in _group([r for r in rows if r.get("Status") == LOST],
                                lambda r: (r.get("Reason if lost") or "(no reason written)").strip()).items():
        t.rows.append([reason, len(group), sum((amount(r.get("Quotation value")) for r in group), Decimal(0))])
    t.rows.sort(key=lambda r: (-r[1], r[0].lower()))
    return t


def waiting_longest(rows: list, today: date) -> Table:
    """Open inquiries with no quotation yet, oldest first — the ones a customer is waiting on."""
    t = Table("Waiting longest", ["Inquiry", "Customer", "What they asked", "Days waiting"], note="Inquiries with no quotation yet, oldest first.")
    waiting = []
    for row in rows:
        if row.get("Status") in (WON, LOST) or _quoted(row):
            continue
        received = day(row.get("Date received"))
        if received is None:
            continue
        waiting.append([row.get("Inquiry no", ""), row.get("Customer") or row.get("Email", ""), (row.get("Product asked") or "")[:80],
                        max(0, (today - received).days)])
    waiting.sort(key=lambda r: (-r[3], r[0]))
    t.rows = waiting[:WAITING_TOP]
    return t


def who_pays_late(book, today: date) -> Table | None:
    """From the invoices Prism keeps (receivables.py): how long each customer takes to pay and what is owed now. None with no invoices."""
    invoices = list(getattr(book, "invoices", None) or [])
    if not invoices:
        return None
    t = Table("Who pays late", ["Customer", "Invoices", "Paid", "Avg days to pay", "Owed now", "Overdue now"], money_columns=(4, 5))
    for name, group in _group(invoices, lambda i: i.party.strip() or "(no name)").items():
        paid = [i for i in group if i.paid_on and i.date]
        speeds = [(i.paid_on - i.date).days for i in paid if i.paid_on >= i.date]
        owed = sum((Decimal(i.pending) for i in group if Decimal(i.pending) > 0), Decimal(0))
        overdue = sum((Decimal(i.pending) for i in group if Decimal(i.pending) > 0 and i.due and i.due < today), Decimal(0))
        t.rows.append([name, len(group), len(paid), round(_avg(speeds), 1) if speeds else "", owed, overdue])
    t.rows.sort(key=lambda r: (-r[5], -r[4], r[0].lower()))
    return t


def build(rows: list, *, cfg: dict | None = None, book=None, key: str = "all", today: date | None = None) -> list:
    """Every table that applies, for the period `key` (PERIODS). Invoices are not filtered by period: money owed is owed."""
    today = today or date.today()
    scoped = in_period(rows, key, today)
    tables = [overview(scoped), by_customer(scoped), by_person(scoped, cfg), why_lost(scoped), waiting_longest(scoped, today), who_pays_late(book, today)]
    return [t for t in tables if t is not None]


def to_excel(tables: list, path: str) -> str:
    """One sheet per table: bold header, money as numbers in the Indian rupee format, rates as percentages."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    for t in tables:
        ws = wb.create_sheet(t.title[:31])
        ws.append(t.headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for row in t.rows:
            ws.append([float(v) if isinstance(v, Decimal) and i not in t.percent_columns and i not in t.money_columns
                       else float(v) if isinstance(v, Decimal) else v for i, v in enumerate(row)])
        for r in range(2, ws.max_row + 1):
            for i in t.money_columns:
                ws.cell(row=r, column=i + 1).number_format = "#,##0.00"
            for i in t.percent_columns:
                ws.cell(row=r, column=i + 1).number_format = "0%"
        if t.title == "Overview":
            for r in range(2, ws.max_row + 1):
                label = ws.cell(row=r, column=1).value
                ws.cell(row=r, column=2).number_format = "0%" if label == "Win rate" else "#,##0.00" if "value" in str(label).lower() else "General"
        for i, header in enumerate(t.headers):
            width = max([len(str(header))] + [len(str(r[i])) for r in t.rows if i < len(r)] + [8])
            ws.column_dimensions[ws.cell(row=1, column=i + 1).column_letter].width = min(48, width + 2)
        if t.note:
            ws.cell(row=ws.max_row + 2, column=1, value=t.note).font = Font(italic=True)
    if not wb.sheetnames:
        wb.create_sheet("Overview")
    wb.save(path)
    return path
