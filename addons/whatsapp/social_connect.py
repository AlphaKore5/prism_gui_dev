"""Connect Instagram and Messenger by signing in with Facebook (Settings, Channels).

Prism opens Facebook in your browser; you say yes there; Facebook sends you to a page of Alphakore's that hands Prism the answer. This window waits for that
(it asks every couple of seconds) and then shows your Facebook Pages. You pick one and say whether to connect its Messenger, its linked Instagram account, or both.
Nothing is connected until you choose. The same Facebook Page's Messenger and Instagram chats then arrive in the Inbox beside WhatsApp.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.ad_connect import GIVE_UP, POLL_MS, open_browser
from dialogs.base import PrismDialog
from widgets import controls as C


class SocialConnectDialog(PrismDialog):
    connected = Signal(list)

    def __init__(self, parent=None):
        super().__init__(i18n.t("Connect Instagram and Messenger"), i18n.t("You sign in on Facebook's own page. Prism never sees your password."), icon="globe", parent=parent)
        self.state, self.url, self._polls, self._pages = "", "", 0, []
        self.status = C.label(i18n.t("Getting ready…"), level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
        self.body.addWidget(self.status)
        self.again_btn = C.button(i18n.t("Open Facebook again"), "secondary", on_click=self._open)
        self.again_btn.setVisible(False)
        self.body.addWidget(self.again_btn)
        self.pages = QComboBox()
        self.pages.setMinimumHeight(38)
        self.pages.setAccessibleName(i18n.t("Facebook Page"))
        self.pages.currentIndexChanged.connect(lambda _i: self._offer())
        self.page_box = ui.field(i18n.t("Facebook Page"), self.pages)
        self.messenger = QCheckBox(i18n.t("Messenger chats of this Page"))
        self.messenger.setChecked(True)
        self.instagram = QCheckBox("")
        self.instagram.setChecked(True)
        for w in (self.page_box, self.messenger, self.instagram):
            self.body.addWidget(w)
            w.setVisible(False)
        self.error = ui.note()
        self.body.addWidget(self.error)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.go = self.button(i18n.t("Connect"), "primary", on_click=self._choose)
        self.go.setVisible(False)
        self.footer.set_primary(self.go)
        self.resize(500, 420)
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        ui.call(self, "social/connect_start", {}, done=self._started, failed=lambda m, _d: self._start_failed(m))

    def say(self, message: str, error: bool = False):
        (self.error.error if error else self.error.ok)(message)

    def _start_failed(self, message: str):
        self.status.setText(i18n.t("Signing in with Facebook is not available."))
        self.error.error(message)

    def _started(self, reply: dict):
        self.state, self.url = reply["state"], reply["url"]
        self.status.setText(i18n.t("Facebook is opening in your browser. Say yes there, then come back here — this window notices by itself."))
        self.again_btn.setVisible(True)
        self._open()
        self.timer.start()

    def _open(self):
        if self.url:
            open_browser(self.url)

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def poll(self):
        self._polls += 1
        if self._polls > GIVE_UP:
            self.timer.stop()
            self.status.setText(i18n.t("That took too long. Close this and start again."))
            return
        ui.call(self, "social/connect_status", {"state": self.state}, done=self._status, failed=lambda m, _d: self._poll_failed(m))

    def _poll_failed(self, message: str):
        self.timer.stop()
        self.error.error(message)

    def _status(self, reply: dict):
        st = reply.get("status")
        if st == "failed":
            self.timer.stop()
            self.status.setText(i18n.t("Facebook did not connect."))
            self.error.error(reply.get("error") or i18n.t("Try again."))
        elif st == "ready":
            self.timer.stop()
            o = reply.get("options") or {}
            self._pages = list(o.get("pages") or [])
            self.again_btn.setVisible(False)
            if not self._pages:
                self.status.setText(i18n.t("Signed in as {n}.").format(n=o.get("user") or ""))
                self.error.error(i18n.t("That Facebook login has no Page it can use. Make or join a Page in Meta Business Suite, then try again."))
                return
            self.status.setText(i18n.t("Signed in as {n}. Choose the Page to connect.").format(n=o.get("user") or ""))
            self.pages.blockSignals(True)
            self.pages.clear()
            for p in self._pages:
                self.pages.addItem(p.get("name") or p.get("page_id"), p.get("page_id"))
            self.pages.blockSignals(False)
            self.page_box.setVisible(True)
            self.messenger.setVisible(True)
            self.instagram.setVisible(True)
            self.go.setVisible(True)
            self._offer()

    def _offer(self):
        """Instagram can only be connected when this Page has an Instagram professional account linked to it."""
        page = next((p for p in self._pages if p.get("page_id") == self.pages.currentData()), None) or {}
        ig = page.get("instagram")
        self.instagram.setEnabled(bool(ig))
        self.instagram.setChecked(bool(ig))
        self.instagram.setText(i18n.t("Instagram chats of @{u}").format(u=ig.get("username") or ig.get("id")) if ig else i18n.t("No Instagram account is linked to this Page"))

    def _choose(self):
        if not (self.messenger.isChecked() or (self.instagram.isEnabled() and self.instagram.isChecked())):
            self.error.error(i18n.t("Tick Messenger or Instagram first."))
            return
        self.go.setEnabled(False)
        ui.call(self, "social/connect_choose", {"state": self.state, "page_id": self.pages.currentData(), "messenger": self.messenger.isChecked(),
                                                "instagram": self.instagram.isEnabled() and self.instagram.isChecked()},
                done=self._chosen, failed=lambda m, _d: self._choose_failed(m))

    def _choose_failed(self, message: str):
        self.go.setEnabled(True)
        self.error.error(message)

    def _chosen(self, reply: dict):
        self.connected.emit(list(reply.get("accounts") or []))
        self.accept()
