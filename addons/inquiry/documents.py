"""
The files the inquiry screen hands to other people
──────────────────────────────────────────────────
[3] "Proper formatting and saving of files". What a customer received was a
bare CSV (raw 1100000.00, no letterhead) and a fixed-width text table that
falls apart in Gmail and Outlook, which use proportional fonts. What the
owner opened in Excel was a CSV whose dd-mm-yyyy dates Excel re-reads by the
machine's locale. This module makes the two documents properly:

  · quotation_pdf()   — the quotation as an A4 PDF on the company's name,
                        ₹ in lakh grouping, an aligned table. Qt draws it
                        (QTextDocument + QPdfWriter), so nothing new has to
                        be installed or bundled on Windows or macOS.
  · register_xlsx()   — the register as an Excel workbook with real dates,
                        phone numbers kept as text, money as numbers.
                        openpyxl is already a dependency and in every build
                        (requirements.txt, packaging/prism.spec).

The CSV files stay as they are: the register CSV is the book Prism reads
back, and the quotation CSV is what "Write a reply to win them back" reads
the sent figures from. These are the copies for people.
"""
from __future__ import annotations

import html
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import core_bridge as CB
import i18n
from addons.inquiry import profile as P


def _money(value) -> str:
    return "₹ " + CB.get_quoting().indian_currency(value)


def quotation_html(quote, settings: dict) -> str:
    """The quotation as one HTML page, every customer-supplied word escaped.

    Kept to the subset QTextDocument draws faithfully: tables with cell padding, inline colours, no CSS layout.

    ONE layout, the full Indian one (full_quotation_html), for every business (23-Dec-2026, the owner: "the quotation on the right is the format we need
    to generate, not the way it generates currently"). Until then a business that had not filled in Setup → Quotation details got a bare table without
    HSN, tax by code, amount in words or terms. Now the details that are set are printed and the ones that are not are left out; a sent quotation never carries a
    blank or a placeholder."""
    return full_quotation_html(quote, settings or {})


def _words(value) -> str:
    try:
        return CB.get_boq_price().amount_in_words(value)
    except Exception:                                   # noqa: BLE001 — the words are a courtesy; the figure is printed anyway
        return ""


# A detail the quotation needs that the owner has not given yet: in the setup preview it is drawn as a marked blank, so the owner sees
# what is missing and where it would print. On a quotation that is sent, a missing detail is simply not printed.
_BLANK = ('<span style="background-color:#fef3c7; color:#92400e; border:1px dashed #d97706; font-style:italic;">'
          '&nbsp;{}&nbsp;</span>')

# (profile key, what the owner calls it): the details the full layout prints, in the order the setup form asks for them.
NEEDED = (("address", "Address"), ("gstin", "GSTIN"), ("state", "State"), ("pan", "PAN"), ("bank_name", "Bank name"),
          ("account_no", "Account number"), ("ifsc", "IFSC"), ("upi_id", "UPI ID"), ("prepared_by", "Prepared by"),
          ("terms_text", "Terms & conditions"), ("jurisdiction", "Jurisdiction"))


def missing(settings: dict) -> list:
    """[(profile key, label)] of the details the full quotation would print that are still empty, plus the company name."""
    prof = P.of(settings)
    out = [("company", "Company name")] if not (settings.get("company") or "").strip() else []
    return out + [(k, label) for k, label in NEEDED if not str(prof.get(k) or "").strip()]


def sample_quote(settings: dict):
    """The quotation the setup preview draws: two sample items and a sample buyer in the owner's own state, under the owner's own
    terms, numbered like their first quotation of the year."""
    from decimal import Decimal
    from addons.inquiry import autoquote
    quoting = CB.get_quoting()
    lines = [quoting.QuoteLine(i18n.t("SS Locker (4 Comp)") + "\n" + i18n.t("SS 304, 18 gauge · Make: in-house"),
                               Decimal(10), "nos", Decimal("14500"), "9403"),
             quoting.QuoteLine(i18n.t("SS Lab Modular (L shape)") + "\n" + i18n.t("SS 304, with plinth"),
                               Decimal(13), "nos", Decimal("19700"), "9403")]
    quote = autoquote.build_quotation({"inquiry": settings}, {"Customer": i18n.t("Sample Buyer Pvt. Ltd."),
                                                              "Contact person": i18n.t("Mr. Rakesh Mehta (Purchase)"),
                                                              "Inquiry no": "INQ/26-27/0019"}, [], lines)
    quote.buyer_state = (P.of(settings).get("state") or "").strip()
    quote.buyer_address = i18n.t("Sample Buyer Pvt. Ltd. address line\nCity - 000000")
    quote.enquiry_date = quote.date
    return quote


def _inr_words(value) -> str:
    """"INR Two Lakh Thirty One Thousand Two Hundred Twenty One Only", as Tally prints it (Indian grouping; paise only when there are any)."""
    raw = _words(value)
    if not raw:
        return ""
    body = raw[len("Rupees "):] if raw.startswith("Rupees ") else raw
    body = body.removesuffix(" only")
    paise = ""
    m = re.search(r" and ([\w\- ]+) paise$", body)
    if m:
        paise, body = m.group(1), body[:m.start()]
    body = re.sub(r"\band ", "", body)
    out = "INR " + body.title()
    if paise:
        out += " and " + paise.title() + " Paise"
    return out + " Only"


def _units_total(lines) -> str:
    """"182 Nos + 1 Job": the quantities by unit, as Tally prints under the items. Units are shown as written, first letter capital."""
    totals: dict = {}
    for line in lines:
        unit = (line.unit or "").strip() or "Nos"
        totals[unit.title()] = totals.get(unit.title(), Decimal(0)) + Decimal(str(line.quantity))
    return " + ".join(f"{format(v.normalize(), 'f')} {u}" for u, v in totals.items())


def _split_tax(rows: list, total, rupees) -> list:
    """Per-HSN tax amounts that add back to exactly the quotation's tax: each rounded, the difference of paise put on the last row."""
    out = [rupees(x) for x in rows]
    if out:
        out[-1] += rupees(total) - sum(out, rupees(0))
    return out


def _upi_qr(prof: dict, company: str, number: str, advance_amount) -> str:
    """The advance's UPI QR as an <img> (PNG in a data: URL), or "" when there is no UPI ID, no advance, or no QR library in this build."""
    if not (prof.get("upi_id") and advance_amount and advance_amount > 0):
        return ""
    try:
        import base64
        import io
        import segno
        from addons.inquiry import receivables
        link = receivables.upi_link(prof["upi_id"], (prof.get("upi_name") or company or prof["upi_id"]), advance_amount, number)
        buffer = io.BytesIO()
        segno.make(link, error="m").save(buffer, kind="png", scale=4, border=2)
        return '<img src="data:image/png;base64,%s" width="80" height="80"/>' % base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:                                   # noqa: BLE001 — a missing QR must never stop the quotation
        return ""


def full_quotation_html(quote, settings: dict, preview: bool = False) -> str:
    """The TallyPrime-style quotation every business gets (docs/INQUIRY_COMPETITOR_GAP.md; the owner's template of 23-Dec-2026): the seller block with logo,
    GSTIN, state and contact; Consignee (ship to) and Buyer (bill to) with address, GSTIN and state; the number in the business's own format; enquiry reference and
    date; validity in days; the buyer's own reference; dispatch and destination; payment and delivery; a subject; the items with HSN, quantity, rate, per and
    amount; packing, discount, freight and CGST + SGST or IGST (or one GST line when the seller's state is not set) inside the table; the total with the quantities;
    the amount in words ("INR … Only"); tax by HSN with rate and amount per tax and a total row; PAN, bank, the advance with its UPI QR, numbered terms; the
    declaration, who prepared it, the signatory, jurisdiction and E. & O.E. What is not set is left out; only the setup preview draws marked blanks."""
    e = html.escape
    quoting = CB.get_quoting()
    prof = P.of(settings)

    def blank(label: str) -> str:
        return _BLANK.format(e(i18n.t(label))) if preview else ""
    company = (settings.get("company") or "").strip()
    signature = (settings.get("signature") or "").strip()
    terms = quote.terms
    when = quote.date or date.today()
    seller_state = (prof.get("state") or "").strip()
    buyer_state = (getattr(quote, "buyer_state", "") or seller_state).strip()
    rupees0 = quoting.rupees(0)
    if seller_state:
        taxes = P.tax_lines(quote.taxable, terms.gst_percent, seller_state, buyer_state, quoting.rupees)
    else:
        # The seller's state is not set, so CGST + SGST versus IGST cannot be told apart: one GST line, as the total uses, never a guess.
        taxes = [("GST", terms.gst_percent, quoting.rupees(quote.taxable * terms.gst_percent / Decimal(100)))]
    number = P.printed_number(quote.number, prof.get("number_format", ""))
    cell = 'style="border:1px solid #9ca3af; padding:3px; vertical-align:top;"'
    grey = '<span style="color:#555; font-size:8pt;">%s</span>'

    def kv(label, value, span=1):
        attr = f' colspan="{span}"' if span > 1 else ""
        return (f'<td {cell}{attr}>{grey % e(label)}<br/><b>{e(value)}</b></td>' if value else f"<td {cell}{attr}></td>")

    # ── seller ───────────────────────────────────────────────────────────────
    seller = ([f'<b style="font-size:13pt;">{e(company)}</b>'] if company
              else [blank("Your company name")] if preview else [])
    address = [e(x) for x in (prof.get("address") or "").splitlines() if x.strip()]
    seller += address or ([blank("Your address")] if preview else [])
    if prof.get("gstin"):
        seller.append(f"GSTIN/UIN: {e(prof['gstin'].upper())}")
    elif preview:
        seller.append(f"GSTIN/UIN: {blank('Your GSTIN')}")
    if seller_state:
        seller.append(f"{e(i18n.t('State Name'))}: {e(seller_state)}, {e(i18n.t('Code'))}: {e(P.state_code(seller_state))}")
    elif preview:
        seller.append(f"{e(i18n.t('State Name'))}: {blank('Your state')}")
    contact_bits = [f"{e(i18n.t('Contact'))}: {e(prof['phone'])}"] if prof.get("phone") else []
    if prof.get("email"):
        contact_bits.append(f"{e(i18n.t('E-Mail'))}: {e(prof['email'])}")
    if contact_bits:
        seller.append(" · ".join(contact_bits))
    logo = (prof.get("logo") or "").strip()
    logo_html = (f'<img src="file:///{e(logo.replace(chr(92), "/"))}" height="56"/><br/>' if logo and Path(logo).is_file() else "")

    # ── consignee and buyer ──────────────────────────────────────────────────
    buyer_gstin = (getattr(quote, "buyer_gstin", "") or "").strip()
    buyer_address = [e(x) for x in (getattr(quote, "buyer_address", "") or "").splitlines() if x.strip()]
    ship_to = [e(x) for x in (getattr(quote, "ship_to", "") or "").splitlines() if x.strip()]
    buyer = [f"<b>{e(quote.customer)}</b>"] if quote.customer else []
    buyer += buyer_address
    if buyer_gstin:
        buyer.append(f"GSTIN/UIN: {e(buyer_gstin)}")
    if buyer_state:
        buyer.append(f"{e(i18n.t('State Name'))}: {e(buyer_state)}, {e(i18n.t('Code'))}: {e(P.state_code(buyer_state))}")
    attn = " · ".join(x for x in (quote.contact, getattr(quote, "buyer_phone", "")) if x)
    if attn:
        buyer.append(f"{e(i18n.t('Kind Attn'))}: {e(attn)}")
    if quote.email:
        buyer.append(e(quote.email))
    consignee_block = ""
    if ship_to:
        consignee_block = (f'<tr><td {cell}>{grey % e(i18n.t("Consignee (Ship to)"))}<br/><b>{e(quote.customer)}</b><br/>'
                           + "<br/>".join(ship_to) + "</td></tr>") if quote.customer else ""
    place = buyer_state or seller_state

    when_enquiry = getattr(quote, "enquiry_date", None)
    valid_days = (quote.valid_until - when).days
    right = [
        "<tr>" + kv(i18n.t("Quotation No."), number) + kv(i18n.t("Dated"), when.strftime("%d-%b-%Y")) + "</tr>",
        "<tr>" + kv(i18n.t("Buyer's Enquiry Ref."), quote.inquiry_no)
        + kv(i18n.t("Enquiry Dated"), when_enquiry.strftime("%d-%b-%Y") if when_enquiry else "") + "</tr>",
        "<tr>" + kv(i18n.t("Valid Till"), f"{quote.valid_until.strftime('%d-%b-%Y')} ({valid_days} {i18n.t('days')})" if valid_days > 0 else
                    quote.valid_until.strftime("%d-%b-%Y"))
        + kv(i18n.t("Buyer's Ref./Other Ref."), getattr(quote, "other_ref", "")) + "</tr>",
        "<tr>" + kv(i18n.t("Dispatched through"), prof.get("dispatch", "")) + kv(i18n.t("Destination"), getattr(quote, "destination", "")) + "</tr>",
        "<tr>" + kv(i18n.t("Mode/Terms of Payment"), terms.payment, 2) + "</tr>",
        "<tr>" + kv(i18n.t("Terms of Delivery"), terms.delivery, 2) + "</tr>",
    ]
    left_cells = (f'<td rowspan="{len(right)}" width="55%" style="border:1px solid #9ca3af; padding:0; vertical-align:top;">'
                  f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">'
                  f'<tr><td {cell}>{logo_html}{"<br/>".join(seller)}</td></tr>' + consignee_block
                  + f'<tr><td {cell}>{grey % e(i18n.t("Buyer (Bill to)") if consignee_block else i18n.t("Buyer"))}<br/>{"<br/>".join(buyer)}'
                  + (f'<br/>{e(i18n.t("Place of Supply"))}: {e(place)} ({e(P.state_code(place))})' if place and P.state_code(place) else "")
                  + "</td></tr></table></td>")
    head = (f'<div style="text-align:center; font-size:13pt; font-weight:bold;">{e(i18n.t("QUOTATION"))}</div>'
            f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">'
            + right[0].replace("<tr>", "<tr>" + left_cells, 1) + "".join(right[1:]) + "</table>")
    first = next((l.description.partition("\n")[0] for l in quote.lines if not l.description.startswith("Packing")), "")
    subject = (f'<p style="margin:6px 0;"><b>{e(i18n.t("Subject"))}:</b> {e(i18n.t("Quotation for"))} {e(first)}'
               f'{e(" " + i18n.t("and more")) if len(quote.lines) > 1 else ""}</p>') if first else ""

    # ── the items, with the tax inside the table as Tally prints it ──────────
    rows = []
    charges = []                                       # lines that are charges, not goods (packing & forwarding): printed under the goods, as Tally does
    numbered = 0
    for line in quote.lines:
        if line.description.startswith("Packing"):
            charges.append(line)
            continue
        numbered += 1
        index = numbered
        main, _, detail = line.description.partition("\n")
        unit = (line.unit or "").strip().title()
        rows.append(
            f'<tr><td {cell} align="right">{index}</td>'
            f"<td {cell}><b>{e(main)}</b>" + (f'<br/><i style="font-size:8pt;">{"<br/>".join(e(x) for x in detail.splitlines() if x.strip())}</i>' if detail else "") + "</td>"
            f"<td {cell}>{e(line.hsn or '')}</td>"
            f'<td {cell} align="right"><b>{e(format(Decimal(str(line.quantity)).normalize(), "f"))} {e(unit)}</b></td>'
            f'<td {cell} align="right">{e(quoting.indian_currency(line.rate))}</td>'
            f"<td {cell}>{e(unit)}</td>"
            f'<td {cell} align="right">{e(quoting.indian_currency(line.amount))}</td></tr>')

    def summary_row(label, rate_text, amount_text, bold=False):
        b = (lambda s: f"<b>{s}</b>") if bold else (lambda s: s)
        return (f'<tr><td {cell}></td><td {cell} colspan="3" align="right">{b(f"<i>{e(label)}</i>")}</td>'
                f'<td {cell} align="right">{e(rate_text)}</td><td {cell}></td><td {cell} align="right">{b(e(amount_text))}</td></tr>')
    for line in charges:
        rows.append(f'<tr><td {cell}></td><td {cell} colspan="2" align="right"><b><i>{e(line.description)}</i></b></td><td {cell}>{e(line.hsn or "")}</td>'
                    f'<td {cell}></td><td {cell}></td><td {cell} align="right">{e(quoting.indian_currency(line.amount))}</td></tr>')
    if terms.discount_percent:
        rows.append(summary_row(i18n.t("Discount"), f"{terms.discount_percent:g} %", "- " + quoting.indian_currency(quote.discount)))
    if terms.freight:
        rows.append(summary_row(i18n.t("Freight"), "", quoting.indian_currency(terms.freight)))
    rows.append(summary_row(i18n.t("Taxable value"), "", quoting.indian_currency(quote.taxable)))
    for label, rate, amount in taxes:
        rows.append(summary_row(f"{label} @ {rate:g}%", f"{rate:g} %", quoting.indian_currency(amount)))
    rows.append(f'<tr><td {cell}></td><td {cell} colspan="2" align="right"><b>{e(i18n.t("Total"))}</b></td>'
                f'<td {cell} align="right"><b>{e(_units_total([l for l in quote.lines if not l.description.startswith("Packing")]))}</b></td><td {cell}></td><td {cell}></td>'
                f'<td {cell} align="right"><b>{e(quoting.indian_currency(quote.total))}</b></td></tr>')
    table = ('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px;">'
             '<tr style="background-color:#eef0f3;">' + "".join(
                 f'<th width="{w}" {cell}>{e(i18n.t(h))}</th>' for h, w in (
                     ("Sl No.", "6%"), ("Description of Goods", "39%"), ("HSN/SAC", "10%"), ("Quantity", "12%"), ("Rate", "12%"),
                     ("per", "7%"), ("Amount", "14%"))) + "</tr>" + "".join(rows) + "</table>")
    optional_html = ""
    optional = list(getattr(quote, "optional_lines", None) or [])
    if optional:
        orows = "".join(
            f'<tr><td {cell} align="right">{i}</td><td {cell}><b>{e(l.description.partition(chr(10))[0])}</b></td><td {cell}>{e(l.hsn or "")}</td>'
            f'<td {cell} align="right">{e(format(Decimal(str(l.quantity)).normalize(), "f"))} {e((l.unit or "").strip().title())}</td>'
            f'<td {cell} align="right">{e(quoting.indian_currency(l.rate))}</td><td {cell} align="right">{e(quoting.indian_currency(l.amount))}</td></tr>'
            for i, l in enumerate(optional, 1))
        optional_html = (f'<p style="margin:6px 0 2px 0;"><b>{e(i18n.t("Optional items"))}</b> '
                         f'<span style="color:#555;">({e(i18n.t("not included in the total above; GST extra"))})</span></p>'
                         '<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;">'
                         '<tr style="background-color:#eef0f3;">' + "".join(f"<th {cell}>{e(i18n.t(h))}</th>" for h in (
                             "Opt.", "Description of Goods", "HSN/SAC", "Quantity", "Rate", "Amount")) + "</tr>" + orows + "</table>")
    words = _inr_words(quote.total)
    tax_total = sum((a for _l, _r, a in taxes), rupees0)
    tax_words = _inr_words(tax_total)
    money = [f'<p style="margin:6px 0 2px 0;"><span style="color:#555;">{e(i18n.t("Amount Chargeable (in words)"))}</span><br/>'
             f"<b>{e(words)}</b></p>" if words else ""]

    # ── tax by HSN: rate and amount for each tax, a total row, and the tax in words ──
    by_hsn: dict = {}
    for line in quote.lines:
        by_hsn[line.hsn or "—"] = by_hsn.get(line.hsn or "—", rupees0) + line.amount
    hsn_html = ""
    if by_hsn and taxes:
        share = quote.taxable / quote.subtotal if quote.subtotal else 1
        keys = list(by_hsn)
        taxable_rows = _split_tax([by_hsn[k] * share for k in keys], quote.taxable, quoting.rupees)
        columns = []                                   # per tax: (label, rate, [amount per hsn row])
        for label, rate, amount in taxes:
            columns.append((label if label != "SGST" else "SGST/UTGST", rate,
                            _split_tax([t * rate / Decimal(100) for t in taxable_rows], amount, quoting.rupees)))
        group_head = "".join(f'<th colspan="2" {cell}>{e(lab)}</th>' for lab, _r, _a in columns)
        sub_head = "".join(f"<th {cell}>{e(i18n.t('Rate'))}</th><th {cell}>{e(i18n.t('Amount'))}</th>" for _ in columns)
        body = []
        for i, k in enumerate(keys):
            body.append(f'<tr><td {cell}>{e(k)}</td><td {cell} align="right">{e(quoting.indian_currency(taxable_rows[i]))}</td>'
                        + "".join(f'<td {cell} align="right">{rate:g}%</td><td {cell} align="right">{e(quoting.indian_currency(amts[i]))}</td>'
                                  for _l, rate, amts in columns)
                        + f'<td {cell} align="right">{e(quoting.indian_currency(sum((amts[i] for _l, _r, amts in columns), rupees0)))}</td></tr>')
        body.append(f'<tr><td {cell} align="right"><b>{e(i18n.t("Total"))}</b></td>'
                    f'<td {cell} align="right"><b>{e(quoting.indian_currency(quote.taxable))}</b></td>'
                    + "".join(f'<td {cell}></td><td {cell} align="right"><b>{e(quoting.indian_currency(sum(amts, rupees0)))}</b></td>'
                              for _l, _r, amts in columns)
                    + f'<td {cell} align="right"><b>{e(quoting.indian_currency(tax_total))}</b></td></tr>')
        hsn_html = ('<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px;">'
                    f'<tr style="background-color:#eef0f3;"><th rowspan="2" {cell}>{e(i18n.t("HSN/SAC"))}</th>'
                    f'<th rowspan="2" {cell}>{e(i18n.t("Taxable Value"))}</th>{group_head}'
                    f'<th rowspan="2" {cell}>{e(i18n.t("Total Tax Amount"))}</th></tr>'
                    f'<tr style="background-color:#eef0f3;">{sub_head}</tr>' + "".join(body) + "</table>")
        if tax_words:
            hsn_html += f'<p style="margin:4px 0;">{e(i18n.t("Tax Amount (in words)"))}: <b>{e(tax_words)}</b></p>'

    # ── bank, the advance with its QR, terms, declaration, signature ─────────
    left = []
    if prof.get("pan"):
        pan_label = i18n.t("Company's PAN")
        left.append(f"{e(pan_label)}: <b>{e(prof['pan'].upper())}</b>")
    elif preview:
        left.append(e(i18n.t("Company's PAN")) + ": " + blank("Your PAN"))
    bank = [(i18n.t("Bank Name"), prof.get("bank_name")), (i18n.t("A/c No."), prof.get("account_no")),
            (i18n.t("Branch & IFS Code"), " & ".join(x for x in (prof.get("branch", ""), prof.get("ifsc", "")) if x))]
    if any(v for _k, v in bank):
        bank_label = i18n.t("Company's Bank Details")
        left.append(f'<span style="color:#555;">{e(bank_label)}</span><br/>' + "<br/>".join(
            f"{e(k)}: <b>{e(v)}</b>" for k, v in bank if v))
    elif preview:
        bank_label = i18n.t("Company's Bank Details")
        left.append(f'<span style="color:#555;">{e(bank_label)}</span><br/>{blank("Bank name · A/c · IFSC")}')
    advance = quoting.to_decimal(prof.get("advance_percent") or 0)
    if prof.get("upi_id") and advance > 0:
        pay = quoting.rupees(quote.total * advance / 100)
        qr = _upi_qr(prof, company, number, pay)
        text = (f'<span style="color:#555; font-size:8pt;">{e(i18n.t("Scan to pay advance (any UPI app)"))}</span><br/>'
                f"<b>{e(format(advance.normalize(), 'f'))}% {e(i18n.t('advance'))}: Rs. {e(quoting.indian_currency(pay))}</b><br/>"
                f"{e(i18n.t('UPI ID'))}: <b>{e(prof['upi_id'])}</b><br/>{e(i18n.t('Reference'))}: {e(number)}"
                + (f'<br/><span style="font-size:8pt;">{e(i18n.t("Balance {n}% against proforma invoice before dispatch.").replace("{n}", format((Decimal(100) - advance).normalize(), "f")))}</span>'
                   if advance < 100 else ""))
        left.append(f'<table cellspacing="0" cellpadding="3"><tr>' + (f"<td>{qr}</td>" if qr else "") + f"<td>{text}</td></tr></table>")
    elif preview and not prof.get("upi_id"):
        left.append(f"{e(i18n.t('Advance with order'))}: {blank('UPI ID and the advance you ask')}")
    for heading, block_lines in (getattr(quote, "blocks", None) or []):
        left.append(f'<span style="color:#555;">{e(i18n.t(heading))}</span><br/>' + "<br/>".join(e(x) for x in block_lines))
    stock_note = (getattr(quote.terms, "notes", "") or "").strip()
    if stock_note:
        left.append(f'<span style="color:#555;">{e(i18n.t("Availability"))}</span><br/>' + "<br/>".join(e(x) for x in stock_note.splitlines()))
    terms_list = list(getattr(quote, "terms_override", None) or []) or P.terms_list(prof)
    terms_html = ""
    if not terms_list and preview:
        terms_html = f'<span style="color:#555;">{e(i18n.t("Terms & Conditions"))}</span><br/>{blank("Your terms, one per line")}'
    if terms_list:
        terms_html = (f'<span style="color:#555;">{e(i18n.t("Terms & Conditions"))}</span><ol style="margin:2px 0 0 -20px;">'
                      + "".join(f"<li>{e(t)}</li>" for t in terms_list) + "</ol>")
    right = [f'<span style="color:#555;">{e(i18n.t("Declaration"))}</span><br/>'
             f'{e(i18n.t("We declare that this quotation shows the actual price of the goods described and that all particulars are true and correct."))}']
    if prof.get("prepared_by"):
        right.append(f"{e(i18n.t('Quotation prepared by'))}: {e(prof['prepared_by'])}"
                     + (f" · {e(prof['prepared_phone'])}" if prof.get("prepared_phone") else ""))
    elif preview:
        right.append(f"{e(i18n.t('Quotation prepared by'))}: {blank('Name, Sales')}")
    sign = f"<b>{e(i18n.t('for'))} {e(company)}</b>" if company else ""
    if signature:
        sign += "<br/><br/><br/>" + "<br/>".join(e(x) for x in signature.splitlines())
    right.append(f'<div style="text-align:right; margin-top:10px;">{sign}<br/>{e(i18n.t("Authorised Signatory"))}</div>')
    foot = (f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse; margin-top:4px;"><tr>'
            f'<td width="55%" {cell}>{"<br/>".join(left)}</td><td {cell}>{"<br/><br/>".join(right)}</td></tr></table>')
    # Terms & Conditions are their own block under it, so a long list moves to the next page by itself rather than dragging the bank and the QR with it.
    terms_block = (KEEP_TOGETHER + f'<table width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;"><tr><td {cell}>{terms_html}</td></tr></table>'
                   if terms_html else "")
    jurisdiction = (prof.get("jurisdiction") or "").strip()
    end = (f'<p style="text-align:center; font-size:8pt; margin-top:6px;">'
           + (f"{e(i18n.t('SUBJECT TO {city} JURISDICTION').replace('{city}', jurisdiction.upper()))}<br/>" if jurisdiction
              else f"{blank('Your jurisdiction city')}<br/>" if preview else "")
           + f"{e(i18n.t('E. & O.E.'))} · {e(i18n.t('This is a Computer Generated Document'))}</p>")
    return ('<html><body style="font-family: sans-serif; font-size: 8.5pt;">' + head + subject + table + optional_html + "".join(money) + hsn_html + KEEP_TOGETHER + foot + terms_block + KEEP_TOGETHER + end
            + "</body></html>")


def plain_summary(quote) -> str:
    """The priced lines for the body of the covering mail, one per line.

    Not a table. Gmail and Outlook show mail in a proportional font, and
    the fixed-width columns render_text() lines up in a terminal came out
    as a ragged mess there; the PDF carries the table."""
    money = _money
    out = []
    for index, line in enumerate(quote.lines, 1):
        out.append(f"{index}. {line.description} — {line.quantity} {line.unit} "
                   f"× {money(line.rate)} = {money(line.amount)}")
    out.append("")
    out.append(f"{i18n.t('Subtotal')}: {money(quote.subtotal)}")
    if quote.terms.discount_percent:
        out.append(f"{i18n.t('Discount')} {quote.terms.discount_percent}%: "
                   f"- {money(quote.discount)}")
    if quote.terms.freight:
        out.append(f"{i18n.t('Freight')}: {money(quote.terms.freight)}")
    out.append(f"GST {quote.terms.gst_percent}%: {money(quote.gst)}")
    out.append(f"{i18n.t('Total')}: {money(quote.total)}")
    optional = list(getattr(quote, "optional_lines", None) or [])
    if optional:
        out += ["", i18n.t("Optional items (not included in the total above; GST extra)") + ":"]
        out += [f"- {l.description.partition(chr(10))[0]} — {l.quantity} {l.unit} × {money(l.rate)} = {money(l.amount)}" for l in optional]
    for heading, block_lines in (getattr(quote, "blocks", None) or []):
        out += ["", f"{i18n.t(heading)}:"] + list(block_lines)
    return "\n".join(out)


def quotation_pdf(quote, settings: dict, path) -> str:
    """Write the quotation as an A4 PDF at `path`. Returns the path written,
    or "" when it could not be written (the caller then sends the CSV, as
    before, rather than nothing — see pdf_fallback_note())."""
    return html_pdf(quotation_html(quote, settings),
                    f"{i18n.t('Quotation')} {quote.number}", path)


# Everything after this marker is kept on one page: if it would be cut by a page break, it starts on a new page instead (a QR code or a signature
# block split across two pages reads as an error). Qt's HTML has no "keep together", so html_pdf() measures.
KEEP_TOGETHER = "<!--keep-together-->"


def _keep_together(html: str, page_width: float, page_height: float) -> str:
    """Start a block on a new page when it would be cut by a page break. Each KEEP_TOGETHER marker begins a block that runs to the next marker (or the end)."""
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QTextDocument
    if KEEP_TOGETHER not in html:
        return html
    pieces = html.split(KEEP_TOGETHER)
    top = '<html><body style="font-family: sans-serif; font-size: 8.5pt;">'

    def height(fragment: str) -> float:
        doc = QTextDocument()
        doc.setHtml(fragment)
        doc.setPageSize(QSizeF(page_width, 1_000_000))
        return doc.size().height()
    out = [pieces[0]]
    used = height(pieces[0] + "</body></html>") % page_height
    for block in pieces[1:]:
        needed = height(top + block.replace("</body></html>", "") + "</body></html>")
        if used > 0 and used + needed > page_height and needed <= page_height:
            out.append('<p style="page-break-before: always; margin:0;"></p>')
            used = 0
        out.append(block)
        used = (used + needed) % page_height
    return "".join(out)


def _one_page(html: str, width: float, height: float) -> str:
    """`html` as it sits on one page: unchanged when it already does, set slightly smaller when it only just spills, "" when it is really longer.
    Fonts differ from machine to machine, so a quotation that fits on one would otherwise run a few lines onto page two on another."""
    import re
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QTextDocument

    def drawn(text: str, page_height: float):
        doc = QTextDocument()
        doc.setHtml(text)
        doc.setPageSize(QSizeF(width, page_height))
        return doc
    if drawn(html, height).pageCount() == 1:
        return html
    if drawn(html, 1_000_000).size().height() > height * 1.12:
        return ""
    for scale in (0.95, 0.9):
        smaller = re.sub(r"font-size:\s*([0-9.]+)pt", lambda m: f"font-size: {float(m.group(1)) * scale:.2f}pt", html)
        if drawn(smaller, height).pageCount() == 1:
            return smaller
    return ""


def html_pdf(html: str, title: str, path) -> str:
    """Write `html` as an A4 PDF at `path`. Returns the path written, or ""
    when it could not be written.

    Drawn into a temporary file beside the target and moved over it only
    once it is complete. QPdfWriter does not raise when it cannot open its
    file — it logs "QPainter::begin(): Returned false" and carries on — so
    the old check, "the target exists and is not empty", passed on an older
    PDF of the same name and that stale quotation went to the customer. On
    Windows that is exactly what happens while the PDF is open in Acrobat.
    A file we just made is the only proof we wrote it."""
    from PySide6.QtCore import QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    target = Path(path)
    part = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _remove(part)
        writer = QPdfWriter(str(part))
        writer.setPageSize(QPageSize(QPageSize.A4))
        writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
        writer.setResolution(96)
        writer.setTitle(title)
        writer.setCreator("Prism")
        area = writer.pageLayout().paintRectPixels(writer.resolution())
        html = _one_page(html, area.width(), area.height()) or _keep_together(html, area.width(), area.height())
        document = QTextDocument()
        document.setHtml(html)
        document.setPageSize(QSizeF(area.width(), area.height()))
        document.print_(writer)
        del writer                       # flushes and closes the file
        if not (part.exists() and part.stat().st_size > 0):
            _remove(part)
            return ""
        _retry_replace(part, target)
    except Exception:                                   # noqa: BLE001
        # PermissionError here is the PDF open in another program (Windows
        # locks it); anything else is a disk or Qt failure. Either way the
        # file at `target`, if any, is not this document.
        _remove(part)
        return ""
    return str(target)


def pdf_fallback_note() -> str:
    """What the owner is told when quotation_pdf() returned "": plainly, and
    with the one fix that usually works."""
    return i18n.t("Prism couldn't write the quotation PDF. It may be open in "
                  "another program — close it in Acrobat or your PDF viewer "
                  "and try again. The quotation goes as a CSV file instead.")


def _retry_replace(source: Path, target: Path, attempts: int = 10) -> None:
    """os.replace, retried for about half a second: on Windows a virus
    scanner or the preview pane holds a new file for a moment. A file open
    in Acrobat outlasts the retries and the PermissionError is raised."""
    import os
    import time
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def quotation_files(quote, settings: dict, folder) -> tuple[str, str]:
    """(csv, pdf) for one quotation in the inquiry's folder, named by its
    number. The CSV is the record Prism reads back; the PDF is what the
    customer is sent. pdf is "" if it could not be drawn."""
    quoting = CB.get_quoting()
    name = safe_name(quote.number.replace("/", "-"))
    written = quoting.write_csv(quote, str(Path(folder) / f"{name}.csv"))
    return written, quotation_pdf(quote, settings, Path(folder) / f"{name}.pdf")


# Only Prism's own names: its quotations (quoting.next_quote_number() always
# numbers QTN/yy-yy/n, saved as QTN-yy-yy-n) and the .eml copies the mail
# check saves (INQ-26-27-0005_mail_2026-10-12_0914.eml). Any LETTERS-yy-yy-n
# used to count, which hid a customer's own PO-26-27-0012.pdf saved in a
# folder before attachments carried the inquiry-number prefix.
_OURS = re.compile(r"^(QTN-\d{2}-\d{2}-\d+(-R\d+)?\.(pdf|csv|xlsx)(\.part)?"
                   r"|[\w-]*_mail_(\d{4}-\d{2}-\d{2}_\d{4}|undated)(-\d+)?\.eml)$",
                   re.I)


def is_ours(name: str) -> bool:
    """A file Prism wrote into the inquiry's folder (QTN-26-27-0001.pdf, the
    saved mail), as opposed to something the customer sent. The quotation PDF
    must never be offered as "the drawing" or picked up as "the PO"."""
    return bool(_OURS.match(Path(str(name or "")).name))


def attachment_for(csv_path: str, pdf_path: str) -> dict:
    """The one file the customer gets: the PDF, or the CSV if there is none."""
    path = pdf_path or csv_path
    return {"path": path, "name": Path(path).name,
            "mime": "application/pdf" if pdf_path else "text/csv"}


# ── the register, for Excel ───────────────────────────────────────────────────
_DATE_COLUMNS = ("Date received", "Quotation date", "Last contact", "PO date")
_MONEY_COLUMNS = ("Quotation value", "Order value", "Their ask")
# The pipeline's six register columns (engine register.PIPELINE_COLUMNS),
# listed here so their Excel headers reach the i18n catalogue: the engine
# tree is not scanned. Named LABELS so extract_strings reads it.
LABELS = ("Revision", "Price history", "Their ask", "Turn", "No quotation",
          "Proforma")
_TEXT_COLUMNS = ("Phone", "Inquiry no", "Quotation no", "PO number")
_HIDDEN = ("Thread",)


def register_xlsx(rows: list[dict], path) -> str:
    """The register as an .xlsx a person can open on any locale.

    Dates are real dates shown dd-mm-yyyy (a CSV's "02-08-2026" is the 8th
    of February to an Excel set to US), phone numbers are text so a leading
    0 survives, money is a number Excel can add up, the header is bold and
    stays put, and the columns are wide enough to read. Each row is filled
    with its status's colour, the same one the screen paints ([12][15][17]),
    and a second sheet is the colour key. Raises what openpyxl or the disk
    raise."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE as illegal
    from openpyxl.utils import get_column_letter

    register = CB.get_register()
    columns = [c for c in register.COLUMNS if c not in _HIDDEN]
    columns += [k for row in rows for k in row
                if k and k not in columns and k not in _HIDDEN]
    columns = list(dict.fromkeys(columns))

    book = Workbook()
    sheet = book.active
    sheet.title = i18n.t("Inquiries")[:31]
    sheet.append([illegal.sub("", i18n.t(c)) for c in columns])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        _as_text(cell)
    fills = status_fills()
    for row in rows:
        values = []
        for column in columns:
            # Control characters (OCR text, some subjects) make openpyxl
            # refuse the whole workbook; they mean nothing in a cell.
            raw = illegal.sub("", str(row.get(column) or "")).strip()
            if column in _DATE_COLUMNS:
                values.append(register.parse_date(raw) or raw or None)
            elif column in _MONEY_COLUMNS and raw:
                values.append(float(register.money(raw)))
            else:
                values.append(raw or None)
        sheet.append(values)
        line = sheet.max_row
        for index, column in enumerate(columns, 1):
            cell = sheet.cell(line, index)
            if column in _DATE_COLUMNS and isinstance(cell.value, date):
                cell.number_format = "DD-MM-YYYY"
            elif column in _MONEY_COLUMNS and isinstance(cell.value, float):
                cell.number_format = "[$₹-4009] #,##,##0.00"
            elif column in _TEXT_COLUMNS:
                cell.number_format = "@"
            _as_text(cell)
        status = status_key(row.get("Status"))
        if status in fills:
            fill = PatternFill("solid", fgColor=fills[status][0])
            ink = Font(color=fills[status][1])
            for index in range(1, len(columns) + 1):
                sheet.cell(line, index).fill = fill
                sheet.cell(line, index).font = ink
    for index, column in enumerate(columns, 1):
        longest = max([len(str(column))] + [len(str(r.get(column) or ""))
                                            for r in rows[:500]])
        sheet.column_dimensions[get_column_letter(index)].width = min(max(10, longest + 2), 60)
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    _legend_sheet(book, fills)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    book.save(str(target))
    return str(target)


# What a spreadsheet reads as the start of a formula. Customer, Product asked
# and Notes come from other people's mail.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _as_text(cell) -> None:
    """Keep a cell that looks like a formula a plain string. openpyxl stores
    any string starting with "=" as a live formula, so a mail subject
    '=HYPERLINK("http://…","Click")' became a link in the owner's Excel.
    quotePrefix also keeps it text when someone edits the cell."""
    value = cell.value
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        cell.data_type = "s"
        cell.quotePrefix = True


# Status spellings from hand-kept or imported sheets, read as Prism's own.
def status_key(text) -> str:
    """The register status a cell means, for colouring. The engine's
    register.normalise_status — the same reader the board's stage_of uses
    (review R8), so the Client file, the Excel copy and the board always
    agree. Anything unrecognised is returned as typed and gets no colour."""
    return CB.get_register().normalise_status(text)


def legend() -> list[tuple[str, str]]:
    """What each colour in the register means, in the owner's words, as
    (status, meaning) with the meaning translated. The order is the
    pipeline's, so the key reads top to bottom as an inquiry's life."""
    return [
        ("New", i18n.t("Yet to quote")),
        ("Quoted", i18n.t("Quotation sent, waiting for their answer")),
        ("Following up", i18n.t("No reply yet, reminder sent")),
        ("Negotiating", i18n.t("They answered and want a better rate or "
                               "more detail")),
        ("Accepted", i18n.t("They said yes, PO still to be recorded")),
        ("Converted", i18n.t("Order won, PO received")),
        ("Not converted", i18n.t("Lost")),
    ]


def status_fills() -> dict:
    """{register status: (background, ink)} as openpyxl's ARGB, from the
    screen's own colours (dialog.STATUS_COLOURS, theme.REGISTER_TONES).
    Always the light set: a spreadsheet is printed and read on white."""
    try:
        from addons.inquiry.dialog import STATUS_COLOURS
    except Exception:                                   # noqa: BLE001
        return {}
    argb = lambda value: "FF" + value.lstrip("#").upper()
    return {status: (argb(bg), argb(ink))
            for status, (bg, ink) in STATUS_COLOURS.items()}


def _legend_sheet(book, fills: dict) -> None:
    """A "Colour key" sheet: each status in its own colour, and what it
    means. Built from the same fills the rows use, so the two cannot
    disagree."""
    from openpyxl.styles import Font, PatternFill

    sheet = book.create_sheet(i18n.t("Colour key")[:31])
    sheet.append([i18n.t("Status"), i18n.t("Means")])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for status, meaning in legend():
        sheet.append([i18n.t(status), meaning])
        if status in fills:
            bg, ink = fills[status]
            for cell in sheet[sheet.max_row]:
                cell.fill = PatternFill("solid", fgColor=bg)
                cell.font = Font(color=ink)
    sheet.column_dimensions["A"].width = 18
    sheet.column_dimensions["B"].width = 58


# ── names that are safe on Windows and macOS ─────────────────────────────────
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def safe_name(text: str, limit: int = 80) -> str:
    """A file-name part Windows, macOS and Linux all accept: no \\ / : * ? " <
    > | or control characters, no trailing dot or space, not a reserved
    device name, and short enough to leave room for the folder path under
    Windows' 260-character limit."""
    cleaned = "".join("-" if (ch in '\\/:*?"<>|' or ord(ch) < 32) else ch
                      for ch in str(text or ""))
    cleaned = " ".join(cleaned.split()).strip(" .")[:limit].strip(" .")
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned
