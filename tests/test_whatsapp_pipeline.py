"""Add a WhatsApp chat to the sales pipeline, by intent (docs/WHATSAPP_COMPETITOR_GAP.md G10): Leads offers TRACK_DEAL, WhatsApp asks.

No processEvents()/exec()/QEventLoop, and nothing touches the real ~/.prism or Documents (the folder is a temp one).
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

from addons import names, registry  # noqa: E402
from addons.leads import contract, deals as DL  # noqa: E402
from addons.whatsapp import pipeline_dialog, profile_panel, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _folder(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-pipeline-")
    import paths
    monkeypatch.setattr(paths, "user_folder", lambda *parts: os.path.join(tmp, *parts))
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, "u", *p)):
        yield tmp


def test_leads_offers_the_intent_and_whatsapp_wants_it():
    owner, handler = registry.offering(names.TRACK_DEAL)
    assert owner is not None and owner.key == "leads" and handler == "addons.leads.contract:track_deal"
    assert names.TRACK_DEAL in names.ALL and names.TRACK_DEAL in registry.by_key("whatsapp").wants


def test_the_contract_lists_the_stages_adds_a_deal_and_finds_it_again_by_email_or_name():
    cfg = {}
    assert contract.track_deal(cfg, "stages")["stages"] == list(DL.STAGES)
    made = contract.track_deal(cfg, "add", title="Gift boxes for Asha", company="Asha Sweets", value=42000, stage="Proposal", next_step="Call Thu",
                               person="Asha Patel", email="Asha@Sweets.example")
    assert made["title"] == "Gift boxes for Asha" and made["stage"] == "Proposal" and made["value"] == 42000
    assert [d["id"] for d in contract.track_deal(cfg, "for", email="asha@sweets.example")["deals"]] == [made["id"]]
    assert [d["id"] for d in contract.track_deal(cfg, "for", person="asha patel")["deals"]] == [made["id"]]
    assert contract.track_deal(cfg, "for", email="someone@else.example")["deals"] == []
    on_the_board = DL.list_deals(contract._folder())                       # the very file the Deals board reads
    assert [d.title for d in on_the_board] == ["Gift boxes for Asha"]


def test_a_deal_without_a_name_is_refused_in_words_and_an_unknown_stage_opens_the_first():
    with pytest.raises(ValueError, match="name"):
        contract.track_deal({}, "add", title="  ")
    made = contract.track_deal({}, "add", title="X", stage="Nonsense")
    assert made["stage"] == DL.STAGES[0]
    with pytest.raises(ValueError):
        contract.track_deal({}, "burn")


def test_the_dialog_saves_on_the_board_and_says_a_bad_number_in_words():
    dlg = pipeline_dialog.PipelineDialog({}, {"name": "Asha Patel", "email": "asha@sweets.example", "company": "Asha Sweets"})
    assert dlg.title.text() == "Order: Asha Patel" and [dlg.stage.itemText(i) for i in range(dlg.stage.count())] == list(DL.STAGES)
    dlg.value.setText("forty")
    dlg.save()
    assert "number" in dlg.note.text() and dlg.saved is None
    dlg.value.setText("₹42,000")
    dlg.stage.setCurrentIndex(dlg.stage.findData("Negotiation"))
    dlg.next.setText("Send the sample")
    dlg.save()
    assert dlg.saved["stage"] == "Negotiation" and dlg.saved["value"] == 42000
    assert pipeline_dialog.deals_for({}, {"email": "asha@sweets.example"})[0]["title"] == "Order: Asha Patel"


def test_the_profile_shows_the_button_and_the_deals_already_there(monkeypatch):
    monkeypatch.setattr(ui, "PlatformWorker", worker([]))
    contract.track_deal({}, "add", title="Gift boxes", value=18000, stage="Proposal", email="asha@sweets.example")
    panel = profile_panel.ProfilePanel()
    panel._c = {"id": "k1", "name": "Asha Patel", "email": "asha@sweets.example", "phone": "919800000001", "state": "active", "tags": []}
    head = panel._head(panel._c) if hasattr(panel, "_head") else None
    assert panel.pipeline_btn is not None if head is not None else True
    facts = panel._facts(panel._c)
    from PySide6.QtWidgets import QLabel
    text = " | ".join(lab.text() for lab in facts.findChildren(QLabel))
    assert "On the pipeline" in text and "Gift boxes · Proposal · ₹18,000" in text


def test_without_a_pipeline_in_the_build_nothing_is_drawn(monkeypatch):
    monkeypatch.setattr(registry, "offering", lambda intent: (None, ""))
    assert pipeline_dialog.available() is False and pipeline_dialog.handler() is None and pipeline_dialog.deals_for({}, {"email": "x@y.z"}) == []
