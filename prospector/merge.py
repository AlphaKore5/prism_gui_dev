"""One list out of two sources. Apollo's free search gives half names ("Khaysh Po***s" at Unique Plastics);
another source often holds the same person whole, with a LinkedIn link. Matched, the row gets the name at no cost.
Pure: no network, no key."""
from __future__ import annotations

import copy
import re

from .apollo import PREVIEW, is_preview
from . import filters
from .identity import SeenIndex, is_linkedin, norm_company, norm_text
from .models import Lead


def _same_employer(x, y) -> bool:
    a, b = (str((l.extra or {}).get("company_domain") or "").lower() for l in (x, y))
    return (bool(a) and a == b) or _same_company(x.company, y.company)


def _same_half(a, b) -> bool:
    """Two half names of one person: "Neil P." and "Neil Pa***l" at one employer."""
    one, two = (str(l.name or "").strip().partition(" ") for l in (a, b))
    return (bool(one[2] and two[2]) and norm_text(one[0]) == norm_text(two[0])
            and one[2][0].lower() == two[2][0].lower() and _same_employer(a, b))


def _same_company(a, b) -> bool:
    """"Unique Plastics" and "Unique Plastics Pvt Ltd": one name starts the other, word for word."""
    a, b = norm_company(a).split(), norm_company(b).split()
    short = min(len(a), len(b))
    return bool(short) and a[:short] == b[:short]


def _fits(preview, full) -> bool:
    """The full name starts with the preview's first name and ends the way its cut surname does ("Po***s", or
    "P."). Part of a surname is required: a first name and a company alone are not enough to call two people one."""
    first, _, hint = str(preview.name or "").strip().partition(" ")
    words = str(full.name or "").split()
    hint = hint.strip()
    if len(hint) == 2 and hint.endswith("."):
        hint = hint[0] + "*"
    if not (hint and "*" in hint and len(words) > 1) or norm_text(words[0]) != norm_text(first):
        return False
    pattern = ".*".join(re.escape(part) for part in re.split(r"\*+", hint))
    return bool(re.fullmatch(pattern, words[-1], re.IGNORECASE)) and _same_employer(preview, full)


def name_row(lead, name: str, linkedin: str = "", profile_url: str = "") -> None:
    """Give a half-named row its full name. A row that can still be opened (an Apollo id, a Hunter handle) stays
    openable, so its e-mail still comes with the reveal; `free_name` says the name is no longer a gap."""
    lead.name = name
    for key, value in (("linkedin", linkedin), ("profile_url", profile_url)):
        if value and not lead.extra.get(key):
            lead.extra[key] = value
    if lead.extra.get("apollo_id") or lead.extra.get("hunter_handle"):
        lead.extra["free_name"] = True
    else:
        lead.extra.pop(PREVIEW, None)


def compose(hunted: list, found: list, base: list, target: int, waiting: bool = False) -> list:
    """One list: Hunter first with most of the places, the others add people and complete half names, Hunter
    fills what is left. While Hunter is still being read (`waiting`) its places are kept for it. The sources'
    own rows are copied, so this can be run again each time more arrives."""
    hunted, found, base = (copy.deepcopy(list(x)) for x in (hunted, found, base))
    share = (target * 3) // 5
    limit = target - max(0, share - len(hunted)) if waiting else target
    out, _, _ = merge_found(hunted[:share], found, limit)
    out, _, _ = merge_found(out, base, limit)
    out, _, _ = merge_found(out, hunted[share:], target)
    return out


def merge_found(leads: list, more: list, limit: int) -> tuple:
    """`(leads, added, named)`: `more` folded into `leads`. A half-named row takes the full name and links of
    the person it matches; anyone else not already listed is added, up to `limit` people in all."""
    leads, added, named = list(leads), 0, 0
    seen = SeenIndex()
    for lead in leads:
        seen.add(lead)
    for other in more:
        half = next((l for l in leads if is_preview(l) and _fits(l, other)), None)
        if half is not None:
            name_row(half, other.name, other.extra.get("linkedin"), other.extra.get("profile_url"))
            seen.add(half)
            named += 1
        elif other not in seen and len(leads) < limit:
            if any((l.extra or {}).get("free_name") and norm_text(l.name) == norm_text(other.name)
                   and _same_employer(l, other) for l in leads):
                continue                        # already listed: a half-named row that has since been named
            if is_preview(other) and any(_same_half(l, other) if is_preview(l) else _fits(other, l) for l in leads):
                continue                        # someone already listed, under a shorter name
            seen.add(other)
            leads.append(other)
            added += 1
    return leads, added, named


def free_leads(rows: list, spec) -> list:
    """The free search's rows as people, keeping only those inside the filters. A row needs a name, a title
    and a company to be worth a place."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name, title, company = (" ".join(str(row.get(k) or "").split()) for k in ("name", "title", "company"))
        if not (name and title and company):
            continue
        industries = getattr(getattr(spec, "industries", None), "include", None) or []
        lead = Lead(name=name, title=title, company=company, industry=industries[0] if len(industries) == 1 else "")
        lead.extra["location"] = str(row.get("location") or "")
        link = str(row.get("linkedinUrl") or "")
        if link:
            lead.extra["linkedin" if is_linkedin(link) else "profile_url"] = link
        if spec is None or not filters.match_person(spec, lead):
            out.append(lead)
    return out


def free_queries(spec) -> list:
    """The few free searches one run makes, each as free_people's arguments. Ten people each, so each asks
    differently: by filters, then twice by a sentence, which finds other people."""
    titles = [t for t in (spec.job_titles.include or spec.role_terms()) if t][:2] or [""]
    places = [p for p in spec.locations.include if p][:2] or [""]
    words = [w for i in spec.industries.include for w in filters.industry_words(i)][:3] or [""]
    out = [{"title": t, "location": p, "keywords": w} for w in words for t in titles for p in places]
    out = [q for q in out if any(q.values())][:6]
    for word in words[:2]:
        if titles[0] or word:
            said = f"{titles[0] or 'Owners'} of {word + ' ' if word else ''}companies"
            out.append({"description": said + (f" in {places[0]}" if places[0] else "")})
    return out
