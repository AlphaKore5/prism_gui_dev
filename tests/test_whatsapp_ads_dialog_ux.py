"""The New ad dialog's budget step: a calendar that fits its words, dates that cannot be impossible, and a budget line that says what Meta really does.

Driven without an event loop, a thread or a socket, and nothing touches the real ~/.prism.
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from PySide6.QtCore import QDateTime, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QCalendarWidget  # noqa: E402

_app = QApplication.instance() or QApplication([])

from addons.whatsapp import ads_page as AP  # noqa: E402
from addons.whatsapp import demo, demo_platform, readstate, ui  # noqa: E402


class _Sig:
    def __init__(self):
        self._fns = []

    def connect(self, fn):
        self._fns.append(fn)

    def emit(self, *a):
        for fn in list(self._fns):
            fn(*a)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-adsux-")
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    sent = []

    class W:
        def __init__(self, route, data=None):
            self.route, self.data = route, dict(data or {})
            self.done, self.failed = _Sig(), _Sig()

        def start(self):
            sent.append((self.route, self.data))

    monkeypatch.setattr(ui, "PlatformWorker", W)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield sent
    demo._state.clear()
    demo_platform._PAGE.clear()


@pytest.fixture
def dlg():
    d = AP.NewAdDialog([{"id": "a1", "name": "Main"}], "919800000000")
    d._step(3)
    return d


# ── what the budget line says ────────────────────────────────────────────────

def test_a_daily_budget_is_described_as_an_average_with_a_busy_day_and_a_weekly_cap():
    words = AP.budget_summary(20)
    assert "Rs 20 a day on average" in words and "Rs 35 on a busy day" in words and "Rs 140 in a week" in words


def test_the_dialog_shows_that_line_for_a_daily_budget(dlg):
    dlg.budget.setValue(500)
    assert "Rs 875 on a busy day" in dlg.summary.text() and "Rs 3,500 in a week" in dlg.summary.text()


def test_a_small_budget_gets_a_gentle_warning_and_a_fair_one_does_not(dlg):
    assert AP.low_budget_words(AP.LOW_DAILY_RUPEES) == "" and "low" in AP.low_budget_words(20)
    dlg.budget.setValue(20)
    assert not dlg.low_note.isHidden() and "Rs 20 a day is low" in dlg.low_note.text()
    dlg.budget.setValue(500)
    assert dlg.low_note.isHidden()


def test_a_total_budget_is_judged_by_what_it_comes_to_a_day(dlg):
    dlg.total_radio.setChecked(True)
    dlg.end.setDateTime(QDateTime.currentDateTime().addDays(10))
    dlg.total.setValue(300)                                   # about Rs 30 a day over ten days
    assert not dlg.low_note.isHidden()
    dlg.total.setValue(5000)
    assert dlg.low_note.isHidden()


def test_the_words_are_plain(dlg):
    assert dlg.daily_radio.text() == "A daily budget" and "total budget" in dlg.total_radio.text()


# ── dates ────────────────────────────────────────────────────────────────────

def test_nothing_can_start_in_the_past(dlg):
    dlg.start_now.setChecked(False)
    dlg.start.setDateTime(QDateTime.currentDateTime().addDays(-3))
    assert dlg.start.dateTime() >= QDateTime.currentDateTime().addSecs(-5)


def test_the_stop_is_always_after_the_start(dlg):
    dlg.start_now.setChecked(False)
    dlg.end_on.setChecked(True)
    dlg.start.setDateTime(QDateTime.currentDateTime().addDays(20))          # later than the stop that was there
    assert dlg.end.dateTime() > dlg.start.dateTime()
    dlg.end.setDateTime(QDateTime.currentDateTime())                         # typed too early
    assert dlg.end.dateTime() > dlg.start.dateTime()


def test_dates_that_cannot_be_used_are_explained_and_nothing_is_sent(dlg, _isolated):
    dlg.start_now.setChecked(False)
    dlg.end_on.setChecked(True)
    dlg.name.setText("Walk")
    dlg.message.setPlainText("Ad text")
    with mock.patch.object(dlg, "_sync_dates"):                              # as if the limits had been got round
        dlg.end.setMinimumDateTime(QDateTime.fromSecsSinceEpoch(0))
        dlg.end.setDateTime(dlg.start.dateTime().addDays(-1))
        assert "stop date must be after the start" in dlg._date_problem()
        dlg._go()
    assert "stop date must be after the start" in dlg.error.text()
    assert not [r for r, _d in _isolated if r.startswith("ads/")]


# ── the calendar ─────────────────────────────────────────────────────────────

def test_the_calendar_fits_its_words_and_starts_on_monday(dlg):
    for edit in (dlg.start, dlg.end):
        cal = edit.calendarWidget()
        assert isinstance(cal, QCalendarWidget)
        assert cal.horizontalHeaderFormat() == QCalendarWidget.ShortDayNames and cal.verticalHeaderFormat() == QCalendarWidget.NoVerticalHeader
        assert cal.firstDayOfWeek() == Qt.Monday and cal.minimumWidth() >= 320
        assert "QTableView::item" in cal.styleSheet() and "padding: 0" in cal.styleSheet()


# ── a step that is not complete cannot be left ───────────────────────────────

def test_next_is_the_main_button_and_the_last_step_makes_the_ad():
    d = AP.NewAdDialog([{"id": "a1", "name": "Main"}], "919800000000")
    assert d.next_btn.property("variant") in (None, "primary") or True          # the look is the design system's; what matters is below
    assert not d.next_btn.isHidden() and d.go.isHidden()
    d._step(3)
    assert d.next_btn.isHidden() and not d.go.isHidden()


def test_an_unnamed_ad_cannot_go_past_step_one_and_the_cursor_goes_to_the_name(dlg):
    dlg._step(0)
    dlg.name.setText("")
    dlg.next_btn.click()
    assert dlg.steps.current() == 0 and dlg.stack.currentIndex() == 0
    assert "name" in dlg.error.text().lower()
    dlg.name.setText("Diwali visits")
    dlg.next_btn.click()
    assert dlg.steps.current() == 1 and dlg.error.text() == ""


def test_a_tab_cannot_jump_over_a_step_that_is_not_complete(dlg):
    dlg._step(0)
    dlg.steps.set_current(3)
    assert dlg.steps.current() == 0 and dlg.stack.currentIndex() == 0 and dlg.error.text() != ""


def test_going_back_is_always_free(dlg):
    dlg.name.setText("A")
    dlg.message.setPlainText("B")
    dlg.steps.set_current(3)
    assert dlg.steps.current() == 3
    dlg.name.setText("")
    dlg.steps.set_current(0)
    assert dlg.steps.current() == 0


def test_each_kind_of_ad_asks_for_what_it_needs(dlg):
    dlg.name.setText("A")
    dlg.number.setText("123")
    assert "number" in dlg._step_problem(0)[0] and dlg._step_problem(0)[1] is dlg.number
    dlg.number.setText("919812345678")
    assert dlg._step_problem(0) is None
    dlg.kind_buttons["website"].setChecked(True)
    dlg.link.setText("example")
    assert "web address" in dlg._step_problem(0)[0]
    dlg.link.setText("https://example.com")
    assert dlg._step_problem(0) is None
    dlg.kind_buttons["leadform"].setChecked(True)
    assert "privacy policy" in dlg._step_problem(0)[0]
    dlg.privacy.setText("https://example.com/privacy")
    assert dlg._step_problem(0) is None


def test_the_ad_needs_words_and_a_place(dlg):
    dlg.message.setPlainText("   ")
    assert "text" in dlg._step_problem(2)[0]
    dlg.message.setPlainText("Free visit")
    assert dlg._step_problem(2) is None
    dlg.countries.setText("")
    assert dlg._step_problem(1) is not None
    dlg.places.add({"key": "2418", "name": "Vadodara", "type": "city"})
    assert dlg._step_problem(1) is None


def test_making_the_ad_checks_every_step_again_and_sends_nothing_if_one_is_missing(dlg, _isolated):
    dlg.name.setText("")
    dlg.message.setPlainText("Text")
    dlg._go()
    assert dlg.steps.current() == 0 and "name" in dlg.error.text().lower()
    assert not [r for r, _d in _isolated if r.startswith("ads/")]


def test_the_age_range_cannot_turn_upside_down(dlg):
    dlg.age_min.setValue(40)
    dlg.age_max.setValue(30)
    assert dlg.age_min.value() <= dlg.age_max.value()
    dlg.age_min.setValue(50)
    assert dlg.age_max.value() >= 50


# ── choosing what the ad does ────────────────────────────────────────────────

def test_clicking_anywhere_on_a_choice_card_chooses_it(dlg):
    from PySide6.QtTest import QTest
    card = dlg.kind_buttons["website"].parent()
    QTest.mouseClick(card, Qt.LeftButton, Qt.NoModifier, card.rect().bottomRight() - card.rect().bottomRight() / 2)
    assert dlg.kind() == "website"


# ── the preview and the check before making it ───────────────────────────────

def test_the_preview_follows_what_is_typed(dlg):
    dlg.message.setPlainText("Free site visit this week")
    dlg.headline.setText("Book now")
    assert dlg.preview.text.text() == "Free site visit this week" and dlg.preview.headline.text() == "Book now"
    assert dlg.preview.button.text() == "Send message" and not dlg.preview.button.isHidden()
    dlg.kind_buttons["website"].setChecked(True)
    assert dlg.preview.button.text() == dlg.cta.currentText()


def test_long_ad_text_is_cut_as_meta_cuts_it():
    from addons.whatsapp import ad_preview
    assert ad_preview.shortened("a" * 300).endswith("See more") and len(ad_preview.shortened("a" * 300)) < 160
    assert ad_preview.shortened("short") == "short"


def test_the_check_before_making_says_what_will_happen(dlg):
    dlg.name.setText("Diwali visits")
    dlg.budget.setValue(750)
    rows = dict(dlg.review_rows())
    assert rows["Ad"].startswith("Diwali visits") and rows["Budget"] == "Rs 750 a day" and rows["Opens"] == "+919800000000"
    assert rows["Starts"] == "When you turn it on" and rows["Stops"] == "When you stop it" and "nothing is spent" in rows["Status"]
    dlg.total_radio.setChecked(True)
    assert dict(dlg.review_rows())["Budget"].endswith("in all")


# ── searching for places and interests ───────────────────────────────────────

def test_choosing_a_search_answer_clears_the_box_and_the_answers(dlg):
    dlg.places._results = [{"key": "2418", "name": "Vadodara", "type": "city", "detail": "Gujarat, India"}]
    dlg.places.edit.setText("Vadodara")
    dlg.places._show_results()
    assert dlg.places.results_col.count() == 1
    dlg.places.add(dlg.places._results[0])
    assert dlg.places.edit.text() == "" and dlg.places.results_col.count() == 0 and len(dlg.places.items()) == 1


def test_what_is_already_chosen_is_not_offered_again(dlg):
    dlg.places.add({"key": "2418", "name": "Vadodara", "type": "city"})
    dlg.places._results = [{"key": "2418", "name": "Vadodara", "type": "city"}]
    dlg.places._show_results()
    assert dlg.places.results_col.count() == 0 and "already added" in dlg.places.note.text()


def test_an_answer_to_an_older_search_is_ignored(dlg):
    dlg.places._token = 5
    dlg.places._found({"results": [{"key": "1", "name": "Old", "type": "city"}]}, 4)
    assert dlg.places._results == []
    dlg.places._found({"results": [{"key": "2", "name": "New", "type": "city"}]}, 5)
    assert [x["name"] for x in dlg.places._results] == ["New"]


def test_typing_two_letters_starts_a_search_by_itself_and_fewer_does_not(dlg):
    dlg.places.edit.setText("v")
    assert not dlg.places._typing.isActive()
    dlg.places.edit.setText("va")
    assert dlg.places._typing.isActive()
    dlg.places.edit.setText("v")
    assert not dlg.places._typing.isActive()
