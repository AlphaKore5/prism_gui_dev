"""The quotation as a card: what came in, what Prism did, the lines, what to check, the reply.

Plain data that page.html draws. Figures come from the quotation or from its
saved sheet; no money is worked out here. `set_lines` is the card's "fix it"
step: it changes the open draft and shows it again, and never sends.
"""
from __future__ import annotations

import re
import secrets
from decimal import Decimal, InvalidOperation

from lookup import price_from

_LIMIT = Decimal("1000000000")          # nothing typed into a box is bigger than this


def _file_note(row: dict) -> list[str]:
    name = (row.get("Drawing") or "No").strip()
    return [] if name in ("", "No") else [f"A file came with it ({name}). Prism has not read it here, so please check it."]


def _came_in(row: dict, who: str, by_mail: bool) -> str:
    when = " ".join(x for x in (row.get("Date received"), row.get("Time received")) if x)
    return "Came in: " + ("e-mail from " if by_mail else "from ") + who + (f", {when}" if when else "")


def _line(line) -> dict:
    return {"item": line.description, "qty": str(line.quantity), "unit": line.unit, "rate": str(line.rate),
            "amount": str(line.amount), "source": price_from(line.basis)}


def doubt_card(row: dict, who: str, by_mail: bool, lines: list, doubts: list, rev: str) -> dict:
    """The quantities are not certain: show the items and ask for every one."""
    return {"title": "Quote this enquiry", "row": row["Inquiry no"], "rev": rev, "edit": "quantities",
            "about": [_came_in(row, who, by_mail), "Prism did: read it and listed the items. It is not sure how many."],
            "lines": [{**_line(l), "qty": "", "amount": "", "editable": True} for l in lines], "totals": [],
            "warnings": [*doubts, *_file_note(row)]}


def draft_card(row: dict, who: str, by_mail: bool, quote, draft: list, subject: str, body: str, rev: str) -> dict:
    """A quotation waiting for a yes. A line Prism added itself (packing) is not editable."""
    lines = [{**_line(l), "editable": n < len(draft) and draft[n].description == l.description}
             for n, l in enumerate(quote.lines)]
    totals = [("Subtotal", quote.subtotal)]
    if quote.terms.discount_percent:
        totals.append((f"Discount {quote.terms.discount_percent}%", -quote.discount))
    if quote.terms.freight:
        totals.append(("Freight", quote.terms.freight))
    totals += [(f"GST {quote.terms.gst_percent}%", quote.gst), ("Total with GST", quote.total)]
    warnings = _file_note(row)
    if any(l.basis.startswith("matched by AI") for l in quote.lines):
        warnings.insert(0, "AI matched these items to your price list. Please check them.")
    return {"title": "Quote this enquiry", "row": row["Inquiry no"], "rev": rev, "edit": "all",
            "about": [_came_in(row, who, by_mail), "Prism did: read it, listed the items and applied your rates."],
            "lines": lines, "totals": [[label, str(value)] for label, value in totals], "warnings": warnings,
            "mail": {"to": row.get("Email", ""), "subject": subject, "body": body},
            "terms": {"payment": quote.terms.payment, "delivery": quote.terms.delivery}}


def sent_card(row: dict, who: str, number: str, sheet: list) -> dict:
    """A quotation already made, read from the sheet saved beside it."""
    dated = next((r[1] for r in sheet[:6] if len(r) > 1 and r[0] == "Date"), "")
    lines = [{"item": r[1], "qty": r[3], "unit": r[4], "rate": r[5], "amount": r[6],
              "source": price_from(r[7] if len(r) > 7 else ""), "editable": False}
             for r in sheet if len(r) >= 7 and r[0].isdigit()]
    totals = [[("Total with GST" if r[5] == "Total" else r[5]), r[6]]
              for r in sheet if len(r) >= 7 and not r[0] and r[5] and r[5] != "Rate"]
    status = (row.get("Status") or "").strip()
    return {"title": f"Quotation {number}", "row": row.get("Inquiry no", ""),
            "about": [who + (f" · {dated}" if dated else ""),
                      f"Enquiry {row.get('Inquiry no', '')}" + (f" · {status}" if status else "")],
            "lines": lines, "totals": totals, "warnings": []}


def _number(typed) -> Decimal | None:
    try:
        value = Decimal(re.sub(r"[,\s₹]", "", str(typed)))
    except InvalidOperation:
        return None
    return value if value.is_finite() and 0 < value < _LIMIT else None


class Cards:
    def new_rev(self) -> str:
        """Marks what is on screen now, so that an older card cannot change the draft."""
        self.draft["rev"] = secrets.token_hex(4)
        return self.draft["rev"]

    def set_lines(self, row: str, rev: str, lines: list, payment: str = "", delivery: str = "") -> dict:
        """Take what was typed on the card. All of it is checked before any of it is used."""
        draft = self.draft
        if not draft or draft["row"] != row or draft.get("rev") != rev or len(lines) != len(draft["lines"]):
            return {"text": "That quotation is no longer open on screen. Ask me to prepare it again.", "buttons": []}
        read = []
        for typed, line in zip(lines, draft["lines"]):
            qty = _number(typed.get("qty", ""))
            rate = _number(typed["rate"]) if "rate" in typed else line.rate
            if qty is None or rate is None:
                return {"text": f"Give a number above zero for {line.description}. Nothing was changed.", "buttons": []}
            read.append((qty, rate))
        for line, (qty, rate) in zip(draft["lines"], read):
            if rate != line.rate:
                line.rate, line.basis = rate, "your price"
            line.quantity = qty
        for key, value in (("payment", payment), ("delivery", delivery)):
            if str(value).strip():
                draft["terms"][key] = str(value).strip()[:200]
        self.asking = ""
        return self.preview()
