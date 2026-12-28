"""Ice breakers (Instagram and Messenger): up to four questions shown above the message box of a new chat.

A person taps one and the question arrives in your Inbox like any message. For each question you can write a ready answer, sent at once; with none, your flows and your AI agent
answer it. Instagram shows them on phones only (not on a computer). Questions are at most 80 characters.
"""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from dialogs.base import PrismDialog
from widgets import controls as C

MAX = 4


class IceBreakersDialog(PrismDialog):
    """The questions of one connected account. `saved` is the list as the server kept it."""

    def __init__(self, account: dict, parent=None):
        who = ("@" + account["username"]) if account.get("username") else (account.get("name") or "")
        super().__init__(i18n.t("Ice breakers"), i18n.t("Questions people can tap to start a chat with {who}.").format(who=who), icon="chat", parent=parent, scrollable=True)
        self.account, self.saved, self._ids = account, None, []
        self.rows: list = []
        for i in range(MAX):
            box = QWidget()
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(6)
            q = QLineEdit()
            q.setMaxLength(80)
            q.setMinimumHeight(38)
            q.setPlaceholderText(i18n.t("Question {n}, for example: What are your opening hours?").format(n=i + 1))
            a = QLineEdit()
            a.setMaxLength(1000)
            a.setMinimumHeight(38)
            a.setPlaceholderText(i18n.t("Ready answer (optional). Empty: your flows and AI agent answer it."))
            col.addWidget(q)
            col.addWidget(a)
            self.body.addWidget(box)
            self.rows.append((q, a))
            self._ids.append("")
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.clear_btn = self.button(i18n.t("Remove all"), on_click=self.clear)
        self.footer.add_secondary(self.clear_btn)
        self.save_btn = self.button(i18n.t("Save"), "primary", on_click=self.save)
        self.footer.set_primary(self.save_btn)
        self.resize(560, 560)
        ui.call(self, "social/ice_breakers/get", {"account_id": account["id"]}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    def _loaded(self, reply: dict):
        items = list(reply.get("items") or [])
        for i, (q, a) in enumerate(self.rows):
            it = items[i] if i < len(items) else {}
            q.setText(it.get("question") or "")
            a.setText(it.get("reply") or "")
            self._ids[i] = it.get("id") or ""

    def items(self) -> list:
        out = []
        for i, (q, a) in enumerate(self.rows):
            if q.text().strip():
                out.append({"id": self._ids[i], "question": q.text().strip(), "reply": a.text().strip()})
        return out

    def save(self):
        self.save_btn.setEnabled(False)
        ui.call(self, "social/ice_breakers/save", {"account_id": self.account["id"], "items": self.items()}, done=self._saved, failed=self._failed)

    def clear(self):
        if not ui.confirm(self, i18n.t("Remove the ice breakers?"), i18n.t("People will no longer see these questions in a new chat.")):
            return
        ui.call(self, "social/ice_breakers/clear", {"account_id": self.account["id"]}, done=self._saved, failed=self._failed)

    def _saved(self, reply: dict):
        self.saved = list(reply.get("items") or [])
        self.accept()

    def _failed(self, message: str, _data=None):
        self.save_btn.setEnabled(True)
        self.note.error(message)
