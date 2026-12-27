"""Sample answers for the Instagram and Messenger screens (Settings, Channels), in the shapes prism-wa returns (social.py, ops_social.py).

Reached only through demo_platform.handle (PRISM_WHATSAPP_DEMO=1, never in a frozen build). The demo has one Facebook Page, "Asha Sweets", with an Instagram account linked to it;
nothing is connected until the person goes through the sign-in and chooses, as in the real flow. STDLIB ONLY.
"""
from __future__ import annotations

from datetime import datetime, timezone

from addons.whatsapp.license_client import PlatformError

ISO = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")              # noqa: E731
PAGE = {"page_id": "104455667788", "name": "Asha Sweets", "instagram": {"id": "17841400000001", "username": "asha_sweets"}}
OTHER = {"page_id": "104455667799", "name": "Asha Catering", "instagram": None}


def _state(p: dict) -> dict:
    return p.setdefault("social", {"accounts": [], "states": {}, "seq": 0})


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("social/"):
        return None
    st = _state(p)
    action = route.split("/", 1)[1]
    if action == "status":
        return {"accounts": [dict(a) for a in st["accounts"]], "configured": True, "app_ready": True}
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
