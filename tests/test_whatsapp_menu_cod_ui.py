"""The persistent menu (Instagram, Messenger) and cash-on-delivery auto-cancel screens. Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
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

from addons.whatsapp import demo, demo_platform, readstate, settings_channels, settings_cod, settings_menu, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-menu-")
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


def _accounts():
    started = demo_platform.handle("social/connect_start", {})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_status", {"state": started["state"]})
    demo_platform.handle("social/connect_choose", {"state": started["state"], "page_id": "104455667788"})
    return demo_platform.handle("social/status", {})["accounts"]


def _text(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel))


# ── the menu ─────────────────────────────────────────────────────────────────

def test_the_menu_dialog_saves_answers_and_links_and_keeps_them(served):
    acct = _accounts()[0]
    dlg = settings_menu.PersistentMenuDialog(acct)
    assert len(dlg.rows) == 5 and dlg.items() == [] and all(t.maxLength() == 30 for t, _k, _v in dlg.rows)
    t0, k0, v0 = dlg.rows[0]
    t0.setText(" Opening hours ")
    v0.setText("We are open 9 to 6.")
    t1, k1, v1 = dlg.rows[1]
    t1.setText("Shop now")
    k1.setCurrentIndex(k1.findData("link"))
    v1.setText("https://shop.example.in")
    served.clear()
    dlg.save()
    sent = next(d for r, d in served if r == "social/menu/save")["items"]
    assert sent == [{"id": "", "title": "Opening hours", "kind": "reply", "reply": "We are open 9 to 6."}, {"id": "", "title": "Shop now", "kind": "link", "url": "https://shop.example.in"}]
    assert [i["title"] for i in dlg.saved] == ["Opening hours", "Shop now"]
    again = settings_menu.PersistentMenuDialog(acct)
    assert again.rows[0][0].text() == "Opening hours" and again.rows[1][1].currentData() == "link" and again.rows[1][2].text() == "https://shop.example.in"


def test_a_refusal_is_shown_and_remove_clears_the_menu(served):
    acct = _accounts()[0]
    dlg = settings_menu.PersistentMenuDialog(acct)
    dlg.rows[0][0].setText("Shop")
    dlg.rows[0][1].setCurrentIndex(dlg.rows[0][1].findData("link"))
    dlg.rows[0][2].setText("http://not-secure.example")
    dlg.save()
    assert "https://" in dlg.note.text() and dlg.save_btn.isEnabled() and dlg.saved is None
    dlg.rows[0][1].setCurrentIndex(dlg.rows[0][1].findData("reply"))
    dlg.rows[0][2].setText("Hello")
    dlg.save()
    third = settings_menu.PersistentMenuDialog(acct)
    third.clear()
    assert third.saved == [] and settings_menu.PersistentMenuDialog(acct).items() == []


def test_each_connected_account_has_a_menu_and_an_ice_breakers_button(served):
    _accounts()
    page = settings_channels.ChannelsSection()
    page.activate()
    labels = [b.text() for b in page.findChildren(QPushButton)]
    assert labels.count("Menu") == 2 and labels.count("Ice breakers") == 2


# ── cash on delivery ─────────────────────────────────────────────────────────

def test_the_cod_screen_loads_settings_and_recent_confirmations(served):
    page = settings_cod.CodSection()
    page.activate()
    assert not page.enabled.isChecked() and page.hours.value() == 24 and page.template.text() == "cod_confirm_request" and page.url.text() == ""
    text = _text(page)
    assert "Asha Patel" in text and "Customer answered" in text and "Ravi Shah" in text and "Cancelled: no reply" in text


def test_saving_sends_the_choices_and_a_bad_address_is_refused_in_words(served):
    page = settings_cod.CodSection()
    page.activate()
    page.enabled.setChecked(True)
    page.hours.setValue(36)
    page.url.setText("http://insecure.example")
    page.save()
    assert "https://" in page.note.text() and page.save_btn.isEnabled()
    page.url.setText("https://store.example.in/cancel")
    served.clear()
    page.save()
    assert next(d for r, d in served if r == "cod/settings_save")["settings"] == {"enabled": True, "cancel_after_h": 36, "template_name": "cod_confirm_request", "cancel_url": "https://store.example.in/cancel"}
    assert "Saved" in page.note.text()
    again = settings_cod.CodSection()
    again.activate()
    assert again.enabled.isChecked() and again.hours.value() == 36 and again.url.text() == "https://store.example.in/cancel"


def test_the_section_is_listed_in_settings():
    from addons.whatsapp import settings
    assert "cod" in [k for k, _l in settings._sections()]
