"""What Prism learned from the owner's past, and what the owner corrected.

A learned fact is only a guess until the owner has seen it. It is asked about
once, the first time it is needed (plan, D8). After that:

  · a confirmed or corrected fact is never changed by learning again
  · a forgotten fact does not come back
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Iterable

from agentkit.store import JsonStore

UNCONFIRMED, CONFIRMED, CORRECTED, FORGOTTEN = "unconfirmed", "confirmed", "corrected", "forgotten"
_OWNERS_WORD = {CONFIRMED, CORRECTED, FORGOTTEN}


@dataclass(frozen=True)
class Fact:
    key: str                 # "price:L-bracket-12"
    topic: str               # "inquiry", "boq", "payments"
    text: str                # "L bracket, 12 mm is ₹310 a piece"
    value: str               # "310"
    evidence: str = ""       # "In your quote of 3 November"
    status: str = UNCONFIRMED


class Facts:
    def __init__(self, path: str) -> None:
        self._store = JsonStore(path)

    def get(self, key: str) -> Fact | None:
        saved = self._store.load().get(key)
        return None if saved is None else Fact(**saved)

    def learn(self, fact: Fact) -> Fact:
        """Something read in old mail or files. The owner's word wins over it."""
        with self._store.lock:
            now = self.get(fact.key)
            if now is not None and now.status in _OWNERS_WORD:
                return now
            return self._put(replace(fact, status=UNCONFIRMED))

    def confirm(self, key: str) -> Fact:
        with self._store.lock:
            return self._put(replace(self._known(key), status=CONFIRMED))

    def correct(self, key: str, value: str, text: str) -> Fact:
        if not value.strip() or not text.strip():
            raise ValueError("Say what it should be.")
        with self._store.lock:
            return self._put(replace(self._known(key), value=value.strip(), text=text.strip(),
                                     evidence="You told me this", status=CORRECTED))

    def tell(self, key: str, topic: str, value: str, text: str) -> Fact:
        """The owner teaches something new, such as "never give them credit"."""
        if not value.strip() or not text.strip():
            raise ValueError("Say what it should be.")
        with self._store.lock:
            return self._put(Fact(key, topic, text.strip(), value.strip(), "You told me this", CORRECTED))

    def forget(self, key: str) -> None:
        with self._store.lock:
            self._put(replace(self._known(key), status=FORGOTTEN))

    def about(self, topic: str) -> list[Fact]:
        return sorted((Fact(**v) for v in self._store.load().values()
                       if v["topic"] == topic and v["status"] != FORGOTTEN), key=lambda f: f.key)

    def not_confirmed(self, keys: Iterable[str]) -> tuple[str, ...]:
        """The ones an action may not rely on yet. Unknown and forgotten count."""
        data = self._store.load()
        return tuple(k for k in keys
                     if data.get(k, {}).get("status") not in (CONFIRMED, CORRECTED))

    def _known(self, key: str) -> Fact:
        fact = self.get(key)
        if fact is None:
            raise KeyError(key)
        return fact

    def _put(self, fact: Fact) -> Fact:
        data = self._store.load()
        data[fact.key] = asdict(fact)
        self._store.save(data)
        return fact
