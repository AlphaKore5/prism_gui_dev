"""
Inquiry — Reminder settings (the Payments view)
───────────────────────────────────────────────
Whether payment reminders go from Prism's server on their dates (with Prism closed), from which of the owner's sending accounts, at
what hour, and the ladder itself: which reminders go, how many days from the due date, which carry the statement of account, and the
words of each (Prism's wording until the owner writes their own). Saved under cfg["inquiry"]["payments"] (payment_server.settings_of).
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGridLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QSpinBox,
)

import i18n
from addons.inquiry import payment_server as PS
from addons.inquiry import receivables as R
from dialogs.base import PrismDialog
from widgets import controls as C

PLACEHOLDERS = "{ref} {amount} {due} {days} {date}"


class WordingDialog(PrismDialog):
    """One reminder's subject and text. Empty = Prism's own wording."""

    def __init__(self, name: str, step: str, subject: str, body: str, parent=None):
        super().__init__(i18n.t("Wording — {name}").replace("{name}", i18n.t(name)), "", icon="mail", parent=parent)
        self.setWindowTitle(i18n.t("Reminder wording"))
        self.resize(620, 420)
        _key, default_subject, default_body = next(s for s in R.LADDER if s[0] == step)
        note = QLabel(i18n.t(
            "Prism fills in {placeholders}. How to pay (UPI, bank) and \"if you have already paid…\" are added after your text.")
            .replace("{placeholders}", PLACEHOLDERS))
        note.setWordWrap(True)
        self.body.addWidget(note)
        form = QFormLayout()
        self.subject = QLineEdit(subject or default_subject)
        self.text = QPlainTextEdit(body or default_body)
        form.addRow(i18n.t("Subject:"), self.subject)
        form.addRow(i18n.t("Text:"), self.text)
        self.body.addLayout(form)
        self._defaults = (default_subject, default_body)
        self.footer.add_secondary(self.button(i18n.t("Use Prism's wording"), on_click=self._reset))
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Save"), "primary", on_click=self.accept))

    def _reset(self):
        self.subject.setText(self._defaults[0])
        self.text.setPlainText(self._defaults[1])

    def value(self) -> tuple[str, str]:
        """("", "") when it is Prism's own wording, so a later improvement to it reaches this owner too."""
        subject, body = self.subject.text().strip(), self.text.toPlainText().strip()
        if (subject, body) == tuple(x.strip() for x in self._defaults):
            return "", ""
        return subject, body


class PaymentsSettingsDialog(PrismDialog):
    def __init__(self, inquiry_settings: dict, senders: list, parent=None):
        super().__init__(i18n.t("Reminder settings"), i18n.t(
            "When payment reminders go, from where, and what they say."), icon="bell", parent=parent)
        self.setWindowTitle(i18n.t("Reminder settings"))
        self.ps = PS.settings_of(inquiry_settings)
        self.server = QCheckBox(i18n.t("Send reminders from Prism's server, on their dates — even when Prism is closed"))
        self.server.setChecked(self.ps["server"])
        self.body.addWidget(self.server)
        form = QFormLayout()
        self.sender = QComboBox()
        for account in senders:
            address = account.get("address", "")
            self.sender.addItem(address, address)
        if not senders:
            self.sender.addItem(i18n.t("No sending account yet — set one up in Email Outreach"), "")
        self.sender.setCurrentIndex(max(self.sender.findData(self.ps["sender"]), 0))
        self.hour = QSpinBox()
        self.hour.setRange(6, 21)
        self.hour.setValue(self.ps["hour"])
        self.hour.setSuffix(":00")
        self.credit = QSpinBox()
        self.credit.setRange(0, 365)
        self.credit.setValue(self.ps["credit_days"])
        self.credit.setSuffix(i18n.t(" days"))
        form.addRow(i18n.t("Send from:"), self.sender)
        form.addRow(i18n.t("At about:"), self.hour)
        form.addRow(i18n.t("Usual credit:"), self.credit)
        self.body.addLayout(form)

        self.body.addWidget(C.kicker(i18n.t("The reminders")))
        grid = QGridLayout()
        grid.addWidget(C.label(i18n.t("Days from the due date"), role="meta"), 0, 2)
        grid.addWidget(C.label(i18n.t("Statement attached"), role="meta"), 0, 3)
        self.rows = []
        for n, r in enumerate(self.ps["rungs"], start=1):
            name = PS.RUNG_NAMES[r["key"]]
            on = QCheckBox(i18n.t(name))
            on.setChecked(r["on"])
            days = QSpinBox()
            days.setRange(-30, 365)
            days.setValue(r["days"])
            attach = QCheckBox()
            attach.setChecked(r["attach"])
            words = C.button(i18n.t("Wording…"), "tertiary", small=True)
            row = {"key": r["key"], "on": on, "days": days, "attach": attach, "subject": r["subject"], "body": r["body"]}
            words.clicked.connect(lambda _c=False, row=row: self._edit_words(row))
            grid.addWidget(on, n, 0, 1, 2)
            grid.addWidget(days, n, 2)
            grid.addWidget(attach, n, 3)
            grid.addWidget(words, n, 4)
            self.rows.append(row)
        self.body.addLayout(grid)
        note = C.label(i18n.t(
            "A reply from the customer stops their reminders and puts them on Call today. Paid, paused or promised invoices are "
            "updated on the server the next time the Payments view is open."), role="meta", wrap=True)
        self.body.addWidget(note)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Save"), "primary", on_click=self._accept))

    def _edit_words(self, row: dict):
        dialog = WordingDialog(PS.RUNG_NAMES[row["key"]], row["key"], row["subject"], row["body"], self)
        if self._run(dialog):
            row["subject"], row["body"] = dialog.value()

    def _run(self, dialog) -> bool:
        """Tests replace this."""
        return dialog.exec() == PrismDialog.Accepted

    def value(self) -> dict:
        rungs = [{"key": r["key"], "on": r["on"].isChecked(), "days": r["days"].value(), "attach": r["attach"].isChecked(),
                  "subject": r["subject"], "body": r["body"]} for r in self.rows]
        return {"server": self.server.isChecked(), "sender": self.sender.currentData() or "", "hour": self.hour.value(),
                "credit_days": self.credit.value(), "rungs": rungs, "mailbox_id": self.ps["mailbox_id"],
                "mailbox_for": self.ps["mailbox_for"]}

    def problem(self) -> str:
        v = self.value()
        if v["server"] and not v["sender"]:
            return "Pick the account the reminders go from — set one up in Email Outreach first."
        return PS.rungs_problem(v["rungs"]) if v["server"] else ""

    def _accept(self):
        problem = self.problem()
        if problem:
            QMessageBox.information(self, i18n.t("Reminder settings"), i18n.t(problem))
            return
        self.accept()
