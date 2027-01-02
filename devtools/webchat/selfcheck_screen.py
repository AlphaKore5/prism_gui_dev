"""The real desktop window, driven as the browser drives it: click, type, upload, download.

    python devtools/webchat/selfcheck_screen.py

The licence is pretend and nothing goes online. It runs in a temporary folder.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-screen-check-")
import server  # noqa: E402

home = server.start_home()
app, chat = server.make_chat(home)

import core_bridge as CB  # noqa: E402
import licensing  # noqa: E402
import screen as sm  # noqa: E402
from licensing.status import LicenseState  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QFileDialog, QLineEdit, QPushButton  # noqa: E402

state = LicenseState(status="valid", plan="test", customer="Aarav Precision",
                     features=frozenset({"inbox", "email", "leads", "marketing"}), license_id="lic",
                     license_ends=int(time.time()) + 10**7, token_expires=int(time.time()) + 10**7)
licensing.state = licensing.reload = lambda: state
licensing.has = state.has
licensing.authorize = lambda feature="core", action="run": licensing.Authorization(allowed=True)

screen = sm.Screen(app, CB.config.load, chat.uploads, home)
sm.style(app, CB.config.load())
failures: list = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def centre(widget):
    """Where the browser would click: counted from the picture's corner."""
    p = (widget.mapTo(widget.window(), widget.rect().center()) + widget.window().geometry().topLeft()
         - screen.host.geometry().topLeft())
    return {"x": p.x(), "y": p.y()}


def click(widget):
    for kind in ("down", "up"):
        screen.post(lambda kind=kind, at=centre(widget): screen.act({"t": kind, **at}))


steps = []


def step(fn):
    steps.append(fn)
    return fn


@step
def open_inquiry():
    screen.open("inquiries", 1400, 900)
    QTimer.singleShot(200, lambda: check(screen.picture()[:2] == b"\xff\xd8", "the window is drawn"))


@step
def press_setup():
    buttons = [b for b in screen.host.findChildren(QPushButton) if b.isVisible() and "Set up" in b.text()]
    check(bool(buttons), "the Email Inquiry screen shows its setup button")
    click(buttons[0])


@step
def type_address():
    dialogs = [w for w in screen.windows() if w is not screen.host]
    check(bool(dialogs), "a click opens the desktop's setup window")
    if not dialogs:
        return
    boxes = [e for e in dialogs[-1].findChildren(QLineEdit) if e.isVisible() and "@" in e.placeholderText()]
    check(bool(boxes), "the setup window has the email box")
    click(boxes[0])
    screen.post(lambda: screen.act({"t": "text", "text": "sales@aarav.example"}))
    QTimer.singleShot(300, lambda: typed(dialogs[-1], boxes[0]))


def typed(dialog, box):
    check(box.text() == "sales@aarav.example", "typing lands in the box clicked")
    picture = screen.frame("")[1]
    check(picture[:2] == b"\xff\xd8" and len(picture) > 5000, "the picture is a real JPEG")
    dialog.reject()


@step
def pick_and_save():
    got = {}

    def ask():
        got["path"] = QFileDialog.getOpenFileName(None, "Price list", "", "Price lists (*.csv *.xlsx)")[0]

    screen.post(ask)


@step
def answer_pick():
    events = []
    while not screen.events.empty():
        events.append(screen.events.get())
    pick = next((e for e in events if e["do"] == "pick"), None)
    check(bool(pick) and pick["accept"] == ".csv,.xlsx", "a file picker asks the browser, for the right file types")
    path = os.path.join(chat.uploads, "rates.csv")
    with open(path, "w") as f:
        f.write("Code,Description,Unit,Rate\n")
    if pick:
        screen.uploaded(pick["id"], [path])
    saved, _ = QFileDialog.getSaveFileName(None, "Save", "register.xlsx", "Excel (*.xlsx)")
    check(saved.startswith(home), "a save lands in the customer's own folder")
    with open(saved, "w") as f:
        f.write("x")


@step
def downloaded():
    pass                                    # the save is offered once its size stops changing (about 2 s)


@step
def wait_download():
    events = []
    while not screen.events.empty():
        events.append(screen.events.get())
    check(any(e["do"] == "download" and e["path"].endswith("register.xlsx") for e in events),
          "a saved file is offered to the browser as a download")
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl("https://business.facebook.com/"))
    check(screen.events.get_nowait() == {"do": "open", "url": "https://business.facebook.com/"},
          "a web link opens in the customer's own browser")


def run(i=0):
    if i == len(steps):
        print("ALL CHECKS PASSED" if not failures else f"{len(failures)} FAILED")
        app.exit(1 if failures else 0)
        return
    try:
        steps[i]()
    except Exception as e:                  # noqa: BLE001
        check(False, f"{steps[i].__name__}: {type(e).__name__}: {e}")
    QTimer.singleShot(3000 if steps[i].__name__ == "downloaded" else 700, lambda: run(i + 1))


QTimer.singleShot(300, run)
sys.exit(server.run_app(app))
