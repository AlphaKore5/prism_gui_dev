"""What Leads & Outreach does for another add-on: keep a deal on the sales pipeline, and save people as leads.

WhatsApp used to have no idea what a deal was, and building a second pipeline there would have meant two boards that disagree. Instead it asks, by intent
(addons/names.py TRACK_DEAL), and this answers with plain data: nothing Qt, nothing of Leads' own objects. If this build has no Leads, nothing offers the intent
and WhatsApp simply does not draw the button.

    track_deal(cfg, "stages")                       -> {"stages": ["Qualified", "Proposal", ...]}
    track_deal(cfg, "add", title=..., company=..., value=..., stage=..., next_step=..., person=..., email=...)
                                                    -> {"id": ..., "title": ..., "stage": ..., "value": ...}
    track_deal(cfg, "for", email=..., person=...)   -> {"deals": [{"id", "title", "stage", "value", "next_step"}, ...]}

    add_leads(cfg, people=[{name, email, phone, company, title}], list_name="Lead ads")
                                                    -> {"added": n, "updated": n, "skipped": n}   (people with no e-mail and no name and company cannot be told apart and are skipped)

The deals are the ones on the Leads Deals board (deals.json in the Prism Leads folder), so a deal added from a chat is on that board at once.
"""
from __future__ import annotations

import os

from addons.leads import deals as DL


def _folder() -> str:
    """The folder the Deals board reads (the same one the Leads workspace opens)."""
    import paths
    folder = paths.user_folder("Documents", "Prism Leads")
    os.makedirs(folder, exist_ok=True)
    return folder


def _keys(email) -> list:
    text = (email or "").strip().lower()
    return ["e:" + text] if "@" in text else []


def _brief(d) -> dict:
    return {"id": d.id, "title": d.title, "stage": d.stage, "value": d.value, "next_step": d.next_step, "company": d.company}


def track_deal(cfg: dict, action: str, **fields) -> dict:
    """See the module note. Raises ValueError (in words) for a deal that cannot be saved."""
    if action == "stages":
        return {"stages": list(DL.STAGES)}
    folder = _folder()
    if action == "add":
        try:
            deal = DL.add(folder, fields.get("title") or "", company=fields.get("company") or "", value=fields.get("value") or 0,
                          stage=fields.get("stage") or DL.STAGES[0], next_step=fields.get("next_step") or "", person=fields.get("person") or "",
                          keys=_keys(fields.get("email")))
        except DL.DealError as why:
            raise ValueError(str(why)) from why
        return _brief(deal)
    if action == "for":
        wanted = set(_keys(fields.get("email")))
        person = (fields.get("person") or "").strip().lower()
        mine = [d for d in DL.list_deals(folder) if (wanted and wanted & set(d.keys)) or (person and d.person.strip().lower() == person)]
        return {"deals": [_brief(d) for d in mine]}
    raise ValueError("unknown action %r" % (action,))


def add_leads(cfg: dict, people=(), list_name: str = "Lead ads") -> dict:
    """Save people as contacts in the Leads workspace (the same Saved list a CSV import fills), on a list of their own. Raises ValueError in words when they cannot be saved."""
    from prospector.models import Lead
    from addons.leads import contacts as CT, store as STORE
    leads = []
    for p in people or ():
        p = p if isinstance(p, dict) else {}
        lead = Lead(name=str(p.get("name") or "").strip(), title=str(p.get("title") or "").strip(), company=str(p.get("company") or "").strip(),
                    email=str(p.get("email") or "").strip().lower(), phone=str(p.get("phone") or "").strip())
        extra = {k: str(v) for k, v in (p.get("extra") or {}).items() if isinstance(k, str) and str(v).strip()} if isinstance(p.get("extra"), dict) else {}
        lead.extra = {**extra, "source": "Facebook or Instagram lead ad"}
        leads.append(lead)
    try:
        out = CT.save(_folder(), leads, via="list", list_name=list_name or "Lead ads")
    except STORE.StoreError as why:
        raise ValueError(str(why)) from why
    return {"added": int(out.get("added", 0)), "updated": int(out.get("updated", 0)), "skipped": max(0, len(leads) - int(out.get("added", 0)) - int(out.get("updated", 0)) - int(out.get("tagged", 0)))}

