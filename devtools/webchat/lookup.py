"""The one box: type a name or a number, see the enquiry, its quotation or the bill.

Read only. It never sends, and it drops any "yes" that was waiting, so that a
later "yes" cannot send something that is no longer on screen. The search is the
one Prism Today uses (agentkit/pages.py over the enquiry add-on's records), and
the figures are read from the sheet saved beside the quotation, never worked out
again.
"""
from __future__ import annotations

import csv
import os
import re
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation

import core_bridge as CB
import licensing
from addons.inquiry.agent import AGENT
from agentkit import pages

# Words people put around a name or a number: "show Mehta's quotation", "Mehta no bhav".
_FILLER = frozenset("show find search open see get give me the a an of for to from quotation quote quotations enquiry "
                    "inquiry bill invoice details detail status my please pls ka ki ke ni nu no bhav dikhao batao".split())
# An enquiry or quotation number: "nothing found" is then an answer. Any other line that finds
# nothing is left to the rest of the chat, so that "open ..." and "show ..." commands keep working.
_NUMBERED = re.compile(r"\b(INQ|QTN)[-/ ]?\d", re.I)
_SEARCH = re.compile(r"^\s*(show|find|search|open)\b", re.I)
_LISTED = 8


# What a saved "Rate source" means, in the owner's words. Anything else is shown as it was saved.
_SOURCES = {"rate list": "your price list", "customer price": "this customer's agreed price", "your price": "a price you gave",
            "entered by hand": "typed by hand", "matched by AI": "your price list, item matched by AI: please check",
            "": "source not recorded"}


def price_from(basis: str) -> str:
    """Where one line's price came from, for the screen."""
    first, comma, rest = (basis or "").partition(", ")          # "rate list, less 5%"
    return _SOURCES.get(first, first) + comma + rest


def _button(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    """The same shape as chat.say, which cannot be imported from here."""
    return {"text": text, "buttons": [*buttons, _button("Check it yourself", "view", name="inquiries")], **more}


def _rupees(text: str) -> str:
    try:
        return f"Rs. {Decimal(text.replace(',', '')):,.2f}"
    except InvalidOperation:
        return text


def _words(said: str) -> str:
    """What is left of the line to search for, or "" when it is too little."""
    kept = [w for w in re.split(r"\s+", re.sub(r"['’]s\b|[?!,:]", " ", said)) if w and w.lower() not in _FILLER]
    query = " ".join(kept).strip(". ")
    return query if len(pages.plain(query)) >= 3 else ""


class Lookup:
    def lookup(self, said: str) -> dict | None:
        """An answer when the line names something on file, else None."""
        if not licensing.has("inbox"):
            return None
        query = _words(said)
        if not query:
            return None
        records = AGENT.records(self.cfg(), date.today())
        found = pages.search(records, query, limit=_LISTED + 1)
        if not found:
            if _NUMBERED.search(said):
                return _say(f"I found nothing for “{query}” in your enquiries or bills.")
            return None
        self.pending, self.draft, self.offer, self.asking = None, None, "", ""
        if len(found) == 1:
            return self._show(found[0])
        buttons = [_button((f"{r.title} · {r.subtitle}" if r.subtitle else r.title)[:70], "lookup_open", id=r.id)
                   for r in found[:_LISTED]]
        more = " There are more: type the number or another word." if len(found) > _LISTED else ""
        return _say(f"I found these for “{query}”. Which one?{more}", *buttons)

    def lookup_instead(self, said: str) -> dict | None:
        """While a question is open: a search or a customer's name is not the answer to it."""
        if not licensing.has("inbox"):
            return None
        if not (_SEARCH.search(said) or _NUMBERED.search(said)):
            typed = {pages.plain(w) for w in _words(said).split()} - {""}
            if not typed or len(typed) > 3:
                return None
            names = (f"{r.title} {r.who}" for r in AGENT.records(self.cfg(), date.today()))
            if not any(typed <= {pages.plain(w) for w in name.split()} for name in names):
                return None
        return self.lookup(said)

    def lookup_open(self, id: str) -> dict:
        record = next((r for r in AGENT.records(self.cfg(), date.today()) if r.id == id), None)
        if record is None:
            return _say("That is no longer in your records.")
        self.pending, self.draft, self.offer, self.asking = None, None, "", ""
        return self._show(record)

    def lookup_make(self, no: str) -> dict:
        self.focus, self.draft, self.pending, self.asking = no, None, None, ""
        return self.prepare()

    def _show(self, record) -> dict:
        kind, _, ident = record.id.partition(":")
        if kind != "inquiry":
            return _say(f"{record.title} · {record.subtitle}\n" +
                        "\n".join(f"{label}: {value}" for label, value in record.facts))
        row = CB.get_register().find(self.rows(), ident)
        if row is None:
            return _say("That is no longer in your records.")
        self.focus = ident
        number = (row.get("Quotation no") or "").strip()
        if number:
            return self._show_quotation(record, row, number)
        asked = row.get("Product asked") or "not read yet"
        if row.get("Quantity"):
            asked += f", quantity {row['Quantity']}"
        status = (row.get("Status") or "").strip()
        head = f"{record.title} · {ident}" + (f" · {status}" if status else "")
        return _say(f"{head}\nAsked for: {asked}\n\nThere is no quotation yet.",
                    _button("Make the quotation", "lookup_make", no=ident))

    def _show_quotation(self, record, row, number: str) -> dict:
        sheet, path = self._sheet(row, number)
        value = (row.get("Quotation value") or "").strip()
        head = f"Quotation {number} · {record.title}"
        tail = f"Enquiry {row.get('Inquiry no', '')} · {(row.get('Status') or '').strip()}".rstrip(" ·")
        if not sheet:
            return _say(f"{head}\n" + (f"Value: {_rupees(value)}\n" if value else "") +
                        f"I could not open its saved sheet, so I cannot list the items.\n{tail}")
        dated = next((r[1] for r in sheet[:6] if len(r) > 1 and r[0] == "Date"), "")
        items = [f"• {r[1]}: {r[3]} {r[4]} × {_rupees(r[5])} = {_rupees(r[6])}\n   Price from: {price_from(r[7] if len(r) > 7 else '')}"
                 for r in sheet if len(r) >= 7 and r[0].isdigit()]
        totals = [f"{r[5]}: {_rupees(r[6])}" for r in sheet if len(r) >= 7 and not r[0] and r[5] and r[5] != "Rate"]
        text = "\n".join([head + (f" · {dated}" if dated else ""), *items, *totals, tail])
        from cards import sent_card                             # here, as cards reads price_from from this file
        card = sent_card(row, record.title, number, sheet)
        pdf = os.path.splitext(path)[0] + ".pdf"
        if not os.path.isfile(pdf):
            return _say(text, card=card)
        doc = secrets.token_urlsafe(8)
        self.docs[doc] = pdf
        return _say(text, card=card, doc=f"/doc/{doc}")

    def _sheet(self, row, number: str) -> tuple[list, str]:
        """The rows and path of the CSV Prism saved for this quotation number."""
        folder = (row.get("Folder") or "").strip() or self.folder
        if not os.path.isdir(folder):
            return [], ""
        stem = number.replace("/", "-").lower() + ".csv"
        for here, _dirs, names in os.walk(folder):
            for name in names:
                if name.lower() != stem:
                    continue
                path = os.path.join(here, name)
                try:
                    with open(path, encoding="utf-8-sig", newline="") as f:
                        sheet = list(csv.reader(f))
                except (OSError, ValueError, csv.Error):
                    continue
                if sheet and sheet[0][:2] == ["Quotation no", number]:
                    return sheet, path
        return [], ""
