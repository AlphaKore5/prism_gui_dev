"""Deadline reminders — the people, their dates, and the one message.

Top to bottom, the order the work is done in: say what the deadline is about,
fix the message (typed, or written once by AI), list who and when, switch on.
While it is on the message is locked; the list can still be changed.
"""
from __future__ import annotations

import datetime
import os
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLineEdit, QMessageBox, QPlainTextEdit, QTableWidget,
    QTableWidgetItem,
)

import core_bridge as CB
import email_config
import i18n
from addons.email import reminders as R
from dialogs.base import PrismDialog
from widgets import controls as C
from widgets.loader import busy_button
from workers import DraftWorker

NAME, EMAIL, DATE, DONE, STATUS = range(5)
_FIELD = {NAME: "name", EMAIL: "email", DATE: "deadline"}


def about_label(key: str) -> str:
    return {"Payment": i18n.t("Payment"),
            "Document submission": i18n.t("Document submission"),
            "Order or delivery": i18n.t("Order or delivery"),
            "Renewal": i18n.t("Renewal"),
            "Something else": i18n.t("Something else")}.get(key, key)


def problem_words(problems: list) -> str:
    out = []
    for code, detail in problems:
        if code == "no_subject":
            out.append(i18n.t("Write a subject."))
        elif code == "no_body":
            out.append(i18n.t("Write the message."))
        elif code == "unknown":
            out.append(i18n.t("Prism cannot fill {word}. Replace it with real "
                              "words.").replace("{word}", detail))
        else:
            out.append(i18n.t("Fill in or remove {word}.").replace("{word}", detail))
    return " ".join(out)


def status_words(person: dict, on: bool, today: datetime.date,
                 cancelling: bool = False) -> str:
    if cancelling:
        return i18n.t("Cancelling on the server…")
    if not R.valid_email(person.get("email", "")):
        return i18n.t("Fix the email address")
    if not person.get("deadline"):
        return i18n.t("Fix the date")
    if person.get("done"):
        return i18n.t("Done: no mail")
    state = person.get("state")
    if state == R.SENT:
        return i18n.t("Sent on {date}").format(
            date=R.show_date(person.get("sent_on", "")))
    if state == R.SENDING:
        return i18n.t("Sending…")
    if state == R.HANDING:
        return i18n.t("Handing to the server…")
    if state == R.SERVER:
        if R.days_late(person, today) >= 1:
            return i18n.t("On the server: goes soon")
        goes = datetime.date.fromisoformat(person["deadline"]) + datetime.timedelta(days=1)
        return i18n.t("On the server: goes {date}").format(
            date=R.show_date(goes.isoformat()))
    if state == R.CHECK:
        return i18n.t("May have gone already. Check your Sent mail first")
    if state == R.FAILED:
        words = (i18n.t("Failed: {error}") if person.get("attempts", 0) >= R.MAX_ATTEMPTS
                 else i18n.t("Failed, will try again: {error}"))
        return words.format(error=person.get("error", ""))
    if R.days_late(person, today) >= 1:
        return (i18n.t("Due: goes at the next check") if on
                else i18n.t("Late: goes when switched on"))
    after = datetime.date.fromisoformat(person["deadline"]) + datetime.timedelta(days=1)
    return i18n.t("Goes on {date}").format(date=R.show_date(after.isoformat()))


class ReminderDialog(PrismDialog):
    def __init__(self, cfg: dict, clock=None, parent=None):
        super().__init__(
            i18n.t("Deadline reminders"),
            i18n.t("The day after a person's deadline, Prism emails them once. "
                   "Prism must be open for this to happen."),
            icon="mail", parent=parent, closable=False, scrollable=True)
        self.setWindowTitle(i18n.t("Deadline reminders"))
        self.resize(920, 860)
        self.setMinimumSize(640, 560)
        self.cfg = cfg
        self.clock = clock
        self._worker = None
        self._filling = False
        self._broken = ""
        try:
            self.data = R.load(cfg)
        except R.StoreError as e:
            self.data, self._broken = R.default(), str(e)
        # Who was already due when the window opened. Anyone who becomes due
        # because of an edit made here is asked about before they are mailed.
        self._seen_due = self._due_ids() if self.data["on"] else set()
        if clock is not None:
            clock.pause()
            clock.changed.connect(self.reload)
        self._build()
        self._show_message()
        self.reload()

    # ── build ─────────────────────────────────────────────────────────────
    def _build(self):
        self.body.addWidget(C.kicker(i18n.t("1. What is the deadline about?")))
        self.about_box = QComboBox()
        for key in R.ABOUT:
            self.about_box.addItem(about_label(key), key)
        self.about_box.setAccessibleName(i18n.t("What is the deadline about?"))
        self.body.addWidget(self.about_box)
        self.details_edit = QPlainTextEdit()
        self.details_edit.setPlaceholderText(i18n.t(
            "What is the mail, and why is it sent? For example: payment for our "
            "invoice is due in 30 days; ask politely for it to be cleared."))
        self.details_edit.setAccessibleName(i18n.t("What the mail is and why"))
        self.details_edit.setFixedHeight(72)
        self.body.addWidget(self.details_edit)
        row = QHBoxLayout()
        self.write_btn = self.button(i18n.t("Write the message with AI"),
                                     on_click=self._write_with_ai)
        row.addWidget(self.write_btn)
        row.addStretch(1)
        self.body.addLayout(row)

        self.body.addWidget(C.kicker(i18n.t("2. The message everyone gets")))
        self.subject_edit = QLineEdit()
        self.subject_edit.setPlaceholderText(i18n.t("Subject"))
        self.subject_edit.setAccessibleName(i18n.t("Subject"))
        self.body.addWidget(self.subject_edit)
        self.body_edit = QPlainTextEdit()
        self.body_edit.setAccessibleName(i18n.t("Message"))
        self.body_edit.setMinimumHeight(170)
        self.body.addWidget(self.body_edit)
        self.body.addWidget(C.label(i18n.t(
            "Prism fills these for each person: {name}, {deadline}, {days_late}."),
            level="SUPPORT", wrap=True))

        self.body.addWidget(C.kicker(i18n.t("3. Who, and by when")))
        add = QHBoxLayout()
        self.name_edit, self.email_edit, self.date_edit = (
            QLineEdit(), QLineEdit(), QLineEdit())
        for edit, words, stretch in (
                (self.name_edit, i18n.t("Name"), 2),
                (self.email_edit, i18n.t("Email"), 3),
                (self.date_edit, i18n.t("Deadline, e.g. 05/12/2026"), 2)):
            edit.setPlaceholderText(words)
            edit.setAccessibleName(words)
            add.addWidget(edit, stretch)
        self.add_btn = self.button(i18n.t("Add"), on_click=self._add_one)
        add.addWidget(self.add_btn)
        self.body.addLayout(add)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([
            i18n.t("Name"), i18n.t("Email"), i18n.t("Deadline"),
            i18n.t("Done"), i18n.t("What happens")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(220)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(STATUS, QHeaderView.Stretch)
        self.table.setColumnWidth(NAME, 130)
        self.table.setColumnWidth(EMAIL, 210)
        self.table.setColumnWidth(DATE, 130)
        self.table.setColumnWidth(DONE, 56)
        self.table.itemChanged.connect(self._cell_changed)
        self.body.addWidget(self.table)

        tools = QHBoxLayout()
        self.csv_btn = self.button(i18n.t("Import a CSV"), on_click=self._pick_csv)
        self.remove_btn = self.button(i18n.t("Remove selected"),
                                      on_click=self._remove_selected)
        self.retry_btn = self.button(i18n.t("Try again"), on_click=self._try_again,
                                     tooltip=i18n.t(
                                         "Mail the selected failed or unsure "
                                         "ones again."))
        for button in (self.csv_btn, self.remove_btn, self.retry_btn):
            tools.addWidget(button)
        tools.addStretch(1)
        self.body.addLayout(tools)
        self.body.addWidget(C.label(i18n.t(
            "Dates are read day first (05/12/2026 is 5 December). Tick Done when "
            "someone has paid or sent what was due, and they are not mailed."),
            level="SUPPORT", wrap=True))

        self.senders = email_config.active_senders(self.cfg)
        self.from_box = QComboBox()
        for account in self.senders:
            self.from_box.addItem(account.get("address", ""))
        self.from_box.setAccessibleName(i18n.t("Send from"))
        chosen = self.from_box.findText(self.data.get("sender", ""))
        self.from_box.setCurrentIndex(max(chosen, 0))
        if len(self.senders) > 1:
            self.body.addWidget(C.kicker(i18n.t("Send from")))
            self.body.addWidget(self.from_box)

        self.server_check = QCheckBox(i18n.t(
            "Send from Prism's server, so Prism can be closed"))
        self.server_check.setChecked(self.data.get("where") == "server")
        self.body.addWidget(self.server_check)

        self.status = C.label("", level="SUPPORT", wrap=True)
        self.body.addWidget(self.status)

        self.close_btn = self.button(i18n.t("Close"), on_click=self.reject)
        self.now_btn = self.button(i18n.t("Check now"), on_click=self._check_now)
        self.switch_btn = self.button(i18n.t("Switch reminders on"), "primary",
                                      on_click=self._switch)
        # Enter in the add row must never switch sending on.
        self.switch_btn.setDefault(False)
        self.switch_btn.setAutoDefault(False)
        self.footer.add_secondary(self.close_btn)
        self.footer.add_secondary(self.now_btn)
        self.footer.set_primary(self.switch_btn)
        self.date_edit.returnPressed.connect(self._add_one)

    # ── show ──────────────────────────────────────────────────────────────
    def _show_message(self):
        self.about_box.setCurrentIndex(
            max(self.about_box.findData(self.data.get("about")), 0))
        self.details_edit.setPlainText(self.data.get("details", ""))
        self.subject_edit.setText(self.data.get("subject", ""))
        self.body_edit.setPlainText(self.data.get("body", ""))

    def reload(self):
        """Read the list again and redraw. The message boxes are left alone."""
        if self.table.state() == QAbstractItemView.EditingState:
            return
        if not self._broken:
            try:
                self.data = R.load(self.cfg)
            except R.StoreError as e:
                self._broken = str(e)
        self._fill_table()
        self._lock()
        if self._broken:
            self.status.setText(i18n.t(
                "The reminder list could not be read, so nothing will be "
                "sent or changed: {error}").format(error=self._broken))
        elif self.data.get("last_error"):
            self.status.setText(i18n.t("Last check: {error}").format(
                error=self._error_words(self.data["last_error"])))
        if not self._broken and not self.data["on"] and self.data.get("cancel"):
            self.status.setText(i18n.t(
                "{n} on the server are not cancelled yet and will still go. "
                "Keep Prism open and online.").format(n=len(self.data["cancel"])))

    @staticmethod
    def _error_words(error: str) -> str:
        if error == "no_account":
            return i18n.t("The sending account is not set up.")
        return error

    def _fill_table(self):
        today = datetime.date.today()
        selected = set(self._selected_ids())
        self._filling = True
        self.table.setRowCount(0)
        for person in self.data["people"]:
            row = self.table.rowCount()
            self.table.insertRow(row)
            locked = person.get("state") in R.BUSY
            shown = (R.show_date(person["deadline"]) if person.get("deadline")
                     else person.get("deadline_text", ""))
            values = {NAME: person.get("name", ""), EMAIL: person.get("email", ""),
                      DATE: shown, DONE: "",
                      STATUS: status_words(
                          person, self.data["on"], today,
                          R.cancelling(self.data, person["id"]))}
            for column, text in values.items():
                item = QTableWidgetItem(text)
                item.setData(Qt.UserRole, person["id"])
                item.setToolTip(text)
                flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
                if column in _FIELD and not locked:
                    flags |= Qt.ItemIsEditable
                if column == DONE:
                    flags |= Qt.ItemIsUserCheckable
                    item.setCheckState(Qt.Checked if person.get("done")
                                       else Qt.Unchecked)
                item.setFlags(flags)
                self.table.setItem(row, column, item)
            if person["id"] in selected:
                for column in values:
                    self.table.item(row, column).setSelected(True)
        self._filling = False

    def _lock(self):
        on, ok = self.data["on"], not self._broken
        for widget in (self.about_box, self.write_btn, self.from_box,
                       self.server_check):
            widget.setEnabled(ok and not on and self._worker is None)
        for widget in (self.details_edit, self.subject_edit, self.body_edit):
            widget.setReadOnly(on or not ok)
        for widget in (self.add_btn, self.csv_btn, self.remove_btn,
                       self.retry_btn, self.table, self.switch_btn):
            widget.setEnabled(ok)
        self.now_btn.setVisible(on and ok)
        self.switch_btn.setText(i18n.t("Switch reminders off") if on
                                else i18n.t("Switch reminders on"))
        self.write_btn.setToolTip(i18n.t(
            "Switch reminders off to change the message.") if on else "")

    # ── the message ───────────────────────────────────────────────────────
    def _save_message(self):
        if self._broken or self.data["on"]:
            return
        fields = {"about": self.about_box.currentData(),
                  "details": self.details_edit.toPlainText().strip(),
                  "subject": self.subject_edit.text().strip(),
                  "body": self.body_edit.toPlainText().strip(),
                  "sender": self.from_box.currentText(),
                  "where": "server" if self.server_check.isChecked() else "pc"}
        self.data = R.update(self.cfg, lambda d: d.update(fields))

    def _write_with_ai(self):
        details = self.details_edit.toPlainText().strip()
        if not details:
            self.status.setText(i18n.t(
                "Say what the mail is and why it is sent first."))
            self.details_edit.setFocus()
            return
        if self.body_edit.toPlainText().strip() and QMessageBox.question(
                self, i18n.t("Write it again?"),
                i18n.t("This replaces the message you have now."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        busy_button(self.write_btn, True, i18n.t("Writing"))
        self.switch_btn.setEnabled(False)
        self.status.setText("")
        self._worker = DraftWorker(
            self.cfg, R.ai_prompt(self.about_box.currentData(), details))
        self._worker.done.connect(self._on_draft)
        self._worker.failed.connect(self._on_draft_failed)
        self._worker.start()

    def _draft_over(self):
        self._worker = None
        busy_button(self.write_btn, False)
        self._lock()

    def _on_draft_failed(self, error: str):
        self._draft_over()
        self.status.setText(i18n.t("Could not write it: {error}").format(error=error))

    def _on_draft(self, draft):
        self._draft_over()
        if getattr(draft, "error", ""):
            self._on_draft_failed(draft.error)
            return
        # Asked for as "TITLE:", because the engine strips a "Subject:" line.
        text = (draft.text or "").replace("TITLE:", "SUBJECT:", 1)
        parsed = CB.mailer.parse_draft(text)
        if not parsed:
            self.status.setText(i18n.t(
                "The answer was not a finished email. Try again, or type it."))
            return
        self.subject_edit.setText(parsed[0])
        self.body_edit.setPlainText(parsed[1])
        self._save_message()
        self.status.setText(i18n.t(
            "Written. Read it and change anything before switching on."))

    # ── the list ──────────────────────────────────────────────────────────
    def _change(self, change):
        self.data = R.update(self.cfg, change)
        self._fill_table()

    def _add_one(self):
        if self._broken:
            return
        person = R.new_person(self.name_edit.text(), self.email_edit.text(),
                              self.date_edit.text())
        if not R.valid_email(person["email"]):
            self.status.setText(i18n.t("That email address is not complete."))
            return
        if not person["deadline"]:
            self.status.setText(i18n.t(
                "Write the deadline as a date, for example 05/12/2026."))
            return
        added = []
        self._change(lambda d: added.append(R.add_people(d, [person])))
        if not added[0]:
            self.status.setText(i18n.t(
                "That address with that deadline is already listed."))
            return
        for edit in (self.name_edit, self.email_edit, self.date_edit):
            edit.clear()
        self.name_edit.setFocus()
        self.status.setText("")

    def _pick_csv(self):
        path, _ = QFileDialog.getOpenFileName(
            self, i18n.t("Choose the list of people and deadlines"), "",
            "CSV (*.csv);;All files (*)")
        if path:
            self._load_csv(path)

    def _load_csv(self, path: str):
        name = os.path.basename(path)
        try:
            people, skipped = R.read_csv(path)
        except Exception as e:                                # noqa: BLE001
            self.status.setText(i18n.t("Could not read {name}: {error}").format(
                name=name, error=e))
            return
        if not people:
            self.status.setText(i18n.t(
                "{name} has no email addresses in it.").format(name=name))
            return
        added = []
        self._change(lambda d: added.append(R.add_people(d, people)))
        words = i18n.t("{n} people added from {name}.").format(n=added[0], name=name)
        unread = sum(1 for p in people if not p["deadline"])
        if unread:
            words += " " + i18n.t("{n} need their date fixed in the table.").format(
                n=unread)
        if skipped:
            words += " " + i18n.t("{n} rows had no email address.").format(n=skipped)
        self.status.setText(words)

    def _cell_changed(self, item):
        if self._filling or self._broken:
            return
        person_id, column = item.data(Qt.UserRole), item.column()
        if column == DONE:
            done = item.checkState() == Qt.Checked
            self._change(lambda d: R.set_done(d, person_id, done))
        elif column in _FIELD:
            value = item.text()
            self._change(lambda d: R.edit_person(d, person_id, _FIELD[column], value))
        self._cancel_now()

    def _selected_ids(self) -> list:
        return sorted({i.data(Qt.UserRole) for i in self.table.selectedItems()})

    def _remove_selected(self):
        ids = set(self._selected_ids())
        if not ids:
            self.status.setText(i18n.t("Click a row in the list first."))
            return
        if QMessageBox.question(
                self, i18n.t("Remove"),
                i18n.t("Remove {n} from the reminder list?").format(n=len(ids)),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._change(lambda d: R.remove(d, ids))
        self._cancel_now()

    def _cancel_now(self):
        """A tick, a new date or a removal reaches the server straight away."""
        if self.clock is not None and self.data.get("cancel"):
            self.clock.check(asked=True, cancel_only=True)

    def _try_again(self):
        ids = set(self._selected_ids())
        counted = []
        self._change(lambda d: counted.append(R.try_again(d, ids)))
        self.status.setText(
            i18n.t("{n} put back in the queue.").format(n=counted[0]) if counted[0]
            else i18n.t("Select a failed or unsure row first."))

    # ── on and off ────────────────────────────────────────────────────────
    def _due_ids(self) -> set:
        return {p["id"] for p in R.due(self.data, datetime.date.today(), time.time())}

    def _switch(self):
        if self._broken:
            return
        if self.data["on"]:
            self._change(lambda d: d.update(on=False))
            self._seen_due = set()
            self._lock()
            if R.on_server(self.data):
                self.status.setText(i18n.t(
                    "Reminders are off. Cancelling the ones on the server: keep "
                    "Prism open and online."))
                if self.clock is not None:
                    self.clock.check(asked=True, cancel_only=True)
            else:
                self.status.setText(i18n.t(
                    "Reminders are off. Nothing will be sent."))
            return
        self._save_message()
        self._fill_table()
        problems = R.message_problems(self.data["subject"], self.data["body"])
        if problems:
            self.status.setText(problem_words(problems))
            return
        usable = [p for p in self.data["people"]
                  if R.complete(p) and not p.get("done")]
        if not usable:
            self.status.setText(i18n.t(
                "Add at least one person with an email address and a deadline."))
            return
        if not email_config.can_send(self.cfg):
            self.status.setText(i18n.t(
                "Set up the sending account first: Email Outreach, Change account."))
            return
        now_due = self._due_ids()
        question = i18n.t(
            "Switch reminders on?\n\nFrom: {sender}\nSubject: {subject}\n\n"
            "{now} are past their deadline and will be mailed now.\n"
            "The others are mailed the day after their deadline, while Prism is "
            "open. Each mail goes without asking you again.").format(
            sender=self.from_box.currentText(), subject=self.data["subject"],
            now=len(now_due))
        if self.server_check.isChecked():
            question = i18n.t(
                "Switch reminders on, from Prism's server?\n\nFrom: {sender}\n"
                "Subject: {subject}\n\n{now} are past their deadline and will be "
                "mailed as soon as the server may.\nThe others are mailed the day "
                "after their deadline, between 09:00 and 18:00, even with Prism "
                "closed.\n\nThe account's password is sent to Prism's server and "
                "kept there encrypted. To stop a mail (Done, a new date, Remove), "
                "Prism must be open and online.").format(
                sender=self.from_box.currentText(),
                subject=self.data["subject"], now=len(now_due))
        if QMessageBox.question(
                self, i18n.t("Deadline reminders"), question,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._change(lambda d: d.update(on=True, last_error=""))
        self._seen_due = now_due
        self._fill_table()
        self._lock()
        self.status.setText(i18n.t("Reminders are on."))
        if self.clock is not None:
            self.clock.check(asked=True)

    def _check_now(self):
        if self.clock is None:
            return
        fresh = self._due_ids() - self._seen_due
        if fresh and not self._confirm_fresh(len(fresh)):
            return
        self._seen_due |= fresh
        if self.clock.check(asked=True):
            self.status.setText(i18n.t("Checking and sending…"))
        elif self.clock.busy():
            self.status.setText(i18n.t("Already sending."))

    def _confirm_fresh(self, n: int) -> bool:
        return QMessageBox.question(
            self, i18n.t("Deadline reminders"),
            i18n.t("{n} you added or changed are already past their deadline. "
                   "Mail them now?").format(n=n),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _ask_about_new_late_ones(self):
        if self._broken:
            return
        self._save_message()
        self.data = R.load(self.cfg)
        fresh = self._due_ids() - self._seen_due if self.data["on"] else set()
        if fresh and not self._confirm_fresh(len(fresh)):
            # Nothing is mailed that was not agreed to: off until they say.
            self.data = R.update(self.cfg, lambda d: d.update(on=False))

    def done(self, result: int):
        """Every way of closing comes through here."""
        if self._worker is not None and self._worker.isRunning():
            self.status.setText(i18n.t(
                "Still writing the message. Close when it is done."))
            return
        try:
            self._ask_about_new_late_ones()
        except (R.StoreError, OSError) as e:
            self._broken = str(e)           # the sender refuses it too
        if self.clock is not None:
            try:
                self.clock.changed.disconnect(self.reload)
            except (RuntimeError, TypeError):
                pass
            self.clock.resume()
            self.clock.check()
        super().done(result)
