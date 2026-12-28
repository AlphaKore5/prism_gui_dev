"""
Inquiry — who has this enquiry

Pactle, Setell, Streak and Gmelius all let a lead be given to a person and every person see "mine" (competitor gap G2, docs/INQUIRY_COMPETITOR_GAP.md). A register
nobody owns gets nobody's follow-up. The owner types the team's names once (Pipeline & wording → Your team); an enquiry is given to one of them from its
card; the board can show Everyone, My enquiries, Unassigned or one person.

The assignment is one more column of the register itself, "Assigned to": the register keeps columns it does not know (core.register._write), so it
travels with the shared file like every other column, opens in Excel, and needs no server. "Me" is saved per computer, with the rest of the settings.
Qt-free and engine-free.
"""
from __future__ import annotations

COLUMN = "Assigned to"
EVERYONE = ""               # board filter keys
MINE = "__mine__"
UNASSIGNED = "__none__"
NAME_MAX = 40
TEAM_MAX = 30


def clean_names(text) -> list[str]:
    """The names typed in the setup box: one per line (or comma separated), blanks dropped, duplicates (any capitals) dropped, short."""
    raw = text if isinstance(text, (list, tuple)) else str(text or "").replace(",", "\n").splitlines()
    out, seen = [], set()
    for name in raw:
        name = " ".join(str(name).split())[:NAME_MAX].strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out[:TEAM_MAX]


def settings_of(cfg: dict | None) -> dict:
    saved = ((cfg or {}).get("inquiry") or {}).get("team")
    saved = saved if isinstance(saved, dict) else {}
    members = clean_names(saved.get("members") or [])
    me = " ".join(str(saved.get("me") or "").split())
    me = next((m for m in members if m.lower() == me.lower()), "")      # "me" must be one of the team
    return {"members": members, "me": me}


def members(cfg: dict | None) -> list[str]:
    return settings_of(cfg)["members"]


def me(cfg: dict | None) -> str:
    return settings_of(cfg)["me"]


def on(cfg: dict | None) -> bool:
    """Teams are optional: with no names set the board, cards and drawer look exactly as before."""
    return bool(members(cfg))


def of(row: dict) -> str:
    return " ".join(str((row or {}).get(COLUMN) or "").split())


def assign(row: dict, name: str) -> None:
    """Give the row to `name`; an empty name takes it back."""
    name = " ".join(str(name or "").split())
    if name:
        row[COLUMN] = name
    else:
        row.pop(COLUMN, None)


def matches(row: dict, who: str, cfg: dict | None = None) -> bool:
    """The board filter: everyone, my enquiries, unassigned, or one named person."""
    if who == EVERYONE:
        return True
    have = of(row).lower()
    if who == UNASSIGNED:
        return not have
    if who == MINE:
        mine = me(cfg).lower()
        return bool(mine) and have == mine
    return have == str(who).lower()


def counts(rows: list[dict], cfg: dict | None = None) -> dict:
    """How many enquiries each filter would show, for the filter's own labels."""
    out = {EVERYONE: len(rows), UNASSIGNED: sum(1 for r in rows if not of(r))}
    for name in members(cfg):
        out[name] = sum(1 for r in rows if of(r).lower() == name.lower())
    out[MINE] = out.get(me(cfg), 0) if me(cfg) else 0
    return out
