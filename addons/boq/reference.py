"""The reference BOQ a person sets once.

It is added to every job of the kind of work it was set for, until they remove
it, so the same sample never has to be attached again. Prism keeps its own copy:
moving or deleting the original does not lose it.

One per kind of work on purpose. A sample chosen for a fabrication job must
not turn up on an HVAC or CCTV one."""
from __future__ import annotations

import os
import re
import shutil

import core_bridge as CB

KEY = "boq_reference"


def _folder(kind: str) -> str:
    slot = re.sub(r"[^A-Za-z0-9_-]+", "_", kind) or "general"
    return os.path.join(os.path.dirname(CB.config.CONFIG_PATH), KEY, slot)


def path_for(cfg: dict, kind: str) -> str:
    """The saved reference for this kind of work, or "" when there is none (or
    its copy is gone)."""
    path = (cfg.get(KEY) or {}).get(kind) or ""
    return path if path and os.path.isfile(path) else ""


def keep(cfg: dict, kind: str, source: str) -> str:
    """Copy `source` in as this kind of work's reference, replacing any other."""
    folder = _folder(kind)
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, os.path.basename(source))
    if os.path.abspath(source) != os.path.abspath(target):
        shutil.copyfile(source, target)
    for name in os.listdir(folder):                 # only ever one
        other = os.path.join(folder, name)
        if other != target and os.path.isfile(other):
            os.remove(other)
    cfg[KEY] = {**(cfg.get(KEY) or {}), kind: target}
    return target


def forget(cfg: dict, kind: str) -> None:
    """Stop using it. Prism's copy goes; the person's own file is untouched."""
    saved = dict(cfg.get(KEY) or {})
    path = saved.pop(kind, "")
    cfg[KEY] = saved
    if path and os.path.dirname(os.path.abspath(path)) == os.path.abspath(_folder(kind)):
        try:
            os.remove(path)
        except OSError:
            pass
