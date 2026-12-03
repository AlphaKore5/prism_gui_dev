"""
Inquiry — Reminder settings (the Payments view)
───────────────────────────────────────────────
Whether payment reminders go from Prism's server on their dates (with Prism closed), from which of the owner's sending accounts, at
what hour, and the ladder itself: which reminders go, how many days from the due date, which carry the statement of account, and the
words of each (Prism's wording until the owner writes their own). Saved under cfg["inquiry"]["payments"] (payment_server.settings_of).

WhatsApp (phase 3, 1-Dec-2026): which reminders also go to the customer's WhatsApp, the UPI ID and name the QR pays, and whether the
owner's WhatsApp is ready (one number connected, the reminder message approved by Meta) -- with a button that sends the message to Meta.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QSpinBox,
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
        grid.addWidget(C.label(i18n.t("WhatsApp too"), role="meta"), 0, 4)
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
            wa = QCheckBox()
            wa.setChecked(r["wa"])
            words = C.button(i18n.t("Wording…"), "tertiary", small=True)
            row = {"key": r["key"], "on": on, "days": days, "attach": attach, "wa": wa, "subject": r["subject"], "body": r["body"]}
            words.clicked.connect(lambda _c=False, row=row: self._edit_words(row))
            grid.addWidget(on, n, 0, 1, 2)
            grid.addWidget(days, n, 2)
            grid.addWidget(attach, n, 3)
            grid.addWidget(wa, n, 4)
            grid.addWidget(words, n, 5)
            self.rows.append(row)
        self.body.addLayout(grid)
        note = C.label(i18n.t(
            "A reply from the customer stops their reminders and puts them on Call today. Paid, paused or promised invoices are "
            "updated on the server the next time the Payments view is open."), role="meta", wrap=True)
        self.body.addWidget(note)
        self._build_whatsapp()
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Save"), "primary", on_click=self._accept))

    # ── WhatsApp ──
    def _build_whatsapp(self) -> None:
        self.body.addWidget(C.kicker(i18n.t("WhatsApp")))
        self.whatsapp = QCheckBox(i18n.t("Also send the ticked reminders to the customer's WhatsApp, with a UPI QR for the amount pending"))
        self.whatsapp.setChecked(self.ps["whatsapp"])
        self.body.addWidget(self.whatsapp)
        form = QFormLayout()
        self.upi_vpa = QLineEdit(self.ps["upi_vpa"])
        self.upi_vpa.setPlaceholderText("yourcompany@bank")
        self.upi_name = QLineEdit(self.ps["upi_name"])
        form.addRow(i18n.t("Your UPI ID:"), self.upi_vpa)
        form.addRow(i18n.t("Name on the QR:"), self.upi_name)
        self.body.addLayout(form)
        self.body.addWidget(C.label(i18n.t(
            "Plain UPI: the money goes straight to your account and Prism is not told when it arrives. A customer who taps "
            "\"Already paid\" or writes back goes on Call today, and you mark the invoice paid. Meta charges for each WhatsApp "
            "reminder; e-mail stays free."), role="meta", wrap=True))
        line = QHBoxLayout()
        self.wa_status = C.label(i18n.t("Check whether your WhatsApp is ready to send reminders."), role="meta", wrap=True)
        line.addWidget(self.wa_status, 1)
        self.wa_check = C.button(i18n.t("Check"), "tertiary", small=True, on_click=lambda: self._ask_server(PS.WHATSAPP_ROUTES[0]))
        self.wa_submit = C.button(i18n.t("Send the message to Meta"), "tertiary", small=True,
                                  on_click=lambda: self._ask_server(PS.WHATSAPP_ROUTES[1]))
        line.addWidget(self.wa_check)
        line.addWidget(self.wa_submit)
        self.body.addLayout(line)
        self._wa_worker = None

    def _ask_server(self, route: str) -> None:
        if self._wa_worker is not None:
            return
        from addons.inquiry.workers import PaymentWhatsAppWorker
        worker = PaymentWhatsAppWorker(route)
        self._wa_worker = worker
        worker.done.connect(self._show_whatsapp)
        worker.failed.connect(self._whatsapp_failed)
        self.wa_status.setText(i18n.t("Asking Prism's server…"))
        self._start_worker(worker)

    def _start_worker(self, worker) -> None:
        """Tests replace this with `worker.run()`."""
        worker.start()

    def _show_whatsapp(self, state: dict) -> None:
        self._wa_worker = None
        self.wa_status.setText(PS.whatsapp_text(state))
        self.wa_submit.setVisible(not state.get("ready") and state.get("template") not in ("APPROVED", "PENDING", "IN_APPEAL")
                                  and state.get("numbers") == 1)

    def _whatsapp_failed(self, message: str, reason: str) -> None:
        self._wa_worker = None
        if reason == "FEATURE_NOT_LICENSED":
            message = "Your licence does not include Email inquiry automation on Prism's server. Ask Alphakore."
        self.wa_status.setText(i18n.t("Prism's server: {why}").replace("{why}", i18n.t(message)))

    def _edit_words(self, row: dict):
        dialog = WordingDialog(PS.RUNG_NAMES[row["key"]], row["key"], row["subject"], row["body"], self)
        if self._run(dialog):
            row["subject"], row["body"] = dialog.value()

    def _run(self, dialog) -> bool:
        """Tests replace this."""
        return dialog.exec() == PrismDialog.Accepted

    def value(self) -> dict:
        rungs = [{"key": r["key"], "on": r["on"].isChecked(), "days": r["days"].value(), "attach": r["attach"].isChecked(),
                  "wa": r["wa"].isChecked(), "subject": r["subject"], "body": r["body"]} for r in self.rows]
        return {"server": self.server.isChecked(), "sender": self.sender.currentData() or "", "hour": self.hour.value(),
                "credit_days": self.credit.value(), "rungs": rungs, "mailbox_id": self.ps["mailbox_id"],
                "mailbox_for": self.ps["mailbox_for"], "whatsapp": self.whatsapp.isChecked(),
                "upi_vpa": self.upi_vpa.text().strip(), "upi_name": self.upi_name.text().strip()}

    def problem(self) -> str:
        v = self.value()
        if v["server"] and not v["sender"]:
            return "Pick the account the reminders go from — set one up in Email Outreach first."
        if v["whatsapp"] and not v["server"]:
            return "WhatsApp reminders go from Prism's server: tick sending from the server too."
        if v["whatsapp"] and not PS.upi_ok(v["upi_vpa"]):
            return "Enter your UPI ID for the QR — it looks like yourcompany@bank."
        if v["whatsapp"] and not any(r["wa"] and r["on"] for r in v["rungs"]):
            return "Tick WhatsApp on at least one reminder that is switched on."
        return PS.rungs_problem(v["rungs"]) if v["server"] else ""

    def _accept(self):
        problem = self.problem()
        if problem:
            QMessageBox.information(self, i18n.t("Reminder settings"), i18n.t(problem))
            return
        self.accept()
