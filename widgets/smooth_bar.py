"""The one smooth progress bar: a rounded track, one continuous fill that eases
toward its value, and a sliding pill when the total is not known.

`SmoothBar` answers the QProgressBar calls the screens already make
(setRange, setValue, value, minimum, maximum, setTextVisible), so a screen swaps
the widget and keeps its code. `paint_bar` is the same drawing for widgets that
paint it themselves (the Loader's stage strip). Colours come from theme.py.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

import theme

_EASE = 0.2            # share of the remaining distance covered each tick
_SLIDE = 0.018         # indeterminate pill: phase added each tick
_PILL = 0.38           # indeterminate pill: share of the track it covers


def ease_toward(shown: float, target: float) -> float:
    """One step of the fill's ease; lands exactly on the target when close."""
    if abs(target - shown) < 0.002:
        return target
    return shown + (target - shown) * _EASE


def _ease_in_out(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * t)


def paint_bar(p: QPainter, rect: QRectF, frac: float | None, phase: float | None = None,
              lo: float = 0.0, hi: float = 1.0) -> None:
    """Draw the track over `rect`, then the fill (`frac`, 0..1, if not None),
    then, if `phase` is given, a pill sliding between `lo` and `hi` (shares of
    the width) for work whose length is unknown."""
    r = rect.height() / 2
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.NEUTRAL[200]))
    p.drawRoundedRect(rect, r, r)
    ink = QColor(theme.BRAND_RED)
    p.setBrush(ink)
    if frac is not None and frac > 0:
        w = max(rect.height(), rect.width() * min(1.0, frac))
        p.drawRoundedRect(QRectF(rect.x(), rect.y(), w, rect.height()), r, r)
    if phase is not None:
        span = (hi - lo) * rect.width()
        pill = max(rect.height(), span * _PILL)
        x = rect.x() + lo * rect.width() + (span - pill) * _ease_in_out(
            1 - abs(2 * (phase % 1.0) - 1))
        p.setClipRect(rect)
        p.drawRoundedRect(QRectF(x, rect.y(), pill, rect.height()), r, r)
    p.restore()


class SmoothBar(QWidget):
    """A thin smooth bar. Range (0, 0) means 'working, length unknown'."""

    def __init__(self, parent=None, height: int = 6):
        super().__init__(parent)
        self._lo, self._hi, self._value = 0, 100, 0
        self._shown = 0.0
        self._phase = 0.0
        self.setFixedHeight(height)
        self.setAccessibleName("Progress")
        self._tick = QTimer(self)
        self._tick.setInterval(16)
        self._tick.timeout.connect(self._advance)

    # ── the QProgressBar surface ──────────────────────────────────────────
    def setRange(self, lo: int, hi: int):
        self._lo, self._hi = int(lo), int(hi)
        self._value = max(self._lo, min(self._value, self._hi))
        self._retarget()

    def setValue(self, value: int):
        self._value = max(self._lo, min(int(value), self._hi)) if self._hi > self._lo \
            else int(value)
        self._retarget()

    def value(self) -> int:
        return self._value

    def minimum(self) -> int:
        return self._lo

    def maximum(self) -> int:
        return self._hi

    def setTextVisible(self, _visible: bool):           # kept for callers
        pass

    # ── state ─────────────────────────────────────────────────────────────
    @property
    def fraction(self) -> float | None:
        if self._hi <= self._lo:
            return None
        return (self._value - self._lo) / (self._hi - self._lo)

    @property
    def shown_fraction(self) -> float:
        return self._shown

    def sizeHint(self) -> QSize:
        return QSize(160, self.height())

    def _retarget(self):
        frac = self.fraction
        if frac is None:
            self._shown = 0.0
        elif not self.isVisible():
            self._shown = frac                  # nobody is watching: no ease
        self._sync_timer()
        self.update()

    def _sync_timer(self):
        frac = self.fraction
        busy = self.isVisible() and (frac is None or self._shown != frac)
        if busy and not self._tick.isActive():
            self._tick.start()
        elif not busy:
            self._tick.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._tick.stop()

    def _advance(self):
        frac = self.fraction
        if frac is None:
            self._phase = (self._phase + _SLIDE) % 1.0
        else:
            self._shown = ease_toward(self._shown, frac)
            if self._shown == frac:
                self._tick.stop()
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        frac = self.fraction
        paint_bar(p, QRectF(self.rect()), None if frac is None else self._shown,
                  self._phase if frac is None else None)
        p.end()
