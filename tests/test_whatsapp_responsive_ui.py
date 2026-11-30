"""The Inbox (and the Contacts page that shares its profile panel) at every window size and display scale: nothing is wider than
the window, no button or tile is cut off, no sideways scrollbar appears, and the three panes fold the way they are meant to
(three columns, then a profile drawer, then one pane at a time with a back arrow).

Real widgets, built offscreen against the demo platform with a fake worker; no event loop, nothing touches the real ~/.prism.
Set PRISM_SHOT_DIR to also save a screenshot of each size.
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLabel, QPushButton, QScrollArea, QTableWidget, QWidget  # noqa: E402

_app = QApplication.instance() or QApplication([])

from addons.whatsapp import demo, demo_platform, notify, readstate, ui  # noqa: E402
from tests.test_whatsapp_inbox_ui import _worker  # noqa: E402

# (window width, height) as the page sees it. The 1920 / 1366 / 1280 / 1024 windows, then the same screens at 125% and 150%
# display scaling (Qt hands the page the smaller logical size), then the smallest the app lets a window shrink to.
SIZES = [(1920, 1080), (1366, 768), (1280, 720), (1024, 640),
         (1093, 614), (1024, 576), (853, 480), (910, 512), (683, 427), (560, 520), (420, 600)]


def _settle(root: QWidget) -> None:
    for _ in range(3):
        for w in [root] + root.findChildren(QWidget):
            if w.layout() is not None:
                w.layout().activate()
        QApplication.sendPostedEvents()                  # the queued "show this new child" calls and layout requests; no event loop


@pytest.fixture(autouse=True, scope="module")
def _app_style():
    """The real app's stylesheet, as main.py applies it: buttons, fields and fonts take the sizes they have in Prism, not Qt's bare ones."""
    import paths
    with open(paths.resource("style.qss"), encoding="utf-8") as f:
        qss = f.read()
    _app.setStyleSheet(qss.replace("%ASSETS%", paths.resource("assets").replace(os.sep, "/")))
    yield
    _app.setStyleSheet("")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-resp-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


@pytest.fixture
def make_inbox(monkeypatch):
    from addons.whatsapp import inbox as I
    monkeypatch.setattr(ui, "PlatformWorker", _worker([]))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    monkeypatch.setattr(I.QTimer, "singleShot", lambda *a, **k: None)
    monkeypatch.setattr(notify, "announce", lambda *a, **k: 0)
    made = []

    def make(w, h):
        box = QWidget()                           # the page is hosted, not a window: a window's own layout would stop it going narrow
        box.resize(w, h)
        page = I.InboxPage({}, box)
        made.append(box)
        page.setGeometry(0, 0, w, h)
        box.show()
        page.activate()
        _settle(page)
        return page
    yield make
    for box in made:
        box.findChild(I.InboxPage).deactivate()
        box.close()


def _scroll_ancestor(w: QWidget):
    p = w.parentWidget()
    while p is not None:
        if isinstance(p, QAbstractScrollArea):
            return p
        p = p.parentWidget()
    return None


def clipped(root: QWidget) -> list:
    """Every visible widget that sticks out of the box it sits in: sideways always, and downwards too unless a scroll area owns it."""
    bad = []
    for w in root.findChildren(QWidget):
        if not w.isVisibleTo(root) or w.objectName().startswith("qt_") or w.width() <= 1 or w.height() <= 1:
            continue
        parent = w.parentWidget()
        if parent is None or "Shadow" in type(w).__name__ or w is getattr(parent, "viewport", lambda: None)():
            continue                                  # a drop shadow is meant to spill past its card
        vertical_free = _scroll_ancestor(w) is not None
        g = w.geometry()
        side = g.left() < -1 or g.right() > parent.width()
        down = (g.top() < -1 or g.bottom() > parent.height()) and not vertical_free
        if side or down:
            bad.append("%s %s in %s %s" % (w.metaObject().className(), (w.text()[:30] if isinstance(w, (QPushButton, QLabel)) else w.objectName()), parent.metaObject().className(), (g.getRect(), (parent.width(), parent.height()))))
    return bad


def cut_off_buttons(root: QWidget) -> list:
    """A visible text button narrower than the width its own text needs."""
    return ["%r %d<%d" % (b.text(), b.width(), b.sizeHint().width()) for b in root.findChildren(QPushButton)
            if b.isVisibleTo(root) and b.text() and b.width() + 2 < b.sizeHint().width()]


def sideways_bars(root: QWidget) -> list:
    """Sideways bars that are showing. A data table with more columns than fit scrolls sideways by design; nothing else may."""
    return [a.metaObject().className() for a in root.findChildren(QAbstractScrollArea)
            if not isinstance(a, QTableWidget) and a.isVisibleTo(root) and a.horizontalScrollBar().isVisible() and a.horizontalScrollBar().maximum() > 0]


def _shot(page, name):
    out = os.environ.get("PRISM_SHOT_DIR")
    if out:
        os.makedirs(out, exist_ok=True)
        page.grab().save(os.path.join(out, name + ".png"))


def pick(page, name):
    row = next(i for i in range(page.list.count()) if page.list.item(i).data(0x0100)["contact_name"] == name)
    page.list.setCurrentRow(row)
    _settle(page)


def _check(page, label):
    need = page.split.minimumSizeHint()           # what the panes themselves ask for, not the page's promise
    assert need.width() + 2 * 16 <= page.width(), "%s: the panes need %d wide" % (label, need.width() + 32)
    assert need.height() + 2 * 16 <= page.height(), "%s: the panes need %d high" % (label, need.height() + 32)
    assert clipped(page) == [], label
    assert cut_off_buttons(page) == [], label
    assert sideways_bars(page) == [], label


@pytest.mark.parametrize("w,h", SIZES)
def test_the_inbox_fits_with_nothing_chosen(make_inbox, w, h):
    page = make_inbox(w, h)
    _check(page, "%dx%d empty" % (w, h))
    _shot(page, "inbox-%dx%d-list" % (w, h))


@pytest.mark.parametrize("w,h", SIZES)
@pytest.mark.parametrize("who", ["Asha Patel", "Kunal Desai", "Ravi Shah"])
def test_the_inbox_fits_with_a_chat_open(make_inbox, w, h, who):
    page = make_inbox(w, h)
    pick(page, who)
    _check(page, "%dx%d %s" % (w, h, who))
    _shot(page, "inbox-%dx%d-%s" % (w, h, who.split()[0].lower()))


@pytest.mark.parametrize("w,h", SIZES)
def test_the_profile_is_reachable_and_fits_at_every_size(make_inbox, w, h):
    page = make_inbox(w, h)
    pick(page, "Asha Patel")
    if page._rail.isHidden():
        page._toggle_rail()                       # the profile button in the thread's header
        _settle(page)
    assert not page._rail.isHidden()
    assert page._rail.width() <= page.width()
    assert page._rail.geometry().right() <= page.width() and page._rail.geometry().left() >= 0
    _check(page, "%dx%d with the profile" % (w, h))
    _shot(page, "inbox-%dx%d-profile" % (w, h))
    # every action of the profile is on screen, or one scroll away vertically: never off to the side
    scroll = page.profile.findChild(QScrollArea)
    host = scroll.widget()
    assert host.width() <= scroll.viewport().width()
    for text in ("Edit", "Send a template", "New order", "Send a form…"):
        btn = next(b for b in page.profile.findChildren(QPushButton) if b.text() == text)
        left = btn.mapTo(host, btn.rect().topLeft()).x()
        assert left >= 0 and left + btn.width() <= host.width(), "%s sticks out of the profile at %dx%d" % (text, w, h)


def test_panes_fold_in_three_steps(make_inbox):
    wide = make_inbox(1400, 800)
    assert wide._mode == "wide" and not wide._rail.isHidden() and wide._rail.parentWidget() is wide.split
    medium = make_inbox(900, 700)
    assert medium._mode == "medium" and medium._rail.isHidden() and not medium._list_card.isHidden()
    medium._toggle_rail()
    assert not medium._rail.isHidden() and medium._rail.parentWidget() is medium
    medium._toggle_rail()
    assert medium._rail.isHidden()
    single = make_inbox(520, 700)
    assert single._mode == "single" and single.split.widget(1).isHidden() and not single._list_card.isHidden()
    pick(single, "Asha Patel")
    assert single._list_card.isHidden() and not single.split.widget(1).isHidden() and not single.back_btn.isHidden()
    single.back_btn.click()
    assert not single._list_card.isHidden() and single.split.widget(1).isHidden()


def test_growing_the_window_brings_the_profile_back_into_the_row(make_inbox):
    page = make_inbox(900, 700)
    page._toggle_rail()
    page.resize(1500, 800)
    _settle(page)
    assert page._mode == "wide" and page._rail.parentWidget() is page.split and not page._rail.isHidden()
    assert page._rail.geometry().right() <= page.width()


def test_a_long_name_and_email_shorten_with_a_tooltip(make_inbox):
    page = make_inbox(1400, 800)
    pick(page, "Asha Patel")
    page.profile._c = dict(page.profile._c, email="a" * 70 + "@a-very-long-company-name-indeed.example.com", name="N" * 60)
    page.profile._render()
    _settle(page)
    longest = [lab for lab in page.profile.findChildren(ui.ElidedLabel) if lab.text().startswith("aaaa")][0]
    assert longest.width() < longest.fontMetrics().horizontalAdvance(longest.text())
    assert longest.toolTip() == longest.text()
    assert clipped(page) == [] and sideways_bars(page) == []


def test_the_conversation_buttons_wrap_instead_of_clipping(make_inbox):
    page = make_inbox(520, 700)
    pick(page, "Asha Patel")
    bar = page.bar
    assert bar.isVisibleTo(page)
    for b in bar.findChildren(QPushButton):
        assert b.geometry().right() <= bar.width() and b.geometry().bottom() <= bar.height()


def test_the_page_never_asks_for_more_than_a_small_window_has(make_inbox):
    page = make_inbox(420, 600)
    need = page.minimumSizeHint()
    assert need.width() <= 420 and need.height() <= 600
    assert page.width() == 420


@pytest.mark.parametrize("w,h", [(1920, 1080), (1366, 768), (1024, 640), (910, 512), (683, 427), (560, 520)])
def test_contacts_page_fits_and_its_details_open_over_the_table(monkeypatch, w, h):
    from addons.whatsapp import contacts as CT
    monkeypatch.setattr(ui, "PlatformWorker", _worker([]))
    monkeypatch.setattr(CT.QTimer, "singleShot", lambda *a, **k: None)
    box = QWidget()
    box.resize(w, h)
    page = CT.ContactsPage({}, box)
    page.setGeometry(0, 0, w, h)
    box.show()
    page.activate()
    _settle(page)
    try:
        page.table.setCurrentCell(0, 1)
        _settle(page)
        need = page._split.minimumSizeHint()
        assert need.width() + 32 <= w, "contacts need %d wide" % (need.width() + 32)
        assert not page._right.isHidden()                      # docked at the side, or the open drawer
        assert clipped(page) == [] and cut_off_buttons(page) == [] and sideways_bars(page) == []
        _shot(page, "contacts-%dx%d" % (w, h))
    finally:
        box.close()


def test_the_workbench_tab_strip_scrolls_instead_of_setting_the_window_width():
    from addons.whatsapp import workbench as W
    wb = W.WhatsAppWorkbench({})
    assert wb.minimumSizeHint().width() <= 420, "ten tabs must not set a width"
    wb.resize(420, 600)
    wb.show()
    _settle(wb)
    assert wb._tab_left.isVisibleTo(wb) and wb._tab_right.isVisibleTo(wb)       # the arrows appear when the tabs do not fit
    fits = wb._tab_scroll.widget().minimumSizeHint().width() + wb.conn.sizeHint().width() + 200   # fonts differ by system
    wb.resize(max(1400, fits), 800)
    _settle(wb)
    assert not wb._tab_left.isVisibleTo(wb)
    long = "Can't reach WhatsApp data " * 3                                 # a status as wide as a large system font makes it
    wb.conn.setText(long)
    assert wb.minimumSizeHint().width() <= 420, "the connection status must not set a width either"
    wb.resize(420, 600)
    _settle(wb)
    assert wb.conn.width() < wb.conn.sizeHint().width() and wb.conn.toolTip() == long and wb.conn.text() == long
    assert wb.conn.geometry().right() < wb.conn.parentWidget().width()
    wb.close()
