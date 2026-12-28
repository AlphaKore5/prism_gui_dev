"""Hunter's free cross-company search: the main source of people (the owner, 28-Dec-2026). It costs nothing,
and gives half names ("Neil P.") with the company's website; opening one (`reveal`, per person) brings the full
name and the e-mail. Asked through the licence server (gateway)."""
from __future__ import annotations

from . import filters, gateway, industries
from .apollo import PREVIEW
from .identity import norm_text
from .models import Lead

# LinkedIn's industry numbers, which Hunter filters by.
INDUSTRY_CODES = industries.CODES
COUNTRIES = {"india": "IN", "united states": "US", "united kingdom": "GB", "germany": "DE", "france": "FR",
             "italy": "IT", "spain": "ES", "netherlands": "NL", "united arab emirates": "AE", "saudi arabia": "SA",
             "canada": "CA", "australia": "AU", "singapore": "SG", "japan": "JP"}
_TOP = ("chief executive", "ceo", "managing director", "founder", "owner", "proprietor", "president", "chairman")
_SAID = {"chief executive officer": ("ceo", "chief executive"), "managing director": ("md",),
         "chief operating officer": ("coo",), "chief technology officer": ("cto",),
         "chief information officer": ("cio",), "general manager": ("gm",)}
_BATCH = 10          # handles one reveal call takes
_PAGES = 6           # pages of 100 one search reads at most: free, about 10 seconds each


def _codes(spec) -> str:
    wanted = {str(i).strip().lower() for i in spec.industries.include}
    return ",".join(str(c) for c in sorted({c for name, codes in INDUSTRY_CODES.items()
                                            if name.lower() in wanted for c in codes}))


def countries(spec) -> list:
    """The countries to ask, or [] when Hunter cannot honour the search: it filters by a company's country and
    industry only, so a city, a size band or a named company is left to the other sources."""
    if (spec.companies.include or spec.company_hq.active or spec.headcount or spec.revenue
            or spec.years_in_role or spec.changed_jobs_90d):
        return []
    if spec.industries.include and not _codes(spec):
        return []
    places = [" ".join(str(p).split()).lower() for p in spec.locations.include]
    if not places or any(p not in COUNTRIES for p in places):
        return []
    return [(COUNTRIES[p], p.title()) for p in places]


def title_fits(title: str, spec) -> bool:
    """Hunter has no job-title filter, so it is applied here."""
    wanted = spec.job_titles.include
    if not wanted:
        return True
    words = set(filters._tokens(title))
    for value in wanted:
        low = " ".join(str(value).split()).lower()
        if any(filters._carries(words, alt) for alt in filters._alternatives(value)):
            return True
        if any(filters._has_phrase(title, alt) for alt in _SAID.get(low, ())):
            return True
        # A search for the boss takes every word a boss goes by.
        if (spec.similar_titles and low.startswith(_TOP[:6]) and "vice" not in words
                and any(filters._has_phrase(title, top) for top in _TOP)):
            return True
    return False


def _seniority(spec) -> str:
    """Owners and chiefs are Hunter's "executive"; a plant or purchase head is "senior"."""
    top = all(any(t in str(v).lower() for t in _TOP + ("chief", "director")) for v in spec.job_titles.include)
    return "executive" if top else "executive,senior"


def _lead(row: dict, industry: str, place: str, spec) -> Lead | None:
    name, title, domain = (" ".join(str(row.get(k) or "").split()) for k in ("name", "position", "domain"))
    company = " ".join(str(row.get("company_name") or "").split()) or domain.split(".")[0].title()
    if not (name and title and company and row.get("reveal_handle")) or not title_fits(title, spec):
        return None
    lead = Lead(name=name, title=title, company=company, industry=industry)
    # The same flags a free Apollo card carries: half a name, opened on request.
    lead.extra.update({PREVIEW: True, "hunter_handle": str(row["reveal_handle"]), "apollo_has_email": True,
                       "apollo_has_phone": bool(row.get("phone_number_exists")), "asked_place": place})
    if domain:
        lead.extra["company_domain"] = domain
    lead.extra["hunter_key"] = f"{norm_text(name)}|{domain.lower()}"
    # Seniority, function and exclusions are read off the title and company, as for anyone else.
    rest = filters.SearchSpec.from_dict(dict(spec.to_dict(), locations={}))
    return None if filters.match_person(rest, lead) else lead


def search(spec, target: int, skip=None, pages: int = _PAGES, on_page=None) -> list:
    """Up to `target` people inside the filters. [] whenever Hunter cannot be asked."""
    wanted = countries(spec)
    codes, seniority = _codes(spec), _seniority(spec)
    industry = spec.industries.include[0] if len(spec.industries.include) == 1 else ""
    found: dict = {}
    for country, place in wanted:
        after = ""
        for _ in range(max(1, pages)):
            got = gateway.hunter_search(country, codes, seniority, after)
            if got is None:
                return list(found.values())[:target]
            for row in got.get("people") or []:
                lead = _lead(row, industry, place, spec) if isinstance(row, dict) else None
                if lead is None or (skip is not None and lead in skip):
                    continue
                found.setdefault(lead.extra["hunter_key"], lead)        # one row per address: one per person
            if on_page:
                on_page(list(found.values())[:target])
            after = got.get("next") or ""
            if not after or len(found) >= target:
                break
    return list(found.values())[:target]


def is_hunter(lead) -> bool:
    extra = getattr(lead, "extra", None) or {}
    return bool(extra.get(PREVIEW) and extra.get("hunter_handle"))


def reveal(leads: list, on_progress=None) -> dict:
    """Open the ticked Hunter rows in place: full name and e-mail. Counts as apollo.reveal_leads gives them."""
    todo = [l for l in leads if is_hunter(l)]
    out = {"asked": len(todo), "found": 0, "missing": 0, "emails": 0}
    for start in range(0, len(todo), _BATCH):
        batch = todo[start:start + _BATCH]
        try:
            matches = gateway.hunter_reveal([l.extra["hunter_handle"] for l in batch])
        except gateway.GatewayError:
            if not out["found"]:
                raise
            out["stopped"] = True
            break
        for lead, person in zip(batch, list(matches) + [None] * (len(batch) - len(matches))):
            email = str((person or {}).get("email") or "").strip() if isinstance(person, dict) else ""
            if not email:
                out["missing"] += 1
                continue
            out["found"] += 1
            out["emails"] += 1
            name = " ".join(str(person.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
            lead.name = name or lead.name
            lead.title = str(person.get("position") or "").strip() or lead.title
            lead.email = email
            status = str((person.get("verification") or {}).get("status") or "").lower()
            lead.extra.update({"email_source": "hunter",
                               "email_check": "valid" if status == "valid" else "unknown"})
            if person.get("linkedin_url"):
                lead.extra["linkedin"] = str(person["linkedin_url"])
            lead.extra.pop(PREVIEW, None)
        if on_progress:
            on_progress(min(start + _BATCH, len(todo)), len(todo))
    return out
