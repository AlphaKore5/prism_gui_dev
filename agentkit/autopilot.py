"""One look at what may go by itself.

Called every minute while Prism is running. It lines up what the owner has let
Prism do on its own, takes back what no longer stands, and says which one thing
is due. It sends nothing itself: the caller does that off the screen's thread,
through `Desk.release`, which asks the rules once more.

One at a time. Three mails leaving in the same second, to three customers who
know each other, reads as a machine.

An add-on takes part by offering, besides `jobs`, `proposals`, `run` and
`missing`:

    taken(cfg) -> {job: why}            jobs something else already does by itself
    needs_mail(cfg, now) -> bool        its picture of who has replied is too old
    hold(cfg, proposal, now) -> str     why this one needs the owner, or ""
    new_recipients(cfg, action)         addresses never written to before
"""
from __future__ import annotations

from dataclasses import dataclass

from agentkit.contracts import Proposal
from agentkit.desk import Desk


@dataclass(frozen=True)
class Due:
    key: str
    agent: object
    licensed: bool
    proposal: Proposal


@dataclass(frozen=True)
class Look:
    changed: bool = False          # something was lined up or taken back
    needs_mail: bool = False       # nothing can go until the mail has been read
    due: Due | None = None


def look(desk: Desk, sources: list, cfg: dict) -> Look:
    """`sources` is (agent, licensed) for each add-on that can act."""
    settings = desk.settings()
    chosen = desk.automatic_jobs()
    if settings.paused or not chosen:
        return Look()
    changed = needs_mail = False
    due: Due | None = None
    now = desk.clock()

    for agent, licensed in sources:
        jobs = getattr(agent, "jobs", {})
        taken = agent.taken(cfg) if jobs else {}
        wanted = {j for j in jobs if j in chosen and j not in taken}
        mine = [q for q in desk.queued() if q.job in jobs]
        if not licensed or not wanted:
            for queued in mine:
                desk.stop(queued.key)
                changed = True
            continue
        if agent.needs_mail(cfg, now):
            needs_mail = True           # a reply may be sitting unread: send nothing
            continue

        offered = {p.action.idempotency_key: p for p in agent.proposals(cfg, now.date())}
        held = {key for key, p in offered.items() if agent.hold(cfg, p, now)}
        for queued in mine:
            if queued.job not in wanted or queued.key not in offered or queued.key in held:
                desk.stop(queued.key)
                changed = True
        missing = agent.missing(cfg)
        for key, p in offered.items():
            if p.action.job in wanted and key not in held:
                changed |= desk.queue(p, jobs[p.action.job], licensed=licensed, missing=missing,
                                      new_recipients=agent.new_recipients(cfg, p.action))
        if due is None:
            for queued in desk.queued():
                if queued.key in offered and queued.due <= now:
                    due = Due(queued.key, agent, licensed, offered[queued.key])
                    break
    return Look(changed, needs_mail, due)
