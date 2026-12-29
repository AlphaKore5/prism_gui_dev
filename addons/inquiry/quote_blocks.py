"""
Inquiry — the extra blocks a quotation can carry

Springs3d and Broadn show a buyer what a bigger order would cost, and exporters quote in dollars (competitor gaps G9 and G16, docs/INQUIRY_COMPETITOR_GAP.md).
Two optional blocks, switched on in Pipeline & wording → "On the quotation", printed on the PDF (beside Availability), in the text copy and in the covering mail:

  · Price breaks     per item that has quantity slabs on the rate list: "Office chair: 1+ ₹250 · 100+ ₹235 · 500+ ₹220". Prices only; the quotation's own lines are unchanged.
  · Equivalent       the total in a foreign currency at a rate the owner types (never fetched): "USD 188.40 at ₹92 per USD". For the buyer's convenience: the quotation, its
                     GST and its totals stay in rupees.

Saved under cfg["inquiry"]["extras"]. Qt-free and engine-free; the window passes in what it already knows.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from addons.inquiry import price_source

DEFAULTS = {"price_breaks": False, "currency": "", "rate": 0}
CURRENCIES = ("USD", "EUR", "GBP", "AED", "SGD")
SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "AED": "AED ", "SGD": "S$"}


def of(cfg: dict | None) -> dict:
    """The saved switches, cleaned: breaks on/off, and a currency only when it is one we know AND a rate above zero was typed."""
    saved = ((cfg or {}).get("inquiry") or {}).get("extras")
    saved = saved if isinstance(saved, dict) else {}
    code = str(saved.get("currency") or "").strip().upper()
    try:
        rate = Decimal(str(saved.get("rate") or 0).replace(",", ""))
    except InvalidOperation:
        rate = Decimal(0)
    if code not in CURRENCIES or rate <= 0:
        code, rate = "", Decimal(0)
    return {"price_breaks": bool(saved.get("price_breaks")), "currency": code, "rate": rate}


def price_breaks(items: list, money) -> list[str]:
    """One line per distinct item that has price breaks, in the order given; an item twice is listed once."""
    out, seen = [], set()
    for item in items or []:
        text = price_source.breaks_text(item, money)
        key = getattr(item, "code", "") or getattr(item, "description", "")
        if text and key not in seen:
            seen.add(key)
            out.append(f"{getattr(item, 'description', '') or getattr(item, 'code', '')}: {text}")
    return out


def equivalent(total, extras: dict) -> str:
    """"USD 188.40 at ₹92 per USD", or "" when no foreign currency is set."""
    code, rate = extras.get("currency", ""), Decimal(str(extras.get("rate") or 0))
    if not code or rate <= 0:
        return ""
    try:
        amount = (Decimal(str(total)) / rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return ""
    return f"{code} {amount:,.2f} at ₹{format(rate.normalize(), 'f')} per {code}"


def blocks(extras: dict, items: list, total, money) -> list[tuple[str, list[str]]]:
    """[(heading, lines)] for the quotation. Empty when nothing is switched on or nothing applies."""
    out = []
    if extras.get("price_breaks"):
        lines = price_breaks(items, money)
        if lines:
            out.append(("Price breaks", lines))
    text = equivalent(total, extras)
    if text:
        out.append(("Equivalent", [text]))
    return out
