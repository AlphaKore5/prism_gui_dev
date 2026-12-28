"""Settings → CRM: send the people who start a chat with you to HubSpot.

Paste a HubSpot private app token (HubSpot, Settings, Integrations, Private apps; allow reading and writing contacts). From then on, each NEW person who writes to you is added to HubSpot (found
by e-mail or phone first, so nobody is doubled). People who were already in Prism are not sent. The token is kept safe and is never shown again.
"""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.settings import _COLUMN, _scrolled
from widgets import controls as C


class CrmSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        card, cc = ui.card(i18n.t("HubSpot"), i18n.t("Add the people who start a chat with you to HubSpot, so your sales team sees them there."), width=_COLUMN)
        self.status = C.label("", level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
        cc.addWidget(self.status)
        self.token = QLineEdit()
        self.token.setMinimumHeight(38)
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText(i18n.t("Paste the private app token from HubSpot"))
        self.token_box = ui.field(i18n.t("Token"), self.token, i18n.t("In HubSpot: Settings, Integrations, Private apps, create one, allow contacts read and write, copy the token."))
        cc.addWidget(self.token_box)
        row = QHBoxLayout()
        self.connect_btn = C.button(i18n.t("Connect"), "primary", on_click=self.connect)
        row.addWidget(self.connect_btn)
        self.toggle_btn = C.button(i18n.t("Pause"), "secondary", on_click=self.toggle)
        row.addWidget(self.toggle_btn)
        self.disconnect_btn = C.button(i18n.t("Disconnect"), "tertiary", on_click=self.disconnect)
        row.addWidget(self.disconnect_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)
        card, nc = ui.card(i18n.t("Good to know"), "", width=_COLUMN)
        for line in (i18n.t("Only people who write to you after you connect are sent. Everyone already in Prism stays where they are."),
                     i18n.t("A person HubSpot already has (same e-mail or phone) is updated, not added twice."),
                     i18n.t("People with neither a phone number nor an e-mail address are skipped."),
                     i18n.t("Zoho and Salesforce are not connected yet: each needs an app registered under Alphakore's name first.")):
            nc.addWidget(C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        col.addWidget(card)
        col.addStretch(1)
        self._conn: dict = {}

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "crm/get", {}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def deactivate(self):
        pass

    def _loaded(self, reply: dict):
        self._conn = next((c for c in reply.get("connections") or [] if c.get("provider") == "hubspot"), {})
        on = bool(self._conn)
        self.token_box.setVisible(not on)
        self.connect_btn.setVisible(not on)
        self.toggle_btn.setVisible(on)
        self.disconnect_btn.setVisible(on)
        if not on:
            self.status.setText(i18n.t("Not connected."))
            return
        self.toggle_btn.setText(i18n.t("Pause") if self._conn.get("enabled") else i18n.t("Resume"))
        sent = int(reply.get("sent") or 0)
        words = i18n.t("Connected. {n} people sent so far.").format(n=sent) if self._conn.get("enabled") else i18n.t("Connected, but paused: nobody is being sent.")
        if self._conn.get("last_error"):
            words += "\n" + i18n.t("Last problem: {e}").format(e=self._conn["last_error"])
        elif self._conn.get("last_ok_at"):
            words += "  " + i18n.t("Last checked {t}.").format(t=short_time(self._conn["last_ok_at"]))
        self.status.setText(words)

    def connect(self):
        token = self.token.text().strip()
        if not token:
            self.note.error(i18n.t("Paste the token first."))
            return
        self.connect_btn.setEnabled(False)
        ui.call(self, "crm/connect", {"provider": "hubspot", "token": token}, done=self._connected, failed=lambda m, _d: self._failed(m))

    def _connected(self, reply: dict):
        self.connect_btn.setEnabled(True)
        self.token.clear()
        self.note.ok(i18n.t("Connected. New people who write to you will be added to HubSpot."))
        self._loaded(reply)

    def _failed(self, message: str):
        self.connect_btn.setEnabled(True)
        self.note.error(message)

    def toggle(self):
        ui.call(self, "crm/set_enabled", {"provider": "hubspot", "enabled": not self._conn.get("enabled")}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def disconnect(self):
        if not ui.confirm(self, i18n.t("Disconnect HubSpot?"), i18n.t("Prism forgets the token. People already in HubSpot stay there.")):
            return
        ui.call(self, "crm/disconnect", {"provider": "hubspot"}, done=self._loaded, failed=lambda m, _d: self.note.error(m))
