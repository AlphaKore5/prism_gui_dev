"""Settings → Channels: Instagram and Facebook Messenger, beside WhatsApp, in the same Inbox.

Connect once by signing in with Facebook and choosing a Page. The Page's Messenger chats, and the Instagram professional account linked to it, then arrive in the Inbox
as chats with a small "Instagram" or "Messenger" mark. A person replies to them like any other chat, inside the 24 hours after the customer's last message (Meta's rule).
Flows, the AI agent and the welcome messages stay on WhatsApp for now; pictures and files can only be sent on WhatsApp.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.settings import _COLUMN, _scrolled
from widgets import controls as C

NAMES = {"instagram": "Instagram", "messenger": "Messenger"}


def account_line(a: dict) -> str:
    who = ("@" + a["username"]) if a.get("username") else (a.get("name") or "")
    return "%s  ·  %s" % (i18n.t(NAMES.get(a.get("kind"), "Chat")), who)


class ChannelsSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self._accounts: list = []
        card, cc = ui.card(i18n.t("Instagram and Messenger"), i18n.t("Chats from your Facebook Page and your Instagram account arrive in the Inbox beside WhatsApp."), width=_COLUMN)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(theme.SPACE_2)
        cc.addLayout(self.list_box)
        self.empty = C.label(i18n.t("Nothing is connected yet."), level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True)
        cc.addWidget(self.empty)
        row = QHBoxLayout()
        self.connect_btn = C.button(i18n.t("Connect with Facebook"), "primary", "globe", on_click=self.connect_now)
        row.addWidget(self.connect_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)
        card, hc = ui.card(i18n.t("What works here"), "", width=_COLUMN)
        for line in (i18n.t("Reply to a customer inside 24 hours of their last message. After that, wait for them to write again."),
                     i18n.t("Assign, resolve, add notes and use quick replies, exactly as on WhatsApp."),
                     i18n.t("Pictures, files, templates, campaigns, flows and the AI agent are WhatsApp-only for now."),
                     i18n.t("Meta must approve Prism's app for Instagram and Messenger before customers outside your own team can message you through it.")):
            lab = C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
            hc.addWidget(lab)
        col.addWidget(card)
        col.addStretch(1)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "social/status", {}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def deactivate(self):
        pass

    def _loaded(self, reply: dict):
        self._set(reply.get("accounts") or [])
        self.connect_btn.setEnabled(bool(reply.get("configured", True)) and bool(reply.get("app_ready", True)))
        if not (reply.get("configured", True) and reply.get("app_ready", True)):
            self.note.error(i18n.t("Instagram and Messenger are not switched on for this server yet."))

    def _set(self, accounts: list):
        self._accounts = list(accounts)
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for a in self._accounts:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            lab = QLabel(account_line(a))
            lab.setStyleSheet("font-size: 14px;")
            h.addWidget(lab, stretch=1)
            if a.get("status") == "needs_attention":
                warn = QLabel(i18n.t("Sign in again"))
                warn.setStyleSheet("color: %s; font-weight: 600;" % theme.ERR_INK)
                warn.setToolTip(a.get("last_error") or "")
                h.addWidget(warn)
            h.addWidget(C.button(i18n.t("Menu"), "secondary", small=True, on_click=lambda _=False, x=a: self.persistent_menu(x)))
            h.addWidget(C.button(i18n.t("Ice breakers"), "secondary", small=True, on_click=lambda _=False, x=a: self.ice_breakers(x)))
            h.addWidget(C.button(i18n.t("Disconnect"), "tertiary", small=True, on_click=lambda _=False, x=a: self.disconnect(x)))
            self.list_box.addWidget(row)
        self.empty.setVisible(not self._accounts)

    def connect_now(self):
        from addons.whatsapp.social_connect import SocialConnectDialog
        dlg = SocialConnectDialog(parent=self)
        dlg.connected.connect(self._set)
        dlg.exec()

    def ice_breakers(self, account: dict):
        from addons.whatsapp.settings_icebreakers import IceBreakersDialog
        dlg = IceBreakersDialog(account, parent=self)
        if dlg.exec() and dlg.saved is not None:
            self.note.ok(i18n.t("Saved. Instagram and Messenger can take a few minutes to show them.") if dlg.saved else i18n.t("Removed."))

    def persistent_menu(self, account: dict):
        from addons.whatsapp.settings_menu import PersistentMenuDialog
        dlg = PersistentMenuDialog(account, parent=self)
        if dlg.exec() and dlg.saved is not None:
            self.note.ok(i18n.t("Saved. Chats that are already open show the new menu when the person refreshes their inbox.") if dlg.saved else i18n.t("Removed."))

    def disconnect(self, account: dict):
        if not ui.confirm(self, i18n.t("Disconnect {a}?").format(a=account_line(account)),
                          i18n.t("Its chats stay in the Inbox, but you cannot reply to them and no new messages arrive.")):
            return
        ui.call(self, "social/disconnect", {"account_id": account["id"]}, done=lambda _r, a=account: self._set([x for x in self._accounts if x["id"] != a["id"]]))
