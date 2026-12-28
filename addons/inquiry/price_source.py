"""
Inquiry — where did this line's price come from?

Setell shows, on every quote line, "from your quotes" / "industry benchmark" / "AI estimate"; QuotifAI says the price always comes from the
customer's own list. The owner of a quotation should be able to say the same about every row before pressing Send (docs/INQUIRY_COMPETITOR_GAP.md,
G8). The engine already stamps each line with a `basis` ("rate list", "entered by hand", "cost sheet", "your costing Excel"); this turns that, the
quantity slab that applied and how the row was matched into one short phrase for the quote window. Qt-free and engine-free: it is given the
rate-list row, the quantity and the rate actually quoted, and does no arithmetic of its own beyond comparing them.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

# How a row of the mail was tied to a rate-list row, in the words the owner sees.
BY_CODE = "code"        # the mail named the product code
BY_WORDS = "words"      # matched on wording by Prism's own rules
BY_AI = "ai"            # the AI chose the code (never the price)
BY_PICKED = "picked"    # the owner changed the item themselves
BY_MEMORY = "memory"    # the owner sent this wording against this item before (match_memory.py)

_HOW = {BY_CODE: "code in the mail", BY_WORDS: "matched by wording", BY_AI: "AI match, check it",
        BY_MEMORY: "remembered from an earlier quotation", BY_PICKED: "item chosen by you"}


def _dec(value) -> Decimal:
    try:
        return Decimal(str(value).replace(",", "").strip() or "0")
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _slab_minimum(item, quantity: Decimal):
    """The minimum quantity of the slab that set the rate at `quantity`, or None when the base rate applied."""
    reached = None
    for minimum, _rate in sorted(getattr(item, "slabs", None) or [], key=lambda s: _dec(s[0])):
        if quantity >= _dec(minimum):
            reached = _dec(minimum)
    return reached


def _fmt(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text


def source_of(item, quantity, rate, how: str = "", money=_fmt, offered=None, why: str = "") -> str:
    """One phrase: "Rate list · 100+ slab · code in the mail", "Customer price (5% off your list)" or "By hand — list says ₹120".

    `item` is the rate-list row (code, rate, slabs, rate_for), `rate` is what the quotation uses. `offered`/`why` are this customer's price for the item
    (customer_prices.py) when they have one: it is then what "the list says". `money` formats an amount (the window passes the engine's Indian grouping)."""
    quantity = _dec(quantity)
    rate = _dec(rate)
    parts = []
    listed = _dec(item.rate_for(quantity)) if item is not None else Decimal(0)
    target = _dec(offered) if offered is not None else listed
    if item is None:
        parts.append("Entered by hand")
    elif rate == target:
        if why:
            parts.append(f"Customer price ({why})")
        else:
            slab = _slab_minimum(item, quantity)
            parts.append("Rate list")
            if slab is not None:
                parts.append(f"{_fmt(slab)}+ slab")
    else:
        parts.append(f"By hand — {'their price' if why else 'list'} says ₹{money(target)}")
    if how in _HOW:
        parts.append(_HOW[how])
    return " · ".join(parts)


def changed_by_hand(item, quantity, rate, offered=None) -> bool:
    """True when the rate quoted is not the rate the list (or this customer's own price) gives at this quantity: a person typed over it."""
    if item is None:
        return True
    target = _dec(offered) if offered is not None else _dec(item.rate_for(_dec(quantity)))
    return _dec(rate) != target


def breaks_text(item, money=_fmt) -> str:
    """The item's quantity price breaks as one line, "1 to 99 ₹250 · 100+ ₹230 · 500+ ₹210"; "" when the list gives one rate. Shown beside the rate so the
    owner can see what a bigger order would cost without opening the rate list."""
    slabs = sorted(((_dec(q), _dec(r)) for q, r in (getattr(item, "slabs", None) or [])), key=lambda s: s[0])
    if item is None or not slabs:
        return ""
    parts = [f"1+ ₹{money(_dec(item.rate))}"] if slabs[0][0] > 1 else []
    parts += [f"{_fmt(q)}+ ₹{money(r)}" for q, r in slabs]
    return " · ".join(parts)
