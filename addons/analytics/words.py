"""The words and the ranges of the Analytics screen. No Qt: the screen, the CSV and the saved report all use them."""
from __future__ import annotations

from datetime import date
from typing import Optional

import i18n

RANGES = (("7", 7), ("30", 30), ("90", 90), ("month", 0))
DEFAULT_RANGE = "30"


def range_choices() -> list:
    """Literal i18n.t calls, so the string extractor sees each word."""
    return [("7", i18n.t("Last 7 days")), ("30", i18n.t("Last 30 days")), ("90", i18n.t("Last 90 days")), ("month", i18n.t("This month"))]


def days_for(key: str, today: Optional[date] = None) -> int:
    """How many days a range key means. "This month" is the days so far, so it compares with the same number of days before it."""
    if key == "month":
        return (today or date.today()).day
    return dict(RANGES).get(key) or 30


def range_name(key: str) -> str:
    return dict(range_choices()).get(key, i18n.t("Last 30 days"))


def delta_words(k: dict, days: int) -> tuple:
    """(text, tone) for how a figure moved against the same-length period before the range. tone is "good", "bad", "flat" or "" (nothing to say)."""
    delta = k.get("delta")
    if delta is None:
        return "", ""
    delta = float(delta)
    if abs(delta) < 1:
        return i18n.t("About the same as the {d} days before").format(d=days), "flat"
    n = round(abs(delta))
    if k.get("unit") == "pts":
        amount = i18n.t("{n} point").format(n=n) if n == 1 else i18n.t("{n} points").format(n=n)
    else:
        amount = "%d%%" % n
    text = (i18n.t("Up {amount} on the {d} days before") if delta > 0 else i18n.t("Down {amount} on the {d} days before")).format(amount=amount, d=days)
    good = k.get("good") or ""
    if not good:
        return text, "flat"
    return text, "good" if (delta > 0) == (good == "up") else "bad"
