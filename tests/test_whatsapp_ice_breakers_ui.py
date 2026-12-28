"""Ice breakers on Instagram and Messenger (Settings, Instagram and Messenger). Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import demo, demo_platform, readstate, settings_channels, settings_icebreakers, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-ice-")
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


def _instagram():
    return next(a for a in _accounts() if a["kind"] == "instagram")


def test_it_starts_empty_and_has_room_for_four_questions(served):
    dlg = settings_icebreakers.IceBreakersDialog(_instagram())
    assert len(dlg.rows) == 4 and dlg.items() == [] and all(q.maxLength() == 80 for q, _a in dlg.rows)


def test_saving_sends_the_questions_with_their_ready_answers_and_keeps_them(served):
    acct = _instagram()
    dlg = settings_icebreakers.IceBreakersDialog(acct)
    dlg.rows[0][0].setText("  Opening hours?  ")
    dlg.rows[0][1].setText("We are open 9 to 6.")
    dlg.rows[2][0].setText("Do you deliver to Surat?")
    served.clear()
    dlg.save()
    sent = next(d for r, d in served if r == "social/ice_breakers/save")
    assert sent["account_id"] == acct["id"] and [(i["question"], i["reply"]) for i in sent["items"]] == [("Opening hours?", "We are open 9 to 6."), ("Do you deliver to Surat?", "")]
    assert [i["question"] for i in dlg.saved] == ["Opening hours?", "Do you deliver to Surat?"] and all(len(i["id"]) == 8 for i in dlg.saved)
    again = settings_icebreakers.IceBreakersDialog(acct)
    assert again.rows[0][0].text() == "Opening hours?" and again.rows[0][1].text() == "We are open 9 to 6." and again.rows[1][0].text() == "Do you deliver to Surat?"
    assert again.items()[0]["id"] == dlg.saved[0]["id"]                              # an old question keeps its id when it is saved again


def test_a_refusal_is_shown_and_the_dialog_stays_open(served):
    dlg = settings_icebreakers.IceBreakersDialog(_instagram())
    dlg.rows[0][0].setText("Hours?")
    dlg.rows[1][0].setText("hours?")
    dlg.save()
    assert "Two questions are the same" in dlg.note.text() and dlg.save_btn.isEnabled() and dlg.saved is None


def test_remove_all_clears_them(served):
    acct = _instagram()
    first = settings_icebreakers.IceBreakersDialog(acct)
    first.rows[0][0].setText("Hours?")
    first.save()
    dlg = settings_icebreakers.IceBreakersDialog(acct)
    dlg.clear()
    assert dlg.saved == [] and settings_icebreakers.IceBreakersDialog(acct).items() == []


def test_each_connected_account_has_an_ice_breakers_button(served):
    _accounts()
    page = settings_channels.ChannelsSection()
    page.activate()
    labels = [b.text() for b in page.findChildren(QPushButton)]
    assert labels.count("Ice breakers") == 2 and labels.count("Disconnect") == 2
