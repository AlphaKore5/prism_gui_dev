"""AI help beside the reply box: summarise this chat, suggest a reply, rewrite what is typed, translate it.

Wati, Gallabox and respond.io all have this; it is the cheapest gap we had (see docs/WHATSAPP_COMPETITOR_GAP.md, G3). It only hands the person
some text. The suggestion and the rewrite are put in the reply box for them to read and change; the summary opens in a small window. Nothing is
sent to the customer by this button. The model, the daily cap and the add-on check are the server's (prism-wa `inbox_ai.py`); a refusal is
shown in words, and a plan refusal also offers the add-on (ui.call).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QWidget

import i18n
import theme
from addons.whatsapp import ui
from dialogs.base import PrismDialog
from widgets import controls as C

# What the server accepts (prism-wa inbox_ai.TONES / LANGUAGES). The server is the one that says no to anything else.
TONES = (("friendly", "Friendlier"), ("short", "Shorter"), ("formal", "More formal"), ("fix", "Fix spelling"))
LANGUAGES = ("English", "Hindi", "Gujarati", "Marathi", "Tamil", "Telugu", "Kannada", "Bengali", "Punjabi", "Malayalam", "Urdu", "Arabic",
             "Spanish", "French", "German", "Portuguese", "Indonesian")


class SummaryDialog(PrismDialog):
    """The summary of one chat, to read and close. The words can be selected and copied."""

    def __init__(self, who: str, text: str, parent=None):
        super().__init__(i18n.t("Summary"), i18n.t("Of the chat with {w}. Written by AI from what is in the chat; check it before you rely on it.").format(w=who),
                         icon="spark", parent=parent)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.label.setStyleSheet("font-size: 14px;")
        self.body.addWidget(self.label)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Copy"), on_click=lambda: ui.copy_text(self, text)))
        self.footer.set_primary(self.button(i18n.t("Close"), "primary", on_click=self.accept))


class AssistButton(QWidget):
    suggested = Signal(str)             # words for the reply box (they replace what is typed: a rewrite, a translation or a suggested reply)
    summarized = Signal(str)            # the summary of the open chat
    problem = Signal(str)               # something to tell the person, in words

    def __init__(self, conversation_id, typed_text, parent=None):
        """`conversation_id()` and `typed_text()` are asked each time, so the button always acts on the chat that is open and the words that are typed."""
        super().__init__(parent)
        self._conversation_id, self._typed = conversation_id, typed_text
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn = C.icon_button("spark", i18n.t("AI help: summarise this chat, suggest a reply, rewrite or translate what you typed"),
                                 on_click=self._menu, colour=theme.NEUTRAL[600])
        lay.addWidget(self.btn)
        self._busy = False

    # ── the menu ────────────────────────────────────────────────────────────
    def choices(self) -> list:
        """[(label, action, tone, language)] in the order shown; the submenus are flattened here so a test reads them without a menu."""
        out = [(i18n.t("Summarise this chat"), "summarize", "", ""), (i18n.t("Suggest a reply"), "suggest", "", "")]
        out += [(i18n.t("Rewrite: {how}").format(how=i18n.t(label)), "rewrite", tone, "") for tone, label in TONES]
        out += [(i18n.t("Translate to {language}").format(language=i18n.t(lang)), "translate", "", lang) for lang in LANGUAGES]
        return out

    def _menu(self):
        menu = QMenu(self)
        for label, action, tone, language in self.choices():
            if action in ("rewrite", "translate"):
                continue
            menu.addAction(label).triggered.connect(lambda _=False, a=action: self.run(a))
        menu.addSeparator()
        rewrite = menu.addMenu(i18n.t("Rewrite what I typed"))
        for tone, label in TONES:
            rewrite.addAction(i18n.t(label)).triggered.connect(lambda _=False, t=tone: self.run("rewrite", tone=t))
        translate = menu.addMenu(i18n.t("Translate what I typed"))
        for lang in LANGUAGES:
            translate.addAction(i18n.t(lang)).triggered.connect(lambda _=False, lg=lang: self.run("translate", language=lg))
        self.popup(menu)

    def popup(self, menu: QMenu):
        """The one place a menu is shown (a test replaces this; patching QMenu.exec does not work)."""
        menu.exec(self.btn.mapToGlobal(self.btn.rect().topLeft()))

    # ── the call ────────────────────────────────────────────────────────────
    def run(self, action: str, tone: str = "", language: str = ""):
        cid = self._conversation_id()
        if not cid:
            self.problem.emit(i18n.t("Open a chat first."))
            return
        text = (self._typed() or "").strip()
        if action in ("rewrite", "translate") and not text:
            self.problem.emit(i18n.t("Type the message first, then ask for the rewrite or translation."))
            return
        if self._busy:
            return
        self._set_busy(True)
        data = {"conversation_id": cid, "action": action}
        if action in ("rewrite", "translate"):
            data["text"] = text
        if tone:
            data["tone"] = tone
        if language:
            data["language"] = language
        ui.call(self, "inbox/assist", data, done=lambda r, a=action: self._done(a, r), failed=lambda m, _d: self._failed(m))

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.btn.setEnabled(not busy)
        self.btn.setToolTip(i18n.t("Thinking…") if busy else i18n.t("AI help: summarise this chat, suggest a reply, rewrite or translate what you typed"))

    def _done(self, action: str, reply: dict):
        self._set_busy(False)
        text = (reply.get("text") or "").strip()
        if not text:
            self.problem.emit(i18n.t("The AI sent nothing back. Try again."))
        elif action == "summarize":
            self.summarized.emit(text)
        else:
            self.suggested.emit(text)

    def _failed(self, message: str):
        self._set_busy(False)
        self.problem.emit(message)
