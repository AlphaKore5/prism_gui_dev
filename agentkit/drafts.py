"""The sheets Prism has made from customers' drawings, and what it was told
while making them.

One JSON file in the folder the enquiries live in. A draft is named after the
add-on, the enquiry and the exact files it was made from, so a revised drawing
makes a new draft and the old one goes.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import asdict, dataclass, field

from agentkit.store import JsonStore, StoreDamaged

FILENAME = "prism_drafts.json"

READY = "ready"          # complete: may be sent once the owner says yes
CHECK = "check"          # made, but something needs the owner first
FAILED = "failed"        # could not be made
STALE = "stale"          # the owner has since told us something: make it again
DONE = "done"            # sent, or the owner is finished with it


@dataclass(frozen=True)
class Draft:
    key: str
    addon: str
    record: str                     # the enquiry
    who: str
    email: str
    files: tuple[str, ...]          # the names of the drawings
    state: str
    made: str                       # "2026-12-11 14:05"
    summary: str = ""               # "12 lines measured, Rs. 84,252"
    sheet: str = ""                 # the file Prism wrote
    total: str = ""                 # only when every line is priced
    problems: tuple[str, ...] = field(default=())
    asks: tuple[tuple[str, str, str], ...] = field(default=())    # (key, question, hint)


def key_for(addon: str, record: str, paths: list[str]) -> str:
    seen = hashlib.sha1()
    for path in sorted(paths):
        try:
            stat = os.stat(path)
            seen.update(f"{os.path.basename(path)}|{stat.st_size}|{int(stat.st_mtime)}\n".encode())
        except OSError:
            seen.update(f"{os.path.basename(path)}|gone\n".encode())
    return f"{addon}:{record}:{seen.hexdigest()[:10]}"


class Drafts:
    def __init__(self, folder: str) -> None:
        self.store = JsonStore(os.path.join(folder, FILENAME))

    def _load(self) -> dict:
        try:
            return self.store.load()
        except StoreDamaged:
            # Everything in it can be measured again. Keep the old one aside.
            os.replace(self.store.path, self.store.path + ".damaged")
            return {}

    def all(self, addon: str) -> list[Draft]:
        """This add-on's drafts, the newest first."""
        found = []
        for raw in self._load().get("drafts", {}).values():
            if raw.get("addon") == addon:
                raw = {**raw, "files": tuple(raw.get("files", ())), "problems": tuple(raw.get("problems", ())),
                       "asks": tuple(tuple(a) for a in raw.get("asks", ()))}
                found.append(Draft(**raw))
        return sorted(found, key=lambda d: d.made, reverse=True)

    def get(self, key: str) -> Draft | None:
        return next((d for d in self.all(key.split(":", 1)[0]) if d.key == key), None)

    def save(self, draft: Draft) -> None:
        """Keep it, in place of any earlier draft for the same enquiry."""
        with self.store.lock:
            data = self._load()
            drafts = {k: v for k, v in data.get("drafts", {}).items()
                      if (v.get("addon"), v.get("record")) != (draft.addon, draft.record)}
            drafts[draft.key] = asdict(draft)
            data["drafts"] = drafts
            self.store.save(data)

    def drop(self, key: str) -> None:
        """Finished with. It stays known, so it is not made again."""
        with self.store.lock:
            data = self._load()
            if key in data.get("drafts", {}):
                data["drafts"][key]["state"] = DONE
                self.store.save(data)

    def remake(self, ask_key: str) -> None:
        """The owner answered this: every draft that asked it is made again."""
        with self.store.lock:
            data = self._load()
            for draft in data.get("drafts", {}).values():
                if draft.get("state") != DONE and any(a[0] == ask_key for a in draft.get("asks", ())):
                    draft["state"] = STALE
            self.store.save(data)

    # ── what the owner has told us ───────────────────────────────────────
    def told(self) -> dict:
        return dict(self._load().get("told", {}))

    def tell(self, key: str, value: str) -> None:
        with self.store.lock:
            data = self._load()
            data.setdefault("told", {})[key] = value
            self.store.save(data)

    def untell(self, key: str) -> None:
        with self.store.lock:
            data = self._load()
            if data.get("told", {}).pop(key, None) is not None:
                self.store.save(data)
