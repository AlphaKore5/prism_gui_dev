"""What Email will do for another add-on.

Inquiry sends quotes, chasers and PO confirmations, and today does it by
reaching for the mailer itself. Routing that through SEND_MAIL is what lets
Email move into addons/email/ without Inquiry following it.

Note what did NOT change when Email's dialog moved from dialogs/ into this
package: the intent name, and therefore every caller. A contract names where
the work happens today and is the only thing that has to be edited when the
work moves. That is the property being bought.
"""
from __future__ import annotations

import core_bridge as CB


def compose_with_files(parent, cfg: dict, paths, mode: str = "one") -> None:
    """Open the composer with these files attached.

    Plain paths in. `mode` is Email's own vocabulary ("one" for a single
    message, the batch modes for a mail-out) and defaults to the safe one,
    so a caller that does not know about modes cannot accidentally start a
    bulk send.
    """
    files = CB.get_files()
    attachments = []
    for path in paths or ():
        try:
            attachments.append(files.attach(path))
        except Exception:                               # noqa: BLE001
            continue

    from addons.email.dialog import EmailComposeDialog
    EmailComposeDialog(cfg, attachments, parent, mode=mode).exec()


def report_numbers(cfg: dict, days: int = 30, today=None) -> dict:
    """The last `days` days of e-mail sent from this computer as one plain section (report_kit.py), for the Analytics screen, asked for by the
    intent names.REPORT_MAILING. Read from the sent record (~/Prism Email/sent.json) that Email and Leads both write, so it counts every way of
    sending. The record says who got what and what failed; it does not know who opened or answered a mail (Leads keeps replies), so none of that is
    claimed here. Cheap and local: no network."""
    import i18n
    import report_kit as RK
    import send_ledger

    start, end, prev_start, prev_end = RK.windows(days, today)
    title = i18n.t("Email")
    entries = [e for e in send_ledger.load(cfg or {}) if isinstance(e, dict)]

    def within(a, b) -> list:
        return [e for e in entries if (d := RK.day_of(e.get("date"))) is not None and a <= d <= b]

    def sent_of(e) -> list:
        return [str(x).strip().lower() for x in (e.get("sent") or []) if str(x).strip()]

    def failed_of(e) -> list:
        return [f for f in (e.get("failed") or []) if f]

    now, before = within(start, end), within(prev_start, prev_end)
    n_days = max(1, int(days or 1))
    if not now:
        return RK.empty(title, i18n.t("No e-mail was sent in these {n} days.").format(n=n_days))

    sent = sum(len(sent_of(e)) for e in now)
    failed = sum(len(failed_of(e)) for e in now)
    sent_before = sum(len(sent_of(e)) for e in before)
    failed_before = sum(len(failed_of(e)) for e in before)
    people = {a for e in now for a in sent_of(e)}
    people_before = {a for e in before for a in sent_of(e)}
    senders = {(e.get("from") or "").strip().lower() for e in now if (e.get("from") or "").strip()}
    kpis = [
        RK.kpi(i18n.t("E-mails sent"), RK.count_text(sent), i18n.t("in {n} mailings").format(n=RK.count_text(len(now))), icon="send",
               delta=RK.change(sent, sent_before)),
        RK.kpi(i18n.t("People reached"), RK.count_text(len(people)), i18n.t("different addresses"), icon="user",
               delta=RK.change(len(people), len(people_before))),
        RK.kpi(i18n.t("Did not go through"), RK.count_text(failed), i18n.t("{p}% of what was tried").format(p=round(RK.share(failed, sent + failed))),
               icon="alert", delta=RK.change(failed, failed_before), good="down"),
        RK.kpi(i18n.t("Sent from"), RK.count_text(len(senders)), i18n.t("mailboxes used"), icon="mail"),
    ]

    for k, key, raw in zip(kpis, ("sent", "reached", "failed", "senders"), (sent, len(people), failed, len(senders))):
        k["key"], k["raw"] = key, float(raw)
    per_day = {d: [0, 0] for d in RK.each_day(start, end)}
    for e in now:
        d = RK.day_of(e.get("date"))
        per_day[d][0] += len(sent_of(e)) + len(failed_of(e))
        per_day[d][1] += len(sent_of(e))
    days_list = sorted(per_day)
    chart = RK.chart(i18n.t("E-mails by day"), i18n.t("Grey is what was tried; the darker part is what went out."),
                     [RK.short_day(d) for d in days_list], [per_day[d][0] for d in days_list], [per_day[d][1] for d in days_list],
                     (i18n.t("Tried"), i18n.t("Sent")))

    def grouped(key_of) -> list:
        rows: dict = {}
        for e in now:
            k = key_of(e) or "—"
            r = rows.setdefault(k, [0, 0, 0])
            r[0] += len(sent_of(e))
            r[1] += len(failed_of(e))
            r[2] += 1
        return sorted(([k, RK.count_text(v[0]), RK.count_text(v[1]), RK.count_text(v[2])] for k, v in rows.items()),
                      key=lambda r: -int(r[1].replace(",", "")))[:8]

    head = [i18n.t("Sent"), i18n.t("Did not go through"), i18n.t("Mailings")]
    by_sender = RK.table(i18n.t("By mailbox"), [i18n.t("Mailbox")] + head, grouped(lambda e: (e.get("from") or "").strip().lower()))
    by_list = RK.table(i18n.t("By list"), [i18n.t("List")] + head, grouped(lambda e: (e.get("list_name") or "").strip()),
                       sub=i18n.t("Which list each mailing went to."))
    latest = RK.table(i18n.t("Latest mailings"), [i18n.t("Date"), i18n.t("Subject"), i18n.t("Sent"), i18n.t("Did not go through")],
                      [[e.get("date", ""), (e.get("subject") or "")[:70], RK.count_text(len(sent_of(e))), RK.count_text(len(failed_of(e)))] for e in now[:8]])

    notes = []
    if RK.share(failed, sent + failed) >= 5:
        notes.append(i18n.t("{p}% of the e-mails did not go through. Clean the list (the list check in Email) before the next mailing.").format(
            p=round(RK.share(failed, sent + failed))))
    last = max((RK.day_of(e.get("date")) for e in now), default=None)
    if last is not None and (end - last).days >= 7:
        notes.append(i18n.t("Nothing has gone out for {n} days.").format(n=(end - last).days))
    busiest = max(per_day.items(), key=lambda kv: kv[1][1])
    if busiest[1][1]:
        notes.append(i18n.t("The busiest day was {d}, with {n} e-mails sent.").format(d=RK.short_day(busiest[0]), n=RK.count_text(busiest[1][1])))
    return RK.section(title, kpis=kpis, chart=chart, tables=[latest, by_sender, by_list], notes=notes)
