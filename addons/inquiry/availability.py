"""
Inquiry — what is in stock, and how long the rest takes

Pactle and Springs3d put stock beside the price; Broadn and Springs3d promise a lead time (competitor gaps G13 and G9, docs/INQUIRY_COMPETITOR_GAP.md).
A Gujarat trader quotes "ready stock" or "7 days" in the same breath as the rate. The numbers come from an ordinary spreadsheet the owner exports from
Tally or types, `availability.csv` in the inquiry folder:

    Code, In stock, Lead time
    1128K, 120,                      <- ready stock
    1129K, 0, 7 days                 <- none in stock, 7 days
    T-55, 20, 3 weeks                <- 20 ready, the rest in 3 weeks

For each quotation line Prism says one of: Ready stock · Part stock (N ready, the rest <lead time>) · Not in stock (<lead time>) — and says nothing for a code the
file does not list (it never guesses). The words go beside the line in the quote window and, as the quotation's note, on the PDF and in the text copy.
Read-only: nothing is ever taken out of stock. Qt-free and engine-free.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

FILENAME = "availability.csv"
HEADER = ["Code", "In stock", "Lead time"]
_TEMPLATE_ROWS = [["ABC-100", "120", ""], ["ABC-200", "0", "7 days"], ["ABC-300", "20", "3 weeks"]]

READY, PART, NONE = "ready", "part", "none"


@dataclass
class Entry:
    code: str
    stock: Decimal | None
    lead: str = ""


@dataclass
class Status:
    kind: str           # READY | PART | NONE
    text: str


def _num(text):
    text = str(text or "").replace(",", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value >= 0 else None


def path_in(folder: str) -> str:
    return os.path.join(folder, FILENAME)


def load(folder: str) -> dict[str, Entry]:
    """code (lower case) → Entry. A missing or unreadable file is an empty answer; a row with no code is skipped; a stock that is not a number is "unknown"."""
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
    ci, si, li = col("code", "item code", "item"), col("in stock", "stock", "qty", "quantity"), col("lead time", "lead", "delivery")
    if ci < 0:
        return {}
    out = {}
    for row in rows[1:]:
        def cell(i):
            return row[i].strip() if 0 <= i < len(row) else ""
        code = cell(ci)
        if code:
            out[code.lower()] = Entry(code, _num(cell(si)), cell(li))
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


def _qty(value) -> str:
    return format(Decimal(value).normalize(), "f")


def status(entries: dict, code: str, quantity) -> Status | None:
    """The words for one line, or None when the file says nothing about this code (or does not know the stock)."""
    entry = entries.get((code or "").strip().lower()) if entries else None
    if entry is None or entry.stock is None:
        return None
    try:
        want = Decimal(str(quantity))
    except InvalidOperation:
        want = Decimal(1)
    lead = entry.lead.strip()
    if entry.stock >= want and want > 0:
        return Status(READY, "Ready stock")
    if entry.stock > 0:
        rest = f"the rest {lead}" if lead else "ask for the rest"
        return Status(PART, f"Part stock: {_qty(entry.stock)} ready, {rest}")
    return Status(NONE, f"Not in stock · {lead}" if lead else "Not in stock · confirm the lead time")


def note(pairs: list, entries: dict) -> str:
    """The quotation's availability note, one line per item the file covers: [(description, code, quantity)] → "Office chair: Ready stock\\n…". "" when none."""
    lines = []
    for description, code, quantity in pairs:
        found = status(entries, code, quantity)
        if found is not None:
            lines.append(f"{description}: {found.text}")
    return "\n".join(lines)
