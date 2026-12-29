"""Everything the customers have, kept in one Postgres database, so the website can move to another server or account.

Set DATABASE_URL and PRISM_CHAT_SECRET and the site is the same one wherever it runs (see MOVING.md). Without
DATABASE_URL nothing here is used and the folder on this computer is all there is.

Each customer has one folder (front.py) and every add-on reads and writes its files there, as on the desktop. This
copies each changed file to the database within seconds, locked with PRISM_CHAT_SECRET, and puts them all back when
the site starts on an empty computer. One server at a time: a new one asks the old one to save and step aside.

shortcut: whole files, not a table for each kind of record, and one server for everybody; make tables of the parts
that several servers must share when one server is too small.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import threading
import time
import zlib
from contextlib import contextmanager

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BIGGEST = 50 * 1024 * 1024
BEAT = 20                       # seconds between two looks at the database when nothing changed, while someone uses the site
REST = 600                      # and when nobody does: a free database (Neon) sleeps after 5 quiet minutes, and its hours are counted
GONE = 60                       # a server not heard from for this long has stopped, or is idle and has nothing left to save
SKIP_DIRS = {"__pycache__", "Library", ".cache"}
SKIP_FILES = ("worker.log", ".tmp", "-wal", "-shm", "-journal")
# a schema of its own: Supabase shows everything in "public" to its web API
TABLES = """
create schema if not exists prism_web;
create table if not exists prism_web.server (one int primary key check (one = 1), owner text not null default '', wanted text not null default '',
  last text not null default '', seen timestamptz not null default now(), probe bytea not null, machine text not null);
create table if not exists prism_web.files (space text, path text, sha text not null, stamp double precision not null, body bytea not null,
  saved timestamptz not null default now(), primary key (space, path));
create table if not exists prism_web.logins (mark text primary key, space text not null, at timestamptz not null default now());
"""


class Moved(Exception):
    """Another server has the site now."""


class Store:
    def __init__(self, url: str, secret: str, base: str, machine: str = ""):
        import psycopg                                          # only a site with a database needs it
        self._open = lambda: psycopg.connect(url, autocommit=True, connect_timeout=20, prepare_threshold=None)      # None: works behind a pooler too
        self.db, self.one = None, threading.RLock()
        self.base, self.spaces = base, os.path.join(base, "spaces")
        self.box = AESGCM(hashlib.sha256(b"prism-web-files:" + secret.encode()).digest())
        self.me = secrets.token_hex(8)
        self.known: dict = {}                                   # (space, path) -> (what the file looked like, its sha)
        self.told: set = set()
        self.looked, self.used = 0.0, time.time()               # used: when someone last had a page open (front.py)
        self.machine = machine
        with self._tx() as db:
            db.execute("select pg_advisory_xact_lock(7771)")    # two servers starting at once must not both make the tables
            db.execute(TABLES)
            db.execute("insert into prism_web.server (one, probe, machine) values (1, %s, %s) on conflict do nothing", (self._lock(b"prism", "probe"), machine))
            probe, self.machine = db.execute("select probe, machine from prism_web.server").fetchone()
        try:
            self._unlock(probe, "probe")
        except InvalidTag:
            raise SystemExit("Not starting: PRISM_CHAT_SECRET is not the one this database was saved with. Use the old one.") from None

    # ── the database ─────────────────────────────────────────────────────
    @contextmanager
    def _tx(self):
        """All or nothing, one at a time. A connection the host dropped while idle is opened again."""
        with self.one:
            if self.db is not None:
                try:
                    self.db.execute("select 1")
                except Exception:                               # noqa: BLE001
                    self.db.close()
                    self.db = None
            if self.db is None:
                self.db = self._open()
            with self.db.transaction():
                yield self.db

    def _lock(self, data: bytes, name: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + self.box.encrypt(nonce, zlib.compress(data, 1), name.encode())

    def _unlock(self, body, name: str) -> bytes:
        body = bytes(body)
        return zlib.decompress(self.box.decrypt(body[:12], body[12:], name.encode()))

    # ── one server at a time ─────────────────────────────────────────────
    def claim(self, wait: float = GONE + BEAT) -> None:
        """This server has the site from now on. One still running is asked to save and step aside first."""
        with self._tx() as db:
            db.execute("update prism_web.server set wanted = %s", (self.me,))
        end = time.time() + wait
        while True:
            with self._tx() as db:
                owner, wanted, quiet, last = db.execute("select owner, wanted, extract(epoch from now() - seen), last from prism_web.server for update").fetchone()
                if wanted != self.me:
                    raise SystemExit("Not starting: another server is taking over this database.")
                if not owner or quiet > GONE or time.time() > end:
                    db.execute("update prism_web.server set owner = %s, last = %s, seen = now()", (self.me, self.me))
                    break
            time.sleep(1)
        self._restore(last)

    def _mark(self) -> str:
        return os.path.join(self.base, "database.mark")

    def _restore(self, last: str) -> None:
        """Put back what the database has. A folder already here is kept only if this disk was the last to save."""
        os.makedirs(self.spaces, exist_ok=True)
        mine = False
        if os.path.exists(self._mark()):
            with open(self._mark(), encoding="utf-8") as f:
                mine = bool(last) and f.read() == last
        with self._tx() as db:
            rows = db.execute("select space, path, sha, stamp from prism_web.files").fetchall()
        aside = os.path.join(self.base, "older-" + time.strftime("%Y%m%d-%H%M%S"))
        for space in {r[0] for r in rows}:
            here = os.path.join(self.spaces, space)
            if not mine and os.path.isdir(here):
                os.makedirs(aside, exist_ok=True)
                os.rename(here, os.path.join(aside, space))     # never thrown away
        for space, path, sha, stamp in rows:
            self.known[(space, path)] = (None, sha)
            if mine:
                continue
            full = os.path.normpath(os.path.join(self.spaces, space, path))
            if not full.startswith(os.path.join(self.spaces, space) + os.sep):
                raise SystemExit("Not starting: the database has a file outside its folder: " + path)
            with self._tx() as db:
                body = db.execute("select body from prism_web.files where space = %s and path = %s", (space, path)).fetchone()[0]
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with os.fdopen(os.open(full, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(self._unlock(body, space + "/" + path))
            os.utime(full, (stamp, stamp))
            self.known[(space, path)] = (self._look(full), sha)
        with open(self._mark(), "w", encoding="utf-8") as f:
            f.write(self.me)

    # ── saving ───────────────────────────────────────────────────────────
    @staticmethod
    def _look(full: str):
        s = os.stat(full)
        wal = os.stat(full + "-wal").st_mtime_ns if os.path.exists(full + "-wal") else 0
        return s.st_mtime_ns, s.st_size, wal

    @staticmethod
    def _bytes(full: str) -> bytes:
        with open(full, "rb") as f:
            data = f.read()
        if not data.startswith(b"SQLite format 3\0"):
            return data
        src, copy = sqlite3.connect(full, timeout=20), sqlite3.connect(":memory:")       # a whole one, even in the middle of a write
        try:
            src.backup(copy)
            return copy.serialize()
        finally:
            src.close()
            copy.close()

    def _changes(self) -> tuple[list, list]:
        found, put = set(), []
        for space in os.listdir(self.spaces):
            top = os.path.join(self.spaces, space)
            if not os.path.exists(os.path.join(top, "active")):         # a key that was never accepted
                found |= {k for k in self.known if k[0] == space}
                continue
            for folder, dirs, files in os.walk(top):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for name in files:
                    full = os.path.join(folder, name)
                    path = os.path.relpath(full, top).replace(os.sep, "/")
                    if name.endswith(SKIP_FILES) or os.path.islink(full):
                        continue
                    key = (space, path)
                    found.add(key)
                    try:
                        look = self._look(full)
                        if self.known.get(key, (None,))[0] == look:
                            continue
                        if look[1] > BIGGEST:
                            if key not in self.told:
                                self.told.add(key)
                                print(f"Not saved in the database, over 50 MB: {path}", flush=True)
                            continue
                        data = self._bytes(full)
                        if self._look(full) != look:                    # being written now: the next round has it
                            continue
                    except (FileNotFoundError, sqlite3.Error):
                        continue
                    put.append((key, look, hashlib.sha256(data).hexdigest(), data))
                    if sum(len(p[3]) for p in put) > BIGGEST:
                        return put, []                                  # the rest in the next round, not all in memory
        gone = [k for k in self.known if k not in found and os.path.isdir(os.path.join(self.spaces, k[0]))]     # a whole folder missing is never "deleted"
        return put, gone

    def save(self) -> int:
        """Copy what changed. Moved when another server has, or wants, the site. How many files were written."""
        put, gone = self._changes()
        new = [p for p in put if self.known.get(p[0], (None, ""))[1] != p[2]]
        if not new and not gone and time.time() - self.looked < (BEAT if time.time() - self.used < 300 else REST):
            self.known.update({key: (look, sha) for key, look, sha, _ in put})
            return 0
        with self._tx() as db:
            owner, wanted = db.execute("select owner, wanted from prism_web.server for update").fetchone()
            if owner != self.me:
                raise Moved
            for (space, path), look, sha, data in new:
                db.execute("""insert into prism_web.files (space, path, sha, stamp, body) values (%s, %s, %s, %s, %s) on conflict (space, path)
                              do update set sha = excluded.sha, stamp = excluded.stamp, body = excluded.body, saved = now()""",
                           (space, path, sha, look[0] / 1e9, self._lock(data, space + "/" + path)))
            for space, path in gone:
                db.execute("delete from prism_web.files where space = %s and path = %s", (space, path))
            db.execute("update prism_web.server set seen = now()")
        self.looked = time.time()
        self.known.update({key: (look, sha) for key, look, sha, _ in put})
        for key in gone:
            self.known.pop(key, None)
        if wanted != self.me:
            raise Moved
        return len(new) + len(gone)

    def finish(self) -> None:
        """The last save, after every copy has stopped, and the next server need not wait."""
        try:
            while self.save():
                pass
        except Moved:
            pass
        with self._tx() as db:
            db.execute("update prism_web.server set owner = '' where owner = %s", (self.me,))
        self.db.close()
        self.db = None

    # ── who is logged in ─────────────────────────────────────────────────
    def logins(self) -> dict:
        with self._tx() as db:
            db.execute("delete from prism_web.logins where at < now() - interval '30 days'")
            return dict(db.execute("select mark, space from prism_web.logins").fetchall())

    def login(self, mark: str, space: str) -> None:
        with self._tx() as db:
            db.execute("insert into prism_web.logins (mark, space) values (%s, %s)", (mark, space))

    def logout(self, mark: str) -> None:
        with self._tx() as db:
            db.execute("delete from prism_web.logins where mark = %s", (mark,))
