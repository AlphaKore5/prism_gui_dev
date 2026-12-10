"""Copy the approved templates of the business's old WhatsApp account (the one it used with another provider) into the account
connected to Prism. Meta does the copying; Prism's server asks it, one page at a time.

The access token is typed into a hidden box, used for the copy and nowhere else: it is not saved on this computer or on the
server, and the box is emptied when the copy ends.
"""
from __future__ import annotations

from PySide6.QtWidgets import QLineEdit

import i18n
import theme
from addons.whatsapp import ui
from dialogs.base import PrismDialog
from widgets import controls as C

ROUTE = "templates/copy"
SHOWN = 8                       # refusals listed by name; the rest are counted


class CopyTemplatesDialog(PrismDialog):
    def __init__(self, parent=None):
        super().__init__(i18n.t("Copy templates from your old account"),
                         i18n.t("Bring the approved templates you used with another provider. Meta checks each copy again."),
                         icon="book", parent=parent)
        self.copied = 0
        self.refused: list = []
        self._busy = False

        self.account_edit = QLineEdit()
        self.account_edit.setPlaceholderText("e.g. 9876543210987654")
        self.account_edit.setMinimumHeight(38)
        self.account_edit.setAccessibleName(i18n.t("Old account ID"))
        self.body.addWidget(ui.field(i18n.t("Old account ID"), self.account_edit,
                                     i18n.t("In Meta Business settings, the long number under the account your old provider used.")))
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setMinimumHeight(38)
        self.token_edit.setAccessibleName(i18n.t("Access token"))
        self.body.addWidget(ui.field(i18n.t("Access token"), self.token_edit,
                                     i18n.t("From a system user that has both the old account and this one. It is used once and never saved.")))
        self.body.addWidget(C.label(i18n.t("Both accounts must belong to the same business. Chats are not copied."),
                                    level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True))
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.cancel_btn = self.button(i18n.t("Close"), on_click=self.reject)
        self.footer.add_secondary(self.cancel_btn)
        self.copy_btn = self.button(i18n.t("Copy templates"), "primary", on_click=self._start)
        self.footer.set_primary(self.copy_btn)
        self.resize(560, 600)

    # ── the copy ─────────────────────────────────────────────────────────────
    def _values(self) -> tuple:
        return "".join(self.account_edit.text().split()), "".join(self.token_edit.text().split())

    def _start(self, _checked: bool = False):
        account, token = self._values()
        if self._busy:
            return
        if not account.isdigit():
            self.note.set(i18n.t("Enter the old account's ID. It is a long number."), "error")
            return
        self._busy, self.copied, self.refused = True, 0, []
        self.copy_btn.setEnabled(False)
        self.note.set(i18n.t("Copying…"))
        self._page(0, account, token)

    def _page(self, page: int, account: str, token: str):
        data = {"source_waba_id": account, "page": page, "_timeout": 75}
        if token:
            data["access_token"] = token
        ui.call(self, ROUTE, data, done=lambda reply: self._copied(reply, account, token), failed=self._failed)

    def _copied(self, reply: dict, account: str, token: str):
        self.copied += int(reply.get("copied") or 0)
        self.refused += list(reply.get("not_copied") or [])
        if reply.get("more"):
            self.note.set(i18n.t("Copying… {n} so far").format(n=self.copied))
            self._page(int(reply.get("page") or 0) + 1, account, token)
            return
        self._finish()
        if not self.copied and not self.refused and not int(reply.get("approved") or 0):
            self.note.set(i18n.t("That account has no approved template to copy."), "warn")
            return
        self.note.set(self.summary(), "ok" if self.copied and not self.refused else "warn")

    def summary(self) -> str:
        lines = [i18n.t("Copied {n}. They are in your templates list.").format(n=self.copied)] if self.copied else \
            [i18n.t("Nothing was copied.")]
        if self.refused:
            lines.append(i18n.t("Meta did not copy {n}:").format(n=len(self.refused)))
            lines += ["%s: %s" % (r.get("name") or "", r.get("reason") or "") for r in self.refused[:SHOWN]]
            if len(self.refused) > SHOWN:
                lines.append(i18n.t("and {n} more").format(n=len(self.refused) - SHOWN))
        return "\n".join(lines)

    def _failed(self, message: str, _detail: dict):
        done = self.copied
        self._busy = False
        self.copy_btn.setEnabled(True)                  # the token stays in its box so a typing mistake in the ID is a quick retry
        if done:
            message = i18n.t("Copied {n}, then stopped: {why}").format(n=done, why=message)
        self.note.set(message, "error")

    def _finish(self):
        self._busy = False
        self.copy_btn.setEnabled(True)
        self.token_edit.clear()
