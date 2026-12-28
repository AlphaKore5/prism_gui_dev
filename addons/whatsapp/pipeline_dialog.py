"""Add a chat to the sales pipeline (docs/WHATSAPP_COMPETITOR_GAP.md G10).

Wati, Gallabox and respond.io keep a pipeline beside the chat. Prism already has one, in Leads & Outreach (the Deals board), so this does not build another: it asks
whoever offers the TRACK_DEAL intent to put a deal on that board, and asks it which deals this person already has. If this build has no Leads, the button is not drawn.
"""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QLineEdit

import i18n
from addons import names, registry
from addons.whatsapp import ui
from dialogs.base import PrismDialog


def handler():
    """The function that keeps deals, or None when no add-on in this build offers it."""
    owner, dotted = registry.offering(names.TRACK_DEAL)
    return registry.resolve(dotted) if owner is not None and dotted else None


def available() -> bool:
    return registry.offering(names.TRACK_DEAL)[0] is not None


def deals_for(cfg: dict, contact: dict) -> list:
    """What this person is already on the pipeline for. Never raises: a pipeline that cannot be read just shows nothing."""
    fn = handler()
    if fn is None:
        return []
    try:
        return list(fn(cfg, "for", email=contact.get("email") or "", person=contact.get("name") or "").get("deals") or [])
    except Exception:                                                   # noqa: BLE001
        return []


class PipelineDialog(PrismDialog):
    def __init__(self, cfg: dict, contact: dict, parent=None):
        who = contact.get("name") or contact.get("phone") or i18n.t("this customer")
        super().__init__(i18n.t("Add to the sales pipeline"), i18n.t("It appears on the Deals board in Leads & Outreach."), icon="chart", parent=parent)
        self.cfg, self.contact, self.saved = cfg, contact, None
        fn = handler()
        stages = list((fn(cfg, "stages") or {}).get("stages") or []) if fn else []
        self.title = QLineEdit(i18n.t("Order: {who}").format(who=who))
        self.title.setMinimumHeight(38)
        self.title.setMaxLength(120)
        self.body.addWidget(ui.field(i18n.t("Deal"), self.title))
        self.value = QLineEdit()
        self.value.setMinimumHeight(38)
        self.value.setPlaceholderText(i18n.t("Rupees, if you know it"))
        self.body.addWidget(ui.field(i18n.t("Worth"), self.value))
        self.stage = QComboBox()
        self.stage.setMinimumHeight(38)
        for st in stages:
            self.stage.addItem(st, st)
        self.body.addWidget(ui.field(i18n.t("Stage"), self.stage))
        self.next = QLineEdit()
        self.next.setMinimumHeight(38)
        self.next.setMaxLength(120)
        self.next.setPlaceholderText(i18n.t("For example: call on Thursday"))
        self.body.addWidget(ui.field(i18n.t("Next step"), self.next))
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Add"), "primary", on_click=self.save))
        self.resize(460, 420)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def save(self):
        fn = handler()
        if fn is None:
            self.note.error(i18n.t("The sales pipeline is not part of this Prism."))
            return
        text = (self.value.text() or "").replace(",", "").replace("₹", "").strip()
        try:
            amount = float(text) if text else 0
        except ValueError:
            self.note.error(i18n.t("Write the worth as a number, like 42000."))
            return
        try:
            self.saved = fn(self.cfg, "add", title=self.title.text(), company=self.contact.get("company") or "", value=amount,
                            stage=self.stage.currentData() or "", next_step=self.next.text(), person=self.contact.get("name") or "",
                            email=self.contact.get("email") or "")
        except ValueError as why:
            self.note.error(str(why))
            return
        self.accept()
