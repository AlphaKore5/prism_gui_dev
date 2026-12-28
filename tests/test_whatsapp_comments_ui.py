"""Settings → Comment to DM (docs/WHATSAPP_COMPETITOR_GAP.md, the Instagram and Facebook list). Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import demo, demo_platform, readstate, settings_comments, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-comments-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


@pytest.fixture
def calls():
    return []


@pytest.fixture
def served(calls, monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    return calls


def _connect():
    started = demo_platform.handle("social/connect_start", {})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_choose", {"state": started["state"], "page_id": "104455667788"})


def _text(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel))


def _dialog(rule=None):
    demo_platform.handle("social/status", {})
    accounts = demo_platform.handle("social/status", {})["accounts"]
    return settings_comments.RuleDialog(rule or {}, accounts)


def test_with_nothing_connected_it_says_to_connect_first(served):
    page = settings_comments.CommentsSection()
    page.activate()
    assert "Connect Instagram or Facebook first" in page.hint.text() and not page.new_btn.isEnabled()


def test_the_log_shows_what_happened_to_recent_comments(served):
    _connect()
    page = settings_comments.CommentsSection()
    page.activate()
    text = _text(page)
    assert "ravi.s" in text and "Private message sent" in text and "Skipped" in text and "Answered in public" in text
    assert page.new_btn.isEnabled() and page.hint.isHidden() and page.log_empty.isHidden()


def test_a_rule_is_made_from_the_dialog_listed_switched_off_and_deleted(served, calls):
    _connect()
    page = settings_comments.CommentsSection()
    page.activate()
    dlg = _dialog()
    dlg.name.setText("Price enquiries")
    dlg.keywords.setText("Price, rate ")
    dlg.dm.setPlainText("Hi {{first_name}}, the price is Rs 450.")
    dlg.public.setPlainText("Sent you a DM!\n\nCheck your inbox")
    dlg.limit.setValue(40)
    assert dlg.value()["keywords"] == ["Price", "rate"] and dlg.value()["reply_texts"] == ["Sent you a DM!", "Check your inbox"] and dlg.value()["max_per_hour"] == 40
    dlg.save()
    assert dlg.saved["name"] == "Price enquiries" and dlg.saved["keywords"] == ["price", "rate"]
    page.activate()
    assert "Price enquiries" in _text(page) and "Instagram · comments with price, rate → a private message + a public answer" in _text(page)
    page.toggle(page._rules[0], False)
    assert [d for r, d in calls if r == "social/comments/set_enabled"][-1] == {"rule_id": page._rules[0]["id"], "enabled": False}
    page.activate()
    assert page._rules[0]["enabled"] is False
    page.delete(page._rules[0])
    assert page._rules == [] and not page.empty.isHidden()


def test_a_rule_that_cannot_work_is_refused_in_words_by_the_server(served):
    _connect()
    dlg = _dialog()
    dlg.name.setText("Empty")
    dlg.save()
    assert "private message, a public answer" in dlg.note.text() or "words a comment must contain" in dlg.note.text()
    assert dlg.saved is None


def test_the_try_box_says_whether_a_comment_would_be_answered(served):
    _connect()
    dlg = _dialog()
    dlg.name.setText("x")
    dlg.keywords.setText("price")
    dlg.dm.setPlainText("hello")
    dlg.try_edit.setText("What is the PRICE?")
    assert "would be answered" in dlg.try_note.text()
    dlg.try_edit.setText("beautiful photo")
    assert "left alone" in dlg.try_note.text()


def test_the_account_choice_follows_the_channel_and_a_rule_is_edited_in_place(served):
    _connect()
    dlg = _dialog()
    names = [dlg.account.itemText(i) for i in range(dlg.account.count())]
    assert names == ["Every connected account", "@asha_sweets"]
    dlg.channel.setCurrentIndex(dlg.channel.findData("messenger"))
    assert [dlg.account.itemText(i) for i in range(dlg.account.count())][0] == "Every connected account" and dlg.account.count() == 2 and "Asha Sweets" in dlg.account.itemText(1)
    dlg.mode.setCurrentIndex(dlg.mode.findData("any"))
    assert dlg.keywords_box.isHidden()


def test_the_settings_page_lists_the_new_section(served):
    from addons.whatsapp import settings as S
    page = S.SettingsPage({})
    assert "Comment to DM" in [b.text() for b in page._buttons.values()]
    page.show_section("comments")
    assert "comments" in page._sections


def test_the_rule_form_never_scrolls_sideways(served):
    _connect()
    dlg = _dialog()
    dlg.show()
    bar = dlg.scroll.horizontalScrollBar()
    bar.setValue(50)
    assert bar.value() == 0 and dlg.scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert dlg.scroll.widget().minimumSizeHint().width() <= dlg.scroll.viewport().width() + 2
