"""Analytics — one page for the numbers of every service you have: WhatsApp, Leads and Email, side by side, with how each moved.

It is not gated on a licence feature of its own: it shows a service only if this build has it, and says so plainly for a service this licence does
not include. STDLIB ONLY, like the rest of the manifest layer.
"""
from __future__ import annotations

from addons import names
from addons.manifest import ACCENT, HOME, RAIL, Addon

MANIFEST = Addon(
    key="analytics",
    label="Analytics",
    feature="",
    tip="How your WhatsApp, Leads and Email are doing, on one page",
    blurb="Your numbers in one place",
    icon="chart",
    tone=ACCENT,
    order=49,                      # just after WhatsApp (48), before Reel (50)
    shelves=(RAIL, HOME),
    screen="analytics",
    panel="addons.analytics.panel:AnalyticsPanel",
    # It asks each service for its numbers by intent and never imports one: every intent named "report.*" is a service it will show, so a new service
    # joins by offering one (addons/names.py, its own manifest, a handler) and this file does not change. The report can be e-mailed through SEND_MAIL.
    wants=tuple(i for i in names.ALL if i.startswith(names.REPORT_PREFIX)) + (names.SEND_MAIL,),
)
