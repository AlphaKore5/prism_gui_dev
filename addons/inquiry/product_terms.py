"""
Inquiry — a different set of terms for each product line

Setell (custom PDF and DOCX templates), Mercura and Broadn keep a template per product line (competitor gap G10, docs/INQUIRY_COMPETITOR_GAP.md). A firm that sells
springs and fixtures does not promise the same delivery, validity or terms for both. Prism wrote one set of terms for everything.

`product_terms.csv` in the inquiry folder (save from Excel as CSV), one row per product line, matched to the rate list's Group (or Category / Type / Series) column:

    Group, Payment, Delivery, Validity days, Intro, Terms
    Springs, 50% advance, 2 weeks, 10, Special springs are made to order., Tolerances as per IS 4454;Packing extra
    Fixtures, 100% against proforma, 3-4 weeks, 15, , Goods once sold are not taken back

Blank cells keep the usual terms from Setup. An HSN/SAC column gives every item of that group its code when the rate list has none. "Terms" are separated with ";" and replace the numbered Terms & Conditions on the PDF. The line a quotation is
filed under is the group of its FIRST item. Qt-free and engine-free.
"""
from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass, field

FILENAME = "product_terms.csv"
HEADER = ["Group", "Payment", "Delivery", "Validity days", "Intro", "Terms", "HSN"]
_TEMPLATE_ROWS = [["Example group A", "50% advance", "2 weeks", "10", "Made to order.", "Tolerances as agreed;Packing extra", "7320"],
                  ["Example group B", "", "3-4 weeks", "", "", "", "9403"]]
VALIDITY_MAX = 365


@dataclass
class Terms:
    group: str
    payment: str = ""
    delivery: str = ""
    validity: int | None = None
    intro: str = ""
    terms: list = field(default_factory=list)
    hsn: str = ""


def path_in(folder: str) -> str:
    return os.path.join(folder, FILENAME)


def load(folder: str) -> dict:
    """group (lower case) → Terms. No file, no groups; a row with no group or no usable cell is skipped; the first row of a group wins."""
    if not folder:
        return {}
    try:
        with open(path_in(folder), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    except (OSError, UnicodeDecodeError, csv.Error):
        return {}
    if not rows:
        return {}
    head = [h.strip().lower() for h in rows[0]]

    def col(*names):
        return next((head.index(n) for n in names if n in head), -1)
    gi, pi, di, vi, ii, ti, hi = (col("group", "category", "type", "series", "family"), col("payment"), col("delivery"),
                                  col("validity days", "validity", "valid for"), col("intro", "introduction"), col("terms", "terms & conditions"),
                                  col("hsn", "hsn/sac", "hsn code", "sac"))
    if gi < 0:
        return {}
    out: dict = {}
    for row in rows[1:]:
        def cell(i):
            return row[i].strip() if 0 <= i < len(row) else ""
        group = cell(gi)
        if not group or group.lower() in out:
            continue
        digits = re.sub(r"\D", "", cell(vi))
        validity = int(digits) if digits and 0 < int(digits) <= VALIDITY_MAX else None
        terms = [t.strip() for t in re.split(r"[;\n]", cell(ti)) if t.strip()]
        hsn = re.sub(r"[^0-9A-Za-z]", "", cell(hi))[:8]
        entry = Terms(group, cell(pi), cell(di), validity, cell(ii), terms, hsn)
        if entry.payment or entry.delivery or entry.validity or entry.intro or entry.terms or entry.hsn:
            out[group.lower()] = entry
    return out


def ensure_template(folder: str) -> str:
    path = path_in(folder)
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(_TEMPLATE_ROWS)
    return path


def for_items(entries: dict, items: list) -> Terms | None:
    """The terms for a quotation whose first item is items[0] (None when there are no items, no groups, or that item's group has no row)."""
    if not entries or not items:
        return None
    group = str(getattr(items[0], "group", "") or "").strip().lower()
    return entries.get(group) if group else None


def fill_hsn(lines: list, items: list, entries: dict) -> None:
    """Give each line that has no HSN/SAC its product group's (the rate list rarely carries one). `lines` and `items` run in step: line i is item i, any extra
    lines (packing & forwarding) after them are left alone. A line that already has an HSN keeps it."""
    if not entries:
        return
    for line, item in zip(lines, items):
        if (getattr(line, "hsn", "") or "").strip():
            continue
        found = entries.get(str(getattr(item, "group", "") or "").strip().lower())
        if found is not None and found.hsn:
            line.hsn = found.hsn


def apply(quote, found: Terms | None) -> None:
    """Put the line's terms on the quotation. Blank cells change nothing; the quotation also remembers the intro and the replacement T&C list for the mail and
    the PDF."""
    quote.intro = ""
    quote.terms_override = []
    if found is None:
        return
    if found.payment:
        quote.terms.payment = found.payment
    if found.delivery:
        quote.terms.delivery = found.delivery
    if found.validity:
        quote.terms.validity_days = found.validity
    quote.intro = found.intro
    quote.terms_override = list(found.terms)
