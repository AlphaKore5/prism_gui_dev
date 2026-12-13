"""Email Outreach: several sending addresses, several versions of the message, and the two checks (10-Dec-2026).

The owner's list:
  * send one list from several addresses, taking turns or at random, each address at the daily number the customer chooses (never
    refused, only warned above campaign.RISKY_PER_DAY);
  * 5-6 versions of the message with different subject lines, a random one per person;
  * "Check list" (free, on this computer) and "Check my domain" (SPF, DKIM, DMARC, with the exact line to add).

The logic lives in campaign.py, versions.py, listcheck.py and domaincheck.py (stdlib, tested on their own). This file is only the
screens; the compose window (dialog.py) places them and runs the slow parts on a worker.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget)

import i18n
import theme
from addons.email import campaign
from widgets import controls as C


def _card(name: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName(name)
    card.setStyleSheet("#%s { background: #ffffff; border: 1px solid #E6E5E1; border-radius: 12px; }" % name)
    col = QVBoxLayout(card)
    col.setContentsMargins(theme.SPACE_4, theme.SPACE_3, theme.SPACE_4, theme.SPACE_3)
    col.setSpacing(theme.SPACE_2)
    return card, col


# ── several sending addresses ────────────────────────────────────────────────

class RotationBox(QWidget):
    """Which connected addresses this send goes out from, and how many each sends a day.

    Shown for "Send from the server" when more than one account is set up. The From address is ticked to start with; tick more and the
    list is shared between them. The daily number is the customer's; above RISKY_PER_DAY (or 0, no limit) it says why that is risky.
    """
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[tuple[dict, QCheckBox, QSpinBox]] = []
        self._limit = 0                          # the plan's addresses; 0 = no plan, no limit
        card, col = _card("rotationBox")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        col.addWidget(C.kicker(i18n.t("Send from")))
        col.addWidget(C.label(i18n.t(
            "Tick more than one address and the list is shared between them. Each address sends at most its own number a day."),
            level="SUPPORT", wrap=True))
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(theme.SPACE_3)
        self.grid.setVerticalSpacing(theme.SPACE_1)
        col.addLayout(self.grid)
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.addWidget(C.label(i18n.t("Who sends to whom"), level="SUPPORT"))
        self.mode_box = QComboBox()
        self.mode_box.addItem(i18n.t("Take turns (even split)"), campaign.TURNS)
        self.mode_box.addItem(i18n.t("At random"), campaign.RANDOM)
        self.mode_box.currentIndexChanged.connect(self._changed)
        mode_row.addWidget(self.mode_box)
        mode_row.addStretch(1)
        col.addLayout(mode_row)
        self.split_label = C.label("", level="SUPPORT", wrap=True)
        col.addWidget(self.split_label)
        self.warn_label = C.label("", level="SUPPORT", wrap=True)
        self.warn_label.setStyleSheet("color: #7A4F08;")
        col.addWidget(self.warn_label)
        self._recipients = 0

    def set_senders(self, senders: list, first: int = 0, per_day: int = 50) -> None:
        """Every switched-on account; the From one (`first`) is ticked."""
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._rows = []
        self.grid.addWidget(C.label(i18n.t("Address"), level="SUPPORT"), 0, 0)
        self.grid.addWidget(C.label(i18n.t("Emails a day"), level="SUPPORT"), 0, 1)
        for i, account in enumerate(senders):
            tick = QCheckBox(account.get("address", ""))
            tick.setChecked(i == first)
            tick.toggled.connect(self._changed)
            spin = QSpinBox()
            spin.setRange(0, 100000)
            spin.setValue(int(per_day or 0))
            spin.setSpecialValueText(i18n.t("No limit"))
            spin.setToolTip(i18n.t("How many this address sends a day. Your choice; 0 = no limit."))
            spin.setMinimumWidth(110)
            spin.valueChanged.connect(self._changed)
            self.grid.addWidget(tick, i + 1, 0)
            self.grid.addWidget(spin, i + 1, 1)
            self._rows.append((account, tick, spin))
        self.grid.setColumnStretch(0, 1)
        self._changed()

    def set_plan_limit(self, addresses: int) -> None:
        self._limit = int(addresses or 0)
        self._changed()

    def set_recipients(self, n: int) -> None:
        self._recipients = n
        self._changed()

    def chosen(self) -> list:
        """[(account, per_day)] for the ticked addresses, in list order."""
        return [(a, s.value()) for a, t, s in self._rows if t.isChecked()]

    def mode(self) -> str:
        return self.mode_box.currentData() or campaign.TURNS

    def several(self) -> bool:
        return len(self.chosen()) > 1

    def problem(self) -> str:
        n = len(self.chosen())
        if self._rows and n == 0:
            return i18n.t("Tick at least one address to send from.")
        if self._limit and n > self._limit:
            return i18n.t("Your plan sends from up to {n} addresses. Untick {k}, or ask Alphakore to raise it.").format(
                n=self._limit, k=n - self._limit)
        return ""

    def _changed(self, *_a) -> None:
        chosen = self.chosen()
        risky = [a.get("address", "") for a, cap in chosen if campaign.risky(cap)]
        self.warn_label.setText(i18n.t(
            "Risky: {who}. Above {n} cold emails a day from one address (or with no limit), Gmail and Outlook start sending them to "
            "spam and may block the address. You decide; Prism does not stop it.").format(
            who=", ".join(risky), n=campaign.RISKY_PER_DAY) if risky else "")
        self.warn_label.setVisible(bool(risky))
        words = []
        if self._limit:
            words.append(i18n.t("{n} of {m} addresses your plan allows.").format(n=len(chosen), m=self._limit))
        if self._recipients and chosen:
            share = -(-self._recipients // len(chosen))
            days = campaign.days_to_finish([share] * len(chosen), [cap for _a, cap in chosen])
            words.append(i18n.t("About {k} people per address; done in about {d} sending day(s).").format(k=share, d=max(1, days)))
        self.split_label.setText(" ".join(words))
        self.split_label.setVisible(bool(words))
        self.changed.emit()


# ── several versions of the message ──────────────────────────────────────────

class VersionsBox(QWidget):
    """"Make 5 versions": the message re-worded by the AI, each with its own subject line. The original is always version 1. A version
    that dropped or invented a fact (a number, a link, an address, a {blank}) is left unticked and says which. Each person gets one of
    the ticked versions, about equally."""
    makeRequested = Signal()
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._found: list[dict] = []
        self._ticks: list[QCheckBox] = []
        self._limit = 0
        card, col = _card("versionsBox")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(C.kicker(i18n.t("Versions of the message (optional)")), stretch=1)
        self.make_btn = C.button(i18n.t("Make 5 versions"), "secondary", icon_name="sparkles", small=True,
                                 on_click=self.makeRequested.emit)
        head.addWidget(self.make_btn)
        col.addLayout(head)
        self.note = C.label(i18n.t(
            "Same message, different words and subject lines. Spam filters group emails that are word-for-word the same; each person "
            "gets one of the versions instead."), level="SUPPORT", wrap=True)
        col.addWidget(self.note)
        self.list_col = QVBoxLayout()
        self.list_col.setContentsMargins(0, 0, 0, 0)
        self.list_col.setSpacing(theme.SPACE_1)
        col.addLayout(self.list_col)
        self.count_label = C.label("", level="SUPPORT", wrap=True)
        col.addWidget(self.count_label)

    def set_plan_limit(self, versions: int) -> None:
        self._limit = int(versions or 0)
        self._refresh()

    def set_busy(self, busy: bool) -> None:
        self.make_btn.setEnabled(not busy)
        self.make_btn.setText(i18n.t("Writing the versions…") if busy else i18n.t("Make 5 versions"))

    def say(self, words: str) -> None:
        """Shown under the button: the window's own status line is at the far bottom, out of sight from here."""
        self.count_label.setText(words)
        self.count_label.setVisible(bool(words))

    def clear(self) -> None:
        self.set_found([])

    def set_found(self, found: list) -> None:
        """versions.usable(): [{"subject", "body", "ok", "missing", "added"}]."""
        self._found = list(found)
        while self.list_col.count():
            item = self.list_col.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._ticks = []
        for i, v in enumerate(self._found):
            row = QWidget()
            r = QVBoxLayout(row)
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(0)
            tick = QCheckBox(i18n.t("Version {n}: {subject}").format(n=i + 2, subject=v["subject"]))
            tick.setChecked(bool(v["ok"]))
            tick.setToolTip(v["body"][:600])
            tick.toggled.connect(self._refresh)
            r.addWidget(tick)
            if not v["ok"]:
                lost = ", ".join(v["missing"] + v["added"])
                why = C.label(i18n.t("Changed a fact ({what}) — left out unless you tick it.").format(what=lost), level="SUPPORT",
                              wrap=True)
                why.setStyleSheet("color: #7A4F08;")
                r.addWidget(why)
            self.list_col.addWidget(row)
            self._ticks.append(tick)
        self._refresh()

    def chosen(self, subject: str, body: str) -> list:
        """The versions to send, the original first: [{"subject", "body"}]. Only the original when none is ticked."""
        out = [{"subject": subject, "body": body}]
        out += [{"subject": v["subject"], "body": v["body"]} for v, t in zip(self._found, self._ticks) if t.isChecked()]
        return out

    def count(self) -> int:
        return 1 + sum(1 for t in self._ticks if t.isChecked())

    def problem(self) -> str:
        if self._limit and self.count() > self._limit:
            return i18n.t("Your plan allows {n} versions of a message. Untick {k}.").format(n=self._limit, k=self.count() - self._limit)
        return ""

    def _refresh(self, *_a) -> None:
        n = self.count()
        words = (i18n.t("Each person gets one of {n} versions (yours and {k} more).").format(n=n, k=n - 1) if n > 1 else "")
        if self._limit:
            words = (words + " " if words else "") + i18n.t("Your plan allows {n}.").format(n=self._limit)
        self.count_label.setText(words)
        self.count_label.setVisible(bool(words))
        self.changed.emit()


# ── "Check my domain" ────────────────────────────────────────────────────────

STATE_MARK = {"good": ("✓", "#1F6B43"), "warn": ("!", "#7A4F08"), "bad": ("✕", "#A3141A"), "unknown": ("?", "#6B6B66")}


def domain_report(result: dict) -> QWidget:
    """domaincheck.check() as rows: each record's state in words and, when something is missing, the exact line to add with Copy."""
    box = QWidget()
    col = QVBoxLayout(box)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(theme.SPACE_2)
    if result.get("free_mail"):
        col.addWidget(C.label(i18n.t(
            "{domain} is a free mail address (Gmail, Outlook, Yahoo…). Its records are kept by the provider, so there is nothing to "
            "set. For larger sends, an address on your own domain does better.").format(domain=result.get("domain", "")), wrap=True))
        return box
    if result.get("provider"):
        col.addWidget(C.label(i18n.t("Mail for {domain} is handled by {provider}.").format(
            domain=result.get("domain", ""), provider=result["provider"]), level="SUPPORT", wrap=True))
    for item in result.get("items") or []:
        card, c = _card("domainItem")
        mark, colour = STATE_MARK.get(item.get("state"), STATE_MARK["unknown"])
        head = QLabel(f"<b style='color:{colour}'>{mark}</b>&nbsp;&nbsp;<b>{item.get('name', '')}</b>&nbsp;&nbsp;"
                      f"{_html(i18n.t(item.get('words', '')))}")
        head.setWordWrap(True)
        head.setTextFormat(Qt.RichText)
        c.addWidget(head)
        if item.get("found"):
            c.addWidget(C.label(i18n.t("Now: {value}").format(value=item["found"]), level="SUPPORT", wrap=True))
        fix = item.get("fix")
        if fix:
            line = i18n.t("Add at your domain's DNS: type {type}, host {host}, value:").format(type=fix["type"], host=fix["host"])
            c.addWidget(C.label(line, level="SUPPORT", wrap=True))
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            value = QLabel(fix["value"])
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setWordWrap(True)
            value.setStyleSheet("font-family: Menlo, Consolas, monospace; background: #F6F5F2; border-radius: 6px; padding: 6px;")
            row.addWidget(value, stretch=1)
            copy = C.button(i18n.t("Copy"), "secondary", small=True,
                            on_click=lambda _c=False, v=fix["value"]: QGuiApplication.clipboard().setText(v))
            row.addWidget(copy, alignment=Qt.AlignTop)
            c.addLayout(row)
        col.addWidget(card)
    col.addWidget(C.label(i18n.t(
        "PTR (reverse DNS) is set by whoever owns the sending server: Google, Microsoft and Zoho already set it. You only need it on a "
        "server you run yourself, and then your hosting company sets it."), level="SUPPORT", wrap=True))
    return box


def _html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def list_report_words(summary: dict, total: int) -> str:
    """listcheck.summary() in one sentence for the compose window."""
    from addons.email import listcheck as L
    bad = sum(summary.get(k, 0) for k in L.REMOVE)
    parts = [i18n.t("{ok} of {n} look fine.").format(ok=summary.get(L.OK, 0), n=total)]
    named = [(L.BAD_FORMAT, i18n.t("{n} not valid")), (L.DUPLICATE, i18n.t("{n} listed twice")),
             (L.THROWAWAY, i18n.t("{n} throw-away")), (L.NO_MAIL_SERVER, i18n.t("{n} whose domain takes no email")),
             (L.UNKNOWN, i18n.t("{n} could not be checked (offline?)"))]
    found = [w.format(n=summary[k]) for k, w in named if summary.get(k)]
    if found:
        parts.append(", ".join(found) + ".")
    if summary.get("roles"):
        parts.append(i18n.t("{n} are shared inboxes (info@, sales@…): they work, but reply less.").format(n=summary["roles"]))
    if not bad:
        parts.append(i18n.t("Nothing to remove."))
    return " ".join(parts)
