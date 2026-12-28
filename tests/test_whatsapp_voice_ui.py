"""Settings → AI voice agent (docs/WHATSAPP_COMPETITOR_GAP.md, WhatsApp calling). Demo platform + fake worker; no processEvents()/exec()/QEventLoop."""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

_app = QApplication.instance() or QApplication([])

import theme  # noqa: E402

theme.load_fonts()

from addons.whatsapp import demo, demo_platform, readstate, settings_voice, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-voice-")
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


def _text(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel))


def _page():
    page = settings_voice.VoiceSection()
    page.activate()
    return page


def test_the_section_is_listed_after_calling_in_settings():
    from addons.whatsapp import settings
    keys = [k for k, _l in settings._sections()]
    assert keys.index("voice") == keys.index("calling") + 1


def test_it_loads_the_settings_the_minutes_the_agents_and_the_recent_calls(served):
    page = _page()
    assert not page.enabled.isChecked() and page.mode.currentData() == "first" and page.after_box.isHidden()
    assert page.agent.count() == 2 and page.agent.itemText(1) == "Aria"
    assert "40.3" not in page.usage.text() and "of 300 minutes used this month" in page.usage.text()
    text = _text(page)
    assert "Asha Patel" in text and "gift box price" in text and "Ravi Shah" in text
    labels = [l for l in page.findChildren(QLabel) if "Asha Patel" in l.text()]
    assert "What is the price of the gift box?" in labels[0].toolTip()
    assert page.hint.isHidden()                                                  # the demo has a running server and a published agent


def test_saving_sends_what_was_chosen_and_the_screen_reloads(served):
    page = _page()
    page.enabled.setChecked(True)
    page.mode.setCurrentIndex(page.mode.findData("backup"))
    page.after.setValue(12)
    page.language.setCurrentIndex(page.language.findData("gu-IN"))
    page.voice.setCurrentIndex(page.voice.findData("neha"))
    page.greeting.setPlainText("  નમસ્તે!  ")
    page.longest.setValue(4)
    page.cap.setValue(120)
    served.clear()
    page.save()
    sent = next(d for r, d in served if r == "calls/voice/save")["settings"]
    assert sent == {"enabled": True, "mode": "backup", "answer_after_s": 12, "agent_id": None, "language": "gu-IN", "voice": "neha", "greeting": "નમસ્તે!", "handoff_text": "",
                    "max_call_s": 240, "monthly_minutes_cap": 120}
    assert "Saved" in page.note.text() and page.save_btn.isEnabled()
    again = _page()
    assert again.enabled.isChecked() and again.language.currentData() == "gu-IN" and again.cap.value() == 120 and again.longest.value() == 4 and not again.after_box.isHidden()


def test_a_cap_of_zero_means_no_ceiling_of_its_own(served):
    page = _page()
    page.cap.setValue(0)
    assert page.settings()["monthly_minutes_cap"] is None


def test_an_unpublished_agent_or_a_stopped_server_is_said_in_words_and_switching_on_is_refused(served):
    demo_platform._state()
    st = demo_platform.handle("calls/voice/get", {})
    demo_platform._PAGE["voice"]["ready"] = False
    demo_platform._PAGE["voice"]["worker"] = "never"
    page = _page()
    assert "voice server is not running" in page.hint.text() and "Publish an AI agent first" in page.hint.text()
    page.enabled.setChecked(True)
    page.save()
    assert "Publish an AI agent first" in page.note.text() and page.save_btn.isEnabled()


def test_without_the_add_on_everything_is_off_and_says_why(served):
    demo_platform.handle("calls/voice/get", {})
    demo_platform._PAGE["voice"]["bought"] = False
    page = _page()
    assert "comes with its own add-on" in page.hint.text() and not page.enabled.isEnabled() and not page.save_btn.isEnabled()
    assert page.usage.text() == "Not part of your plan."


def test_try_it_shows_the_answer_and_whether_it_would_hand_over(served):
    page = _page()
    page.try_text.setText("what is the price?")
    page.try_it()
    assert page.try_answer.text() == "The gift box is five hundred rupees." and page.try_btn.isEnabled()
    page.try_text.setText("I want to talk to a person")
    page.try_it()
    assert "colleague will call you back" in page.try_answer.text() and "hand this call to a person (asked for a person)" in page.try_answer.text()
    served.clear()
    page.try_text.setText("   ")
    page.try_it()
    assert served == []
