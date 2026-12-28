"""Settings → Comment to DM: answer the people who comment on your Instagram and Facebook posts, reels and ads.

"Comment PRICE and we send you the price" is what Instagram sellers do all day. A rule says which comments (every one, or ones with certain words), what to send the person
privately (Meta's "private reply": one message, within 7 days of the comment), and what to say under the comment in public. When the person answers the private message, the
flows, the AI agent and your team's Inbox take over. A person gets one private message per post, and a rule has an hourly limit.
"""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget

import i18n
import theme
from addons.whatsapp import ui
from addons.whatsapp.chat import short_time
from addons.whatsapp.settings import _COLUMN, _scrolled
from dialogs.base import PrismDialog
from widgets import controls as C

CHANNELS = (("instagram", "Instagram"), ("messenger", "Facebook"))


def channel_name(channel: str) -> str:
    return i18n.t("Instagram") if channel == "instagram" else i18n.t("Facebook")


def rule_summary(rule: dict) -> str:
    who = channel_name(rule.get("channel"))
    if rule.get("match_mode") == "any":
        which = i18n.t("every comment")
    else:
        which = i18n.t("comments with {w}").format(w=", ".join(rule.get("keywords") or []))
    does = []
    if rule.get("dm_text"):
        does.append(i18n.t("a private message"))
    if rule.get("reply_texts"):
        does.append(i18n.t("a public answer"))
    return "%s · %s → %s" % (who, which, " + ".join(does))


def status_words(row: dict) -> str:
    return {"sent": i18n.t("Private message sent"), "replied": i18n.t("Answered in public"), "skipped": i18n.t("Skipped"), "failed": i18n.t("Could not answer")}.get(row.get("status"), row.get("status") or "")


class RuleDialog(PrismDialog):
    """One rule, to make or change. `accounts` are the connected Instagram and Facebook accounts."""

    def __init__(self, rule: dict, accounts: list, parent=None):
        super().__init__(i18n.t("Comment to DM"), i18n.t("What to do when someone comments on a post, reel or ad."), icon="chat", parent=parent, scrollable=True)
        self.rule, self.accounts, self.saved = dict(rule or {}), accounts, None
        self.name = QLineEdit(self.rule.get("name") or "")
        self.name.setMinimumHeight(38)
        self.name.setMaxLength(80)
        self.name.setPlaceholderText(i18n.t("For example: Price enquiries"))
        self.body.addWidget(ui.field(i18n.t("Name"), self.name))
        self.channel = QComboBox()
        self.channel.setMinimumHeight(38)
        for key, label in CHANNELS:
            self.channel.addItem(i18n.t(label), key)
        self.channel.setCurrentIndex(max(self.channel.findData(self.rule.get("channel") or "instagram"), 0))
        self.channel.currentIndexChanged.connect(lambda _i: self._fill_accounts())
        self.body.addWidget(ui.field(i18n.t("On"), self.channel))
        self.account = QComboBox()
        self.account.setMinimumHeight(38)
        self.body.addWidget(ui.field(i18n.t("Account"), self.account))
        self._fill_accounts()
        self.mode = QComboBox()
        self.mode.setMinimumHeight(38)
        self.mode.addItem(i18n.t("Comments with certain words"), "keywords")
        self.mode.addItem(i18n.t("Every comment"), "any")
        self.mode.setCurrentIndex(max(self.mode.findData(self.rule.get("match_mode") or "keywords"), 0))
        self.mode.currentIndexChanged.connect(lambda _i: self._show())
        self.body.addWidget(ui.field(i18n.t("Answer"), self.mode))
        self.keywords = QLineEdit(", ".join(self.rule.get("keywords") or []))
        self.keywords.setMinimumHeight(38)
        self.keywords.setPlaceholderText(i18n.t("price, rate, cost"))
        self.keywords_box = ui.field(i18n.t("Words to look for"), self.keywords, i18n.t("Separate them with commas. Capital letters don't matter."))
        self.body.addWidget(self.keywords_box)
        self.exclude = QLineEdit(", ".join(self.rule.get("exclude_words") or []))
        self.exclude.setMinimumHeight(38)
        self.body.addWidget(ui.field(i18n.t("Leave out comments with"), self.exclude, i18n.t("Optional. A comment with any of these words is never answered.")))
        self.dm = QPlainTextEdit(self.rule.get("dm_text") or "")
        self.dm.setFixedHeight(90)
        self.dm.setPlaceholderText(i18n.t("Hi {{first_name}}, thanks for asking! The price is…"))
        self.body.addWidget(ui.field(i18n.t("Private message"), self.dm, i18n.t("One message, sent privately. {{first_name}} becomes the person's name or Instagram handle. Up to 1,000 characters.")))
        self.public = QPlainTextEdit("\n".join(self.rule.get("reply_texts") or []))
        self.public.setFixedHeight(80)
        self.public.setPlaceholderText(i18n.t("Sent you a message! Please check your inbox."))
        self.body.addWidget(ui.field(i18n.t("Public answers under the comment"), self.public,
                                     i18n.t("Optional. One per line, up to 5; one is chosen at random so the account does not post the same line every time.")))
        self.once = QCheckBox(i18n.t("One private message per person per post"))
        self.once.setChecked(self.rule.get("once_per_post", True) is not False)
        self.body.addWidget(self.once)
        self.limit = QSpinBox()
        self.limit.setRange(1, 750)
        self.limit.setMinimumHeight(38)
        self.limit.setValue(int(self.rule.get("max_per_hour") or 100))
        self.limit.setSuffix(i18n.t(" an hour"))
        self.body.addWidget(ui.field(i18n.t("At most"), self.limit))
        self.try_edit = QLineEdit()
        self.try_edit.setMinimumHeight(38)
        self.try_edit.setPlaceholderText(i18n.t("Type a comment to try"))
        self.try_edit.textChanged.connect(lambda _t: self._try())
        self.try_note = ui.note()
        self.body.addWidget(ui.field(i18n.t("Try it"), self.try_edit))
        self.body.addWidget(self.try_note)
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Save"), "primary", on_click=self.save))
        ui.no_sideways(self.scroll)                      # the form only ever moves up and down
        self.resize(600, 720)
        self._show()

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def _fill_accounts(self):
        kind = self.channel.currentData()
        self.account.clear()
        self.account.addItem(i18n.t("Every connected account"), "")
        for a in self.accounts:
            if a.get("kind") == kind:
                self.account.addItem(("@" + a["username"]) if a.get("username") else (a.get("name") or kind), a["id"])
        self.account.setCurrentIndex(max(self.account.findData(self.rule.get("account_id") or ""), 0))

    def _show(self):
        self.keywords_box.setVisible(self.mode.currentData() == "keywords")

    def value(self) -> dict:
        split = lambda s: [w.strip() for w in s.split(",") if w.strip()]                       # noqa: E731
        return {"name": self.name.text(), "channel": self.channel.currentData(), "account_id": self.account.currentData() or None, "match_mode": self.mode.currentData(),
                "keywords": split(self.keywords.text()), "exclude_words": split(self.exclude.text()), "dm_text": self.dm.toPlainText().strip(),
                "reply_texts": [l.strip() for l in self.public.toPlainText().splitlines() if l.strip()], "once_per_post": self.once.isChecked(), "max_per_hour": self.limit.value(),
                "enabled": self.rule.get("enabled", True) is not False}

    def _try(self):
        text = self.try_edit.text().strip()
        if not text:
            self.try_note.set("", "quiet")
            return
        ui.call(self, "social/comments/test", {"rule": self.value(), "text": text},
                done=lambda r: self.try_note.set(i18n.t("This comment would be answered.") if r.get("matches") else i18n.t("This comment would be left alone."),
                                                 "ok" if r.get("matches") else "quiet"),
                failed=lambda m, _d: self.try_note.set(m, "warn"))

    def save(self):
        data = {"rule": self.value()}
        if self.rule.get("id"):
            data["rule_id"] = self.rule["id"]
        ui.call(self, "social/comments/save", data, done=self._saved, failed=lambda m, _d: self.note.error(m))

    def _saved(self, reply: dict):
        self.saved = reply.get("rule") or {}
        self.accept()


class CommentsSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        outer, col = _scrolled(None)
        QVBoxLayout(self).addWidget(outer)
        self.layout().setContentsMargins(0, 0, 0, 0)
        self._rules: list = []
        self._accounts: list = []
        card, cc = ui.card(i18n.t("Comment to DM"), i18n.t("Answer people who comment on your Instagram and Facebook posts, reels and ads: privately, and in public if you like."), width=_COLUMN)
        self.hint = C.label("", level="SUPPORT", colour=theme.WARN_INK, wrap=True)
        cc.addWidget(self.hint)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(theme.SPACE_2)
        cc.addLayout(self.list_box)
        self.empty = C.label(i18n.t("No rules yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        cc.addWidget(self.empty)
        row = QHBoxLayout()
        self.new_btn = C.button(i18n.t("New rule"), "primary", "plus", on_click=lambda: self.edit({}))
        row.addWidget(self.new_btn)
        row.addStretch(1)
        cc.addLayout(row)
        self.note = ui.note()
        cc.addWidget(self.note)
        col.addWidget(card)
        card, lc = ui.card(i18n.t("What happened to recent comments"), "", width=_COLUMN)
        self.log_box = QVBoxLayout()
        self.log_box.setSpacing(theme.SPACE_2)
        lc.addLayout(self.log_box)
        self.log_empty = C.label(i18n.t("No comment has been answered yet."), level="SUPPORT", colour=theme.NEUTRAL[600])
        lc.addWidget(self.log_empty)
        col.addWidget(card)
        card, nc = ui.card(i18n.t("Good to know"), "", width=_COLUMN)
        for line in (i18n.t("Meta lets you send one private message per comment, within 7 days. After that, only the comment itself can be answered."),
                     i18n.t("When the person writes back, they are in your Inbox and your flows and AI agent can carry on, inside 24 hours."),
                     i18n.t("This needs Prism's app to be approved by Meta for comments and for the Human Agent feature; until then it works only for people with a role on the app."),
                     i18n.t("Comment to DM comes with the Chatbot flows add-on.")):
            nc.addWidget(C.label("•  " + line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        col.addWidget(card)
        col.addStretch(1)

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def activate(self):
        ui.call(self, "social/status", {}, done=self._status, failed=lambda m, _d: self.note.error(m))
        ui.call(self, "social/comments/rules", {}, done=lambda r: self._set_rules(r.get("rules") or []), failed=lambda m, _d: None)
        ui.call(self, "social/comments/log", {"limit": 20}, done=lambda r: self._set_log(r.get("log") or []), failed=lambda m, _d: None)

    def deactivate(self):
        pass

    def _status(self, reply: dict):
        self._accounts = list(reply.get("accounts") or [])
        self.hint.setText("" if self._accounts else i18n.t("Connect Instagram or Facebook first (Settings, Instagram and Messenger)."))
        self.hint.setVisible(not self._accounts)
        self.new_btn.setEnabled(bool(self._accounts))
        broken = [a for a in self._accounts if a.get("kind") == "instagram" and a.get("last_error")]
        if broken:
            self.hint.setText(i18n.t("Comments are not switched on for @{u}. Connect it again in Instagram and Messenger.").format(u=broken[0].get("username") or broken[0].get("name")))
            self.hint.setVisible(True)

    def _clear(self, box):
        while box.count():
            item = box.takeAt(0)
            if item.widget() is not None:
                ui.discard(item.widget())

    def _set_rules(self, rules: list):
        self._rules = list(rules)
        self._clear(self.list_box)
        for r in self._rules:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            on = QCheckBox("")
            on.setChecked(bool(r.get("enabled")))
            on.setToolTip(i18n.t("Switch this rule on or off"))
            on.toggled.connect(lambda state, x=r: self.toggle(x, state))
            h.addWidget(on)
            text = QLabel("<b>%s</b><br><span style='color:%s'>%s</span>" % (_esc(r.get("name")), theme.NEUTRAL[600], _esc(rule_summary(r))))
            text.setWordWrap(True)
            h.addWidget(text, stretch=1)
            h.addWidget(C.button(i18n.t("Edit"), "tertiary", small=True, on_click=lambda _=False, x=r: self.edit(x)))
            h.addWidget(C.button(i18n.t("Delete"), "tertiary", small=True, on_click=lambda _=False, x=r: self.delete(x)))
            self.list_box.addWidget(row)
        self.empty.setVisible(not self._rules)

    def _set_log(self, rows: list):
        self._clear(self.log_box)
        for e in rows:
            line = "%s  ·  %s  ·  %s  ·  “%s”  ·  %s" % (short_time(e.get("at") or ""), channel_name(e.get("channel")), e.get("commenter") or i18n.t("Someone"),
                                                         (e.get("text") or "")[:60], status_words(e))
            lab = C.label(line, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
            if e.get("reason"):
                lab.setToolTip(e["reason"])
            self.log_box.addWidget(lab)
        self.log_empty.setVisible(not rows)

    def edit(self, rule: dict):
        dlg = RuleDialog(rule, self._accounts, self)
        if dlg.exec() and dlg.saved:
            self.activate()

    def toggle(self, rule: dict, state: bool):
        ui.call(self, "social/comments/set_enabled", {"rule_id": rule["id"], "enabled": bool(state)}, done=lambda _r: None, failed=lambda m, _d: (self.note.error(m), self.activate()))

    def delete(self, rule: dict):
        if not ui.confirm(self, i18n.t("Delete “{n}”?").format(n=rule.get("name")), i18n.t("Comments that fit it will no longer be answered. The log of past answers is kept.")):
            return
        ui.call(self, "social/comments/delete", {"rule_id": rule["id"]}, done=lambda _r: self.activate())


def _esc(text) -> str:
    return (str(text or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
