"""Select all in the List view (5-Dec-2026): the list is the default People view, and selecting everyone meant going to
the Table for its header box ("I need to go to table view to do that"). The list has the same box and the same Bulk
Selection menu now, and the two views agree on who is ticked.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge  # noqa: F401,E402
from prospector.models import Dossier, Lead  # noqa: E402
from addons.leads import cockpit as CK  # noqa: E402

_app = QApplication.instance() or QApplication([])


def _dos(name):
    lead = Lead(name=name, title="Founder", company=name + " Works", email="", fit_score=50)
    lead.extra = {}
    return Dossier(lead=lead, verdict="warm", score=50, signal_status="none", opener="")


class SelectAllInTheList(unittest.TestCase):
    def setUp(self):
        self.c = CK.LeadsCockpit()
        self.addCleanup(self.c.deleteLater)
        self.c.set_dossiers([_dos("A"), _dos("B"), _dos("C")])
        self.assertEqual(self.c._view, "cards")                     # the list is the default

    def test_the_box_ticks_everyone_on_the_page_and_clears_them(self):
        self.c._list_all.click()
        self.assertEqual(len(self.c.selected()), 3)
        self.assertTrue(self.c._list_all.isChecked())
        self.assertTrue(all(r.check.isChecked() for r in self.c._grid.rows()))
        self.c._list_all.click()
        self.assertEqual(self.c.selected(), [])
        self.assertFalse(self.c._list_all.isChecked())

    def test_the_box_follows_ticks_made_on_the_rows(self):
        for r in self.c._grid.rows():
            r.check.setChecked(True)
        self.assertTrue(self.c._list_all.isChecked())
        self.c._grid.rows()[0].check.setChecked(False)
        self.assertFalse(self.c._list_all.isChecked())

    def test_select_opens_the_bulk_selection_menu(self):
        self.c._list_select.click()
        self.assertTrue(self.c._bulk_select.isVisible())
        self.c._bulk_select.hide()


if __name__ == "__main__":
    unittest.main()
