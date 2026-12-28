"""Sample answers for the Instagram and Messenger screens (Settings, Channels), in the shapes prism-wa returns (social.py, ops_social.py).

Reached only through demo_platform.handle (PRISM_WHATSAPP_DEMO=1, never in a frozen build). The demo has one Facebook Page, "Asha Sweets", with an Instagram account linked to it;
nothing is connected until the person goes through the sign-in and chooses, as in the real flow. STDLIB ONLY.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from addons.whatsapp.license_client import PlatformError

ISO = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")              # noqa: E731
PAGE = {"page_id": "104455667788", "name": "Asha Sweets", "instagram": {"id": "17841400000001", "username": "asha_sweets"}}
OTHER = {"page_id": "104455667799", "name": "Asha Catering", "instagram": None}


def _state(p: dict) -> dict:
    return p.setdefault("social", {"accounts": [], "states": {}, "seq": 0})


def _comments(st: dict) -> dict:
    if "comments" not in st:
        ago = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).strftime("%Y-%m-%dT%H:%M:%SZ")                 # noqa: E731
        st["comments"] = {"seq": 0, "rules": [], "log": [
            {"at": ago(minutes=12), "channel": "instagram", "commenter": "ravi.s", "text": "What is the price of the gift box?", "status": "sent", "reason": "", "rule": "Price enquiries"},
            {"at": ago(hours=3), "channel": "instagram", "commenter": "meera.j", "text": "price??", "status": "skipped", "reason": "this person already got a message for this post", "rule": "Price enquiries"},
            {"at": ago(hours=5), "channel": "messenger", "commenter": "Kunal Desai", "text": "rate for 20 pcs", "status": "replied", "reason": "private message: needs the Human Agent feature", "rule": "Price enquiries"}]}
    return st["comments"]


def _clean_rule(r: dict) -> dict:
    name = " ".join(str(r.get("name") or "").split())
    if not name:
        raise PlatformError("Give the rule a name of up to 80 characters.", "bad_name", {})
    mode = r.get("match_mode") or "keywords"
    words = [w.strip().lower() for w in r.get("keywords") or [] if str(w).strip()]
    if mode == "keywords" and not words:
        raise PlatformError("Write the words a comment must contain, or choose every comment.", "no_words", {})
    dm = (r.get("dm_text") or "").strip()
    replies = [x.strip() for x in r.get("reply_texts") or [] if str(x).strip()]
    if not dm and not replies:
        raise PlatformError("Write the private message, a public answer, or both.", "nothing_to_send", {})
    return {"name": name, "enabled": r.get("enabled") is not False, "channel": r.get("channel") or "instagram", "account_id": r.get("account_id") or None, "match_mode": mode,
            "keywords": words, "exclude_words": [w.strip().lower() for w in r.get("exclude_words") or [] if str(w).strip()], "dm_text": dm, "reply_texts": replies,
            "once_per_post": r.get("once_per_post") is not False, "max_per_hour": int(r.get("max_per_hour") or 100)}


def _ice_breakers(st: dict, sub: str, d: dict) -> dict:
    """Up to four tappable questions per connected account, as prism-wa's social_ice_breakers keeps them."""
    from addons.whatsapp.license_client import PlatformError
    acct = next((a for a in st["accounts"] if a["id"] == d.get("account_id")), None)
    if acct is None:
        raise PlatformError("That Instagram or Facebook account is not connected to this workspace.", "unknown_account", {})
    kept = st.setdefault("ice", {})
    if sub in ("save", "clear"):
        items = [] if sub == "clear" else list(d.get("items") or [])
        clean, seen = [], set()
        for i, it in enumerate(items):
            it = it if isinstance(it, dict) else {"question": it}
            q = " ".join(str(it.get("question") or "").split())
            if not q:
                continue
            if len(q) > 80:
                raise PlatformError("A question is at most 80 characters.", "too_long", {})
            if q.lower() in seen:
                raise PlatformError("Two questions are the same: \"%s\"" % q, "duplicate", {})
            seen.add(q.lower())
            clean.append({"id": it.get("id") or "%08x" % (abs(hash(q)) % 0xFFFFFFFF), "question": q, "reply": str(it.get("reply") or "").strip()})
        if len(clean) > 4:
            raise PlatformError("Instagram and Messenger show at most 4 questions.", "too_many", {})
        kept[acct["id"]] = clean
    return {"account_id": acct["id"], "channel": acct["kind"], "items": [dict(i) for i in kept.get(acct["id"], [])], "synced_at": "2026-12-28T10:00:00Z" if kept.get(acct["id"]) else None,
            "max_questions": 4, "max_question": 80}


def _menu(st: dict, sub: str, d: dict) -> dict:
    """The persistent menu (prism-wa social_menu.py): up to five entries per connected account, each a ready answer or a link."""
    from addons.whatsapp.license_client import PlatformError
    acct = next((a for a in st["accounts"] if a["id"] == d.get("account_id")), None)
    if acct is None:
        raise PlatformError("That Instagram or Facebook account is not connected to this workspace.", "unknown_account", {})
    kept = st.setdefault("menu", {})
    if sub in ("save", "clear"):
        items, seen = [], set()
        for it in ([] if sub == "clear" else list(d.get("items") or [])):
            title = " ".join(str(it.get("title") or "").split())
            if not title:
                continue
            if len(title) > 30:
                raise PlatformError("A menu title is at most 30 characters.", "too_long", {})
            if title.lower() in seen:
                raise PlatformError("Two menu entries are the same: \"%s\"" % title, "duplicate", {})
            seen.add(title.lower())
            kind = it.get("kind") or "reply"
            if kind == "link" and not str(it.get("url") or "").startswith("https://"):
                raise PlatformError("A link must be a full web address starting with https://", "bad_link", {})
            if kind == "reply" and not str(it.get("reply") or "").strip():
                raise PlatformError("Write the answer people get when they tap \"%s\"" % title, "reply_required", {})
            items.append({"id": it.get("id") or "%08x" % (abs(hash(title)) % 0xFFFFFFFF), "title": title, "kind": kind, **({"url": it["url"]} if kind == "link" else {"reply": it["reply"].strip()})})
        if len(items) > 5:
            raise PlatformError("Meta suggests at most 5 menu entries.", "too_many", {})
        kept[acct["id"]] = items
    return {"account_id": acct["id"], "channel": acct["kind"], "items": [dict(i) for i in kept.get(acct["id"], [])], "synced_at": None, "max_items": 5, "max_title": 30}


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("social/"):
        return None
    st = _state(p)
    action = route.split("/", 1)[1]
    if action.startswith("ice_breakers/"):
        return _ice_breakers(st, action.split("/", 1)[1], d)
    if action.startswith("menu/"):
        return _menu(st, action.split("/", 1)[1], d)
    if action.startswith("comments/"):
        cm = _comments(st)
        sub = action.split("/", 1)[1]
        if sub == "rules":
            return {"rules": [dict(r) for r in cm["rules"]]}
        if sub == "save":
            rule = _clean_rule(d.get("rule") or {})
            if d.get("rule_id"):
                cur = next((r for r in cm["rules"] if r["id"] == d["rule_id"]), None)
                if cur is None:
                    raise PlatformError("That rule is not in this workspace.", "unknown_rule", {})
                cur.update(rule)
                return {"rule": dict(cur)}
            cm["seq"] += 1
            rule.update(id="rule%d" % cm["seq"], created_at=ISO())
            cm["rules"].append(rule)
            return {"rule": dict(rule)}
        if sub == "delete":
            cm["rules"] = [r for r in cm["rules"] if r["id"] != d.get("rule_id")]
            return {}
        if sub == "set_enabled":
            for r in cm["rules"]:
                if r["id"] == d.get("rule_id"):
                    r["enabled"] = d.get("enabled") is True
            return {}
        if sub == "test":
            rule = _clean_rule(d.get("rule") or {})
            low = str(d.get("text") or "").lower()
            hit = (rule["match_mode"] == "any" or any(w in low for w in rule["keywords"])) and not any(w in low for w in rule["exclude_words"])
            return {"matches": bool(hit)}
        if sub == "log":
            return {"log": [dict(x) for x in cm["log"]][: int(d.get("limit") or 50)]}
        return None
    if action == "status":
        return {"accounts": [dict(a) for a in st["accounts"]], "configured": True, "app_ready": True, "human_agent": True}
    if action == "connect_start":
        st["seq"] += 1
        state = "demo-state-%d" % st["seq"]
        st["states"][state] = {"polls": 0}
        return {"state": state, "url": "https://www.facebook.com/dialog/oauth?demo=1"}
    if action == "connect_status":
        s_ = st["states"].get(d.get("state"))
        if s_ is None:
            raise PlatformError("That sign-in was not started here, or it was already used.", "unknown_state", {})
        s_["polls"] += 1
        if s_["polls"] < 2:
            return {"status": "waiting", "error": None, "options": None}
        return {"status": "ready", "error": None, "options": {"user": "Asha Owner", "pages": [dict(PAGE), dict(OTHER)]}}
    if action == "connect_choose":
        page = next((x for x in (PAGE, OTHER) if x["page_id"] == str(d.get("page_id"))), None)
        if page is None or d.get("state") not in st["states"]:
            raise PlatformError("Choose one of the Pages Meta showed you.", "bad_choice", {})
        if d.get("messenger") is False and not (d.get("instagram") is not False and page.get("instagram")):
            raise PlatformError("Choose Messenger, or Instagram if this Page has an Instagram account linked.", "nothing_chosen", {})
        st["accounts"] = [a for a in st["accounts"] if a["page_id"] != page["page_id"]]
        if d.get("messenger") is not False:
            st["accounts"].append({"id": "sa-m-" + page["page_id"], "kind": "messenger", "external_id": page["page_id"], "page_id": page["page_id"], "name": page["name"], "username": "",
                                   "status": "active", "last_error": None, "connected_at": ISO()})
        if d.get("instagram") is not False and page.get("instagram"):
            st["accounts"].append({"id": "sa-i-" + page["page_id"], "kind": "instagram", "external_id": page["instagram"]["id"], "page_id": page["page_id"], "name": page["name"],
                                   "username": page["instagram"]["username"], "status": "active", "last_error": None, "connected_at": ISO()})
        return {"accounts": [dict(a) for a in st["accounts"]]}
    if action == "disconnect":
        if not any(a["id"] == d.get("account_id") for a in st["accounts"]):
            raise PlatformError("That account is not connected to this workspace.", "unknown_account", {})
        st["accounts"] = [a for a in st["accounts"] if a["id"] != d.get("account_id")]
        return {}
    return None
