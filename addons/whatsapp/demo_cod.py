"""Sample answers for cash-on-delivery auto-cancel (prism-wa cod.py), so its settings screen can be built and tested offline. Reached only through demo_platform.handle. STDLIB ONLY."""
from __future__ import annotations

from addons.whatsapp.license_client import PlatformError

_AREA = "cod"


def _state(p: dict) -> dict:
    return p.setdefault(_AREA, {"settings": {"enabled": False, "cancel_after_h": 24, "cancel_url": "", "template_name": "cod_confirm_request"},
                                "recent": [{"id": "o1", "contact_name": "Asha Patel", "contact_phone": "919812300001", "sent_at": "2026-12-27T05:00:00Z", "state": "replied"},
                                           {"id": "o2", "contact_name": "Ravi Shah", "contact_phone": "919812300002", "sent_at": "2026-12-26T05:00:00Z", "state": "auto_cancelled"}]})


def handle(route: str, d: dict, p: dict, s: dict):
    if not route.startswith("cod/"):
        return None
    st = _state(p)
    if route == "cod/settings_get":
        return {"settings": dict(st["settings"]), "recent": [dict(r) for r in st["recent"]]}
    if route == "cod/settings_save":
        new = {**st["settings"], **(d.get("settings") or {})}
        try:
            hours = int(new["cancel_after_h"])
        except (TypeError, ValueError):
            hours = 0
        if not 1 <= hours <= 168:
            raise PlatformError("Cancel after 1 to 168 hours (a week) of silence.", "bad_hours", {})
        url = str(new.get("cancel_url") or "").strip()
        if url and not url.startswith("https://"):
            raise PlatformError("The store's cancel address must be a full web address starting with https://.", "bad_url", {})
        st["settings"] = {**new, "cancel_after_h": hours, "cancel_url": url}
        return {"settings": dict(st["settings"])}
    return None
