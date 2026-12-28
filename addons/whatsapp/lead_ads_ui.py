"""Lead ads (docs/WHATSAPP_COMPETITOR_GAP.md): people who filled in a Facebook or Instagram lead form arrive in Prism, and are saved in Leads & Outreach.

The service keeps each submission (prism-wa lead_ads.py). This screen reads the new ones and hands them, by intent (names.ADD_LEADS), to whoever offers to save leads: Leads & Outreach.
If this build has no Leads, nothing offers the intent and the leads are only listed here. Nobody is messaged: a form answer is not consent to be sent a WhatsApp message.
"""
from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

import i18n
import theme
from addons import names, registry
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from dialogs.base import PrismDialog
from widgets import controls as C

LIST_NAME = "Lead ads"


def adder():
    """The function that saves leads, or None when no add-on in this build offers it."""
    owner, dotted = registry.offering(names.ADD_LEADS)
    return registry.resolve(dotted) if owner is not None and dotted else None


def available() -> bool:
    return registry.offering(names.ADD_LEADS)[0] is not None


def people_of(leads: list) -> list:
    return [{"name": l.get("name") or "", "email": l.get("email") or "", "phone": l.get("phone") or "", "company": l.get("company") or "", "title": l.get("title") or "",
             "extra": {**(l.get("fields") or {}), "ad": l.get("ad_name") or "", "campaign": l.get("campaign_name") or "", "city": l.get("city") or ""}} for l in leads]


def save_to_leads(cfg: dict, leads: list) -> dict:
    """Hand these leads to Leads & Outreach. -> {"added", "updated", "skipped"}; raises ValueError in words when they cannot be saved; RuntimeError when no add-on saves leads."""
    fn = adder()
    if fn is None:
        raise RuntimeError("This build has no Leads & Outreach to save them in.")
    return fn(cfg, people=people_of(leads), list_name=LIST_NAME)


def summary(result: dict) -> str:
    return i18n.t("{a} saved as new leads, {u} already there.").format(a=result.get("added", 0), u=result.get("updated", 0))


class LeadAdsDialog(PrismDialog):
    """The forms people filled in. 'Save to Leads' sends the new ones to Leads & Outreach; 'Dismiss' hides them."""

    def __init__(self, cfg: dict, parent=None):
        super().__init__(i18n.t("Leads from your ads"), i18n.t("People who filled in a Facebook or Instagram lead form."), icon="user", parent=parent, scrollable=True)
        self.cfg, self.leads = cfg, []
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(theme.SPACE_2)
        host = QWidget()
        host.setLayout(self.list_box)
        self.body.addWidget(host)
        self.empty = C.label(i18n.t("No one has filled in a lead form yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        self.body.addWidget(self.empty)
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Close"), on_click=self.reject))
        self.dismiss_btn = self.button(i18n.t("Dismiss new"), on_click=self.dismiss)
        self.footer.add_secondary(self.dismiss_btn)
        self.save_btn = self.button(i18n.t("Save new to Leads"), "primary", on_click=self.save)
        self.footer.set_primary(self.save_btn)
        self.save_btn.setVisible(available())
        self.resize(600, 520)
        ui.call(self, "lead_ads/list", {"state": "all", "limit": 100}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def _loaded(self, reply: dict):
        self.leads = list(reply.get("leads") or [])
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for l in self.leads:
            who = l.get("name") or l.get("email") or l.get("phone") or i18n.t("Unknown")
            bits = [x for x in (l.get("email"), l.get("phone"), l.get("company"), l.get("city")) if x]
            state = {"new": i18n.t("New"), "imported": i18n.t("Saved"), "dismissed": i18n.t("Dismissed")}.get(l.get("state"), "")
            line = "%s  ·  %s  ·  %s%s" % (short_time(l.get("created_at") or ""), who, state, ("\n" + "  ·  ".join(bits)) if bits else "")
            lab = C.label(line, level="SUPPORT", colour=theme.NEUTRAL[700] if l.get("state") == "new" else theme.NEUTRAL[500], wrap=True)
            if l.get("ad_name"):
                lab.setToolTip(i18n.t("From the ad “{a}”").format(a=l["ad_name"]))
            self.list_box.addWidget(lab)
        self.empty.setVisible(not self.leads)
        fresh = [l for l in self.leads if l.get("state") == "new"]
        self.save_btn.setEnabled(bool(fresh))
        self.dismiss_btn.setEnabled(bool(fresh))

    def _fresh(self) -> list:
        return [l for l in self.leads if l.get("state") == "new"]

    def save(self):
        fresh = self._fresh()
        try:
            result = save_to_leads(self.cfg, fresh)
        except (ValueError, RuntimeError) as why:
            self.note.error(str(why))
            return
        ui.call(self, "lead_ads/mark", {"ids": [l["id"] for l in fresh], "state": "imported"}, done=lambda _r: (self.note.ok(summary(result)), self._reload()), failed=lambda m, _d: self.note.error(m))

    def dismiss(self):
        fresh = self._fresh()
        ui.call(self, "lead_ads/mark", {"ids": [l["id"] for l in fresh], "state": "dismissed"}, done=lambda _r: self._reload(), failed=lambda m, _d: self.note.error(m))

    def _reload(self):
        ui.call(self, "lead_ads/list", {"state": "all", "limit": 100}, done=self._loaded, failed=lambda m, _d: self.note.error(m))
