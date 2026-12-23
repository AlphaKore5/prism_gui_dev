"""
Leads & Outreach — the do-not-contact list, where the owner sees who Prism will never mail
───────────────────────────────────────────────────────────────────────────────────────
People who said stop, addresses that bounced for good, and anyone added by hand — a person
or a whole company. Leads' Send all and the Email screen both leave these people out
(suppression.py), so this is the one place to look, add, import and remove.

India's DPDP Act asks a business to honour a request to stop, so every entry shows WHY and
WHEN it was added and from where: the answer to "why didn't you mail them?" and to "who told
you to stop?".

    DncDialog(parent=self).exec()

Every change is written as it is made (suppression.py), so there is nothing to confirm and
nothing lost if the window is closed. `path` is for tests; the app passes none.
"""
from __future__ import annotations

import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QScrollArea, QVBoxLayout, QWidget,
)

import i18n
import suppression
import theme
from dialogs.base import PrismDialog


def _when(iso: str) -> str:
    """"23 Dec 2026" — the day an entry was added."""
    try:
        return datetime.datetime.fromisoformat(iso).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return ""


def describe(record: dict) -> str:
    """The grey line under an entry: who it covers, why, where from, when."""
    bits = [i18n.t("Everyone at this company") if record["kind"] == "company" else i18n.t("One person")]
    if record["why"]:
        bits.append(record["why"])
    elif not record["at"]:
        bits.append(i18n.t("older entry — no reason was kept"))
    if record["source"]:
        bits.append(i18n.t("from {where}").format(where=record["source"]))
    when = _when(record["at"])
    if when:
        bits.append(when)
    return " · ".join(bits)


class _Row(QFrame):
    def __init__(self, record: dict, on_change, parent=None):
        super().__init__(parent)
        self.record = record
        self.setObjectName("dncRow")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(theme.SPACE_2, theme.SPACE_2, theme.SPACE_2, theme.SPACE_2)
        lay.setSpacing(theme.SPACE_3)
        self.check = QCheckBox()
        self.check.toggled.connect(lambda _on: on_change())
        lay.addWidget(self.check, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        name = QLabel(record["entry"])
        name.setObjectName("dncName")
        text.addWidget(name)
        sub = QLabel(describe(record))
        sub.setObjectName("dncDetail")
        sub.setWordWrap(True)
        text.addWidget(sub)
        lay.addLayout(text, 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.check.toggle()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class DncDialog(PrismDialog):
    """The list, newest first. Add a person or a company, import a file, tick and Remove."""

    def __init__(self, parent=None, path: str | None = None):
        super().__init__(i18n.t("Do not contact"),
                         i18n.t("Prism never e-mails these people — not from Send all, not from "
                                "Email. Add anyone who asks to stop, or a whole company."),
                         parent=parent)
        self._path = path
        self.setMinimumSize(660, 560)
        self.rows: list[_Row] = []

        top = QHBoxLayout()
        top.setSpacing(theme.SPACE_2)
        self.entry_edit = QLineEdit()
        self.entry_edit.setPlaceholderText(i18n.t("An address or a company — asha@acme.in or @acme.in"))
        self.entry_edit.returnPressed.connect(self._add_typed)
        top.addWidget(self.entry_edit, 1)
        self.add_btn = self.button(i18n.t("Add"), "secondary", on_click=self._add_typed)
        top.addWidget(self.add_btn)
        self.body.addLayout(top)

        self.note = QLabel("")
        self.note.setObjectName("dncDetail")
        self.note.setWordWrap(True)
        self.body.addWidget(self.note)

        self._host = QWidget()
        self._host.setStyleSheet(
            f"QFrame#dncRow{{background:transparent;border:none;border-bottom:1px solid {theme.HAIRLINE};}}"
            f"QFrame#dncRow:hover{{background:{theme.WELL};}}"
            f"QLabel#dncName{{color:{theme.TEXT};font-size:13px;font-weight:600;background:transparent;}}"
            f"QLabel#dncDetail{{color:{theme.NEUTRAL[600]};font-size:12px;background:transparent;}}")
        self._col = QVBoxLayout(self._host)
        self._col.setContentsMargins(0, 0, 0, 0)
        self._col.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("dncScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea#dncScroll{background:transparent;border:none;}")
        scroll.setWidget(self._host)
        self.body.addWidget(scroll, 1)

        self.footer.add_secondary(self.button(i18n.t("Close"), on_click=self.accept))
        self.footer.add_secondary(self.button(i18n.t("Import a file…"), on_click=self._import_file))
        self.remove_btn = self.button(i18n.t("Remove"), "primary", on_click=self._remove_ticked)
        self.footer.set_primary(self.remove_btn)
        self._rebuild()

    # ── the list ──────────────────────────────────────────────────────────
    def _rebuild(self) -> None:
        while self._col.count():
            item = self._col.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.rows = []
        records = suppression.records(self._path)
        for record in records:
            row = _Row(record, self._changed)
            self.rows.append(row)
            self._col.addWidget(row)
        if not records:
            empty = QLabel(i18n.t("Nobody is on the list yet. People you mark Do Not Contact "
                                  "and addresses that bounce for good are added for you."))
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet(f"color:{theme.NEUTRAL[500]};font-size:13px;padding:40px;")
            self._col.addWidget(empty)
        self._col.addStretch(1)
        self._changed()

    def _changed(self) -> None:
        n = len(self.chosen())
        self.remove_btn.setEnabled(n > 0)
        self.remove_btn.setText(i18n.t("Remove {n}").format(n=n) if n else i18n.t("Remove"))

    def chosen(self) -> list[str]:
        return [row.record["entry"] for row in self.rows if row.check.isChecked()]

    def _say(self, text: str) -> None:
        self.note.setText(text)

    # ── changes ───────────────────────────────────────────────────────────
    def _add_typed(self) -> None:
        text = self.entry_edit.text()
        valid, rejected = suppression.parse(text)
        if not valid:
            self._say(i18n.t("That is not an address or a company. Try asha@acme.in or @acme.in."))
            return
        added = suppression.add(valid, i18n.t("added by hand"), "Leads", path=self._path)
        self.entry_edit.clear()
        self._rebuild()
        said = (i18n.t("Added {n}.").format(n=added) if added
                else i18n.t("Already on the list."))
        if rejected:
            said += " " + i18n.t("Not understood: {what}.").format(what=", ".join(rejected[:5]))
        self._say(said)

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, i18n.t("Choose a list of addresses to never contact"), "",
            "CSV or text (*.csv *.txt);;All files (*)")
        if path:
            self.import_path(path)

    def import_path(self, path: str) -> None:
        """Read a CSV / text file of addresses and companies onto the list (tests call this)."""
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                text = f.read()
        except OSError as e:
            self._say(i18n.t("Couldn't read that file: {why}").format(why=e.strerror or str(e)))
            return
        added, rejected = suppression.import_text(text, i18n.t("added from a list"), "Leads", path=self._path)
        self._rebuild()
        said = i18n.t("Added {n} from the file.").format(n=added)
        if rejected:
            said += " " + i18n.t("{n} things in it were not addresses.").format(n=len(rejected))
        self._say(said)

    def _remove_ticked(self) -> None:
        ticked = self.chosen()
        if not ticked:
            return
        sure = QMessageBox.question(
            self, i18n.t("Remove from the list"),
            i18n.t("Prism will be able to e-mail {n} again.\n\nOnly do this if they asked to hear from "
                   "you again.").format(n=len(ticked)))
        if sure != QMessageBox.StandardButton.Yes:
            return
        gone = suppression.remove(ticked, path=self._path)
        self._rebuild()
        self._say(i18n.t("Removed {n}.").format(n=gone))
