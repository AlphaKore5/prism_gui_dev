"""Quote by code: an inquiry that names catalogue codes, priced off the rate
list and, when the owner has switched it on, sent without a person.

The client's ask (11 Sep 2026): "our customers write the product code and
the pieces; the code is in our price list; quote them straight away".
core.quoting.find_requests reads every code the mail names and the
quantity beside it. This module turns those into a quotation the same way
the quotation window does -- same terms, same numbering, same covering
mail -- and decides whether it may go out on its own:

    every code matched exactly  AND  every line has a written quantity

Anything less is held for the quotation window with the reason written
into the register row's Notes, so the person opening it sees why.

Pure functions over config, register rows and the engine; the sending
itself stays in the inquiry window (it owns the worker and the register).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date

import core_bridge as CB
import i18n
from addons.inquiry import customer_prices, documents
from addons.inquiry.setup import settings_of


@dataclass
class Plan:
    requests: list = field(default_factory=list)    # quoting.Request, in order
    lines: list = field(default_factory=list)       # quoting.QuoteLine
    reason: str = ""                                # why it is held, if it is

    @property
    def ok(self) -> bool:
        return bool(self.lines) and not self.reason


def inquiry_text(row: dict, message=None) -> str:
    """Everything the customer wrote that a code could be in: the mail
    itself when the check has it, else the register row's fields and the
    inquiry folder's history (the check writes the mail body there)."""
    parts = []
    if message is not None:
        parts += [getattr(message, "subject", "") or "", getattr(message, "body", "") or ""]
    parts += [row.get("Product asked", "") or "", row.get("Quantity", "") or "",
              row.get("Notes", "") or ""]
    folder = row.get("Folder", "")
    if folder and message is None:
        try:
            parts.append(CB.get_history().read(folder) or "")
        except Exception:                               # noqa: BLE001
            pass
    parts.append(picture_text(row))
    parts.append(document_text(row))
    return "\n".join(p for p in parts if p)


_UNIT_QTY = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?\s*(?:pcs?|pieces?|nos?|numbers?|units?|sets?|pairs?)\.?(?![\w])",
                       re.I)


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def uncoded_items(text: str, requests: list) -> list[str]:
    """The lines of an inquiry that ask for something (words and a quantity with its unit) but name no code the
    rate list matched -- so a quotation built from the codes does not quietly leave them out (5-Dec-2026: an RFQ's
    third line, a custom SS 316 spring with sizes and "Qty 3000 nos" and no code, vanished from a 2-line quote). A
    line that carries on from the one above ("...free length 22 mm," / "total coils 12, SS 316  Qty 3000 nos") is
    shown with it. The same line read twice is listed once."""
    codes = [_squash(r.item.code) for r in requests if getattr(r.item, "code", "")]

    def names_code(line: str) -> bool:
        flat = _squash(line)
        return any(code and code in flat for code in codes)

    lines = [ln.strip() for ln in (text or "").splitlines()]
    out, seen = [], set()
    for i, line in enumerate(lines):
        if not line or names_code(line) or not _UNIT_QTY.search(line):
            continue
        if not re.search(r"[A-Za-z]{3,}", _UNIT_QTY.sub("", line).replace("Qty", "").replace("qty", "")):
            continue                                        # "250 nos" alone: a column of a coded row, not an item
        prev = lines[i - 1] if i else ""
        if prev and not names_code(prev) and not _UNIT_QTY.search(prev) and re.search(r"\d", prev) and len(prev) < 160:
            line = prev + " " + line
        key = _squash(line)
        if key in seen:
            continue
        seen.add(key)
        out.append(re.sub(r"\s{2,}", " ", line)[:200])
    return out


_DOCUMENT_EXTS = (".pdf", ".docx", ".txt", ".csv")


def document_text(row: dict) -> str:
    """The words inside the PDF, Word and text files attached to this inquiry (the register's Drawing column names
    them; they sit in its folder), or "". 5-Dec-2026: an RFQ whose codes and quantities were all in the attached PDF
    reached the quote window as "details in attached RFQ" -- pictures were read, documents never were. A scanned PDF
    has no text and adds nothing; a file that cannot be read is skipped."""
    folder = row.get("Folder", "")
    names = [n.strip() for n in (row.get("Drawing") or "").split(",") if n.strip()]
    if not folder or not names:
        return ""
    files = CB.get_files()
    out = []
    for name in names:
        path = os.path.join(folder, name)
        if not name.lower().endswith(_DOCUMENT_EXTS) or not os.path.isfile(path):
            continue
        try:
            text = files.attach(path).get("text") or ""
        except Exception:                               # noqa: BLE001
            continue
        if text.strip():
            out.append(text)
    return "\n".join(out)


def picture_text(row: dict) -> str:
    """What the check read out of the pictures attached to this inquiry
    (core.ocr wrote it beside them), or ""."""
    folder = row.get("Folder", "")
    if not folder:
        return ""
    try:
        return CB.get_ocr().recall(folder)
    except Exception:                                   # noqa: BLE001
        return ""


def plan(row: dict, items: list, message=None, rules: list | None = None) -> Plan:
    """What would be quoted, and whether it may go without a person."""
    quoting = CB.get_quoting()
    text = inquiry_text(row, message)
    requests = quoting.find_requests(text, items)
    out = Plan(requests=requests)
    if not requests:
        out.reason = i18n.t("no product code from the rate list in the mail")
        return out
    # The register's own Quantity column (what the sorter read out of the
    # mail) is the last resort for a single code with no number beside it.
    if len(requests) == 1 and not requests[0].confident:
        from_row = quoting.to_decimal(
            (re.search(r"\d[\d,]*", row.get("Quantity", "") or "") or [None])[0] or "0")
        if from_row > 0:
            requests[0].quantity = from_row
    for r in requests:
        if not r.confident:
            out.reason = i18n.t("no quantity written next to {code}").format(code=r.item.code)
        qty = r.quantity if r.confident else quoting.to_decimal(1)
        rate, basis = r.item.rate_for(qty), "rate list"
        found = customer_prices.offer(rules or [], row.get("Email", ""), row.get("Customer", ""), r.item.code, rate)
        if found:
            rate, basis = found.rate, "customer price"
        out.lines.append(quoting.QuoteLine(
            r.item.description or r.item.code, qty, r.item.unit, rate, r.item.hsn, basis=basis))
    return out


def terms_of(cfg: dict):
    quoting = CB.get_quoting()
    terms_cfg = settings_of(cfg).get("terms") or {}
    from decimal import Decimal
    return quoting.Terms(
        gst_percent=Decimal(str(terms_cfg.get("gst_percent", 18))),
        validity_days=int(terms_cfg.get("validity_days", 15) or 15),
        payment=terms_cfg.get("payment", "") or "",
        delivery=terms_cfg.get("delivery", "") or "")


def numbers_in_use(root: str) -> list:
    """Numbers already given out outside the register (folders, saved
    quotation files, sent subjects) -- the floor build_quotation() numbers
    above. Read once per window or per batch, not per keystroke: it lists
    every inquiry folder, which on a shared drive is not free."""
    if not root:
        return []
    try:
        mailflow = CB.get_mailflow()
        return mailflow.numbers_in_use(mailflow.Paths(root))
    except Exception:                                   # noqa: BLE001
        return []


def build_quotation(cfg: dict, row: dict, register_rows: list, lines: list,
                    taken=()):
    """The Quotation object the window and the automatic path both send:
    numbered off the register (and above `taken`, see numbers_in_use()),
    dated today, under the saved terms."""
    quoting = CB.get_quoting()
    lines = list(lines)
    packing = packing_line(lines, settings_of(cfg), quoting)
    if packing is not None:
        lines.append(packing)
    return quoting.Quotation(
        number=quoting.next_quote_number(register_rows or [], taken=taken),
        date=date.today(),
        customer=row.get("Customer", "") or row.get("Email", ""),
        contact=row.get("Contact person", ""),
        email=row.get("Email", ""),
        inquiry_no=row.get("Inquiry no", ""),
        lines=lines, terms=terms_of(cfg))


PACKING = "Packing & Forwarding"


def packing_line(lines: list, settings: dict, quoting):
    """Packing & forwarding as its own line (HSN 9985, as Tally prints it) when the quotation details set a percentage: a share of the
    goods above it, taxed with them. None when there is none, or the lines already carry one."""
    from addons.inquiry import profile as P
    percent = quoting.to_decimal(P.of(settings).get("packing_percent") or 0)
    if percent <= 0 or not lines or any(l.description == PACKING for l in lines):
        return None
    goods = sum((l.amount for l in lines), quoting.rupees(0))
    return quoting.QuoteLine(PACKING, quoting.to_decimal(1), "lot", quoting.rupees(goods * percent / 100), "9985",
                             basis="%s%% of the goods" % percent.normalize())


def default_body(quote, settings: dict) -> str:
    intro = (getattr(quote, "intro", "") or "").strip()
    body = i18n.t(
        "Dear Sir,\n\nThank you for your enquiry. Our quotation "
        "{number} is attached, valid for {days} days.\n\n"
        "Delivery: {delivery}\nPayment: {payment}\n\n"
        "Please let us know if you need anything clarified.\n\n"
        "Regards,\n{signature}"
    ).replace("{number}", quote.number).replace(
        "{days}", str(quote.terms.validity_days)).replace(
        "{delivery}", quote.terms.delivery).replace(
        "{payment}", quote.terms.payment).replace(
        "{signature}", settings.get("signature", "") or
        settings.get("company", ""))
    if intro:
        # The product line's own sentence (product_terms.py) goes after the thank-you paragraph, in any language of the template.
        parts = body.split("\n\n")
        parts.insert(min(2, len(parts)), intro)
        body = "\n\n".join(parts)
    return body


def covering_mail(quote, settings: dict) -> tuple[str, str]:
    """Subject and body for an automatic send -- the same defaults the
    quotation window fills in, plus the priced lines in the body so the
    customer sees the figures without opening the attachment."""
    first = quote.lines[0].description if quote.lines else ""
    subject = f"{i18n.t('Quotation')} {quote.number} — {first[:50]}"
    body = default_body(quote, settings)
    body += "\n\n" + documents.plain_summary(quote)
    return subject, body


def held_note(reason: str) -> str:
    return i18n.t("auto-quote held: {why}").format(why=reason)


def enabled(cfg: dict) -> bool:
    return bool(settings_of(cfg).get("auto_quote", False))
