"""The real Prism desktop screens, shown in the browser.

The desktop app's own main window (the same code, every screen and dialog)
runs here without a window on screen; the browser shows a picture of it and sends back clicks and
keys. So every feature of the desktop app works on the web the day it ships.

File pickers ask the browser for an upload, saved files are offered as a
download, and web links open in the customer's own browser tab.

shortcut: the picture is a whole JPEG each time it changes (no diff, no
video); fine for a few customers per server, move to a WebRTC stream if
servers get busy.
"""
from __future__ import annotations

import hashlib
import os
import queue
import re
import threading
import time

from PySide6.QtCore import QBuffer, QByteArray, QEventLoop, QObject, QPoint, QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

# the web page's name -> the desktop's own command for that screen
COMMANDS = {"inquiries": "inquiry", "outreach": "email", "leads": "leads", "whatsapp": "whatsapp"}
BUTTONS = {0: Qt.LeftButton, 1: Qt.MiddleButton, 2: Qt.RightButton}
KEYS = {"Enter": Qt.Key_Return, "Backspace": Qt.Key_Backspace, "Tab": Qt.Key_Tab, "Escape": Qt.Key_Escape,
        "Delete": Qt.Key_Delete, "ArrowLeft": Qt.Key_Left, "ArrowRight": Qt.Key_Right, "ArrowUp": Qt.Key_Up,
        "ArrowDown": Qt.Key_Down, "Home": Qt.Key_Home, "End": Qt.Key_End, "PageUp": Qt.Key_PageUp,
        "PageDown": Qt.Key_PageDown, " ": Qt.Key_Space}


def screen_config(home: str) -> str:
    """A big enough pretend screen, or dialogs are squeezed into 800 x 800."""
    path = os.path.join(home, "screen.json")
    with open(path, "w") as f:
        f.write('{"screens":[{"name":"web","x":0,"y":0,"width":1920,"height":1200,'
                '"logicalDpi":96,"logicalBaseDpi":96,"dpr":1}]}')
    return path


def style(app: QApplication, cfg: dict) -> None:
    """The desktop app's own look: fonts, colours and stylesheet, as main.py sets them."""
    import i18n
    import paths
    import theme
    theme.load_fonts()
    theme.apply_palette(app)
    i18n.start(cfg, app)
    with open(paths.resource("style.qss"), encoding="utf-8") as f:
        qss = i18n.style_for_script(f.read())
    app.setStyleSheet(qss.replace("%ASSETS%", paths.resource("assets").replace(os.sep, "/")))


class Screen(QObject):
    """Lives on the Qt thread. Everything else talks to it through run()."""
    _call = Signal(object)

    def __init__(self, app: QApplication, load_cfg, uploads: str, downloads: str):
        super().__init__()
        self.app, self.load_cfg = app, load_cfg
        self.uploads, self.downloads = uploads, downloads
        self.events: queue.Queue = queue.Queue()     # for the browser: pick a file, download, open a link
        self.picked: dict = {}                       # upload id -> saved path
        self.host = None                             # the desktop window, built on first use
        self._call.connect(lambda job: job(), Qt.QueuedConnection)    # never inside the caller, even on this thread
        self._patch()

    # ── crossing from the web thread to the Qt thread ────────────────────
    def run(self, fn, timeout: float = 30):
        """Do fn on the Qt thread and give back its answer."""
        done, box = threading.Event(), {}

        def job():
            try:
                box["value"] = fn()
            except Exception as e:                      # noqa: BLE001
                box["error"] = e
            done.set()

        self._call.emit(job)
        if not done.wait(timeout):
            raise TimeoutError("The screen is busy.")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def post(self, fn) -> None:
        """Do fn on the Qt thread without waiting: a click that opens a window
        only returns when that window closes, and the next click must not wait for it."""
        self._call.emit(fn)

    # ── the desktop's ways out, made web ones ────────────────────────────
    def _patch(self) -> None:
        screen = self
        from addons.inquiry.dialog import InquiryDialog
        InquiryDialog._chase_automatically = lambda self: None      # work.py sends those here: two senders would send twice

        def ask_browser(kind: str, accept: str = "") -> str:
            ident = os.urandom(6).hex()
            screen.events.put({"do": "pick", "id": ident, "many": kind == "many", "accept": accept})
            wait = QEventLoop()
            ticker = QTimer()
            ticker.timeout.connect(lambda: ident in screen.picked and wait.quit())
            ticker.start(200)
            QTimer.singleShot(10 * 60 * 1000, wait.quit)   # nobody chose: as if they pressed Cancel
            wait.exec()
            ticker.stop()
            return screen.picked.pop(ident, "")

        def accept_of(filters: str) -> str:
            import re
            found = re.findall(r"\*(\.\w+)", filters or "")
            return ",".join(sorted(set(found)))

        def open_name(parent=None, caption="", folder="", filters="", *a, **k):
            path = ask_browser("one", accept_of(filters))
            return (path, "") if path else ("", "")

        def open_names(parent=None, caption="", folder="", filters="", *a, **k):
            paths = [p for p in ask_browser("many", accept_of(filters)).split("\n") if p]
            return (paths, "")

        def save_name(parent=None, caption="", suggested="", filters="", *a, **k):
            name = os.path.basename(suggested or "") or "Prism file"
            if "." not in name:
                found = accept_of(filters).split(",")[0]
                name += found if found else ""
            path = os.path.join(screen.downloads, name)
            screen.offer_when_written(path)
            return path, ""

        def folder_name(*a, **k):
            return screen.downloads

        QFileDialog.getOpenFileName = staticmethod(open_name)
        QFileDialog.getOpenFileNames = staticmethod(open_names)
        QFileDialog.getSaveFileName = staticmethod(save_name)
        QFileDialog.getExistingDirectory = staticmethod(folder_name)

        def open_url(url: QUrl) -> bool:
            if url.isLocalFile():
                path = url.toLocalFile()
                if os.path.isfile(path):
                    screen.events.put({"do": "download", "path": path})
                else:
                    screen.events.put({"do": "say", "text": "That opens a folder on the server. Files you save "
                                                            "come to your browser as downloads instead."})
                return True
            if url.scheme() in ("http", "https", "mailto", "tel"):
                screen.events.put({"do": "open", "url": url.toString()})
                return True
            return False

        QDesktopServices.openUrl = staticmethod(open_url)

    def offer_when_written(self, path: str) -> None:
        """A file the screen is saving: send it to the browser once it is complete."""
        def watch():
            size = -1
            for _ in range(600):
                time.sleep(1)
                if os.path.exists(path):
                    now = os.path.getsize(path)
                    if now == size and now > 0:
                        self.events.put({"do": "download", "path": path})
                        return
                    size = now
        threading.Thread(target=watch, daemon=True).start()

    def uploaded(self, ident: str, paths: list) -> None:
        self.picked[ident] = "\n".join(paths)

    # ── what is on screen ────────────────────────────────────────────────
    def open(self, name: str, width: int, height: int, record: str = "") -> None:
        width, height = max(900, min(width, 1920)), max(600, min(height, 1200))
        if self.host is None:
            from main_window import MainWindow
            self.host = MainWindow()
            self.host.sidebar.hide()                 # the web page has its own menu
            self.host.show()
        self.host.move(0, 0)
        self.host.resize(width, height)
        if name == "inquiries" and record:           # straight to one enquiry, after the same licence check as the page
            self.host._authorized_then("inbox", "addon", lambda: self._open_record(record))
        else:
            self.host._handle_command(COMMANDS[name])
        self.host.activateWindow()

    def _open_record(self, record: str) -> None:
        self.host._open_inquiry_dialog()
        panel = self.host.inquiry_work_panel
        if panel is not None and re.fullmatch(r"setup:[0-4]", record):      # Setup, at one of its five tabs
            QTimer.singleShot(0, lambda: panel.open_setup(int(record[-1])))
        elif panel is not None:
            panel._open_card(record)

    def refresh_cfg(self) -> None:
        """The chat saved settings: the screens see them without a restart (same dict, new contents)."""
        if self.host is not None:
            self.host.cfg.clear()
            self.host.cfg.update(self.load_cfg())

    def windows(self) -> list:
        """Visible windows, bottom first: the page, then dialogs, then menus and tips."""
        from mirror import top_of                       # Leads runs beside this window and has a page of its own
        shown = [w for w in self.app.topLevelWidgets() if w.isVisible() and w.width() > 1 and not top_of(w).property("prismWeb")]
        rank = lambda w: (2 if w.windowType() in (Qt.Popup, Qt.ToolTip) else 1 if w is not self.host else 0)
        return sorted(shown, key=rank)

    def picture(self) -> bytes:
        if self.host is None:
            return b""
        canvas = QImage(self.host.size(), QImage.Format_RGB32)
        canvas.fill(Qt.white)
        painter = QPainter(canvas)
        origin = self.host.geometry().topLeft()      # the picture starts at the window's corner, not the screen's
        for w in self.windows():
            if w is not self.host:
                self._keep_inside(w)
            painter.drawPixmap(w.geometry().topLeft() - origin, w.grab())
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QBuffer.WriteOnly)
        canvas.save(buffer, "JPEG", 82)
        return bytes(data)

    def _keep_inside(self, w: QWidget) -> None:
        """A dialog placed off the visible page is moved back onto it."""
        g, area = w.geometry(), self.host.geometry()
        x = min(max(g.x(), area.x()), max(area.x(), area.right() - g.width()))
        y = min(max(g.y(), area.y()), max(area.y(), area.bottom() - g.height()))
        if (x, y) != (g.x(), g.y()):
            w.move(x, y)

    def frame(self, seen: str) -> tuple[str, bytes]:
        """(tag, picture); an empty picture when nothing changed since `seen`."""
        image = self.picture()
        if not image:
            return "", b""
        tag = hashlib.blake2b(image, digest_size=8).hexdigest()
        return tag, b"" if tag == seen else image

    # ── what the person does ─────────────────────────────────────────────
    def _target(self, x: int, y: int):
        if self.host is None:
            return QWidget()
        for w in reversed(self.windows()):
            if w.geometry().contains(x, y):
                return w
        return self.host

    def act(self, e: dict) -> None:
        kind = e.get("t")
        mods = Qt.KeyboardModifier.NoModifier
        for flag, mod in (("shift", Qt.ShiftModifier), ("ctrl", Qt.ControlModifier), ("alt", Qt.AltModifier)):
            if e.get(flag):
                mods |= mod
        origin = self.host.geometry().topLeft() if self.host is not None else QPoint()
        if kind in ("down", "up", "move", "dbl", "wheel"):
            e = dict(e, x=int(e.get("x", 0)) + origin.x(), y=int(e.get("y", 0)) + origin.y())
        if kind in ("down", "up", "move", "dbl"):
            x, y = int(e.get("x", 0)), int(e.get("y", 0))
            w = self._target(x, y)
            window = w.windowHandle()
            if window is None:
                return
            point = QPoint(x, y) - w.geometry().topLeft()
            button = BUTTONS.get(int(e.get("b", 0)), Qt.LeftButton)
            if kind == "down":
                self.front = w                       # keys go to the window last clicked
                w.raise_()
                w.activateWindow()
                QTest.mousePress(window, button, mods, point)
            elif kind == "up":
                QTest.mouseRelease(window, button, mods, point)
            elif kind == "dbl":
                QTest.mouseDClick(window, button, mods, point)
            else:
                QTest.mouseMove(window, point)
        elif kind == "wheel":
            x, y = int(e.get("x", 0)), int(e.get("y", 0))
            w = self._target(x, y)
            inner = w.childAt(QPoint(x, y) - w.geometry().topLeft()) or w
            local = inner.mapFrom(w, QPoint(x, y) - w.geometry().topLeft())
            from PySide6.QtGui import QWheelEvent
            dy = -int(float(e.get("dy", 0)))
            event = QWheelEvent(QPointF(local), QPointF(x, y), QPoint(0, 0), QPoint(0, max(-480, min(480, dy))),
                                Qt.NoButton, mods, Qt.NoScrollPhase, False)
            QApplication.sendEvent(inner, event)
        elif kind in ("key", "text"):
            front = getattr(self, "front", None)
            if front is None or not front.isVisible():
                front = next((w for w in reversed(self.windows()) if w.windowType() not in (Qt.Popup, Qt.ToolTip)), self.host)
            target = QApplication.focusWidget() or front.focusWidget() or front
            if kind == "text":
                QTest.keyClicks(target, str(e.get("text", ""))[:2000])
                return
            key = KEYS.get(e.get("key", ""))
            if key is None and len(e.get("key", "")) == 1:
                key = Qt.Key(ord(e["key"].upper()))
            if key is not None:
                QTest.keyClick(target, key, mods)
