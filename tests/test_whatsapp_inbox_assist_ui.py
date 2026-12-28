"""AI help beside the reply box (docs/WHATSAPP_COMPETITOR_GAP.md G3): summary, suggested reply, rewrite, translation.

Driven against the demo platform with a fake worker. No processEvents()/exec()/QEventLoop, and nothing touches the real ~/.prism.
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

from addons.whatsapp import demo, demo_platform, inbox_assist, notify, readstate, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-assist-")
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
def inbox(calls, monkeypatch):
    from addons.whatsapp import inbox as I
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    monkeypatch.setattr(ui, "confirm", lambda *_a, **_k: True)
    monkeypatch.setattr(I.QTimer, "singleShot", lambda *a, **k: None)
    monkeypatch.setattr(notify, "announce", lambda *a, **k: 0)
    page = I.InboxPage({})
    page.resize(1500, 800)
    page.activate()
    yield page
    page.deactivate()


def _open_first(page):
    page.list.setCurrentRow(0)
    return page._current


def _assist_calls(calls):
    return [d for r, d in calls if r == "inbox/assist"]


def test_the_button_sits_beside_the_reply_box(inbox):
    assert inbox.assist.parent() is inbox.composer
    assert inbox.composer.layout().indexOf(inbox.assist) in (0, 1)


def test_a_suggested_reply_lands_in_the_box_and_is_not_sent(inbox, calls):
    row = _open_first(inbox)
    inbox.assist.run("suggest")
    sent = _assist_calls(calls)
    assert sent == [{"conversation_id": row["id"], "action": "suggest"}]
    assert "Rs 180" in inbox.composer.edit.toPlainText()
    assert not [r for r, _ in calls if r in ("messages/send_text", "messages/send_template")]


def test_a_rewrite_sends_what_is_typed_with_the_tone_and_replaces_it(inbox, calls):
    _open_first(inbox)
    inbox.composer.edit.setPlainText("delivery tomorrow")
    inbox.assist.run("rewrite", tone="friendly")
    assert _assist_calls(calls)[0]["text"] == "delivery tomorrow" and _assist_calls(calls)[0]["tone"] == "friendly"
    assert inbox.composer.edit.toPlainText().startswith("Delivery tomorrow") and "rewritten" in inbox.composer.edit.toPlainText()


def test_a_translation_needs_something_typed(inbox, calls):
    _open_first(inbox)
    inbox.assist.run("translate", language="Gujarati")
    assert _assist_calls(calls) == []
    assert "Type the message first" in inbox.banner.text()
    inbox.composer.edit.setPlainText("Thank you")
    inbox.assist.run("translate", language="Gujarati")
    assert _assist_calls(calls)[0]["language"] == "Gujarati"
    assert inbox.composer.edit.toPlainText() == "[Gujarati] Thank you"


def test_a_summary_opens_in_a_window_and_leaves_the_box_alone(inbox, calls, monkeypatch):
    _open_first(inbox)
    inbox.composer.edit.setPlainText("keep this")
    shown = []
    monkeypatch.setattr(inbox_assist.SummaryDialog, "exec", lambda self: shown.append(self.label.text()) or 0)
    inbox.assist.run("summarize")
    assert shown and "delivery" in shown[0].lower()
    assert inbox.composer.edit.toPlainText() == "keep this"


def test_with_no_chat_open_it_says_so(inbox, calls):
    inbox._current = None
    inbox.assist.run("summarize")
    assert _assist_calls(calls) == [] and "Open a chat" in inbox.banner.text()


def test_a_refusal_from_the_server_is_shown_in_words_and_the_button_comes_back(calls, monkeypatch, inbox):
    _open_first(inbox)
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls, fail={"inbox/assist": "AI help has reached today's limit for this workspace."}))
    inbox.assist.run("summarize")
    assert "today's limit" in inbox.banner.text()
    assert inbox.assist.btn.isEnabled()


def test_every_choice_is_listed_once_with_the_server_vocabulary(inbox):
    choices = inbox.assist.choices()
    assert [c[1] for c in choices[:2]] == ["summarize", "suggest"]
    assert {c[2] for c in choices if c[1] == "rewrite"} == {"friendly", "short", "formal", "fix"}
    assert {c[3] for c in choices if c[1] == "translate"} == set(inbox_assist.LANGUAGES)
    assert "Gujarati" in inbox_assist.LANGUAGES and "Hindi" in inbox_assist.LANGUAGES


def test_the_menu_is_built_and_shown_through_one_seam(inbox, monkeypatch):
    seen = []
    monkeypatch.setattr(inbox.assist, "popup", lambda menu: seen.append([a.text() for a in menu.actions()]))
    inbox.assist._menu()
    assert seen and "Suggest a reply" in " ".join(seen[0]) and "Rewrite what I typed" in seen[0]
