"""
Prism Sales Automation — people's own mobiles, asked of Exa first
──────────────────────────────────────────────────────────────────
Measured 3-Dec-2026 on 199 people whose numbers a customer had already checked: Exa's agent,
given only a person's name, designation, company and industry, came back with the right
mobile for 50% of them; the Monid sources (ai_ark → ReverseContact → ContactOut) for 41%;
the two together for 62%. So "Get mobile numbers" asks Exa first, ten people to a run, and
only the people Exa did not find go on to the Monid sources (prospector/mobiles.py).

  · On the credit pool the licence server asks Exa (/v1/leads/mobile-batch-start and -read):
    it holds the key, and charges per number kept.
  · With the developer's own Exa key (direct mode) this machine asks Exa itself.

What is kept is the same either way (the server's copy is leads_gateway.mobiles_exa_read):
  * only a number on the row that NAMES the person asked for (an agent can put one person's
    number on the next row — it did on 3-Dec);
  * only a mobile, or a number the digits cannot place; never a desk line;
  * a number of another country only for a person not in India (14 of the 36 wrong numbers
    on 3-Dec were foreign numbers for people in India).
A run at "medium" takes minutes, so the runs are started together and read until done.
"""
from __future__ import annotations

import re
import time
import uuid

from . import apollo, gateway, phones
from .verify import _domain_of, _registrable

BATCH = 10                      # people to one Exa run
POLL = 15.0                     # seconds between reads of the runs still going
WAIT = 600.0                    # a run not done in ten minutes is given up (its people go on to Monid)
EFFORT = "medium"
_FIXED_USD, _PER_NUMBER_USD = 0.10, 0.07

QUERY = (
    "For each person (name, designation, company, industry), find their own mobile / direct phone "
    "number. Identify the right person first: their professional profile must match the name, "
    "the company and the designation. Then use phone contact enrichment. Return one output row "
    "per input row, echoing its ref and the person's name exactly. Never guess, complete or "
    "construct a number; leave phones empty when none is found.")

_NAME_NOISE = {"dr", "mr", "mrs", "ms", "prof", "er", "ca", "pmp", "phd", "jr", "sr"}


def name_tokens(name: str) -> set:
    return {t for t in re.findall(r"[a-z]+", str(name or "").casefold())
            if len(t) >= 2 and t not in _NAME_NOISE}


def same_person(asked: str, returned: str) -> bool:
    """Every word of the shorter name is in the longer one ("Yogendra Kumar" / "Yogendra Kumar PMP")."""
    a, b = name_tokens(asked), name_tokens(returned)
    if not a or not b:
        return False
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    return small <= big


def in_india(country: str) -> bool:
    return str(country or "").strip().casefold() in ("", "in", "ind", "india", "bharat")


def ready(lead) -> bool:
    """A person Exa can be asked about: a name and a company, no mobile yet, not a half-named preview."""
    from .mobiles import checked_on, has_mobile
    return (lead is not None and not apollo.is_half_named(lead) and not has_mobile(lead) and not checked_on(lead)
            and len(name_tokens(getattr(lead, "name", ""))) >= 1
            and bool(str(getattr(lead, "company", "") or "").strip()))


def _country(lead) -> str:
    extra = getattr(lead, "extra", None) or {}
    return str(extra.get("country") or "").strip()[:40]


def person(ref: str, lead) -> dict:
    """What is sent about one person: who they are and where they work, never a number."""
    words = str(getattr(lead, "name", "") or "").split()
    first, last = (words[0], " ".join(words[1:])) if words else ("", "")
    extra = getattr(lead, "extra", None) or {}
    return {"ref": ref, "first_name": first[:60], "last_name": last[:60],
            "company": str(getattr(lead, "company", "") or "")[:120],
            "title": str(getattr(lead, "title", "") or "")[:120],
            "industry": str(getattr(lead, "industry", "") or extra.get("industry") or "")[:80],
            "domain": _registrable(phones.domain_of(lead) or _domain_of(lead))[:120],
            "country": _country(lead)}


def body(people: list) -> dict:
    """The Exa agent request for one batch (direct mode; the server builds its own)."""
    n = len(people)
    return {"query": QUERY, "effort": EFFORT,
            "input": {"data": [{"ref": p["ref"], "name": (p["first_name"] + " " + p["last_name"]).strip(),
                                "designation": p["title"], "company": p["company"],
                                "company_website": p["domain"], "industry": p["industry"],
                                "country": p["country"] or "India"} for p in people]},
            "outputSchema": {"type": "object", "required": ["rows"], "properties": {"rows": {
                "type": "array", "maxItems": n, "items": {
                    "type": "object", "required": ["ref", "name", "phones"],
                    "properties": {"ref": {"type": "string"}, "name": {"type": "string"},
                                   "profile_url": {"type": "string"},
                                   "phones": {"type": "array", "maxItems": 3,
                                              "items": {"type": "string", "format": "phone"}}}}}}},
            "budget": {"maxCostDollars": max(1.0, round(_FIXED_USD + _PER_NUMBER_USD * n + 0.05, 2))}}


def read(people: list, got) -> list:
    """[{ref, phone, kind, provider}] — the numbers worth keeping from an Exa run's rows."""
    by_ref = {p["ref"]: p for p in people}
    out = []
    for item in got if isinstance(got, list) else []:
        if not isinstance(item, dict):
            continue
        p = by_ref.pop(str(item.get("ref") or ""), None)
        if p is None or not same_person((p["first_name"] + " " + p["last_name"]).strip(), item.get("name") or ""):
            continue
        for raw in item.get("phones") if isinstance(item.get("phones"), list) else []:
            num = raw.get("number") if isinstance(raw, dict) else raw
            got_num = phones.normal_phone(num, "") if isinstance(num, str) else None
            if not got_num or got_num[1] not in ("mobile", "unknown"):
                continue
            if not got_num[0].startswith("+91") and in_india(p["country"]):
                continue
            out.append({"ref": p["ref"], "phone": got_num[0], "kind": got_num[1], "provider": "exa"})
            break
    return out


# -- asking: the pool, or this machine's own key ------------------------------

class _Pool:
    def __init__(self, why: list, follow_on: bool = False):
        self.why, self.follow_on = why, follow_on

    def start(self, people: list):
        started = gateway.mobile_batch_start(people, self.why, follow_on=self.follow_on)
        if not started:
            return None
        taken = set(started.get("refs") or ())
        return started.get("run_id") or "", [p for p in people if p["ref"] in taken]

    def read(self, run_id: str, people: list, idem: str):
        return gateway.mobile_batch_read(run_id, people, idem, self.why, follow_on=self.follow_on)


class _Direct:
    def __init__(self, key: str, why: list):
        self.key, self.why = key, why

    def start(self, people: list):
        run_id = phones.agent_start(body(people), self.key, self.why)
        return (run_id, people) if run_id else None

    def read(self, run_id: str, people: list, idem: str):
        run = phones.agent_get(run_id, self.key, self.why)
        if run is None:
            return None
        if run.get("status") != "completed":
            return {"state": "pending", "results": []}
        got = ((run.get("output") or {}).get("structured") or {}).get("rows")
        return {"state": "done", "results": read(people, got)}


def find(leads, *, key: str = "", cap=None, on_progress=None, sleep=None, clock=None,
         follow_on: bool = False) -> dict:
    """Ask Exa for the mobile of every person in `leads` it can be asked about (up to `cap`), and
    write the numbers it finds onto those leads. {"asked", "found", "given", "failed", "why",
    "by"}, like mobiles.find. `key` is the developer's own Exa key (direct mode); on the credit
    pool it is "". `sleep` and `clock` are the test seams for the waits."""
    from .mobiles import LIMIT, apply
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    why: list = []
    out = {"asked": 0, "found": 0, "given": 0, "failed": 0, "why": why, "by": {}}
    todo = [lead for lead in leads or () if ready(lead)][:LIMIT]
    if cap is not None:
        todo = todo[:max(0, cap)]
    if not todo:
        return out
    asker = _Direct(key, why) if key else _Pool(why, follow_on)
    leads_by_ref = {"L%d" % i: lead for i, lead in enumerate(todo)}
    total = len(todo)
    if on_progress:
        on_progress(0, total)
    runs = []                                       # [run_id, people, idem]
    for i in range(0, total, BATCH):
        if not key and (gateway.exhausted() or gateway.limited("quota_numbers", "spend_cap")):
            out["failed"] += total - i
            break
        people = [person("L%d" % j, todo[j]) for j in range(i, min(i + BATCH, total))]
        started = asker.start(people)
        if started is None:
            out["failed"] += len(people)
            continue
        run_id, taken = started
        if taken:
            # One idempotency key per run, the same on every read of it: a number is charged once.
            runs.append([run_id, taken, "mx" + uuid.uuid4().hex[:28]])
    done = 0
    deadline = clock() + WAIT
    while runs:
        still = []
        for run in runs:
            run_id, people, idem = run
            res = asker.read(run_id, people, idem)
            if res is None:
                out["failed"] += len(people)
            elif res.get("state") == "pending":
                still.append(run)
                continue
            else:
                out["asked"] += len(people)
                for r in res.get("results") or []:
                    lead = leads_by_ref.get(str(r.get("ref") or ""))
                    if lead is None or not r.get("phone"):
                        continue
                    out["found"] += 1
                    src = str(r.get("provider") or "exa")
                    out["by"][src] = out["by"].get(src, 0) + 1
                    if apply(lead, r["phone"], r.get("kind") or "mobile", src):
                        out["given"] += 1
            done += len(people)
            if on_progress:
                on_progress(min(done, total), total)
        runs = still
        if runs:
            if clock() >= deadline:
                why.append("Exa had not finished after %d minutes; those people were asked of the other "
                           "sources instead." % int(WAIT // 60))
                out["failed"] += sum(len(r[1]) for r in runs)
                break
            sleep(POLL)
    out["why"] = list(dict.fromkeys(why))
    return out
