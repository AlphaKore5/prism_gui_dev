"""Quoting by product code with nobody at the window.

addons/inquiry/autoquote.py decides *whether* one enquiry may be quoted on its
own. This module is the rest of the job: which enquiries from a mail check,
writing the quotation to disk, the mail that carries it, and what to put on the
register row afterwards.

    chosen = pick(cfg, settings, result.new_inquiries, rows)
    for row, plan in chosen:
        quote, written, pdf = write(cfg, settings, row, plan, rows, root, fallback)
        mail = mail_for(cfg, settings, row, quote, written, pdf)
        ... send it ...
        mark_sent(row, quote)   or   mark_send_failed(row, why)

The caller saves the register.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import core_bridge as CB
import email_config
import i18n
from addons.inquiry import autoquote, buyer_details, customer_prices, documents, guardrail, product_terms, quote_blocks


@dataclass(frozen=True)
class Mail:
    cfg: dict                 # the settings of the account it is sent from
    recipients: list
    subject: str
    body: str
    files: list


def hold(row: dict, reason: str) -> None:
    """Leave it for a person, with the reason where they will see it."""
    row["Notes"] = ((row.get("Notes") or "") + " " + autoquote.held_note(reason)).strip()


def pick(cfg: dict, settings: dict, new_inquiries: list, register_rows: list, root: str = "") -> list | None:
    """The (row, plan) pairs from this check that may be quoted on their own.
    The others are noted as held on their rows.

    None means quoting by code does not apply at all (switched off, nothing
    new, or no rate list), so nothing was changed. A rate list that cannot be
    read raises.
    """
    if not autoquote.enabled(cfg) or not new_inquiries:
        return None
    rate_path = settings.get("rate_list", "")
    if not rate_path or not os.path.exists(rate_path):
        return None
    items = CB.get_quoting().load_rates(rate_path)
    register = CB.get_register()
    rules = customer_prices.load(root) if root else []
    chosen = []
    for item in new_inquiries:
        row = register.find(register_rows, item.inquiry_no)
        if row is None or (row.get("Quotation no") or "").strip():
            continue
        plan = autoquote.plan(row, items, getattr(item, "message", None), rules)
        if plan.ok and row.get("Email"):
            chosen.append((row, plan))
        else:
            reason = plan.reason or i18n.t("no email address to reply to")
            if autoquote.held_note(reason) not in (row.get("Notes") or ""):
                hold(row, reason)
    return chosen


def dress(cfg: dict, row: dict, quote, asked: list, root: str) -> None:
    """What the owner keeps for this buyer and these rate-list items: the buyer's
    details, the product line's own terms and HSN codes, the extra blocks."""
    buyer_details.apply(quote, row, buyer_details.recall(root, row))
    entries = product_terms.load(root)
    product_terms.apply(quote, product_terms.for_items(entries, asked))
    product_terms.fill_hsn(quote.lines, asked, entries)
    quote.blocks = quote_blocks.blocks(quote_blocks.of(cfg), asked, quote.total,
                                       lambda v: CB.get_quoting().indian_currency(v).removesuffix(".00"))


class Held(Exception):
    """This one waits for a person; the text says why."""


def write(cfg: dict, settings: dict, row: dict, plan, register_rows: list,
          root: str, fallback_folder: str, approved: bool = False) -> tuple:
    """Make the quotation and put its files in the inquiry's folder.
    Returns (quotation, the file written, the PDF or None). Raises Held, with
    nothing written, over the amount the owner asked to look at twice."""
    quote = autoquote.build_quotation(cfg, row, register_rows, plan.lines,
                                      autoquote.numbers_in_use(root))
    if not approved and guardrail.big_order(guardrail.of(cfg), quote.total):
        raise Held(i18n.t("the total is above the amount you asked to check before sending"))
    dress(cfg, row, quote, [r.item for r in plan.requests], root)
    folder = row.get("Folder", "") or fallback_folder
    os.makedirs(folder, exist_ok=True)
    written, pdf = documents.quotation_files(quote, settings, folder)
    CB.config.save_artifact(pdf or written, quote.number, kind="quote",
                            task=row.get("Inquiry no", "") or quote.number)
    return quote, written, pdf


def mail_for(cfg: dict, settings: dict, row: dict, quote, written, pdf) -> Mail | None:
    """The covering mail, from the default account. None if no account can send."""
    if not email_config.can_send(cfg):
        return None
    subject, body = autoquote.covering_mail(quote, settings)
    sender = email_config.default_sender(cfg)
    return Mail(
        email_config.cfg_for_sender(cfg, sender),
        [{"email": row.get("Email", ""), "name": row.get("Contact person", "")}],
        subject, body, [documents.attachment_for(written, pdf)])


def mark_sent(row: dict, quote) -> None:
    CB.get_register().mark_quoted(row, quote.number, quote.total)
    row["Notes"] = ((row.get("Notes") or "") + " " + i18n.t(
        "quoted automatically by code")).strip()


def mark_send_failed(row: dict, why: str) -> None:
    hold(row, i18n.t("send failed: {why}").format(why=why))
