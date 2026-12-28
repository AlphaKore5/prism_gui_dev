"""
Inquiry — the sizes read from an enquiry, on the quote window
─────────────────────────────────────────────────────────────
With a product pack chosen in setup (spec_packs.py), the quote window shows what Prism read from the enquiry — for springs: wire, OD, ID,
free length, coils, material, ends, finish — in boxes the owner can correct. From them it works out the weight of one piece (which the
cost sheet's per-kg lines multiply), the line wording, and the spring rate for checking; what it could not read is named, never guessed.
A plain widget: quotation.py reads `figures()` and `description()`.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.inquiry import spec_packs as S
from widgets import controls as C

NUMBER_FIELDS = ("wire", "od", "id", "free_length", "total_coils", "active_coils")
CHOICE_FIELDS = ("type", "material", "ends", "finish")


class SpecBox(QWidget):
    changed = Signal()
    picked = Signal(object)        # the readings of the item the owner picked in a several-item enquiry (its quantity too)

    def __init__(self, pack: S.Pack, readings: dict, materials: list | None = None, parent=None, variants: list | None = None):
        super().__init__(parent)
        self.pack, self.materials = pack, list(materials or pack.materials)
        self.variants = list(variants) if variants and len(variants) > 1 else []
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(theme.SPACE_1)
        self.which = None
        if self.variants:
            # The enquiry describes several items (spec_packs.read_many): one is priced at a time, picked here.
            pick = QHBoxLayout()
            pick.addWidget(QLabel(i18n.t("This enquiry describes {n} items. Price one at a time:").replace("{n}", str(len(self.variants)))))
            self.which = QComboBox()
            for i, got in enumerate(self.variants):
                self.which.addItem(i18n.t("Item {n}").replace("{n}", str(i + 1)) + " — " + self.summary(got), i)
            self.which.setAccessibleName(i18n.t("Which item of the enquiry"))
            pick.addWidget(self.which, 1)
            col.addLayout(pick)
        col.addWidget(C.label(i18n.t("{item} sizes read from the enquiry — correct any that are wrong").replace(
            "{item}", i18n.t(pack.name)), level="SUPPORT", weight=600))
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.SPACE_2)
        grid.setVerticalSpacing(theme.SPACE_1)
        self.edits, self.combos = {}, {}
        position = 0
        for key in NUMBER_FIELDS:
            f = pack.field(key)
            if f is None:
                continue
            edit = QLineEdit(S._fmt(readings[key].value) if key in readings else "")
            edit.setPlaceholderText(f.unit or "")
            edit.setToolTip(i18n.t("Read from: {words}").replace("{words}", readings[key].text) if key in readings else "")
            edit.textChanged.connect(self._changed)
            label = f.label + (f" ({f.unit})" if f.unit else "")
            grid.addWidget(QLabel(i18n.t(label)), 0, position)
            grid.addWidget(edit, 1, position)
            self.edits[key] = edit
            position += 1
        position = 0
        for key in CHOICE_FIELDS:
            f = pack.field(key)
            if f is None:
                continue
            box = QComboBox()
            box.addItem(i18n.t("—"), "")
            options = [m.name for m in self.materials] if key == "material" else [c for c, _p in f.choices]
            for option in options:
                box.addItem(option, option)
            if key in readings:
                found = S.material_named(str(readings[key].value), self.materials) if key == "material" else None
                index = box.findData(found.name if found else readings[key].value)
                box.setCurrentIndex(max(index, 0))
            box.currentIndexChanged.connect(self._changed)
            grid.addWidget(QLabel(i18n.t(f.label)), 2, position)
            grid.addWidget(box, 3, position)
            self.combos[key] = box
            position += 1
        col.addLayout(grid)
        if self.which is not None:
            readings = self.variants[0]
            self.which.currentIndexChanged.connect(self._picked)
        self.note = C.label("", role="meta", wrap=True)
        col.addWidget(self.note)
        # What does not add up (spec_packs.feasibility): a warning, never a block.
        self.warning = C.label("", role="meta", wrap=True)
        self.warning.setStyleSheet(f"color: {theme.WARN_INK};")
        self.warning.setVisible(False)
        col.addWidget(self.warning)
        self._changed()

    def _picked(self, index: int) -> None:
        readings = self.variants[max(0, min(index, len(self.variants) - 1))]
        self.load(readings)
        self.picked.emit(readings)

    def summary(self, readings: dict) -> str:
        """One line for the picker: "wire 2 · OD 20 · free length 50"."""
        bits = []
        for key in S.SIZE_KEYS:
            f = self.pack.field(key)
            if f is not None and key in readings:
                bits.append(f"{i18n.t(f.label).lower()} {S._fmt(readings[key].value)}")
        return " · ".join(bits) or i18n.t("sizes not read")

    def load(self, readings: dict) -> None:
        """Show another reading in the boxes (picking item 2 of a several-item enquiry). The owner's edits to the previous item are not kept."""
        for key, edit in self.edits.items():
            edit.blockSignals(True)
            edit.setText(S._fmt(readings[key].value) if key in readings else "")
            edit.setToolTip(i18n.t("Read from: {words}").replace("{words}", readings[key].text) if key in readings else "")
            edit.blockSignals(False)
        for key, box in self.combos.items():
            box.blockSignals(True)
            index = 0
            if key in readings:
                found = S.material_named(str(readings[key].value), self.materials) if key == "material" else None
                index = max(box.findData(found.name if found else readings[key].value), 0)
            box.setCurrentIndex(index)
            box.blockSignals(False)
        self._changed()

    def values(self) -> dict:
        out = {k: e.text().strip() for k, e in self.edits.items() if e.text().strip()}
        out.update({k: b.currentData() for k, b in self.combos.items() if b.currentData()})
        return out

    def figures(self) -> S.SpringFigures:
        return S.spring_figures(self.values(), self.materials)

    def material(self) -> str:
        box = self.combos.get("material")
        return (box.currentData() if box else "") or ""

    def description(self) -> str:
        """The quotation line in the pack's wording, worked-out sizes included."""
        fig = self.figures()
        values = dict(self.values())
        for key in ("wire", "od", "id", "total_coils"):
            got = getattr(fig, key, None)
            if got is not None and key not in values:
                values[key] = got
        return S.describe(values, self.pack)

    def _changed(self, *_a) -> None:
        fig = self.figures()
        if fig.missing:
            self.note.setText(i18n.t("Still needed to work out the weight: {what}.").replace("{what}", ", ".join(
                i18n.t(m) for m in fig.missing)))
        else:
            bits = [i18n.t("Weight {kg} kg each").replace("{kg}", S._fmt(fig.weight_kg))]
            if fig.rate_n_per_mm is not None:
                bits.append(i18n.t("spring rate about {k} N/mm").replace("{k}", S._fmt(fig.rate_n_per_mm)))
            bits += fig.worked_out
            self.note.setText(" · ".join(bits))
        problems = S.feasibility(self.values(), self.materials) if self.pack.key == "springs" else []
        self.warning.setText("\n".join("⚠ " + i18n.t(p) for p in problems))
        self.warning.setVisible(bool(problems))
        self.changed.emit()
