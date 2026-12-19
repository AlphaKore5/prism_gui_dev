"""Tasks Prism has already done, as records the bar can find.

A job nobody on Prism Today owns goes to the task screen, and its run is saved
there as always (History). This only reads those saves: it never writes one.
"""
from __future__ import annotations

import glob
import json
import os
from datetime import datetime

import core_bridge as CB
import i18n
from agentkit.pages import Record

MOST = 60            # the latest ones; older are still in History

_cache: dict = {"key": None, "found": []}


def _stamp(record: dict, path: str) -> float:
    for key in ("updated_at", "timestamp"):
        try:
            return float(record[key])
        except (KeyError, TypeError, ValueError):
            continue
    return os.path.getmtime(path)


def _short(text: str, n: int = 80) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def records() -> list:
    """The latest saved tasks, newest first. Reading a hundred saves on every
    redraw would be slow, so the last answer is kept until the folder changes."""
    runs = getattr(CB.config, "RUNS_DIR", "")
    try:
        names = glob.glob(os.path.join(runs, "run_*.json"))
        key = (runs, len(names), max((os.path.getmtime(n) for n in names), default=0))
    except OSError:
        return []
    if key == _cache["key"]:
        return list(_cache["found"])
    found = []
    for path in sorted(names, key=os.path.getmtime, reverse=True)[:MOST]:
        try:
            with open(path, encoding="utf-8") as f:
                run = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(run, dict) or not str(run.get("query") or "").strip():
            continue
        when = datetime.fromtimestamp(_stamp(run, path))
        folder = str(run.get("artifacts") or "")
        facts = ((i18n.t("You asked"), _short(run["query"], 300)),
                 (i18n.t("When"), when.strftime("%d %b %Y, %H:%M")),
                 (i18n.t("Made by"), str(run.get("addon") or "")))
        found.append(Record("task:" + os.path.basename(path), i18n.t("Task"), _short(run["query"], 70),
                            when.strftime("%d %b %Y"), tuple((a, b) for a, b in facts if b),
                            file=folder if folder and os.path.isdir(folder) else ""))
    _cache.update(key=key, found=found)
    return list(found)
