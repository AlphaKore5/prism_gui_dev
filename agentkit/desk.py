"""What happens to something Prism has ready: the owner sends it, turns it down,
or has said that kind of thing may go by itself.

The screen calls this; it holds no rules of its own. Every send goes through
agentkit.rules and is written in the ledger before anything leaves, so one
proposal can be sent once, however many times it is clicked or Prism restarts.

Going by itself is two steps with a gap between them: `queue` puts it in the
ledger as approved by the rules, and `release` sends it HOLD later, unless the
owner has stopped it. Looking writes nothing.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Callable

from agentkit import execute
from agentkit import ledger as L
from agentkit.contracts import JobSpec, Mode, Proposal
from agentkit.rules import Decision, OwnerSettings, Situation, Verdict, decide
from agentkit.store import JsonStore, StoreDamaged

# How long something going by itself waits first. The only real undo for e-mail.
HOLD = timedelta(minutes=10)
AUTOMATIC = "automatic"          # the rule that let it through without a click
WRONG = "That was wrong."


@dataclass(frozen=True)
class Item:
    proposal: Proposal
    state: str = ""          # "" not yet answered, or the ledger's: failed, unsure, approved
    why: str = ""            # for failed and unsure: what went wrong


@dataclass(frozen=True)
class Result:
    sent: bool
    state: str               # the ledger's, or "" when nothing was written
    why: str = ""


@dataclass(frozen=True)
class Done:
    key: str
    job: str
    summary: str
    when: datetime
    alone: bool                  # it went by itself
    wrong: bool                  # the owner said it should not have
    facts: tuple[str, ...]       # what it relied on


@dataclass(frozen=True)
class Queued:
    """Going by itself at `due`, unless stopped."""

    key: str
    job: str
    summary: str
    due: datetime


class Desk:
    def __init__(self, folder: str, clock: Callable[[], datetime] = datetime.now) -> None:
        self.folder = folder
        self.clock = clock
        self.hold = HOLD
        # Whatever was queued before Prism closed waits the full time again, so
        # nothing leaves the moment the computer is switched on.
        self.opened = clock()
        self._book: L.Ledger | None = None

    def _ledger(self, make: bool = True) -> L.Ledger | None:
        path = os.path.join(self.folder, "ledger.db")
        if self._book is None and (make or os.path.exists(path)):
            self._book = L.Ledger(path)
        return self._book

    def recover(self) -> None:
        """At start-up: anything that was mid-send when Prism closed becomes
        "unsure"."""
        book = self._ledger(make=False)
        if book is not None:
            book.recover(self.clock())

    # ── what the owner has chosen ───────────────────────────────────────
    def _store(self) -> JsonStore:
        return JsonStore(os.path.join(self.folder, "settings.json"))

    def settings(self) -> OwnerSettings:
        """The owner's choices. A file that cannot be read means ask about
        everything."""
        try:
            data = self._store().load()
            modes = {str(k): Mode(v) for k, v in dict(data.get("modes", {})).items()}
            return OwnerSettings(modes=modes, paused=bool(data.get("paused", False)))
        except (StoreDamaged, ValueError, TypeError):
            return OwnerSettings()

    def _save(self, settings: OwnerSettings) -> None:
        store = self._store()
        try:
            store.load()
        except StoreDamaged:
            os.replace(store.path, store.path + ".damaged")      # keep it, do not write over it
        store.save({"modes": {k: v.value for k, v in settings.modes.items()}, "paused": settings.paused})

    def set_mode(self, job_key: str, mode: Mode) -> None:
        now = self.settings()
        self._save(replace(now, modes={**now.modes, job_key: mode}))
        if mode is not Mode.JUST_DO:
            for queued in self.queued():
                if queued.job == job_key:
                    self.stop(queued.key)

    def set_paused(self, paused: bool) -> None:
        self._save(replace(self.settings(), paused=paused))
        if not paused:
            self.opened = self.clock()          # starting again: everything waits the full time once more

    def automatic_jobs(self) -> set[str]:
        return {k for k, v in self.settings().modes.items() if v is Mode.JUST_DO}

    # ── going by itself ──────────────────────────────────────────────────
    def queued(self) -> list[Queued]:
        """What is going by itself, soonest first."""
        book = self._ledger(make=False)
        if book is None:
            return []
        found = [Queued(e.action.idempotency_key, e.action.job, e.action.summary,
                        max(e.created, self.opened) + self.hold)
                 for e in book.in_state(L.APPROVED) if e.rule == AUTOMATIC]
        return sorted(found, key=lambda q: q.due)

    def would(self, proposal: Proposal, job: JobSpec, *, licensed: bool = True, missing: tuple = (),
              new_recipients: tuple = ()) -> Decision:
        """What the rules say about this going by itself now. Writes nothing."""
        situation = Situation(now=self.clock(), licensed=licensed, missing_details=missing,
                              new_recipients=new_recipients, sent_today=self.sent_today())
        return decide(proposal.action, job, self.settings(), situation)

    def queue(self, proposal: Proposal, job: JobSpec, **facts) -> bool:
        """Line it up to go by itself, if the rules allow that. Never for
        something already in the ledger: sent, stopped, failed or waiting."""
        book = self._ledger(make=False)
        if book is not None and book.get(proposal.action.idempotency_key) is not None:
            return False
        decision = self.would(proposal, job, **facts)
        if decision.verdict is not Verdict.DO:
            return False
        book = self._ledger()
        assert book is not None
        return book.add(proposal.action, L.APPROVED, AUTOMATIC, decision.reason, self.clock())

    def stop(self, key: str) -> None:
        """Do not send it by itself. It goes back to the list for the owner."""
        book = self._ledger(make=False)
        if book is not None and book.state(key) == L.APPROVED:
            book.move(key, L.WAITING, self.clock(), "Stopped.")

    def release(self, key: str, job: JobSpec, run: Callable, *, licensed: bool = True, missing: tuple = (),
                new_recipients: tuple = ()) -> Result:
        """Send something queued whose time has come. The rules are asked again:
        pause, hours, the daily limit and the owner's choice may have changed."""
        queued = next((q for q in self.queued() if q.key == key), None)
        book = self._ledger(make=False)
        if queued is None or book is None:
            return Result(False, "" if book is None else book.state(key))
        if self.clock() < queued.due:
            return Result(False, L.APPROVED)
        entry = book.get(key)
        assert entry is not None
        situation = Situation(now=self.clock(), licensed=licensed, missing_details=missing,
                              new_recipients=new_recipients, sent_today=self.sent_today())
        decision = decide(entry.action, job, self.settings(), situation)
        if decision.verdict is Verdict.WAIT:
            return Result(False, L.APPROVED, decision.reason)
        if decision.verdict is not Verdict.DO:
            self.stop(key)
            return Result(False, L.WAITING, decision.reason)
        state = execute.run(book, key, run, clock=self.clock)
        why = "" if state == L.DONE else book.history(key)[-1][1]
        return Result(state == L.DONE, state, why)

    # ── the owner ────────────────────────────────────────────────────────
    def waiting(self, proposals: list[Proposal]) -> list[Item]:
        """Those still needing the owner: not sent, not turned down, not
        already going by itself."""
        going = {q.key for q in self.queued()}
        proposals = [p for p in proposals if p.action.idempotency_key not in going]
        book = self._ledger(make=False)
        items = []
        for proposal in proposals:
            entry = None if book is None else book.get(proposal.action.idempotency_key)
            if entry is None:
                items.append(Item(proposal))
            elif entry.state in (L.WAITING, L.APPROVED):
                items.append(Item(proposal, entry.state))
            elif entry.state in (L.FAILED, L.UNSURE):
                items.append(Item(proposal, entry.state, book.history(entry.action.idempotency_key)[-1][1]))
        return items

    def send(self, proposal: Proposal, job: JobSpec, run: Callable, *, licensed: bool = True,
             missing: tuple = ()) -> Result:
        """The owner pressed Send. `run(action)` does the sending."""
        book = self._ledger()
        assert book is not None
        action, now = proposal.action, self.clock()
        if book.get(action.idempotency_key) is None:
            book.add(action, L.WAITING, "ask_first", "You asked me to check with you first.", now)
        self.stop(action.idempotency_key)       # if it was going by itself, this is now the owner's send
        situation = Situation(now=now, licensed=licensed, missing_details=missing, sent_today=self.sent_today())
        decision = execute.approve(book, action.idempotency_key, job, OwnerSettings(), situation)
        if decision.verdict is not Verdict.DO:
            return Result(False, book.state(action.idempotency_key), decision.reason)

        def do(_stored):
            # What is run is what the owner was shown just now, not an older
            # copy kept from an earlier look.
            return run(action)

        state = execute.run(book, action.idempotency_key, do, clock=self.clock)
        why = "" if state == L.DONE else book.history(action.idempotency_key)[-1][1]
        return Result(state == L.DONE, state, why)

    def skip(self, proposal: Proposal) -> None:
        """ "Not this one". It is not offered again."""
        book = self._ledger()
        assert book is not None
        key, now = proposal.action.idempotency_key, self.clock()
        if book.get(key) is None:
            book.add(proposal.action, L.WAITING, "ask_first", "", now)
        execute.decline(book, key, now)

    def resolve(self, key: str, it_went: bool) -> None:
        """For an "unsure" one: the owner looked in their Sent folder."""
        book = self._ledger()
        assert book is not None
        book.move(key, L.DONE if it_went else L.FAILED, self.clock(),
                  "You said it went." if it_went else "You said it did not go.")

    def done_items(self) -> list[Done]:
        """Everything that went today, newest first."""
        book = self._ledger(make=False)
        if book is None:
            return []
        start = self.clock().replace(hour=0, minute=0, second=0, microsecond=0)
        found = []
        for e in book.in_state(L.DONE, since=start):
            notes = [note for _state, note in book.history(e.action.idempotency_key)]
            found.append(Done(e.action.idempotency_key, e.action.job, e.action.summary, e.updated,
                              e.rule == AUTOMATIC and "Approved" not in notes, WRONG in notes, e.action.facts_used))
        return found

    def done_today(self) -> list[tuple[str, datetime, bool]]:
        """(what, when, whether it went by itself), newest first."""
        return [(d.summary, d.when, d.alone) for d in self.done_items()]

    def was_wrong(self, done: Done) -> None:
        """The owner says it should not have gone. That kind of thing asks first
        from now on."""
        book = self._ledger()
        assert book is not None
        book.note(done.key, WRONG, self.clock())
        self.set_mode(done.job, Mode.ASK_FIRST)

    def sent_today(self) -> int:
        return len(self.done_today())

