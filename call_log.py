"""
Prism — the calls made from this computer
───────────────────────────────────────────
One plain JSON file, `~/Documents/Prism Calls/calls.json`, one entry per call the owner noted after pressing Call. Leads and Inquiry both
write it and both show it, so it is one history wherever the call started. It lives at the top level, stdlib-only, so neither add-on has to
import the other.

Prism does not place the call and cannot hear it: the computer's calling app (Phone Link, or whatever takes a `tel:` link) does. So every
entry is what the owner said happened, never something measured.

    {"schema": 1, "calls": [{"id", "at": "YYYY-MM-DDTHH:MM", "number", "name", "company", "source": "leads" | "inquiry", "ref",
                             "outcome": one of OUTCOMES, "note", "follow_up": "YYYY-MM-DD" or "", "done": bool}]}

`done` closes a call-back. A later call to the same number closes the earlier ones: by reaching them, or by setting a new date.

A damaged file is set aside before a new one takes its name; a file a newer Prism wrote is never written over.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
import threading
import uuid

import paths

DEFAULT_DIR = paths.user_folder("Documents", "Prism Calls")
FILE = "calls.json"
SCHEMA = 1
KEEP = 5000
OUTCOMES = ("spoke", "no_answer", "busy", "wrong_number")

_LOCK = threading.RLock()


class CallLogError(Exception):
    """The history could not be written. The message is fit to show."""


def folder() -> str:
    return DEFAULT_DIR


def path(where: str = "") -> str:
    return os.path.join(where or folder(), FILE)


def dial_number(text) -> str:
    """What to put after `tel:` — the first number written in `text`, as digits with its leading "+" if it has one. "" when there is none.

    A cell often holds two numbers ("98250 11111 / 079-2345 6789"); joining their digits would dial a stranger."""
    raw = str(text or "")
    for mark in (",", ";", "/", "|", "\n", " or "):
        raw = raw.replace(mark, "\x00")
    for part in raw.split("\x00"):
        digits = "".join(ch for ch in part if ch.isdigit())
        if 6 <= len(digits) <= 15:
            return ("+" if part.strip().startswith("+") else "") + digits
    return ""


def same_number(a: str, b: str) -> bool:
    """+91 98250 11111, 098250 11111 and 9825011111 are one phone: compare the last ten digits."""
    a, b = "".join(c for c in a if c.isdigit()), "".join(c for c in b if c.isdigit())
    return bool(a) and a[-10:] == b[-10:]


def _read(where: str) -> tuple:
    """(state, entries): state is "ok", "missing", "damaged", "newer" or "unreadable". Never raises."""
    try:
        with open(path(where), "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return "missing", []
    except OSError:
        return "unreadable", []
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return "damaged", []
    version = data.get("schema") if isinstance(data, dict) else None
    if type(version) is int and version > SCHEMA:
        return "newer", []
    if type(version) is not int or version < 1 or not isinstance(data.get("calls"), list):
        return "damaged", []
    return "ok", [e for e in data["calls"] if isinstance(e, dict) and e.get("id") and e.get("number")]


def _write(where: str, state: str, entries: list) -> None:
    where = where or folder()
    try:
        os.makedirs(where, exist_ok=True)
        if state == "damaged":
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            os.rename(path(where), os.path.join(where, "calls.damaged-%s.json" % stamp))
        fd, tmp = tempfile.mkstemp(prefix=".calls-", suffix=".json", dir=where)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"schema": SCHEMA, "calls": entries[-KEEP:]}, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path(where))
    except OSError as e:
        raise CallLogError("The call history could not be saved: %s" % (e.strerror or e)) from e


def _for_writing(where: str) -> tuple:
    state, entries = _read(where)
    if state == "unreadable":
        raise CallLogError("The call history could not be read, so nothing was written over it.")
    if state == "newer":
        raise CallLogError("The call history was saved by a newer version of Prism. Update Prism to add to it.")
    return state, entries


def load(where: str = "") -> list:
    """Every call, newest first. A missing or unreadable file is an empty list: the screen must open whatever state the disk is in."""
    return list(reversed(_read(where)[1]))


def record(where: str = "", *, number: str, name: str = "", company: str = "", source: str = "", ref: str = "", outcome: str,
           note: str = "", follow_up: str = "", now: _dt.datetime | None = None) -> dict:
    """Append one call and return it."""
    if outcome not in OUTCOMES:
        raise ValueError("unknown outcome: %r" % (outcome,))
    entry = {"id": uuid.uuid4().hex, "at": (now or _dt.datetime.now()).strftime("%Y-%m-%dT%H:%M"), "number": str(number),
             "name": str(name or "").strip(), "company": str(company or "").strip(), "source": source, "ref": str(ref or ""),
             "outcome": outcome, "note": str(note or "").strip()[:2000], "follow_up": str(follow_up or ""), "done": False}
    with _LOCK:
        state, entries = _for_writing(where)
        if outcome == "spoke" or entry["follow_up"]:
            for old in entries:
                if old.get("follow_up") and not old.get("done") and same_number(old["number"], entry["number"]):
                    old["done"] = True
        entries.append(entry)
        _write(where, state, entries)
    return entry


def close_follow_up(where: str, call_id: str) -> bool:
    """Mark one call-back done. False when there is no such open call-back."""
    with _LOCK:
        state, entries = _for_writing(where)
        for e in entries:
            if e["id"] == call_id and e.get("follow_up") and not e.get("done"):
                e["done"] = True
                _write(where, state, entries)
                return True
    return False


def to_call_back(entries: list) -> list:
    """The open call-backs, soonest first."""
    return sorted((e for e in entries if e.get("follow_up") and not e.get("done")), key=lambda e: e["follow_up"])
