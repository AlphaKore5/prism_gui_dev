"""One column chart for every section: a grey column per day, a darker part inside it, and the numbers in a tooltip."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

import i18n
import theme


class BarChart(QWidget):
    """`bars` are the whole, `over` the part of it that is darker (read of sent, sent of tried). Hover a column to read its numbers."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._labels: list = []
        self._bars: list = []
        self._over: list = []
        self._names: tuple = ()
        self.setMinimumHeight(190)
        self.setMouseTracking(True)

    def set_data(self, labels: list, bars: list, over: list = None, names: tuple = ()):
        self._labels, self._bars = list(labels or []), list(bars or [])
        self._over = list(over or [])
        self._names = tuple(names or ())
        self.setToolTip("")
        self.update()

    def _area(self) -> QRectF:
        left, right, top, bottom = 38, 8, 8, 24
        return QRectF(left, top, max(self.width() - left - right, 10), max(self.height() - top - bottom, 10))

    def _column(self, x: float):
        area, n = self._area(), len(self._bars)
        if not n or x < area.left() or x > area.right():
            return None
        return min(n - 1, int((x - area.left()) / (area.width() / n)))

    def tooltip_for(self, i: int) -> str:
        whole = self._names[0] if len(self._names) > 0 else i18n.t("Total")
        text = "%s\n%s: %s" % (self._labels[i], whole, _n(self._bars[i]))
        if self._over:
            part = self._names[1] if len(self._names) > 1 else i18n.t("Of which")
            text += "\n%s: %s" % (part, _n(self._over[i]))
        return text

    def mouseMoveEvent(self, event):
        i = self._column(event.position().x())
        if i is not None and self._area().contains(event.position()):
            self.setToolTip(self.tooltip_for(i))
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        area, n = self._area(), len(self._bars)
        font = QFont(theme.FONT_BODY)
        font.setPixelSize(11)
        p.setFont(font)
        top = max([float(b) for b in self._bars] + [1.0])
        step = max(1, -(-int(top) // 4))
        ceiling = step * 4
        p.setPen(QPen(theme.c(theme.HAIRLINE), 1))
        for k in range(5):
            y = area.bottom() - area.height() * k / 4
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QPen(theme.c(theme.NEUTRAL[500])))
            p.drawText(QRectF(0, y - 8, area.left() - 6, 16), Qt.AlignRight | Qt.AlignVCenter, _short(step * k))
            p.setPen(QPen(theme.c(theme.HAIRLINE), 1))
        if not n:
            return
        slot = area.width() / n
        bar = max(2.0, min(slot * 0.7, 26.0))
        every = max(1, int(round(n / 8)))
        for i in range(n):
            x = area.left() + slot * i + (slot - bar) / 2
            h = area.height() * float(self._bars[i]) / ceiling
            p.setPen(Qt.NoPen)
            p.setBrush(theme.c(theme.NEUTRAL[300]))
            p.drawRoundedRect(QRectF(x, area.bottom() - h, bar, h), 2, 2)
            if i < len(self._over):
                ho = min(h, area.height() * float(self._over[i]) / ceiling)
                p.setBrush(theme.c(theme.ACCENT))
                p.drawRoundedRect(QRectF(x, area.bottom() - ho, bar, ho), 2, 2)
            if i % every == 0 or i == n - 1:
                p.setPen(QPen(theme.c(theme.NEUTRAL[500])))
                p.drawText(QRectF(x - 24 + bar / 2, area.bottom() + 4, 48, 16), Qt.AlignCenter, str(self._labels[i]))


def _n(value) -> str:
    return "{:,}".format(int(round(float(value or 0))))


def _short(value: int) -> str:
    return "%gk" % (value / 1000) if value >= 10000 else str(value)
