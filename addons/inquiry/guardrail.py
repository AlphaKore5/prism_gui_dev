"""
Inquiry — price checks before a quotation goes out

Pactle, Broadn, Setell and Springs3d all stop a quote that breaks the owner's own pricing rules before it reaches the customer (competitor gap G3,
docs/INQUIRY_COMPETITOR_GAP.md). Prism already shows every letter for the owner to press Send on; this adds the two rules that need no cost data:

  · discount   a line whose rate was typed below the rate list's rate for that quantity by more than N%  (default 10%; 0 turns it off)
  · big order  a quotation whose total is above ₹X needs a second look before it is sent or sent automatically  (default off)

A true "minimum margin" needs a cost per item, which the rate list does not carry; that is a later step (it needs a cost column). These rules never
change a price, never block: the owner is asked and can send anyway. Saved under cfg["inquiry"]["guardrails"]. Qt-free and engine-free.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

DEFAULTS = {"max_discount_percent": 10, "approve_above": 0}
DISCOUNT_MAX = 100          # a percentage
KEYS = tuple(DEFAULTS)


def _dec(value, default: str = "0") -> Decimal:
    try:
        return Decimal(str(value).replace(",", "").strip() or default)
    except (InvalidOperation, ValueError):
        return Decimal(default)


def of(cfg_or_settings: dict | None) -> dict:
    """The rules, cleaned: whole numbers only, never negative, never above 100%. Missing or garbled means the default."""
    source = cfg_or_settings or {}
    saved = (source.get("inquiry") or source).get("guardrails") if isinstance(source, dict) else None
    saved = saved if isinstance(saved, dict) else {}
    out = {}
    for key, default in DEFAULTS.items():
        value = _dec(saved.get(key, default), str(default))
        value = max(Decimal(0), value)
        if key == "max_discount_percent":
            value = min(value, Decimal(DISCOUNT_MAX))
        out[key] = int(value)
    return out


@dataclass
class Line:
    """One quotation line as the checks see it: what is quoted, and what the rate list gives at this quantity (None when no list row)."""
    description: str
    quantity: Decimal
    rate: Decimal
    listed: Decimal | None = None


@dataclass
class Finding:
    kind: str           # "discount" | "big"
    text: str


def check(rules: dict, lines: list[Line], total, money=lambda v: format(Decimal(str(v)).normalize(), "f")) -> list[Finding]:
    """Every rule this quotation breaks, in the order the owner reads them. An empty list means send away."""
    rules = {**DEFAULTS, **(rules or {})}
    out: list[Finding] = []
    limit = _dec(rules["max_discount_percent"])
    if limit > 0:
        for line in lines:
            listed = line.listed
            if listed is None or _dec(listed) <= 0:
                continue
            rate = _dec(line.rate)
            if rate >= _dec(listed):
                continue
            percent = (_dec(listed) - rate) / _dec(listed) * 100
            if percent > limit:
                out.append(Finding("discount",
                                   f"{line.description[:60]}: ₹{money(rate)} is {percent:.0f}% below your rate list (₹{money(listed)}); "
                                   f"your limit is {int(limit)}%"))
    big = _dec(rules["approve_above"])
    if big > 0 and _dec(total) > big:
        out.append(Finding("big", f"The total, ₹{money(total)}, is above the ₹{money(big)} you asked to look at twice"))
    return out


def big_order(rules: dict, total) -> bool:
    """Only the 'second look' rule — what the automatic quote-by-code path asks (it never types a rate, so the discount rule cannot trip)."""
    limit = _dec((rules or {}).get("approve_above", 0))
    return limit > 0 and _dec(total) > limit
