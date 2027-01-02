"""
Find my buyers — the extra places that come through Treg
─────────────────────────────────────────────────────────
Treg (treg.to) puts many providers behind one token.

On the credit pool (what customers run) there is NO token here: each search goes to Prism's licence server, which
asks Treg on Alphakore's account and charges the customer credits (gateway.buyer_tool; the key below is POOL).

In the developer's direct mode a Treg token (`treg_token` in the config, or the TREG_TOKEN variable) is used and
only ":free" calls are made, which are never charged: past the free limit they are refused instead.

Every source is turned into the row the rest of the hunt reads (url, title, text, publishedDate) plus, where the
answer has them, `who`, `source_name`, `replies`, `phone` and `website`. Treg's routed tools pick a provider per
call and answer with that provider's field names, so each reader here accepts the usual spellings of a field.
Pinned by tests/test_buyers_treg.py.

Qt-free.
"""
from __future__ import annotations

import os
import re
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

CALL_URL = "https://treg.to/call/"
POOL = "pool:treg"             # a "key" meaning: ask Prism's server, which holds the account
SOURCES = ("treg_web", "treg_news", "treg_reddit", "treg_x", "treg_threads", "treg_jobs", "treg_maps",
           "treg_ads", "treg_liads", "treg_g2", "treg_capterra", "treg_mapreviews")
LABEL = {"treg_web": "web search", "treg_news": "news search", "treg_reddit": "Reddit", "treg_x": "X",
         "treg_threads": "Threads", "treg_jobs": "LinkedIn jobs", "treg_maps": "Google Maps",
         "treg_ads": "Facebook and Instagram ads", "treg_liads": "LinkedIn ads", "treg_g2": "G2 reviews",
         "treg_capterra": "Capterra reviews", "treg_mapreviews": "Google reviews"}
TOOL = {"treg_web": "treg.web.search", "treg_news": "treg.web.search.news", "treg_reddit": "treg.reddit.search.posts",
        "treg_x": "treg.x.search.posts", "treg_threads": "scrapecreators.v1-threads-search",
        "treg_jobs": "harvestapi.linkedin.search.jobs", "treg_maps": "treg.google.serp.maps",
        "treg_ads": "treg.meta-ads.library.search", "treg_liads": "harvestapi.linkedin.ads.search",
        "treg_g2": "treg.g2.product.reviews", "treg_capterra": "treg.capterra.product.reviews",
        "treg_mapreviews": "treg.google.maps.reviews"}
_GET = {"treg_threads", "treg_jobs", "treg_liads"}
ROWS_MAX = 25
BAD_REVIEW = 3.0                # a review at or under this many stars is someone unhappy
REVIEW_DAYS = 365               # Google reviews of a local business are few: a year of them
# A "website" on a business listing that is really a social page or a directory: nothing to read contacts from.
_NOT_A_SITE = ("facebook.com", "instagram.com", "indiamart.com", "justdial.com", "tradeindia.com", "google.com",
               "youtube.com", "linkedin.com", "wa.me", "whatsapp.com", "business.site")


class TregError(Exception):
    """A sentence for the owner: the token is wrong. Never a stack trace."""


class TregLimit(TregError):
    """The free limit of one tool is used up for now."""


def api_key(cfg: dict | None = None) -> str:
    """POOL on the credit pool once the server says it can search these places, "" while it cannot (or has not
    been asked). In direct mode, the developer's own token."""
    from . import gateway
    if gateway.pooled():
        return POOL if gateway.ready("buyer_search") else ""
    return (str((cfg or {}).get("treg_token") or "") or os.environ.get("TREG_TOKEN") or "").strip()


def available(cfg: dict | None = None) -> bool:
    return bool(api_key(cfg))


# ── the call ──────────────────────────────────────────────────────────────────

def _send(method: str, url: str, headers: dict, body: dict, timeout: int):
    import requests                                      # lazy, like the rest of the engine
    if method == "GET":
        r = requests.get(url, headers=headers, params=body, timeout=timeout)
    else:
        r = requests.post(url, headers=headers, json=body, timeout=timeout)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, None


def call(tool: str, body: dict, *, key: str, method: str = "POST", send=None, timeout: int = 45):
    """One free call. The tool's `output` (or, for a direct provider, the whole answer); None when it could not be
    answered. TregError for a refused token, TregLimit when the free limit of this tool is used up.
    `send(method, url, headers, body, timeout) -> (status, json)` is the test seam."""
    if key == POOL:
        return _pool_call(tool, body)
    headers = {"X-Treg-Token": key, "Content-Type": "application/json", "User-Agent": "prism-desktop"}
    try:
        status, data = (send or _send)(method, CALL_URL + tool + ":free", headers, body, timeout)
    except Exception:                                    # noqa: BLE001 — a failed search is a count, not a crash
        return None
    if status in (401, 403):
        raise TregError("Treg refused your token. Paste it again on Find buyers, under Where to look.")
    if status in (402, 429):
        raise TregLimit("Treg's free limit is used up for now (about 30 a day for each source, 50 calls an hour).")
    if status != 200 or not isinstance(data, dict):
        return None
    return data["output"] if isinstance(data.get("output"), dict) else data


def _pool_call(tool: str, body: dict):
    """The same search through Prism's server. What stops every later search too (no credits, a limit, not
    switched on) is a TregError carrying the server's sentence; one failed search is None."""
    from . import gateway
    try:
        return gateway.buyer_tool(tool, body)
    except (gateway.OutOfCredits, gateway.LimitReached) as e:
        raise TregError(e.message) from None
    except gateway.GatewayError as e:
        if e.code in ("PLAN_LIMIT_REACHED", "FEATURE_NOT_LICENSED", "GATEWAY_DISABLED", "PROVIDER_NOT_CONFIGURED"):
            raise TregError(e.message) from None
        return None


# ── reading what came back ────────────────────────────────────────────────────

def _s(v, n: int = 0) -> str:
    out = " ".join(v.split()) if isinstance(v, str) else ""
    return out[:n] if n else out


def _pick(item: dict, *names):
    """The first of `names` the item has a value for."""
    for name in names:
        v = item.get(name)
        if v not in (None, "", [], {}):
            return v
    return ""


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _items(output, *names) -> list:
    if not isinstance(output, dict):
        return []
    for name in names:
        node = output.get(name)
        if isinstance(node, list):
            return [x for x in node if isinstance(x, dict)]
    return []


_AGO = re.compile(r"(\d+|an?)\s+(minute|hour|day|week|month|year)s?\s+ago", re.I)
_AGO_DAYS = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def day(v, today: "date | None" = None) -> str:
    """An ISO day from an ISO stamp, an epoch, "Sep 12, 2025" or "4 days ago"; "" when it is none of them."""
    today = today or date.today()
    try:
        if isinstance(v, (int, float)) and v > 0:
            return datetime.fromtimestamp(int(v), tz=timezone.utc).date().isoformat()
        v = _s(v)
        if re.match(r"\d{4}-\d{2}-\d{2}", v):
            return v[:10]
        m = _AGO.search(v)
        if m:
            n = int(m.group(1)) if m.group(1).isdigit() else 1
            return (today - timedelta(days=n * _AGO_DAYS[m.group(2).lower()])).isoformat()
        for fmt in ("%b %d, %Y", "%d %b %Y", "%B %d, %Y", "%d %B %Y"):
            try:
                return datetime.strptime(v, fmt).date().isoformat()
            except ValueError:
                continue
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return ""


def site(url) -> str:
    """The business's own website, or "" when the address is a social page or a directory."""
    url = _s(url)
    if not url:
        return ""
    if "//" not in url:
        url = "https://" + url
    host = urlparse(url).netloc.lower().replace("www.", "")
    if not host or "." not in host or any(host == b or host.endswith("." + b) for b in _NOT_A_SITE):
        return ""
    return url


def maps_link(place_id: str) -> str:
    return "https://www.google.com/maps/place/?q=place_id:" + place_id


def place_rows(output) -> list:
    """Google Maps places as plain dicts: {name, place_id, website, phone, address, category, rating, reviews}."""
    out = []
    for p in _items(output, "places", "results"):
        name, pid = _s(_pick(p, "title", "name")), _s(_pick(p, "place_id", "placeId", "google_place_id"))
        if not (name and pid):
            continue
        rating, votes = p.get("rating"), _pick(p, "reviews", "reviews_count", "user_ratings_total")
        if isinstance(rating, dict):
            rating, votes = rating.get("value"), rating.get("votes_count") or votes
        out.append({"name": name, "place_id": pid, "website": site(_pick(p, "website", "url", "domain")),
                    "phone": _s(_pick(p, "phone", "phone_number", "phoneNumber")),
                    "address": _s(_pick(p, "address", "formatted_address")),
                    "category": _s(_pick(p, "category", "type", "main_category")),
                    "rating": _num(rating), "reviews": int(_num(votes) or 0)})
    return out


def _maps(output) -> list:
    out = []
    for p in place_rows(output):
        bits = [x for x in (p["category"], p["address"]) if x]
        text = " · ".join(bits) + "."
        if p["rating"] and p["reviews"]:
            text += f" Rated {p['rating']:g} from {p['reviews']} Google reviews."
        if p["phone"]:
            text += f" Phone: {p['phone']}."
        out.append({"url": maps_link(p["place_id"]), "title": p["name"], "who": p["name"], "text": text,
                    "source_name": "Google Maps", "phone": p["phone"], "website": p["website"]})
    return out


def _web(output, today) -> list:
    out = []
    for r in _items(output, "results", "organic"):
        url, title = _s(_pick(r, "url", "link")), _s(_pick(r, "title"))
        text = _s(_pick(r, "snippet", "description", "text"), 1500)
        if url and title:
            out.append({"url": url, "title": title, "text": text or title,
                        "publishedDate": day(_pick(r, "date", "published", "publishedDate"), today)})
    return out


def _reddit(output, today) -> list:
    out = []
    for p in _items(output, "posts", "results"):
        url, title, sub = _s(_pick(p, "url", "permalink")), _s(_pick(p, "title")), _s(_pick(p, "subreddit"))
        # "u_name" is a person's own profile page, where link spam lives: nobody asks there.
        if not (url and title) or sub.startswith("u_"):
            continue
        body, author = _s(_pick(p, "text", "selftext"), 1500), _s(_pick(p, "author"))
        replies = _num(_pick(p, "comments", "num_comments"))
        out.append({"url": url, "title": title, "text": (title + ". " + body) if body else title,
                    "publishedDate": day(_pick(p, "created", "created_utc", "date"), today),
                    "who": f"u/{author} in r/{sub}" if author and sub else "",
                    "source_name": f"r/{sub}" if sub else "Reddit",
                    "replies": -1 if replies is None else int(replies)})
    return out


def _x(output, today) -> list:
    out = []
    for p in _items(output, "posts", "tweets", "results"):
        url, text = _s(_pick(p, "url")), _s(_pick(p, "text"), 1500)
        if not (url and text) or p.get("is_repost"):
            continue
        author = _s(_pick(p, "author", "username"))
        replies = _num(_pick(p, "replies", "reply_count"))
        out.append({"url": url, "title": text[:90] + ("…" if len(text) > 90 else ""), "text": text,
                    "publishedDate": day(_pick(p, "created", "created_at"), today),
                    "who": f"@{author} on X" if author else "", "source_name": "X",
                    "replies": -1 if replies is None else int(replies)})
    return out


def _threads(output, today) -> list:
    out = []
    for p in _items(output, "posts", "results"):
        caption = p.get("caption")
        text = _s(caption.get("text") if isinstance(caption, dict) else caption, 1500)
        url = _s(_pick(p, "permalink", "url"))
        if not (url and text):
            continue
        user = p.get("user") if isinstance(p.get("user"), dict) else {}
        author = _s(user.get("username"))
        out.append({"url": url, "title": text[:90] + ("…" if len(text) > 90 else ""), "text": text,
                    "publishedDate": day(_num(_pick(p, "taken_at")) or 0, today),
                    "who": f"@{author} on Threads" if author else "", "source_name": "Threads"})
    return out


def _jobs(output, today) -> list:
    out = []
    for j in _items(output, "elements", "rows", "jobs"):
        company = j.get("company")
        company = _s(company.get("name") if isinstance(company, dict) else company)
        url, title = _s(_pick(j, "url", "linkedinUrl")), _s(_pick(j, "title"))
        if not (url and title and company):
            continue
        where = j.get("location")
        where = _s(where.get("linkedinText") if isinstance(where, dict) else where)
        posted = day(_pick(j, "postedDate", "published"), today)
        text = f"{company} is hiring: {title}" + (f", {where}." if where else ".")
        out.append({"url": url, "title": f"{title} at {company}", "who": company, "text": text,
                    "publishedDate": posted, "source_name": "LinkedIn jobs"})
    return out


def _meta_ads(output, today) -> list:
    out = []
    for a in _items(output, "ads", "results"):
        url, name = _s(_pick(a, "ad_url", "url")), _s(_pick(a, "page_name", "advertiser"))
        body = _s(_pick(a, "body", "text"), 500)
        if not (url and name and body) or a.get("is_active") is False:
            continue
        started = day(_pick(a, "start_date"), today)
        out.append({"url": url, "title": f"{name} is running ads on Facebook and Instagram", "who": name,
                    "text": "Their ad says: " + body, "publishedDate": started, "source_name": "Meta ad library",
                    "website": site(_pick(a, "link_url"))})
    return out


def _linkedin_ads(output, today) -> list:
    out = []
    for a in _items(output, "elements", "ads"):
        who = a.get("advertiser")
        name = _s(who.get("name") if isinstance(who, dict) else who)
        content = a.get("content") if isinstance(a.get("content"), dict) else {}
        url, body = _s(content.get("pageUrl")), _s(content.get("description") or content.get("headline"), 500)
        if url and name and body:
            out.append({"url": url, "title": f"{name} is running ads on LinkedIn", "who": name,
                        "text": "Their ad says: " + body, "source_name": "LinkedIn ad library"})
    return out


def _reviews(output, today, product: str, where: str, days: int = 0) -> list:
    """Only the unhappy ones (BAD_REVIEW stars or fewer), as rows."""
    out = []
    for r in _items(output, "reviews", "results"):
        stars = _num(r.get("rating"))
        text = _s(_pick(r, "disliked", "cons", "text"), 1500)
        url = _s(_pick(r, "url"))
        if stars is None or stars > BAD_REVIEW or not (text and url):
            continue
        when = day(_pick(r, "date", "updated"), today)
        if days and when and (today or date.today()) - date.fromisoformat(when) > timedelta(days=days):
            continue
        author = r.get("author")
        author = _s(author.get("name") if isinstance(author, dict) else author, 80)
        size = _s(r.get("company_size"), 60)
        out.append({"url": url, "title": f"{stars:g}★ review of {product}: {text[:70]}", "text": text,
                    "publishedDate": when, "who": (author + (f" ({size})" if size else "")) or f"A {where} reviewer",
                    "source_name": f"{where} · {product}"})
    return out


def rows(source: str, output, *, subject: str = "", days: int = 0, today: "date | None" = None) -> list:
    """The answer as rows the hunt reads. Nothing here raises: a row that is not one is left out."""
    today = today or date.today()
    if source == "treg_maps":
        out = _maps(output)
    elif source in ("treg_web", "treg_news"):
        out = _web(output, today)
    elif source == "treg_reddit":
        out = _reddit(output, today)
    elif source == "treg_x":
        out = _x(output, today)
    elif source == "treg_threads":
        out = _threads(output, today)
    elif source == "treg_jobs":
        out = _jobs(output, today)
    elif source == "treg_ads":
        out = _meta_ads(output, today)
    elif source == "treg_liads":
        out = _linkedin_ads(output, today)
    elif source == "treg_g2":
        out = _reviews(output, today, subject, "G2", days)
    elif source == "treg_capterra":
        out = _reviews(output, today, subject, "Capterra", days)
    elif source == "treg_mapreviews":
        out = _reviews(output, today, subject, "Google", days or REVIEW_DAYS)
    else:
        raise ValueError(f"unknown source {source!r}")
    return out[:ROWS_MAX]


# ── running one search ────────────────────────────────────────────────────────

def request(source: str, text: str, *, location: str = "", country: str = "IN", num: int = 10, days: int = 0) -> dict:
    """The arguments of one search. For "treg_g2" `text` is the product, for "treg_capterra" its page address and for
    "treg_mapreviews" a Google place id."""
    text = " ".join((text or "").split())[:300]
    num = max(1, min(int(num or 10), ROWS_MAX))
    if source == "treg_web":
        return {"q": text, "limit": num}
    if source == "treg_news":
        return {"q": text, "limit": num}
    if source == "treg_reddit" or source == "treg_x":
        return {"q": text}
    if source == "treg_threads":
        return {"query": text}
    if source == "treg_jobs":
        q = {"search": text, "postedLimit": "month" if not days or days > 7 else "week"}
        if location:
            q["location"] = location[:80]
        return q
    if source == "treg_maps":
        return {"q": text, **({"country": country.lower()} if country else {})}
    if source == "treg_ads":
        return {"q": text, **({"country": country.upper()} if country else {})}
    if source == "treg_liads":
        return {"keyword": text, **({"countries": country.upper()} if country else {})}
    if source == "treg_g2":
        return {"product": text, "limit": 25}
    if source == "treg_capterra":
        return {"url": text, "limit": 25}
    if source == "treg_mapreviews":
        return {"place_id": text, "limit": 40, "sort": "newest"}
    raise ValueError(f"unknown source {source!r}")


def run(source: str, text: str, *, key: str, location: str = "", country: str = "IN", num: int = 10, days: int = 0,
        subject: str = "", send=None):
    """One search: a list of rows (maybe empty), or None when it could not be answered. TregError / TregLimit pass
    through. `subject` names what a review search is about."""
    method = "GET" if source in _GET else "POST"
    output = call(TOOL[source], request(source, text, location=location, country=country, num=num, days=days),
                  key=key, method=method, send=send)
    if output is None:
        return None
    return rows(source, output, subject=subject or text, days=days)[:max(1, min(int(num or 10), ROWS_MAX))]


def rival_place(name: str, location: str, *, key: str, country: str = "IN", send=None) -> str:
    """The Google place id of a competitor named by the owner, or "" when Maps has no listing carrying that name."""
    query = f"{name} {location}".strip()
    output = call(TOOL["treg_maps"], request("treg_maps", query, country=country), key=key, send=send)
    want = re.sub(r"\W+", "", name.casefold())
    for p in place_rows(output):
        if want and want in re.sub(r"\W+", "", p["name"].casefold()):
            return p["place_id"]
    return ""


# ── who to contact at one company ─────────────────────────────────────────────

_PERSON_LOCK = threading.Lock()      # one card's three calls at a time: free calls have a low concurrency limit


def find_person(domain: str, titles, *, key: str, send=None) -> dict:
    """{"name", "title", "email"} of one decision maker at `domain`, or {}. The e-mail is given only when Treg's own
    checker calls it valid: never a guess shown as fact. On the pool the server does all of it in one charged
    lookup."""
    domain = _s(domain).lower().replace("www.", "")
    if not (domain and key):
        return {}
    if key == POOL:
        from . import gateway
        return gateway.buyer_contact(domain, titles)
    wanted = [t for t in (titles or ()) if _s(t)][:1] or ["owner"]
    with _PERSON_LOCK:
        try:
            found = call("treg.people.search", {"company_domain": domain, "title": wanted[0], "limit": 3},
                         key=key, send=send)
            people = _items(found, "people", "results")
            if not people:
                found = call("treg.people.search", {"company_domain": domain, "limit": 3}, key=key, send=send)
                people = _items(found, "people", "results")
            person = next((p for p in people if _s(_pick(p, "name", "full_name"))), None)
            if person is None:
                return {}
            out = {"name": _s(_pick(person, "name", "full_name"), 80),
                   "title": _s(_pick(person, "title", "headline", "job_title"), 100), "email": ""}
            mail = call("treg.people.email.find", {"domain": domain, "full_name": out["name"]}, key=key, send=send)
            email = _s((mail or {}).get("email")) if isinstance(mail, dict) else ""
            if email:
                check = call("treg.people.email.verify", {"email": email}, key=key, send=send)
                if isinstance(check, dict) and str(check.get("status") or "").lower() == "valid":
                    out["email"] = email
            return out
        except TregError:
            return {}
