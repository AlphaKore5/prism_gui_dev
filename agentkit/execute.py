"""From "here is something to do" to "it is done", through the rules and the ledger.

An add-on never runs its own action. It offers it to `submit`; what the rules
allow is later run by `run`, which is the only place a job's code is called.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Callable

from agentkit import ledger as L
from agentkit.contracts import Action, JobSpec, NotSent, Outcome
from agentkit.rules import Decision, OwnerSettings, Situation, Verdict, decide


def submit(book: L.Ledger, action: Action, job: JobSpec, settings: OwnerSettings,
           situation: Situation) -> Decision:
    """Decide, and write down what needs writing down. WAIT and REFUSE leave no
    row, so a job that must wait is simply offered again at the next look.
    An action missing a detail leaves none either: it is offered again once the
    detail is filled."""
    situation = replace(situation, ledger_state=book.state(action.idempotency_key))
    decision = decide(action, job, settings, situation)
    if decision.verdict is Verdict.DO:
        state = L.APPROVED
    elif decision.verdict in (Verdict.ASK, Verdict.TEAM) and decision.rule != "missing_detail":
        state = L.WAITING
    else:
        return decision
    if not book.add(action, state, decision.rule, decision.reason, situation.now):
        return Decision(Verdict.REFUSE, "already", "This is already on the list.")
    return decision


def approve(book: L.Ledger, key: str, job: JobSpec, settings: OwnerSettings,
            situation: Situation) -> Decision:
    """The owner (or our person) said yes to a waiting action. The rules that
    still apply after a yes are checked again, as things may have changed."""
    entry = book.get(key)
    if entry is None:
        return Decision(Verdict.REFUSE, "unknown", "I cannot find that any more.")
    situation = replace(situation, ledger_state=entry.state)
    decision = decide(entry.action, job, settings, situation, approved=True)
    if decision.verdict is Verdict.DO and entry.state != L.APPROVED:
        book.move(key, L.APPROVED, situation.now, "Approved")
    return decision


def decline(book: L.Ledger, key: str, now: datetime) -> None:
    book.move(key, L.CANCELLED, now, "You said no.")


def run(book: L.Ledger, key: str, do: Callable[[Action], Outcome],
        clock: Callable[[], datetime] = datetime.now) -> str:
    """Run an approved action once. Returns the state it ended in, or the state
    it was already in if somebody else had it.

    If the job raises NotSent, nothing left and it may be tried again. Any other
    error leaves us not knowing, so it is marked unsure and the owner is asked.
    """
    if not book.claim(key, clock()):
        return book.state(key)
    entry = book.get(key)
    assert entry is not None        # we have just claimed it
    note = ""
    try:
        outcome = do(entry.action)
    except NotSent as e:
        outcome, note = Outcome.FAILED, str(e)
    except Exception as e:          # noqa: BLE001 - anything else: we cannot know
        outcome, note = Outcome.UNSURE, f"{type(e).__name__}: {e}"
    final = {Outcome.DONE: L.DONE, Outcome.FAILED: L.FAILED, Outcome.UNSURE: L.UNSURE}[outcome]
    book.move(key, final, clock(), note)
    return final
