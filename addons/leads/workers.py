"""Off-thread workers for Leads & Outreach.

Per-addon workers, like addons/step/workers.py — the shared workers.py holds
only what more than one add-on needs. Each subclasses the shared
`workers._Worker` (which anchors a running QThread against GC, so a dialog can
close mid-run without a native crash), and imports the prospector engine lazily
inside run() so importing this module never drags the engine onto the UI thread.
"""
from __future__ import annotations

from PySide6.QtCore import Signal

from workers import _Worker


def _run_cfg(cfg):
    """The config an engine run should use. Pooled (the default): the provider
    keys are the credit-pool sentinel and any key a customer still has saved is
    dropped, so nothing below can reach a provider directly and every paid
    lookup goes through Prism's licence server (prospector/gateway.py). The
    developer switch PRISM_LEADS_DIRECT=1 leaves it untouched."""
    from prospector import gateway
    return gateway.effective_cfg(cfg)


def _seen_index(sessions_dir: str, include_earlier: bool, removed_dir: str = ""):
    """Everyone a search must skip, as a SeenIndex — or None when nobody is:
    whoever an earlier session already pulled (unless the user asked to
    include earlier people), and whoever the owner took off the list
    (removed.py), always — "new searches never bring them back" does not
    bend to that switch. Built inside run(): both are disk reads."""
    from prospector.identity import SeenIndex
    keys: set = set()
    if sessions_dir and not include_earlier:
        from addons.leads import sessions
        keys |= set(sessions.seen_keys(sessions_dir) or ())
    if removed_dir:
        from addons.leads import removed
        keys |= removed.keys(removed.list_removed(removed_dir))
    return SeenIndex(keys) if keys else None


def outside_filters(filtered, top: int = 3) -> tuple:
    """(total, "380 location, 32 job title") from a source run's
    stats["filtered"] — how many people the filters turned away, and the `top`
    reasons, most first, in the words of prospector.filters.REASONS. Shared by
    the no-one-left message here and the workbench's run summary."""
    from prospector.filters import REASONS
    counts = {k: int(v) for k, v in (filtered or {}).items()
              if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    top = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[:top]
    words = ", ".join(f"{n} {REASONS.get(k, str(k).replace('_', ' '))}" for k, n in top)
    return sum(counts.values()), words


def _nobody_left(skipped: int, filtered, source: str = "exa",
                 query_errors: int = 0, queries_used: int = 0) -> str:
    """Why a search ended with nobody, naming what the owner can change: the
    filters that turned people away, the Net-new switch, or the search width.
    The last line names the database that was asked, because "check your
    balance" is only actionable when it says whose.

    22-Sep-2026: that last line used to be the ONLY answer for a genuine
    zero-match search AND for a search where every call to the database
    itself failed (a bad or expired key, an empty balance, the service
    down) — prospector.source's own _exa_people distinguishes the two
    (`None` = the call failed, `[]` = it answered with nothing) and counts
    both in `stats`, but nothing downstream READ query_errors, so "check
    your balance" was a guess dressed as the only message, every time,
    whether the account was fine or not. Reported live three times the
    same evening on a sheet with well-known companies that should have
    been easy to find someone for — exactly the shape this was blind to."""
    total, words = outside_filters(filtered)
    # The switch by the name Search settings shows it under.
    switch = "“Only find people no earlier search found” in Search settings"
    already = (f" {skipped} more were already pulled in an earlier search — they "
               f"are on the People page already; turn off {switch} to fetch them "
               "again." if skipped else "")
    if total:
        were = "was" if total == 1 else "were"
        return (f"Nobody who came back matched your filters — {total} {were} outside "
                f"them ({words}). Loosen a filter or widen the search.{already}")
    if skipped:
        return (f"Everyone this search found ({skipped}) was already pulled in an "
                f"earlier search — they are on the People page already. Widen the "
                f"filters, or turn off {switch}.")
    from prospector import gateway
    if gateway.pooled():
        # No key of the customer's to blame: either the credits ran out (the
        # server said so, and gateway remembered) or the provider could not be
        # reached — and a search that failed was never charged.
        if gateway.exhausted():
            return ("You've run out of credits, so the search stopped. Ask "
                    "Alphakore to top up and search again.")
        if queries_used and query_errors >= queries_used:
            return (f"Every one of the {queries_used} searches failed to reach "
                    "the data provider — you haven't been charged. Try again in "
                    "a moment; if it keeps happening, contact Alphakore.")
        note = (f" ({query_errors} of {queries_used} searches failed — those "
                "were not charged)" if query_errors else "")
        return f"No people came back — widen the filters.{note}"
    db = "Apollo" if source == "apollo" else "Exa"
    if queries_used and query_errors >= queries_used:
        # Not a guess: every single call to the database failed outright —
        # this is what a bad/expired key or an empty balance looks like,
        # told apart from a real zero-match search.
        return (f"Every one of the {queries_used} searches to {db} failed — "
                f"this points at your {db} API key or balance, not the "
                f"filters. Check it under Keys & claims before trying again.")
    note = (f" ({query_errors} of {queries_used} searches to {db} failed — "
            f"worth checking your {db} key or balance too)"
            if query_errors else "")
    if source == "apollo":
        return f"No people came back from Apollo — widen the filters, or check your Apollo plan.{note}"
    return f"No people came back — widen the filters, or check your Exa balance.{note}"


def _plan_refusal(exc, apollo) -> str:
    """Apollo's 403 — a FREE plan (its search and match endpoints are not in
    one, and a master key does not help) or a key scoped to other endpoints —
    told apart from every other ApolloError by the message apollo itself writes
    for it. Matched on the halves around the endpoint it names, so the wording
    can be improved there without this going blind. "" = a different refusal."""
    text = str(exc)
    head, _sep, tail = apollo.SCOPED_KEY.partition("{path}")
    return text if head and text.startswith(head) and text.endswith(tail) else ""


def _filter_new(leads: list, skip):
    """(kept, skipped, duplicates): drop repeats within the run (first wins),
    then anyone `skip` already knows. Local on purpose — the workers only need
    prospector.identity, not an engine helper."""
    from prospector.identity import dedupe
    kept, dropped = dedupe(leads)
    if skip is None:
        return kept, 0, len(dropped)
    fresh = [lead for lead in kept if lead not in skip]
    return fresh, len(kept) - len(fresh), len(dropped)


# At most this many people from any one company in a run — source()'s own
# default, passed by name where a search over named companies relies on it.
_PER_COMPANY = 3


def _add_stats(into: dict, part: dict) -> None:
    """One group's search stats added into the run's: counts summed, the
    per-reason counts summed reason by reason, anything else kept from the
    first group that had it."""
    for key, value in (part or {}).items():
        if isinstance(value, bool):
            into.setdefault(key, value)
        elif isinstance(value, (int, float)):
            into[key] = into.get(key, 0) + value
        elif isinstance(value, dict):
            bucket = into.setdefault(key, {})
            for k, v in value.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    bucket[k] = bucket.get(k, 0) + v
        else:
            into.setdefault(key, value)


class ProspectorWorker(_Worker):
    """Qualify a sheet of leads and draft an email for each, off the UI thread.

    Groq is called once per lead to qualify and once per reachable lead to
    draft — minutes for a real list — so like the other engine workers this
    cannot run inline. `progress` carries a line per lead so the window has a
    live count instead of a frozen dialog. `limit=0` reads the sheet and ranks
    it and stops there: no Groq, no drafts — the cheap "load the sheet" half of
    the two Prepare buttons.

    A sheet is NEVER cut against earlier sessions. The owner picked this file,
    row by row; the commonest sheet there is now is one Prism itself exported
    from the run before, and a seen-index would hand that back empty. "Net new
    only" is about a SEARCH not re-finding people, and says so on the rail.
    """
    progress = Signal(str)
    done = Signal(object, list)      # RunResult, list[reach.Draft]
    failed = Signal(str)

    def __init__(self, path: str, offer: str, cfg: dict, *, sheet: str = None,
                 limit: int = 25, verify_limit: int = 25, focus: str = "",
                 sender: str = "", claims: list = None,
                 exclude_domains: list = None):
        super().__init__()
        self.path, self.offer, self.cfg = path, offer, _run_cfg(cfg)
        self.sheet, self.limit, self.focus = sheet, limit, focus
        self.verify_limit = verify_limit
        self.sender, self.claims = sender, claims or []
        self.exclude_domains = exclude_domains or []

    def run(self):
        try:
            from prospector import engine, reach, signals, verify
            provider = signals.make_provider(self.cfg, self.focus,
                                             exclude_domains=self.exclude_domains)
            res = engine.run(
                self.path, self.offer, self.cfg, sheet_name=self.sheet,
                limit=self.limit, focus=self.focus, provider=provider,
                skip=None, stats={},
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Qualifying {i} of {n}: {l.display()}"))
            if not res.dossiers:
                # limit=0 — the sheet is on screen, nothing was spent on it.
                self.done.emit(res, [])
                return
            vkeys = verify.collect_keys(self.cfg)
            if vkeys and self.verify_limit:
                self.progress.emit("Verifying the hot/warm emails…")
                verify.verify_reachable(
                    res.dossiers, vkeys, limit=self.verify_limit, cfg=self.cfg,
                    on_progress=lambda i, n, l: self.progress.emit(
                        f"Verifying {i} of {n}: {l.display()}"))
            drafts = reach.draft_batch(
                res.dossiers, self.offer, self.cfg, sender=self.sender,
                claims=self.claims,
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Writing {i} of {n}: {l.display()}"))
            self.done.emit(res, drafts)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsSendWorker(_Worker):
    """Send the prepared outreach — one personalised message per lead — off the
    UI thread. SMTP blocks per message and a hot-list can be dozens of sends;
    `stop()` lets a person pull out part-way, and the reach layer refuses
    outright if no sending account is configured."""
    progress = Signal(int, int, object)     # i, total, reach.Draft
    done = Signal(list, list)               # sent emails, [(email, error), …]
    failed = Signal(str)

    def __init__(self, drafts: list, cfg: dict, followup: bool = False):
        super().__init__()
        self.drafts, self.cfg, self.followup = drafts, cfg, followup
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            from prospector import reach
            sent, failed = reach.send(
                self.drafts, self.cfg,
                on_progress=lambda i, n, d: self.progress.emit(i, n, d),
                should_stop=lambda: self._stop, followup=self.followup)
            self.done.emit(sent, failed)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsExportWorker(_Worker):
    """Write the two deliverable spreadsheets off the UI thread — the leads
    sheet does a live MX lookup per unique domain, which blocks, so it can no
    more run inline than a blast can."""
    progress = Signal(str)
    done = Signal(list)                     # [leads_path, hotlist_path]
    failed = Signal(str)

    def __init__(self, all_leads: list, dossiers: list, out_dir: str,
                 leads_name: str = "Prism leads.xlsx", hot_name: str | None = "Prism hot list.xlsx"):
        """`hot_name` None writes the leads sheet alone (the people a lookup just ran on -- workbench
        _save_after_lookup)."""
        super().__init__()
        self.all_leads, self.dossiers, self.out_dir = all_leads, dossiers, out_dir
        self.leads_name, self.hot_name = leads_name, hot_name

    def run(self):
        try:
            import os
            from prospector import exports
            self.progress.emit("Verifying e-mails and writing the leads sheet…")
            leads_path = exports.leads_xlsx(
                self.all_leads, os.path.join(self.out_dir, self.leads_name))
            if self.hot_name is None:
                self.done.emit([leads_path])
                return
            self.progress.emit("Writing the hot list…")
            hot_path = exports.hotlist_xlsx(
                self.dossiers, os.path.join(self.out_dir, self.hot_name))
            self.done.emit([leads_path, hot_path])
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class CreditsWorker(_Worker):
    """Read the credit pool — the balance, the price list and which lookups
    Prism's licence server can make right now — off the UI thread, so the
    balance pill never holds the screen up on a slow connection. A failure is a
    quiet `failed`: the pill says it could not be read, and no run is blocked
    by it (a run asks the server itself and is told there)."""
    done = Signal(dict)
    failed = Signal(str)

    def run(self):
        try:
            from prospector import gateway
            self.done.emit(gateway.status())
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(getattr(e, "message", "") or str(e))


class CreditsCallWorker(_Worker):
    """One call to the customer's own credit account — the usage read, the plans
    on offer, or a request for one (prospector.gateway.credit_usage /
    credit_offers / request_offer) — off the UI thread. `done` carries which
    call it was, so a screen can hand several to one slot; `failed` carries the
    server's own customer-facing sentence, or a plain one when it was not
    reached."""
    done = Signal(str, dict)
    failed = Signal(str, str)

    WHAT = ("usage", "offers", "request")

    def __init__(self, what: str, **params):
        super().__init__()
        if what not in self.WHAT:
            raise ValueError(what)
        self.what, self.params = what, params

    def run(self):
        try:
            from prospector import gateway
            call = {"usage": gateway.credit_usage, "offers": gateway.credit_offers,
                    "request": gateway.request_offer}[self.what]
            self.done.emit(self.what, call(**self.params))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(self.what, getattr(e, "message", "") or str(e))


class LeadsVerifyWorker(_Worker):
    """Re-verify the SELECTED leads' e-mails with the free-first verifier
    waterfall (verifiers only — never a paid finder), off the UI thread. Each
    live SMTP probe blocks, so a checked batch cannot run inline. Mutates
    lead.extra['email_check'] in place; the dialog re-renders when done."""
    progress = Signal(int, int, object)     # i, total, lead
    done = Signal()
    failed = Signal(str)

    def __init__(self, dossiers: list, cfg: dict):
        super().__init__()
        self.dossiers, self.cfg = dossiers, _run_cfg(cfg)

    def run(self):
        try:
            from prospector import verify
            keys = verify.collect_keys(self.cfg)
            from prospector import gateway
            targets = [d for d in self.dossiers if (d.lead.email or "").strip()]
            for i, d in enumerate(targets, 1):
                if gateway.exhausted():
                    break               # the credit pool ran dry: keep what was checked
                self.progress.emit(i, len(targets), d.lead)
                status = verify.verify_email(d.lead.email, keys)
                if status:
                    d.lead.extra = d.lead.extra or {}
                    d.lead.extra["email_check"] = status
            self.done.emit()
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsEmailWorker(_Worker):
    """Find the SELECTED leads' e-mail addresses, off the UI thread — the
    cockpit's "Find e-mails".

    A Find-people run deliberately brings back no addresses (finding people is
    free; finding their addresses costs a lookup and a credit each), so this is
    where that money is spent, on the people the owner ticked — or on the rows
    of a sheet they exported and brought back.

    First, ONE Exa lookup per company (verify.find_domains, not per lead) —
    the finders that follow ask by domain, not just a company's bare name,
    which finds far less (27-Sep-2026: this step existed but was never
    called). Then, `verify.find_and_verify` per lead: an address they came
    with (a sheet's, Apollo's) is checked with the free verifiers; anyone
    without one, or whose address the check could not confirm, is looked up
    by the FINDERS — Hunter (our main finder), then Apollo, each only where
    its key is set, each charging only when it knows the person — and what
    they find is checked too. Nothing is ever guessed (the owner, 24-Sep-2026:
    "hunter + apollo only to find mails"): someone neither finder knows keeps
    no address. A finder that turns the ACCOUNT away (a Free plan, a spent
    quota, a wrong key) is asked once, and `refused` says why before `done`.
    Not capped by the rail's Verify setting. That number is a budget for a
    RUN, which verifies whatever its top slice happens to be — this action is
    the owner naming people, row by row, and the workbench asks before a batch
    past ten."""
    progress = Signal(int, int, object)     # i, total, lead
    done = Signal(int, int)                 # addresses found, of them verified
    failed = Signal(str)
    refused = Signal(object)                # {finder: why} — verify.FinderRefused

    def __init__(self, leads: list, cfg: dict):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)

    def run(self):
        try:
            from prospector import verify
            keys = verify.collect_keys(self.cfg)
            # Apollo's people/match is not in a free Apollo plan either, and the
            # workbench has already learnt that from a refused run — so don't
            # spend a lead's turn on a finder that answers 403.
            if self.cfg.get("apollo_api_blocked"):
                keys.pop("apollo_api_key", None)
            blank = [l for l in self.leads if not (l.email or "").strip()]
            # One Exa lookup per company (not per lead) before any finder is
            # asked, so Hunter/Apollo get a real domain instead of just a
            # company's bare name — silently skipped with no Exa key, same as
            # before this existed (27-Sep-2026: this was the missing step).
            self.progress.emit(0, len(self.leads), None)
            verify.find_domains(self.leads, self.cfg)
            # One Hunter Domain Search per company domain (not per lead) before
            # the per-person finder — the same credit, a cheaper way to buy it
            # when several leads share a company (02-Oct-2026).
            missed = verify.find_emails_by_domain(self.leads, keys)
            refused: dict = {}
            verify.find_and_verify_all(self.leads, keys, missed, refused,
                                       on_each=lambda i, lead: self.progress.emit(i, len(self.leads), lead))
            # "Found" is people who had NO address and have one now — the thing
            # this action was pressed for. Confirming one they already had is
            # counted as a verification, not as a find.
            found = sum(1 for l in blank if (l.email or "").strip())
            ok = sum(1 for l in self.leads
                     if (l.extra or {}).get("email_check") == "valid")
            if refused:
                self.refused.emit(dict(refused))
            self.done.emit(found, ok)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsPhoneWorker(_Worker):
    """Find the phone number each SELECTED lead's company publishes, off the UI
    thread — the cockpit's "Find phones" and the person panel's "Find their
    phone". One lookup per company, 15 to a call, only for leads with no phone
    yet (prospector/phones.py); the credits are charged per number found.

    Nothing here checks the number is live or whose it is: it is the number the
    company itself prints, with the page it came from. `done` carries the counts
    the workbench says out loud — {"asked", "found", "given", "failed"}."""
    progress = Signal(int, int)             # companies looked up so far, of how many
    done = Signal(object)                   # phones.find's counts
    failed = Signal(str)

    def __init__(self, leads: list, cfg: dict):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)

    def run(self):
        try:
            from prospector import phones
            self.done.emit(phones.find(self.leads, self.cfg,
                                       on_progress=lambda i, n: self.progress.emit(i, n)))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsRevealWorker(_Worker):
    """Reveal the preview rows the owner ticked (the Apollo way, 25-Nov-2026): Apollo's full name, e-mail and
    company website for each, written into the same rows. Through whichever way in this machine has — the credit
    pool (the licence server asks Apollo), the owner's Monid wallet, or an Apollo key of their own. `done` carries
    apollo.reveal_leads' counts."""
    progress = Signal(int, int)             # people asked so far, of how many
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, leads: list, cfg: dict):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)

    def run(self):
        try:
            from prospector import apollo, gateway, hunter, monid_run
            total = len(self.leads)
            done = hunter.reveal(self.leads, on_progress=lambda i, n: self.progress.emit(i, total))
            rest = [l for l in self.leads if apollo.is_preview(l) and not hunter.is_hunter(l)
                    and (l.extra or {}).get("apollo_id")]
            if not rest:
                self.done.emit(done)
                return
            key = apollo.api_key(self.cfg)
            transport = None
            if not key and gateway.pooled():
                if not gateway.ready("apollo"):
                    self.failed.emit("Revealing people isn't switched on for your account yet. Nothing was "
                                     "charged — contact Alphakore and we'll turn it on.")
                    return
                transport = apollo.pool_transport()
            elif not key and monid_run.available(self.cfg):
                transport = apollo.monid_transport(monid_run.api_key(self.cfg))
            at_once = 3 if not key and gateway.pooled() else 1
            got = apollo.reveal_leads(rest, key, transport=transport, at_once=at_once,
                                      on_progress=lambda i, n: self.progress.emit(done["asked"] + i, total))
            self.done.emit({k: (done.get(k, 0) + got.get(k, 0)) for k in set(done) | set(got)})
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsMobileWorker(_Worker):
    """Find each SELECTED person's own mobile number (Apollo, through the licence
    server), off the UI thread. Apollo answers in minutes, so this holds a thread
    that long: every lookup is started first and then all are read together
    (prospector/mobiles.py). Credits are charged per number found, once.

    `done` carries mobiles.find's counts — {"asked", "found", "given", "failed",
    "pending", "why"}."""
    progress = Signal(int, int)             # lookups finished so far, of how many
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, leads: list, cfg: dict, follow_on: bool = False):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)
        self.follow_on = follow_on              # Find phones' free follow-on after an office line

    def run(self):
        try:
            from prospector import mobiles
            self.done.emit(mobiles.find(self.leads, self.cfg, follow_on=self.follow_on,
                                        on_progress=lambda i, n: self.progress.emit(i, n)))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsMovedWorker(_Worker):
    """Check who's moved: where each SELECTED person works now (prospector/moved.py), off the UI
    thread. `done` carries moved.check's counts — {"asked", "moved", "still", "unknown",
    "failed", "why"}."""
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, leads: list, cfg: dict):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)

    def run(self):
        try:
            from prospector import moved
            self.done.emit(moved.check(self.leads, self.cfg,
                                       on_progress=lambda i, n: self.progress.emit(i, n)))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsListCheckWorker(_Worker):
    """Check a list (prospector/list_check.py): who has moved, and each person's mobile looked up
    blind and compared with the list's own number, off the UI thread. `done` carries
    list_check.check's {"rows", "counts", "why"}."""
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, leads: list, cfg: dict, known: list | None = None):
        super().__init__()
        self.leads, self.cfg = list(leads or []), _run_cfg(cfg)
        self.known = list(known or [])           # people Prism already holds: their answers are reused

    def run(self):
        try:
            from prospector import list_check
            self.done.emit(list_check.check(self.leads, self.cfg, known=self.known,
                                            on_progress=lambda i, n: self.progress.emit(i, n)))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsQualifyWorker(_Worker):
    """Qualify and draft the leads the user ticked, off the UI thread — the
    cockpit's "Qualify & draft". A leads-sheet-only run, or everyone past a full
    run's Qualify count, leaves people sourced but never qualified; this spends
    the same expensive pass a run spends on its top slice (why-now signal, Groq
    dossier, the free verifier on hot/warm, the draft) on exactly those people,
    so nobody has to re-import a sheet to reach them. They already belong to the
    session on screen, so none is skipped as "already pulled"."""
    progress = Signal(str)
    done = Signal(object, list)             # RunResult for those leads, drafts
    failed = Signal(str)

    def __init__(self, leads: list, offer: str, cfg: dict, *, roles: list = None,
                 verify_limit: int = 25, focus: str = "", sender: str = "",
                 claims: list = None, exclude_domains: list = None):
        super().__init__()
        self.leads, self.offer, self.cfg = list(leads or []), offer, _run_cfg(cfg)
        self.roles, self.verify_limit, self.focus = roles or [], verify_limit, focus
        self.sender, self.claims = sender, claims or []
        self.exclude_domains = exclude_domains or []

    def run(self):
        try:
            from prospector import engine, reach, signals, verify
            provider = signals.make_provider(self.cfg, self.focus,
                                             exclude_domains=self.exclude_domains)
            res = engine.run_leads(
                self.leads, self.offer, self.cfg, limit=len(self.leads),
                focus=self.focus, provider=provider, roles=self.roles,
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Qualifying {i} of {n}: {l.display()}"))
            vkeys = verify.collect_keys(self.cfg)
            if vkeys and self.verify_limit:
                self.progress.emit("Verifying the hot/warm emails…")
                verify.verify_reachable(
                    res.dossiers, vkeys, limit=self.verify_limit, cfg=self.cfg,
                    on_progress=lambda i, n, l: self.progress.emit(
                        f"Verifying {i} of {n}: {l.display()}"))
            drafts = reach.draft_batch(
                res.dossiers, self.offer, self.cfg, sender=self.sender,
                claims=self.claims,
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Writing {i} of {n}: {l.display()}"))
            self.done.emit(res, drafts)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsSessionLoadWorker(_Worker):
    """Read a saved Leads session off the UI thread — the latest one when the
    screen first opens, or the one picked on the Sessions tab. A 2,000-lead run
    is megabytes of JSON; parsing it inline would freeze the window. Emits the
    loaded session dict (see addons/leads/sessions.load), or None when there is
    no session yet."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, folder: str, session_id: str = ""):
        super().__init__()
        self.folder, self.session_id = folder, session_id

    def run(self):
        try:
            from addons.leads import sessions
            sid = self.session_id
            if not sid:
                head = sessions.latest(self.folder)
                if head is None:
                    self.done.emit(None)
                    return
                sid = head["id"]
            self.done.emit(sessions.load(self.folder, sid))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsPoolWorker(_Worker):
    """Everyone Prism holds, read off the UI thread: the saved contacts and
    every past run — what the People page filters instantly (addons/leads/
    pool.build joins them). Emits (contacts, runs), each run a (session_id,
    created_at, all_leads, dossiers, drafts, params) tuple — params being what
    the run was asked, which the pool reads to know what its search was
    steered by. A run that cannot be read is left out, not the whole page: one
    damaged file must not hide everyone else. With `accounts_dir`, the saved
    accounts (accounts.py) come first, by accounts_read — the Stage, Lists and
    Custom fields filters read a person's account from them. With
    `removed_dir`, the people taken off the list (removed.py) come before
    `done` too, by removed_read — the pool leaves them out."""
    done = Signal(object, object)
    accounts_read = Signal(object)
    removed_read = Signal(object)
    failed = Signal(str)

    def __init__(self, contacts_dir: str, sessions_dir: str, accounts_dir: str = "",
                 removed_dir: str = ""):
        super().__init__()
        self.contacts_dir, self.sessions_dir = contacts_dir, sessions_dir
        self.accounts_dir, self.removed_dir = accounts_dir, removed_dir

    def run(self):
        try:
            from addons.leads import accounts, contacts, removed, sessions
            if self.accounts_dir:
                self.accounts_read.emit(accounts.list_accounts(self.accounts_dir))
            if self.removed_dir:
                self.removed_read.emit(removed.list_removed(self.removed_dir))
            saved = contacts.list_contacts(self.contacts_dir) if self.contacts_dir else []
            runs = []
            for head in sessions.list_sessions(self.sessions_dir) if self.sessions_dir else ():
                try:
                    got = sessions.load(self.sessions_dir, head["id"])
                except sessions.SessionStoreError:
                    continue
                runs.append((head["id"], got["header"].get("created_at", ""),
                             got["all_leads"], got["dossiers"], got["drafts"],
                             got["params"]))
            self.done.emit(saved, runs)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class LeadsAccountEnrichWorker(_Worker):
    """An accounts import's "Intelligent enrichment", off the UI thread: one
    Exa company lookup (prospector.source._exa_company — its website,
    headcount, revenue, HQ and a line about it) for each company that needs
    it. `mode` "websites" asks only for the companies with a name and no
    website (Apollo's "infer a website for rows with only account names");
    "all" asks for every company. Only what is MISSING is filled: the sheet's
    own values stand. A company Exa cannot confidently match is left as it
    was — a wrong website is worse than none. Emits progress(i, n, name)
    and done(companies, filled)."""
    progress = Signal(int, int, str)
    done = Signal(object, int)
    failed = Signal(str)

    def __init__(self, companies, cfg, mode: str = "websites"):
        super().__init__()
        self.companies = [dict(c) for c in companies or ()]
        self.cfg = _run_cfg(dict(cfg or {}))
        self.mode = mode if mode in ("websites", "all") else "websites"

    @staticmethod
    def wants(company: dict, mode: str) -> bool:
        """Whether this company is one `mode` looks up."""
        site = (company.get("website") or company.get("domain") or "").strip()
        if mode == "websites":
            return bool((company.get("name") or "").strip()) and not site
        return bool((company.get("name") or "").strip() or site)

    def run(self):
        try:
            from prospector import signals
            from prospector.source import _exa_company
            key = signals.exa_key(self.cfg)
            if not key:
                self.failed.emit("Looking companies up needs an Exa API key — add it "
                                 "under Search settings › Keys & claims.")
                return
            targets = [i for i, c in enumerate(self.companies) if self.wants(c, self.mode)]
            filled = 0
            for n, i in enumerate(targets, 1):
                company = self.companies[i]
                ask = company.get("name") or company.get("website") or company.get("domain")
                self.progress.emit(n, len(targets), str(ask or ""))
                facts = _exa_company(str(ask or ""), key)
                if not facts:
                    continue
                changed = False
                for field, value in (("domain", facts.get("domain")),
                                     ("website", facts.get("domain")),
                                     ("headcount", facts.get("headcount")),
                                     ("revenue", facts.get("revenue")),
                                     ("location", facts.get("hq")),
                                     ("description", (facts.get("description") or "")[:600])):
                    if value and not str(company.get(field) or "").strip():
                        company[field] = str(value)
                        changed = True
                filled += changed
            self.done.emit(self.companies, filled)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


# Exa searches added to an Apollo run that came up short (each up to 50 people, about $0.047 to Alphakore).
_EXA_TOP_UP = 8


class SourceWorker(_Worker):
    """The full from-scratch pipeline off the UI thread: find people who match
    the lead FILTERS (every person checked against the filters before they take
    a slot), then qualify and draft — the hot and warm have their real
    addresses FOUND on the way (verify.verify_reachable: Hunter, our main
    finder, then Apollo).
    No address is ever guessed (24-Sep-2026).
    Emits the SAME (RunResult, drafts) as ProspectorWorker, so the dialog
    treats the sheet path and the search path identically.

    Two databases answer the same filters. `source="exa"` pages a web people
    search, free per person; `source="apollo"` asks Apollo's own index, free to
    search and about a credit for each person it reveals — so that path spends
    nothing on anyone the filters or an earlier session would drop, and the run
    carries its credit count back as `res.apollo_stats`.

    `emails="later"` finds the PEOPLE and stops: no domain lookups, no verifier,
    no finder — so a run costs only its searches, and the owner spends on
    addresses afterwards, for the rows they tick (or a sheet they export and
    bring back). `emails="now"` is the whole pipeline, as before.

    `spec` is the filter panel's SearchSpec dict. The industries / roles /
    location arguments are derived from it by the caller; with a spec they
    only matter to an engine that predates filters."""
    progress = Signal(str)
    done = Signal(object, list)             # RunResult, list[reach.Draft]
    failed = Signal(str)
    # The search worked and found nobody NEW: everyone was outside the filters or already pulled. A notice, not an
    # error (5-Dec-2026: it opened as "Something went wrong"); a search that could not run still goes to `failed`.
    nothingNew = Signal(str)
    # Apollo refused the run on its PLAN or the key's scope (its own 403).
    # Separate from `failed` because the owner must not be able to spend
    # another run finding the same wall: the workbench switches back to Exa
    # and puts Apollo's reason on the switch it disables.
    blocked = Signal(str)
    # A search over `companies`: how many of them have been asked so far,
    # after each group — the workbench counts an import's companies as
    # searched only once they really were.
    companiesAsked = Signal(int)
    # The people found so far, while the other searches are still running.
    partial = Signal(object)

    def __init__(self, industries: list, roles: list, offer: str, cfg: dict, *,
                 location: str = "India", target: int = 300, limit: int = 25,
                 verify_limit: int = 25, focus: str = "", sender: str = "",
                 claims: list = None, exclude_domains: list = None,
                 leads_only: bool = False, sessions_dir: str = "",
                 include_earlier: bool = False, spec: dict | None = None,
                 source: str = "exa", emails: str = "now", removed_dir: str = "",
                 companies: list | None = None):
        super().__init__()
        self.spec = spec
        # An Account CSV import searched whole (24-Sep-2026): every company
        # of it, more than the spec's Current company facet can hold. Asked
        # in groups of that size, one after another, in this one run.
        self.companies = [c for c in (companies or ()) if isinstance(c, str) and c.strip()]
        self.source = "apollo" if source == "apollo" else "exa"
        self.emails = "later" if emails == "later" else "now"
        self.industries, self.roles = industries, roles
        self.offer, self.cfg = offer, _run_cfg(cfg)
        self.location, self.target, self.limit = location, target, limit
        self.verify_limit = verify_limit
        self.focus, self.sender = focus, sender
        self.claims = claims or []
        self.exclude_domains = exclude_domains or []
        self.leads_only = leads_only
        self.sessions_dir, self.include_earlier = sessions_dir, include_earlier
        self.removed_dir = removed_dir      # the people taken off the list

    def _apollo_progress(self, stage, done, total, found):
        """Apollo's two phases, said in what each costs: paging its index is
        free, so that line counts pages and people; revealing is billed, so
        that line counts credits against the target."""
        if stage == "reveal":
            self.progress.emit(f"Revealing {done} of {total or self.target}…")
        else:
            from prospector import gateway
            self.progress.emit(f"Searching… page {done}" if gateway.pooled() else      # a customer is told no tool
                               f"Searching Apollo — page {done} · {found} found")

    def _asked(self, part, asked: int) -> int:
        """After one group of an import's companies: how many are asked now,
        said to the workbench (companiesAsked)."""
        if not self.companies or part is None:
            return asked
        asked += len(part.companies.include)
        self.companiesAsked.emit(asked)
        return asked

    def _publish(self, side: dict) -> None:
        """Show what has been found so far; called from whichever search has just brought something."""
        from prospector import merge
        with side["lock"]:
            got, hunting = side["got"], side["jobs"].get("hunter")
            rows = merge.compose(got.get("hunter", []), got.get("exa", []) + got.get("free", []),
                                 got.get("apollo", []), self.target,
                                 waiting=hunting is not None and not hunting.done())
            if rows:
                self.partial.emit(rows)
                self.progress.emit(f"Searching… {len(rows)} found so far")

    def _start_side_searches(self, spec, roles: list, exa_key: str, skip) -> dict:
        """Hunter (free, the main source), Exa (full names, a few paid searches) and the two free searches, asked
        while Apollo is (the owner, 28-Dec-2026). Each one that fails simply adds nobody."""
        import threading
        from concurrent.futures import ThreadPoolExecutor, as_completed

        from prospector import gateway, hunter, merge, source as people_search
        pool = ThreadPoolExecutor(max_workers=3)
        side: dict = {"pool": pool, "jobs": {}, "got": {}, "lock": threading.Lock()}
        got = side["got"]

        def page(rows):
            got["hunter"] = rows
            self._publish(side)

        def free(queries):
            found: list = []
            with ThreadPoolExecutor(max_workers=len(queries)) as each:
                for done in as_completed([each.submit(gateway.free_people, **q) for q in queries]):
                    found += [l for l in merge.free_leads(done.result(), spec) if skip is None or l not in skip]
                    got["free"] = list(found)
                    self._publish(side)
            return found

        jobs = side["jobs"]
        if gateway.ready("hunter") and hunter.countries(spec):
            jobs["hunter"] = pool.submit(hunter.search, spec, self.target, skip, on_page=page)
        if exa_key and gateway.ready("people"):
            jobs["exa"] = pool.submit(
                people_search.source, self.industries, roles, exa_key, location=self.location, target=self.target,
                skip=skip, max_queries=_EXA_TOP_UP, max_extra_queries=0, spec=spec)
        queries = merge.free_queries(spec) if gateway.ready("people_free") else []
        if queries:
            jobs["free"] = pool.submit(free, queries)

        def landed(name, job):
            if job.exception() is None:
                got[name] = list(job.result() or [])
                self._publish(side)
        for name, job in jobs.items():
            job.add_done_callback(lambda done, name=name: landed(name, done))
        return side

    def _add_side(self, leads: list, side: dict) -> list:
        """Wait for the other searches, then make the one list."""
        from prospector import merge
        side["got"]["apollo"] = list(leads)
        self._publish(side)
        got: dict = {}
        for name, job in side["jobs"].items():
            try:
                got[name] = list(job.result() or [])
            except Exception:                           # noqa: BLE001 - one source never costs the run
                got[name] = list(side["got"].get(name, []))
        side["pool"].shutdown(wait=True)
        out = merge.compose(got.get("hunter", []), got.get("exa", []) + got.get("free", []), leads, self.target)
        self.progress.emit(f"{len(out)} people found.")
        return out

    def run(self):
        try:
            from prospector import engine, gateway, reach, signals, verify
            from prospector.filters import SearchSpec, company_chunks
            spec = SearchSpec.from_dict(self.spec) if isinstance(self.spec, dict) else None
            # The roles triage and qualification read: the job titles, or the
            # seniority x function the filters ask for when there are none.
            roles = (spec.role_terms() if spec is not None else None) or self.roles
            skip = _seen_index(self.sessions_dir, self.include_earlier, self.removed_dir)
            stats: dict = {}
            apollo_run = self.source == "apollo"
            exa_key = signals.exa_key(self.cfg)
            # One search, or — over an import's companies — one per group.
            parts = (company_chunks(spec, self.companies)
                     if spec is not None and self.companies else [spec])
            leads, asked = [], 0
            transport, lost = None, None
            if apollo_run:
                # Lazy, like every engine import here: the Exa path must not
                # pay for a module it never calls.
                from prospector import apollo, monid_run
                key = apollo.api_key(self.cfg)
                if not key and gateway.pooled():
                    # The credit pool: the licence server asks Apollo through Prism's own Monid
                    # account. A server that has not got it (or has no Monid key) is not asked at all.
                    if gateway.ready("apollo"):
                        transport = apollo.pool_transport()
                elif not key and monid_run.available(self.cfg):
                    # No Apollo key but a Monid one: the owner's wallet asks Apollo instead — the
                    # same free search, a reveal about $0.026.
                    transport = apollo.monid_transport(monid_run.api_key(self.cfg))
                if not key and transport is None:
                    # On the pool an Exa search is never started in Apollo's place: it costs credits the owner
                    # did not approve (the question before the run priced Apollo). PR #18 review, 25-Nov-2026.
                    if gateway.pooled():
                        self.failed.emit("Finding people isn't switched on for your account yet — "
                                         "contact Alphakore.")
                        return
                    else:
                        self.failed.emit("Searching Apollo needs an Apollo API key or a Monid key — "
                                         "add one under Keys & claims (or set MONID_API_KEY) and "
                                         "try again.")
                        return
            if apollo_run:
                self.progress.emit("Searching for people who match your filters…"
                                   if skip is None else
                                   "Searching — skipping anyone already found…")
                # An ApolloError (a bad key, a plan that cannot search, a rate
                # limit that outlasted its retries) is already written for the
                # owner; run()'s own handler emits it as the failure. The one
                # it does NOT emit as a failure is the plan/scope refusal:
                # that wall is there for every later run too, so it goes out
                # as `blocked` and the rail stops offering Apollo.
                # The reveals PAID for, across every company group: `room` counts the people kept, and a person
                # the filters drop was still paid for, so without this each group got a fresh ceiling and an
                # import of 200 companies could reveal 4x the "Reveal up to" the owner approved (PR #18 review).
                spent = 0
                side = (self._start_side_searches(spec, roles, exa_key, skip)
                        if gateway.pooled() and spec is not None and not self.companies else None)
                for part in parts:
                    room = self.target - len(leads)     # people still wanted
                    left = self.target - spent          # reveals still allowed
                    if room <= 0 or left <= 0:
                        break
                    got: dict = {}
                    live: dict = {}
                    if side is not None:            # pages show as they land
                        def rows_in(rows):
                            side["got"]["apollo"] = list(rows)
                            self._publish(side)
                        live["on_rows"] = rows_in
                    try:
                        leads += apollo.search_people(
                            part if part is not None else (self.spec or {}), key,
                            target=room, budget=left, skip=skip, stats=got,
                            on_progress=None if side is not None else self._apollo_progress,
                            transport=transport, reveal=False, **live)
                    except apollo.ApolloError as exc:
                        if transport is None and monid_run.available(self.cfg) and (
                                str(exc) == apollo.BAD_KEY or _plan_refusal(exc, apollo)):
                            # The owner's own Apollo key is refused (wrong, or a free plan) but a Monid
                            # wallet is attached: ask Apollo through it instead, once, and say so.
                            self.progress.emit("Your Apollo key was refused — asking Apollo through "
                                               "your Monid wallet instead…")
                            transport, key = apollo.monid_transport(monid_run.api_key(self.cfg)), ""
                            spent += int(got.get("revealed") or 0)
                            got = {}
                            try:
                                leads += apollo.search_people(
                                    part if part is not None else (self.spec or {}), key,
                                    target=room, budget=max(0, self.target - spent), skip=skip, stats=got,
                                    on_progress=self._apollo_progress, transport=transport, reveal=False)
                            except apollo.ApolloError as again:
                                lost = again
                                break
                        elif transport is not None:
                            lost = exc          # Monid's own words; Exa is tried below
                            break
                        else:
                            why = _plan_refusal(exc, apollo)
                            if not why:
                                raise
                            self.blocked.emit(why)
                            return
                    spent += int(got.get("revealed") or 0)
                    _add_stats(stats, got)
                    asked = self._asked(part, asked)
                if side is not None:
                    leads = self._add_side(leads, side)
                if transport is not None and not leads:
                    # On the pool the Exa backup is approved with the run: the question before it names
                    # its cost (workbench._exa_backup_cost; the owner, 25-Nov-2026).
                    asked_exa = side is not None and "exa" in side["jobs"]      # the question priced one Exa pass
                    if not exa_key or asked_exa or (gateway.pooled() and not gateway.ready("people")):
                        if lost is not None:
                            raise lost          # nothing to fall back on: say why
                    else:
                        self.progress.emit(
                            "Searching further…" if gateway.pooled() else
                            "Apollo came back empty — searching with Exa instead…" if lost is None else
                            "Apollo could not be searched — searching with Exa instead…")
                        apollo_run, asked, self.source = False, 0, "exa"
            if not apollo_run:
                # `as people_search`: self.source is the name of the database,
                # the module is the Exa people search itself.
                from prospector import source as people_search
                key = exa_key
                if not key:
                    self.failed.emit("Finding people needs an Exa API key — add it "
                                     "under Keys & claims and try again.")
                    return
                self.progress.emit("Finding people who match your filters…"
                                   if skip is None else
                                   "Finding new people — skipping anyone already pulled…")
                for part in parts:
                    got: dict = {}
                    if self.companies:
                        # One search a company, every one of them asked: the
                        # press was approved as exactly that, so the run's
                        # target does not cut a group short.
                        n = len(part.companies.include)
                        span = (f"companies {asked + 1}–{asked + n} of "
                                f"{len(self.companies)}")
                        leads += people_search.source(
                            self.industries, roles, key, location=self.location,
                            target=n * _PER_COMPANY, per_company=_PER_COMPANY,
                            skip=skip, stats=got, spec=part,
                            on_progress=lambda qi, total, _ind, found, span=span:
                                self.progress.emit(f"Searching {span} — {found} "
                                                   f"found ({qi}/{total} searches)"))
                    else:
                        # Only a spec'd run passes spec=, so an engine without
                        # filters still takes the call.
                        extra = {"spec": part} if part is not None else {}
                        leads += people_search.source(
                            self.industries, roles, key, location=self.location,
                            target=self.target, skip=skip, stats=got,
                            on_progress=lambda qi, n, ind, found: self.progress.emit(
                                f"Sourcing {ind} — {found} found ({qi}/{n} searches)"),
                            **extra)
                    _add_stats(stats, got)
                    asked = self._asked(part, asked)
            skipped, dups = stats.get("skipped_seen", 0), stats.get("duplicates", 0)
            filtered = dict(stats.get("filtered") or {})
            unverified = int(stats.get("company_unverified") or 0)
            if not leads:
                said = _nobody_left(skipped, filtered, self.source,
                                    query_errors=int(stats.get("query_errors") or 0),
                                    queries_used=int(stats.get("queries_used") or 0))
                (self.nothingNew if skipped or outside_filters(filtered)[0] else self.failed).emit(said)
                return
            if self.emails == "later":
                # Finding PEOPLE is cheap — the searches are all it costs.
                # Finding their ADDRESSES is not: a domain lookup per company,
                # then a verifier or finder credit a head. So this run stops
                # here, and "Find e-mails" spends that on the rows the owner
                # ticks. (Apollo hands over the addresses it already revealed;
                # they are kept, nothing is guessed on top.)
                self.progress.emit(f"Found {len(leads)} new people — e-mails left "
                                   f"for later.")
            else:
                # Apollo hands over the addresses it holds; nobody else's is
                # made up — the hot and warm have theirs found after
                # qualifying (verify_reachable), anyone else by Find e-mails.
                self.progress.emit(f"Found {len(leads)} new people.")
            # The in-run dedupe once more before spending Groq (free).
            leads, late_skipped, late_dups = _filter_new(leads, skip)
            skipped += late_skipped
            dups += late_dups
            if not leads:
                said = _nobody_left(skipped, filtered, self.source)
                (self.nothingNew if skipped or outside_filters(filtered)[0] else self.failed).emit(said)
                return
            if self.leads_only:
                # The cheap deliverable: a ranked leads sheet with NO Groq at all
                # (qualify + draft skipped) — so a rate-limited or exhausted Groq
                # key never blocks the list the user actually wants. With
                # emails="later" it is cheaper still: the searches, and nothing else.
                from prospector import triage
                ranked = triage.rank(leads, self.offer, roles)
                res = engine.RunResult(dossiers=[], total_in_sheet=len(ranked),
                                       signal_source="", all_leads=ranked)
                res.skipped_seen, res.duplicates = skipped, dups
                res.filtered_out, res.company_unverified = filtered, unverified
                if apollo_run:
                    res.apollo_stats = stats    # what the run cost, in credits
                self.done.emit(res, [])
                return
            provider = signals.make_provider(self.cfg, self.focus,
                                             exclude_domains=self.exclude_domains)
            res = engine.run_leads(
                leads, self.offer, self.cfg, limit=self.limit, focus=self.focus,
                provider=provider, roles=roles,
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Qualifying {i} of {n}: {l.display()}"))
            res.skipped_seen = skipped
            res.duplicates = dups + (getattr(res, "duplicates", 0) or 0)
            res.filtered_out, res.company_unverified = filtered, unverified
            if apollo_run:
                res.apollo_stats = stats        # what the run cost, in credits
            vkeys = verify.collect_keys(self.cfg)
            if vkeys and self.verify_limit:
                self.progress.emit("Verifying the hot/warm emails…")
                verify.verify_reachable(
                    res.dossiers, vkeys, limit=self.verify_limit, cfg=self.cfg,
                    on_progress=lambda i, n, l: self.progress.emit(
                        f"Verifying {i} of {n}: {l.display()}"))
            drafts = reach.draft_batch(
                res.dossiers, self.offer, self.cfg, sender=self.sender,
                claims=self.claims,
                on_progress=lambda i, n, l: self.progress.emit(
                    f"Writing {i} of {n}: {l.display()}"))
            self.done.emit(res, drafts)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class NameFillWorker(_Worker):
    """Full names for the half-named rows of a finished search, top of the list first, from the free search
    (the owner, 28-Dec-2026: "simultaneously find the names"). `named` carries (lead, name, LinkedIn link),
    both empty when nobody fitted. It stops by itself once the search stops answering (the day's free limit)."""
    named = Signal(object, str, str)
    AT_ONCE = 6
    GIVE_UP = 3             # unanswered in a row

    def __init__(self, leads: list):
        super().__init__()
        self.leads = list(leads or [])
        self._stopped = False
        self._unanswered = 0

    def stop(self) -> None:
        self._stopped = True

    def _one(self, lead) -> None:
        from prospector import fullnames
        if self._stopped:
            return
        try:
            got = fullnames.find(lead)
        except Exception:                               # noqa: BLE001 - a background nicety never raises
            got = fullnames.FAILED
        if got == fullnames.FAILED:
            self._unanswered += 1
            if self._unanswered >= self.GIVE_UP:
                self._stopped = True
            return
        self._unanswered = 0
        if not self._stopped:
            self.named.emit(lead, *(got or ("", "")))

    def run(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=self.AT_ONCE) as pool:
            list(pool.map(self._one, self.leads))       # taken up in list order


class BuyerOfferWorker(_Worker):
    """Read what the owner sells and name the kinds of buyer — "Find my buyers",
    step one. One model call, off the UI thread. `done` carries a buyers.Reading:
    the one-line summary, the buyer types, the kinds of competitor and the sources that fit."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, offer, cfg: dict):
        super().__init__()
        self.offer, self.cfg = offer, _run_cfg(cfg)

    def run(self):
        try:
            from prospector import buyers
            ask = buyers.make_ask(self.cfg)
            if ask is None:
                raise buyers.BuyersError(
                    "Reading what you sell needs the AI model. Add your Groq key under "
                    "Search settings, or ask Alphakore to switch on credits.")
            self.done.emit(buyers.read(self.offer, ask))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class BuyerHuntWorker(_Worker):
    """Run the searches for the chosen buyer types and sources, score what comes
    back and hand over the cards — "Find my buyers", the hunt. A search that fails
    is counted and said, never read as "no buyers"; the credits the run spent (on
    the pool) ride in `stats["credits"]`. `done` carries a buyers.HuntResult."""
    progress = Signal(int, int, str)        # search n of total, and what it is looking for
    waiting = Signal(str)                   # the model is rate-limited: what Prism is waiting for
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, offer, summary: str, types: list, channels, cfg: dict, preview: bool = False, memory=None,
                 extra_places: bool = True):
        super().__init__()
        # False when the price was quoted without the extra places: they are then not searched, whatever the server
        # says a moment later — a run never charges for what the person did not agree to.
        self.extra_places = bool(extra_places)
        self.offer, self.summary, self.types = offer, summary, list(types or [])
        self.channels, self.cfg, self.preview = tuple(channels or ()), _run_cfg(cfg), bool(preview)
        self.memory = list(memory or [])                 # what the owner already judged (buyers_learn)

    def run(self):
        try:
            from prospector import buyers, gateway
            from prospector import buyers_list
            # Freelancer.com alone needs no server lookup (free, keyless); anything else, or nothing picked, does.
            online = not (self.channels and set(self.channels) <= {buyers.PROJECTS})
            if gateway.pooled() and online:
                # Asked BEFORE the hunt: a server without the hunt lookup would still have charged for the model's
                # check of the planned searches, then failed every search (PR #18 review, 25-Nov-2026).
                try:
                    gateway.status()
                except gateway.GatewayError:
                    pass
            search = buyers.make_search(self.cfg, self.channels)
            if search is None:
                raise buyers.BuyersError(
                    "Finding buyers needs a free Treg token (paste it under Where to look) or an Exa key (Search "
                    "settings). Or ask Alphakore to switch on credits.")
            treg = buyers.treg_ready(self.cfg) and self.extra_places
            exa = buyers.exa_ready(self.cfg)
            if gateway.pooled() and online and not gateway.ready("hunt"):
                plan = buyers.plan_queries(self.offer, self.types, self.channels, preview=self.preview,
                                           treg=True, exa=True)
                # Nothing planned is nothing the extra places could search either: stop before any model call.
                if not treg or not plan or any(q.source == "exa" for q in plan):
                    if not treg or not plan:
                        raise buyers.BuyersError(
                            "Finding buyers isn't switched on for your account yet. Nothing was charged — "
                            "contact Alphakore and we'll turn it on.")
                    exa = False                     # tenders are asked of the extra web search instead
            lister = buyers_list.make_lister(self.cfg, self.offer)
            if not treg and isinstance(lister, buyers_list.TregLister):
                lister = None
            gateway.reset()
            res = buyers.hunt(
                self.offer, self.summary, self.types, self.channels, search,
                buyers.make_ask(self.cfg, cancelled=self.isInterruptionRequested,
                                on_wait=lambda secs, why: self.waiting.emit(f"{why} ({int(secs)}s)…")),
                preview=self.preview,
                on_progress=lambda i, n, q: self.progress.emit(i, n, q.channel),
                cancelled=self.isInterruptionRequested, monid=buyers.monid_ready(self.cfg), treg=treg, exa=exa,
                lister=lister, memory=self.memory)
            res.stats["credits"] = gateway.used()
            if gateway.exhausted() and gateway.exhausted() not in res.notes:
                res.notes.append(gateway.exhausted())
            self.done.emit(res)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e))


class BuyerReplyWorker(_Worker):
    """Write the reply to one buyer's post or project, for the owner to edit and send — Prism never posts.
    One model call, off the UI thread. `done` carries the text; `failed` a sentence for the owner."""
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, offer, summary: str, hit, cfg: dict):
        super().__init__()
        self.offer, self.summary, self.hit, self.cfg = offer, summary, hit, _run_cfg(cfg)

    def run(self):
        try:
            from prospector import buyers
            text = buyers.draft_reply(self.offer, self.summary, self.hit, buyers.make_ask(self.cfg))
            self.done.emit(text)
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e) or "Couldn't write the reply.")


class BuyerEmailWorker(_Worker):
    """Write the first e-mail to the organisation behind a card, then look for the address its own website
    publishes (prospector.contact_find: never guessed). `done` carries {"company", "domain", "email", "found_on",
    "subject", "body"}; `failed` a sentence for the owner. Prism never sends it: the owner does.

    With the owner's free Treg token it also asks who decides there (`titles`, from the card's kind of buyer) and that
    person's e-mail, given only when it checks as valid: "person" in what `done` carries."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, offer, summary: str, hit, cfg: dict, titles=()):
        super().__init__()
        self.offer, self.summary, self.hit, self.cfg = offer, summary, hit, _run_cfg(cfg)
        self.titles = tuple(titles or ())

    def run(self):
        try:
            from prospector import buyers, contact_find, treg_sources
            mail = buyers.draft_email(self.offer, self.summary, self.hit, buyers.make_ask(self.cfg))
            where = contact_find.find(mail["company"], self.cfg, website=buyers._own_site(self.hit)) \
                if mail["company"] else {"company": "", "domain": "", "email": "", "found_on": "", "phones": []}
            if self.hit.phone:                       # the listing's own number comes first
                where = {**where, "phones": [self.hit.phone] + [p for p in where.get("phones") or []
                                                                if p != self.hit.phone]}
            person = {}
            domain = where.get("domain") or buyers.host_of(buyers._own_site(self.hit))
            if domain and treg_sources.available(self.cfg):
                person = treg_sources.find_person(domain, self.titles, key=treg_sources.api_key(self.cfg))
            self.done.emit({**where, "company": mail["company"] or where["company"], "person": person,
                            "subject": mail["subject"], "body": mail["body"]})
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e) or "Couldn't write the e-mail.")
