"""A desktop Prism screen as a real web page: its own buttons, boxes, tables, menus and dialogs, drawn in HTML.

The desktop's own screen object runs here unseen. tree() describes the controls it is showing; act() does to a control
what a person at the desktop would. So every button, rule, price, question and saved file is the desktop's own, and a
button added there is on the web the same day. The page is mirror.html + wa-static/mirror.js.

screen.py sends a picture of a window; this sends the controls themselves, so text is text, boxes are boxes and it fits
a phone.

shortcut: the whole tree is sent each time something changed; send only the changed parts if pages get slow over the internet.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import threading
import time

import shiboken6
from PySide6.QtCore import QBuffer, QByteArray, QDate, QEvent, QEventLoop, QItemSelectionModel, QObject, QPoint, QPointF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QFontInfo, QMouseEvent, QPixmap, QRegion
from PySide6.QtGui import Qt as GuiQt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QBoxLayout, QCheckBox, QComboBox, QDateEdit, QDialog,
    QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPlainTextEdit,
    QProgressBar, QRadioButton, QScrollArea, QSizeGrip, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QTableWidget,
    QTabWidget, QTextEdit, QWidget,
)

LOG = logging.getLogger("prism.webchat")
KEYS = {"Enter": Qt.Key_Return, "Escape": Qt.Key_Escape, "Backspace": Qt.Key_Backspace, "Delete": Qt.Key_Delete}
FRONT = [None]                          # the surface the person used last: files and links go to its page
NO_LIMIT = 16777215


def top_of(w) -> QWidget:
    """The outermost parent: a dialog belongs to the screen that opened it."""
    while w.parent() is not None:
        w = w.parent()
    return w


# ── the desktop's stylesheets, as CSS ────────────────────────────────────────
_PSEUDO = {"hover": ":hover", "pressed": ":active", "focus": ":focus", "disabled": ".off", "!enabled": ".off",
           "enabled": ":not(.off)", "!disabled": ":not(.off)", "checked": ".on", "!checked": ":not(.on)", "!hover": ":not(:hover)"}


def _selector(text: str) -> str:
    """A Qt selector as a CSS one; '' when the web has no such thing (a scrollbar handle, a combo's arrow)."""
    if "::" in text or text == "*":
        return ""
    out = []
    for part in text.replace(">", " > ").split():
        if part in (">", "*"):
            out.append(part)
            continue
        m = re.fullmatch(r"\.?(\w+)?((?:#[\w-]+)?)((?:\[[^\]]+\])*)((?::!?[\w-]+)*)", part)
        if not m:
            return ""
        css = ("." + m[1] if m[1] else "") + (".n-" + m[2][1:] if m[2] else "")
        css += re.sub(r"\[(\w+)\s*=\s*\"?([^\"\]]*)\"?\]", r'[data-p-\1="\2"]', m[3])
        for state in m[4].split(":")[1:]:
            if state not in _PSEUDO:
                return ""
            css += _PSEUDO[state]
        out.append(css or "*")
    return " ".join(out)


def _declarations(text: str) -> str:
    out = []
    for line in text.split(";"):
        name, _, value = line.partition(":")
        name, value = name.strip().lower(), value.strip()
        if not value or "gradient" in value or "url(" in value or name.startswith(("qproperty", "subcontrol", "selection", "image", "outline", "spacing", "gridline", "icon")):
            continue
        # Qt counts a colour's last part to 255, the web to 1
        value = re.sub(r"rgba\(([^)]+?),\s*([\d.]+)\)", lambda m: f"rgba({m[1]},{float(m[2]) / 255 if float(m[2]) > 1 else float(m[2]):.3f})", value)
        out.append(f"{name}:{value}")
        if name == "text-align":                        # a button's words are placed by its flex box
            out.append("justify-content:" + {"left": "flex-start", "right": "flex-end"}.get(value, "center"))
    return ";".join(out)


def to_css(sheet: str, scope: str = "") -> str:
    out = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)):
        body = _declarations(body)
        for one in selectors.split(","):
            css = _selector(one.strip())
            if css and body:
                out.append(f":is({css}):is({scope},{scope} *){{{body}}}" if scope else f"{css}{{{body}}}")
    return "\n".join(out)


def _plain(text: str) -> str:
    """A button's words without the mark for its shortcut letter."""
    return re.sub(r"&(.)", r"\1", text or "")


class Mirror(QObject):
    """One desktop screen on the web. Lives on the Qt thread; everything else goes through run() and post()."""
    _call = Signal(object)

    def __init__(self, app: QApplication, name: str, build, uploads: str, downloads: str, share, words: dict | None = None):
        super().__init__()
        self.app, self.name, self.build = app, name, build
        self.uploads, self.downloads, self.share = uploads, os.path.normpath(downloads), share
        self.words = words or {}
        self.events: queue.Queue = queue.Queue()        # for the page: choose a file, a download, a link, copied words
        self.picked: dict = {}
        self.arriving: dict = {}                        # files of a choice still on their way
        self.root = None
        self.known: dict = {}                           # id -> control, only those in the last tree sent
        self.count = 0
        self.css: dict = {}                             # a stylesheet's name -> its CSS
        self.images: dict = {}
        self._keys: dict = {}
        self.woken: set = set()
        self.menu = None                                # (menu, the button it hangs from)
        self._call.connect(lambda job: job(), Qt.QueuedConnection)
        self._ways_out()

    # ── crossing from the web's threads to the Qt thread ─────────────────
    def run(self, fn, timeout: float = 30):
        done, box = threading.Event(), {}

        def job():
            try:
                box["value"] = fn()
            except Exception as e:                      # noqa: BLE001 — handed to the asker below
                box["error"] = e
            done.set()
        self._call.emit(job)
        if not done.wait(timeout):
            raise TimeoutError("This screen is busy. Try again in a moment.")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def post(self, fn, wait: float = 0.4) -> None:
        """Do fn there, but do not wait long: a click that opens a question only returns once it is answered."""
        done = threading.Event()

        def job():
            try:
                fn()
            except Exception:                           # noqa: BLE001
                LOG.exception("%s: an action failed", self.name)
                self.events.put({"do": "say", "text": "That did not work. Try again; if it keeps happening, tell AlphaKore."})
            finally:
                done.set()
        self._call.emit(job)
        done.wait(wait)

    # ── files, links and copied words: the browser's, not this computer's ─
    def _ways_out(self) -> None:
        mine = lambda: FRONT[0] is self
        import viewer
        kept = {n: getattr(QFileDialog, n) for n in ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory")}
        url_before, view_before = QDesktopServices.openUrl, viewer.open_file

        def accept(filters: str) -> str:
            return ",".join(sorted(set(re.findall(r"\*(\.\w+)", filters or ""))))

        def pick(many: bool, filters: str) -> list:
            ident = os.urandom(6).hex()
            self.events.put({"do": "pick", "id": ident, "many": many, "accept": accept(filters)})
            wait, ticker = QEventLoop(), QTimer()
            ticker.timeout.connect(lambda: ident in self.picked and wait.quit())
            ticker.start(150)
            QTimer.singleShot(10 * 60 * 1000, wait.quit)    # nobody chose: as if they pressed Cancel
            wait.exec()
            ticker.stop()
            return self.picked.pop(ident, [])

        def open_name(parent=None, caption="", folder="", filters="", *a, **k):
            if not mine():
                return kept["getOpenFileName"](parent, caption, folder, filters, *a, **k)
            return (pick(False, filters) or [""])[0], ""

        def open_names(parent=None, caption="", folder="", filters="", *a, **k):
            return (pick(True, filters), "") if mine() else kept["getOpenFileNames"](parent, caption, folder, filters, *a, **k)

        def save_name(parent=None, caption="", suggested="", filters="", *a, **k):
            if not mine():
                return kept["getSaveFileName"](parent, caption, suggested, filters, *a, **k)
            name = os.path.basename(suggested or "") or "Prism file"
            if "." not in name:
                name += accept(filters).split(",")[0]
            path = os.path.join(self._fresh_folder(), name)
            self._offer_when_written(path)
            return path, ""

        def folder_name(*a, **k):
            return self._fresh_folder() if mine() else kept["getExistingDirectory"](*a, **k)

        def open_url(url) -> bool:
            if not mine():
                return url_before(url)
            url = QUrl(url)
            if url.scheme() not in ("http", "https", "mailto", "tel"):
                return False
            self.events.put({"do": "open", "url": url.toString(QUrl.FullyEncoded)})
            return True

        def view(path, parent=None) -> bool:
            if not mine():
                return view_before(path, parent)
            path = os.path.normpath(os.fsdecode(path)) if path else ""
            if os.path.isfile(path):
                self._offer(path)
            elif path.startswith(self.downloads):               # files just saved together
                for name in sorted(os.listdir(path)):
                    self._offer(os.path.join(path, name))
            else:
                self.events.put({"do": "say", "text": "These files are kept with your Prism account. Press Open on one to download it."})
            return True

        QFileDialog.getOpenFileName, QFileDialog.getOpenFileNames = staticmethod(open_name), staticmethod(open_names)
        QFileDialog.getSaveFileName, QFileDialog.getExistingDirectory = staticmethod(save_name), staticmethod(folder_name)
        QDesktopServices.openUrl = staticmethod(open_url)
        viewer.open_file = view
        self.app.clipboard().dataChanged.connect(
            lambda: mine() and self.events.put({"do": "copy", "text": self.app.clipboard().text()}))

    def _fresh_folder(self) -> str:
        path = os.path.join(self.downloads, time.strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex())
        os.makedirs(path)
        return path

    def _offer(self, path: str) -> None:
        home = os.path.realpath(os.path.expanduser("~")) + os.sep
        if os.path.isfile(path) and os.path.realpath(path).startswith(home):     # a list brought in can name any folder of the server
            self.events.put({"do": "download", "url": self.share(path), "name": os.path.basename(path)})

    def _offer_when_written(self, path: str) -> None:
        def watch():
            size = -1
            for _ in range(1200):
                time.sleep(0.5)
                now = os.path.getsize(path) if os.path.exists(path) else -1
                if now == size and now > 0:
                    return self._offer(path)
                size = now
        threading.Thread(target=watch, daemon=True).start()

    def uploaded(self, ident: str, paths: list) -> None:
        self.picked[ident] = paths

    def take(self, ident: str, name: str, raw: bytes, more: bool) -> dict:
        """One file of a choice; the screen goes on once the last one is here. An empty name means Cancel."""
        waiting = self.arriving.setdefault(ident, [])
        if name:
            folder = os.path.join(self.uploads, os.urandom(4).hex())
            os.makedirs(folder)
            path = os.path.join(folder, re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", os.path.basename(name))[-120:].lstrip(".") or "file")
            with open(path, "wb") as f:
                f.write(raw)
            waiting.append(path)
        if not more:
            self.uploaded(ident, self.arriving.pop(ident))
        return {"ok": True}

    # ── opening ──────────────────────────────────────────────────────────
    def show(self) -> None:
        """Build the screen the first time; after that, let it read the settings again as the desktop does."""
        FRONT[0] = self
        if self.root is None:
            self.root = self.build()
            self.css["app"] = to_css(self.app.styleSheet())
            self.root.setAttribute(Qt.WA_DontShowOnScreen, True)
            self.root.setProperty("prismWeb", True)     # screen.py leaves these windows out of its picture
            if self.app.platformName() != "offscreen":
                self.app.installEventFilter(self)       # its dialogs must not open on the server's own screen either
            self.root.resize(1500, 900)
            self.root.show()
        elif not self._dialogs():
            self.root.hide()
            self.root.show()

    def act_size(self, width) -> None:
        """As wide as the browser, so what the desktop folds away on a small window folds here too."""
        width = max(1125, min(int(width or 1500), 2400))
        if width != self.root.width():
            self.post(lambda: self.root.resize(width, 900))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Polish and isinstance(obj, QWidget) and obj.isWindow() and top_of(obj) is self.root:
            obj.setAttribute(Qt.WA_DontShowOnScreen, True)
        return False

    def _dialogs(self) -> list:
        """What stands over the page, oldest first: dialogs, then popups."""
        found = [w for w in self.app.topLevelWidgets() if w is not self.root and w.isVisible() and top_of(w) is self.root
                 and w.windowType() != Qt.ToolTip]
        for w in found:
            if not w.property("webOrder"):
                self.count += 1
                w.setProperty("webOrder", self.count)
        return sorted(found, key=lambda w: (w.windowType() == Qt.Popup, w.property("webOrder")))

    # ── describing ───────────────────────────────────────────────────────
    def tree(self) -> dict:
        self.seen: dict = {}
        out = {"root": self._node(self.root), "over": []}
        for w in self._dialogs():
            if isinstance(w, QMenu):
                out["over"].append(self._menu(w))
            else:
                n = self._node(w)
                out["over"].append({"i": n.get("i"), "title": w.windowTitle() if isinstance(w, (QMessageBox,)) or not w.findChild(QWidget, "dialogHeader") else "",
                                    "modal": w.isModal(), "pop": w.windowType() == Qt.Popup, "w": max(w.width(), w.sizeHint().width()), "body": n})
        if self.menu is not None:
            menu, anchor = self.menu
            if shiboken6.isValid(menu) and shiboken6.isValid(anchor):
                out["over"].append(self._menu(menu, self._id(anchor)))
            else:
                self.menu = None
        if self.menu is None and not any("menu" in o for o in out["over"]):
            self.woken.clear()
        self.known = self.seen
        return out

    def _menu(self, menu: QMenu, anchor=None) -> dict:
        def items(m):
            out = []
            for a in m.actions():
                if not a.isVisible():
                    continue
                one = {"i": self._id(a), "text": _plain(a.text()), "off": not a.isEnabled(), "sep": a.isSeparator()}
                if m.toolTipsVisible() and a.toolTip() not in ("", a.text()):
                    one["tip"] = a.toolTip()
                if a.isCheckable():
                    one["on"] = a.isChecked()
                if a.menu() is not None:
                    if id(a.menu()) not in self.woken:  # once per opening: some menus are filled at that moment
                        self.woken.add(id(a.menu()))
                        a.menu().aboutToShow.emit()
                    one["sub"] = items(a.menu())
                out.append(one)
            return out
        return {"i": self._id(menu), "menu": items(menu), "at": anchor}

    def _id(self, obj) -> int:
        ident = obj.property("webId")
        if not ident:
            self.count += 1
            ident = self.count
            obj.setProperty("webId", ident)
        self.seen[ident] = obj
        return ident

    def _sheet(self, text: str) -> str:
        name = "q" + hashlib.blake2b(text.encode(), digest_size=5).hexdigest()
        if name not in self.css:
            self.css[name] = to_css(text, "." + name)
        return name

    def _image(self, pix: QPixmap) -> dict | None:
        if pix is None or pix.isNull():
            return None
        key = pix.cacheKey()
        if key not in self._keys:
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QBuffer.WriteOnly)
            pix.save(buffer, "PNG")
            name = hashlib.blake2b(bytes(data), digest_size=8).hexdigest()
            self.images[name], self._keys[key] = bytes(data), name
            for old in list(self._keys)[:-3000]:
                del self._keys[old]
        ratio = pix.devicePixelRatio() or 1
        return {"src": self._keys[key], "w": round(pix.width() / ratio), "h": round(pix.height() / ratio)}

    def _node(self, w: QWidget) -> dict:
        names = [c.__name__ for c in type(w).__mro__ if issubclass(c, QWidget) and c is not QWidget]
        n = {"i": self._id(w), "c": " ".join(names) or "QWidget"}
        if w.objectName():
            n["n"] = re.sub(r"[^\w-]", "", w.objectName())
        sheet = w.styleSheet()
        if sheet:
            if "{" in sheet:
                n["q"] = self._sheet(sheet)
            else:
                n["s"] = _declarations(sheet)
        if not w.isEnabled():
            n["off"] = 1
        tip = w.toolTip()
        if tip:
            n["tip"] = re.sub(r"<[^>]+>", "", tip).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&") if tip.startswith("<") else tip
        if w.accessibleName():
            n["name"] = w.accessibleName()
        props = {}
        for name in (bytes(p).decode("ascii", "ignore") for p in w.dynamicPropertyNames()):
            if name.startswith(("_", "web", "prismWeb")):       # Qt's own and ours; some of Qt's cannot even be read
                continue
            value = w.property(name)
            if isinstance(value, (str, bool, int)):
                props[name] = str(value).lower() if isinstance(value, bool) else str(value)
        if props:
            n["p"] = props
        lo, hi = w.minimumSize(), w.maximumSize()
        if lo.width() == hi.width():
            n["W"] = lo.width()
        else:
            if hi.width() < NO_LIMIT:
                n["xw"] = hi.width()
            if lo.width() > 1:
                n["mw"] = lo.width()
        if lo.height() == hi.height():
            n["H"] = lo.height()
        try:
            self._fill(w, n)
        except Exception:                               # noqa: BLE001 — one control that cannot be drawn must not blank the page
            LOG.exception("%s: could not draw %s", self.name, n["c"])
            n.update(k="label", text=w.accessibleName() or w.toolTip())
        return n

    def _fill(self, w: QWidget, n: dict) -> None:
        if type(w).__name__ == "Tour":                  # the walkthrough: its card, and the control it points at
            target = w._targets().get(w.key()) if w.key() else None
            target = target[0] if isinstance(target, (tuple, list)) else target
            n.update(k="tour", body=self._node(w._card), at=self._id(target) if isinstance(target, QWidget) else None)
        elif type(w).__name__ == "_Scrim":              # the shade beside an open card: a click there closes it
            n.update(k="box", press=1, name="Close")
        elif type(w).__name__ == "Loader":
            n["k"] = "busy"
        elif isinstance(w, QTableWidget):
            self._table(w, n)
        elif isinstance(w, QLabel):
            self._label(w, n)
        elif isinstance(w, QAbstractButton):
            self._button(w, n)
        elif isinstance(w, QTabWidget):
            bar = w.tabBar()
            n.update(k="tabs", v=w.currentIndex(), tabs=[] if bar.isHidden() else [{"text": _plain(w.tabText(i)), "tip": w.tabToolTip(i), "off": not w.isTabEnabled(i),
                                                                                     "gone": not w.isTabVisible(i)} for i in range(w.count())],
                     kids=[self._node(w.currentWidget())] if w.currentWidget() is not None else [])
        elif isinstance(w, QListWidget):
            lines = [w.item(i) for i in range(w.count())]
            n.update(k="list", v=w.currentRow(), items=[{"text": x.text(), "tip": x.toolTip(), "gone": x.isHidden()} for x in lines])
        elif isinstance(w, QLineEdit):
            path = self._path_box(w)
            n.update(k="line", v=os.path.basename(w.text()) if path else w.text(), ph=w.placeholderText(), ro=path or w.isReadOnly(), secret=w.echoMode() != QLineEdit.Normal, max=w.maxLength())
        elif isinstance(w, (QPlainTextEdit, QTextEdit)):
            if isinstance(w, QTextEdit) and w.isReadOnly():
                n.update(k="label", html=w.toHtml(), wrap=1)
            else:
                n.update(k="area", v=w.toPlainText(), ph=w.placeholderText(), ro=w.isReadOnly())
        elif isinstance(w, QDateEdit):
            n.update(k="date", v=w.date().toString("yyyy-MM-dd"))
        elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
            n.update(k="spin", v=w.value(), lo=w.minimum(), hi=w.maximum(), step=w.singleStep(), pre=w.prefix(), suf=w.suffix(), special=w.specialValueText())
        elif isinstance(w, QComboBox):
            n.update(k="combo", v=w.currentIndex(), items=[w.itemText(i) for i in range(w.count())])
            if w.isEditable():                          # type a new one, or pick
                n.update(k="either", v=w.currentText(), ph=w.lineEdit().placeholderText())
        elif isinstance(w, QProgressBar):
            n.update(k="bar", v=(w.value() - w.minimum()) / max(1, w.maximum() - w.minimum()))
        elif isinstance(w, QScrollArea):
            n.update(k="scroll", kids=[self._node(w.widget())] if w.widget() is not None and not w.widget().isHidden() else [])
        elif isinstance(w, QSplitter):
            sizes = w.sizes()
            n.update(k="split", down=w.orientation() == Qt.Vertical,
                     kids=[{**self._node(w.widget(i)), "size": sizes[i], "g": 1 if w.widget(i).sizePolicy().horizontalStretch() or sizes[i] == max(sizes) else 0}
                           for i in range(w.count()) if not w.widget(i).isHidden() and w.widget(i).maximumWidth()])
        elif isinstance(w, QStackedWidget):
            n.update(k="stack", kids=[self._node(w.currentWidget())] if w.currentWidget() is not None else [])
        else:
            self._box(w, n)

    @staticmethod
    def _path_box(w: QLineEdit) -> bool:
        """A box for a file of this computer: on the web it is filled by choosing a file, never typed — it could name another customer's."""
        return type(w.parentWidget()).__name__ == "_Picker"

    def _said(self, text: str) -> str:
        if self.words:
            import i18n
            text = next((new for old, new in self.words.items() if text in (old, i18n.t(old))), text)
        return text

    def _box(self, w: QWidget, n: dict) -> None:
        lay = w.layout()
        fraction = getattr(w, "_fraction", getattr(w, "fraction", None))
        loose = [c for c in w.children() if isinstance(c, QWidget) and not c.isWindow() and not c.isHidden() and not isinstance(c, QSizeGrip)
                 and c.maximumHeight() and c.maximumWidth() and type(c).__name__ != "ShadowUnder"]
        if lay is None and isinstance(fraction, (int, float)) and not isinstance(fraction, bool):
            n.update(k="bar", v=float(fraction))
            return
        painted = any("paintEvent" in vars(c) for c in type(w).__mro__ if c.__module__.split(".")[0] != "PySide6" and issubclass(c, QWidget))
        if lay is None and not loose and painted:           # drawn by hand on the desktop: send the drawing
            pix = QPixmap(w.size() * 2)
            pix.setDevicePixelRatio(2)
            pix.fill(Qt.transparent)
            w.render(pix, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            n.update(k="img", img=self._image(pix))
            return
        n["k"] = "box"
        if getattr(w, "_current", False) is True or getattr(w, "_picked", False) is True:      # a card the desktop paints with a dark edge
            n["on"] = 1
        if lay is not None:
            n["lay"] = self._layout(lay)
            placed = self._placed(lay)
            loose = [c for c in loose if c not in placed]
            n["over"] = [{**self._node(c), "float": [c.x(), c.y(), c.width(), c.height()], "right": c.geometry().right() >= w.width() - 4} for c in loose]
        elif loose:
            n["lay"] = {"d": "col", "m": [0, 0, 0, 0], "gap": 0, "items": [{**self._node(c), "g": 1} for c in loose]}
        if isinstance(w, QFrame) and w.frameShape() in (QFrame.HLine, QFrame.VLine) and lay is None:
            n["rule"] = "h" if w.frameShape() == QFrame.HLine else "v"
        if self._pressable(w):
            n["press"] = 1

    @staticmethod
    def _pressable(w: QWidget) -> bool:
        own = any(("mousePressEvent" in vars(c) or "mouseReleaseEvent" in vars(c)) for c in type(w).__mro__
                  if issubclass(c, QWidget) and c.__module__.split(".")[0] != "PySide6")
        return own and w.cursor().shape() == Qt.PointingHandCursor or type(w).__name__ == "_ClickLabel"

    def _placed(self, lay) -> set:
        out = set()
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item.widget() is not None:
                out.add(item.widget())
            elif item.layout() is not None:
                out |= self._placed(item.layout())
        return out

    def _layout(self, lay) -> dict:
        m = lay.contentsMargins()
        out = {"m": [m.top(), m.right(), m.bottom(), m.left()], "gap": max(0, lay.spacing()), "items": []}
        grid = isinstance(lay, (QGridLayout, QFormLayout))
        box = isinstance(lay, QBoxLayout)
        across = box and lay.direction() in (QBoxLayout.LeftToRight, QBoxLayout.RightToLeft)
        out["d"] = "grid" if grid else "flow" if not box else "row" if across else "col"
        if grid:
            out["gap2"] = [max(0, lay.verticalSpacing()), max(0, lay.horizontalSpacing())]
        elif not box:
            out["gap"] = getattr(lay, "_h", 8)
        want = []                                       # how much each one may take of the space left over
        for i in range(lay.count()):
            item = lay.itemAt(i)
            w, sub = item.widget(), item.layout()
            if w is not None:
                if w.isHidden() or not w.maximumHeight() or not w.maximumWidth():
                    continue
                node = self._node(w)
                policy = w.sizePolicy().horizontalPolicy() if across else w.sizePolicy().verticalPolicy()
                grows = 2 if item.expandingDirections() & (Qt.Horizontal if across else Qt.Vertical) else 1 if policy.value & QSizePolicy.PolicyFlag.GrowFlag.value else 0
                if not across and ("H" in node or grows == 1 and node["k"] not in ("box", "stack", "scroll", "split", "table")):
                    grows = 0                           # words and buttons are never pulled taller than they are
            elif sub is not None:
                node = {"k": "lay", "lay": self._layout(sub)}
                if not node["lay"]["items"]:
                    continue
                grows = 2 if item.expandingDirections() & (Qt.Horizontal if across else Qt.Vertical) else 1
            else:
                size, big = item.sizeHint(), item.expandingDirections() & (Qt.Horizontal if across else Qt.Vertical)
                node, grows = {"k": "gap", "size": size.width() if across else size.height()}, 2 if big else 0
            stretch = lay.stretch(i) if box else 0
            where = item.alignment()
            if where:
                node["al"] = [("r" if where & Qt.AlignRight else "c" if where & Qt.AlignHCenter else "l" if where & Qt.AlignLeft else ""),
                              ("t" if where & Qt.AlignTop else "b" if where & Qt.AlignBottom else "c" if where & Qt.AlignVCenter else "")]
            if isinstance(lay, QGridLayout):
                node["at"] = list(lay.getItemPosition(i))
            elif isinstance(lay, QFormLayout):
                r, role = lay.getItemPosition(i)
                node["at"] = [r, 0 if role != QFormLayout.FieldRole else 1, 1, 2 if role == QFormLayout.SpanningRole else 1]
            want.append((stretch, grows))
            out["items"].append(node)
        if box:
            by_stretch, best = any(s for s, _g in want), max((g for _s, g in want), default=0)
            for node, (stretch, grows) in zip(out["items"], want):
                node["g"] = stretch if by_stretch else (1 if best and grows == best else 0)
        elif isinstance(lay, QGridLayout):
            stretches = [lay.columnStretch(c) for c in range(lay.columnCount())]
            out["cols"] = stretches if any(stretches) else [1] * len(stretches)
        elif grid:
            out["cols"] = [0, 1]
        return out

    def _label(self, w: QLabel, n: dict) -> None:
        n["k"] = "label"
        pix = w.pixmap()
        full = getattr(w, "full", None) or getattr(w, "full_text", None)
        text = full() if callable(full) else w.text()
        if not text and pix is not None and not pix.isNull():
            n.update(k="img", img=self._image(pix))
            return
        text = self._said(text)
        text = re.sub(re.escape(self.downloads) + r"[/\\][^/\\]+[/\\]", "", text)     # where the server keeps it says nothing to anyone
        rich = w.textFormat() == Qt.RichText or w.textFormat() == Qt.AutoText and GuiQt.mightBeRichText(text)
        n["html" if rich else "text"] = text
        if callable(full):
            n["cut"] = 1
            if getattr(w, "_ink", ""):
                n["s"] = f"color:{w._ink}"
        if w.testAttribute(Qt.WA_SetFont) and not w.styleSheet():      # a size set in code, not in a stylesheet
            font = QFontInfo(w.font())
            n["s"] = n.get("s", "") + f";font-size:{font.pixelSize()}px;font-weight:{w.font().weight().value}" + (";font-family:'Geist Mono'" if "Mono" in w.font().family() else "")
        m = w.contentsMargins()
        if m.left() or m.top() or m.right() or m.bottom():
            n["pad"] = [m.top(), m.right(), m.bottom(), m.left()]
        if w.wordWrap():
            n["wrap"] = 1
        if w.alignment() & (Qt.AlignRight | Qt.AlignHCenter):
            n["ta"] = "right" if w.alignment() & Qt.AlignRight else "center"
        if w.font().capitalization() == QFont.AllUppercase:
            n["caps"] = 1
        if getattr(w, "_mark", False):
            n["mark"] = 1
        if w.textInteractionFlags() & Qt.TextSelectableByMouse:
            n["sel"] = 1
        if self._pressable(w):
            n["press"] = 1

    def _button(self, w: QAbstractButton, n: dict) -> None:
        if w.isCheckable():
            n["on"] = w.isChecked()
        if isinstance(w, (QCheckBox, QRadioButton)):
            n.update(k="radio" if isinstance(w, QRadioButton) else "check", text=self._said(_plain(w.text())))
            if isinstance(w, QCheckBox) and w.checkState() == Qt.PartiallyChecked:
                n["part"] = 1
        elif any(c.__name__ == "ToggleSwitch" for c in type(w).__mro__):
            n["k"] = "switch"
        elif w.layout() is not None:                    # a button laid out like a row: a filter's heading, a chip
            n.update(k="press", lay=self._layout(w.layout()))
        else:
            n.update(k="button", text=_plain(w.text()))
            if not w.icon().isNull():
                n["img"] = self._image(w.icon().pixmap(w.iconSize(), 2.0))
            menu = getattr(w, "menu", lambda: None)()
            if menu is not None:
                n["menu"] = 1

    def _table(self, w: QTableWidget, n: dict) -> None:
        head = w.horizontalHeader()
        cols = [c for c in range(w.columnCount()) if not w.isColumnHidden(c)]
        state = getattr(head, "check_state", None)
        n.update(k="table", cur=w.currentRow(), cols=[{"text": w.horizontalHeaderItem(c).text() if w.horizontalHeaderItem(c) else "",
                                                       "look": type(w.itemDelegateForColumn(c)).__name__ if w.itemDelegateForColumn(c) else ""} for c in cols],
                 rows=[], idx=cols, headless=head.isHidden())
        if state is not None:
            n["all"] = {Qt.Checked: 2, Qt.PartiallyChecked: 1}.get(state(), 0)
        n["press"] = 1 if state is not None or w.selectionMode() != QTableWidget.NoSelection else 0
        if w.selectionMode() == QTableWidget.ExtendedSelection:
            n["sel"] = sorted({i.row() for i in w.selectedIndexes()})
        typed = w.editTriggers() != QTableWidget.NoEditTriggers
        for r in range(w.rowCount()):
            if w.isRowHidden(r):
                continue
            cells = []
            for c in cols:
                item, inside = w.item(r, c), w.cellWidget(r, c)
                if inside is not None:
                    cells.append({"node": self._node(inside)})
                    continue
                if item is None:
                    cells.append({})
                    continue
                cell = {"t": item.text()}
                second = item.data(Qt.UserRole + 1)
                if isinstance(second, str) and second:
                    cell["t2"] = second
                if item.flags() & Qt.ItemIsUserCheckable and item.data(Qt.CheckStateRole) is not None:
                    cell["on"] = item.checkState() == Qt.Checked
                look = n["cols"][cols.index(c)]["look"]
                if not look:
                    if typed and item.flags() & Qt.ItemIsEditable and item.flags() & Qt.ItemIsEnabled:
                        cell["edit"] = 1
                    for key, brush in (("fg", item.foreground()), ("bg", item.background())):
                        if brush.style() != Qt.NoBrush:
                            cell[key] = brush.color().name()
                if look in ("_PillDelegate", "_StageDelegate", "_FitDelegate"):
                    cell["tone"] = self._tone(look, item)
                if item.data(Qt.UserRole) == "Find email":
                    cell["act"] = 1
                if item.toolTip():
                    cell["tip"] = item.toolTip()
                if item.textAlignment() & Qt.AlignRight:
                    cell["ta"] = "right"
                cells.append(cell)
            n["rows"].append({"r": r, "cells": cells})

    @staticmethod
    def _tone(look: str, item) -> list:
        """The colours the desktop paints this cell with: [ink, ground], or [] for a quiet outline."""
        import theme
        from addons.leads import cockpit, companies_page
        if look == "_FitDelegate":
            fit = item.data(Qt.UserRole + 2)
            return list(cockpit._fit_tone(float(fit))) if fit else [theme.NEUTRAL[700], theme.NEUTRAL[100]]
        table = companies_page._STAGE_TONE if look == "_StageDelegate" else cockpit._TONE
        if item.text() in cockpit._OUTLINE or look == "_StageDelegate" and item.text() == companies_page.i18n.t(companies_page._NET_NEW):
            return []
        return list(table.get(item.text(), (theme.INFO_INK, theme.INFO_BG)))

    # ── doing ────────────────────────────────────────────────────────────
    def _may(self, w) -> bool:
        """Only what the page is really showing, and nothing under a question that has to be answered first."""
        if not isinstance(w, QWidget) or not shiboken6.isValid(w) or not w.isEnabled() or not w.isVisible():
            return False
        modal = [d for d in self._dialogs() if d.isModal()]
        window = w.window()
        return not modal or window is modal[-1] or window.windowType() == Qt.Popup

    def act(self, e: dict) -> None:
        FRONT[0] = self
        w, do = self.known.get(e.get("i")), e.get("do")
        if do == "menu":                                # a line of an open menu
            menu, self.menu = self.menu, None
            showing = [d for d in self._dialogs() if isinstance(d, QMenu)]
            if w is not None and shiboken6.isValid(w) and w.isEnabled():
                w.trigger()
            for d in showing:
                if shiboken6.isValid(d):
                    d.close()
            return
        if do == "shut":                                # a click outside a menu or popup, or Escape on a dialog
            self.menu = None
            if isinstance(w, QWidget) and shiboken6.isValid(w) and w is not self.root and w in self._dialogs():
                self._shut(w)
            return
        self.menu = None
        if not self._may(w):
            return
        if do == "click" and isinstance(w, QAbstractButton):
            menu = getattr(w, "menu", lambda: None)()
            if menu is not None:
                menu.aboutToShow.emit()
                self.menu = (menu, w)
            else:
                w.click()
        elif do == "press":
            self._press(w)
        elif do == "text" and isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)):
            text = str(e.get("v", ""))[:200_000]
            if w.isReadOnly() or isinstance(w, QLineEdit) and self._path_box(w):
                return
            if isinstance(w, QLineEdit):
                if text != w.text():
                    w.setText(text[:w.maxLength()])
                    w.textEdited.emit(w.text())
            elif text != w.toPlainText():
                w.setPlainText(text)
        elif do == "left" and isinstance(w, QLineEdit):
            w.editingFinished.emit()
        elif do == "paste" and isinstance(w, QLineEdit):    # a pasted list goes the desktop's way: many values at once
            clip = self.app.clipboard()
            clip.blockSignals(True)
            clip.setText(str(e.get("v", ""))[:200_000])
            clip.blockSignals(False)
            w.selectAll()
            w.paste()
        elif do == "key" and e.get("v") in KEYS:
            QTest.keyClick(w, KEYS[e["v"]], Qt.ControlModifier if e.get("ctrl") else Qt.NoModifier)
        elif do == "value" and isinstance(w, QDateEdit):
            w.setDate(QDate.fromString(str(e.get("v")), "yyyy-MM-dd"))
        elif do == "value" and isinstance(w, (QSpinBox, QDoubleSpinBox)):
            w.setValue(float(e["v"]) if isinstance(w, QDoubleSpinBox) else int(float(e["v"])))
            w.editingFinished.emit()
        elif do == "value" and isinstance(w, QComboBox):
            if e.get("text") is not None and w.isEditable():
                at = w.findText(str(e["text"]), Qt.MatchFixedString)
                if at >= 0:
                    w.setCurrentIndex(at)
                    w.activated.emit(at)
                else:
                    w.setEditText(str(e["text"])[:500])
                    w.lineEdit().textEdited.emit(w.currentText())
            elif 0 <= int(e.get("v", -1)) < w.count():
                w.setCurrentIndex(int(e["v"]))
                w.activated.emit(int(e["v"]))
                w.textActivated.emit(w.currentText())
        elif do == "link" and isinstance(w, QLabel):
            w.linkActivated.emit(str(e.get("v", "")))
        elif do == "value" and isinstance(w, QTabWidget):
            if 0 <= int(e.get("v", -1)) < w.count() and w.isTabEnabled(int(e["v"])) and w.isTabVisible(int(e["v"])):
                w.setCurrentIndex(int(e["v"]))
        elif do in ("value", "twice") and isinstance(w, QListWidget):
            item = w.item(int(e.get("v", -1)))
            if item is not None and item.text() == e.get("text"):
                w.setCurrentItem(item)
                (w.itemDoubleClicked if do == "twice" else w.itemClicked).emit(item)
        elif do in ("cell", "twice", "write", "tick", "all", "bulk") and isinstance(w, QTableWidget):
            self._table_act(w, do, e)

    def _table_act(self, w: QTableWidget, do: str, e: dict) -> None:
        head = w.horizontalHeader()
        if do == "all":
            return head.toggleAll.emit()
        if do == "bulk":
            return head.bulkMenuRequested.emit()
        r, c = int(e.get("r", -1)), int(e.get("c", 0))
        if do == "write":                               # typed into a cell: only where the desktop lets one type, and over what was read
            item = w.item(r, c)
            if item is None or item.text() != e.get("old") or not item.flags() & Qt.ItemIsEditable or w.editTriggers() == QTableWidget.NoEditTriggers:
                return self.events.put({"do": "say", "text": "That line changed just now. Please type it again."})
            w.setCurrentCell(r, c)
            return item.setText(str(e.get("v", ""))[:2000])
        words = [w.item(r, k).text() if w.item(r, k) else "" for k in range(w.columnCount())] if 0 <= r < w.rowCount() else None
        if words is None or words != [str(x) for x in e.get("words", [])]:
            return self.events.put({"do": "say", "text": "The list changed just now. Please pick that row again."})
        if do == "tick":
            return w.tickRequested.emit(r) if hasattr(w, "tickRequested") else w.item(r, c).setCheckState(
                Qt.Unchecked if w.item(r, c).checkState() == Qt.Checked else Qt.Checked)
        if e.get("add") and w.selectionMode() == QTableWidget.ExtendedSelection:
            how = QItemSelectionModel.SelectionFlag
            return w.selectionModel().setCurrentIndex(w.model().index(r, c), how.Toggle | how.Rows)
        if do == "twice":
            return w.cellDoubleClicked.emit(r, c)
        w.setCurrentCell(r, c)
        w.cellClicked.emit(r, c)

    @staticmethod
    def _press(w: QWidget) -> None:
        middle = QPointF(w.rect().center())
        for kind, held in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
            if shiboken6.isValid(w):
                QApplication.sendEvent(w, QMouseEvent(kind, middle, QPointF(w.mapToGlobal(w.rect().center())), Qt.LeftButton, held, Qt.NoModifier))

    @staticmethod
    def _shut(w: QWidget) -> None:
        if isinstance(w, QMessageBox):                  # Escape on a question is its No, Cancel or only button
            no = w.escapeButton() or w.button(QMessageBox.No) or w.button(QMessageBox.Cancel) or (w.buttons() or [None])[0]
            if no is not None:
                return no.click()
        w.reject() if isinstance(w, QDialog) else w.close()

    # ── what the page asks for ───────────────────────────────────────────
    def answer(self, seen: str, drawn: list) -> dict:
        """The tree when it is not the one the page has, the CSS it lacks, and anything to do in the browser."""
        tree = self.run(self.tree)
        body = json.dumps(tree, default=str, separators=(",", ":"))
        tag = hashlib.blake2b(body.encode(), digest_size=8).hexdigest()
        out = {"tag": tag, "events": []}
        while not self.events.empty():
            out["events"].append(self.events.get())
        if tag != seen:
            out["tree"] = tree
            out["css"] = {k: v for k, v in list(self.css.items()) if k not in set(drawn)}
        return out
