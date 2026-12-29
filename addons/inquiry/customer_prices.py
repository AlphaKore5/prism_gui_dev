"""
Inquiry — a customer's own prices

Pactle, Setell, QuotifAI and Broadn all price a repeat buyer differently from the list ("customer-specific prices", competitor gap G6,
docs/INQUIRY_COMPETITOR_GAP.md). Prism quoted every customer the list rate.

The prices live in an ordinary spreadsheet the owner already knows how to edit, `customer_prices.csv` in the inquiry folder (save from Excel as CSV):

    Customer, Code, Discount %, Rate
    purchase@shaktiauto.in, , 5,                 <- 5% off every item for this address
    @acme.co.in, 1128K, , 230                    <- this exact rate for this code, anyone at acme.co.in
    Shakti Auto Industries, T-55, 8,             <- 8% off one code, matched by the customer's name

  · Customer: an e-mail address, a domain starting with @, or the customer's name as the register writes it (capitals ignored).
  · Code: blank means every item.  Rate beats Discount %; a code-specific line beats a blank-code line; address beats domain beats name.
  · The rate list itself is never changed, and a typed-over rate in the quote window still wins over everything.

Qt-free and engine-free; rates are Decimal and rounded to paise like every other rate.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

FILENAME = "customer_prices.csv"
HEADER = ["Customer", "Code", "Discount %", "Rate"]
_TEMPLATE_ROWS = [["purchase@example.com", "", "5", ""],
                  ["@example.co.in", "ABC-100", "", "230"],
                  ["Example Industries", "", "3", ""]]
_BYTE_ORDER_MARK = "\ufeff"


@dataclass
class Rule:
    customer: str
    code: str = ""
    discount: Decimal | None = None
    rate: Decimal | None = None

    @property
    def kind(self) -> int:
        """How specifically the customer is named: 3 address, 2 domain, 1 name."""
        if "@" in self.customer and not self.customer.startswith("@"):
            return 3
        return 2 if self.customer.startswith("@") else 1


def _dec(text):
    text = str(text or "").replace(",", "").replace("%", "").replace("₹", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value >= 0 else None


def path_in(folder: str) -> str:
    return os.path.join(folder, FILENAME)


def load(folder: str) -> list[Rule]:
    """The rules in the folder's file. A missing, empty or half-typed file is no rules; a row with a blank customer, or neither discount nor rate, is skipped."""
    if not folder:
        return []
    try:
        with open(path_in(folder), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    if not rows:
        return []
    head = [h.strip().lower().lstrip(_BYTE_ORDER_MARK) for h in rows[0]]

    def col(*names):
        for n in names:
            if n in head:
                return head.index(n)
        return -1
    ci, ki, di, ri = col("customer", "party"), col("code", "item code", "item"), col("discount %", "discount", "discount percent"), col("rate", "price")
    if ci < 0:
        return []
    out = []
    for row in rows[1:]:
        def cell(i):
            return row[i].strip() if 0 <= i < len(row) else ""
        customer = cell(ci)
        discount, rate = _dec(cell(di)), _dec(cell(ri))
        if not customer or (discount is None and rate is None):
            continue
        if discount is not None and discount > 100:
            continue
        out.append(Rule(customer, cell(ki), discount, rate))
    return out


def ensure_template(folder: str) -> str:
    """The file, created with three example lines if the owner has none yet (never overwritten)."""
    path = path_in(folder)
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(_TEMPLATE_ROWS)
    return path


def _applies(rule: Rule, email: str, name: str) -> bool:
    mine = rule.customer.strip().lower()
    email, name = (email or "").strip().lower(), " ".join((name or "").lower().split())
    if rule.kind == 3:
        return mine == email
    if rule.kind == 2:
        return bool(email) and email.endswith(mine)
    return bool(name) and " ".join(mine.split()) == name


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Offer:
    rate: Decimal
    why: str            # "5% off your list" / "agreed rate"
    rule: Rule


def offer(rules: list[Rule], email: str, name: str, code: str, list_rate) -> Offer | None:
    """The customer's price for this item, or None when they have none (use the list). Most specific rule wins; a fixed Rate beats a Discount %."""
    code = (code or "").strip().lower()
    best, best_key = None, None
    for rule in rules or []:
        if rule.code and rule.code.strip().lower() != code:
            continue
        if not _applies(rule, email, name):
            continue
        key = (1 if rule.code else 0, rule.kind, 1 if rule.rate is not None else 0)
        if best_key is None or key > best_key:
            best, best_key = rule, key
    if best is None:
        return None
    base = Decimal(str(list_rate))
    if best.rate is not None:
        return Offer(_round(best.rate), "agreed rate", best)
    return Offer(_round(base * (Decimal(100) - best.discount) / Decimal(100)), f"{best.discount.normalize():f}% off your list", best)
