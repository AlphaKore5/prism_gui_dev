"""
Inquiry — a file for the accountant

Pactle syncs orders and invoices with Tally (competitor gap G12, docs/INQUIRY_COMPETITOR_GAP.md). Prism does not write into anyone's Tally: a wrong voucher in
the books is worse than none, and nothing here could be checked against a real Tally. What it can do safely is hand the accountant what happened, in the columns
they key from:

  Sales orders         one row per confirmed order (Status "Converted"): date, party, the customer's PO number, our inquiry and quotation numbers, the order value
  Quotations sent      one row per quotation: date, party, quotation number, value, where it stands
  Invoices pending     from the invoices Prism keeps for payment reminders: party, bill no, date, due, billed, pending

Amounts are the ones in the register, which are the quotation's total INCLUDING GST: Prism does not split GST per order, so the accountant posts the split.
Dates are real Excel dates. Qt-free and engine-free.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from addons.inquiry import reports

NOTE = ("Amounts are as written in the Prism register: the quotation total including GST. Prism does not split GST, so the split is posted from the "
        "bill in your books. Nothing here was sent to Tally.")


def _party(row) -> str:
    return (row.get("Customer") or row.get("Email") or "").strip()


def sales_orders(rows: list) -> list:
    """[date, party, PO number, inquiry no, quotation no, order value] for each converted inquiry, oldest first (date = PO date, else quotation date, else received)."""
    out = []
    for r in rows:
        if r.get("Status") != reports.WON:
            continue
        when = reports.day(r.get("PO date")) or reports.day(r.get("Quotation date")) or reports.day(r.get("Date received"))
        out.append([when, _party(r), (r.get("PO number") or "").strip(), r.get("Inquiry no", ""), r.get("Quotation no", ""), reports._won_value(r)])
    out.sort(key=lambda x: (x[0] or date.max, x[3]))
    return out


def quotations_sent(rows: list) -> list:
    out = []
    for r in rows:
        if not reports._quoted(r):
            continue
        when = reports.day(r.get("Quotation date")) or reports.day(r.get("Date received"))
        out.append([when, _party(r), r.get("Quotation no", ""), r.get("Inquiry no", ""), reports.amount(r.get("Quotation value")), r.get("Status", "")])
    out.sort(key=lambda x: (x[0] or date.max, x[3]))
    return out


def invoices_pending(book) -> list:
    out = []
    for inv in getattr(book, "invoices", None) or []:
        if Decimal(inv.pending) > 0:
            out.append([inv.date, inv.party, inv.ref_no, inv.due, Decimal(inv.amount), Decimal(inv.pending)])
    out.sort(key=lambda x: (x[3] or date.max, x[1].lower()))
    return out


SHEETS = [("Sales orders", ["Date", "Party name", "Customer PO no", "Inquiry no", "Quotation no", "Order value (incl. GST)"], (0,), (5,)),
          ("Quotations sent", ["Date", "Party name", "Quotation no", "Inquiry no", "Quotation value (incl. GST)", "Status"], (0,), (4,)),
          ("Invoices pending", ["Bill date", "Party name", "Bill no", "Due on", "Billed", "Pending"], (0, 3), (4, 5))]


def to_excel(rows: list, book, path: str, key: str = "all", today: date | None = None) -> str:
    """The three sheets for the period `key` (reports.PERIODS), plus a note sheet. Invoices are not filtered by period: what is pending is pending."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    scoped = reports.in_period(rows, key, today or date.today())
    data = {"Sales orders": sales_orders(scoped), "Quotations sent": quotations_sent(scoped), "Invoices pending": invoices_pending(book)}
    wb = Workbook()
    wb.remove(wb.active)
    for title, headers, date_cols, money_cols in SHEETS:
        ws = wb.create_sheet(title)
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for entry in data[title]:
            ws.append([float(v) if isinstance(v, Decimal) else v for v in entry])
        for r in range(2, ws.max_row + 1):
            for c in date_cols:
                ws.cell(row=r, column=c + 1).number_format = "dd-mm-yyyy"
            for c in money_cols:
                ws.cell(row=r, column=c + 1).number_format = "#,##0.00"
        for i, header in enumerate(headers):
            width = max([len(header)] + [len(str(e[i])) for e in data[title] if e[i] is not None] + [10])
            ws.column_dimensions[ws.cell(row=1, column=i + 1).column_letter].width = min(44, width + 2)
    note = wb.create_sheet("Read me")
    note["A1"] = NOTE
    wb.save(path)
    return path
