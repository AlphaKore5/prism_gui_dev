"""Settings → Calling: turn WhatsApp calling on for the number, choose the hours, see what would stop it working, and read the recent calls.

A customer rings the business from WhatsApp; a person answers in Prism (the call opens in the browser, which carries the sound). A person can ring a customer back once the
customer has said yes. Calls to the business cost the customer nothing and cost Meta nothing; calls the business starts are billed by Meta.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.settings import _COLUMN, _scrolled
from widgets import controls as C

DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


def day_name(day: str) -> str:
    return {"MONDAY": i18n.t("Monday"), "TUESDAY": i18n.t("Tuesday"), "WEDNESDAY": i18n.t("Wednesday"), "THURSDAY": i18n.t("Thursday"), "FRIDAY": i18n.t("Friday"),
            "SATURDAY": i18n.t("Saturday"), "SUNDAY": i18n.t("Sunday")}[day]


def status_words(call: dict) -> str:
    return {"completed": i18n.t("Answered"), "missed": i18n.t("Missed"), "rejected": i18n.t("Declined"), "failed": i18n.t("Did not connect"),
            "cancelled": i18n.t("Not answered"), "answered": i18n.t("On now"), "ringing": i18n.t("Ringing")}.get(call.get("status"), call.get("status") or "")


def length_words(seconds) -> str:
    s = int(seconds or 0)
    if not s:
        return "—"
    return "%d:%02d" % (s // 60, s % 60)


class CallingSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)

        card, cc = ui.card(i18n.t("Calling on this number"), i18n.t("Customers ring you from WhatsApp; you answer in Prism, in your browser. Calls to you are free for them and for you."), width=_COLUMN)
        self.ready = C.label("", level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
        cc.addWidget(self.ready)
        self.enabled = QCheckBox(i18n.t("Let customers call this number on WhatsApp"))
        self.icon = QCheckBox(i18n.t("Show the call button on your WhatsApp profile and chats"))
        self.back = QCheckBox(i18n.t("Let customers ask you to call them back"))
        for w in (self.enabled, self.icon, self.back):
            cc.addWidget(w)
        self.hours_on = QCheckBox(i18n.t("Only accept calls in these hours (customers are told to message you outside them)"))
        cc.addWidget(self.hours_on)
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.SPACE_3)
        self.day_boxes: dict = {}
        for i, day in enumerate(DAYS):
            box = QCheckBox(day_name(day))
            box.setChecked(day != "SUNDAY")
            op, cl = QLineEdit("0900"), QLineEdit("1800")
            for ed in (op, cl):
                ed.setMaxLength(4)
                ed.setFixedWidth(70)
                ed.setMinimumHeight(34)
            grid.addWidget(box, i, 0)
            grid.addWidget(op, i, 1)
            grid.addWidget(QLabel(i18n.t("to")), i, 2)
            grid.addWidget(cl, i, 3)
            self.day_boxes[day] = (box, op, cl)
        grid.setColumnStretch(4, 1)
        cc.addLayout(grid)
        cc.addWidget(C.label(i18n.t("Times are 24-hour, like 0900 and 1800, in India time."), level="META", colour=theme.NEUTRAL[500], wrap=True))
        row = QHBoxLayout()
        self.save_btn = C.button(i18n.t("Save"), "primary", on_click=self.save)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)

        card, hc = ui.card(i18n.t("Recent calls"), "", width=_COLUMN)
        self.history = QVBoxLayout()
        self.history.setSpacing(theme.SPACE_2)
        hc.addLayout(self.history)
        self.history_empty = C.label(i18n.t("No calls yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        hc.addWidget(self.history_empty)
        col.addWidget(card)

        card, nc = ui.card(i18n.t("Good to know"), "", width=_COLUMN)
        for line in (i18n.t("Prism rings only while the WhatsApp screen is open. A call that nobody answers within about a minute shows as missed in the chat."),
                     i18n.t("To ring a customer back, they must have said yes to WhatsApp's \"May we call you?\" message, or have rung you in the last 3 days. Calls you start are billed by Meta."),
                     i18n.t("WhatsApp turns calling on only for numbers that may message 2,000 or more people a day, and not for a number also used in the WhatsApp Business app."),
                     i18n.t("After a call, WhatsApp can write a transcript; Prism adds it to the chat with a short summary.")):
            nc.addWidget(C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        col.addWidget(card)
        col.addStretch(1)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "calls/settings_get", {}, done=self._loaded, failed=lambda m, _d: self.note.error(m))
        ui.call(self, "calls/history", {"limit": 20}, done=self._history, failed=lambda m, _d: None)

    def deactivate(self):
        pass

    def _loaded(self, reply: dict):
        c = reply.get("calling") or {}
        self.enabled.setChecked(c.get("status") == "ENABLED")
        self.icon.setChecked(c.get("call_icon_visibility", "DEFAULT") != "DISABLE_ALL")
        self.back.setChecked(c.get("callback_permission_status") == "ENABLED")
        hours = c.get("call_hours") or {}
        self.hours_on.setChecked(hours.get("status") == "ENABLED")
        for d in hours.get("weekly_operating_hours") or []:
            if d.get("day_of_week") in self.day_boxes:
                box, op, cl = self.day_boxes[d["day_of_week"]]
                box.setChecked(True)
                op.setText(d.get("open_time") or "0900")
                cl.setText(d.get("close_time") or "1800")
        problems = list(reply.get("problems") or [])
        self.ready.setText(("\n".join(problems)) if problems else i18n.t("This number can use WhatsApp calling (daily limit: {t}).").format(t=reply.get("tier") or i18n.t("not known yet")))
        self.ready.setStyleSheet("color: %s;" % (theme.WARN_INK if problems else theme.NEUTRAL[700]))

    def _history(self, reply: dict):
        rows = list(reply.get("calls") or [])
        while self.history.count():
            item = self.history.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for c in rows:
            who = c.get("contact_name") or c.get("contact_phone") or i18n.t("Unknown")
            way = i18n.t("In") if c.get("direction") == "inbound" else i18n.t("Out")
            line = "%s  ·  %s  ·  %s  ·  %s  ·  %s%s" % (short_time(c.get("started_at") or ""), who, way, status_words(c), length_words(c.get("duration_s")),
                                                      ("  ·  " + c["agent_name"]) if c.get("agent_name") else "")
            lab = C.label(line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
            if c.get("summary"):
                lab.setToolTip(c["summary"])
            self.history.addWidget(lab)
        self.history_empty.setVisible(not rows)

    def settings(self) -> dict:
        out = {"status": "ENABLED" if self.enabled.isChecked() else "DISABLED", "call_icon_visibility": "DEFAULT" if self.icon.isChecked() else "DISABLE_ALL",
               "callback_permission_status": "ENABLED" if self.back.isChecked() else "DISABLED"}
        week = [{"day_of_week": day, "open_time": op.text().strip(), "close_time": cl.text().strip()} for day, (box, op, cl) in self.day_boxes.items() if box.isChecked()]
        out["call_hours"] = {"status": "ENABLED" if self.hours_on.isChecked() and week else "DISABLED", "timezone_id": "Asia/Kolkata", "weekly_operating_hours": week}
        return out

    def save(self):
        self.save_btn.setEnabled(False)
        ui.call(self, "calls/settings_save", {"settings": self.settings()}, done=self._saved, failed=lambda m, _d: self._save_failed(m))

    def _saved(self, _reply: dict):
        self.save_btn.setEnabled(True)
        self.note.ok(i18n.t("Saved. WhatsApp can take a few minutes to show it."))

    def _save_failed(self, message: str):
        self.save_btn.setEnabled(True)
        self.note.error(message)
