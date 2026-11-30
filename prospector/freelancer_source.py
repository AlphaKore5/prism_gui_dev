"""
Find my buyers — projects people posted on Freelancer.com
─────────────────────────────────────────────────────────
A project on Freelancer.com is a buyer saying, with a budget, "I need this done" — the strongest kind of ask the
28-Nov-2026 test found (40 projects fitting Prism in one week, 13 of them in rupees; docs/BUYER_RADAR_TEST_RESULTS.md).

Freelancer.com's public projects API answers active projects by keyword without a key, for free:

    GET https://www.freelancer.com/api/projects/0.1/projects/active/?query=…&from_time=…&full_description=true

What was read from the real answer (28-Nov-2026), pinned by tests/fixtures/freelancer_projects.json:

    result.projects[]  id, title, seo_url, description, preview_description, time_submitted (epoch),
                       bid_stats.bid_count, budget.minimum / budget.maximum, currency.code / currency.sign

Each project becomes the SAME row the other sources give (url, title, text, publishedDate, who, source_name) plus
`replies` (how many have already bid) and `budget`, so the hunt can put the fresh, little-answered ones first.
The poster is not named by the public API: a project is answered by bidding on it, from the owner's own account.
Prism never bids — it drafts, the owner sends.

Qt-free; no key, so it works on the credit pool and on the owner's own keys alike.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from urllib.parse import urlencode

API_URL = "https://www.freelancer.com/api/projects/0.1/projects/active/"
PROJECT_URL = "https://www.freelancer.com/projects/"
LABEL = "Freelancer.com"
ROWS_MAX = 25
DAYS = 7                        # a project stays open for about a week: older ones are mostly hired


class FreelancerError(Exception):
    """A sentence for the owner, never a stack trace."""


def url_for(text: str, *, days: int = DAYS, num: int = 10, now: float | None = None) -> str:
    text = " ".join((text or "").split())[:120]
    since = int((now if now is not None else time.time()) - max(1, int(days or DAYS)) * 86400)
    return API_URL + "?" + urlencode({"query": text, "limit": max(1, min(int(num), 50)),
                                      "full_description": "true", "from_time": since})


def _s(v, n: int = 0) -> str:
    out = " ".join(v.split()) if isinstance(v, str) else ""
    return out[:n] if n else out


def budget_text(budget, currency) -> str:
    """"₹1,500–12,500" from Freelancer's budget and currency; "" when there is no budget."""
    if not isinstance(budget, dict):
        return ""
    lo, hi = budget.get("minimum"), budget.get("maximum")
    if not isinstance(lo, (int, float)) or lo <= 0:
        return ""
    cur = currency if isinstance(currency, dict) else {}
    code = str(cur.get("code") or "")
    sign = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€"}.get(code) or (code + " " if code else "")
    if code in ("AUD", "CAD", "NZD", "SGD"):
        sign = code + " "
    span = f"{sign}{lo:,.0f}"
    if isinstance(hi, (int, float)) and hi > lo:
        span += f"–{hi:,.0f}"
    return span


def rows(answer, *, since: float = 0) -> list:
    """The API answer as rows the hunt reads. Nothing here raises: a project that is not one is left out."""
    result = answer.get("result") if isinstance(answer, dict) else None
    projects = result.get("projects") if isinstance(result, dict) else None
    out = []
    for p in projects if isinstance(projects, list) else []:
        if not isinstance(p, dict):
            continue
        title = _s(p.get("title"), 200)
        body = _s(p.get("description") or p.get("preview_description"), 1500)
        slug = _s(p.get("seo_url")) or (str(p.get("id")) if p.get("id") else "")
        when = p.get("time_submitted")
        if not (title and slug) or (since and isinstance(when, (int, float)) and when < since):
            continue
        day = ""
        if isinstance(when, (int, float)) and when > 0:
            day = datetime.fromtimestamp(int(when), tz=timezone.utc).date().isoformat()
        bids = (p.get("bid_stats") or {}).get("bid_count") if isinstance(p.get("bid_stats"), dict) else None
        money = budget_text(p.get("budget"), p.get("currency"))
        lead = f"Project on Freelancer.com" + (f", budget {money}" if money else "") + "."
        out.append({"url": PROJECT_URL + slug, "title": title, "text": f"{title}. {lead} {body}".strip(),
                    "publishedDate": day, "who": "Client on Freelancer.com", "source_name": LABEL,
                    "replies": int(bids) if isinstance(bids, (int, float)) else -1, "budget": money})
    return out[:ROWS_MAX]


def _get(url: str, timeout: int):
    import requests                                      # lazy, like the rest of the engine
    r = requests.get(url, headers={"User-Agent": "prism-desktop"}, timeout=timeout)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


def run(text: str, *, days: int = DAYS, num: int = 10, get=None, now: float | None = None):
    """One search. A list of rows (maybe empty) when Freelancer.com answered, None when it could not (down, refused,
    no network) — a failed search is said, never read as "no buyers". `get(url, timeout) -> (status, json)` is a seam."""
    get = get or _get
    now = time.time() if now is None else now
    try:
        status, data = get(url_for(text, days=days, num=num, now=now), 30)
    except Exception:                                    # noqa: BLE001 — the network is the owner's, not a bug
        return None
    if status != 200 or not isinstance(data, dict) or str(data.get("status") or "") != "success":
        return None
    return rows(data, since=now - max(1, int(days or DAYS)) * 86400)
