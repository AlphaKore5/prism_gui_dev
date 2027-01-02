"""The record of every action, and the promise that nothing runs twice.

One SQLite file. An action's idempotency key is the primary key, so the same
thing can be written down once only; and `claim` moves it to "running" in one
statement, so of two processes that try, one gets it.

    waiting ──► approved ──► running ──► done
       │           │            ├─────► failed ──► approved (try again)
       └───────────┴──► cancelled└─────► unsure ──► done or failed (the owner says which)

"unsure" means Prism cannot tell whether it left. It is never retried by itself.
A row still "running" when Prism starts was interrupted: `recover` makes it
unsure.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterator

from agentkit.contracts import Action

WAITING, APPROVED, RUNNING = "waiting", "approved", "running"
DONE, FAILED, UNSURE, CANCELLED = "done", "failed", "unsure", "cancelled"

_ALLOWED = {
    WAITING: {APPROVED, CANCELLED},
    APPROVED: {RUNNING, CANCELLED, WAITING},
    RUNNING: {DONE, FAILED, UNSURE},
    FAILED: {APPROVED, CANCELLED},
    UNSURE: {DONE, FAILED},
    DONE: set(),
    CANCELLED: set(),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS actions (
    key TEXT PRIMARY KEY, job TEXT NOT NULL, summary TEXT NOT NULL, amount TEXT,
    recipients TEXT NOT NULL, facts TEXT NOT NULL, discount INTEGER NOT NULL, payload TEXT NOT NULL,
    state TEXT NOT NULL, rule TEXT NOT NULL, reason TEXT NOT NULL,
    created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS actions_by_state ON actions (state, updated);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, state TEXT NOT NULL,
    at TEXT NOT NULL, note TEXT NOT NULL
);
"""


class BadTransition(Exception):
    """The ledger was asked to move an action somewhere it may not go."""


@dataclass(frozen=True)
class Entry:
    action: Action
    state: str
    rule: str
    reason: str
    created: datetime
    updated: datetime


class Ledger:
    """Safe to share between threads: every call opens its own connection."""

    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            # A send must be on disk before it starts, even if the power goes.
            db.execute("PRAGMA synchronous=FULL")
            yield db
        finally:
            db.close()

    # ── writing ──────────────────────────────────────────────────────────
    def add(self, action: Action, state: str, rule: str, reason: str, now: datetime) -> bool:
        """Write a new action down. False if this key is already in the ledger."""
        if state not in (WAITING, APPROVED):
            raise BadTransition(f"an action starts as waiting or approved, not {state}")
        stamp = now.isoformat()
        row = (action.idempotency_key, action.job, action.summary,
               None if action.amount is None else str(action.amount),
               json.dumps(list(action.recipients)), json.dumps(list(action.facts_used)),
               int(action.discount), json.dumps(dict(action.payload)),
               state, rule, reason, stamp, stamp)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("INSERT INTO actions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK")
                return False
            self._note(db, action.idempotency_key, state, stamp, reason)
            db.execute("COMMIT")
        return True

    def move(self, key: str, to: str, now: datetime, note: str = "") -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state FROM actions WHERE key=?", (key,)).fetchone()
            if row is None or to not in _ALLOWED[row["state"]]:
                db.execute("ROLLBACK")
                was = "unknown" if row is None else row["state"]
                raise BadTransition(f"{key}: cannot go from {was} to {to}")
            db.execute("UPDATE actions SET state=?, updated=? WHERE key=?", (to, now.isoformat(), key))
            self._note(db, key, to, now.isoformat(), note)
            db.execute("COMMIT")

    def claim(self, key: str, now: datetime) -> bool:
        """Take an approved action to run it. True for exactly one caller."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            taken = db.execute("UPDATE actions SET state=?, updated=? WHERE key=? AND state=?",
                               (RUNNING, now.isoformat(), key, APPROVED)).rowcount == 1
            if taken:
                self._note(db, key, RUNNING, now.isoformat(), "")
            db.execute("COMMIT")
        return taken

    def note(self, key: str, text: str, now: datetime) -> None:
        """Add a line to an action's history without moving it."""
        with self._connect() as db:
            row = db.execute("SELECT state FROM actions WHERE key=?", (key,)).fetchone()
            if row is not None:
                self._note(db, key, row["state"], now.isoformat(), text)

    def recover(self, now: datetime) -> list[str]:
        """At start-up, by the one process that runs jobs: whatever was still
        running was interrupted, so we cannot know whether it went."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            keys = [r["key"] for r in db.execute("SELECT key FROM actions WHERE state=?", (RUNNING,))]
            for key in keys:
                db.execute("UPDATE actions SET state=?, updated=? WHERE key=?", (UNSURE, now.isoformat(), key))
                self._note(db, key, UNSURE, now.isoformat(), "Prism closed while doing this.")
            db.execute("COMMIT")
        return keys

    @staticmethod
    def _note(db: sqlite3.Connection, key: str, state: str, at: str, note: str) -> None:
        db.execute("INSERT INTO history (key, state, at, note) VALUES (?,?,?,?)", (key, state, at, note))

    # ── reading ──────────────────────────────────────────────────────────
    def get(self, key: str) -> Entry | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM actions WHERE key=?", (key,)).fetchone()
        return None if row is None else _entry(row)

    def state(self, key: str) -> str:
        entry = self.get(key)
        return "" if entry is None else entry.state

    def in_state(self, *states: str, since: datetime | None = None) -> list[Entry]:
        """Newest first."""
        marks = ",".join("?" * len(states))
        sql = f"SELECT * FROM actions WHERE state IN ({marks})"
        args: list[object] = list(states)
        if since is not None:
            sql += " AND updated >= ?"
            args.append(since.isoformat())
        with self._connect() as db:
            rows = db.execute(sql + " ORDER BY updated DESC, rowid DESC", args).fetchall()
        return [_entry(r) for r in rows]

    def history(self, key: str) -> list[tuple[str, str]]:
        """(state, note), oldest first."""
        with self._connect() as db:
            rows = db.execute("SELECT state, note FROM history WHERE key=? ORDER BY id", (key,)).fetchall()
        return [(r["state"], r["note"]) for r in rows]

    def has_written_to(self, address: str) -> bool:
        """Whether anything has ever been sent to this address from the ledger."""
        wanted = address.strip().lower()
        with self._connect() as db:
            rows = db.execute("SELECT recipients FROM actions WHERE state=?", (DONE,)).fetchall()
        return any(wanted == a.strip().lower() for r in rows for a in json.loads(r["recipients"]))


def _entry(row: sqlite3.Row) -> Entry:
    action = Action(
        job=row["job"], idempotency_key=row["key"], summary=row["summary"],
        amount=None if row["amount"] is None else Decimal(row["amount"]),
        recipients=tuple(json.loads(row["recipients"])), facts_used=tuple(json.loads(row["facts"])),
        discount=bool(row["discount"]), payload=json.loads(row["payload"]),
    )
    return Entry(action, row["state"], row["rule"], row["reason"],
                 datetime.fromisoformat(row["created"]), datetime.fromisoformat(row["updated"]))
