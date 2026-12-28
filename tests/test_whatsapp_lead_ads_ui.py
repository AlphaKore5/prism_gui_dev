"""Lead ads in the app: the forms people filled in, saved to Leads & Outreach by intent. Demo platform + fake worker; the Leads folder is a temp one; no processEvents()/exec()/QEventLoop."""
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

from addons import names, registry  # noqa: E402
from addons.leads import contacts as CT, contract as LC  # noqa: E402
from addons.whatsapp import demo, demo_platform, lead_ads_ui, readstate, ui  # noqa: E402
from tests.whatsapp_fakes import worker  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="prism-wa-leadads-")
    leads_folder = os.path.join(tmp, "Prism Leads")
    os.makedirs(leads_folder)
    readstate.reset_cache()
    demo._state.clear()
    demo_platform._PAGE.clear()
    monkeypatch.setattr(demo_platform.time, "sleep", lambda _s: None)
    monkeypatch.setattr(LC, "_folder", lambda: leads_folder)
    with mock.patch("paths.user_dir", lambda *p: os.path.join(tmp, *p)):
        yield leads_folder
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


def test_leads_offers_the_intent_and_whatsapp_wants_it():
    assert registry.offering(names.ADD_LEADS)[0] is not None and lead_ads_ui.available() and names.ADD_LEADS in names.ALL


def test_new_people_are_saved_as_leads_on_a_list_of_their_own_and_a_second_time_updates_them(_isolated):
    leads = [{"name": "Meera Joshi", "email": "Meera@Example.in", "phone": "+919800000009", "company": "Joshi Traders", "city": "Surat", "ad_name": "Gift box", "fields": {"how_many_boxes": "50"}},
             {"name": "Kunal Desai", "phone": "+919800000010", "company": ""}, {"name": "", "email": ""}]
    first = lead_ads_ui.save_to_leads({}, leads)
    assert first == {"added": 1, "updated": 0, "skipped": 2}                           # Kunal has no e-mail and no company: nothing tells him apart; the empty one neither
    [saved] = CT.list_contacts(_isolated)
    assert saved.lead.name == "Meera Joshi" and saved.lead.email == "meera@example.in" and saved.lists == ["Lead ads"] and saved.lead.extra["ad"] == "Gift box"
    assert saved.lead.extra["source"] == "Facebook or Instagram lead ad" and saved.lead.extra["how_many_boxes"] == "50"
    second = lead_ads_ui.save_to_leads({}, leads[:1])
    assert second["added"] == 0 and len(CT.list_contacts(_isolated)) == 1


def test_without_leads_in_the_build_nothing_is_offered_and_saving_says_so(monkeypatch, served):
    monkeypatch.setattr(registry, "offering", lambda intent: (None, None))
    assert not lead_ads_ui.available()
    with pytest.raises(RuntimeError, match="no Leads"):
        lead_ads_ui.save_to_leads({}, [{"name": "A", "email": "a@b.in"}])
    dlg = lead_ads_ui.LeadAdsDialog({})
    assert dlg.save_btn.isHidden() and "Meera Joshi" in _text(dlg)                      # still listed


def test_the_window_lists_the_forms_and_saves_the_new_ones_then_marks_them(served, _isolated):
    dlg = lead_ads_ui.LeadAdsDialog({})
    text = _text(dlg)
    assert "Meera Joshi" in text and "Kunal Desai" in text and "meera@example.in" in text and dlg.save_btn.isEnabled()
    served.clear()
    dlg.save()
    marked = next(d for r, d in served if r == "lead_ads/mark")
    assert marked["state"] == "imported" and sorted(marked["ids"]) == ["ld1", "ld2"]
    assert "saved as new leads" in dlg.note.text() and not dlg.save_btn.isEnabled()
    assert [c.lead.name for c in CT.list_contacts(_isolated)] == ["Meera Joshi"]       # the one with an e-mail; the other had nothing to tell him apart by


def test_dismiss_hides_the_new_ones_without_saving(served, _isolated):
    dlg = lead_ads_ui.LeadAdsDialog({})
    dlg.dismiss()
    assert not dlg.save_btn.isEnabled() and "Dismissed" in _text(dlg) and CT.list_contacts(_isolated) == []


def test_the_ads_page_saves_new_leads_on_its_own_outside_the_demo_and_leaves_them_when_it_cannot(served, _isolated, monkeypatch):
    from addons.whatsapp import ads_page as AP
    monkeypatch.setattr(demo, "enabled", lambda: False)
    page = AP.AdsPage({})
    page.activate()
    assert [c.lead.name for c in CT.list_contacts(_isolated)] == ["Meera Joshi"] and "2 people filled in a lead form" in page.note.text()
    assert demo_platform.handle("lead_ads/list", {"state": "new"})["leads"] == []
    demo_platform._PAGE.clear()
    monkeypatch.setattr(lead_ads_ui, "adder", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    other = AP.AdsPage({})
    other._new_leads({"leads": [{"id": "z", "name": "Z", "email": "z@z.in"}]})
    assert demo_platform.handle("lead_ads/list", {"state": "new"})["leads"] != []        # nothing is marked when saving failed


def test_the_demo_never_writes_leads_into_a_folder_on_its_own(served, _isolated, monkeypatch):
    from addons.whatsapp import ads_page as AP
    monkeypatch.setattr(demo, "enabled", lambda: True)
    page = AP.AdsPage({})
    page.activate()
    assert CT.list_contacts(_isolated) == []
