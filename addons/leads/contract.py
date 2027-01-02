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



def report_numbers(cfg: dict, days: int = 30, today=None) -> dict:
    """The last `days` days of this sales workspace as one plain section (report_kit.py), for the Analytics screen, asked for by the intent
    names.REPORT_PROSPECTING. Everything is read off what Prism stored (the saved contacts' history and the deals, through stats.py, the same
    figures as the Stats tab), once for the range and once for the same-length range before it, so each figure can say how it moved. Local and
    quick: no network. A figure with nothing behind it reads "—", never a confident zero."""
    from datetime import date

    import i18n
    import report_kit as RK
    from addons.leads import contacts as CT, stats as ST

    today = today or date.today()
    n_days = max(1, int(days or 1))
    start, end, prev_start, prev_end = RK.windows(n_days, today)
    folder = _folder()
    people = CT.list_contacts(folder)
    deals = DL.list_deals(folder)
    title = i18n.t("Leads")
    now = ST.compute(people, deals, today, n_days)
    before = ST.compute(people, deals, prev_end, n_days)
    if now.is_empty() and not people and not deals:
        return RK.empty(title, i18n.t("No one is saved in Leads yet, and there are no deals."))

    def rate(stats) -> str:
        return "—" if stats.reply_rate is None else RK.percent_text(100 * stats.reply_rate)

    have_before = before.reply_rate is not None
    kpis = [
        RK.kpi(i18n.t("People contacted"), RK.count_text(now.contacted), i18n.t("got at least one e-mail"), icon="send", delta=RK.change(now.contacted, before.contacted)),
        RK.kpi(i18n.t("Replied"), RK.count_text(now.replied), i18n.t("reply rate {r}").format(r=rate(now)), icon="inbox", delta=RK.change(now.replied, before.replied)),
        RK.kpi(i18n.t("Interested"), RK.count_text(now.interested), i18n.t("of those contacted"), icon="check", delta=RK.change(now.interested, before.interested)),
        RK.kpi(i18n.t("Deals started"), RK.count_text(now.deals), i18n.t("{n} won, {m} lost").format(n=RK.count_text(now.won), m=RK.count_text(now.lost)), icon="chart",
               delta=RK.change(now.deals, before.deals)),
        RK.kpi(i18n.t("Reply rate"), rate(now), "" if now.median_reply_days is None else i18n.t("half reply within {d} days").format(d=round(now.median_reply_days, 1)),
               icon="chat", delta=RK.points(100 * (now.reply_rate or 0), 100 * (before.reply_rate or 0), have_before and now.reply_rate is not None), unit="pts"),
        RK.kpi(i18n.t("Open pipeline"), DL.inr(now.open_pipeline), i18n.t("in deals still open"), icon="chart", delta=None),
    ]

    for k, key, raw in zip(kpis, ("contacted", "replied", "interested", "deals", "reply_rate", "pipeline"),
                           (now.contacted, now.replied, now.interested, now.deals, None if now.reply_rate is None else 100 * now.reply_rate, now.open_pipeline)):
        k["key"], k["raw"] = key, None if raw is None else float(raw)
    sent_on, replied_on = {}, {}
    for c in people:
        history = list(getattr(c, "history", None) or ())
        for d in {RK.day_of(h.get("at")) for h in history if h.get("kind") == "sent"}:
            if d is not None and start <= d <= end:
                sent_on[d] = sent_on.get(d, 0) + 1
        for h in history:
            if h.get("kind") == "stage" and str(h.get("text", "")).split("→")[-1].strip() in ("Replied", "Interested"):
                d = RK.day_of(h.get("at"))
                if d is not None and start <= d <= end:
                    replied_on[d] = replied_on.get(d, 0) + 1
    span = RK.each_day(start, end)
    chart = RK.chart(i18n.t("Reach and replies by day"), i18n.t("Grey is people e-mailed; the darker part is people who answered that day."),
                     [RK.short_day(d) for d in span], [sent_on.get(d, 0) for d in span], [min(replied_on.get(d, 0), sent_on.get(d, 0)) for d in span],
                     (i18n.t("Contacted"), i18n.t("Replied"))) if sent_on else None

    stages = {}
    for c in people:
        stages[c.stage] = stages.get(c.stage, 0) + 1
    order = [s for s in CT.STAGES if s in stages] + sorted(s for s in stages if s not in CT.STAGES)
    contacts_t = RK.table(i18n.t("Saved people by stage"), [i18n.t("Stage"), i18n.t("People")], [[s, RK.count_text(stages[s])] for s in order],
                          empty=i18n.t("No one is saved yet."))
    board = DL.by_stage(deals)
    deals_t = RK.table(i18n.t("Where the deals stand"), [i18n.t("Stage"), i18n.t("Deals"), i18n.t("Value")],
                       [[s, RK.count_text(len(board[s])), DL.inr(DL.total(board[s]))] for s in DL.STAGES + (DL.WON,) if board[s]],
                       empty=i18n.t("No deals yet."))
    lost_t = RK.table(i18n.t("Why deals were lost"), [i18n.t("Reason"), i18n.t("Deals")],
                      [[r, RK.count_text(n)] for r, n in sorted(now.lost_reasons.items(), key=lambda kv: -kv[1])], empty=i18n.t("No deal was lost in this range."))
    tables = [deals_t, contacts_t, lost_t]

    notes = []
    if have_before and now.reply_rate is not None and before.reply_rate - now.reply_rate >= 0.05:
        notes.append(i18n.t("The reply rate is down {n} points on the {d} days before. Look at the list and the wording of the latest mailings.").format(
            n=round(100 * (before.reply_rate - now.reply_rate)), d=n_days))
    stalled = sum(1 for d in deals if d.is_open() and DL.stalled_days(d, today))
    if stalled:
        notes.append(i18n.t("{n} open deals have not moved in {d} days or more.").format(n=RK.count_text(stalled), d=DL.STALL_DAYS))
    month = None
    try:
        from prospector import gateway
        month = gateway.month()
    except Exception:                                             # noqa: BLE001 — usage is a bonus
        month = None
    if month:
        used = [(i18n.t("E-mails"), month.get("emails_used"), month.get("emails_limit")), (i18n.t("Numbers"), month.get("numbers_used"), month.get("numbers_limit"))]
        tables.append(RK.table(i18n.t("This month's limits"), [i18n.t("What"), i18n.t("Used"), i18n.t("Limit"), i18n.t("Left")],
                               [[n, RK.count_text(u), RK.count_text(lim), RK.count_text(max(0, RK.number(lim) - RK.number(u)))] for n, u, lim in used],
                               sub=i18n.t("Resets {d}.").format(d=month.get("resets_label") or "—")))
        for n, u, lim in used:
            if RK.share(u, lim) >= 80:
                notes.append(i18n.t("{what} used this month: {p}% of the limit.").format(what=n, p=round(RK.share(u, lim))))
    if now.is_empty():
        notes.insert(0, i18n.t("Nothing was sent and no deal moved in these {d} days.").format(d=n_days))
    return RK.section(title, kpis=kpis, chart=chart, tables=tables, notes=notes)
