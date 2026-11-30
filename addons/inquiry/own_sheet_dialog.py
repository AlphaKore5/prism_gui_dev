"""
Inquiry setup — "Use my own costing Excel"
──────────────────────────────────────────
The owner chooses their costing Excel, sees it, and says which cell takes each size and which cell is the price — by choosing the size
on the left and clicking the cell in the sheet (or typing an address like Inputs!B3). Then "Try it" reads a sample enquiry, puts the
sizes in, and shows the price their own sheet gives: a wrong cell shows up here, before any customer sees a price. Anything in the sheet
Prism cannot work out is named by its cell. Saved by setup.py under cfg["inquiry"]["own_sheet"]; see own_sheet.py.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import i18n
import theme
from addons.inquiry import excel_calc as E
from addons.inquiry import own_sheet as O
from addons.inquiry import spec_packs as S
from dialogs.base import PrismDialog
from widgets import controls as C

SAMPLE = ("Please quote compression spring: wire dia 2.5 mm, OD 20 mm, free length 50 mm, total coils 8, SS 304, closed and ground "
          "ends. Qty 500 nos.")
TARGETS = (("price", "Price of one piece (required)"), ("weight", "Weight of one piece (optional)"))


class OwnSheetDialog(PrismDialog):
    def __init__(self, mapping: dict | None = None, pack: S.Pack = S.SPRINGS, parent=None):
        super().__init__(i18n.t("Use my own costing Excel"),
                         i18n.t("Keep pricing in your own sheet. Show Prism which cell takes each size and which cell is the price; "
                                "it fills them from each enquiry and reads the price. Your file is never changed."),
                         icon="file", parent=parent, scrollable=True)
        self.setWindowTitle(i18n.t("Use my own costing Excel"))
        self.resize(1000, 760)
        self.pack = pack
        self.mapping = dict(mapping or {})
        self.book = None

        top = QHBoxLayout()
        self.path = QLineEdit(self.mapping.get("path", ""))
        self.path.setReadOnly(True)
        self.path.setPlaceholderText(i18n.t("your costing Excel (.xlsx)"))
        top.addWidget(self.path, 1)
        top.addWidget(C.button(i18n.t("Choose the file…"), "secondary", small=True, on_click=lambda _=False: self.choose_file()))
        self.body.addLayout(top)

        row = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(theme.SPACE_1)
        left.addWidget(C.label(i18n.t("Choose a line, then click its cell in the sheet"), level="SUPPORT", weight=600))
        self.group = QButtonGroup(self)
        self.refs: dict = {}
        grid = QGridLayout()
        grid.setVerticalSpacing(theme.SPACE_1)
        order = ("wire", "od", "id", "free_length", "total_coils", "active_coils", "material", "quantity", "ends", "finish", "type")
        entries = [(k, pack.field(k).label) for k in order if pack.field(k) is not None] + list(TARGETS)   # the sizes first
        saved = dict(self.mapping.get("inputs") or {})
        for i, (key, label) in enumerate(entries):
            radio = QRadioButton(i18n.t(label))
            self.group.addButton(radio, i)
            radio.key = key
            edit = QLineEdit(saved.get(key, "") if key not in ("price", "weight") else self.mapping.get(key, ""))
            edit.setPlaceholderText(i18n.t("not used"))
            edit.setMinimumWidth(150)
            edit.textChanged.connect(self._mapping_changed)
            grid.addWidget(radio, i, 0)
            grid.addWidget(edit, i, 1)
            self.refs[key] = edit
        self.group.buttons()[0].setChecked(True)
        left.addLayout(grid)
        left.addStretch(1)
        holder = QWidget()
        holder.setLayout(left)
        holder.setMaximumWidth(420)
        row.addWidget(holder)

        right = QVBoxLayout()
        self.sheet_box = QComboBox()
        self.sheet_box.currentIndexChanged.connect(self._show_sheet)
        right.addWidget(self.sheet_box)
        self.table = QTableWidget(0, 0)
        self.table.setMinimumHeight(330)
        self.table.cellClicked.connect(self._cell_clicked)
        right.addWidget(self.table, 1)
        row.addLayout(right, 1)
        self.body.addLayout(row)

        self.body.addWidget(C.label(i18n.t("Try it with an enquiry"), level="SUPPORT", weight=600))
        self.sample = QPlainTextEdit(SAMPLE)
        self.sample.setFixedHeight(62)
        self.body.addWidget(self.sample)
        self.try_btn = C.button(i18n.t("Try it"), "secondary", icon_name="play", small=True, on_click=lambda _=False: self.try_it())
        self.body.addWidget(self.try_btn, alignment=Qt.AlignLeft)
        self.result = C.label("", level="BODY", wrap=True)
        self.body.addWidget(self.result)
        self.issues = C.label("", role="meta", wrap=True)
        self.issues.setStyleSheet(self.issues.styleSheet() + f" color: {theme.WARN_INK};")
        self.issues.hide()
        self.body.addWidget(self.issues)

        self.save_btn = self.button(i18n.t("Use this sheet"), "primary", on_click=self._save)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.save_btn)
        if self.mapping.get("path"):
            self.load(self.mapping["path"])
        self._mapping_changed()

    # -- the file and the sheet ------------------------------------------------
    def _ask_file(self) -> str:
        """Tests patch this."""
        path, _ = QFileDialog.getOpenFileName(self, i18n.t("Your costing Excel"), "", i18n.t("Excel (*.xlsx *.xlsm)"))
        return path

    def choose_file(self) -> None:
        path = self._ask_file()
        if path:
            self.load(path)

    def load(self, path: str) -> bool:
        try:
            self.book = O.workbook(path)
        except E.ExcelCalcError as exc:
            self.book = None
            self.result.setText(str(exc))
            return False
        self.path.setText(path)
        self.sheet_box.blockSignals(True)
        self.sheet_box.clear()
        self.sheet_box.addItems(self.book.sheets)
        self.sheet_box.blockSignals(False)
        self._show_sheet()
        self._mapping_changed()
        return True

    def _show_sheet(self, *_a) -> None:
        if self.book is None:
            return
        sheet = self.sheet_box.currentText()
        grid = self.book.grid(sheet)
        cols = max((len(r) for r in grid), default=0)
        self.table.clear()
        self.table.setRowCount(len(grid))
        self.table.setColumnCount(cols)
        self.table.setHorizontalHeaderLabels([E.get_column_letter(c + 1) for c in range(cols)])
        for r, line in enumerate(grid):
            for c, value in enumerate(line):
                text = f"{value:g}" if isinstance(value, float) else str(value)
                item = QTableWidgetItem(text)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()

    def _cell_clicked(self, row: int, col: int) -> None:
        """The clicked cell goes to the chosen line, and the next empty line is chosen, so the sizes can be clicked one after another."""
        button = self.group.checkedButton()
        if button is None or self.book is None:
            return
        ref = E.ref_text(self.sheet_box.currentText(), "%s%d" % (E.get_column_letter(col + 1), row + 1))
        self.refs[button.key].setText(ref)
        buttons = self.group.buttons()
        at = buttons.index(button)
        for nxt in buttons[at + 1:]:
            if not self.refs[nxt.key].text().strip():
                nxt.setChecked(True)
                break

    # -- the mapping -----------------------------------------------------------
    def value(self) -> dict:
        inputs = {k: e.text().strip() for k, e in self.refs.items() if k not in ("price", "weight") and e.text().strip()}
        return {"path": self.path.text().strip(), "inputs": inputs, "price": self.refs["price"].text().strip(),
                "weight": self.refs["weight"].text().strip()}

    def _mapping_changed(self, *_a) -> None:
        ok = O.is_set(self.value())
        self.save_btn.setEnabled(ok)
        self.try_btn.setEnabled(ok)
        found = O.problems(self.value()) if ok else []
        self.issues.setText(i18n.t("Prism can't work out these parts of your sheet yet — tell us and we'll add them: {list}").replace(
            "{list}", "; ".join(found)) if found else "")
        self.issues.setVisible(bool(found))

    def try_it(self) -> O.SheetResult:
        """Read the sample enquiry, put its sizes into the sheet, show the price it gives."""
        readings = S.read_specs(self.sample.toPlainText(), self.pack)
        values = {k: r.value for k, r in readings.items()}
        fig = S.spring_figures(values) if self.pack is S.SPRINGS else None
        if fig is not None:                                     # sizes their sheet asks for may follow from the others
            for key in ("wire", "od", "id", "total_coils", "active_coils"):
                if key not in values and getattr(fig, key) is not None:
                    values[key] = getattr(fig, key)
        out = O.work_out(self.value(), values, values.get("quantity"), self.pack)
        put = ", ".join(f"{label} {S._fmt(v) if not isinstance(v, str) else v} in {ref}" for label, ref, v in out.used)
        if out.problem:
            self.result.setText((i18n.t("Put in: {put}").replace("{put}", put) + "\n" if put else "") + i18n.t(out.problem))
        else:
            weight = i18n.t(" · weight {kg} kg").replace("{kg}", S._fmt(round(out.weight, 5))) if out.weight is not None else ""
            self.result.setText(i18n.t("Put in: {put}").replace("{put}", put) + "\n"
                                + i18n.t("Your sheet gives a price of Rs. {price} per piece").replace("{price}", S._fmt(out.price))
                                + weight + ".")
        return out

    def _save(self) -> None:
        if O.is_set(self.value()):
            self.mapping = self.value()
            self.accept()
