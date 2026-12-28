"""Settings → CRM (HubSpot). Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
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

from addons.whatsapp import demo, demo_platform, readstate, settings_crm, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402

TOKEN = "pat-na1-0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-crm-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


@pytest.fixture
def served(monkeypatch):
    calls = []
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    return calls


def _page():
    page = settings_crm.CrmSection()
    page.activate()
    return page


def test_it_starts_not_connected_and_asks_for_the_token(served):
    page = _page()
    assert page.status.text() == "Not connected." and not page.token_box.isHidden() and not page.connect_btn.isHidden() and page.toggle_btn.isHidden() and page.disconnect_btn.isHidden()
    from PySide6.QtWidgets import QLineEdit
    assert page.token.echoMode() == QLineEdit.Password


def test_an_empty_or_refused_token_is_said_in_words_and_a_good_one_connects_and_is_forgotten_by_the_screen(served):
    page = _page()
    page.connect()
    assert "Paste the token first" in page.note.text()
    page.token.setText("bad-token-that-is-long-enough-here")
    page.connect()
    assert "did not accept the token" in page.note.text() and page.connect_btn.isEnabled()
    page.token.setText(TOKEN)
    served.clear()
    page.connect()
    assert next(d for r, d in served if r == "crm/connect") == {"provider": "hubspot", "token": TOKEN}
    assert page.token.text() == "" and "Connected" in page.status.text() and "12 people sent so far" in page.status.text() and page.token_box.isHidden() and not page.toggle_btn.isHidden()


def test_pause_resume_and_disconnect(served):
    page = _page()
    page.token.setText(TOKEN)
    page.connect()
    page.toggle()
    assert "paused" in page.status.text() and page.toggle_btn.text() == "Resume"
    page.toggle()
    assert page.toggle_btn.text() == "Pause" and "paused" not in page.status.text()
    page.disconnect()
    assert page.status.text() == "Not connected." and not page.token_box.isHidden()


def test_the_section_is_listed_in_settings():
    from addons.whatsapp import settings
    assert "crm" in [k for k, _l in settings._sections()]
