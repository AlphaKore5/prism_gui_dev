"""
Prism Sales Automation — a person's own mobile number
─────────────────────────────────────────────────────
`phones.py` finds the number a COMPANY publishes. This finds one PERSON's mobile, from three
sources asked in turn, cheapest first — ai_ark, then ReverseContact, then ContactOut — each of
which charges only for a number it returns (prospector/phone_waterfall.py, 24-Nov-2026).

  · On the credit pool the licence server asks them (prism-license-server, /v1/leads/mobile-find):
    it holds the Monid account, this machine never sees that key, and the customer is charged
    credits once, only for a number found. One request, answered in seconds.
  · With the owner's OWN Monid key (direct mode, `find_direct`) this machine asks them itself.

Either way the lookups run a few at a time, a key or wallet that is refused stops the batch, and
a person nobody knows costs nothing.

What a number means: it is a source's, format-checked (the same strict reading as
`phones.normal_phone`). Nothing has rung it. It is recorded with where it came from —
`provider: "ai_ark"` (and so on), `scope: "person"` — beside, never over, a number the person
came with.
"""
from __future__ import annotations

import time
from datetime import datetime

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import gateway, monid_run, phone_waterfall, phones
from .verify import _domain_of, _name_parts, _registrable

LIMIT = 25                      # people per press: each is a lookup of its own
WORKERS = 3                     # lookups asked at once: each waits on a few sources in turn


def _who(lead) -> tuple | None:
    """(first name, last name, company domain) — what Apollo needs to find one
    person — or None when the lead does not give all three."""
    first, last = _name_parts(getattr(lead, "name", ""))
    domain = _registrable(phones.domain_of(lead) or _domain_of(lead))
    return (first, last, domain) if first and last and domain else None


# A person's own number, as recorded: "mobile", or "unknown" when the digits cannot tell (a number that starts
# 6-8, or an international one) and the source did not say. Both are the person's number, and both stop a
# second lookup: counting only "mobile" asked for the same person again and charged again (24-Nov-2026).
_OWN_KINDS = ("mobile", "unknown")


def has_mobile(lead) -> bool:
    """A mobile of the person's own is already on the lead."""
    return any(isinstance(p, dict) and p.get("scope") == "person" and p.get("kind") in _OWN_KINDS
               for p in (getattr(lead, "extra", None) or {}).get("phones") or ())


def entry_of(lead) -> dict | None:
    """The record of the person's own mobile (`extra["phones"]`, scope "person"), or None.
    It can sit beside a number the person came with, which `lead.phone` keeps."""
    for p in (getattr(lead, "extra", None) or {}).get("phones") or ():
        if isinstance(p, dict) and p.get("scope") == "person" and p.get("kind") in _OWN_KINDS:
            return p
    return None


RECHECK_DAYS = 30               # a person every source said nothing about is not offered again before this


def mark_checked(lead, today=None) -> None:
    """Every source was asked for this person's mobile and none had one: remember when, so Prism does not offer
    (and charge) the same lookup again (the owner, 5-Dec-2026: "now it again suggests client to get a mobile number
    -- i want to avoid this")."""
    if lead is None:
        return
    lead.extra = lead.extra if isinstance(lead.extra, dict) else {}
    lead.extra["mobile_checked"] = (today or datetime.now().date()).isoformat()


def checked_on(lead) -> str:
    """The day every source came back empty for this person (ISO), within RECHECK_DAYS; else ""."""
    when = str(((getattr(lead, "extra", None) or {}).get("mobile_checked")) or "")
    try:
        day = datetime.fromisoformat(when).date()
    except ValueError:
        return ""
    return when if (datetime.now().date() - day).days < RECHECK_DAYS else ""


def needs_mobile(lead) -> bool:
    # An Apollo preview row (half a name) waits for Reveal: a mobile is bought by name.
    from . import apollo
    return (lead is not None and not apollo.is_half_named(lead) and not has_mobile(lead)
            and not checked_on(lead) and _who(lead) is not None)


def needs_name_first(lead) -> bool:
    """A free search card (half a name) that can be opened and then looked up: the reveal brings the full name
    the mobile lookup needs, so "Get mobile number" does both, asking once (the owner, 28-Dec-2026)."""
    from . import apollo
    if lead is not None and (lead.extra or {}).get("free_name") and can_ask(lead):
        return False                    # the name is already known: the number is asked for straight away
    return (lead is not None and apollo.is_preview(lead) and bool((lead.extra or {}).get("apollo_id") or (lead.extra or {}).get("hunter_handle"))
            and bool(str(getattr(lead, "company", "") or "").strip())
            and not has_mobile(lead) and not checked_on(lead))


def exa_on(cfg: dict | None = None) -> bool:
    """Exa can be asked for mobiles: the credit pool's server names it ready, or (direct mode) there is
    an Exa key of the developer's own."""
    from . import signals
    return gateway.ready("mobile_exa") if gateway.pooled() else bool(signals.exa_key(cfg))


def can_ask(lead, cfg: dict | None = None) -> bool:
    """Get mobile numbers can do something for this lead: the Monid sources can (a name and a company
    website), or Exa can (a name and a company) — Exa is asked first, so the website is not needed then."""
    from . import exa_mobiles
    return needs_mobile(lead) or (exa_on(cfg) and exa_mobiles.ready(lead))


def apply(lead, number: str, kind: str = "mobile", provider: str = "apollo") -> bool:
    """Record a found mobile on a lead, in `extra["phones"]` with where it came from.
    It becomes `lead.phone` — the field the export, the drafts and the Call button
    read — when the lead has none, or has only a company number Find phones put
    there; a number the person came with (a sheet's, one typed in) is never
    replaced. True when it added."""
    if not number:
        return False
    lead.extra = lead.extra if isinstance(lead.extra, dict) else {}
    entries = [p for p in (lead.extra.get("phones") or []) if isinstance(p, dict)]
    if any(p.get("number") == number for p in entries):
        return False
    ours = phones.entry_for(lead)                       # a company number Find phones found
    replaces = ours is not None and ours.get("scope") == "company"
    entries.append({"number": number, "kind": kind or "mobile", "scope": "person",
                    "source": "other", "source_url": "",
                    "found_at": datetime.now().date().isoformat(),
                    "provider": provider or "apollo", "checked": "format", "read": phones.READING})
    lead.extra["phones"] = entries
    if not str(lead.phone or "").strip() or replaces:
        lead.phone = number
    return True


def find(leads, cfg: dict | None = None, on_progress=None, *, sleep=None, follow_on: bool = False) -> dict:
    """Find the mobile of every lead that has none, up to LIMIT of them, and write what comes
    back onto those leads.

    Returns {"asked": people looked up, "found": numbers found, "given": leads that now have
    one, "failed": people who could not be looked up at all, "pending": 0 (kept for the callers
    that read it), "by": {source: numbers}, "why": the reasons, one sentence each, without
    repeats}. A pool that runs dry, or a Monid key or wallet that is refused, stops the batch:
    what was found is kept. `sleep` is accepted and ignored (the lookups no longer poll). `follow_on`: Find phones
    asking after it found only an office line -- the server prices these as its free follow-on (5-Dec-2026).

    The same person twice in `leads` ("Yogendra Kumar" and "Yogendra Kumar PMP" at CNH) is asked about once and
    charged once; the others get the number found (5-Dec-2026: one list paid for the same mobile twice)."""
    groups: dict = {}
    for lead in leads or ():
        groups.setdefault(same_person_key(lead), []).append(lead)
    unique = [members[0] for members in groups.values()]
    out = _find_unique(unique, cfg, on_progress, follow_on=follow_on)
    for members in groups.values():
        found = entry_of(members[0])
        for twin in members[1:]:
            if found and not has_mobile(twin) and apply(twin, found.get("number") or "", found.get("kind") or "mobile",
                                                        found.get("provider") or ""):
                out["given"] = int(out.get("given", 0)) + 1
    return out


_TITLES = {"dr", "mr", "mrs", "ms", "er", "prof", "pmp", "phd", "mba", "ca", "cpa", "cfa", "pe", "csm", "cssbb",
           "pgdm", "btech", "mtech", "be", "me", "bsc", "msc", "jr", "sr"}


def same_person_key(lead) -> tuple:
    """(name words without titles and letters after the name, company) -- what makes two rows one person."""
    import re
    words = [w for w in re.findall(r"[a-z]+", str(getattr(lead, "name", "") or "").lower()) if w not in _TITLES]
    company = re.sub(r"[^a-z0-9]", "", str(getattr(lead, "company", "") or "").lower())
    for tail in ("privatelimited", "pvtltd", "limited", "ltd", "inc", "llp"):
        if company.endswith(tail) and len(company) > len(tail):
            company = company[: -len(tail)]
    return (" ".join(words), company) if words else (str(id(lead)), company)


def _find_unique(leads, cfg: dict | None = None, on_progress=None, *, follow_on: bool = False) -> dict:
    from . import exa_mobiles, signals
    if not gateway.pooled():
        key = signals.exa_key(cfg)
        first = exa_mobiles.find(leads, key=key, on_progress=on_progress) if key else _nothing()
        return _merge(first, find_direct(leads, cfg, on_progress))
    cap = gateway.mobiles_left()
    first = (exa_mobiles.find(leads, cap=cap, on_progress=on_progress, follow_on=follow_on)
             if gateway.ready("mobile_exa") else _nothing())
    if cap is not None:
        cap = max(0, cap - first["found"])
    # Exa first (3-Dec-2026: right for 50% of people, against 41% for the sources below); the people it
    # did not find go on to the Monid sources. A person Exa found now has a mobile, so is not asked again.
    ask = (lambda lead: _ask_pool(lead, follow_on=True)) if follow_on else _ask_pool
    return _merge(first, _batch(leads, on_progress, ask, cap=cap))


def _nothing() -> dict:
    return {"asked": 0, "found": 0, "given": 0, "failed": 0, "pending": 0, "why": [], "by": {}}


def _merge(a: dict, b: dict) -> dict:
    """Two passes' counts as one press's. A person both passes asked is counted once in "asked"
    (the second pass only asks the ones the first did not find, so "asked" is the larger of the two
    plus what the second added); "failed" is what is still failed after both."""
    out = _nothing()
    for k in ("found", "given", "pending"):
        out[k] = int(a.get(k, 0)) + int(b.get(k, 0))
    out["asked"] = max(int(a.get("asked", 0)), int(b.get("asked", 0)) + int(a.get("found", 0)))
    out["failed"] = int(b.get("failed", 0))
    for src, n in list((a.get("by") or {}).items()) + list((b.get("by") or {}).items()):
        out["by"][src] = out["by"].get(src, 0) + n
    out["why"] = list(dict.fromkeys(list(a.get("why") or []) + list(b.get("why") or [])))
    return out


_STOPS = ("quota_numbers", "spend_cap")     # monthly refusals that every later lookup would meet too


def _ask_pool(lead, follow_on: bool = False):
    """One lookup on the credit pool: (result, messages, stop). `stop` is True when the pool is
    spent, which every later lookup would find too."""
    if gateway.exhausted():
        return None, [gateway.exhausted()], True
    if gateway.limited(*_STOPS):
        return None, [gateway.limited(*_STOPS)], True
    first, last, domain = _who(lead)
    why: list = []
    res = gateway.find_mobile(first, last, domain, company=str(getattr(lead, "company", "") or ""),
                              title=str(getattr(lead, "title", "") or ""), why=why, follow_on=follow_on)
    stop = bool(gateway.exhausted() or gateway.limited(*_STOPS))
    if res is None:
        return None, why, stop
    phone, provider = str(res.get("phone") or ""), str(res.get("provider") or "")
    return ({"number": phone, "kind": str(res.get("kind") or "mobile"), "provider": provider,
             "tried": [(provider or "server", "found" if phone else "none")]}, why, stop)


def _batch(leads, on_progress, ask, cap=None) -> dict:
    """The one loop: ask `ask(lead) -> (result | None, messages, stop)` for each person who needs a
    mobile, WORKERS at a time, and write the numbers onto the leads (here, on the calling thread)."""
    why: list = []
    out = {"asked": 0, "found": 0, "given": 0, "failed": 0, "pending": 0, "why": why, "by": {}}
    todo = [lead for lead in leads or () if needs_mobile(lead)][:LIMIT]
    if cap is not None:
        todo = todo[:cap]               # never ask for more than this month's promise has left
    total = len(todo)
    if on_progress:
        on_progress(0, total)
    stopped = threading.Event()

    def one(lead):
        if stopped.is_set():
            return lead, None, [], False
        res, messages, stop = ask(lead)
        if stop:
            stopped.set()
        return lead, res, list(messages or ()), stop

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for future in as_completed([pool.submit(one, lead) for lead in todo]):
            lead, res, messages, _stop = future.result()
            done += 1
            why.extend(m for m in messages if m)
            if res is None:
                out["failed"] += 1
            else:
                tried = res.get("tried") or []
                if tried and all(state == "down" for _src, state in tried):
                    out["failed"] += 1              # every source was down: not "nobody has one"
                else:
                    out["asked"] += 1
                if res.get("number"):
                    out["found"] += 1
                    out["by"][res["provider"]] = out["by"].get(res["provider"], 0) + 1
                    if apply(lead, res["number"], res.get("kind") or "mobile", res["provider"] or "apollo"):
                        out["given"] += 1
            if on_progress:
                on_progress(done, total)
    out["why"] = list(dict.fromkeys(why))
    return out


# -- direct mode: the owner's own Monid wallet --------------------------------

NO_KEY = ("Finding a person's mobile number needs a Monid key — set MONID_API_KEY (or monid_api_key in "
          "the config) and press it again.")


def find_direct(leads, cfg: dict | None = None, on_progress=None, *, find_one=None) -> dict:
    """The same job as `find`, for the developer's / owner's own Monid key instead of the credit
    pool: each person is asked of the phone sources in turn, cheapest first, and the first number
    any of them returns is written onto the lead with the source named. A source charges only
    when it returns a number, so a person nobody knows costs nothing. Same result as `find`.
    `find_one(first, last, domain, key=, company=, title=)` is the test seam for the network."""
    key = monid_run.api_key(cfg)
    if not key:
        return {"asked": 0, "found": 0, "given": 0, "failed": 0, "pending": 0, "why": [NO_KEY], "by": {}}
    one = find_one or phone_waterfall.find

    def ask(lead):
        first, last, domain = _who(lead)
        try:
            return one(first, last, domain, key=key, company=str(getattr(lead, "company", "") or ""),
                       title=str(getattr(lead, "title", "") or "")), [], False
        except monid_run.MonidError as exc:
            return None, [str(exc)], True               # the key or the wallet: every later call would say the same
    return _batch(leads, on_progress, ask)
