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
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import i18n
import theme
from addons.inquiry import spec_packs as S
from widgets import controls as C

NUMBER_FIELDS = ("wire", "od", "id", "free_length", "total_coils", "active_coils")
CHOICE_FIELDS = ("type", "material", "ends", "finish")


class SpecBox(QWidget):
    changed = Signal()

    def __init__(self, pack: S.Pack, readings: dict, materials: list | None = None, parent=None):
        super().__init__(parent)
        self.pack, self.materials = pack, list(materials or pack.materials)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(theme.SPACE_1)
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
        self.note = C.label("", role="meta", wrap=True)
        col.addWidget(self.note)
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
        self.changed.emit()
