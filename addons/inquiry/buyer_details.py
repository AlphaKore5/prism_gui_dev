"""
Inquiry — who the quotation is to, in full

A TallyPrime-style quotation names the buyer with address, GSTIN, state and code, an optional Consignee (ship to), the enquiry date, the buyer's own reference and the
destination; the state of the GSTIN decides CGST+SGST or IGST (23-Dec-2026: the owner's template, docs/INQUIRY_COMPETITOR_GAP.md). The register has the buyer's name,
address for mail, contact and phone; the rest is typed once on the quote window and kept: on the inquiry's own row (extra columns the register keeps) and in
`buyer_details.json` beside it, by customer, so the next quotation to the same buyer fills itself.

Qt-free and engine-free.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import date

from addons.inquiry import profile as P

FILENAME = "buyer_details.json"
ROW_FIELDS = {"address": "Buyer address", "gstin": "Buyer GSTIN", "ship_to": "Ship to", "other_ref": "Their reference", "destination": "Destination"}
KEYS = tuple(ROW_FIELDS)


def _clean(text) -> str:
    """Lines kept, runs of spaces and blank lines squeezed, tabs gone."""
    lines = [" ".join(str(x).split()) for x in str(text or "").replace("\t", " ").splitlines()]
    return "\n".join(x for x in lines if x)


def customer_key(row: dict) -> str:
    email = (row.get("Email") or "").strip().lower()
    name = " ".join((row.get("Customer") or "").lower().split())
    return email or name


def from_row(row: dict) -> dict:
    return {k: _clean(row.get(col)) for k, col in ROW_FIELDS.items()}


def load(folder: str) -> dict:
    try:
        with open(os.path.join(folder, FILENAME), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def recall(folder: str, row: dict) -> dict:
    """What is known about this buyer: the row's own columns first, then the book (by address, then by name). Only address, GSTIN and ship-to are
    book-worthy; a reference and a destination belong to one enquiry."""
    out = from_row(row)
    if not folder:
        return out
    book = load(folder)
    for key in (customer_key(row), " ".join((row.get("Customer") or "").lower().split())):
        saved = book.get(key) if key else None
        if isinstance(saved, dict):
            for k in ("address", "gstin", "ship_to"):
                if not out[k]:
                    out[k] = _clean(saved.get(k))
            break
    return out


def remember(folder: str, row: dict, values: dict) -> None:
    """Keep what was typed on the row (its extra columns) and in the book. A blank value clears the row's column; the book only learns non-blank ones."""
    clean = {k: _clean(values.get(k)) for k in KEYS}
    for k, col in ROW_FIELDS.items():
        if clean[k]:
            row[col] = clean[k]
        else:
            row.pop(col, None)
    name = " ".join((row.get("Customer") or "").lower().split())
    keys = [k for k in dict.fromkeys((customer_key(row), name)) if k]            # by address and by name: the next mail may come from a colleague
    if not folder or not keys or not any(clean[k] for k in ("address", "gstin", "ship_to")):
        return
    book = load(folder)
    for key in keys:
        entry = dict(book.get(key) or {})
        for k in ("address", "gstin", "ship_to"):
            if clean[k]:
                entry[k] = clean[k]
        book[key] = entry
    try:
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=FILENAME + ".", dir=folder)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(book, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, os.path.join(folder, FILENAME))
    except OSError:
        pass


def gstin_state(gstin: str) -> str:
    """The state a well-formed GSTIN starts with (its first two digits), "" when it is not one."""
    g = (gstin or "").strip().upper()
    return P.state_from_gstin(g) if not P.gstin_problem(g) else ""


def problem(values: dict) -> str:
    return P.gstin_problem(values.get("gstin", ""))


def apply(quote, row: dict, values: dict) -> None:
    """Put the buyer's details on the quotation object the PDF draws. The state comes from the GSTIN when it is well formed and the quotation has no state yet."""
    quote.buyer_address = values.get("address", "")
    quote.buyer_gstin = (values.get("gstin") or "").upper()
    quote.ship_to = values.get("ship_to", "")
    quote.other_ref = values.get("other_ref", "")
    quote.destination = values.get("destination", "")
    quote.buyer_phone = (row.get("Phone") or "").strip()
    received = _day(row.get("Date received"))
    quote.enquiry_date = received
    if not getattr(quote, "buyer_state", "") and gstin_state(quote.buyer_gstin):
        quote.buyer_state = gstin_state(quote.buyer_gstin)


_DATES = ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%Y")


def _day(text) -> date | None:
    from datetime import datetime
    text = str(text or "").strip()
    for fmt in _DATES:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None
