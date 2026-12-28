"""The persistent menu on Instagram and Messenger chats: a short list always reachable beside the message box (up to 5 entries).

An entry is either a READY ANSWER (a tap sends it at once) or a LINK that opens a web address. Titles are at most 30 characters. Instagram and Messenger do not update a chat that is
already open: people see a new menu when they refresh their inbox.
"""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

import i18n
from addons.whatsapp import ui
from dialogs.base import PrismDialog

MAX = 5


class PersistentMenuDialog(PrismDialog):
    def __init__(self, account: dict, parent=None):
        who = ("@" + account["username"]) if account.get("username") else (account.get("name") or "")
        super().__init__(i18n.t("Menu"), i18n.t("A menu that stays beside the message box in chats with {who}.").format(who=who), icon="chat", parent=parent, scrollable=True)
        self.account, self.saved, self._ids = account, None, [""] * MAX
        self.rows: list = []
        for i in range(MAX):
            box = QWidget()
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(6)
            top = QHBoxLayout()
            title = QLineEdit()
            title.setMaxLength(30)
            title.setMinimumHeight(38)
            title.setPlaceholderText(i18n.t("Entry {n}, for example: Opening hours").format(n=i + 1))
            kind = QComboBox()
            kind.setMinimumHeight(38)
            kind.addItem(i18n.t("Sends an answer"), "reply")
            kind.addItem(i18n.t("Opens a link"), "link")
            top.addWidget(title, stretch=1)
            top.addWidget(kind)
            value = QLineEdit()
            value.setMinimumHeight(38)
            col.addLayout(top)
            col.addWidget(value)
            kind.currentIndexChanged.connect(lambda _i, k=kind, v=value: self._hint(k, v))
            self._hint(kind, value)
            self.body.addWidget(box)
            self.rows.append((title, kind, value))
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.clear_btn = self.button(i18n.t("Remove menu"), on_click=self.clear)
        self.footer.add_secondary(self.clear_btn)
        self.save_btn = self.button(i18n.t("Save"), "primary", on_click=self.save)
        self.footer.set_primary(self.save_btn)
        self.resize(580, 600)
        ui.call(self, "social/menu/get", {"account_id": account["id"]}, done=self._loaded, failed=lambda m, _d: self.note.error(m))

    @staticmethod
    def _hint(kind: QComboBox, value: QLineEdit):
        value.setPlaceholderText(i18n.t("The answer people get") if kind.currentData() == "reply" else i18n.t("https://your-shop.example.in"))

    def _loaded(self, reply: dict):
        items = list(reply.get("items") or [])
        for i, (title, kind, value) in enumerate(self.rows):
            it = items[i] if i < len(items) else {}
            title.setText(it.get("title") or "")
            kind.setCurrentIndex(max(kind.findData(it.get("kind") or "reply"), 0))
            value.setText((it.get("url") if it.get("kind") == "link" else it.get("reply")) or "")
            self._ids[i] = it.get("id") or ""

    def items(self) -> list:
        out = []
        for i, (title, kind, value) in enumerate(self.rows):
            if title.text().strip():
                k = kind.currentData()
                out.append({"id": self._ids[i], "title": title.text().strip(), "kind": k, ("url" if k == "link" else "reply"): value.text().strip()})
        return out

    def save(self):
        self.save_btn.setEnabled(False)
        ui.call(self, "social/menu/save", {"account_id": self.account["id"], "items": self.items()}, done=self._saved, failed=self._failed)

    def clear(self):
        if not ui.confirm(self, i18n.t("Remove the menu?"), i18n.t("People will no longer see it in chats.")):
            return
        ui.call(self, "social/menu/clear", {"account_id": self.account["id"]}, done=self._saved, failed=self._failed)

    def _saved(self, reply: dict):
        self.saved = list(reply.get("items") or [])
        self.accept()

    def _failed(self, message: str, _data=None):
        self.save_btn.setEnabled(True)
        self.note.error(message)
