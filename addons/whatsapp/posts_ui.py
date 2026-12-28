"""Scheduled Instagram posts (Ads tab, Posts): choose a picture or video from the Media Library, write the caption, pick a time; Prism publishes it then (prism-wa social_posts.py).

Instagram takes JPEG pictures and MP4 or MOV videos only. A post is a picture, a reel or a story (a story has no caption). Up to 100 posts a day per account. The account must be signed in with
publishing allowed (an account connected before this existed signs in again once).
"""
from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import QComboBox, QDateTimeEdit, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.media_lib import AssetField
from dialogs.base import PrismDialog
from widgets import controls as C

KINDS = (("image", "A picture"), ("reel", "A reel"), ("story", "A story"))


def state_words(post: dict) -> tuple:
    """(words, tone) for where a post stands."""
    return {"scheduled": (i18n.t("Scheduled"), "info"), "processing": (i18n.t("Instagram is preparing it"), "info"), "published": (i18n.t("Published"), "ok"),
            "failed": (i18n.t("Did not publish"), "err"), "cancelled": (i18n.t("Cancelled"), "quiet")}.get(post.get("state"), (post.get("state") or "", "quiet"))


class SchedulePostDialog(PrismDialog):
    def __init__(self, accounts: list, parent=None):
        super().__init__(i18n.t("Schedule an Instagram post"), i18n.t("Prism publishes it at the time you choose."), icon="calendar", parent=parent, scrollable=True)
        self.saved = None
        self.accounts = [a for a in accounts if a.get("kind") == "instagram"]
        self.account = QComboBox()
        self.account.setMinimumHeight(38)
        for a in self.accounts:
            self.account.addItem("@" + a["username"] if a.get("username") else a.get("name") or "Instagram", a["id"])
        self.body.addWidget(ui.field(i18n.t("Account"), self.account))
        self.kind = QComboBox()
        self.kind.setMinimumHeight(38)
        for k, label in KINDS:
            self.kind.addItem(i18n.t(label), k)
        self.kind.currentIndexChanged.connect(lambda _i: self._kind_changed())
        self.body.addWidget(ui.field(i18n.t("What"), self.kind))
        self.picture = AssetField(kinds=["image"], empty_text=i18n.t("No picture — choose a JPEG from your Media Library"))
        self.video = AssetField(kinds=["video"], empty_text=i18n.t("No video — choose an MP4 or MOV from your Media Library"))
        self.picture_box = ui.field(i18n.t("Picture"), self.picture, i18n.t("Instagram takes JPEG pictures only."))
        self.video_box = ui.field(i18n.t("Video"), self.video)
        self.body.addWidget(self.picture_box)
        self.body.addWidget(self.video_box)
        self.caption = QPlainTextEdit()
        self.caption.setFixedHeight(110)
        self.caption.setPlaceholderText(i18n.t("Write the caption. Hashtags are fine: up to 30."))
        self.caption_box = ui.field(i18n.t("Caption"), self.caption, i18n.t("Up to 2,200 characters."))
        self.body.addWidget(self.caption_box)
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addDays(1))
        self.when.setCalendarPopup(True)
        self.when.setDisplayFormat("dd MMM yyyy, hh:mm")
        self.when.setMinimumHeight(38)
        self.body.addWidget(ui.field(i18n.t("When"), self.when, i18n.t("Your computer's time. Prism's service publishes it, so this computer does not need to be on.")))
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.go = self.button(i18n.t("Schedule"), "primary", on_click=self.schedule)
        self.footer.set_primary(self.go)
        self.go.setEnabled(bool(self.accounts))
        if not self.accounts:
            self.note.error(i18n.t("Connect an Instagram account first (Settings, Instagram and Messenger)."))
        self.resize(560, 640)
        self._kind_changed()

    def _kind_changed(self):
        k = self.kind.currentData()
        self.picture_box.setVisible(k in ("image", "story"))
        self.video_box.setVisible(k == "reel")
        self.caption_box.setVisible(k != "story")

    def asset_id(self):
        return (self.video if self.kind.currentData() == "reel" else self.picture).asset_id()

    def payload(self) -> dict:
        return {"account_id": self.account.currentData(), "kind": self.kind.currentData(), "asset_id": self.asset_id(), "caption": self.caption.toPlainText().strip(),
                "at": self.when.dateTime().toUTC().toString("yyyy-MM-ddTHH:mm:ss") + "Z"}

    def schedule(self):
        if not self.asset_id():
            self.note.error(i18n.t("Choose a picture or video from your Media Library."))
            return
        self.go.setEnabled(False)
        ui.call(self, "posts/schedule", self.payload(), done=self._done, failed=self._failed)

    def _done(self, reply: dict):
        self.saved = reply.get("post")
        self.accept()

    def _failed(self, message: str, _data=None):
        self.go.setEnabled(True)
        self.note.error(message)


class PostsView(QWidget):
    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.posts: list = []
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(theme.SPACE_2)
        row = QHBoxLayout()
        row.addWidget(C.label(i18n.t("Pictures, reels and stories that Prism publishes on Instagram at the time you choose."), level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True), 1)
        self.new_btn = C.button(i18n.t("Schedule a post"), "primary", icon_name="plus", on_click=self.schedule)
        row.addWidget(self.new_btn)
        col.addLayout(row)
        self.note = ui.note()
        col.addWidget(self.note)
        self.list_col = QVBoxLayout()
        self.list_col.setSpacing(theme.SPACE_2)
        col.addLayout(self.list_col)
        self.empty = C.label(i18n.t("Nothing is scheduled yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        col.addWidget(self.empty)
        col.addStretch(1)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def load(self):
        ui.call(self, "posts/list", {"limit": 100}, done=lambda r: self._show(r.get("posts") or []), failed=lambda m, _d: self.say(m, True))

    def _show(self, posts: list):
        self.posts = list(posts)
        while self.list_col.count():
            item = self.list_col.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for p in self.posts:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            words, tone = state_words(p)
            who = ("@" + p["username"]) if p.get("username") else (p.get("name") or "")
            kind = {"image": i18n.t("Picture"), "reel": i18n.t("Reel"), "story": i18n.t("Story")}.get(p.get("kind"), "")
            line = "%s  ·  %s  ·  %s%s" % (short_time(p.get("scheduled_at") or ""), who, kind, ("  ·  " + p["caption"][:60]) if p.get("caption") else "")
            lab = C.label(line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
            if p.get("error"):
                lab.setToolTip(p["error"])
            h.addWidget(lab, stretch=1)
            h.addWidget(C.Pill(words, tone))
            if p.get("state") == "scheduled":
                h.addWidget(C.button(i18n.t("Cancel"), "tertiary", small=True, on_click=lambda _=False, x=p: self.cancel(x)))
            self.list_col.addWidget(row)
        self.empty.setVisible(not self.posts)

    def schedule(self):
        ui.call(self, "social/status", {}, done=self._open_dialog, failed=lambda m, _d: self.say(m, True))

    def _open_dialog(self, reply: dict):
        dlg = SchedulePostDialog(list(reply.get("accounts") or []), parent=self)
        if dlg.exec() and dlg.saved:
            self.say(i18n.t("Scheduled."))
            self.load()

    def cancel(self, post: dict):
        ui.call(self, "posts/cancel", {"post_id": post["id"]}, done=lambda _r: (self.say(i18n.t("Cancelled.")), self.load()), failed=lambda m, _d: self.say(m, True))
