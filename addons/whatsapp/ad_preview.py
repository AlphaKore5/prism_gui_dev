"""A small picture of the ad as people will see it on Facebook, drawn from what has been typed so far.

It is a guide, not Meta's own render: Meta crops and lays out ads its own way, so the screen says so. What it does do is stop the most common mistake,
an empty or cut-off ad, being found only after the ad is made.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import i18n
import theme
from widgets import controls as C

TEXT_SHOWN = 125          # Meta cuts the main text after about this many characters and adds "See more"


def shortened(text: str, limit: int = TEXT_SHOWN) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "… " + i18n.t("See more")


class AdPreview(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("adPreview")
        self.setStyleSheet("QFrame#adPreview { background: #ffffff; border: 1px solid #D8D7D2; border-radius: 10px; }"
                           "QFrame#adPreview QLabel { border: none; background: transparent; }")
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.avatar = QLabel("P")
        self.avatar.setFixedSize(34, 34)
        self.avatar.setAlignment(Qt.AlignCenter)
        self.avatar.setStyleSheet("background: %s; color: #ffffff; border-radius: 17px; font-weight: 700;" % theme.INK)
        head.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.page = QLabel("")
        self.page.setStyleSheet("font-weight: 600; color: %s;" % theme.INK)
        names.addWidget(self.page)
        names.addWidget(C.label(i18n.t("Sponsored"), level="META", colour=theme.NEUTRAL[600]))
        head.addLayout(names, 1)
        col.addLayout(head)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        col.addWidget(self.text)
        self.picture = QLabel("")
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setFixedHeight(150)
        col.addWidget(self.picture)
        foot = QHBoxLayout()
        foot.setSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.headline = QLabel("")
        self.headline.setWordWrap(True)
        self.headline.setStyleSheet("font-weight: 600; color: %s;" % theme.INK)
        words.addWidget(self.headline)
        self.description = QLabel("")
        self.description.setWordWrap(True)
        words.addWidget(self.description)
        foot.addLayout(words, 1)
        self.button = QLabel("")
        self.button.setAlignment(Qt.AlignCenter)
        self.button.setStyleSheet("background: #EFEEEA; color: %s; border-radius: 6px; padding: 7px 12px; font-weight: 600;" % theme.INK)
        foot.addWidget(self.button, 0, Qt.AlignVCenter)
        col.addLayout(foot)
        self.note = C.label(i18n.t("A guide only. Meta lays the ad out its own way."), level="META", colour=theme.NEUTRAL[600], wrap=True)
        col.addWidget(self.note)
        self.show_ad()

    def show_ad(self, page: str = "", text: str = "", headline: str = "", description: str = "", button: str = "", has_picture: bool = False):
        name = page or i18n.t("Your business")
        self.avatar.setText((name.strip()[:1] or "P").upper())
        self.page.setText(name)
        if text.strip():
            self.text.setText(shortened(text))
            self.text.setStyleSheet("color: %s;" % theme.INK)
        else:
            self.text.setText(i18n.t("Your ad text shows here."))
            self.text.setStyleSheet("color: %s;" % theme.NEUTRAL[500])
        self.picture.setText(i18n.t("Your picture shows here") if has_picture else i18n.t("No picture yet"))
        self.picture.setStyleSheet("background: #EFEEEA; color: %s; border-radius: 6px;" % theme.NEUTRAL[600])
        self.headline.setText(headline.strip() or "")
        self.headline.setVisible(bool(headline.strip()))
        self.description.setText(description.strip())
        self.description.setVisible(bool(description.strip()))
        self.description.setStyleSheet("color: %s;" % theme.NEUTRAL[600])
        self.button.setText(button)
        self.button.setVisible(bool(button))
