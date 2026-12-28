"""Instagram and Messenger (docs/WHATSAPP_COMPETITOR_GAP.md G1, G8): Settings → Instagram and Messenger, and their chats in the Inbox.

Driven against the demo platform with a fake worker. No processEvents()/exec()/QEventLoop, and nothing touches the real ~/.prism.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import chat, demo, demo_platform, demo_social, notify, readstate, social_connect, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-social-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    monkeypatch.setattr(social_connect, "open_browser", lambda url: opened.append(url))
    opened.clear()
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


opened: list = []


@pytest.fixture
def calls():
    return []


@pytest.fixture
def served(calls, monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    return calls


def _connect(page_id="104455667788", messenger=True, instagram=True):
    """Go through the demo sign-in the way the dialog does, so the demo workspace has accounts."""
    p = demo_platform._state()
    started = demo_platform.handle("social/connect_start", {})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_choose", {"state": started["state"], "page_id": page_id, "messenger": messenger, "instagram": instagram})
    return p


def _routes(calls):
    return [r for r, _ in calls]


# ── Settings ─────────────────────────────────────────────────────────────────

def test_the_section_says_nothing_is_connected_and_offers_to_connect(served, calls):
    from addons.whatsapp.settings_channels import ChannelsSection
    page = ChannelsSection()
    page.activate()
    assert "social/status" in _routes(calls)
    assert not page.empty.isHidden() and page.connect_btn.isEnabled()


def test_the_sign_in_window_opens_facebook_waits_then_offers_the_pages_and_connects_the_choice(served, calls):
    dlg = social_connect.SocialConnectDialog()
    assert opened and opened[0].startswith("https://www.facebook.com/") and dlg.state
    got = []
    dlg.connected.connect(got.append)
    dlg.poll()                                              # first look: still waiting
    assert dlg.go.isHidden()
    dlg.poll()                                              # second look: Facebook said yes
    assert not dlg.go.isHidden() and dlg.pages.count() == 2
    assert dlg.instagram.isEnabled() and "@asha_sweets" in dlg.instagram.text()
    dlg.pages.setCurrentIndex(1)                            # the Page with no Instagram account linked
    assert not dlg.instagram.isEnabled() and not dlg.instagram.isChecked() and "No Instagram" in dlg.instagram.text()
    dlg.pages.setCurrentIndex(0)
    dlg._choose()
    sent = next(d for r, d in calls if r == "social/connect_choose")
    assert sent["page_id"] == "104455667788" and sent["messenger"] is True and sent["instagram"] is True
    assert got and sorted(a["kind"] for a in got[0]) == ["instagram", "messenger"]


def test_choosing_nothing_is_refused_in_the_window_before_asking_the_server(served, calls):
    dlg = social_connect.SocialConnectDialog()
    dlg.poll()
    dlg.poll()
    dlg.messenger.setChecked(False)
    dlg.pages.setCurrentIndex(1)
    dlg._choose()
    assert "Tick Messenger or Instagram" in dlg.error.text() and "social/connect_choose" not in _routes(calls)


def test_a_connected_account_is_listed_and_can_be_disconnected(served, calls):
    _connect()
    from addons.whatsapp.settings_channels import ChannelsSection, account_line
    page = ChannelsSection()
    page.activate()
    assert page.empty.isHidden() and len(page._accounts) == 2
    assert {account_line(a) for a in page._accounts} == {"Messenger  ·  Asha Sweets", "Instagram  ·  @asha_sweets"}
    page.disconnect(next(a for a in page._accounts if a["kind"] == "instagram"))
    assert [a["kind"] for a in page._accounts] == ["messenger"]
    assert any(r == "social/disconnect" for r in _routes(calls))


def test_the_settings_page_lists_the_new_section_and_builds_it_only_when_opened(served):
    from addons.whatsapp import settings as S
    page = S.SettingsPage({})
    assert "Instagram and Messenger" in [b.text() for b in page._buttons.values()]
    assert "channels" not in page._sections
    page.show_section("channels")
    assert "channels" in page._sections


# ── the Inbox ────────────────────────────────────────────────────────────────

@pytest.fixture
def inbox(served, monkeypatch):
    from addons.whatsapp import inbox as I
    monkeypatch.setattr(I.QTimer, "singleShot", lambda *a, **k: None)
    monkeypatch.setattr(notify, "announce", lambda *a, **k: 0)

    def make():
        page = I.InboxPage({})
        page.resize(1500, 800)
        page.activate()
        return page
    return make


def _open(page, name):
    row = next(i for i in range(page.list.count()) if page.list.item(i).data(0x0100)["contact_name"] == name)
    page.list.setCurrentRow(row)
    return page._current


def test_with_nothing_connected_the_inbox_is_as_it_was(inbox):
    page = inbox()
    assert page.channel_chips.isHidden() and all(r["channel"] == "whatsapp" for r in page._rows)
    page.deactivate()


def test_once_connected_the_inbox_shows_the_chips_and_both_chats_marked_with_their_channel(inbox, calls):
    _connect()
    page = inbox()
    assert not page.channel_chips.isHidden()
    channels = {r["contact_name"]: r["channel"] for r in page._rows}
    assert channels["Hetal Mehta"] == "messenger" and channels["Dhruv Vyas"] == "instagram" and channels["Asha Patel"] == "whatsapp"
    assert {r["channel"] for r in page._rows} >= {"whatsapp", "instagram"}
    assert chat.channel_tag({"channel": "instagram"})[0] == "Instagram" and chat.channel_tag({"channel": "messenger"})[0] == "Messenger"
    assert chat.channel_tag({"channel": "whatsapp"}) is None and chat.channel_tag({}) is None
    page.deactivate()


def test_the_chips_narrow_the_list_to_one_channel(inbox, calls):
    _connect()
    page = inbox()
    page.channel_chips.changed.emit("instagram")                    # what a click on the chip does
    assert [r["channel"] for r in page._rows] == ["instagram"]
    assert [d for r, d in calls if r == "inbox/threads"][-1].get("channel") == "instagram"
    page.channel_chips.changed.emit("all")
    assert {r["channel"] for r in page._rows} >= {"whatsapp", "instagram", "messenger"}
    assert "channel" not in [d for r, d in calls if r == "inbox/threads"][-1]
    page.deactivate()


def test_an_instagram_chat_shows_its_handle_hides_the_file_button_and_a_reply_is_sent_as_text(inbox, calls):
    _connect()
    page = inbox()
    row = _open(page, "Dhruv Vyas")
    assert row["channel"] == "instagram" and "@dhruv.v" in page.head_sub.text() and page.head_sub.text().startswith("Instagram")
    assert page.composer.attach_btn.isHidden() and page.template_btn.isHidden()
    assert page.composer.edit.isEnabled() and page.banner.isHidden()
    page._send("It is Rs 450.")
    sent = next(d for r, d in calls if r == "messages/send_text")
    assert sent["conversation_id"] == row["id"] and sent["text"] == "It is Rs 450."
    page.deactivate()


def test_a_whatsapp_chat_still_has_its_file_button(inbox):
    _connect()
    page = inbox()
    _open(page, "Asha Patel")
    assert not page.composer.attach_btn.isHidden()
    page.deactivate()


def _age(hours: float):
    old = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for m in demo._s()["threads"]["cs2"]:
        m["created_at"] = old


def test_after_24_hours_a_person_may_still_reply_for_7_days_and_is_told_so(inbox, calls):
    _connect()
    page = inbox()
    _age(30)
    page.view_chips.changed.emit("history")                      # a quiet chat with a closed 24-hour window lives under History
    row = _open(page, "Dhruv Vyas")
    assert page.composer.edit.isEnabled() and "reply by hand" in page.banner.text() and "Automatic replies stay off" in page.banner.text()
    assert "A person can reply" in page.head_window.text() and page.template_btn.isHidden()
    page._send("A day and a half later")
    assert [d for r, d in calls if r == "messages/send_text"][-1]["conversation_id"] == row["id"]
    page.deactivate()


def test_after_7_days_a_social_chat_is_closed_in_words_and_offers_no_template(inbox):
    _connect()
    page = inbox()
    _age(24 * 8)
    page.view_chips.changed.emit("history")
    _open(page, "Dhruv Vyas")
    assert not page.composer.edit.isEnabled() and "more than 7 days" in page.banner.text() and "Instagram" in page.banner.text()
    assert page.template_btn.isHidden()
    page.deactivate()


def test_without_the_human_agent_feature_it_is_24_hours_like_whatsapp(inbox, calls, monkeypatch):
    _connect()
    monkeypatch.setattr(demo_social, "handle", lambda route, d, p, s, _real=demo_social.handle: (dict(_real(route, d, p, s), human_agent=False) if route == "social/status" else _real(route, d, p, s)))
    page = inbox()
    assert page._human_agent is False
    _age(30)
    page.view_chips.changed.emit("history")
    _open(page, "Dhruv Vyas")
    assert not page.composer.edit.isEnabled() and "more than 24 hours" in page.banner.text()
    page.deactivate()


def test_disconnecting_takes_the_chips_and_the_chats_away_again(inbox):
    p = _connect()
    page = inbox()
    assert not page.channel_chips.isHidden()
    for a in list(p["social"]["accounts"]):
        demo_platform.handle("social/disconnect", {"account_id": a["id"]})
    page.deactivate()
    page = inbox()
    assert page.channel_chips.isHidden() and all(r["channel"] == "whatsapp" for r in page._rows)
    page.deactivate()


def test_the_demo_has_a_three_day_old_chat_a_person_can_still_answer(inbox):
    _connect()
    page = inbox()
    assert "Jiya Parekh" not in [r["contact_name"] for r in page._rows]                  # not under Live
    page.view_chips.changed.emit("history")
    row = _open(page, "Jiya Parekh")
    assert row["channel"] == "instagram" and page.composer.edit.isEnabled() and "A person can reply" in page.head_window.text()
    page.deactivate()


def test_a_fresh_social_chat_shows_the_whole_7_days_in_the_header_and_explains_the_24_hours(inbox):
    _connect()
    page = inbox()
    _open(page, "Dhruv Vyas")
    assert "Reply window" in page.head_window.text() and ("6d" in page.head_window.text())
    assert "Automatic replies stop in" in page.head_window.toolTip()
    _open(page, "Asha Patel")                                                  # WhatsApp: 24 hours, nothing more
    assert "d " not in page.head_window.text() and page.head_window.toolTip() == ""
    page.deactivate()
