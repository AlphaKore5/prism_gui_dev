"""Copying approved templates from the business's old account: one call a page, the token sent once and never kept."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from addons.whatsapp import copy_dialog, ui

_app = QApplication.instance() or QApplication([])

OLD = "555000111222"


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake(owner, route, data=None, *, done=None, failed=None):
        seen.append({"route": route, "data": dict(data or {}), "done": done, "failed": failed})
    monkeypatch.setattr(ui, "call", fake)
    return seen


def dialog(account=OLD, token="EAAtyped"):
    d = copy_dialog.CopyTemplatesDialog()
    d.account_edit.setText(account)
    d.token_edit.setText(token)
    return d


def test_it_asks_for_the_old_account_before_calling(calls):
    d = dialog(account="abc")
    d._start()
    assert calls == [] and "long number" in d.note.text()


def test_the_token_box_is_hidden_typing(calls):
    from PySide6.QtWidgets import QLineEdit
    assert dialog().token_edit.echoMode() == QLineEdit.Password


def test_one_page_copies_reports_the_refusals_and_empties_the_token(calls):
    d = dialog(account=" 555000 111222 ")
    d._start()
    assert (calls[0]["route"], calls[0]["data"]["source_waba_id"], calls[0]["data"]["access_token"], calls[0]["data"]["page"]) == \
        ("templates/copy", OLD, "EAAtyped", 0)
    assert not d.copy_btn.isEnabled()
    calls[0]["done"]({"copied": 4, "not_copied": [{"name": "old_offer", "reason": "Incorrect category"}], "approved": 5,
                      "more": False, "page": 0})
    assert d.copied == 4 and "old_offer: Incorrect category" in d.note.text()
    assert d.token_edit.text() == "" and d.copy_btn.isEnabled()


def test_more_pages_are_asked_for_until_there_are_none(calls):
    d = dialog()
    d._start()
    calls[0]["done"]({"copied": 200, "not_copied": [], "approved": 230, "more": True, "page": 0})
    assert calls[1]["data"]["page"] == 1 and calls[1]["data"]["access_token"] == "EAAtyped"
    calls[1]["done"]({"copied": 30, "not_copied": [], "approved": 230, "more": False, "page": 1})
    assert d.copied == 230 and len(calls) == 2 and "230" in d.note.text()


def test_no_token_typed_sends_none(calls):
    d = dialog(token="")
    d._start()
    assert "access_token" not in calls[0]["data"]


def test_a_refusal_shows_the_servers_words_and_allows_another_try(calls):
    d = dialog()
    d._start()
    calls[0]["failed"]("Meta would not open the old account", {})
    assert "would not open" in d.note.text() and d.copy_btn.isEnabled() and d.token_edit.text() == "EAAtyped"


def test_nothing_approved_is_said_plainly(calls):
    d = dialog()
    d._start()
    calls[0]["done"]({"copied": 0, "not_copied": [], "approved": 0, "more": False, "page": 0})
    assert "no approved template" in d.note.text()


def test_the_demo_answers_the_route():
    from addons.whatsapp import demo_templates
    assert demo_templates.handle("templates/copy", {}, {}, {})["copied"] > 0
