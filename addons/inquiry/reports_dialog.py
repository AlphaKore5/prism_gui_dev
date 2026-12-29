"""
Inquiry — the Reports window (reports.py): one tab per table, a period to look at, and "Save as Excel".
Read-only: it adds up the register and the invoices and changes nothing.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QTabWidget

import core_bridge as CB
import i18n
from addons.inquiry import accountant, receivables, reports
from dialogs.base import PrismDialog
from widgets import controls as C


class ReportsDialog(PrismDialog):
    def __init__(self, rows: list, cfg: dict | None = None, folder: str = "", parent=None, today: date | None = None):
        super().__init__(i18n.t("Reports"),
                         i18n.t("What the register says: who you win with, who you lose to, who waits, who pays late. Nothing here changes anything."),
                         icon="file", parent=parent, closable=True)
        self.setWindowTitle(i18n.t("Reports"))
        self.resize(900, 600)
        self.rows, self.cfg, self.today = list(rows), cfg or {}, today or date.today()
        try:
            self.book = receivables.load(folder) if folder else None
        except Exception:                                # noqa: BLE001
            self.book = None
        bar = QHBoxLayout()
        bar.addWidget(QLabel(i18n.t("Look at")))
        self.period = QComboBox()
        for key, label in reports.PERIODS:
            self.period.addItem(i18n.t(label), key)
        self.period.setAccessibleName(i18n.t("Period"))
        bar.addWidget(self.period)
        bar.addStretch(1)
        self.body.addLayout(bar)
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs, 1)
        self.tables: list = []
        self.footer.add_secondary(self.button(i18n.t("For the accountant…"), icon_name="download", on_click=self._save_for_accountant,
                                              tooltip=i18n.t("Orders, quotations and pending bills in the columns an accountant keys from. Nothing is sent to Tally.")))
        self.footer.add_secondary(self.button(i18n.t("Save as Excel…"), icon_name="download", on_click=self._save))
        self.footer.set_primary(self.button(i18n.t("Close"), "primary", on_click=self.accept))
        self.period.currentIndexChanged.connect(lambda _i: self.fill())
        self.fill()

    @staticmethod
    def _show(value, table, column: int) -> str:
        if value is None or value == "":
            return ""
        if column in table.percent_columns and isinstance(value, Decimal):
            return f"{value * 100:.0f}%"
        if column in table.money_columns and isinstance(value, Decimal):
            return "₹" + CB.get_quoting().indian_currency(value)
        return str(value)

    def fill(self):
        keep = self.tabs.currentIndex()
        self.tables = reports.build(self.rows, cfg=self.cfg, book=self.book, key=self.period.currentData() or "all", today=self.today)
        self.tabs.clear()
        for table in self.tables:
            widget = QTableWidget(len(table.rows), len(table.headers))
            widget.setHorizontalHeaderLabels([i18n.t(h) for h in table.headers])
            widget.verticalHeader().setVisible(False)
            widget.setEditTriggers(QAbstractItemView.NoEditTriggers)
            widget.setAlternatingRowColors(True)
            for r, row in enumerate(table.rows):
                for c, value in enumerate(row):
                    text = self._overview_text(table, row, c) if table.title == "Overview" else self._show(value, table, c)
                    cell = QTableWidgetItem(text)
                    if c > 0 and not isinstance(value, str):
                        cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    widget.setItem(r, c, cell)
            widget.horizontalHeader().setStretchLastSection(True)
            widget.resizeColumnsToContents()
            self.tabs.addTab(widget, i18n.t(table.title))
            if table.note:
                widget.setToolTip(i18n.t(table.note))
        if 0 <= keep < self.tabs.count():
            self.tabs.setCurrentIndex(keep)

    def _overview_text(self, table, row, column: int) -> str:
        value = row[column]
        if column == 0:
            return i18n.t(str(value))
        if value == "":
            return i18n.t("—")
        label = row[0]
        if label == "Win rate":
            return f"{value * 100:.0f}%"
        if "value" in label.lower():
            return "₹" + CB.get_quoting().indian_currency(value)
        return str(value)

    def _ask_path(self, name: str = "inquiry_reports.xlsx", title: str = "") -> str:
        path, _f = QFileDialog.getSaveFileName(self, title or i18n.t("Save the reports as Excel"), name, "Excel (*.xlsx)")
        return path

    def _save_for_accountant(self):
        path = self._ask_path("inquiry_for_accountant.xlsx", i18n.t("Save the file for the accountant"))
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            accountant.to_excel(self.rows, self.book, path, self.period.currentData() or "all", self.today)
        except OSError as e:
            C.show_toast(self, i18n.t("Could not save"), str(e))
            return
        C.show_toast(self, i18n.t("Saved"), path)

    def _save(self):
        path = self._ask_path()
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            reports.to_excel(self.tables, path)
        except OSError as e:
            C.show_toast(self, i18n.t("Could not save"), str(e))
            return
        C.show_toast(self, i18n.t("Saved"), path)
