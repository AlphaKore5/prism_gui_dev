"""E-mail outreach on Prism Today: what has gone out, and the deadline
reminders that need a look.

Read only. A message to a list is composed and sent from the E-mail screen,
where the list and the words are seen first; nothing here sends.
"""
from __future__ import annotations

import datetime as dt
from datetime import date

import i18n
import send_ledger
from addons.email import reminders, sent_log
from agentkit.pages import Figure, Line, Page, PageSpec

SHOWN = 8


def _when(entry: dict) -> str:
    return " ".join(x for x in (entry.get("date", ""), entry.get("time", "")) if x)


class EmailAgent:
    pages = (PageSpec("email", "E-mail outreach", "E-mail",
                      ("email", "emails", "mail", "mails", "outreach", "campaign", "sent mails")),)

    def asks(self) -> dict:
        return {"email": i18n.t("What mails went out?")}

    def page(self, cfg: dict, key: str, today: date) -> Page:
        title, does = i18n.t("E-mail outreach"), i18n.t("What has gone out, and reminders that need a look.")
        problem = ""
        try:
            people = reminders.load(cfg)["people"]
        except reminders.StoreError as e:
            people, problem = [], i18n.t("I could not read your reminder list: {why}").replace("{why}", str(e))
        needs = tuple(
            Line(i18n.t("A reminder to {who} did not go").replace("{who}", p.get("name") or p.get("email", "")),
                 p.get("error", "") or i18n.t("Open E-mail to try again."))
            for p in people if p.get("state") == reminders.FAILED and not p.get("done"))
        needs += tuple(
            Line(i18n.t("Check whether the reminder to {who} went").replace("{who}", p.get("name") or p.get("email", "")),
                 i18n.t("It was being sent when Prism closed."))
            for p in people if p.get("state") == reminders.CHECK and not p.get("done"))
        entries = sent_log.load(cfg)
        waiting = [p for p in people if p.get("state") == reminders.WAITING and not p.get("done")]
        figures = (Figure(i18n.t("Sent today"), str(send_ledger.sent_today(cfg))),
                   Figure(i18n.t("Reminders waiting"), str(len(waiting))),
                   Figure(i18n.t("Mails sent in all"), str(len(entries))))
        rows = tuple(Line((e.get("subject") or i18n.t("(no subject)")) + " · " + sent_log.describe_to(e),
                          sent_log.describe_result(e)) for e in entries[:SHOWN])
        done = tuple(Line(e.get("subject") or i18n.t("(no subject)"), _when(e)) for e in entries[:3])
        if not problem and not entries and not people:
            problem = i18n.t("Nothing has been sent from here yet.")
        return Page(title, does, needs, figures, i18n.t("Sent lately"), rows, done, problem)

    def records(self, cfg: dict, today: date) -> list:
        return []


AGENT = EmailAgent()
