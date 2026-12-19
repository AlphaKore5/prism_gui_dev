"""Closing Prism's window leaves it by the clock, working, when the owner has
told it to do something by itself. Otherwise it closes as it always has.

Only a close the owner makes on the window counts. An update, Windows shutting
down and "Quit Prism" in the tray all really quit.
"""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

import i18n


def should_stay(window, event) -> bool:
    panel = getattr(window, "today_panel", None)
    if panel is None or not event.spontaneous() or QApplication.instance().isSavingSession():
        return False
    return panel.keeps_working() and QSystemTrayIcon.isSystemTrayAvailable()


def keep_running(window, event) -> bool:
    """From the window's closeEvent. True: it has gone to the tray, do not close."""
    if not should_stay(window, event):
        return False
    tray = getattr(window, "_today_tray", None) or _make(window)
    window._today_tray = tray
    QApplication.instance().setQuitOnLastWindowClosed(False)    # a small window closing must not end it
    event.ignore()
    window.hide()
    tray.show()
    tray.showMessage(i18n.t("Prism is still working"),
                     i18n.t("It is down here by the clock. Right-click it to quit."))
    return True


def _make(window) -> QSystemTrayIcon:
    app = QApplication.instance()
    icon = window.windowIcon()
    if icon.isNull():
        icon = app.style().standardIcon(QStyle.SP_ComputerIcon)
    tray = QSystemTrayIcon(icon, window)
    tray.setToolTip("Prism")

    def show():
        app.setQuitOnLastWindowClosed(True)
        tray.hide()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def pause():
        window.today_panel.pause(True)
        tray.showMessage("Prism", i18n.t("Paused. Nothing is sent by itself."))

    def leave():
        tray.hide()
        window.close()          # not a close the owner made on the window, so it really closes
        app.quit()

    menu = QMenu(window)
    menu.addAction(i18n.t("Open Prism"), show)
    menu.addAction(i18n.t("Pause everything"), pause)
    menu.addSeparator()
    menu.addAction(i18n.t("Quit Prism"), leave)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: show() if reason in (
        QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
    return tray
