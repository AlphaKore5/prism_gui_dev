"""The owner's files, so the bar can find them.

Only the folders the owner ticks. Files are opened for reading and never
changed. Passwords, keys and identity papers are left alone, as are hidden and
system folders and anything that can be run. What is read stays in one file on
this computer, which can be deleted and built again at any time.

A PDF needs a library this package does not use, so the caller hands in
`read_pdf(path) -> str`.
"""
from __future__ import annotations

import os
import re
import sqlite3
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterator

from agentkit.pages import plain
from agentkit.store import JsonStore, StoreDamaged

MAX_FILES = 20_000
MAX_BYTES = 10 * 1024 * 1024        # a bigger file is found by its name only
MAX_TEXT = 6_000                    # characters kept from each file

_SKIP_FOLDERS = {"appdata", "windows", "program files", "program files (x86)", "programdata", "node_modules",
                 "__pycache__", "venv", "$recycle.bin", "system volume information"}
_PRIVATE = re.compile(r"passw|secret|credential|private.?key|id_rsa|aadh?aar|passport|pan.?card|"
                      r"driving.?licen|salary|bank.?statement|recovery.?code", re.I)
_SKIP_TYPES = {
    # keys and passwords
    ".pem", ".key", ".pfx", ".p12", ".kdbx", ".ppk", ".keystore", ".env",
    # things that run: "Open the file" must never start a program
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar", ".scr", ".com", ".hta", ".reg", ".lnk", ".url",
    # noise
    ".dll", ".sys", ".tmp",
}
_PLAIN_TEXT = {".txt", ".csv", ".md", ".tsv"}


@dataclass(frozen=True)
class Found:
    path: str
    name: str
    text: str
    changed: datetime


def _wanted_folder(name: str) -> bool:
    return not name.startswith((".", "$")) and name.lower() not in _SKIP_FOLDERS


def _wanted_file(name: str) -> bool:
    if name.startswith((".", "~$")) or _PRIVATE.search(name):
        return False
    return os.path.splitext(name)[1].lower() not in _SKIP_TYPES


def _unzipped(path: str, wanted: Callable[[str], bool]) -> str:
    """The words inside a Word or Excel file, which are zipped XML."""
    parts = []
    with zipfile.ZipFile(path) as z:
        for inner in z.namelist():
            if wanted(inner):
                with z.open(inner) as f:
                    xml = f.read(MAX_BYTES).decode("utf-8", "ignore")
                parts.append(re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n").replace("</row>", "\n")))
            if sum(len(p) for p in parts) > MAX_TEXT * 4:
                break
    return "\n".join(parts)


class Files:
    def __init__(self, folder: str, read_pdf: Callable[[str], str] | None = None) -> None:
        self.folder = folder
        self.read_pdf = read_pdf
        self._ticked = JsonStore(os.path.join(folder, "files.json"))
        self.db_path = os.path.join(folder, "files.db")

    # ── what the owner ticked ────────────────────────────────────────────
    def folders(self) -> list[str]:
        try:
            return [str(p) for p in self._ticked.load().get("folders", [])]
        except StoreDamaged:
            return []

    @staticmethod
    def why_not(path: str) -> str:
        """Why this folder may not be ticked, or ""."""
        full = os.path.abspath(path)
        if not os.path.isdir(full):
            return "That folder is not there."
        if os.path.dirname(full) == full:
            return "That is the whole drive. Pick a folder inside it."
        parts = full.replace("\\", "/").split("/")
        if any(p.startswith(".") for p in parts) or parts[-1].lower() in _SKIP_FOLDERS:
            return "That is a hidden or system folder, so I leave it alone."
        return ""

    def add(self, path: str) -> str:
        """Tick a folder. Returns why not, or ""."""
        problem = self.why_not(path)
        if problem:
            return problem
        full = os.path.abspath(path)
        if full not in self.folders():
            self._ticked.save({"folders": self.folders() + [full]})
        return ""

    def remove(self, path: str) -> None:
        """Untick it, and forget what was read from it."""
        self._ticked.save({"folders": [p for p in self.folders() if p != path]})
        if os.path.exists(self.db_path):
            with self._connect() as db:
                keep = tuple(os.path.join(p, "") for p in self.folders())
                gone = [r[0] for r in db.execute("SELECT path FROM files") if not r[0].startswith(keep or ("\0",))]
                db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in gone])

    # ── reading ──────────────────────────────────────────────────────────
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        os.makedirs(self.folder, exist_ok=True)
        db = sqlite3.connect(self.db_path, timeout=30)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, name TEXT, size INTEGER, "
                       "mtime REAL, text TEXT, plain TEXT)")
            with db:
                yield db
        finally:
            db.close()

    def _walk(self) -> Iterator[str]:
        for top in self.folders():
            for here, inside, names in os.walk(top):
                inside[:] = [d for d in inside if _wanted_folder(d)]
                for name in names:
                    if _wanted_file(name):
                        yield os.path.join(here, name)

    def _words(self, path: str, size: int) -> str:
        kind = os.path.splitext(path)[1].lower()
        if size > MAX_BYTES:
            return ""
        try:
            if kind in _PLAIN_TEXT:
                with open(path, "rb") as f:
                    text = f.read(MAX_TEXT * 4).decode("utf-8", "ignore")
            elif kind == ".docx":
                text = _unzipped(path, lambda n: n == "word/document.xml")
            elif kind in (".xlsx", ".xlsm"):
                text = _unzipped(path, lambda n: n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/sheet"))
            elif kind == ".pdf" and self.read_pdf:
                text = self.read_pdf(path)
            else:
                text = ""
        except Exception:                                   # noqa: BLE001 — locked or damaged: name only
            text = ""
        return re.sub(r"[ \t]+", " ", text).strip()[:MAX_TEXT]

    def refresh(self, stop: Callable[[], bool] = lambda: False) -> int:
        """Read what is new or changed and forget what has gone. Returns how
        many files can now be found."""
        if not self.folders():
            return 0
        with self._connect() as db:
            known = {r[0]: (r[1], r[2]) for r in db.execute("SELECT path, size, mtime FROM files")}
        seen: set[str] = set()
        new = []
        for path in self._walk():
            if stop() or len(seen) >= MAX_FILES:
                break
            try:
                info = os.stat(path)
            except OSError:
                continue
            seen.add(path)
            if known.get(path) != (info.st_size, info.st_mtime):
                name = os.path.basename(path)
                text = self._words(path, info.st_size)
                new.append((path, name, info.st_size, info.st_mtime, text, plain(name + " " + text)))
            if len(new) >= 100:
                self._write(new)
                new = []
        self._write(new)
        with self._connect() as db:
            if not stop():
                db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in set(known) - seen])
            return db.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def _write(self, rows: list) -> None:
        if rows:
            with self._connect() as db:
                db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?)", rows)

    # ── finding ──────────────────────────────────────────────────────────
    def count(self) -> int:
        if not os.path.exists(self.db_path):
            return 0
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def search(self, query: str, limit: int = 5) -> list[Found]:
        """Files in which every word typed appears; a hit in the name comes first."""
        words = [w for w in (plain(w) for w in query.split()) if w]
        if not words or not os.path.exists(self.db_path):
            return []
        where = " AND ".join(["plain LIKE ?"] * len(words))
        with self._connect() as db:
            rows = db.execute(f"SELECT path, name, text, mtime FROM files WHERE {where} ORDER BY mtime DESC LIMIT 200",
                              [f"%{w}%" for w in words]).fetchall()
        rows.sort(key=lambda r: not all(w in plain(r[1]) for w in words))
        return [Found(r[0], r[1], r[2], datetime.fromtimestamp(r[3])) for r in rows[:limit]]

    def get(self, path: str) -> Found | None:
        if not os.path.exists(self.db_path):
            return None
        with self._connect() as db:
            r = db.execute("SELECT path, name, text, mtime FROM files WHERE path=?", (path,)).fetchone()
        return None if r is None else Found(r[0], r[1], r[2], datetime.fromtimestamp(r[3]))
