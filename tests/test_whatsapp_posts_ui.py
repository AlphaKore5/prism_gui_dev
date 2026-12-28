"""Scheduled Instagram posts (Ads tab, Posts). Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import ads_page as AP, demo, demo_platform, posts_ui, readstate, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-posts-")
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
    return calls


def _accounts():
    started = demo_platform.handle("social/connect_start", {})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_choose", {"state": started["state"], "page_id": "104455667788"})
    return demo_platform.handle("social/status", {})["accounts"]


def _text(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel))


def test_the_ads_tab_has_a_posts_section_that_lists_scheduled_and_published_posts(served):
    page = AP.AdsPage({})
    page.activate()
    assert "posts" in page.chips._buttons
    page.show_section("posts")
    text = _text(page.posts)
    assert "Diwali gift boxes" in text and "Published" in text and "Scheduled" in text and "@asha_sweets" in text
    assert [b.text() for b in page.posts.findChildren(QPushButton)].count("Cancel") == 1                 # only the scheduled one can be cancelled


def test_cancelling_a_scheduled_post_asks_the_service_and_reloads(served):
    page = AP.AdsPage({})
    page.activate()
    page.show_section("posts")
    served.clear()
    page.posts.cancel(next(p for p in page.posts.posts if p["state"] == "scheduled"))
    assert next(d for r, d in served if r == "posts/cancel")["post_id"] == "sp2"
    assert "Cancelled" in _text(page.posts) and [b.text() for b in page.posts.findChildren(QPushButton)].count("Cancel") == 0


def test_the_dialog_follows_the_kind_and_sends_the_choices_in_utc(served):
    accounts = _accounts()
    dlg = posts_ui.SchedulePostDialog(accounts)
    assert dlg.account.count() == 1 and dlg.account.itemText(0) == "@asha_sweets" and dlg.go.isEnabled()
    assert not dlg.picture_box.isHidden() and dlg.video_box.isHidden() and not dlg.caption_box.isHidden()
    dlg.kind.setCurrentIndex(dlg.kind.findData("reel"))
    assert dlg.picture_box.isHidden() and not dlg.video_box.isHidden()
    dlg.kind.setCurrentIndex(dlg.kind.findData("story"))
    assert dlg.caption_box.isHidden()
    dlg.kind.setCurrentIndex(dlg.kind.findData("image"))
    dlg.picture.asset_id = lambda: "asset-1"
    dlg.caption.setPlainText("  Hello  ")
    data = dlg.payload()
    assert data["account_id"] == next(a["id"] for a in accounts if a["kind"] == "instagram") and data["kind"] == "image" and data["asset_id"] == "asset-1" and data["caption"] == "Hello" and data["at"].endswith("Z") and "T" in data["at"]


def test_scheduling_needs_a_file_and_an_instagram_account_and_then_reports_back(served):
    dlg = posts_ui.SchedulePostDialog(_accounts())
    dlg.schedule()
    assert "Choose a picture or video" in dlg.note.text() and dlg.saved is None
    dlg.picture.asset_id = lambda: "asset-1"
    served.clear()
    dlg.schedule()
    assert next(d for r, d in served if r == "posts/schedule")["kind"] == "image" and dlg.saved["state"] == "scheduled"
    none = posts_ui.SchedulePostDialog([{"kind": "messenger", "id": "m1", "name": "Page"}])
    assert not none.go.isEnabled() and "Connect an Instagram account first" in none.note.text()
