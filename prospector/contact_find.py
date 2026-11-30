"""
Find buyers — a company's own published e-mail address
──────────────────────────────────────────────────────
"Write an e-mail" on a buyer's card (28-Nov-2026, the owner: "an option to contact them not from here but from some
source like mail"). The post rarely gives an address, and a project on Freelancer.com never does: the poster is hidden
and its terms forbid taking a conversation off the platform. What a person would do instead is find the company's own
website and read the address it publishes for enquiries. This does exactly that, and nothing more:

    the company's name → its real website (enrich._real_domain: Exa, on the owner's key or the credit pool)
                       → the home page and the usual contact pages, read for e-mail addresses
                       → the best one: on the company's own domain, an enquiry box (sales@, info@, contact@…) first

No address is ever guessed or built from a pattern (see prospector/enrich.py: guessed addresses were dropped on
24-Sep-2026). When nothing is published, the answer is "" and the owner adds one by hand.

Qt-free. The page fetch is a seam (`fetch(url) -> html or ""`) so tests never touch the network.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

PAGES = ("", "contact", "contact-us", "contactus", "contact.html", "contact-us.html", "about", "about-us")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}")
_NOT_AN_ADDRESS = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js)$|@\d+x\.|example\.(com|org)|sentry|wixpress|"
                             r"domain\.com|email\.com|yourcompany|godaddy", re.I)
_ENQUIRY = ("sales", "enquiry", "enquiries", "inquiry", "info", "contact", "marketing", "business", "office", "hello")
_NEVER = ("noreply", "no-reply", "donotreply", "privacy", "abuse", "postmaster", "webmaster", "careers", "jobs", "hr@")


def _host(url: str) -> str:
    h = urlparse(url if "//" in url else "//" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def addresses(html: str) -> list:
    """Every plausible address on a page, mailto: links included, in page order, without duplicates."""
    found = []
    for raw in _EMAIL.findall(html or ""):
        email = raw.strip(".").lower()
        if _NOT_AN_ADDRESS.search(email) or email in found:
            continue
        found.append(email)
    return found


def best(emails: list, domain: str) -> str:
    """The address a buyer's enquiry would go to: on the company's own domain first, an enquiry box before a
    person's name, never a no-reply, privacy or careers box."""
    domain = (domain or "").lower()
    ok = [e for e in emails if not any(n in e for n in _NEVER)]
    if not ok:
        return ""

    def rank(e: str) -> tuple:
        local, _, host = e.partition("@")
        own = bool(domain) and (host == domain or host.endswith("." + domain) or domain.endswith(host))
        enquiry = any(local.startswith(w) for w in _ENQUIRY)
        return (not own, not enquiry, ok.index(e))
    return sorted(ok, key=rank)[0]


def _fetch(url: str) -> str:
    import requests                                      # lazy, like the rest of the engine
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Prism desktop)"}, timeout=15)
        return r.text if r.status_code == 200 and "html" in r.headers.get("content-type", "html") else ""
    except Exception:                                    # noqa: BLE001 — a site that will not answer has no address
        return ""


_PHONE = re.compile(r"(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}|(?:\+91[\s-]?|0)[1-9]\d{1,3}[\s-]?\d{3,4}[\s-]?\d{4}")
_LINK = re.compile(r"""href=["']([^"'#]+)["'][^>]*>([^<]{0,60})""", re.I)


def phones(html: str) -> list:
    """Indian phone numbers a page publishes — tel: and wa.me links first, then numbers in the text — as +91…,
    without duplicates. A site that gives only a phone is common for Indian SMBs (28-Nov-2026: Shree Balaji Agro)."""
    html = html or ""
    raw = re.findall(r"tel:([+\d][\d\s-]{7,})", html) + re.findall(r"wa\.me/(\d{10,13})", html)
    visible = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)      # ids in scripts are not phones
    raw += _PHONE.findall(re.sub(r"<[^>]+>", " ", visible))
    out = []
    for r in raw:
        digits = re.sub(r"\D", "", r)
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        elif digits.startswith("0") and len(digits) == 11:
            digits = digits[1:]
        if len(digits) != 10 or len(set(digits[1:])) <= 2:          # 8666666666 is a placeholder, not a phone
            continue
        num = "+91" + digits
        if num not in out:
            out.append(num)
    return out[:3]


def contact_links(html: str, domain: str) -> list:
    """The site's own links to its contact or enquiry page, as the home page names them."""
    out = []
    for href, text in _LINK.findall(html or ""):
        if re.search(r"contact|enquir|inquir|reach|get in touch", href + " " + text, re.I):
            url = urljoin(f"https://{domain}/", href.strip())
            if _host(url).endswith(domain) and url not in out:
                out.append(url)
    return out[:3]


def on_site(domain: str, fetch=None) -> tuple:
    """(address, the page it was published on, phone numbers) read from a company's own site: the home page, the
    contact pages it links to, then the usual contact paths. ("", "", []) when it publishes nothing."""
    fetch = fetch or _fetch
    domain = _host(domain)
    if not domain:
        return "", "", []
    home = f"https://{domain}/"
    first = fetch(home)
    pages = [home] + contact_links(first, domain) + [urljoin(home, p) for p in PAGES if p]
    seen, numbers, tried = [], [], set()
    for url in pages:
        if url in tried:
            continue
        tried.add(url)
        html = first if url == home else fetch(url)
        seen += [e for e in addresses(html) if e not in seen]
        numbers += [n for n in phones(html) if n not in numbers]
        pick = best(seen, domain)
        if pick and (pick.endswith("@" + domain) or url != home):
            return pick, url, numbers[:3]
    pick = best(seen, domain)
    return pick, (home if pick else ""), numbers[:3]


def find(company: str, cfg: dict | None = None, *, website: str = "", lookup=None, fetch=None) -> dict:
    """{"company", "domain", "email", "found_on", "phones"} for one company. `website` when the card already knows it;
    otherwise the company's real site is looked up by name (`lookup(company) -> host`, enrich._real_domain on the
    owner's Exa key or the credit pool). Every field may be empty — nothing is invented."""
    company = " ".join((company or "").split())[:120]
    domain = _host(website) if website else ""
    if not domain and company:
        if lookup is None:
            from . import enrich, gateway, signals
            key = signals.exa_key(gateway.effective_cfg(cfg or {}))
            lookup = (lambda name: enrich._real_domain(name, key)) if key else (lambda name: "")
        try:
            domain = _host(lookup(company) or "")
        except Exception:                                # noqa: BLE001
            domain = ""
    email, page, numbers = on_site(domain, fetch) if domain else ("", "", [])
    return {"company": company, "domain": domain, "email": email, "found_on": page, "phones": numbers}
