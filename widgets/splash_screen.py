"""The small animated window shown while the real one is being built.

It runs as its own process. Building the main window keeps Prism's UI thread busy for some seconds, and a window on that
thread cannot repaint in the meantime: it would sit frozen on its first frame. A second, tiny process has a thread of its
own, so the light keeps moving. main.py starts it, and ends it once the window is up; it also ends by itself, so a Prism
that dies while loading never leaves it on the screen.

Light enters the prism as one white line and leaves as a spectrum. Only Qt, theme and paths are imported, so it is on
screen quickly, and it reads and writes nothing of the person's.
"""
from __future__ import annotations

import math
import os
import subprocess
import sys

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

import paths
import theme

WIDTH, HEIGHT = 440, 240
PERIOD = 1.8                    # seconds for one pass of the light
LIFETIME_MS = 45_000            # it closes itself after this, whatever happened to the app
SPECTRUM = ("#E5484D", "#F76B15", "#F5C518", "#30A46C", "#0090FF", "#8E4EC6")
_PRISM_X, _PRISM_Y = WIDTH / 2, 74.0


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class Splash(QWidget):
    def __init__(self, text: str = "Starting…"):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.text = text
        self.seconds = 0.0
        self._logo = QIcon(paths.resource("assets", "prism-logo.svg"))
        self.setFixedSize(WIDTH, HEIGHT)
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.move(screen.availableGeometry().center() - self.rect().center())

    def paintEvent(self, _event) -> None:
        t = self.seconds
        phase = (t % PERIOD) / PERIOD
        float_y = math.sin(t * 2.6) * 2.5
        centre = QPointF(_PRISM_X, _PRISM_Y + float_y)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setPen(QColor(theme.BORDER))
        p.drawRect(0, 0, WIDTH - 1, HEIGHT - 1)

        # one line of light in ...
        start = QPointF(40, centre.y() + 14)
        entry = QPointF(centre.x() - 18, centre.y() + 2)
        reach = _ease(phase / 0.45)
        tip = start + (entry - start) * reach
        beam = QLinearGradient(start, entry)
        faint = QColor(theme.INK)
        faint.setAlpha(0)
        solid = QColor(theme.INK)
        solid.setAlpha(int(150 * (1 - _ease((phase - 0.8) / 0.2))))
        beam.setColorAt(0.0, faint)
        beam.setColorAt(1.0, solid)
        p.setPen(QPen(beam, 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(start, tip)

        # ... a spectrum out
        out = QPointF(centre.x() + 16, centre.y())
        for i, name in enumerate(SPECTRUM):
            grow = _ease((phase - 0.4 - i * 0.025) / 0.35)
            if grow <= 0:
                continue
            fade = 1 - _ease((phase - 0.85) / 0.15)
            end = out + QPointF(148, (i - 2.5) * 11.0) * grow
            colour = QColor(name)
            colour.setAlpha(int(215 * fade))
            tail = QColor(name)
            tail.setAlpha(0)
            ray = QLinearGradient(out, end)
            ray.setColorAt(0.0, colour)
            ray.setColorAt(1.0, tail)
            p.setPen(QPen(ray, 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(out, end)

        self._logo.paint(p, QRectF(centre.x() - 27, centre.y() - 27, 54, 54).toRect())

        p.setPen(QColor(theme.INK))
        p.setFont(QFont(theme.FONT_HEADING, 19, QFont.DemiBold))
        p.drawText(QRectF(0, 128, WIDTH, 36), Qt.AlignCenter, "Prism")
        p.setFont(QFont(theme.FONT_BODY, 10))
        p.drawText(QRectF(0, 168, WIDTH, 24), Qt.AlignCenter, self.text)

        # a bar that keeps moving: how long is left is not known
        track = QRectF(150, 208, 140, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.HAIRLINE))
        p.drawRoundedRect(track, 1.5, 1.5)
        span = 44.0
        x = track.left() - span + (track.width() + span) * _ease((t % 1.3) / 1.3)
        p.setBrush(QColor(theme.INK))
        p.drawRoundedRect(QRectF(x, track.top(), span, track.height()).intersected(track), 1.5, 1.5)
        p.end()


def run(args: list) -> int:
    """The splash process: show, animate, leave when ended or after LIFETIME_MS."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    try:
        theme.load_fonts()
    except Exception:                                # noqa: BLE001 — a system font will do
        pass
    window = Splash(args[0] if args else "Starting…")
    clock = QElapsedTimer()
    clock.start()
    tick = QTimer(window)

    def step():
        window.seconds = clock.elapsed() / 1000.0
        window.update()

    tick.timeout.connect(step)
    tick.start(30)
    QTimer.singleShot(LIFETIME_MS, app.quit)
    window.show()
    return app.exec()


def command(text: str) -> list:
    """How to start the splash process: Prism runs itself with --splash. The installed app is its own program; from
    source, main.py is named too."""
    if paths.is_frozen():
        return [sys.executable, "--splash", text]
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return [sys.executable, main, "--splash", text]


def start(text: str):
    """Start it, or None. A splash screen is never a reason for Prism not to open."""
    try:
        return subprocess.Popen(command(text), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except Exception:                                # noqa: BLE001
        return None


def stop(process) -> None:
    if process is None:
        return
    try:
        process.terminate()
    except Exception:                                # noqa: BLE001 — already gone
        pass
