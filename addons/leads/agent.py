"""Leads on Prism Today: who needs a follow-up, and how the deals stand.

Read only. It sends nothing and spends nothing: revealing an e-mail address or
a phone number costs credits, so it is done on the Leads screen, where the cost
is shown first. Every saved person and deal is read from the same files that
screen writes.
"""
from __future__ import annotations

import hashlib
from datetime import date

import i18n
import paths
from addons.leads import contacts as CT
from addons.leads import deals as DL
from addons.leads import due_today
from agentkit.pages import Figure, Line, Page, PageSpec, Record

# More lines than this on the first screen would be a to-do list nobody reads.
MOST_DUE = 5


def folder() -> str:
    return paths.user_dir("leads", "contacts")


def contact_id(contact) -> str:
    lead = contact.lead
    return "lead:" + hashlib.sha1(f"{lead.name}|{lead.company}|{lead.email}".encode()).hexdigest()[:10]


def rupees(value) -> str:
    """Rs. 4.2L: the rupee sign is missing from some fonts."""
    return DL.inr(value).replace("₹", "Rs. ")


def _what(item) -> str:
    return item.name + (" · " + item.company if item.company else "")


class LeadsAgent:
    pages = (PageSpec("leads", "Leads and deals", "Leads",
                      ("lead", "leads", "deal", "deals", "follow up", "pipeline", "prospects")),)

    def asks(self) -> dict:
        return {"leads": i18n.t("Who should I follow up?")}

    def _read(self) -> tuple[list, list]:
        where = folder()
        return CT.list_contacts(where), DL.list_deals(where)

    def page(self, cfg: dict, key: str, today: date) -> Page:
        title, does = i18n.t("Leads and deals"), i18n.t("Who needs a follow-up, and how your deals stand.")
        people, deals = self._read()
        if not people and not deals:
            return Page(title, does, problem=i18n.t(
                "No saved leads yet. Find people on the Leads screen and save the ones you want."))
        due = due_today.due_items(people, today, deals=[d for d in deals if d.is_open()])
        needs = tuple(Line(_what(i), f"{i.pill} · {i.subline}",
                           contact_id(i.contact) if i.contact is not None else "deal:" + i.deal.id)
                      for i in due[:MOST_DUE])
        open_deals = [d for d in deals if d.is_open()]
        figures = (Figure(i18n.t("Due today"), str(len(due))),
                   Figure(i18n.t("People saved"), str(len(people))),
                   Figure(i18n.t("Open deals"), f"{len(open_deals)} · {rupees(DL.open_pipeline(deals))}"))
        rows = tuple(Line(d.title + (" · " + d.company if d.company else ""),
                          f"{d.stage} · {rupees(d.value)}", "deal:" + d.id)
                     for d in sorted(open_deals, key=lambda d: d.moved_at, reverse=True)[:8])
        return Page(title, does, needs, figures, i18n.t("Open deals"), rows)

    def records(self, cfg: dict, today: date) -> list:
        people, deals = self._read()
        found = []
        for c in people:
            lead = c.lead
            facts = ((i18n.t("Company"), lead.company), (i18n.t("Title"), lead.title), (i18n.t("Email"), lead.email),
                     (i18n.t("Phone"), lead.phone), (i18n.t("Stage"), c.stage))
            found.append(Record(contact_id(c), i18n.t("Lead"), lead.name or i18n.t("(no name)"), lead.company,
                                tuple((a, b) for a, b in facts if b), who=lead.name))
        for d in deals:
            facts = ((i18n.t("Company"), d.company), (i18n.t("Stage"), d.stage), (i18n.t("Worth"), rupees(d.value)),
                     (i18n.t("Next step"), d.next_step), (i18n.t("Lost because"), d.lost_reason))
            found.append(Record("deal:" + d.id, i18n.t("Deal"), d.title, d.company,
                                tuple((a, b) for a, b in facts if b), who=d.company))
        return found


AGENT = LeadsAgent()
