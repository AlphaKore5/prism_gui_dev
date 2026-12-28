"""The "chat resolved" flow trigger and the satisfaction line on the Analytics page (docs/WHATSAPP_COMPETITOR_GAP.md G7).

Demo platform, fake worker. No processEvents()/exec()/QEventLoop, and nothing touches the real ~/.prism.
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

from addons.whatsapp import analytics_page, demo, demo_platform, flow_model, flows_page, readstate, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-csat-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield
    demo._state.clear()
    demo_platform._PAGE.clear()


def test_the_trigger_list_offers_a_resolved_chat():
    assert "resolved" in [k for k, _ in flows_page.trigger_types()]


def test_the_trigger_dialog_reads_and_writes_the_resolved_trigger():
    dlg = flows_page.TriggerDialog({"type": "resolved", "by": "any"})
    assert dlg.kind.currentData() == "resolved" and dlg.resolved_by.currentData() == "any"
    assert dlg.value() == {"type": "resolved", "by": "any"}
    dlg.resolved_by.setCurrentIndex(dlg.resolved_by.findData("person"))
    assert dlg.value() == {"type": "resolved", "by": "person"}
    assert not dlg.resolved_box.isHidden() and dlg.kw_box.isHidden()
    keyword = flows_page.TriggerDialog({"type": "keyword", "match": "exact", "keywords": ["hi"]})
    assert keyword.resolved_box.isHidden()


def test_a_survey_flow_is_described_in_words():
    assert "resolved by a person" in flow_model.trigger_words({"type": "resolved"})
    assert "system" in flow_model.trigger_words({"type": "resolved", "by": "any"})


def test_the_satisfaction_line_says_what_customers_gave_or_how_to_start():
    assert "No one has rated" in analytics_page.csat_words(None)
    assert "No one has rated" in analytics_page.csat_words({"count": 0})
    line = analytics_page.csat_words({"count": 18, "average": 4.44, "happy_pct": 83.3})
    assert "4.4 out of 5" in line and "18 chats" in line and "83% gave a 4 or a 5" in line


def test_the_analytics_page_shows_the_line(monkeypatch):
    calls = []
    monkeypatch.setattr(ui, "PlatformWorker", worker(calls))
    page = analytics_page.AnalyticsPage({})
    page.resize(1300, 900)
    page.activate()
    assert "4.4 out of 5" in page.csat.text()
    page.deactivate()
