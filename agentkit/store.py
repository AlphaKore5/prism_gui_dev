"""A small JSON file, written so that a crash never leaves it half done."""
from __future__ import annotations

import json
import os
import tempfile
import threading


class StoreDamaged(Exception):
    """The file is there but cannot be read. It is left alone, never overwritten."""


class JsonStore:
    def __init__(self, path: str) -> None:
        self.path = path
        self.lock = threading.RLock()

    def load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            raise StoreDamaged(f"{self.path} cannot be read: {e}") from e
        if not isinstance(data, dict):
            raise StoreDamaged(f"{self.path} does not hold what Prism wrote there")
        return data

    def save(self, data: dict) -> None:
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
