"""The full name of a half-named row, from the free LinkedIn search (the owner, 28-Dec-2026). Asked in the
background after a search, top of the list first; nothing is charged."""
from __future__ import annotations

import re

from . import gateway, merge
from .apollo import is_half_named
from .identity import norm_text
from .models import Lead

FAILED = "failed"               # the search could not be asked at all
_LEGAL = re.compile(r"(?i)\b(private|pvt|limited|ltd|llp|inc)\b\.?")


def wants_name(lead) -> bool:
    return (is_half_named(lead) and not (lead.extra or {}).get("name_tried")
            and bool(str(lead.company or "").strip()) and len(str(lead.name or "").split()) > 1)


def find(lead):
    """(full name, LinkedIn link), None when nobody or two different people fit, or FAILED."""
    company = " ".join(_LEGAL.sub(" ", re.sub(r"\(.*?\)", " ", str(lead.company))).split()) or str(lead.company)
    rows = gateway.name_rows(company, str(lead.name).split()[0])
    if rows is None:
        return FAILED
    fits: dict = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = " ".join(str(row.get("name") or "").split())
        other = Lead(name=name, company=str(row.get("company") or ""))
        if name and merge._fits(lead, other):           # first name, the letters shown, and the same employer
            fits.setdefault(norm_text(name), (name, str(row.get("linkedinUrl") or "")))
    return next(iter(fits.values())) if len(fits) == 1 else None
