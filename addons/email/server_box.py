"""
Email Outreach — the settings of a send from Prism's server
───────────────────────────────────────────────────────────
What the compose window's Pace and limits card shows when "Send from Prism's server" is ticked (29-Nov-2026, the owner: "i dont think it
is rightly designed, copy the architecture from the internet"). Laid out as GMass, Instantly, lemlist and Smartlead lay theirs out
(docs/EMAIL_SERVER_SEND_GAPS.md), in four groups and one line that says when it will be done:

    WHEN        start (now, or a date and time), time zone, days of the week, hours; presets "Office hours" / "Any time"
    SPEED       up to N a day from the account; wait X to Y minutes between e-mails (a minimum plus a random extra)
    SAFETY      pause when more than N% bounce; one-click unsubscribe; a copy in the Sent folder
    FOLLOW-UPS  up to three, each N days after the one before, only to people who have not replied; stop on an out-of-office too
    ─           "40 people · about 20 a day · first e-mails done around Tue 2 Dec 14:00 · follow-ups until about Sun 7 Dec"
                [Send me a test]  Preview as [Asha ▾]

Defaults are the others' (office hours Monday to Saturday 09:00-19:00 India time, 20 a day, 3 to 6 minutes apart, pause at 5% bounces,
unsubscribe on) and what the owner chose last time (email_config.server_settings). A plain widget: the window does the calls.
"""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateTimeEdit, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget)

import i18n
import theme
from addons.email import server_send
from widgets import controls as C

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ZONES = (("India (IST)", "Asia/Kolkata"), ("UAE (GST)", "Asia/Dubai"), ("Singapore", "Asia/Singapore"), ("UK (London)", "Europe/London"),
         ("Germany (Berlin)", "Europe/Berlin"), ("US East (New York)", "America/New_York"), ("US West (Los Angeles)", "America/Los_Angeles"),
         ("Australia (Sydney)", "Australia/Sydney"))
PRESETS = (("Office hours — Mon to Sat, 09:00 to 19:00", ([0, 1, 2, 3, 4, 5], 9, 19)),
           ("Weekdays — Mon to Fri, 09:00 to 18:00", ([0, 1, 2, 3, 4], 9, 18)),
           ("Any day, any time", ([0, 1, 2, 3, 4, 5, 6], 0, 24)),
           ("Custom", None))
DEFAULTS = {"timezone": "Asia/Kolkata", "days": [0, 1, 2, 3, 4, 5], "start_hour": 9, "end_hour": 19, "daily_cap": 20,
            "gap_min_seconds": 180, "gap_max_seconds": 360, "bounce_pause_percent": 5, "one_click_unsubscribe": True,
            "stop_on_auto_reply": True}
SAFE_A_DAY = 30
MAX_FOLLOWUPS = 3


def _kicker(text: str) -> QLabel:
    return C.label(text, level="SUPPORT", weight=600, colour=theme.NEUTRAL[700])


class FollowUpRow(QFrame):
    removeRequested = Signal(object)
    changed = Signal()

    def __init__(self, number: int, data: dict | None = None, parent=None):
        super().__init__(parent)
        data = data or {}
        self.setObjectName("followUp")
        self.setStyleSheet(f"QFrame#followUp {{ background: {theme.CARD}; border: 1px solid {theme.HAIRLINE}; border-radius: 10px; }}")
        col = QVBoxLayout(self)
        col.setContentsMargins(theme.SPACE_3, theme.SPACE_2, theme.SPACE_3, theme.SPACE_2)
        col.setSpacing(theme.SPACE_2)
        top = QHBoxLayout()
        top.setSpacing(theme.SPACE_2)
        self.title = C.label("", level="BODY", weight=500, colour=theme.INK)
        top.addWidget(self.title)
        self.days = QSpinBox()
        self.days.setRange(1, 60)
        self.days.setValue(int(data.get("after_days") or 3))
        self.days.valueChanged.connect(self.changed.emit)
        top.addWidget(self.days)
        self.when = QLabel(i18n.t("days later, if they have not replied"))
        top.addWidget(self.when)
        top.addStretch(1)
        top.addWidget(C.button(i18n.t("Remove"), "tertiary", small=True, on_click=lambda _=False: self.removeRequested.emit(self)))
        col.addLayout(top)
        self.subject = QLineEdit(data.get("subject") or "")
        self.subject.setPlaceholderText(i18n.t("Subject — leave empty to reply in the same thread (Re: …)"))
        col.addWidget(self.subject)
        self.body = QPlainTextEdit(data.get("body") or "")
        self.body.setPlaceholderText(i18n.t("Hi {name}, just following up on my last e-mail…"))
        self.body.setFixedHeight(84)
        self.body.textChanged.connect(self.changed.emit)
        col.addWidget(self.body)
        self.set_number(number)

    def set_number(self, number: int) -> None:
        self.title.setText(i18n.t("Follow-up {n}").format(n=number))

    def value(self) -> dict:
        return {"after_days": self.days.value(), "subject": self.subject.text().strip(), "body": self.body.toPlainText().strip()}


class ServerSendBox(QWidget):
    changed = Signal()
    testRequested = Signal()
    previewRequested = Signal(int)          # which recipient to show it as

    def __init__(self, saved: dict | None = None, address: str = "", parent=None):
        super().__init__(parent)
        s = {**DEFAULTS, **(saved or {})}
        self._recipients: list = []
        self._server_today = None
        self._address = address
        col = QVBoxLayout(self)
        col.setContentsMargins(0, theme.SPACE_2, 0, 0)
        col.setSpacing(theme.SPACE_3)

        # ── WHEN ─────────────────────────────────────────────────────────
        col.addWidget(_kicker(i18n.t("WHEN")))
        when = QGridLayout()
        when.setHorizontalSpacing(theme.SPACE_3)
        when.setVerticalSpacing(theme.SPACE_2)
        self.start_box = QComboBox()
        self.start_box.addItems([i18n.t("Now"), i18n.t("At a date and time")])
        self.start_edit = QDateTimeEdit()
        self.start_edit.setDisplayFormat("dd MMM yyyy  HH:mm")
        self.start_edit.setCalendarPopup(True)
        soon = QDateTime.currentDateTime().addSecs(3600)
        self.start_edit.setDateTime(soon.addSecs(-soon.time().second()))
        self.start_edit.setMinimumDateTime(QDateTime.currentDateTime())
        when.addWidget(QLabel(i18n.t("Start")), 0, 0)
        when.addLayout(self._row(self.start_box, self.start_edit), 0, 1)
        self.zone_box = QComboBox()
        for label, zone in ZONES:
            self.zone_box.addItem(i18n.t(label), zone)
        i = self.zone_box.findData(s["timezone"])
        self.zone_box.setCurrentIndex(i if i >= 0 else 0)
        when.addWidget(QLabel(i18n.t("Time zone")), 1, 0)
        when.addLayout(self._row(self.zone_box), 1, 1)
        self.preset_box = QComboBox()
        for label, _v in PRESETS:
            self.preset_box.addItem(i18n.t(label))
        when.addWidget(QLabel(i18n.t("Send on")), 2, 0)
        when.addLayout(self._row(self.preset_box), 2, 1)
        self.day_checks = []
        for name in DAY_NAMES:
            box = QCheckBox(i18n.t(name))
            self.day_checks.append(box)
        when.addLayout(self._row(*self.day_checks), 3, 1)
        self.start_hour = QSpinBox()
        self.start_hour.setRange(0, 23)
        self.start_hour.setSuffix(":00")
        self.end_hour = QSpinBox()
        self.end_hour.setRange(1, 24)
        self.end_hour.setSuffix(":00")
        when.addWidget(QLabel(i18n.t("Hours")), 4, 0)
        when.addLayout(self._row(self.start_hour, QLabel(i18n.t("to")), self.end_hour), 4, 1)
        when.setColumnStretch(1, 1)
        col.addLayout(when)

        # ── SPEED ────────────────────────────────────────────────────────
        col.addWidget(_kicker(i18n.t("SPEED")))
        speed = QGridLayout()
        speed.setHorizontalSpacing(theme.SPACE_3)
        speed.setVerticalSpacing(theme.SPACE_2)
        self.cap = QSpinBox()
        self.cap.setRange(0, 10000)
        self.cap.setSpecialValueText(i18n.t("no limit"))
        self.cap.setValue(int(s["daily_cap"]))
        self.cap_words = QLabel("")
        speed.addWidget(QLabel(i18n.t("Up to")), 0, 0)
        speed.addLayout(self._row(self.cap, self.cap_words), 0, 1)
        self.today_note = C.label("", level="SUPPORT", colour=theme.MUTE, wrap=True)
        speed.addWidget(self.today_note, 3, 1)
        self.gap_min = QDoubleSpinBox()
        self.gap_max = QDoubleSpinBox()
        for box, seconds in ((self.gap_min, s["gap_min_seconds"]), (self.gap_max, s["gap_max_seconds"])):
            box.setRange(0.5, 120.0)
            box.setDecimals(1)
            box.setSingleStep(0.5)
            box.setValue(round(float(seconds) / 60.0, 1))
        speed.addWidget(QLabel(i18n.t("Wait")), 1, 0)
        speed.addLayout(self._row(self.gap_min, QLabel(i18n.t("to")), self.gap_max, QLabel(i18n.t("minutes between e-mails"))), 1, 1)
        self.cap_warning = C.label(i18n.t("More than about 30 cold e-mails a day from one address, or sending without a limit, can land "
                                          "in spam and get the domain blocked. For more, use a second domain kept for outreach."),
                                   level="SUPPORT", colour=theme.WARN_INK, wrap=True)
        speed.addWidget(self.cap_warning, 2, 1)
        speed.setColumnStretch(1, 1)
        col.addLayout(speed)

        # ── SAFETY ───────────────────────────────────────────────────────
        col.addWidget(_kicker(i18n.t("SAFETY")))
        self.bounce_check = QCheckBox(i18n.t("Pause the send if more than"))
        self.bounce_pct = QSpinBox()
        self.bounce_pct.setRange(1, 50)
        self.bounce_pct.setSuffix("%")
        pct = int(s["bounce_pause_percent"])
        self.bounce_check.setChecked(pct > 0)
        self.bounce_pct.setValue(pct or 5)
        col.addLayout(self._row(self.bounce_check, self.bounce_pct, QLabel(i18n.t("of the e-mails bounce"))))
        self.unsub_check = QCheckBox(i18n.t("One-click unsubscribe link (Gmail and Outlook show an Unsubscribe button)"))
        self.unsub_check.setChecked(bool(s["one_click_unsubscribe"]))
        col.addWidget(self.unsub_check)
        self.sent_check = QCheckBox(i18n.t("Keep a copy of each e-mail in the account's Sent folder"))
        self.sent_check.setChecked(bool(s.get("copy_to_sent", True)))
        col.addWidget(self.sent_check)

        # ── FOLLOW-UPS ───────────────────────────────────────────────────
        col.addWidget(_kicker(i18n.t("FOLLOW-UPS")))
        self.followups_col = QVBoxLayout()
        self.followups_col.setSpacing(theme.SPACE_2)
        col.addLayout(self.followups_col)
        self.rows: list = []
        self.add_btn = C.button(i18n.t("Add a follow-up"), "secondary", icon_name="plus", small=True, on_click=lambda _=False: self.add_followup())
        self.followup_note = C.label(i18n.t("Sent in the same thread, only to people who have not replied. A reply stops them."),
                                     level="SUPPORT", colour=theme.MUTE, wrap=True)
        col.addLayout(self._row(self.add_btn, self.followup_note))
        self.auto_check = QCheckBox(i18n.t("Also stop someone's follow-ups when they send an out-of-office reply"))
        self.auto_check.setChecked(bool(s["stop_on_auto_reply"]))
        col.addWidget(self.auto_check)
        for f in (s.get("followups") or [])[:MAX_FOLLOWUPS]:
            self.add_followup(f)

        # ── when it will be done, and a look before it goes ──────────────
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color: {theme.HAIRLINE};")
        col.addWidget(line)
        self.estimate = C.label("", level="BODY", weight=500, colour=theme.INK, wrap=True)
        col.addWidget(self.estimate)
        self.test_btn = C.button(i18n.t("Send me a test"), "secondary", icon_name="send", small=True,
                                 on_click=lambda _=False: self.testRequested.emit())
        self.preview_box = QComboBox()
        self.preview_box.setMinimumWidth(180)
        self.preview_btn = C.button(i18n.t("Preview"), "secondary", icon_name="eye", small=True,
                                    on_click=lambda _=False: self.previewRequested.emit(max(0, self.preview_box.currentIndex())))
        col.addLayout(self._row(self.test_btn, QLabel(i18n.t("Preview as")), self.preview_box, self.preview_btn))

        self._apply_preset_from(s["days"], s["start_hour"], s["end_hour"])
        for w in (self.start_box, self.zone_box):
            w.currentIndexChanged.connect(self._sync)
        self.preset_box.currentIndexChanged.connect(self._preset_picked)
        for w in self.day_checks:
            w.toggled.connect(self._custom)
        for w in (self.start_hour, self.end_hour):
            w.valueChanged.connect(self._custom)
        for w in (self.cap, self.bounce_pct):
            w.valueChanged.connect(self._sync)
        for w in (self.gap_min, self.gap_max):
            w.valueChanged.connect(self._sync)
        for w in (self.bounce_check, self.unsub_check, self.sent_check, self.auto_check):
            w.toggled.connect(self._sync)
        self.start_edit.dateTimeChanged.connect(self._sync)
        self._sync()

    @staticmethod
    def _row(*widgets):
        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(theme.SPACE_2)
        for w in widgets:
            lay.addWidget(w)
        lay.addStretch(1)
        return lay

    # -- the schedule presets ----------------------------------------------------
    def _apply_preset_from(self, days, start, end) -> None:
        self._setting = True
        for i, box in enumerate(self.day_checks):
            box.setChecked(i in (days or []))
        self.start_hour.setValue(int(start))
        self.end_hour.setValue(int(end))
        match = next((i for i, (_l, v) in enumerate(PRESETS) if v and (sorted(v[0]), v[1], v[2]) == (sorted(days or []), start, end)),
                     len(PRESETS) - 1)
        self.preset_box.setCurrentIndex(match)
        self._setting = False

    def _preset_picked(self, index: int) -> None:
        if getattr(self, "_setting", False):
            return
        value = PRESETS[index][1]
        if value:
            self._apply_preset_from(*value)
        self._sync()

    def _custom(self, *_a) -> None:
        if getattr(self, "_setting", False):
            return
        self._setting = True
        self.preset_box.setCurrentIndex(len(PRESETS) - 1)
        self._setting = False
        self._sync()

    # -- follow-ups ------------------------------------------------------------------
    def add_followup(self, data: dict | None = None):
        if len(self.rows) >= MAX_FOLLOWUPS:
            return None
        row = FollowUpRow(len(self.rows) + 1, data)
        row.removeRequested.connect(self._remove_followup)
        row.changed.connect(self._sync)
        self.rows.append(row)
        self.followups_col.addWidget(row)
        self._sync()
        return row

    def _remove_followup(self, row) -> None:
        if row in self.rows:
            self.rows.remove(row)
            self.followups_col.removeWidget(row)
            row.hide()
            row.deleteLater()
        for i, r in enumerate(self.rows):
            r.set_number(i + 1)
        self._sync()

    # -- what the window asks ------------------------------------------------------
    def set_recipients(self, recipients: list) -> None:
        self._recipients = list(recipients or ())
        current = self.preview_box.currentIndex()
        self.preview_box.blockSignals(True)
        self.preview_box.clear()
        for r in self._recipients[:200]:
            self.preview_box.addItem(r.get("name") or r.get("email", ""))
        self.preview_box.setCurrentIndex(min(max(current, 0), self.preview_box.count() - 1))
        self.preview_box.blockSignals(False)
        self._sync()

    def set_server_today(self, sent: int | None) -> None:
        """How many have already gone from this address today, on the server (it counts against the daily limit)."""
        self._server_today = sent
        self._sync()

    def start_at(self) -> float:
        if self.start_box.currentIndex() == 0:
            return 0.0
        when = self.start_edit.dateTime().toSecsSinceEpoch()
        return float(when) if when > time.time() else 0.0

    def followups(self) -> list:
        return [r.value() for r in self.rows]

    def values(self) -> dict:
        """Everything the server needs for this send's schedule, speed, safety and follow-ups."""
        low = int(round(self.gap_min.value() * 60))
        return {"start_at": self.start_at(), "timezone": self.zone_box.currentData(),
                "days": [i for i, b in enumerate(self.day_checks) if b.isChecked()],
                "start_hour": self.start_hour.value(), "end_hour": self.end_hour.value(), "daily_cap": self.cap.value(),
                "gap_min_seconds": low, "gap_max_seconds": max(low, int(round(self.gap_max.value() * 60))),
                "bounce_pause_percent": self.bounce_pct.value() if self.bounce_check.isChecked() else 0,
                "one_click_unsubscribe": self.unsub_check.isChecked(), "copy_to_sent": self.sent_check.isChecked(),
                "stop_on_auto_reply": self.auto_check.isChecked(), "followups": self.followups()}

    def remembered(self) -> dict:
        """What is kept for next time (not the start time)."""
        v = self.values()
        v.pop("start_at", None)
        return v

    def problem(self) -> str:
        """Why this cannot be sent yet, or ""."""
        v = self.values()
        if not v["days"]:
            return i18n.t("Pick at least one day to send on.")
        if v["start_hour"] >= v["end_hour"]:
            return i18n.t("The sending hours must start before they end.")
        empty = [i + 1 for i, f in enumerate(v["followups"]) if not f["body"]]
        if empty:
            return i18n.t("Follow-up {n} has no text.").format(n=empty[0])
        return ""

    def summary(self) -> str:
        v = self.values()
        days = [DAY_NAMES[d] for d in v["days"]]
        when = (i18n.t("every day") if len(days) == 7 else
                i18n.t("{a} to {b}").format(a=i18n.t(days[0]), b=i18n.t(days[-1])) if days and v["days"] == list(range(v["days"][0], v["days"][-1] + 1))
                else ", ".join(i18n.t(d) for d in days))
        hours = i18n.t("any time") if (v["start_hour"], v["end_hour"]) == (0, 24) else "%02d:00–%02d:00" % (v["start_hour"], v["end_hour"] % 24)
        cap = i18n.t("no daily limit") if not v["daily_cap"] else i18n.t("up to {n} a day").format(n=v["daily_cap"])
        bits = [i18n.t("from Prism's server"), f"{when} {hours}", cap,
                i18n.t("{a:g}–{b:g} min apart").format(a=v["gap_min_seconds"] / 60, b=v["gap_max_seconds"] / 60)]
        if v["followups"]:
            bits.append(i18n.t("{n} follow-up(s)").format(n=len(v["followups"])))
        return " · ".join(bits)

    def _sync(self, *_a) -> None:
        self.start_edit.setEnabled(self.start_box.currentIndex() == 1)
        self.bounce_pct.setEnabled(self.bounce_check.isChecked())
        if self.gap_max.value() < self.gap_min.value():
            self.gap_max.setValue(self.gap_min.value())
        cap = self.cap.value()
        self.cap_words.setText(i18n.t("a day from {address}").format(address=self._address))
        self.today_note.setText("" if self._server_today is None else
                                i18n.t("{n} sent from it today on the server; they count toward today's limit.").format(n=self._server_today))
        self.today_note.setVisible(self._server_today is not None)
        self.cap_warning.setVisible(cap == 0 or cap > SAFE_A_DAY)
        self.add_btn.setEnabled(len(self.rows) < MAX_FOLLOWUPS)
        self.auto_check.setVisible(bool(self.rows))
        self.preview_box.setEnabled(bool(self._recipients))
        self.preview_btn.setEnabled(bool(self._recipients))
        self.estimate.setText(self.estimate_words())
        self.changed.emit()

    def estimate_words(self) -> str:
        n = len(self._recipients)
        if not n:
            return i18n.t("Add people to see when it will be done.")
        problem = self.problem()
        if problem:
            return problem
        v = self.values()
        e = server_send.estimate(n, v, sent_today=self._server_today or 0)
        words = [i18n.t("{n} people").format(n=n),
                 i18n.t("about {k} a day").format(k=e["per_day"]),
                 i18n.t("first e-mails done around {when}").format(when=e["finish"].strftime("%a %d %b %H:%M"))]
        if e.get("followups_until"):
            words.append(i18n.t("follow-ups until about {when}").format(when=e["followups_until"].strftime("%a %d %b")))
        return " · ".join(words)
