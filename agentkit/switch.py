"""Whether Prism Today is switched on. Off unless somebody turns it on.

On, it gets its own row on the rail, beside Home."""
from __future__ import annotations

import os


def is_on(cfg: dict | None) -> bool:
    """PRISM_TODAY=1 for one run, or {"today": {"on": true}} in the settings."""
    if os.environ.get("PRISM_TODAY") == "1":
        return True
    today = (cfg or {}).get("today")
    return bool(isinstance(today, dict) and today.get("on"))
