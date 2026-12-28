"""Sample answers for the HubSpot connection (prism-wa crm.py), so its settings screen can be built and tested offline. Reached only through demo_platform.handle. STDLIB ONLY."""
from __future__ import annotations

import re

from addons.whatsapp.license_client import PlatformError

_AREA = "crm"


def _state(p: dict) -> dict:
    return p.setdefault(_AREA, {"connected": False, "enabled": True, "sent": 0})


def _view(st: dict) -> dict:
    conns = [{"provider": "hubspot", "enabled": st["enabled"], "since": "2026-12-28T05:00:00Z", "last_error": None, "last_ok_at": "2026-12-28T06:00:00Z"}] if st["connected"] else []
    return {"connections": conns, "sent": st["sent"] if st["connected"] else 0, "providers": ["hubspot"]}


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("crm/"):
        return None
    st = _state(p)
    if route == "crm/get":
        return _view(st)
    if route == "crm/connect":
        token = str(d.get("token") or "").strip()
        if not re.match(r"^[A-Za-z0-9._\-]{20,300}$", token):
            raise PlatformError("Paste the whole private app token from HubSpot.", "bad_token", {})
        if token.startswith("bad"):
            raise PlatformError("HubSpot did not accept the token (401). Make a new private app token with the contacts read and write scopes.", "token_refused", {})
        st.update(connected=True, enabled=True, sent=12)
        return _view(st)
    if route == "crm/set_enabled":
        if not st["connected"]:
            raise PlatformError("That CRM is not connected.", "not_connected", {})
        st["enabled"] = bool(d.get("enabled"))
        return _view(st)
    if route == "crm/disconnect":
        st.update(connected=False, sent=0)
        return _view(st)
    return None
