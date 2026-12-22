"""The WhatsApp dashboard on the web: one door to the same WhatsApp service the desktop add-on uses.

The browser page (wa.html) and Prism Today both call `call(route, data)`. A route is only
let through if the desktop add-on itself makes that call, so the web can do exactly what
the desktop does and nothing more. The service still checks the workspace and plan.
"""
from __future__ import annotations

import glob
import os
import re

import licensing

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "addons", "whatsapp")


def _routes() -> frozenset:
    """Every platform route the desktop WhatsApp screens call (the demo files only answer them)."""
    found = set()
    for path in glob.glob(os.path.join(ADDON, "*.py")):
        if os.path.basename(path).startswith("demo"):
            continue
        with open(path, encoding="utf-8") as f:
            found.update(re.findall(r"\"([a-z_]+(?:/[a-z_]+){1,3})\"", f.read()))
    return frozenset(r for r in found if r.split("/")[0] not in ("v1", "p", "application", "text", "image", "video", "audio"))


ROUTES = _routes()


def call(route: str, data: dict | None = None) -> dict:
    """{"ok": True, "reply": ...} or {"ok": False, "error": words, "reason": ..., "detail": ...}."""
    if not licensing.has("marketing"):
        return {"ok": False, "error": "WhatsApp is not in your plan.", "reason": "plan_feature"}
    if route not in ROUTES:
        return {"ok": False, "error": "Prism doesn't do that on WhatsApp.", "reason": "unknown_route"}
    from addons.whatsapp import license_client
    try:
        return {"ok": True, "reply": license_client.platform(route, **dict(data or {}))}
    except license_client.WhatsAppError as e:
        return {"ok": False, "error": str(e), "reason": getattr(e, "reason", ""), "detail": getattr(e, "detail", {}) or {}}


def mode() -> str:
    from addons.whatsapp import demo
    return "demo" if demo.enabled() else "live"


if __name__ == "__main__":                          # self-check: the routes the dashboard needs are all allowed
    need = {"inbox/threads", "inbox/thread", "messages/send_text", "messages/send_template", "contacts/list", "contacts/create",
            "templates/list", "campaigns/create", "campaigns/preflight", "campaigns/launch", "autos/list", "flows/list",
            "catalog/list", "orders/list", "forms/list", "reports/dashboard", "profile/get", "inbox/settings/save"}
    missing = need - ROUTES
    assert not missing, missing
    assert "../x" not in ROUTES and all(re.fullmatch(r"[a-z_/]+", r) for r in ROUTES)
    print(len(ROUTES), "routes allowed — OK")
