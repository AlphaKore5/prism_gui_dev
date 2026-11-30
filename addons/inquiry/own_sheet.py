"""
Inquiry — the customer's own costing Excel: which cells, and the price it gives
───────────────────────────────────────────────────────────────────────────────
Saved under cfg["inquiry"]["own_sheet"]:

    {"path": "...xlsx", "inputs": {"wire": "Inputs!B1", "od": "Inputs!B2", ...}, "price": "'Cost sheet'!B9", "weight": "'Cost sheet'!B4"}

`inputs` keys are the product pack's fields (spec_packs.py); `price` is the price of ONE piece in their sheet, `weight` (optional) the
weight of one piece. `work_out()` puts the sizes read from an enquiry into those cells of a copy in memory, recalculates (excel_calc.py)
and reads the price; the file is never written. Qt-free.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Optional

from addons.inquiry import excel_calc as E
from addons.inquiry import spec_packs as S

INPUT_KEYS = ("wire", "od", "id", "free_length", "total_coils", "active_coils", "material", "ends", "finish", "type", "quantity")
_CACHE: dict = {}                       # path → ((mtime, size), Workbook)


def of(settings: dict) -> dict:
    v = (settings or {}).get("own_sheet")
    return dict(v) if isinstance(v, dict) else {}


def is_set(mapping: dict) -> bool:
    return bool(mapping.get("path") and mapping.get("price") and mapping.get("inputs"))


def workbook(path: str) -> E.Workbook:
    """The workbook, read again only when the file changed (the owner edits their rates in Excel between quotes)."""
    try:
        st = os.stat(path)
    except OSError:
        raise E.ExcelCalcError("The costing Excel is not at %s any more. Choose it again in Setup → Files." % path) from None
    stamp = (st.st_mtime_ns, st.st_size)
    hit = _CACHE.get(path)
    if hit is None or hit[0] != stamp:
        hit = (stamp, E.Workbook(path))
        _CACHE.clear()
        _CACHE[path] = hit
    return hit[1]


@dataclass
class SheetResult:
    price: Optional[Decimal] = None
    weight: Optional[Decimal] = None
    used: list = field(default_factory=list)            # [(label, cell, value)] put into their sheet
    missing: list = field(default_factory=list)         # labels of mapped cells with nothing to put in
    problem: str = ""                                   # why there is no price, in words


def _decimal(value) -> Optional[Decimal]:
    if isinstance(value, bool) or value is None or isinstance(value, E.XlError):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def work_out(mapping: dict, values: dict, quantity=None, pack: S.Pack = S.SPRINGS) -> SheetResult:
    """The price their sheet gives for these sizes. `values` keyed like the pack's fields (numbers or text); `quantity` fills the
    quantity cell when one is mapped."""
    out = SheetResult()
    if not is_set(mapping):
        out.problem = "The costing Excel is not set up: choose the file and the price cell in Setup → Files."
        return out
    try:
        book = workbook(mapping["path"])
    except E.ExcelCalcError as exc:
        out.problem = str(exc)
        return out
    given = dict(values or {})
    if quantity not in (None, ""):
        given["quantity"] = quantity
    inputs = {}
    for key, ref in (mapping.get("inputs") or {}).items():
        if not ref:
            continue
        f = pack.field(key)
        label = f.label if f else key
        value = given.get(key)
        if value in (None, ""):
            out.missing.append(label)
            continue
        number = _decimal(value)
        inputs[ref] = float(number) if number is not None and (f is None or f.kind == "number") else str(value)
        out.used.append((label, ref, value))
    if out.missing:
        out.problem = "Still needed for your sheet: %s." % ", ".join(out.missing)
        return out
    wanted = [mapping["price"]] + ([mapping["weight"]] if mapping.get("weight") else [])
    try:
        result = book.calculate(wanted, inputs)
    except E.ExcelCalcError as exc:
        out.problem = str(exc)
        return out
    price = result.get(mapping["price"])
    if isinstance(price, E.XlError):
        out.problem = "Your sheet gives %s in %s for these sizes — a lookup did not find them, or a cell divides by zero." % (
            price.code, mapping["price"])
        return out
    out.price = _decimal(price)
    if out.price is None:
        out.problem = "The price cell %s does not hold a number (%r)." % (mapping["price"], price)
        return out
    if mapping.get("weight"):
        out.weight = _decimal(result.get(mapping["weight"]))
    return out


def problems(mapping: dict) -> list:
    """What in their sheet Prism cannot work out, by cell, starting from the price (and weight) cells. [] = fine."""
    if not is_set(mapping):
        return []
    try:
        book = workbook(mapping["path"])
        return book.problems([mapping["price"]] + ([mapping["weight"]] if mapping.get("weight") else []))
    except E.ExcelCalcError as exc:
        return [str(exc)]
