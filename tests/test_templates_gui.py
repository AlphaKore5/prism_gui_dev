"""Settings → Templates, the follow-up hand-over and the file card line.

Real SettingsPanel, real engine library (in a temp folder), buttons clicked.

  HOME=$(mktemp -d) QT_QPA_PLATFORM=offscreen python -m pytest tests/test_templates_gui.py
"""
from __future__ import annotations

import hashlib
import os
import sys
import types
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                                       # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton  # noqa: E402

_app = QApplication.instance() or QApplication([])

import core_bridge as CB                                            # noqa: E402
import template_fixtures as T                                       # noqa: E402
from widgets import settings_panel as SP                            # noqa: E402
from widgets import templates_section as TS                         # noqa: E402


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    (tmp_path / "prism").mkdir()
    monkeypatch.setattr(CB.config, "CONFIG_PATH", str(tmp_path / "prism" / "config.json"))


@pytest.fixture
def panel():
    p = SP.SettingsPanel({})
    p.show_section("templates")
    yield p
    p.close()


def texts(p, cls=QLabel, name=None):
    return [w.text() for w in p._col.parentWidget().findChildren(cls)
            if (name is None or w.objectName() == name) and not w.isHidden()]


def buttons(p, name):
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return p.findChildren(QPushButton, name)


def test_the_section_is_listed_and_explains_what_leaves_the_computer(panel):
    assert "templates" in [s[0] for s in SP.SECTIONS]
    shown = " ".join(texts(panel))
    assert "No templates yet." in shown and "stay on this computer" in shown
    assert buttons(panel, "addTemplate")[0].isEnabled()


def test_add_through_the_button_list_default_and_remove(panel, tmp_path):
    a = T.branded_pptx(str(tmp_path / "Acme deck.pptx"), str(tmp_path))
    b = T.branded_pptx(str(tmp_path / "Second.pptx"), str(tmp_path))
    before = hashlib.sha256(open(a, "rb").read()).hexdigest()
    for path in (a, b):
        with mock.patch.object(TS.QFileDialog, "getOpenFileName", return_value=(path, "")):
            buttons(panel, "addTemplate")[0].click()
    shown = " ".join(texts(panel))
    assert "Acme deck · default" in shown and "Second" in shown and "Title and Content" in shown
    assert len(buttons(panel, "removeTemplate")) == 2
    use = buttons(panel, "defaultTemplate")
    assert len(use) == 1
    use[0].click()
    assert "Second · default" in " ".join(texts(panel))
    assert CB.templates.choose(".pptx", "a deck")[0]["name"] == "Second"
    with mock.patch.object(TS.QMessageBox, "question", return_value=QMessageBox.Cancel):
        buttons(panel, "removeTemplate")[0].click()
    assert len(CB.templates.list_templates()) == 2
    with mock.patch.object(TS.QMessageBox, "question", return_value=QMessageBox.Yes):
        buttons(panel, "removeTemplate")[0].click()
    assert len(CB.templates.list_templates()) == 1
    assert hashlib.sha256(open(a, "rb").read()).hexdigest() == before


def test_a_bad_file_shows_the_reason_and_adds_nothing(panel, tmp_path):
    bad = T.corrupt_file(str(tmp_path / "bad.pptx"))
    with mock.patch.object(TS.QMessageBox, "warning") as warn:
        TS.add_path(panel, bad)
    assert "damaged" in warn.call_args[0][2]
    assert CB.templates.list_templates() == []


def test_a_follow_up_keeps_the_task_template_and_never_treats_a_made_file_as_one(tmp_path):
    import main_window as MW
    tpl = T.branded_pptx(str(tmp_path / "acme_template.pptx"), str(tmp_path))
    deck = T.plain_pptx(str(tmp_path / "made.pptx"))
    attached = CB.files.attach(tpl)
    CB.templates.mark_roles([attached], "make a deck using this template")
    seen = {}
    fake = types.SimpleNamespace(attachments=[attached],
                                 _on_followup_routed=lambda r: seen.update(r))
    MW.MainWindow._submit_followup(fake, "use this template again, shorter", [], [deck], {}, {},
                                   forced={"steps": []})
    atts = fake._followup_attachments
    CB.templates.mark_roles(atts, "use this template again, shorter")
    roles = {os.path.basename(a["path"]): a["role"] if "role" in a else "material" for a in atts}
    assert roles == {"made.pptx": "material", "acme_template.pptx": "template"}


def test_the_file_card_says_which_template_was_used():
    from widgets import output_panel as OP
    panel = OP.OutputPanel()
    panel.stage_started("content", "ChatGPT")
    panel.stage_done("content", ["Text."], "", files=[{"name": "Q3.pptx", "size": 4000}],
                     prism_note="Prism made this file on your computer. Using template: Acme deck")
    shown = " ".join(w.text() for w in panel.findChildren(QLabel)) + " ".join(
        str(getattr(c, "_raw", "")) for c in panel._cards.values())
    from PySide6.QtWidgets import QTextBrowser, QTextEdit
    shown += " ".join(w.toPlainText() for t in (QTextBrowser, QTextEdit) for w in panel.findChildren(t))
    assert "Using template: Acme deck" in shown
    panel.close()
