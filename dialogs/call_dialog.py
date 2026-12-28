"""
Prism — the Call button's two windows
───────────────────────────────────────
`start_call` hands the number to the computer's calling app and opens a small window to note how it went; `CallHistoryDialog` shows every
call noted, from Leads and Inquiry alike (see call_log.py). Neither is modal for the call itself: the owner can keep reading the record
they are talking about.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDateEdit, QHBoxLayout, QListWidget, QListWidgetItem, QPlainTextEdit

import call_log
import i18n
import theme
from dialogs.base import PrismDialog
from widgets import controls as C


def outcome_word(outcome: str) -> str:
    return {"spoke": i18n.t("Spoke"), "no_answer": i18n.t("No answer"), "busy": i18n.t("Busy"),
            "wrong_number": i18n.t("Wrong number")}.get(outcome, outcome)


def _day(iso: str):
    try:
        return date.fromisoformat((iso or "")[:10])
    except ValueError:
        return None


def day_word(iso: str, today: date) -> str:
    day = _day(iso)
    if day is None:
        return ""
    if day == today:
        return i18n.t("today")
    if day == today + timedelta(days=1):
        return i18n.t("tomorrow")
    if day == today - timedelta(days=1):
        return i18n.t("yesterday")
    return "%d %s" % (day.day, day.strftime("%b %Y" if day.year != today.year else "%b"))


def summary(entry: dict) -> str:
    """One line for a record's own history: "No answer · call back 3 Jan — asked for the price list"."""
    text = outcome_word(entry.get("outcome", ""))
    back = _day(entry.get("follow_up"))
    if back:
        text += " · " + i18n.t("call back {day}").format(day="%d %s" % (back.day, back.strftime("%b")))
    note = " ".join((entry.get("note") or "").split())
    return text + (" — " + note if note else "")


def _dial(digits: str) -> None:
    """A seam: tests must never hand a number to the real calling app."""
    QDesktopServices.openUrl(QUrl("tel:" + digits))


def start_call(parent, *, number: str, name: str = "", company: str = "", source: str = "", ref: str = "", on_saved=None):
    """Dial `number` and open the note window. Returns that window, or None when `number` holds nothing that can be dialled."""
    digits = call_log.dial_number(number)
    if not digits:
        return None
    _dial(digits)
    dialog = CallDialog(number=digits, name=name, company=company, source=source, ref=ref, parent=parent)
    if on_saved is not None:
        dialog.saved.connect(on_saved)
    dialog.finished.connect(dialog.deleteLater)
    dialog.setModal(False)
    dialog.show()
    return dialog


class CallDialog(PrismDialog):
    """How did it go? Saves to the shared call history, then tells the screen that started the call."""

    saved = Signal(dict)                      # the entry as call_log wrote it

    def __init__(self, *, number: str, name: str = "", company: str = "", source: str = "", ref: str = "", today: date | None = None,
                 parent=None):
        title = i18n.t("Call {name}").format(name=name or number)
        super().__init__(title, " · ".join(x for x in (number, company) if x), icon="phone", parent=parent)
        self.number, self.name, self.company, self.source, self.ref = number, name, company, source, ref
        self.today = today or date.today()

        self.body.addWidget(C.label(i18n.t("Your computer's calling app has the number. When you hang up, note how it went."),
                                    level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True))
        self.body.addWidget(C.kicker(i18n.t("How it went")))
        self.outcome = C.FilterChips([(k, outcome_word(k)) for k in call_log.OUTCOMES], "spoke")
        self.body.addWidget(self.outcome, 0, Qt.AlignLeft)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(i18n.t("What was said (optional)"))
        self.note.setFixedHeight(84)
        self.body.addWidget(self.note)

        self.body.addWidget(C.kicker(i18n.t("Call back")))
        self.when = C.FilterChips([("none", i18n.t("No")), ("1", i18n.t("Tomorrow")), ("3", i18n.t("In 3 days")),
                                   ("7", i18n.t("In a week")), ("pick", i18n.t("On a date"))], "none")
        self.when.changed.connect(lambda v: self.day.setVisible(v == "pick"))
        self.body.addWidget(self.when, 0, Qt.AlignLeft)
        self.day = QDateEdit()
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("d MMM yyyy")
        self.day.setMinimumDate(QDate(self.today.year, self.today.month, self.today.day))
        self.day.setDate(self.day.minimumDate().addDays(2))
        keep = self.day.sizePolicy()
        keep.setRetainSizeWhenHidden(True)                # the window keeps room for it, so showing it moves nothing
        self.day.setSizePolicy(keep)
        self.day.setVisible(False)
        self.body.addWidget(self.day, 0, Qt.AlignLeft)

        self.error = C.label("", level="SUPPORT", colour=theme.ERR_INK, wrap=True)
        self.error.setVisible(False)
        self.body.addWidget(self.error)
        self.body.addStretch(1)

        self.footer.add_secondary(self.button(i18n.t("I didn't call"), on_click=self.reject))
        self.save_btn = self.button(i18n.t("Save"), "primary", on_click=self.save)
        self.footer.set_primary(self.save_btn)
        self.setMinimumSize(520, 610)                     # the wrapped line makes Qt guess short, and the parts then overlap

    def follow_up(self) -> str:
        choice = self.when.current()
        if choice == "none":
            return ""
        if choice == "pick":
            return self.day.date().toString("yyyy-MM-dd")
        return (self.today + timedelta(days=int(choice))).isoformat()

    def save(self) -> None:
        try:
            entry = call_log.record(number=self.number, name=self.name, company=self.company, source=self.source, ref=self.ref,
                                    outcome=self.outcome.current(), note=self.note.toPlainText(), follow_up=self.follow_up())
        except call_log.CallLogError as e:
            self.error.setText(str(e))
            self.error.setVisible(True)
            return
        self.saved.emit(entry)
        self.accept()


class CallHistoryDialog(PrismDialog):
    """Every call noted, newest first, or only the ones still to be returned, soonest first."""

    def __init__(self, parent=None, on_saved=None, today: date | None = None):
        super().__init__(i18n.t("Call history"), i18n.t("Every call you noted, from Leads and from Inquiry."), icon="phone",
                         parent=parent)
        self.today = today or date.today()
        self._on_saved = on_saved
        self.tabs = C.FilterChips([("all", i18n.t("All")), ("back", i18n.t("To call back"))], "all")
        self.tabs.changed.connect(lambda _v: self.refresh())
        self.body.addWidget(self.tabs, 0, Qt.AlignLeft)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.setWordWrap(True)
        self.list.setStyleSheet("QListWidget { background: transparent; } QListWidget::item { padding: 8px 10px; border-radius: 8px; }"
                                f" QListWidget::item:selected {{ background: {theme.NEUTRAL[100]}; color: {theme.TEXT}; }}")
        self.list.currentItemChanged.connect(lambda _c, _p: self._enable())
        self.body.addWidget(self.list, stretch=1)
        self.empty = C.label("", level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True)
        self.body.addWidget(self.empty)

        row = QHBoxLayout()
        row.setSpacing(theme.SPACE_2)
        self.again_btn = C.button(i18n.t("Call again"), icon_name="phone", on_click=self.call_again)
        self.done_btn = C.button(i18n.t("Mark as called back"), icon_name="check", on_click=self.mark_done)
        row.addWidget(self.again_btn)
        row.addWidget(self.done_btn)
        row.addStretch(1)
        self.body.addLayout(row)
        self.footer.add_secondary(self.button(i18n.t("Close"), on_click=self.reject))
        self.setMinimumSize(640, 540)
        self.refresh()

    def _line(self, entry: dict) -> str:
        who = " · ".join(x for x in (entry.get("name") or entry["number"], entry.get("company")) if x)
        when = day_word(entry.get("at", ""), self.today)
        at = (entry.get("at") or "")[11:16]
        facts = [when + (" " + at if at else ""), {"leads": i18n.t("Leads"), "inquiry": i18n.t("Inquiry")}.get(entry.get("source"), ""),
                 outcome_word(entry.get("outcome", ""))]
        if entry.get("follow_up") and not entry.get("done"):
            facts.append(i18n.t("call back {day}").format(day=day_word(entry["follow_up"], self.today)))
        text = who + "\n" + " · ".join(x for x in facts if x)
        note = " ".join((entry.get("note") or "").split())
        return text + ("\n" + note if note else "")

    def refresh(self) -> None:
        entries = call_log.load()
        back = self.tabs.current() == "back"
        shown = call_log.to_call_back(entries) if back else entries
        self.list.clear()
        for entry in shown:
            item = QListWidgetItem(self._line(entry))
            item.setData(Qt.UserRole, entry)
            self.list.addItem(item)
        if shown:
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(shown))
        self.empty.setText("" if shown else (i18n.t("Nobody is waiting for a call back.") if back else
                                             i18n.t("No calls noted yet. Press Call on a person, a company or an invoice.")))
        self.empty.setVisible(not shown)
        self._enable()

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item is not None else None

    def _enable(self) -> None:
        entry = self.current()
        self.again_btn.setEnabled(entry is not None)
        self.done_btn.setEnabled(bool(entry and entry.get("follow_up") and not entry.get("done")))

    def call_again(self) -> None:
        entry = self.current()
        if entry is None:
            return
        start_call(self, number=entry["number"], name=entry.get("name", ""), company=entry.get("company", ""),
                   source=entry.get("source", ""), ref=entry.get("ref", ""), on_saved=self._saved_again)

    def _saved_again(self, entry: dict) -> None:
        if self._on_saved is not None:
            self._on_saved(entry)
        self.refresh()

    def mark_done(self) -> None:
        entry = self.current()
        if entry is None:
            return
        try:
            call_log.close_follow_up("", entry["id"])
        except call_log.CallLogError as e:
            self.empty.setText(str(e))
            self.empty.setVisible(True)
            return
        self.refresh()
