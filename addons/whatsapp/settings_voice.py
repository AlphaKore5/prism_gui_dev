"""Settings → AI voice agent: a talking AI that answers WhatsApp calls, for the workspaces that choose it (the "AI voice agent" add-on).

It speaks from the same published AI agent that answers the chats (same knowledge, same rules), in the caller's language, and hands the chat to the team when it cannot help or
the caller asks for a person. Every minute costs real money, so each call has a length limit and each month a minutes ceiling. The sound is carried by a separate voice server
that Prism runs; if it is not running, calls keep ringing for the team exactly as before, and this screen says so.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.settings import _COLUMN, _scrolled
from widgets import controls as C

LANGUAGES = (("en-IN", "English"), ("hi-IN", "Hindi"), ("gu-IN", "Gujarati"), ("mr-IN", "Marathi"), ("bn-IN", "Bengali"), ("ta-IN", "Tamil"), ("te-IN", "Telugu"),
             ("kn-IN", "Kannada"), ("ml-IN", "Malayalam"), ("pa-IN", "Punjabi"), ("od-IN", "Odia"))
VOICES = ("priya", "neha", "pooja", "ritu", "kavya", "simran", "shreya", "roopa", "shubh", "aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun")


def minutes_words(minutes) -> str:
    return ("%.1f" % float(minutes or 0)).rstrip("0").rstrip(".") or "0"


def length_words(seconds) -> str:
    s = int(seconds or 0)
    return "%d:%02d" % (s // 60, s % 60) if s else "—"


class VoiceSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self._calls: list = []
        self._bought = True

        card, cc = ui.card(i18n.t("AI voice agent"), i18n.t("A talking AI answers your WhatsApp calls, using what your AI agent knows. Only for the workspaces that choose it; every minute is counted."), width=_COLUMN)
        self.hint = C.label("", level="SUPPORT", colour=theme.WARN_INK, wrap=True)
        cc.addWidget(self.hint)
        self.enabled = QCheckBox(i18n.t("Let the AI voice agent answer WhatsApp calls"))
        cc.addWidget(self.enabled)
        self.mode = QComboBox()
        self.mode.setMinimumHeight(38)
        self.mode.addItem(i18n.t("Answer every call straight away"), "first")
        self.mode.addItem(i18n.t("Answer only when nobody on my team does"), "backup")
        self.mode.currentIndexChanged.connect(lambda _i: self._mode_changed())
        cc.addWidget(ui.field(i18n.t("When"), self.mode))
        self.after = QSpinBox()
        self.after.setRange(0, 25)
        self.after.setMinimumHeight(38)
        self.after.setSuffix(i18n.t(" seconds"))
        self.after_box = ui.field(i18n.t("Wait for my team first"), self.after, i18n.t("WhatsApp lets a call ring for about 30 seconds, so 25 is the most."))
        cc.addWidget(self.after_box)
        self.agent = QComboBox()
        self.agent.setMinimumHeight(38)
        cc.addWidget(ui.field(i18n.t("Speak from"), self.agent, i18n.t("The AI agent whose knowledge and rules it uses. It must be published.")))
        self.language = QComboBox()
        self.language.setMinimumHeight(38)
        for key, label in LANGUAGES:
            self.language.addItem(i18n.t(label), key)
        cc.addWidget(ui.field(i18n.t("Language of the greeting"), self.language, i18n.t("After that it answers in whatever language the caller speaks.")))
        self.voice = QComboBox()
        self.voice.setMinimumHeight(38)
        for v in VOICES:
            self.voice.addItem(v.capitalize(), v)
        cc.addWidget(ui.field(i18n.t("Voice"), self.voice))
        self.greeting = QPlainTextEdit()
        self.greeting.setFixedHeight(64)
        self.greeting.setPlaceholderText(i18n.t("Hello, thank you for calling. How can I help you?"))
        cc.addWidget(ui.field(i18n.t("What it says first"), self.greeting, i18n.t("Leave it empty and it says hello and names your business. Write it in the language chosen above.")))
        self.handoff = QPlainTextEdit()
        self.handoff.setFixedHeight(64)
        self.handoff.setPlaceholderText(i18n.t("A colleague will call you back."))
        cc.addWidget(ui.field(i18n.t("What it says when a person has to take over"), self.handoff))
        self.longest = QSpinBox()
        self.longest.setRange(1, 15)
        self.longest.setMinimumHeight(38)
        self.longest.setSuffix(i18n.t(" minutes"))
        cc.addWidget(ui.field(i18n.t("Longest call"), self.longest, i18n.t("It says goodbye and passes the chat to your team at the limit.")))
        self.cap = QSpinBox()
        self.cap.setRange(0, 100000)
        self.cap.setMinimumHeight(38)
        self.cap.setSpecialValueText(i18n.t("Use everything the add-on includes"))
        self.cap.setSuffix(i18n.t(" minutes a month"))
        cc.addWidget(ui.field(i18n.t("Stop at"), self.cap, i18n.t("A ceiling of your own, below what the add-on includes.")))
        row = QHBoxLayout()
        self.save_btn = C.button(i18n.t("Save"), "primary", on_click=self.save)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)

        card, uc = ui.card(i18n.t("This month"), "", width=_COLUMN)
        self.usage = C.label("", level="BODY", colour=theme.NEUTRAL[800], wrap=True)
        uc.addWidget(self.usage)
        col.addWidget(card)

        card, tc = ui.card(i18n.t("Try it"), i18n.t("Type what a caller might say and see what the agent would answer. No call, no sound."), width=_COLUMN)
        row = QHBoxLayout()
        self.try_text = QLineEdit()
        self.try_text.setMinimumHeight(38)
        self.try_text.setPlaceholderText(i18n.t("What is the price of the gift box?"))
        self.try_text.returnPressed.connect(self.try_it)
        row.addWidget(self.try_text, stretch=1)
        self.try_btn = C.button(i18n.t("Ask"), "secondary", on_click=self.try_it)
        row.addWidget(self.try_btn)
        tc.addLayout(row)
        self.try_answer = C.label("", level="SUPPORT", colour=theme.NEUTRAL[800], wrap=True)
        tc.addWidget(self.try_answer)
        col.addWidget(card)

        card, rc = ui.card(i18n.t("Recent calls it answered"), "", width=_COLUMN)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(theme.SPACE_2)
        rc.addLayout(self.recent_box)
        self.recent_empty = C.label(i18n.t("No call has been answered by the AI yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        rc.addWidget(self.recent_empty)
        col.addWidget(card)

        card, nc = ui.card(i18n.t("Good to know"), "", width=_COLUMN)
        for line in (i18n.t("Callers hear the answer a second or two after they stop speaking, and can talk over the agent to stop it."),
                     i18n.t("It reads your AI agent's knowledge but never changes anything (an order, a booking) during a call: a voice is too easy to mishear."),
                     i18n.t("If it cannot help, or the caller asks for a person, it says so and your team gets the chat as a request for a person."),
                     i18n.t("The transcript and a short summary of every call are kept on the call and noted in the chat."),
                     i18n.t("WhatsApp calling has to be on for the number (Settings, Calling). The AI voice agent comes with its own add-on and minutes.")):
            nc.addWidget(C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        col.addWidget(card)
        col.addStretch(1)
        self._mode_changed()

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "calls/voice/get", {}, done=self._loaded, failed=lambda m, _d: self.note.error(m))
        ui.call(self, "calls/voice/recent", {"limit": 10}, done=lambda r: self._recent(r.get("calls") or []), failed=lambda m, _d: None)

    def deactivate(self):
        pass

    def _mode_changed(self):
        self.after_box.setVisible(self.mode.currentData() == "backup")

    # ── loading and saving ───────────────────────────────────────────────────
    def _loaded(self, reply: dict):
        s = reply.get("settings") or {}
        self._bought = bool(reply.get("bought", True))
        self.agent.clear()
        self.agent.addItem(i18n.t("My default AI agent"), "")
        for a in reply.get("agents") or []:
            self.agent.addItem("%s%s" % (a["name"], "" if a.get("status") == "published" else " (%s)" % i18n.t("not published")), a["id"])
        self.enabled.setChecked(bool(s.get("enabled")))
        self.mode.setCurrentIndex(max(self.mode.findData(s.get("mode") or "first"), 0))
        self.after.setValue(int(s.get("answer_after_s") or 0))
        self.agent.setCurrentIndex(max(self.agent.findData(s.get("agent_id") or ""), 0))
        self.language.setCurrentIndex(max(self.language.findData(s.get("language") or "en-IN"), 0))
        self.voice.setCurrentIndex(max(self.voice.findData(s.get("voice") or "priya"), 0))
        self.greeting.setPlainText(s.get("greeting") or "")
        self.handoff.setPlainText(s.get("handoff_text") or "")
        self.longest.setValue(max(1, int(s.get("max_call_s") or 300) // 60))
        self.cap.setValue(int(s.get("monthly_minutes_cap") or 0))
        self._mode_changed()
        notes = []
        if not self._bought:
            notes.append(i18n.t("The AI voice agent comes with its own add-on. Ask for it under Plan and usage."))
        elif reply.get("worker") != "running":
            notes.append(i18n.t("The voice server is not running right now, so calls keep ringing for your team. Switching this on is safe: it starts answering as soon as the server is up."))
        if self._bought and not reply.get("ready"):
            notes.append(i18n.t("Publish an AI agent first (Automations, AI agent): the voice agent speaks from its knowledge and rules."))
        self.hint.setText("\n".join(notes))
        self.hint.setVisible(bool(notes))
        for w in (self.enabled, self.mode, self.after, self.agent, self.language, self.voice, self.greeting, self.handoff, self.longest, self.cap, self.save_btn, self.try_btn, self.try_text):
            w.setEnabled(self._bought)
        u = reply.get("usage") or {}
        if self._bought:
            self.usage.setText(i18n.t("{used} of {ceiling} minutes used this month, over {n} calls.").format(used=minutes_words(u.get("minutes")), ceiling=minutes_words(u.get("ceiling")),
                                                                                                         n=u.get("calls") or 0))
        else:
            self.usage.setText(i18n.t("Not part of your plan."))

    def settings(self) -> dict:
        return {"enabled": self.enabled.isChecked(), "mode": self.mode.currentData(), "answer_after_s": self.after.value(), "agent_id": self.agent.currentData() or None,
                "language": self.language.currentData(), "voice": self.voice.currentData(), "greeting": self.greeting.toPlainText().strip(),
                "handoff_text": self.handoff.toPlainText().strip(), "max_call_s": self.longest.value() * 60, "monthly_minutes_cap": self.cap.value() or None}

    def save(self):
        self.save_btn.setEnabled(False)
        ui.call(self, "calls/voice/save", {"settings": self.settings()}, done=self._saved, failed=lambda m, _d: self._save_failed(m))

    def _saved(self, _reply: dict):
        self.save_btn.setEnabled(True)
        self.note.ok(i18n.t("Saved."))
        self.activate()

    def _save_failed(self, message: str):
        self.save_btn.setEnabled(True)
        self.note.error(message)

    # ── trying it, and the recent calls ──────────────────────────────────────
    def try_it(self):
        text = self.try_text.text().strip()
        if not text:
            return
        self.try_btn.setEnabled(False)
        self.try_answer.setText(i18n.t("Thinking…"))
        ui.call(self, "calls/voice/test", {"text": text}, done=self._tried, failed=lambda m, _d: self._try_failed(m))

    def _tried(self, reply: dict):
        self.try_btn.setEnabled(self._bought)
        words = reply.get("reply") or ""
        if reply.get("handoff"):
            words += "\n" + i18n.t("→ It would hand this call to a person ({why}).").format(why=reply.get("reason") or i18n.t("it asked for one"))
        self.try_answer.setText(words)

    def _try_failed(self, message: str):
        self.try_btn.setEnabled(self._bought)
        self.try_answer.setText(message)

    def _recent(self, rows: list):
        self._calls = list(rows)
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())
        for c in self._calls:
            who = c.get("contact_name") or c.get("contact_phone") or i18n.t("Unknown")
            line = "%s  ·  %s  ·  %s%s" % (short_time(c.get("started_at") or ""), who, length_words(c.get("seconds")), ("  ·  " + c["summary"]) if c.get("summary") else "")
            lab = C.label(line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
            if c.get("transcript"):
                lab.setToolTip(c["transcript"])
            self.recent_box.addWidget(lab)
        self.recent_empty.setVisible(not self._calls)
