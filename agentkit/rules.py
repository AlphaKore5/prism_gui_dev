"""May Prism do this on its own?

One pure function. It reads nothing from disk or the network: the caller gathers
the situation, so every rule can be tested by itself. The AI never decides any
of this.

The order matters: the first rule that applies wins (plan, section 3.3).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal
from enum import Enum
from typing import Mapping

from agentkit.contracts import INWARD, Action, JobSpec, Mode, Risk


class Verdict(Enum):
    DO = "do"            # run it now
    ASK = "ask"          # wait for the owner's yes
    TEAM = "team"        # wait for our person ("done for you")
    WAIT = "wait"        # try again later; nothing to ask
    REFUSE = "refuse"    # must not happen


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    rule: str            # which rule decided, for the record
    reason: str          # a sentence the owner can read


@dataclass(frozen=True)
class OwnerSettings:
    modes: Mapping[str, Mode] = field(default_factory=dict)   # job key -> mode; unset means ask
    amount_limit: Decimal = Decimal("100000")
    send_from: time = time(9, 0)
    send_until: time = time(19, 0)
    quiet_weekdays: frozenset[int] = frozenset({6})           # Monday is 0, so 6 is Sunday
    daily_send_limit: int = 50
    done_for_you: bool = False
    paused: bool = False

    def mode(self, job_key: str) -> Mode:
        return self.modes.get(job_key, Mode.ASK_FIRST)


@dataclass(frozen=True)
class Situation:
    now: datetime
    licensed: bool = True
    missing_details: tuple[str, ...] = ()       # of the job's `needs`, those not filled
    ledger_state: str = ""                      # what the ledger already holds for this key
    unconfirmed_facts: tuple[str, ...] = ()     # of the action's facts, those never confirmed
    new_recipients: tuple[str, ...] = ()        # addresses never written to before
    sent_today: int = 0


# The ledger states after which the same thing must not be started again.
_SETTLED = {
    "done": "This has already been done.",
    "running": "This is being done right now.",
    "unsure": "It may already have gone. Check before it is sent again.",
    "cancelled": "You said no to this.",
}


def decide(action: Action, job: JobSpec, settings: OwnerSettings, now: Situation,
           approved: bool = False) -> Decision:
    """`approved` means the owner has said yes to this very action: the rules
    that exist only to get that yes are skipped. The others still hold."""
    if action.job != job.key:
        raise ValueError(f"action is for {action.job!r}, not {job.key!r}")
    outward = job.risk not in INWARD

    if settings.paused and outward:
        return Decision(Verdict.WAIT, "paused", "Prism is paused.")
    if not now.licensed:
        return Decision(Verdict.REFUSE, "licence", "Your plan does not include this.")
    if now.missing_details:
        return Decision(Verdict.ASK, "missing_detail",
                        "I need this first: " + ", ".join(now.missing_details) + ".")
    if now.ledger_state in _SETTLED:
        return Decision(Verdict.REFUSE, "already", _SETTLED[now.ledger_state])
    if now.ledger_state == "waiting" and not approved:
        return Decision(Verdict.REFUSE, "already", "This is already waiting for you.")
    if now.ledger_state == "failed" and not approved:
        return Decision(Verdict.REFUSE, "failed", "It failed last time. It waits for you to try again.")
    if not outward:
        return Decision(Verdict.DO, "inward", "Reading and preparing is safe.")
    if job.risk is Risk.SEND and not action.recipients:
        return Decision(Verdict.REFUSE, "no_recipient", "There is nobody to send it to.")

    if not approved:
        ask = _needs_a_yes(action, job, settings, now)
        if ask is not None:
            return ask

    if job.risk is Risk.SEND:
        if now.sent_today + len(action.recipients) > settings.daily_send_limit:
            return Decision(Verdict.WAIT, "daily_limit", "Today's sending limit is reached.")
        if not approved and not _good_time(settings, now.now):
            return Decision(Verdict.WAIT, "hours", "I will send it in your sending hours.")

    if approved:
        return Decision(Verdict.DO, "approved", "You said yes.")
    if settings.done_for_you:
        return Decision(Verdict.TEAM, "team", "Our team will check it.")
    return Decision(Verdict.DO, "automatic", "This is within what you let me do on my own.")


def _needs_a_yes(action: Action, job: JobSpec, settings: OwnerSettings,
                 now: Situation) -> Decision | None:
    def ask(rule: str, reason: str) -> Decision:
        return Decision(Verdict.ASK, rule, reason)

    if not job.may_be_automatic:
        return ask("always_ask", "This always needs your yes.")
    if settings.mode(job.key) is Mode.ASK_FIRST:
        return ask("ask_first", "You asked me to check with you first.")
    if now.unconfirmed_facts:
        return ask("unconfirmed", "I have not checked this with you yet: "
                   + ", ".join(now.unconfirmed_facts) + ".")
    if action.discount:
        return ask("discount", "It includes a discount.")
    if action.amount is not None and action.amount > settings.amount_limit:
        return ask("amount", f"It is above your limit of ₹{settings.amount_limit:,.0f}.")
    if now.new_recipients:
        return ask("new_recipient", "I have never written to "
                   + ", ".join(now.new_recipients) + " before.")
    return None


def _good_time(settings: OwnerSettings, moment: datetime) -> bool:
    if moment.weekday() in settings.quiet_weekdays:
        return False
    return settings.send_from <= moment.time() < settings.send_until
