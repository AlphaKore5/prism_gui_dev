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


def report_numbers(cfg: dict, days: int = 30, today=None) -> dict:
    """The last `days` days of this WhatsApp number as one plain section (report_kit.py), for the Analytics screen, asked for by the intent
    names.REPORT_MESSAGING. It reads `reports/dashboard` through the licence server exactly as this add-on's own Analytics tab does, once for the
    range and once for the same-length range before it, so each figure can say how it moved. The caller runs it off the GUI thread (it makes
    network calls). A range that cannot be read raises, in words; an earlier range that cannot be read only means no "moved by" figures."""
    import i18n
    import report_kit as RK
    from addons.whatsapp import license_client

    start, end, prev_start, prev_end = RK.windows(days, today)

    def fetch(a, b) -> dict:
        return license_client.platform("reports/dashboard", since=RK.stamp(a), until=RK.stamp(b, end_of_day=True)) or {}

    now = fetch(start, end)
    try:
        before = fetch(prev_start, prev_end)
    except Exception:                                             # noqa: BLE001 — the earlier range is a bonus
        before = {}
    t = (now.get("overview") or {}).get("totals") or {}
    p = (before.get("overview") or {}).get("totals") or {}
    have_before = bool(p.get("sent") or p.get("received") or p.get("new_chats"))
    title = i18n.t("WhatsApp")
    if not (t.get("sent") or t.get("received") or t.get("new_chats")):
        return RK.empty(title, i18n.t("No WhatsApp message went out or came in during these {n} days.").format(n=max(1, int(days or 1))))

    spend = ((now.get("usage") or {}).get("totals") or {})
    spend_before = ((before.get("usage") or {}).get("totals") or {})
    kpis = [
        RK.kpi(i18n.t("Messages sent"), RK.count_text(t.get("sent")), i18n.t("{n} failed").format(n=RK.count_text(t.get("failed"))),
               icon="send", delta=RK.change(t.get("sent"), p.get("sent"))),
        RK.kpi(i18n.t("Delivered"), RK.percent_text(t.get("delivered_rate")), i18n.t("{n} delivered").format(n=RK.count_text(t.get("delivered"))),
               icon="check", delta=RK.points(t.get("delivered_rate"), p.get("delivered_rate"), have_before), unit="pts"),
        RK.kpi(i18n.t("Read"), RK.percent_text(t.get("read_rate")), i18n.t("{n} read").format(n=RK.count_text(t.get("read"))),
               icon="eye", delta=RK.points(t.get("read_rate"), p.get("read_rate"), have_before), unit="pts"),
        RK.kpi(i18n.t("Replies received"), RK.count_text(t.get("received")), i18n.t("{n} asked for a person").format(n=RK.count_text(t.get("handoffs"))),
               icon="inbox", delta=RK.change(t.get("received"), p.get("received"))),
        RK.kpi(i18n.t("New chats"), RK.count_text(t.get("new_chats")), i18n.t("{n} new contacts").format(n=RK.count_text(t.get("new_contacts"))),
               icon="chat", delta=RK.change(t.get("new_chats"), p.get("new_chats"))),
        RK.kpi(i18n.t("Meta spend (estimate)"), RK.rupees(spend.get("cost")), i18n.t("{c} with GST").format(c=RK.rupees(spend.get("cost_with_gst"))),
               icon="chart", delta=RK.change(spend.get("cost"), spend_before.get("cost")), good=""),
    ]
    for k, key, raw in zip(kpis, ("sent", "delivered_rate", "read_rate", "received", "new_chats", "spend"),
                           (t.get("sent"), t.get("delivered_rate"), t.get("read_rate"), t.get("received"), t.get("new_chats"), spend.get("cost"))):
        k["key"], k["raw"] = key, RK.number(raw)
    rows = (now.get("overview") or {}).get("days") or []
    chart = RK.chart(i18n.t("Messages by day"), i18n.t("Grey is what you sent; the darker part is what was read."),
                     [str(d.get("day", ""))[5:] for d in rows], [d.get("sent", 0) for d in rows], [d.get("read", 0) for d in rows],
                     (i18n.t("Sent"), i18n.t("Read"))) if rows else None

    campaigns = RK.table(
        i18n.t("Latest campaigns"), [i18n.t("Campaign"), i18n.t("Sent"), i18n.t("Delivered"), i18n.t("Read"), i18n.t("Replied"), i18n.t("Clicked"), i18n.t("Spend")],
        [[c.get("name", ""), RK.count_text(c.get("sent")), RK.percent_text((c.get("rates") or {}).get("delivered")), RK.percent_text((c.get("rates") or {}).get("read")),
          RK.count_text(c.get("replied")), RK.count_text(c.get("clicked")), RK.rupees(c.get("spend"))] for c in now.get("campaigns") or []],
        empty=i18n.t("No campaign was created in this range."))
    team = RK.table(
        i18n.t("Team"), [i18n.t("Name"), i18n.t("Replies"), i18n.t("Chats"), i18n.t("Resolved"), i18n.t("Open now")],
        [[a.get("name", ""), RK.count_text(a.get("replies")), RK.count_text(a.get("chats")), RK.count_text(a.get("resolved")), RK.count_text(a.get("open_now"))]
         for a in now.get("agents") or []], sub=i18n.t("What each person did in this range."), empty=i18n.t("No one has replied in this range."))
    cost = RK.table(
        i18n.t("Where the spend goes"), [i18n.t("Category"), i18n.t("Messages"), i18n.t("Cost")],
        [[c.get("category", "").title(), RK.count_text(c.get("messages")), RK.rupees(c.get("cost"))] for c in (now.get("usage") or {}).get("by_category") or []],
        sub=i18n.t("An estimate from Meta's own pricing. Meta's invoice is the real figure."), empty=i18n.t("Nothing has been billed in this range."))

    notes = []
    if have_before and RK.number(p.get("read_rate")) - RK.number(t.get("read_rate")) >= 5:
        notes.append(i18n.t("Fewer people are reading your messages: the read rate is down {n} points on the {d} days before.").format(
            n=round(RK.number(p.get("read_rate")) - RK.number(t.get("read_rate"))), d=max(1, int(days or 1))))
    if RK.share(t.get("failed"), t.get("sent")) >= 5:
        notes.append(i18n.t("{n}% of what you sent failed. Check the numbers on that list and the template's status.").format(n=round(RK.share(t.get("failed"), t.get("sent")))))
    ot = ((now.get("optins") or {}).get("totals")) or {}
    if RK.number(ot.get("opt_out")) > RK.number(ot.get("opt_in")) and ot.get("opt_out"):
        notes.append(i18n.t("More people opted out ({a}) than opted in ({b}). Look at how often and how pushy the campaigns are.").format(
            a=RK.count_text(ot.get("opt_out")), b=RK.count_text(ot.get("opt_in"))))
    if RK.number(now.get("open_chats")) > 0:
        notes.append(i18n.t("{n} chats are open right now.").format(n=RK.count_text(now.get("open_chats"))))
    csat = now.get("csat") or {}
    if csat.get("count"):
        notes.append(i18n.t("Customers rated {avg} out of 5 across {n} chats; {pct}% gave a 4 or a 5.").format(
            avg=("%.1f" % RK.number(csat.get("average"))), n=RK.count_text(csat.get("count")), pct=round(RK.number(csat.get("happy_pct")))))
    return RK.section(title, kpis=kpis, chart=chart, tables=[campaigns, cost, team], notes=notes)
