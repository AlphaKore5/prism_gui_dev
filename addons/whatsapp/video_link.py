"""A video call from a chat (docs/WHATSAPP_COMPETITOR_GAP.md): WhatsApp's business API carries voice only, so a video call is a link.

The person picks one of two ways, then the words go into the reply box for them to read and send:
    * "New Google Meet"  opens meet.google.com/new in their browser; they paste the link it shows back here
    * "New free room"    fills in a Jitsi Meet room made on the spot (the person who starts it signs in once; guests need no account)
    * or they paste any Zoom, Teams or Meet link they already have

Nothing is sent from here and no account of ours is involved. Works on WhatsApp, Instagram and Messenger chats alike.
"""
from __future__ import annotations

import re
import secrets
from urllib.parse import urlparse

from PySide6.QtWidgets import QLineEdit, QWidget

import i18n
import theme
from addons.whatsapp import ui
from dialogs.base import PrismDialog
from widgets import controls as C

JITSI = "https://meet.jit.si/"
GOOGLE_MEET_NEW = "https://meet.google.com/new"


def new_room_url() -> str:
    """A free Jitsi Meet room nobody could guess: 'PrismCall' and twelve random letters and digits."""
    return JITSI + "PrismCall" + re.sub(r"[^A-Za-z0-9]", "", secrets.token_urlsafe(12))[:12]


def clean_link(text: str) -> str:
    """The address typed or pasted, trimmed, or '' when it is not a web address."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" not in text and "." in text and " " not in text:
        text = "https://" + text
    parts = urlparse(text)
    if parts.scheme not in ("http", "https") or not parts.netloc or "." not in parts.netloc or " " in text:
        return ""
    return text


def message_for(name: str, url: str) -> str:
    first = (name or "").strip().split(" ")[0]
    hello = i18n.t("Hi {name}, ").format(name=first) if first else ""
    return hello + i18n.t("here is the link for our video call. Tap it to join: {url}").format(url=url)


class VideoLinkDialog(PrismDialog):
    """Make or paste a video call link. `result` is the link once the person chooses to use it."""

    def __init__(self, who: str, parent=None):
        super().__init__(i18n.t("Video call with {who}").format(who=who or i18n.t("this customer")),
                         i18n.t("WhatsApp calls from a business are voice only, so a video call goes out as a link."), icon="video", parent=parent)
        self.who, self.result, self._opened = who, "", []
        row = C.label(i18n.t("Start one, or paste a link you already have."), level="SUPPORT", colour=theme.NEUTRAL[600])
        self.body.addWidget(row)
        self.link = QLineEdit()
        self.link.setMinimumHeight(38)
        self.link.setPlaceholderText(i18n.t("Paste a Google Meet, Zoom or Teams link"))
        self.link.textChanged.connect(self._check)
        self.body.addWidget(ui.field(i18n.t("Link"), self.link))
        self.meet_btn = self.button(i18n.t("New Google Meet"), on_click=self._new_meet)
        self.meet_btn.setToolTip(i18n.t("Opens Google Meet in your browser. Copy the link it shows and paste it above."))
        self.room_btn = self.button(i18n.t("New free room"), on_click=self._new_room)
        self.room_btn.setToolTip(i18n.t("A Jitsi Meet room made for this chat. On a phone it may ask the customer to install the free Jitsi app."))
        starters = QWidget()
        flow = ui.WrapRow(starters, h_space=theme.SPACE_2, v_space=theme.SPACE_2)
        flow.addWidget(self.meet_btn)
        flow.addWidget(self.room_btn)
        self.body.addWidget(starters)
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.open_btn = self.button(i18n.t("Open it for me"), on_click=self._open_mine)
        self.footer.add_secondary(self.open_btn)
        self.use_btn = self.button(i18n.t("Put it in the reply box"), "primary", on_click=self._use)
        self.footer.set_primary(self.use_btn)
        self.resize(520, 380)
        self._check()

    def url(self) -> str:
        return clean_link(self.link.text())

    def _check(self):
        ok = bool(self.url())
        self.use_btn.setEnabled(ok)
        self.open_btn.setEnabled(ok)

    def _new_meet(self):
        from addons.whatsapp import calls_ui
        calls_ui.open_browser(GOOGLE_MEET_NEW)
        self.note.ok(i18n.t("Google Meet is open in your browser. Copy its link and paste it here."))

    def _new_room(self):
        self.link.setText(new_room_url())
        self.note.ok(i18n.t("Room made. Open it yourself first so you are in when they join."))

    def _open_mine(self):
        from addons.whatsapp import calls_ui
        url = self.url()
        if url:
            calls_ui.open_browser(url)
            self._opened.append(url)

    def _use(self):
        url = self.url()
        if not url:
            self.note.error(i18n.t("That is not a web link. Paste the whole address, starting with https://."))
            return
        self.result = url
        self.accept()
