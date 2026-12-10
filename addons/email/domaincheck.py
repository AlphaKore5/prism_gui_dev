"""Check my domain: SPF, DKIM, DMARC and MX for a sending address (10-Dec-2026).

In plain words, for the owner:

* SPF   — a line in the domain's settings naming the servers allowed to send its mail.
* DKIM  — a signature on every mail proving it came from the domain, unchanged.
* DMARC — a line telling Gmail/Outlook what to do with mail that fails the two above.
* MX    — where the domain's own mail is received.

Gmail and Yahoo require SPF, DKIM and DMARC from anyone who sends in bulk.
PTR (reverse DNS) belongs to whoever owns the sending server; our customers send
through Google, Microsoft, GoDaddy, Zoho…, who set it already, so it is not
checked here.

For anything missing, `check()` gives the exact line to add at the domain's
DNS provider, picked from where the domain's mail is hosted. DNS is asked
through dnspython (shipped in every build), injected for tests.
"""
from __future__ import annotations

from typing import Callable, Optional

GOOD, WARN, BAD, UNKNOWN = "good", "warn", "bad", "unknown"

# Mail host (from MX) -> (provider name, SPF include, DKIM selectors to try).
PROVIDERS = (
    (("google.com", "googlemail.com"), "Google Workspace", "_spf.google.com", ("google",)),
    (("outlook.com", "protection.outlook.com"), "Microsoft 365", "spf.protection.outlook.com",
     ("selector1", "selector2")),
    (("secureserver.net",), "GoDaddy", "secureserver.net", ("default",)),
    (("zoho.com", "zoho.in", "zoho.eu"), "Zoho Mail", "zoho.in", ("zmail", "zoho", "default")),
    (("hostinger.com", "hostinger.in"), "Hostinger", "_spf.mail.hostinger.com", ("hostingermail1", "default")),
    (("titan.email",), "Titan", "spf.titan.email", ("titan1", "default")),
    (("rediffmailpro.com",), "Rediffmail Pro", "rediffmailpro.com", ("default",)),
)
COMMON_SELECTORS = ("google", "selector1", "selector2", "default", "k1", "s1", "s2", "mail", "dkim", "zmail")

# Public mailboxes: the domain is not the customer's, and there is nothing for them to set.
FREE_MAIL = frozenset("gmail.com googlemail.com outlook.com hotmail.com live.com yahoo.com yahoo.co.in "
                      "rediffmail.com icloud.com aol.com zoho.com proton.me protonmail.com".split())


def _txt(name: str, timeout: float = 4.0) -> Optional[list[str]]:
    """TXT strings at `name`; [] when there are none; None when DNS could not be asked."""
    try:
        import dns.resolver                          # noqa: PLC0415
        import dns.exception                         # noqa: PLC0415
    except Exception:
        return None
    r = dns.resolver.Resolver()
    r.lifetime = r.timeout = timeout
    try:
        return [b"".join(rr.strings).decode("utf-8", "replace") for rr in r.resolve(name, "TXT")]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException:
        return None


def _mx(name: str, timeout: float = 4.0) -> Optional[list[str]]:
    try:
        import dns.resolver                          # noqa: PLC0415
        import dns.exception                         # noqa: PLC0415
    except Exception:
        return None
    r = dns.resolver.Resolver()
    r.lifetime = r.timeout = timeout
    try:
        return [str(x.exchange).rstrip(".").lower()
                for x in sorted(r.resolve(name, "MX"), key=lambda x: x.preference)]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException:
        return None


def provider_for(mx_hosts: list[str]) -> tuple[str, str, tuple]:
    for host in mx_hosts or ():
        for suffixes, name, include, selectors in PROVIDERS:
            if any(host == s or host.endswith("." + s) for s in suffixes):
                return name, include, selectors
    return "", "", ()


def check(address: str, txt: Callable = _txt, mx: Callable = _mx) -> dict:
    """{"domain", "provider", "free_mail", "items": [{"name", "state", "found", "words", "fix"}], "ok"}.

    `fix` is the record to add: {"type": "TXT", "host": ..., "value": ...}, or None.
    """
    domain = (address or "").strip().lower().rsplit("@", 1)[-1]
    if domain in FREE_MAIL:
        return {"domain": domain, "provider": "", "free_mail": True, "items": [], "ok": True}
    hosts = mx(domain)
    provider, include, selectors = provider_for(hosts or [])
    items = []

    if hosts is None:
        items.append({"name": "MX", "state": UNKNOWN, "found": "", "words": "Could not ask the internet (offline?).",
                      "fix": None})
    elif not hosts:
        items.append({"name": "MX", "state": BAD, "found": "",
                      "words": "This domain receives no email, so replies to you cannot arrive.", "fix": None})
    else:
        items.append({"name": "MX", "state": GOOD, "found": ", ".join(hosts[:3]),
                      "words": "Mail is received" + (f" by {provider}." if provider else "."), "fix": None})

    spf_value = f"v=spf1 include:{include} ~all" if include else "v=spf1 include:<your mail provider> ~all"
    records = txt(domain)
    spf = [r for r in (records or []) if r.lower().startswith("v=spf1")]
    if records is None:
        items.append({"name": "SPF", "state": UNKNOWN, "found": "", "words": "Could not check.", "fix": None})
    elif not spf:
        items.append({"name": "SPF", "state": BAD, "found": "", "words": "Missing. Gmail and Outlook may treat your mail as fake.",
                      "fix": {"type": "TXT", "host": "@", "value": spf_value}})
    elif len(spf) > 1:
        items.append({"name": "SPF", "state": BAD, "found": " | ".join(spf),
                      "words": "There are two SPF lines; there must be only one. Merge them into one.",
                      "fix": {"type": "TXT", "host": "@", "value": spf_value}})
    elif include and f"include:{include}" not in spf[0].lower():
        items.append({"name": "SPF", "state": WARN, "found": spf[0],
                      "words": f"Present, but it does not name {provider}, which sends your mail.",
                      "fix": {"type": "TXT", "host": "@",
                              "value": spf[0].replace("v=spf1", f"v=spf1 include:{include}", 1)}})
    elif spf[0].replace(" ", "").lower().endswith("+all"):
        items.append({"name": "SPF", "state": BAD, "found": spf[0],
                      "words": "Ends in +all, which lets anyone send as you.",
                      "fix": {"type": "TXT", "host": "@", "value": spf[0][: -len("+all")].rstrip() + " ~all"}})
    else:
        items.append({"name": "SPF", "state": GOOD, "found": spf[0], "words": "Set.", "fix": None})

    found_dkim = ""
    tried = tuple(dict.fromkeys((selectors or ()) + COMMON_SELECTORS))
    dkim_unknown = False
    for sel in tried:
        recs = txt(f"{sel}._domainkey.{domain}")
        if recs is None:
            dkim_unknown = True
            continue
        if any("p=" in r for r in recs):
            found_dkim = sel
            break
    if found_dkim:
        items.append({"name": "DKIM", "state": GOOD, "found": f"selector {found_dkim}", "words": "Set.", "fix": None})
    elif dkim_unknown:
        items.append({"name": "DKIM", "state": UNKNOWN, "found": "", "words": "Could not check.", "fix": None})
    else:
        where = (f"Turn on DKIM in your {provider} admin panel; it gives you the line to add."
                 if provider else "Turn on DKIM at your mail provider; it gives you the line to add.")
        items.append({"name": "DKIM", "state": WARN, "found": "",
                      "words": "Not found (Prism tried the usual names). " + where, "fix": None})

    dmarc_records = txt(f"_dmarc.{domain}")
    dmarc = [r for r in (dmarc_records or []) if r.lower().startswith("v=dmarc1")]
    dmarc_value = f"v=DMARC1; p=none; rua=mailto:{address.strip()}"
    if dmarc_records is None:
        items.append({"name": "DMARC", "state": UNKNOWN, "found": "", "words": "Could not check.", "fix": None})
    elif not dmarc:
        items.append({"name": "DMARC", "state": BAD, "found": "",
                      "words": "Missing. Gmail and Yahoo require it for bulk mail.",
                      "fix": {"type": "TXT", "host": "_dmarc", "value": dmarc_value}})
    else:
        items.append({"name": "DMARC", "state": GOOD, "found": dmarc[0], "words": "Set.", "fix": None})

    return {"domain": domain, "provider": provider, "free_mail": False, "items": items,
            "ok": all(i["state"] in (GOOD, UNKNOWN) for i in items)}
