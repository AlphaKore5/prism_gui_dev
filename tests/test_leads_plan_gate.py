"""Lead Generation plans on the screen (28-Dec-2026): what a plan leaves out is locked, and nothing else.

The licence server names the plan with the balance (/v1/leads/status). Standard has no AI research (so no fit
score), sequences, deals, buyers or list check; Enterprise has everything; a licence with no plan, or a server
from before plans, locks nothing. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel   # noqa: E402

import core_bridge  # noqa: F401,E402  (puts prism_terminal/core on sys.path)
from addons.leads import person as PP                             # noqa: E402
from addons.leads import plan_gate                                # noqa: E402
from addons.leads.cockpit import _C_FIT, _TABS                    # noqa: E402
from prospector import gateway as G                               # noqa: E402

from test_leads_cockpit import _Workbench, _dos                   # noqa: E402
from test_leads_credit_pool import FakeServer                     # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)

STANDARD = {"key": "standard", "name": "Standard", "limits": {"research": 0, "sequences": 0, "buyers": 0, "list_check": 0}}
PRO = {"key": "pro", "name": "Pro", "limits": {"research": 1, "sequences": 1, "buyers": 0, "list_check": 0}}
ENTERPRISE = {"key": "enterprise", "name": "Enterprise", "limits": {"research": 1, "sequences": 1, "buyers": 1, "list_check": 1}}


class PlanServer(FakeServer):
    def __init__(self, plan=None, **kw):
        super().__init__(**kw)
        self.plan = plan

    def __call__(self, path, body):
        out = super().__call__(path, body)
        if path.endswith("status") and self.plan is not None:
            out["plan"] = self.plan
        return out


@pytest.mark.pooled
class PlanScreens(_Workbench):
    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.object(self._WB.LeadsWorkbench, "_refresh_credits", lambda _s: None),
                        mock.patch.object(G, "_auth_body", lambda **e: {"license_id": "L", "device_fp": "D", **e})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(G.set_transport, None)
        self.addCleanup(G.forget)          # the remembered plan must not reach the next test

    def bench(self, plan):
        wb = self._WB.LeadsWorkbench({})
        self.server = PlanServer(plan, balance=500)
        G.set_transport(self.server)
        wb._on_credits(G.status())
        return wb

    def open_tab(self, wb, name):
        ws = wb._cockpit
        ws._select(_TABS.index(name))
        return ws

    def locked(self, ws):
        return not ws._locked_page.isHidden() and ws._stack.isHidden()

    def test_standard_locks_the_tabs_it_leaves_out_and_says_which_plan(self):
        wb = self.bench(STANDARD)
        for name, words in (("Find buyers", "Find buyers"), ("Sequences", "Sequences and deals"),
                            ("Deals", "Sequences and deals")):
            ws = self.open_tab(wb, name)
            self.assertTrue(self.locked(ws), name)
            self.assertIn(words, ws._locked_page.text())
            self.assertIn("Standard", ws._locked_page.text())
        for name in ("People", "Companies", "Lists", "Due today"):
            self.assertFalse(self.locked(self.open_tab(wb, name)), name)

    def test_standard_has_no_ai_research_fit_score_or_list_check_on_the_people_page(self):
        wb = self.bench(STANDARD)
        ck = wb._cockpit.leads
        self.assertTrue(ck._research_btn.isHidden())
        self.assertTrue(ck._table.isColumnHidden(_C_FIT))
        for button in (ck._b_qualify, ck._b_seq, ck._b_moved):
            self.assertFalse(ck._wanted(button))
            self.assertTrue(button.isHidden())
        self.assertFalse(wb._filters._matches("scores"))
        ck._dossiers, ck._hidden = [_dos("Asha Rao", 80)], set()
        ck._pooled = False
        words = " ".join(w.text() for w in ck._card_for(0, ck._dossiers[0]).findChildren(QLabel))
        self.assertNotIn("Fit 80", words)

    def test_standard_refuses_each_locked_action_and_asks_the_server_nothing(self):
        wb = self.bench(STANDARD)
        dossiers = [_dos("Asha Rao", 80, email="asha@acme.com")]
        for action in (lambda: wb._qualify_selected(dossiers), lambda: wb._add_to_sequence(dossiers),
                       lambda: wb._check_moved(dossiers), lambda: wb._import("check"), lambda: wb._send_touches([]),
                       lambda: wb._on_prepare(leads_only=False, emails="now")):
            wb._status.setText("")
            action()
            self.assertIn("Standard plan", wb._status.text())
        self.assertEqual(self.server.ops(), ["status"])

    def test_pro_has_research_and_sequences_but_not_buyers_or_the_list_check(self):
        wb = self.bench(PRO)
        ck = wb._cockpit.leads
        self.assertFalse(ck._research_btn.isHidden())
        self.assertFalse(ck._table.isColumnHidden(_C_FIT))
        self.assertFalse(self.locked(self.open_tab(wb, "Sequences")))
        self.assertTrue(self.locked(self.open_tab(wb, "Find buyers")))
        self.assertFalse(ck._wanted(ck._b_moved))

    def test_enterprise_no_plan_and_an_older_server_lock_nothing(self):
        for plan in (ENTERPRISE, None):
            wb = self.bench(plan)
            ck = wb._cockpit.leads
            for name in ("Find buyers", "Sequences", "Deals"):
                self.assertFalse(self.locked(self.open_tab(wb, name)), (plan, name))
            self.assertFalse(ck._research_btn.isHidden())
            self.assertFalse(ck._table.isColumnHidden(_C_FIT))
            self.assertTrue(all(plan_gate.allows(p) for p in ("research", "sequences", "buyers", "list_check")))

    def test_the_persons_profile_offers_only_what_the_plan_has(self):
        def texts(plan):
            panel = PP.PersonPanel()            # built first, as the app does: the plan arrives afterwards
            self.bench(plan)
            row = _dos("Asha Rao", 80, email="asha@acme.com")
            row.opener = ""
            panel.show_person(PP.PersonView(row=row))
            words = [w.text() for kind in (QLabel, QAbstractButton) for w in panel.findChildren(kind)]   # links are buttons
            return panel, words

        panel, words = texts(STANDARD)
        self.assertTrue(panel._seq_btn.isHidden())
        self.assertNotIn("qualify", panel.enrich_boxes)
        self.assertNotIn("Check if they've moved…", words)
        self.assertNotIn("Match score", words)      # the fit score's own row; past research stays in the history
        self.assertTrue(any("is not part of your Standard plan" in w for w in words), words)
        panel, words = texts(ENTERPRISE)
        self.assertFalse(panel._seq_btn.isHidden())
        self.assertIn("qualify", panel.enrich_boxes)
        self.assertIn("Check if they've moved…", words)
        self.assertIn("Match score", words)

    def test_a_plan_raised_while_the_screen_is_open_unlocks_the_tab_on_it(self):
        wb = self.bench(STANDARD)
        ws = self.open_tab(wb, "Sequences")
        self.assertTrue(self.locked(ws))
        self.server.plan = PRO
        wb._on_credits(G.status())
        self.assertFalse(self.locked(ws))
        self.assertFalse(ws.leads._research_btn.isHidden())


if __name__ == "__main__":
    unittest.main()
