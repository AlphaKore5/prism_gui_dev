"""Settings → Cash on delivery: cancel an order nobody confirmed.

You send your COD confirmation template (Confirm / Cancel / Pay online). If the customer sends nothing at all in the hours you choose, Prism cancels the order: the contact is marked
CODStatus = cancelled and tagged cod-auto-cancelled, your store is told if you gave its cancel address, and the chat says so. Any message from the customer, even an unrelated one, stops the
clock: a person should read that. Off until you switch it on.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.settings import _COLUMN, _scrolled
from widgets import controls as C


def state_words(state: str) -> str:
    return {"pending": i18n.t("Waiting"), "replied": i18n.t("Customer answered"), "auto_cancelled": i18n.t("Cancelled: no reply")}.get(state, state or "")


class CodSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        card, cc = ui.card(i18n.t("Cancel unconfirmed COD orders"), i18n.t("When a customer does not answer your COD confirmation message, cancel the order after a while."), width=_COLUMN)
        self.enabled = QCheckBox(i18n.t("Cancel a COD order when the customer says nothing"))
        cc.addWidget(self.enabled)
        self.hours = QSpinBox()
        self.hours.setRange(1, 168)
        self.hours.setMinimumHeight(38)
        self.hours.setSuffix(i18n.t(" hours"))
        cc.addWidget(ui.field(i18n.t("Wait for"), self.hours, i18n.t("From the moment the confirmation message is sent. 1 hour to a week.")))
        self.template = QLineEdit()
        self.template.setMinimumHeight(38)
        cc.addWidget(ui.field(i18n.t("Your COD confirmation template"), self.template, i18n.t("The template's name, as in Templates. The ready-made one is cod_confirm_request.")))
        self.url = QLineEdit()
        self.url.setMinimumHeight(38)
        self.url.setPlaceholderText("https://your-store.example.in/cancel-order")
        cc.addWidget(ui.field(i18n.t("Tell my store (optional)"), self.url, i18n.t("Prism sends the customer's phone number and the reason to this address. It must start with https://.")))
        row = QHBoxLayout()
        self.save_btn = C.button(i18n.t("Save"), "primary", on_click=self.save)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)
        card, rc = ui.card(i18n.t("Recent confirmations"), "", width=_COLUMN)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(theme.SPACE_2)
        rc.addLayout(self.recent_box)
        self.empty = C.label(i18n.t("No COD confirmation has been sent since this was switched on."), level="SUPPORT", colour=theme.NEUTRAL[600])
        rc.addWidget(self.empty)
        col.addWidget(card)
        card, nc = ui.card(i18n.t("Good to know"), "", width=_COLUMN)
        for line in (i18n.t("The customer is not sent anything when an order is cancelled this way: WhatsApp only lets you message them after 24 hours with an approved template."),
                     i18n.t("A customer who taps Confirm, Cancel or Pay online, or writes anything, stops the clock."),
                     i18n.t("Orders already waiting when you switch this off are left alone.")):
            nc.addWidget(C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        col.addWidget(card)
        col.addStretch(1)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "cod/settings_get", {}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def deactivate(self):
        pass

    def _loaded(self, reply: dict):
        s = reply.get("settings") or {}
        self.enabled.setChecked(bool(s.get("enabled")))
        self.hours.setValue(int(s.get("cancel_after_h") or 24))
        self.template.setText(s.get("template_name") or "cod_confirm_request")
        self.url.setText(s.get("cancel_url") or "")
        rows = list(reply.get("recent") or [])
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for r in rows:
            who = r.get("contact_name") or r.get("contact_phone") or i18n.t("Unknown")
            self.recent_box.addWidget(C.label("%s  ·  %s  ·  %s" % (short_time(r.get("sent_at") or ""), who, state_words(r.get("state"))), level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        self.empty.setVisible(not rows)

    def settings(self) -> dict:
        return {"enabled": self.enabled.isChecked(), "cancel_after_h": self.hours.value(), "template_name": self.template.text().strip(), "cancel_url": self.url.text().strip()}

    def save(self):
        self.save_btn.setEnabled(False)
        ui.call(self, "cod/settings_save", {"settings": self.settings()}, done=self._saved, failed=lambda m, _d: self._save_failed(m))

    def _saved(self, _reply: dict):
        self.save_btn.setEnabled(True)
        self.note.ok(i18n.t("Saved."))

    def _save_failed(self, message: str):
        self.save_btn.setEnabled(True)
        self.note.error(message)
