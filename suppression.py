"""
Prism — the do-not-contact list
───────────────────────────────
Who Prism must never e-mail from this computer: people who said stop, addresses
that bounced for good, and anyone the owner adds by hand — a person ("asha@acme.in")
or a whole company ("@acme.in").

It is the file Leads' "Send all" has always honoured, `~/.prism/outreach_suppressed.txt`
(one address per line, plain text the owner can also edit), now shared. Before this
module Email ignored it, nothing showed it, and the "Do Not Contact" stage did not
feed it. The text file is unchanged, so every address already on it keeps working; a
small sidecar, `outreach_suppressed_notes.json`, remembers WHY and WHEN an entry was
added and from where, because India's DPDP Act asks a business to say where it got a
contact and to honour a request to stop.

Two rules the callers rely on:

  · Matching is pure. `matches(address, entries)` is a set lookup plus a domain check,
    so a send can call it on every recipient without touching the disk again.
  · Writers never raise into a send. A list that cannot be written is reported by the
    return value (0 added), never by an exception that stops mail that is going out.

Stdlib only, Qt-free. Every writer takes an optional `path`, which is how the tests
(and Leads' own send, whose path tests patch) keep this off the real ~/.prism.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import datetime

FILE = "outreach_suppressed.txt"
NOTES = "outreach_suppressed_notes.json"
_LOCK = threading.RLock()
_EMAIL = re.compile(r"^[a-z0-9._%+\-']+@[a-z0-9\-]+(\.[a-z0-9\-]+)+$")
_DOMAIN = re.compile(r"^[a-z0-9\-]+(\.[a-z0-9\-]+)+$")


def optouts_path() -> str:
    """The shared list. "~" is read at call time so a dev build's isolated home applies."""
    return os.path.join(os.path.expanduser("~"), ".prism", FILE)


def notes_path(path: str | None = None) -> str:
    return os.path.join(os.path.dirname(path or optouts_path()), NOTES)


def normalise(raw: str) -> str:
    """"Asha@Acme.in " → "asha@acme.in"; "acme.in" or "@acme.in" → "@acme.in"; "" when it
    is neither an address nor a domain."""
    s = " ".join(str(raw or "").split()).strip().strip("<>,;\"'").lower()
    if not s:
        return ""
    if s.startswith("@"):
        return s if _DOMAIN.match(s[1:]) else ""
    if "@" in s:
        return s if _EMAIL.match(s) else ""
    return "@" + s if _DOMAIN.match(s) else ""


def parse(text: str) -> tuple[list[str], list[str]]:
    """Entries out of free text or a CSV/TXT file: commas, semicolons, spaces and lines all
    separate. Returns (valid, rejected) — each once, valid in the order met."""
    valid, rejected, seen = [], [], set()
    lines = [ln for ln in str(text or "").splitlines() if not ln.lstrip().startswith("#")]   # a comment is a whole line
    for part in re.split(r"[\s,;]+", "\n".join(lines)):
        if not part:
            continue
        entry = normalise(part)
        if entry and entry not in seen:
            seen.add(entry)
            valid.append(entry)
        elif not entry and part.lower() not in ("email", "e-mail", "address", "emails"):
            rejected.append(part)
    return valid, rejected


def load(path: str | None = None) -> set[str]:
    """Every entry (addresses and "@domain"s). A missing or unreadable file is an empty set."""
    try:
        with open(path or optouts_path(), encoding="utf-8") as f:
            return {ln.strip().lower() for ln in f if ln.strip() and not ln.startswith("#")}
    except (OSError, UnicodeDecodeError):
        return set()


def matches(address: str, entries: set | frozenset | None = None) -> bool:
    """True when `address` is listed, or its company (or a parent domain) is."""
    a = " ".join(str(address or "").split()).lower()
    if not a:
        return False
    entries = load() if entries is None else entries
    if a in entries:
        return True
    domain = a.rpartition("@")[2] if "@" in a else ""
    while domain:
        if "@" + domain in entries:
            return True
        domain = domain.partition(".")[2]
    return False


def _read_notes(path: str | None = None) -> dict:
    try:
        with open(notes_path(path), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_atomic(target: str, text: str) -> None:
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".dnc-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add(entries, why: str = "", source: str = "", *, path: str | None = None,
        now: datetime | None = None) -> int:
    """Put addresses / domains on the list; returns how many were NEW. Never raises."""
    clean = []
    for raw in entries or ():
        e = normalise(raw)
        if e and e not in clean:
            clean.append(e)
    if not clean:
        return 0
    stamp = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    try:
        with _LOCK:
            have = load(path)
            new = [e for e in clean if e not in have]
            notes = _read_notes(path)
            for e in clean:                      # a reason is worth keeping even for a known entry
                if e not in notes:
                    notes[e] = {"why": str(why or "")[:200], "source": str(source or "")[:80], "at": stamp}
            if new:
                target = path or optouts_path()
                _write_atomic(target, "\n".join(sorted(have | set(new))) + "\n")
            _write_atomic(notes_path(path), json.dumps(notes, ensure_ascii=False, indent=1, sort_keys=True))
            return len(new)
    except OSError:
        return 0


def remove(entries, *, path: str | None = None) -> int:
    """Take entries off the list; returns how many were there. Never raises."""
    gone = {normalise(e) for e in entries or ()} - {""}
    if not gone:
        return 0
    try:
        with _LOCK:
            have = load(path)
            hit = gone & have
            if not hit:
                return 0
            _write_atomic(path or optouts_path(), "\n".join(sorted(have - hit)) + ("\n" if have - hit else ""))
            notes = _read_notes(path)
            for e in hit:
                notes.pop(e, None)
            _write_atomic(notes_path(path), json.dumps(notes, ensure_ascii=False, indent=1, sort_keys=True))
            return len(hit)
    except OSError:
        return 0


def records(path: str | None = None) -> list[dict]:
    """What the screen shows: [{"entry", "kind" ("address" | "company"), "why", "source", "at"}],
    newest first; entries with no note (older ones, hand-edited ones) sort last."""
    notes = _read_notes(path)
    out = []
    for e in load(path):
        n = notes.get(e) or {}
        out.append({"entry": e, "kind": "company" if e.startswith("@") else "address",
                    "why": str(n.get("why") or ""), "source": str(n.get("source") or ""),
                    "at": str(n.get("at") or "")})
    out.sort(key=lambda r: r["entry"])
    out.sort(key=lambda r: r["at"], reverse=True)       # newest first; entries with no date last
    return out


def import_text(text: str, why: str = "added from a list", source: str = "", *, path: str | None = None) -> tuple[int, list[str]]:
    """Add everything in `text`; returns (new entries, the pieces that were not addresses)."""
    valid, rejected = parse(text)
    return add(valid, why, source, path=path), rejected
