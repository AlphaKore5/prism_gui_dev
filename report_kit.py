"""
Prism — the shape of "the numbers a service keeps about its own work"
──────────────────────────────────────────────────────────────────────
WhatsApp, Leads and Email each answer the Analytics screen with one plain dict, a SECTION. This module is what they build it with, and what the
Analytics screen reads it back with, so neither side imports the other. It lives at the top level and is stdlib-only for the same reason
send_ledger.py does: no add-on may import another (docs/architecture/09-boundaries.md), and a shared shape is the one thing they are allowed to share.

    section = {
        "title":   "WhatsApp",
        "status":  "ok" | "empty" | "unavailable",     # empty: nothing happened in the range; unavailable: could not be read
        "message": "",                                   # said instead of the figures when the status is not "ok"
        "kpis":    [{"key", "label", "value", "raw", "detail", "icon", "delta", "unit", "good"}, ...],
        "chart":   {"title", "sub", "labels": [...], "bars": [...], "over": [...], "names": ["Sent", "Read"]} or None,
        "tables":  [{"title", "sub", "headers": [...], "rows": [[...], ...], "empty"}, ...],
        "notes":   ["plain-words things worth a look", ...],
    }

`delta` on a figure is how much it moved against the SAME-LENGTH period just before the range: a percentage for counts and money (`unit` "%"), a
number of points for rates (`unit` "pts"), or None when the earlier period was empty and a change would be invented. `good` says which way is
good news: "up" (more messages), "down" (more failures) or "" (spend: neither).

`key` names a figure the same way in every language ("sent", "read_rate"), so the licence server can judge it without reading words; `raw` is
its number before it was written out ("2,480" is 2480).

Every text in a section is already in the customer's language: the service that builds it calls i18n.t. This module says nothing itself.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

OK, EMPTY, UNAVAILABLE = "ok", "empty", "unavailable"
STATUSES = (OK, EMPTY, UNAVAILABLE)
UNITS = ("%", "pts", "")
GOOD = ("up", "down", "")


# ── dates ────────────────────────────────────────────────────────────────────

def windows(days: int, today: Optional[date] = None) -> tuple:
    """(start, end, previous_start, previous_end) as dates, end inclusive. The range is the `days` days ending today; the previous one is the same
    length, ending the day before the range starts."""
    days = max(1, int(days or 1))
    end = today or date.today()
    start = end - timedelta(days=days - 1)
    return start, end, start - timedelta(days=days), start - timedelta(days=1)


def each_day(start: date, end: date) -> list:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def day_of(stamp) -> Optional[date]:
    """The calendar day in an ISO stamp ("2026-12-28", "2026-12-28T10:00:00Z"), or None."""
    try:
        return date.fromisoformat(str(stamp or "").strip()[:10])
    except ValueError:
        return None


def short_day(day: date) -> str:
    """"28 Dec" — the label under a column, the same in every language so a column never shifts."""
    return "%d %s" % (day.day, day.strftime("%b"))


def stamp(day: date, end_of_day: bool = False) -> str:
    """ISO text for a server that wants stamps: the first second of `day`, or of the day after it."""
    moment = datetime(day.year, day.month, day.day) + (timedelta(days=1) if end_of_day else timedelta())
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


# ── numbers ──────────────────────────────────────────────────────────────────

def number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def count_text(value) -> str:
    return "{:,}".format(int(round(number(value))))


def rupees(value) -> str:
    """"Rs 12,34,567" — Indian digit grouping, words rather than the rupee sign so it always draws."""
    n = int(round(number(value)))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return "Rs %s%s" % ("-" if n < 0 else "", s)


def percent_text(value) -> str:
    return "%d%%" % round(number(value))


def share(part, whole) -> float:
    """part / whole as a percentage, 0 when there is no whole."""
    whole = number(whole)
    return 100.0 * number(part) / whole if whole > 0 else 0.0


def change(now, before) -> Optional[float]:
    """Percent change from `before` to `now`, or None when `before` is nothing (a change from zero is not a number worth showing)."""
    before = number(before)
    if before <= 0:
        return None
    return 100.0 * (number(now) - before) / before


def points(now, before, have_before: bool = True) -> Optional[float]:
    """Movement of a rate, in percentage points, or None when the earlier period had nothing to compare."""
    return (number(now) - number(before)) if have_before else None


# ── building a section ───────────────────────────────────────────────────────

def kpi(label: str, value: str, detail: str = "", *, icon: str = "", delta: Optional[float] = None, unit: str = "%", good: str = "up",
        key: str = "", raw: Optional[float] = None) -> dict:
    return {"key": key, "label": label, "value": value, "raw": raw, "detail": detail, "icon": icon, "delta": delta, "unit": unit, "good": good}


def chart(title: str, sub: str, labels: list, bars: list, over: list = None, names: tuple = ()) -> dict:
    return {"title": title, "sub": sub, "labels": list(labels), "bars": list(bars), "over": list(over or []), "names": list(names)}


def table(title: str, headers: list, rows: list, sub: str = "", empty: str = "") -> dict:
    return {"title": title, "sub": sub, "headers": list(headers), "rows": [list(r) for r in rows], "empty": empty}


def section(title: str, *, kpis=(), chart=None, tables=(), notes=(), status: str = OK, message: str = "") -> dict:
    return {"title": title, "status": status, "message": message, "kpis": list(kpis), "chart": chart, "tables": list(tables), "notes": list(notes)}


def empty(title: str, message: str) -> dict:
    """A service that is set up but did nothing in the range."""
    return section(title, status=EMPTY, message=message)


def unavailable(title: str, message: str) -> dict:
    """A service whose numbers could not be read (offline, not connected, not on this plan)."""
    return section(title, status=UNAVAILABLE, message=message)


# ── reading one back, whatever was handed over ───────────────────────────────

def _text(value) -> str:
    return "" if value is None else str(value)


def _list(value) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


def _maybe_number(value) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clean(raw, title: str = "") -> dict:
    """A section that is safe to draw, built from whatever a service returned. Anything that is not a dict becomes an 'unavailable' section; a
    malformed part is dropped rather than raising into the screen."""
    if not isinstance(raw, dict):
        return unavailable(title, "")
    status = raw.get("status") if raw.get("status") in STATUSES else OK
    kpis = []
    for k in _list(raw.get("kpis")):
        if not isinstance(k, dict) or not _text(k.get("label")):
            continue
        unit = k.get("unit") if k.get("unit") in UNITS else "%"
        good = k.get("good") if k.get("good") in GOOD else "up"
        kpis.append(kpi(_text(k.get("label")), _text(k.get("value")), _text(k.get("detail")), icon=_text(k.get("icon")),
                        delta=_maybe_number(k.get("delta")), unit=unit, good=good, key=_text(k.get("key")), raw=_maybe_number(k.get("raw"))))
    ch = raw.get("chart")
    if isinstance(ch, dict) and _list(ch.get("bars")):
        n = len(_list(ch.get("bars")))
        labels = [_text(x) for x in _list(ch.get("labels"))][:n]
        labels += [""] * (n - len(labels))
        bars = [number(x) for x in _list(ch.get("bars"))]
        over = [number(x) for x in _list(ch.get("over"))][:n]
        over += [0.0] * (n - len(over)) if over else []
        ch = chart(_text(ch.get("title")), _text(ch.get("sub")), labels, bars, over, tuple(_text(x) for x in _list(ch.get("names"))[:2]))
    else:
        ch = None
    tables = []
    for t in _list(raw.get("tables")):
        if not isinstance(t, dict) or not _list(t.get("headers")):
            continue
        width = len(_list(t.get("headers")))
        rows = []
        for r in _list(t.get("rows")):
            cells = [_text(c) for c in _list(r)][:width]
            rows.append(cells + [""] * (width - len(cells)))
        tables.append(table(_text(t.get("title")), [_text(h) for h in _list(t.get("headers"))], rows, _text(t.get("sub")), _text(t.get("empty"))))
    return section(_text(raw.get("title")) or title, kpis=kpis, chart=ch, tables=tables, notes=[_text(n) for n in _list(raw.get("notes")) if _text(n)],
                   status=status, message=_text(raw.get("message")))


# ── what may leave this computer ─────────────────────────────────────────────

def for_the_licence_server(service: str, raw) -> dict:
    """The part of a section that is sent to Prism's licence server so the people who run Prism can see how each client is doing: the headline
    figures with how they moved, a chart of counts by day, the plain-words notes, and nothing else. NO table: a table is where campaign names,
    team members, mailboxes, subjects and deals live. The server's schema has no field for one either."""
    s = clean(raw, service)
    return {"service": service, "status": s["status"], "message": s["message"][:240],
            "kpis": [{"key": k["key"], "label": k["label"][:80], "value": k["value"][:40], "detail": k["detail"][:160], "raw": k["raw"], "delta": k["delta"],
                      "unit": k["unit"], "good": k["good"]} for k in s["kpis"][:12]],
            "chart": None if not s["chart"] else {"title": s["chart"]["title"][:80], "labels": [str(x)[:12] for x in s["chart"]["labels"]][:92],
                                                   "bars": s["chart"]["bars"][:92], "over": s["chart"]["over"][:92], "names": s["chart"]["names"][:2]},
            "notes": s["notes"][:8]}
