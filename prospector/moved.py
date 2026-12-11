"""
Prism Sales Automation — who has moved company
───────────────────────────────────────────────
A list goes stale: on 3-Dec-2026, 36 of 252 people in a customer's list (14%) no longer worked
at the company it named. "Check who's moved" asks, for each saved lead, where their professional
profile says they work NOW, and records it on the lead:

    lead.extra["job"] = {"still_at": "yes" | "no" | "unknown", "employer", "title",
                         "profile_url", "checked_at": "YYYY-MM-DD"}

A person who moved is not only a dead entry: someone who knew you at their old company is a
warm lead at their new one, so `at_new_company` makes them a lead there.

  · On the credit pool the licence server asks Exa (/v1/leads/person-check), ten to a call,
    charged per person whose profile is found.
  · With the developer's own Exa key this machine asks Exa's people search itself.
The reading of a profile is the same in both (the server's copy is leads_gateway.person_check).

Nothing here spends on its own: the monthly reminder only says how many leads are due.
"""
from __future__ import annotations

import copy
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from . import gateway

BATCH = 10
LIMIT = 100                         # people per press
FRESH_DAYS = 30                     # a check younger than this is not bought again
EXA_SEARCH_URL = "https://api.exa.ai/search"

_NAME_NOISE = {"dr", "mr", "mrs", "ms", "prof", "er", "ca", "pmp", "phd", "jr", "sr"}
_COMPANY_NOISE = {"ltd", "limited", "pvt", "private", "inc", "llc", "llp", "co", "corp", "company",
                  "corporation", "india", "group", "the", "and", "of", "plc", "gmbh", "ag", "sa"}


# -- reading a profile (the server's copy is leads_gateway) --------------------

def _tokens(text: str, noise: set, pattern: str) -> set:
    return {t for t in re.findall(pattern, str(text or "").casefold()) if len(t) >= 2 and t not in noise}


def same_person(asked: str, returned: str) -> bool:
    a, b = _tokens(asked, _NAME_NOISE, r"[a-z]+"), _tokens(returned, _NAME_NOISE, r"[a-z]+")
    if not a or not b:
        return False
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return small <= big


def same_company(a: str, b: str) -> bool:
    ta, tb = _tokens(a, _COMPANY_NOISE, r"[a-z0-9]+"), _tokens(b, _COMPANY_NOISE, r"[a-z0-9]+")
    if not ta or not tb:
        return False
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return bool(small & big) and len(small & big) >= min(2, len(small))


_CURRENT_LINE = re.compile(r"^#+\s*(?P<title>.+?)\s+-\s+\[?(?P<company>[^\]\(\n]+?)\]?(?:\([^)]*\))?\s*\(Current\)",
                           re.M)


def current_job(result: dict) -> tuple:
    """(employer, title) a profile marks as current, or ("", "")."""
    for ent in result.get("entities") or []:
        for job in ((ent or {}).get("properties") or {}).get("workHistory") or []:
            dates = (job or {}).get("dates") or {}
            if dates.get("from") and not dates.get("to"):
                return (str(((job.get("company") or {}).get("name")) or "").strip(),
                        str(job.get("title") or "").strip())
    m = _CURRENT_LINE.search(str(result.get("text") or ""))
    return (m.group("company").strip(), m.group("title").strip()) if m else ("", "")


def _profile_name(result: dict) -> str:
    for ent in result.get("entities") or []:
        name = ((ent or {}).get("properties") or {}).get("name")
        if name:
            return str(name)
    return str(result.get("title") or "")


# Exa Decisions (4-Dec-2026): two closed questions answered from the same search's results, with probabilities,
# at no charge beyond the search. "Still there?" is decided by its probability rather than by matching words in
# two company names; below SURE either way the profile's current job decides. The server's copy is
# leads_gateway.person_decisions / read_person_decisions / still_at.
SURE = 0.75
COMPANY_STATUS = {"operating": "Still operating, on its own or as part of a group",
                  "acquired": "Acquired by or merged into another company",
                  "shut_down": "Shut down or stopped operating"}


def decisions_for(asked: dict) -> dict:
    who = asked["name"] + (", " + asked["title"] if asked.get("title") else "")
    return {"decisionPrompt": ("Answer about %s, listed as working at %s. Use professional profiles of this person "
                               "only; ignore other people with a similar name." % (who, asked["company"]))[:5000],
            "questions": {
                "currently_at": {"type": "noul", "instructions": (
                    "Does %s work at %s today (that company, or a company of the same group)?"
                    % (asked["name"], asked["company"]))[:4000]},
                "company_status": {"type": "choice", "instructions": (
                    "What is the status of %s today?" % asked["company"])[:4000],
                    "criteria": dict(COMPANY_STATUS)}}}


def read_decisions(data: dict) -> tuple:
    """(probability they still work there or None, company status or "")."""
    answers = ((data or {}).get("decisions") or {}).get("answers") or {}
    at = answers.get("currently_at") or {}
    p_at = at.get("noul") if at.get("type") == "noul" and isinstance(at.get("noul"), (int, float)) else None
    st = answers.get("company_status") or {}
    status = ""
    if st.get("type") == "choice" and st.get("choice") in COMPANY_STATUS:
        if float((st.get("probabilities") or {}).get(st["choice"]) or 0) >= SURE:
            status = st["choice"]
    return (round(float(p_at), 4) if p_at is not None else None), status


def still_at(p_at, company: str, employer: str) -> str:
    if p_at is not None and p_at >= SURE:
        return "yes"
    if p_at is not None and p_at <= 1 - SURE:
        return "no"
    if not employer:
        return "unknown"
    if same_company(company, employer):
        return "yes"
    # A different employer on the first profile with the same name is a move only when nothing better was asked: when
    # Exa answered and was unsure, that profile may be someone else with the name (5-Dec-2026: Ather's VP of Analytics
    # was reported as "moved" to a dental clinic -- another Ankit Mogra -- on a 45% answer). Unsure stays unknown.
    return "unknown" if p_at is not None else "no"


def _unsure(job: dict) -> bool:
    """An answer Exa gave and was not sure of (between 1 - SURE and SURE)."""
    p = (job or {}).get("still_at_p")
    return isinstance(p, (int, float)) and 1 - SURE < p < SURE


def read_profile(asked: dict, results: list, decisions: dict | None = None) -> dict:
    p_at, status = read_decisions({"decisions": decisions} if decisions else {})
    for res in results or []:
        if isinstance(res, dict) and same_person(asked["name"], _profile_name(res)):
            employer, title = current_job(res)
            return {"ref": asked["ref"], "still_at": still_at(p_at, asked["company"], employer),
                    "still_at_p": p_at, "company_status": status, "employer": employer, "title": title,
                    "profile_url": str(res.get("url") or "")[:300]}
    return {"ref": asked["ref"], "still_at": still_at(p_at, asked["company"], ""), "still_at_p": p_at,
            "company_status": status, "employer": "", "title": "", "profile_url": ""}


# -- on a lead -----------------------------------------------------------------

def job_of(lead) -> dict | None:
    job = (getattr(lead, "extra", None) or {}).get("job")
    return job if isinstance(job, dict) else None


def moved(lead) -> dict | None:
    """The new job of a lead the last check found had left, else None."""
    job = job_of(lead)
    # "no" on an unsure answer is read as unknown: a result the licence server worked out before it knew this rule
    # (or one stored earlier) does not show a stranger's job as theirs.
    return job if job and job.get("still_at") == "no" and job.get("employer") and not _unsure(job) else None


def checked_recently(lead, today: date | None = None) -> bool:
    job = job_of(lead)
    try:
        when = datetime.strptime(str((job or {}).get("checked_at") or ""), "%Y-%m-%d").date()
    except ValueError:
        return False
    return (today or date.today()) - when < timedelta(days=FRESH_DAYS)


def can_check(lead) -> bool:
    return (lead is not None and bool(str(getattr(lead, "name", "") or "").strip())
            and bool(str(getattr(lead, "company", "") or "").strip()))


def needs_check(lead, today: date | None = None) -> bool:
    """A lead with a name and a company that has not been checked in the last 30 days."""
    return can_check(lead) and not checked_recently(lead, today)


def due(leads, today: date | None = None) -> list:
    """The leads the monthly reminder counts."""
    return [lead for lead in leads or () if needs_check(lead, today)]


def apply(lead, row: dict, today: date | None = None) -> None:
    lead.extra = lead.extra if isinstance(lead.extra, dict) else {}
    said = row.get("still_at") if row.get("still_at") in ("yes", "no") else "unknown"
    stranger = said == "no" and _unsure({"still_at_p": row.get("still_at_p")})
    if stranger:
        # See still_at(): an unsure answer never makes a stranger's job a move, and the stranger's job and profile are
        # not kept against this person either.
        said = "unknown"
    lead.extra["job"] = {"still_at": said,
                         "employer": "" if stranger else str(row.get("employer") or "")[:160],
                         "title": "" if stranger else str(row.get("title") or "")[:160],
                         "profile_url": "" if stranger else str(row.get("profile_url") or "")[:300],
                         "still_at_p": row.get("still_at_p") if isinstance(row.get("still_at_p"), (int, float)) else None,
                         "company_status": row.get("company_status") if row.get("company_status") in COMPANY_STATUS else "",
                         "checked_at": (today or date.today()).isoformat()}


def at_new_company(lead):
    """The same person as a new lead at the company they moved to: their name, the new title and
    employer, their profile; no e-mail or number (those were their OLD company's)."""
    job = moved(lead)
    if job is None:
        return None
    new = copy.deepcopy(lead)
    new.company, new.title = job["employer"], job.get("title") or ""
    new.email, new.phone = "", ""
    extra = {k: v for k, v in (getattr(lead, "extra", None) or {}).items()
             if k in ("linkedin", "linkedin_url", "location", "country")}
    if job.get("profile_url"):
        extra["linkedin_url"] = job["profile_url"]
    extra["moved_from"] = str(getattr(lead, "company", "") or "")
    new.extra = extra
    return new


# -- asking ---------------------------------------------------------------------

def _direct_one(asked: dict, key: str) -> dict | None:
    import requests
    body = {"query": " ".join(x for x in (asked["name"], asked["title"], asked["company"]) if x),
            "category": "people", "type": "auto", "numResults": 3,
            "contents": {"text": {"maxCharacters": 2500}, "highlights": True},
            "decisions": decisions_for(asked)}
    try:
        r = requests.post(EXA_SEARCH_URL, headers={"x-api-key": key, "Content-Type": "application/json"},
                          json=body, timeout=40)
    except Exception:                                   # noqa: BLE001
        return None
    if r.status_code != 200:
        return None
    try:
        data = r.json()
    except Exception:                                   # noqa: BLE001
        return None
    results = data.get("results") if isinstance(data, dict) else None
    return read_profile(asked, results if isinstance(results, list) else [], (data or {}).get("decisions"))


def check(leads, cfg: dict | None = None, on_progress=None, *, ask_direct=None) -> dict:
    """Check each lead that is due, up to LIMIT, and record what came back on it.
    {"asked", "moved", "still", "unknown", "failed", "why"}. `ask_direct` is the test seam."""
    from . import signals
    why: list = []
    out = {"asked": 0, "moved": 0, "still": 0, "unknown": 0, "failed": 0, "why": why}
    todo = [lead for lead in leads or () if needs_check(lead)][:LIMIT]
    total = len(todo)
    if on_progress:
        on_progress(0, total)
    key = "" if gateway.pooled() else signals.exa_key(cfg)
    if not gateway.pooled() and not key:
        why.append("Checking who has moved needs Prism's credits or your own Exa key.")
        out["failed"] = total
        return out
    one = ask_direct or _direct_one
    for i in range(0, total, BATCH):
        chunk = todo[i:i + BATCH]
        asked = [{"ref": "M%d" % (i + j), "name": str(l.name or "").strip(), "company": str(l.company or "").strip(),
                  "title": str(l.title or "").strip()} for j, l in enumerate(chunk)]
        if gateway.pooled():
            if gateway.exhausted():
                out["failed"] += total - i
                why.append(gateway.exhausted())
                break
            rows = gateway.person_check(asked, why)
        else:
            with ThreadPoolExecutor(max_workers=5) as pool:
                rows = [r for r in pool.map(lambda a: one(a, key), asked) if r is not None]
            if len(rows) < len(asked):
                why.append("Exa could not be asked about some of them — check the key and the connection.")
                out["failed"] += len(asked) - len(rows)
        if rows is None:
            out["failed"] += len(chunk)
        else:
            by_ref = {str(r.get("ref")): r for r in rows if isinstance(r, dict)}
            for a, lead in zip(asked, chunk):
                row = by_ref.get(a["ref"])
                if row is None:
                    continue
                apply(lead, row)
                out["asked"] += 1
                state = lead.extra["job"]["still_at"]
                out["moved" if state == "no" else "still" if state == "yes" else "unknown"] += 1
        if on_progress:
            on_progress(min(i + len(chunk), total), total)
    out["why"] = list(dict.fromkeys(w for w in why if w))
    return out
