"""The letters that move an order along. Words only: whoever sends one decides when."""
from __future__ import annotations

import os
from dataclasses import dataclass

import core_bridge as CB
import i18n
import inquiry_config


@dataclass(frozen=True)
class Letter:
    subject: str
    body: str
    title: str                  # what the window showing it is called
    kind: str                   # how it is recorded once sent
    files: tuple = ()
    note: str = ""              # something to tell the owner before it goes


def money(cfg: dict, value) -> str:
    """The figure in the client's currency. A cell that cannot be read
    as one amount is shown exactly as typed — a letter must never print
    a guessed price, nor a blank where a figure was (review R7)."""
    text = inquiry_config.money_of(cfg, value)
    if not text and value not in (None, ""):
        return str(value).strip()
    return text


def details_reminder(cfg: dict, row: dict) -> Letter:
    q = inquiry_config.word(cfg, "quote").lower()
    return Letter(
        "Re: " + (row.get("Product asked") or ""),
        i18n.t("Following up on our question below — once we have "
               "the details we will send our {quote} the same day.")
        .replace("{quote}", q),
        i18n.t("Remind them about the details"), "details")


def order_reminder(cfg: dict, row: dict) -> Letter:
    """They said yes; the purchase order has not come."""
    po = inquiry_config.word(cfg, "po")
    return Letter(
        f"Re: {CB.get_register().quote_label(row)}",
        i18n.t("Thank you for confirming. Could you send the {po} "
               "so we can schedule production?").replace("{po}", po),
        i18n.t("Remind them for the {po}").replace("{po}", po), "reminder")


def advance_reminder(row: dict) -> Letter:
    return Letter(
        i18n.t("Proforma for {po}").replace("{po}", row.get("PO number", "")),
        i18n.t("A gentle reminder about the advance against our proforma "
               "for {po}. We will schedule the order as soon as it "
               "arrives.").replace("{po}", row.get("PO number", "")),
        i18n.t("Remind about the advance"), "reminder")


def proforma(cfg: dict, row: dict) -> Letter:
    """The latest quotation PDF goes with it when there is one."""
    register = CB.get_register()
    po = inquiry_config.word(cfg, "po")
    tax, _pct = inquiry_config.tax_of(cfg)
    value = money(cfg, row.get("Order value") or row.get("Quotation value", ""))
    folder = row.get("Folder", "")
    number = row.get("Quotation no", "")
    files = []
    if folder and number:
        latest = max(register.revision_of(row),
                     register.revision_on_disk(folder, number))
        for n in range(latest, -1, -1):
            path = os.path.join(folder, register.quote_file_name(number, n))
            if os.path.exists(path):
                files.append(path)
                break
    return Letter(
        i18n.t("Proforma for {po} {no}").replace("{po}", po)
        .replace("{no}", row.get("PO number", "")).strip(),
        i18n.t("Thank you for your {po} {no}. Our proforma for {value} "
               "including {tax} is below; we will schedule the order as "
               "soon as the advance arrives.")
        .replace("{po}", po).replace("{no}", row.get("PO number", ""))
        .replace("{value}", value).replace("{tax}", tax),
        i18n.t("Send the proforma"), "proforma", tuple(files),
        i18n.t("Prism does not make a separate proforma PDF; the "
               "quotation is attached.") if files else "")


def acknowledgement(cfg: dict, row: dict) -> Letter:
    po = inquiry_config.word(cfg, "po")
    tax, _pct = inquiry_config.tax_of(cfg)
    value = money(cfg, row.get("Order value") or row.get("Quotation value", ""))
    return Letter(
        i18n.t("Order acknowledgement — {po} {no}").replace("{po}", po)
        .replace("{no}", row.get("PO number", "")),
        i18n.t("Thank you for your {po} {no}. We confirm the order for "
               "{what}, {qty}, {value} including {tax}.")
        .replace("{po}", po).replace("{no}", row.get("PO number", ""))
        .replace("{what}", row.get("Product asked", ""))
        .replace("{qty}", row.get("Quantity", "")).replace("{value}", value)
        .replace("{tax}", tax),
        i18n.t("Send the order acknowledgement"), "ack")
