"""The free check of a mailing list, done on this computer (10-Dec-2026).

Bounces hurt an address's name with Gmail and Outlook, so a list is checked
before it is sent to. This is the BASIC check, free for everyone and with no
outside service:

* the address is written correctly;
* the same address is not in the list twice;
* the domain is not a throw-away one (mailinator and the like);
* shared role addresses (info@, sales@, …) are marked, not removed;
* the domain has a mail server at all (an MX lookup; a domain without MX but
  with an address record still counts, as mail servers allow that).

Whether one exact mailbox exists is the DEEP check, a paid option done through
Prism's server; it is not here.

The DNS lookups go through dnspython (already shipped in every build for
core/inbox.py) and are injected, so tests never touch the network.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable, Optional

OK = "ok"
BAD_FORMAT = "bad_format"
DUPLICATE = "duplicate"
THROWAWAY = "throwaway"
NO_MAIL_SERVER = "no_mail_server"
UNKNOWN = "unknown"            # the lookup itself failed (offline, time-out): not the address's fault

REMOVE = frozenset({BAD_FORMAT, DUPLICATE, THROWAWAY, NO_MAIL_SERVER})

WORDS = {
    OK: "looks fine",
    BAD_FORMAT: "not a valid address",
    DUPLICATE: "already in the list",
    THROWAWAY: "throw-away address",
    NO_MAIL_SERVER: "the domain takes no email",
    UNKNOWN: "could not check (offline?)",
}

# The commonest throw-away domains. Not exhaustive on purpose: a short list we
# can read beats a long one nobody checks.
THROWAWAY_DOMAINS = frozenset("""
mailinator.com guerrillamail.com guerrillamail.net guerrillamail.org sharklasers.com grr.la 10minutemail.com
10minutemail.net temp-mail.org tempmail.com tempmail.net tempmailo.com throwawaymail.com yopmail.com yopmail.net
getnada.com nada.email dispostable.com maildrop.cc mailnesia.com trashmail.com trashmail.net fakeinbox.com
mintemail.com mohmal.com emailondeck.com spamgourmet.com mailcatch.com tempr.email discard.email moakt.com
burnermail.io inboxkitten.com mytemp.email tempail.com fakemail.net emailfake.com getairmail.com
""".split())

ROLE_NAMES = frozenset("""
info sales support contact admin office hello enquiry enquiries inquiry help accounts billing hr careers jobs
marketing noreply no-reply webmaster postmaster team service services
""".split())

# Simple and strict enough for sending: one @, a dotted domain, no spaces.
_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")


def well_formed(address: str) -> bool:
    a = (address or "").strip()
    if not _ADDRESS.match(a) or ".." in a:
        return False
    local = a.split("@", 1)[0]
    return not (local.startswith(".") or local.endswith(".") or len(local) > 64)


def is_role(address: str) -> bool:
    return (address or "").split("@", 1)[0].lower() in ROLE_NAMES


PER_SERVER = 2.0            # seconds one name server gets before the next is asked
_answered_last = ""         # the name server that last answered: asked first next time


def resolve(name: str, kind: str, timeout: float = 4.0):
    """One DNS question. A dead first name server (a VPN's, a virtual adapter's) must neither use up the whole lookup (dnspython asks the
    servers in turn, each for `timeout`, until `lifetime`; with the two equal the second was never reached) nor slow every lookup after
    it, so the server that answered is asked first from then on (12-Dec-2026)."""
    global _answered_last
    import dns.resolver                              # noqa: PLC0415 — shipped in every build
    resolver = dns.resolver.Resolver()
    resolver.lifetime, resolver.timeout = timeout, min(PER_SERVER, timeout)
    servers = list(getattr(resolver, "nameservers", []))
    if _answered_last in servers:
        resolver.nameservers = [_answered_last] + [s for s in servers if s != _answered_last]
    answer = resolver.resolve(name, kind)
    _answered_last = getattr(answer, "nameserver", "") or _answered_last
    return answer


def mail_domain_status(domain: str, timeout: float = 4.0) -> str:
    """OK when the domain takes mail (MX, or an address record), NO_MAIL_SERVER when it plainly does not,
    UNKNOWN when DNS could not be asked."""
    try:
        import dns.resolver                          # noqa: PLC0415 — shipped in every build
        import dns.exception                         # noqa: PLC0415
    except Exception:
        return UNKNOWN
    try:
        answers = resolve(domain, "MX", timeout)
        hosts = [str(r.exchange).rstrip(".") for r in answers]
        # RFC 7505 "null MX": a single "." says the domain takes no mail.
        return NO_MAIL_SERVER if hosts in ([""], ["."]) else OK
    except dns.resolver.NXDOMAIN:
        return NO_MAIL_SERVER
    except dns.resolver.NoAnswer:
        pass
    except dns.exception.DNSException:
        return UNKNOWN
    try:
        resolve(domain, "A", timeout)
        return OK
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return NO_MAIL_SERVER
    except dns.exception.DNSException:
        return UNKNOWN


def check(addresses: Iterable[str], lookup: Optional[Callable[[str], str]] = None) -> list[dict]:
    """One row per address, in order: {"email", "status", "words", "role", "remove"}.

    `lookup(domain)` answers OK / NO_MAIL_SERVER / UNKNOWN; each domain is asked once.
    """
    lookup = lookup or mail_domain_status
    seen: set[str] = set()
    domains: dict[str, str] = {}
    rows = []
    for raw in addresses:
        email = (raw or "").strip()
        key = email.lower()
        if not well_formed(email):
            status = BAD_FORMAT
        elif key in seen:
            status = DUPLICATE
        else:
            domain = key.split("@", 1)[1]
            if domain in THROWAWAY_DOMAINS:
                status = THROWAWAY
            else:
                if domain not in domains:
                    domains[domain] = lookup(domain)
                status = domains[domain]
        seen.add(key)
        rows.append({"email": email, "status": status, "words": WORDS[status], "role": is_role(email),
                     "remove": status in REMOVE})
    return rows


def summary(rows: list[dict]) -> dict:
    """Counts per status, plus "roles"."""
    out = {s: 0 for s in WORDS}
    for r in rows:
        out[r["status"]] += 1
    out["roles"] = sum(1 for r in rows if r["role"])
    return out
