"""The business details: each one missing, waiting to be checked, or filled.

Nothing stays blank (plan, D9). A detail Prism found by itself (in a document,
on the GST record) is only "to be checked" until the owner says it is right, and
a job that needs it does not run before then.

Details the add-ons already hold in their settings are read through `existing`,
so the owner is never asked again for something they have typed before.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable

from agentkit.store import JsonStore


class State(Enum):
    MISSING = "missing"
    CHECK = "check"          # found, not yet confirmed
    FILLED = "filled"


@dataclass(frozen=True)
class Detail:
    key: str
    state: State
    value: str = ""
    source: str = ""         # "You typed it", "Read from cheque.jpg"


_SHAPES = {
    "company.gstin": (re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]"),
                      "A GST number has 15 letters and digits, like 24ABCDE1234F1Z5."),
    "company.upi": (re.compile(r"[\w.\-]+@[A-Za-z][\w.\-]*"),
                    "A UPI ID looks like name@bank."),
}


def clean(key: str, value: str) -> str:
    """The value as it will be kept, or ValueError with a sentence for the owner."""
    value = value.strip()
    if not value:
        raise ValueError("It cannot be empty.")
    if key == "company.gstin":
        value = value.upper().replace(" ", "")
    shape = _SHAPES.get(key)
    if shape and not shape[0].fullmatch(value):
        raise ValueError(shape[1])
    return value


class Details:
    def __init__(self, path: str, existing: Callable[[str], str] | None = None) -> None:
        self._store = JsonStore(path)
        self._existing = existing or (lambda key: "")

    def get(self, key: str) -> Detail:
        saved = self._store.load().get(key)
        if saved and saved["state"] == State.FILLED.value:
            return Detail(key, State.FILLED, saved["value"], saved["source"])
        already = self._existing(key).strip()
        if already:
            return Detail(key, State.FILLED, already, "Your settings")
        if saved:
            return Detail(key, State.CHECK, saved["value"], saved["source"])
        return Detail(key, State.MISSING)

    def found(self, key: str, value: str, source: str) -> Detail:
        """Prism found it by itself. Never replaces something already filled."""
        with self._store.lock:
            if self.get(key).state is State.FILLED:
                return self.get(key)
            self._write(key, State.CHECK, clean(key, value), source)
            return self.get(key)

    def set(self, key: str, value: str, source: str = "You typed it") -> Detail:
        """The owner gave it, so it is filled."""
        with self._store.lock:
            self._write(key, State.FILLED, clean(key, value), source)
            return self.get(key)

    def confirm(self, key: str) -> Detail:
        with self._store.lock:
            now = self.get(key)
            if now.state is State.MISSING:
                raise ValueError("There is nothing to confirm yet.")
            if now.state is State.CHECK:
                self._write(key, State.FILLED, now.value, now.source)
            return self.get(key)

    def forget(self, key: str) -> None:
        with self._store.lock:
            data = self._store.load()
            if data.pop(key, None) is not None:
                self._store.save(data)

    def not_filled(self, keys: Iterable[str]) -> tuple[str, ...]:
        """The ones a job still lacks. A detail waiting to be checked counts."""
        return tuple(k for k in keys if self.get(k).state is not State.FILLED)

    def _write(self, key: str, state: State, value: str, source: str) -> None:
        data = self._store.load()
        data[key] = {"state": state.value, "value": value, "source": source}
        self._store.save(data)
