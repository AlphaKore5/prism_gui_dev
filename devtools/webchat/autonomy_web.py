"""What Prism may send without asking: one switch per job.

The limits are agentkit's (agentkit/rules.py). Even on "Just do it" it asks first about a new customer, a large amount or a
discount, sends only in office hours and waits ten minutes so the send can be stopped. On this screen two more hold for a
quotation: it waits for the owner unless the whole mail reads cleanly, and once the owner starts on it, it is theirs.
"""
from __future__ import annotations

import json
import logging
import re

import licensing
from addons.inquiry import autoquote, customer_prices, receivables
from addons.inquiry import jobs as J
from agentkit.contracts import Mode, NotSent
import core_bridge as CB

LOG = logging.getLogger("prism.webchat")
WORDS = re.compile(r"^(?:what (?:can|may|do) you (?:do|send) (?:without asking|without me)|(?:ask me|just do it) settings|"
                   r"automatic sending|send(?:ing)? by itself)$", re.I)
_MINE = "mine.json"
_SWITCHED = {J.SEND_QUOTE: "Quotations", J.FOLLOW_UP: "Follow-ups"}
_ALWAYS = ["Payment reminders, for now", "WhatsApp messages and broadcasts, because Meta charges for them",
           "Anything that spends credits or publishes a post"]


class Autonomy:
    # ── the screen ───────────────────────────────────────────────────────
    def autonomy(self, said: str = "") -> dict:
        settings, minutes = self.desk.settings(), int(self.desk.hold.total_seconds() // 60)
        follow = bool(self.cfg()["inquiry"].get("auto_followup"))
        jobs = [{"key": J.SEND_QUOTE, "name": "Send a quotation", "on": settings.mode(J.SEND_QUOTE) is Mode.JUST_DO,
                 "note": "Only when your price list has every item and their mail gives every quantity clearly."},
                {"key": J.FOLLOW_UP, "name": "Follow up a quiet quotation", "on": follow,
                 "note": "The reminder you would otherwise read and approve."}]
        rules = [f"I wait {minutes} minutes before sending, so you can stop it from Today's work.",
                 f"I still ask about a new customer, a discount, or an amount above {receivables.rupees(settings.amount_limit).removesuffix('.00')}.",
                 "I send between 9 in the morning and 7 in the evening, not on Sundays.",
                 "Always asks: " + "; ".join(_ALWAYS) + "."]
        if settings.paused:
            rules.insert(0, "You have paused me, so nothing goes by itself now.")
        card = {"title": "What I may send without asking", "about": said, "jobs": jobs, "rules": rules}
        text = "\n".join([*([said] if said else []), card["title"],
                          *(f"• {j['name']}: {'just do it' if j['on'] else 'ask me first'}" for j in jobs), *rules])
        return {"text": text, "buttons": [], "card": card}

    def autonomy_set(self, job: str, on: bool) -> dict:
        if job not in _SWITCHED or not isinstance(on, bool):
            return {"text": "That one always asks.", "buttons": []}
        if job == J.FOLLOW_UP:                      # setup asks this too, and the clock reads it from there
            cfg = self.cfg()
            cfg["inquiry"]["auto_followup"] = on
            self.save(cfg)
        self.desk.set_mode(job, Mode.JUST_DO if on else Mode.ASK_FIRST)     # switching off takes back what was lined up
        what = _SWITCHED[job]
        return self.autonomy(f"{what}: I will send them myself, within the limits below." if on else
                             f"{what}: I will ask you first. Anything already lined up now waits for you.")

    # ── what stays with the owner ────────────────────────────────────────
    def mine(self) -> list:
        return [str(k) for k in self._read(_MINE).get("keys") or []]

    def keep_for_me(self, key: str) -> None:
        """The owner has started on this one: it is not sent from under their hands."""
        kept = self.mine()
        if key not in kept:
            self._write(_MINE, json.dumps({"keys": [*kept, key][-2000:]}))
        self.desk.stop(key)

    def why_not_alone(self, cfg: dict, proposal) -> str:
        """Why this quotation needs the owner, or "" when it may go by itself."""
        action = proposal.action
        if action.job != J.SEND_QUOTE:
            return ""
        if action.idempotency_key in self.mine():
            return "You opened this one."
        try:
            row = CB.get_register().find(self.rows(), action.payload["inquiry"])
            items = self._items(cfg)
            message = self._message(row)
            plan = autoquote.plan(row, items, message, customer_prices.load(self.folder))
            asked = (message.body if message else "") or row.get("Product asked", "")
            if not plan.ok or self.doubts_about(plan.lines, asked):
                return "Their mail is not clear enough."
            priced, _quote = J._quote_for(cfg, row, self.rows(), items)
            if priced is None or _same(priced.lines) != _same(plan.lines):
                return "Their mail and the register do not agree."
        except Exception:                           # noqa: BLE001 — anything unreadable waits for a person
            LOG.warning("a quotation could not be checked, so it waits for the owner", exc_info=True)
            return "I could not check it."
        return ""

    def send_alone(self, cfg: dict, action):
        """A quotation going by itself: written and sent exactly as one the owner approves."""
        rows = self.rows()
        register = CB.get_register()
        row = register.find(rows, action.payload["inquiry"])
        if row is None or (row.get("Status") or register.NEW) != register.NEW or row.get("Quotation no"):
            raise NotSent("This enquiry has been dealt with already.")
        _plan, quote = J._quote_for(cfg, row, rows, self._items(cfg))
        if quote is None or str(quote.total) != action.payload["total"]:
            raise NotSent("The price has changed.")
        return self.mail_quote(cfg, row, quote, action.idempotency_key)


def _same(lines) -> list:
    return [(line.description, line.quantity, line.rate) for line in lines]
