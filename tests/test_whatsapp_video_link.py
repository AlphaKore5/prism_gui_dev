"""The Video link button (docs/WHATSAPP_COMPETITOR_GAP.md): a link in the reply box, never sent by itself.

No processEvents()/exec()/QEventLoop, no browser opened, nothing touches the real ~/.prism.
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import calls_ui, demo, demo_platform, notify, readstate, ui, video_link  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-video-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


@pytest.fixture
def opened(monkeypatch):
    seen = []
    monkeypatch.setattr(calls_ui, "open_browser", lambda url: seen.append(url))
    return seen


@pytest.fixture
def inbox(monkeypatch):
    from addons.whatsapp import inbox as I
    monkeypatch.setattr(ui, "PlatformWorker", worker([]))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    monkeypatch.setattr(I.QTimer, "singleShot", lambda *a, **k: None)
    monkeypatch.setattr(notify, "announce", lambda *a, **k: 0)
    page = I.InboxPage({})
    page.resize(1500, 800)
    page.activate()
    yield page
    page.deactivate()


def _open(page, name):
    row = next(i for i in range(page.list.count()) if page.list.item(i).data(0x0100)["contact_name"] == name)
    page.list.setCurrentRow(row)
    return page._current


def test_clean_link_takes_real_web_addresses_only():
    assert video_link.clean_link("  https://meet.google.com/abc-defg-hij ") == "https://meet.google.com/abc-defg-hij"
    assert video_link.clean_link("zoom.us/j/123") == "https://zoom.us/j/123"
    for bad in ("", "hello there", "javascript:alert(1)", "ftp://x.com/a", "https://", "not a link at all.com"):
        assert video_link.clean_link(bad) == ""


def test_a_new_room_is_a_jitsi_address_nobody_could_guess():
    a, b = video_link.new_room_url(), video_link.new_room_url()
    assert a.startswith("https://meet.jit.si/PrismCall") and len(a) == len("https://meet.jit.si/PrismCall") + 12 and a != b


def test_the_message_greets_by_first_name_and_carries_the_link():
    text = video_link.message_for("Asha Patel", "https://meet.jit.si/x")
    assert text.startswith("Hi Asha, ") and text.endswith("https://meet.jit.si/x")
    assert video_link.message_for("", "https://u.co/a").startswith("here is the link") or "https://u.co/a" in video_link.message_for("", "https://u.co/a")


def test_the_dialog_only_lets_a_real_link_through(opened):
    dlg = video_link.VideoLinkDialog("Asha Patel")
    assert not dlg.use_btn.isEnabled() and not dlg.open_btn.isEnabled()
    dlg.link.setText("nonsense words")
    assert not dlg.use_btn.isEnabled()
    dlg.link.setText("https://us02web.zoom.us/j/1234")
    assert dlg.use_btn.isEnabled() and dlg.open_btn.isEnabled()
    dlg._use()
    assert dlg.result == "https://us02web.zoom.us/j/1234"


def test_new_free_room_fills_the_box_and_new_meet_opens_the_browser_on_meets_page(opened):
    dlg = video_link.VideoLinkDialog("Asha")
    dlg._new_room()
    assert dlg.url().startswith("https://meet.jit.si/PrismCall") and dlg.use_btn.isEnabled()
    dlg._new_meet()
    assert opened == [video_link.GOOGLE_MEET_NEW]
    dlg._open_mine()
    assert opened[-1] == dlg.url()


def test_the_inbox_button_puts_the_words_in_the_reply_box_and_sends_nothing(inbox, opened, monkeypatch):
    row = _open(inbox, "Asha Patel")
    assert not inbox.video_btn.isHidden() and inbox.video_btn.isEnabled()

    class Picked(video_link.VideoLinkDialog):
        def exec(self):
            self.link.setText("https://meet.google.com/aaa-bbbb-ccc")
            self._use()
            return 1
    monkeypatch.setattr(video_link, "VideoLinkDialog", Picked)
    inbox._video_link()
    text = inbox.composer.edit.toPlainText()
    assert "https://meet.google.com/aaa-bbbb-ccc" in text and text.startswith("Hi Asha, ")
    assert row["id"] == inbox._current["id"]


def test_cancelling_leaves_the_reply_box_alone(inbox, monkeypatch):
    _open(inbox, "Asha Patel")
    monkeypatch.setattr(video_link.VideoLinkDialog, "exec", lambda self: 0)
    inbox._video_link()
    assert inbox.composer.edit.toPlainText() == ""


def test_the_button_is_off_when_a_reply_cannot_be_typed(inbox):
    _open(inbox, "Asha Patel")
    inbox.composer.set_active(False, "closed")
    inbox._sync_video_btn()
    assert not inbox.video_btn.isEnabled()
    inbox.composer.set_active(True)
    inbox._sync_video_btn()
    assert inbox.video_btn.isEnabled()
