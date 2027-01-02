"""WhatsApp — your team's inbox, contacts, campaigns, automations, shop and forms, in Prism.

prism-wa (its own always-on service, reached only through the licence server)
is the WhatsApp engine — Meta credentials, sending, the chatbot and AI agents,
campaigns, payments. Prism is the workspace on top of it: a rail add-on like
Leads, whose whole surface lives in the window (addons/whatsapp/panel.py →
workbench.py). Every read and send goes through the licence server
(addons/whatsapp/license_client.py), so no Meta token, Supabase key or service
address ever sits on a customer's computer. Where the licence server has no
prism-wa configured it still answers the older routes through n8n. cloud_api.py
+ webhook.py are the older direct-Meta path, kept for Settings' manual test send.

STDLIB ONLY, like the rest of the manifest layer.
"""
from __future__ import annotations

from addons import names
from addons.manifest import HOME, OK, RAIL, Addon, Offer

MANIFEST = Addon(
    key="whatsapp",
    label="WhatsApp",
    # Rides the "marketing" licence feature: WhatsApp broadcast/outreach is the
    # marketing channel, and no other add-on claims that key. A one-word diff if
    # WhatsApp ever earns its own licence line. See plans.FEATURES.
    feature="marketing",
    tip="Your team's WhatsApp — inbox, contacts and broadcasts in one place",
    blurb="Reach customers on WhatsApp",
    icon="message",
    tone=OK,                       # WhatsApp green — the OK token's ramp
    order=48,                      # just after Leads (45), before Reel (50)
    # On the rail now, between Leads and BOM by order — a live inbox/CRM tool
    # a team opens daily earns a row the way Leads did, not a Home tile.
    # Pinned by tests/test_addon_contract.py's GOLDEN_RAIL and GOLDEN_HOME.
    shelves=(RAIL, HOME),
    screen="whatsapp",
    panel="addons.whatsapp.panel:WhatsAppPanel",
    dialog="addons.whatsapp.dialog:WhatsAppDialog",
    kind="whatsapp",
    run_prefixes=("WhatsApp — ", "/whatsapp "),
    # "Add to pipeline" in a chat's profile: it asks whoever keeps the sales pipeline (Leads & Outreach), by intent, so WhatsApp has no pipeline of its own.
    wants=(names.TRACK_DEAL, names.ADD_LEADS),
    # Lets Email inquiry automation bring a customer's WhatsApp enquiry into its register: it hands over an intent name, this add-on
    # answers with plain data (who wrote, when, what), and neither knows the other's modules.
    offers=(Offer(names.CHAT_ENQUIRIES, "addons.whatsapp.contract:chat_enquiries", "Add from WhatsApp"),
            # The Analytics screen asks for this number-by-number account of the last N days and draws it beside Leads and Email.
            Offer(names.REPORT_MESSAGING, "addons.whatsapp.contract:report_numbers", "WhatsApp")),
)
