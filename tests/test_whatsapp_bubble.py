"""The chat bubble for a website: one button that opens WhatsApp, Messenger or Instagram. Pure functions, and the Links and QR screen with the demo platform."""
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

from addons.whatsapp import demo, demo_platform, readstate, settings_acquire as SA, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402

WA = "https://wa.me/919876543210?text=Hi"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-bubble-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


def test_the_addresses_come_from_the_connected_accounts_and_only_when_they_look_right():
    got = SA.social_links([{"kind": "messenger", "external_id": "104455667788"}, {"kind": "instagram", "username": "asha_sweets"}])
    assert got == {"messenger": "https://m.me/104455667788", "instagram": "https://ig.me/m/asha_sweets"}
    assert SA.social_links([{"kind": "instagram", "username": "bad name!"}, {"kind": "messenger", "external_id": "abc"}, {}]) == {} and SA.social_links(None) == {}


def test_one_choice_is_the_plain_button_and_several_open_a_menu_without_any_outside_file():
    assert SA.bubble_snippet([("WhatsApp", WA)]) == SA.widget_snippet(WA)
    html = SA.bubble_snippet([("WhatsApp", WA), ("Messenger", "https://m.me/104455667788"), ("Instagram", "https://ig.me/m/asha_sweets")], label="Chat <with> us", colour="#112233", side="left")
    for part in (WA, "https://m.me/104455667788", "https://ig.me/m/asha_sweets", ">WhatsApp<", ">Messenger<", ">Instagram<", "left:20px", "background:#112233", "Chat &lt;with&gt; us", "onclick="):
        assert part in html
    assert "<script" not in html and "src=" not in html and "<with>" not in html
    assert "background:#25D366" in SA.bubble_snippet([("A", WA), ("B", "https://m.me/1")], colour="red; background:url(x)")


def test_an_address_that_is_not_https_is_left_out():
    html = SA.bubble_snippet([("WhatsApp", WA), ("Bad", "javascript:alert(1)"), ("Worse", "http://x.example")])
    assert "javascript" not in html and "http://x.example" not in html and html == SA.widget_snippet(WA)


def test_the_screen_builds_the_menu_from_the_ticked_apps(monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker([]))
    started = demo_platform.handle("social/connect_start", {})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_choose", {"state": started["state"], "page_id": "104455667788"})
    page = SA.AcquireSection()
    page.activate()
    wa = page._link
    assert wa.startswith("https://wa.me/")
    assert page.pick_msgr.isEnabled() and page.pick_ig.isEnabled()
    assert "m.me" not in page.code.toPlainText() and wa in page.code.toPlainText()
    page.pick_msgr.setChecked(True)
    page.pick_ig.setChecked(True)
    code = page.code.toPlainText()
    assert "https://m.me/104455667788" in code and "https://ig.me/m/asha_sweets" in code and wa in code
    page.pick_wa.setChecked(False)
    assert wa not in page.code.toPlainText()
