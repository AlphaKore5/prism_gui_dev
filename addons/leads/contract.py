"""What Leads & Outreach does for another add-on: keep a deal on the sales pipeline.

WhatsApp used to have no idea what a deal was, and building a second pipeline there would have meant two boards that disagree. Instead it asks, by intent
(addons/names.py TRACK_DEAL), and this answers with plain data: nothing Qt, nothing of Leads' own objects. If this build has no Leads, nothing offers the intent
and WhatsApp simply does not draw the button.

    track_deal(cfg, "stages")                       -> {"stages": ["Qualified", "Proposal", ...]}
    track_deal(cfg, "add", title=..., company=..., value=..., stage=..., next_step=..., person=..., email=...)
                                                    -> {"id": ..., "title": ..., "stage": ..., "value": ...}
    track_deal(cfg, "for", email=..., person=...)   -> {"deals": [{"id", "title", "stage", "value", "next_step"}, ...]}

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
