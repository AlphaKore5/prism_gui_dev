"""What Inquiry asks the owner once, and remembers.

A price the rate list does not have, and the few business details a quotation
prints. Past quotations are read so the question can say what was charged last
time, but a price is never used until the owner has said it (plan, D8).

Prices are kept beside the register, in prism_learned.json. Business details go
where the Inquiry screen already keeps them, so it shows the same thing.
"""
from __future__ import annotations

import csv
import os
import re
from decimal import Decimal, InvalidOperation

import core_bridge as CB
import i18n
import inquiry_config
from addons.inquiry import autoquote, profile, receivables
from agentkit import details
from agentkit.contracts import Question
from agentkit.facts import CONFIRMED, CORRECTED, Facts
from agentkit.pages import plain

LEARNED = "prism_learned.json"
_PAST_FILES = 400                    # quotation files read for "last time you charged"


def _settings(cfg: dict) -> dict:
    return inquiry_config.settings_of(cfg) or {}


def _folder(cfg: dict) -> str:
    return _settings(cfg).get("folder", "")


def store(cfg: dict) -> Facts:
    return Facts(os.path.join(_folder(cfg), LEARNED))


# ── prices ───────────────────────────────────────────────────────────────

def price_key(product: str) -> str:
    return "price:" + plain(product)


def _quantity(row: dict) -> Decimal:
    found = re.search(r"\d[\d,]*(\.\d+)?", row.get("Quantity", "") or "")
    return Decimal(found.group(0).replace(",", "")) if found else Decimal(0)


def told_price(cfg: dict, product: str) -> Decimal | None:
    """The price the owner gave for exactly this, or None."""
    if not product.strip() or not _folder(cfg):
        return None
    fact = store(cfg).get(price_key(product))
    if fact is None or fact.status not in (CONFIRMED, CORRECTED):
        return None
    return Decimal(fact.value)


def quote_line(cfg: dict, row: dict):
    """One priced line from what the owner told Prism, or None."""
    product = (row.get("Product asked") or "").strip()
    rate, quantity = told_price(cfg, product), _quantity(row)
    if rate is None or quantity <= 0:
        return None
    return CB.get_quoting().QuoteLine(product, quantity, "nos", rate, "", basis="your price")


def past_prices(folder: str) -> dict:
    """What earlier quotations charged: product -> (rate, quotation no, date)."""
    found: dict[str, tuple] = {}
    files = []
    for here, _dirs, names in os.walk(folder):
        files += [os.path.join(here, n) for n in names if n.lower().endswith(".csv")]
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    for path in files[:_PAST_FILES]:
        try:
            with open(path, encoding="utf-8-sig", newline="") as f:
                lines = list(csv.reader(f))
        except (OSError, ValueError, csv.Error):
            continue
        if not lines or not lines[0] or lines[0][0] != "Quotation no":
            continue
        number = lines[0][1] if len(lines[0]) > 1 else ""
        when = next((r[1] for r in lines[:6] if len(r) > 1 and r[0] == "Date"), "")
        for r in lines:
            if len(r) >= 6 and r[0].isdigit():
                try:
                    found.setdefault(plain(r[1]), (Decimal(r[5].replace(",", "")), number, when))
                except InvalidOperation:
                    continue
    return found


def price_questions(cfg: dict, rows: list, items: list) -> list[Question]:
    """One question per product that an enquiry is waiting on and nothing prices."""
    asked: dict[str, tuple] = {}
    for row in reversed(rows):
        product = (row.get("Product asked") or "").strip()
        status = (row.get("Status") or "").strip() or CB.get_register().NEW
        if status != CB.get_register().NEW or (row.get("Quotation no") or "").strip():
            continue
        if not product or not row.get("Email") or _quantity(row) <= 0 or told_price(cfg, product) is not None:
            continue
        if items and autoquote.plan(row, items).requests:       # the rate list knows it
            continue
        key = price_key(product)
        who = row.get("Customer") or row.get("Email", "")
        asked.setdefault(key, (product, []))[1].append(("inquiry:" + row.get("Inquiry no", ""), who))
    if not asked:
        return []
    before = past_prices(_folder(cfg))
    questions = []
    for key, (product, waiting) in asked.items():
        hint = i18n.t("For {who}.").replace("{who}", ", ".join(dict.fromkeys(w for _r, w in waiting)))
        suggestion = ""
        last = before.get(plain(product))
        if last:
            rate, number, when = last
            hint += " " + (i18n.t("Last time you charged {money} (quotation {no}, {date}).")
                           .replace("{money}", receivables.rupees(rate)).replace("{no}", number)
                           .replace("{date}", when))
            suggestion = str(rate)
        questions.append(Question(key, i18n.t("What do you charge for one “{product}”?").replace(
            "{product}", product), "quotes", tuple(r for r, _w in waiting), hint, suggestion))
    return questions


# ── customers never to remind ────────────────────────────────────────────

def never_remind(cfg: dict, name: str) -> None:
    store(cfg).tell("never:" + plain(name), "inquiry", "yes", i18n.t("Never remind {who}").replace("{who}", name))


def may_remind(cfg: dict, name: str) -> bool:
    if not _folder(cfg) or not plain(name or ""):
        return True
    fact = store(cfg).get("never:" + plain(name))
    return fact is None or fact.status not in (CONFIRMED, CORRECTED)


# ── business details ─────────────────────────────────────────────────────

def _details() -> list[tuple[str, str, str, tuple]]:
    """(key, question, name, where it lives in Inquiry's settings)."""
    return [
        ("company.name", i18n.t("What is your company called?"), i18n.t("Company name"), ("company",)),
        ("company.gstin", i18n.t("What is your GST number?"), i18n.t("GST number"), ("profile", "gstin")),
        ("company.address", i18n.t("What address should quotations show?"), i18n.t("Address"),
         ("profile", "address")),
        ("terms.payment", i18n.t("How do customers pay you?"), i18n.t("Payment terms"), ("terms", "payment")),
        ("terms.delivery", i18n.t("How long does delivery take?"), i18n.t("Delivery time"), ("terms", "delivery")),
    ]


def _read(settings: dict, where: tuple) -> str:
    value = settings
    for part in where:
        value = (value or {}).get(part, "") if isinstance(value, dict) else ""
    return str(value or "").strip()


def detail_questions(cfg: dict) -> list[Question]:
    settings = _settings(cfg)
    return [Question(key, question, "know") for key, question, _name, where in _details()
            if not _read(settings, where)]


def known(cfg: dict) -> list[tuple[str, str, str]]:
    """(key, name, value) for everything Prism knows and the owner can change."""
    settings = _settings(cfg)
    found = [(key, name, _read(settings, where)) for key, _q, name, where in _details() if _read(settings, where)]
    if _folder(cfg):
        found += [(f.key, f.text, "") for f in store(cfg).about("inquiry")]
    return found


def answer(cfg: dict, key: str, value: str, product: str = "") -> None:
    """Keep what the owner typed. ValueError carries a sentence for them."""
    value = value.strip()
    if not value:
        raise ValueError(i18n.t("Type an answer first."))
    if key.startswith("price:"):
        try:
            rate = Decimal(value.lower().replace("rs.", "").replace("rs", "").replace("₹", "").replace(",", "").strip())
        except InvalidOperation:
            raise ValueError(i18n.t("Type just the price, like 480.")) from None
        if rate <= 0:
            raise ValueError(i18n.t("The price has to be more than zero."))
        text = i18n.t("{product}: {money} each").replace("{product}", product or key[6:])
        store(cfg).tell(key, "inquiry", str(rate), text.replace("{money}", receivables.rupees(rate)))
        return
    where = next((w for k, _q, _n, w in _details() if k == key), None)
    if where is None:
        raise ValueError(i18n.t("I do not know that question."))
    if key == "company.gstin":
        value = details.clean(key, value)
    settings = dict(_settings(cfg))
    if len(where) == 1:
        settings[where[0]] = value
    else:
        group = dict(settings.get(where[0]) or {})
        group[where[1]] = value
        if key == "company.gstin":
            group["state"] = profile.state_from_gstin(value) or group.get("state", "")
        settings[where[0]] = group
    cfg["inquiry"] = settings
    CB.config.save(cfg)


def forget(cfg: dict, key: str) -> None:
    """Ask about this price again next time, or allow reminders again."""
    if key.startswith(("price:", "never:")) and store(cfg).get(key) is not None:
        store(cfg).forget(key)
