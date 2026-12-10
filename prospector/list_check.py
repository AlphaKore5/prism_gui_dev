"""
Prism Sales Automation — Check a list
─────────────────────────────────────
A customer's contact list (a Sales Navigator / Apollo export, a sheet they bought) is checked
against what can be found today, the way it was done by hand on 3-Dec-2026 for 252 people:

  * is each person still at the company the list names, and where are they now;
  * Prism looks up each person's mobile ITSELF — from their name, designation and company,
    never from the list's own number — and then compares: the same number as the list's,
    a different one, or none found.

The answer is a report, one row per person, that the customer keeps (write_report → .xlsx).
Nothing goes into Leads unless the customer asks for that separately.

The lookups are the ones Leads already makes (prospector/moved.py, prospector/mobiles.py), so a
person costs at most one "who's moved" check and one mobile number found, both said before it runs.
"""
from __future__ import annotations

import re

from . import mobiles, moved, phones

_NUMBERISH = re.compile(r"phone|mobile|contact|number|cell|tel", re.I)

COLUMNS = (("name", "Name"), ("company", "Company (list)"), ("title", "Designation (list)"),
           ("still_at", "Still at that company?"), ("company_status", "Company today"),
           ("now_employer", "Works at now"),
           ("now_title", "Title now"), ("profile_url", "Profile"),
           ("list_numbers", "Number(s) on the list"), ("found_number", "Number Prism found"),
           ("found_by", "Found by"), ("verdict", "List number"))

_STATUS_WORDS = {"operating": "Operating", "acquired": "Acquired / merged", "shut_down": "Shut down"}

VERDICTS = {"same": "Confirmed — Prism found the same number",
            "different": "Different — Prism found another number",
            "not_found": "Not found — Prism found no number",
            "none_on_list": "No number on the list"}


def ten(number) -> str:
    """The national 10 digits of an Indian number, else the digits as written."""
    d = re.sub(r"\D", "", str(number or ""))
    if d.startswith("91") and len(d) == 12:
        return d[2:]
    if d.startswith("0") and len(d) == 11:
        return d[1:]
    return d


def list_numbers(lead) -> list:
    """Every number the list itself gave for this person: its phone column and any other column
    whose header says it is a number ("Alternate Number", "Mobile 2"…), one or more to a cell."""
    raw = [str(getattr(lead, "phone", "") or "")]
    custom = ((getattr(lead, "extra", None) or {}).get("custom")) or {}
    if isinstance(custom, dict):
        raw += [str(v) for k, v in custom.items() if _NUMBERISH.search(str(k))]
    out = []
    for cell in raw:
        for part in re.split(r"[|,;/]+", cell):
            d = ten(part)
            if len(d) >= 8 and d not in out:
                out.append(d)
    return out


def _found(lead) -> tuple:
    entry = mobiles.entry_of(lead)
    return (entry.get("number") or "", entry.get("provider") or "") if entry else ("", "")


def verdict(on_list: list, found: str) -> str:
    if not on_list:
        return "none_on_list"
    if not found:
        return "not_found"
    return "same" if ten(found) in on_list else "different"


def reuse(leads, known) -> int:
    """Put on each list row what Prism already found for that person (same name and company, mobiles.
    same_person_key): a mobile Prism looked up itself, a "no mobile" this month, and a who's-moved check from this
    month. Those rows are then neither asked nor charged again (5-Dec-2026: a list of people looked up an hour
    earlier cost 52 credits, 46 of them for answers Prism already had). A number that came from a list is never
    reused -- only `extra["phones"]` entries a lookup found. Returns how many rows got something."""
    by_key: dict = {}
    for k in known or ():
        if k is not None:
            by_key.setdefault(mobiles.same_person_key(k), []).append(k)
    given = 0
    for lead in leads:
        got = False
        for k in by_key.get(mobiles.same_person_key(lead), ()):
            entry = mobiles.entry_of(k)
            if entry and not mobiles.has_mobile(lead):
                lead.extra.setdefault("phones", []).append(dict(entry))
                got = True
            if mobiles.checked_on(k) and not mobiles.has_mobile(lead):
                lead.extra["mobile_checked"] = k.extra["mobile_checked"]
                got = True
            if moved.checked_recently(k) and not moved.checked_recently(lead):
                lead.extra["job"] = dict(moved.job_of(k))
                got = True
        given += int(got)
    return given


def to_ask(leads, known) -> tuple:
    """(who's-moved checks, mobile lookups) still to pay for once what Prism knows is reused -- what the question
    before a check prices. Works on copies: the list rows are not changed."""
    import copy
    rows = [copy.deepcopy(lead) for lead in leads or () if lead is not None]
    for lead in rows:
        lead.phone = ""
        lead.extra = dict(lead.extra or {})
        lead.extra.pop("phones", None)
    reuse(rows, known)
    return (sum(1 for lead in rows if not moved.checked_recently(lead)),
            sum(1 for lead in rows if not mobiles.has_mobile(lead) and not mobiles.checked_on(lead)))


def check(leads, cfg: dict | None = None, on_progress=None, known=None) -> dict:
    """Run both checks over `leads` (a list just read from the customer's file) and return
    {"rows": [report rows], "counts": {...}, "why": [...]}. The list's own numbers are set aside
    first, so they are never what is asked with. `known`: people Prism already holds -- what it found for them
    is used instead of asking again (reuse())."""
    leads = [lead for lead in leads or () if lead is not None]
    on_list = {id(lead): list_numbers(lead) for lead in leads}
    for lead in leads:
        lead.phone = ""                                   # looked up blind: the list's number is not sent
        lead.extra = dict(lead.extra or {})
        lead.extra.pop("phones", None)
    reuse(leads, known)
    total = len(leads) * 2
    why: list = []

    def step(base):
        return (lambda i, n: on_progress(base + i, total)) if on_progress else None

    if on_progress:
        on_progress(0, total)
    done = 0
    for i in range(0, len(leads), moved.LIMIT):
        chunk = leads[i:i + moved.LIMIT]
        got = moved.check(chunk, cfg, on_progress=step(done))
        why += got.get("why") or []
        done += len(chunk)
    for i in range(0, len(leads), mobiles.LIMIT):
        chunk = leads[i:i + mobiles.LIMIT]
        got = mobiles.find(chunk, cfg, on_progress=step(done))
        why += got.get("why") or []
        done += len(chunk)
        if any(str(w).startswith(("You have no credits", "You don't have enough")) for w in got.get("why") or ()):
            break
    rows = []
    counts = {k: 0 for k in VERDICTS}
    counts["moved"] = 0
    for lead in leads:
        job = moved.job_of(lead) or {}
        number, by = _found(lead)
        v = verdict(on_list[id(lead)], number)
        counts[v] += 1
        # A move only as moved.moved() reads it: an unsure "no" (another person with the name -- 5-Dec-2026, a VP
        # reported as a dentist) is "Couldn't tell", and that stranger's job and profile are not printed.
        stranger = job.get("still_at") == "no" and moved.moved(lead) is None
        said = "unknown" if stranger else job.get("still_at")
        counts["moved"] += 1 if said == "no" else 0
        rows.append({"name": lead.name, "company": lead.company, "title": lead.title,
                     "still_at": {"yes": "Yes", "no": "No — moved"}.get(said, "Couldn't tell"),
                     "company_status": _STATUS_WORDS.get(job.get("company_status") or "", ""),
                     "now_employer": "" if stranger else job.get("employer") or "",
                     "now_title": "" if stranger else job.get("title") or "",
                     "profile_url": "" if stranger else job.get("profile_url") or "",
                     "list_numbers": " | ".join(on_list[id(lead)]),
                     "found_number": phones.display(number, "mobile") if number else "",
                     "found_by": phones.provider_label({"provider": by}) if by else "",
                     "verdict": VERDICTS[v]})
    return {"rows": rows, "counts": counts, "why": list(dict.fromkeys(w for w in why if w))}


def write_report(rows: list, path: str) -> None:
    """The report as an .xlsx: one row per person, a header row, the columns sized to read."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Checked list"
    ws.append([label for _key, label in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    from .exports import safe_cell      # a name or employer is a stranger's text: never a formula (issue #23)
    for r in rows:
        ws.append([safe_cell(str(r.get(key) or "")) for key, _label in COLUMNS])
    for i, (key, label) in enumerate(COLUMNS, start=1):
        width = max([len(label)] + [len(str(r.get(key) or "")) for r in rows[:200]])
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(48, max(10, width + 2))
    ws.freeze_panes = "A2"
    wb.save(path)
