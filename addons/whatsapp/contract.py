"""What WhatsApp will do for another add-on, and the only way in from outside.

Email inquiry automation asks for the intent names.CHAT_ENQUIRIES and gets plain data back, so a customer's WhatsApp enquiry can become a row in the inquiry
register (docs/INQUIRY_COMPETITOR_GAP.md, G1). Nothing here is a Qt object or an engine object, and nothing is sent: it only READS conversations through the licence
server, exactly as the WhatsApp inbox does. The caller runs it off the GUI thread (it makes network calls).

    chat_enquiries(cfg, "list")                 → [{"ref", "name", "phone", "last_text", "last_at", "last_direction"}, …] newest first
    chat_enquiries(cfg, "thread", ref="<id>")   → [{"direction": "in"|"out", "text", "at"}, …] oldest first
"""
from __future__ import annotations

LIST_LIMIT = 60


def chat_enquiries(cfg: dict, action: str = "list", **kw):
    from addons.whatsapp import license_client
    if action == "thread":
        ref = str(kw.get("ref") or "")
        if not ref:
            return []
        out = []
        for message in license_client.get_thread(ref) or []:
            text = str(message.get("text") or "").strip()
            if not text:
                continue
            out.append({"direction": "in" if str(message.get("direction") or "") == "in" else "out",
                        "text": text, "at": str(message.get("created_at") or "")})
        out.sort(key=lambda m: m["at"])
        return out
    rows = []
    for conv in license_client.list_conversations() or []:
        rows.append({"ref": str(conv.get("id") or ""), "name": str(conv.get("contact_name") or "").strip(),
                     "phone": str(conv.get("contact_phone") or "").strip(), "last_text": str(conv.get("last_text") or "").strip(),
                     "last_at": str(conv.get("last_active_at") or ""), "last_direction": str(conv.get("last_direction") or "")})
    rows = [r for r in rows if r["ref"]]
    rows.sort(key=lambda r: r["last_at"], reverse=True)
    return rows[:LIST_LIMIT]
