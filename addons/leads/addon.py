"""Leads & Outreach — qualify a sheet of leads and draft outreach, from your
own account. The engine is the top-level `prospector/` package; this manifest
is the one line the registry needs to draw the screen and open the workbench."""
from __future__ import annotations

from addons import names
from addons.manifest import ACCENT, HOME, RAIL, Addon, Offer

MANIFEST = Addon(
    key="leads",
    label="Leads & Outreach",
    feature="leads",
    tip="Qualify a sheet of leads and draft outreach — from your own account",
    blurb="Qualify leads, draft outreach",
    icon="user",
    tone=ACCENT,
    order=45,
    shelves=(RAIL, HOME),
    screen="leads",
    dialog="addons.leads.dialog:LeadsDialog",
    panel="addons.leads.panel:LeadsPanel",
    kind="leads",
    # A deal added from a WhatsApp chat lands on this add-on's Deals board (addons/leads/contract.py), asked for by intent.
    offers=(Offer(names.TRACK_DEAL, "addons.leads.contract:track_deal", "Add to pipeline"),
            Offer(names.ADD_LEADS, "addons.leads.contract:add_leads", "Save as leads"),
            # The Analytics screen asks for the reach, replies and deals of the last N days and draws them beside WhatsApp and Email.
            Offer(names.REPORT_PROSPECTING, "addons.leads.contract:report_numbers", "Leads")),
)
