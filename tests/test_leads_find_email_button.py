"""Find email in place of "No email" (the owner, 5-Dec-2026): his team read the orange "No email" tag as
something wrong. A person with no address now offers the next step instead — a "Find email" button in the
table's Status cell and on the list row — and the person panel drops the tag (its "Find their e-mail…" link
stays). A press runs Find e-mails for that one person, with the same credits question as the bulk button.
The Email status filter still says "No email": it names a state to filter on, not a tag on a row.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt                                  # noqa: E402
from PySide6.QtWidgets import QApplication                     # noqa: E402

import core_bridge  # noqa: F401,E402  (puts prism_terminal/core on sys.path)
from prospector.models import Dossier, Lead                    # noqa: E402
from addons.leads import cockpit as CK                         # noqa: E402

_app = QApplication.instance() or QApplication([])


def _dos(name, email="", check=""):
    lead = Lead(name=name, title="Founder", company="Acme", email=email, fit_score=70)
    lead.extra = {"email_check": check} if check else {}
    return Dossier(lead=lead, verdict="warm", score=70, signal_status="none", opener="")


def _row_of(cockpit, dos) -> int:
    for r in range(cockpit._table.rowCount()):
        if cockpit._dossier_at(r) is dos:
            return r
    raise AssertionError("row not found")


class TheTable(unittest.TestCase):
    def setUp(self):
        self.c = CK.LeadsCockpit()
        self.none, self.good = _dos("Nobody"), _dos("Kunyi", "k@x.com", "valid")
        self.c.set_dossiers([self.none, self.good])
        self.asked = []
        self.c.emailsRequested.connect(self.asked.append)

    def test_no_address_shows_find_email_not_no_email(self):
        it = self.c._table.item(_row_of(self.c, self.none), CK._C_STATUS)
        self.assertEqual(it.text(), CK.FIND_EMAIL)
        self.assertEqual(it.data(Qt.UserRole), CK.FIND_EMAIL)
        self.assertEqual(self.c._table.item(_row_of(self.c, self.good), CK._C_STATUS).text(), "Verified")

    def test_pressing_it_finds_that_one_persons_email(self):
        self.c._on_cell_clicked(_row_of(self.c, self.none), CK._C_STATUS)
        self.assertEqual(self.asked, [[self.none]])

    def test_the_mouse_over_it_shows_a_hand_like_any_button(self):
        # 5-Dec-2026: "it's not clickable" -- it was, but nothing said so.
        t = self.c._table
        t._hover(_row_of(self.c, self.none), CK._C_STATUS)
        self.assertEqual(t.viewport().cursor().shape(), Qt.PointingHandCursor)
        t._hover(_row_of(self.c, self.good), CK._C_STATUS)              # "Verified" is a finding, not a button
        self.assertNotEqual(t.viewport().cursor().shape(), Qt.PointingHandCursor)

    def test_only_the_button_asks(self):
        self.c._on_cell_clicked(_row_of(self.c, self.none), CK._C_LEAD)          # another column of that row
        self.c._on_cell_clicked(_row_of(self.c, self.good), CK._C_STATUS)        # a verified address
        self.assertEqual(self.asked, [])


class AnUnverifiedAddress(unittest.TestCase):
    # 5-Dec-2026: "it shows unverified -- that shouldn't be shown". The address is shown; no tag; the filter keeps it.
    def test_shows_no_tag_in_the_table_or_the_list(self):
        c = CK.LeadsCockpit()
        guess = _dos("Vaibhav", "v@x.com", "")
        c.set_dossiers([guess])
        self.assertEqual(CK.status_of(guess), "Unverified")                   # what the filter reads is unchanged
        self.assertEqual(c._table.item(_row_of(c, guess), CK._C_STATUS).text(), "")
        self.assertNotIn("Unverified", [p.text() for p in c._grid.rows()[0].pills])
        self.assertNotIn(CK.FIND_EMAIL, [b.text() for b in c._grid.rows()[0].buttons])


class TheListRow(unittest.TestCase):
    def test_no_address_has_no_tag_and_offers_find_email(self):
        c = CK.LeadsCockpit()
        none = _dos("Nobody")
        c.set_dossiers([none])
        row = c._grid.rows()[0]
        self.assertNotIn("No email", [p.text() for p in row.pills])
        [button] = [b for b in row.buttons if b.text() == CK.FIND_EMAIL]
        asked = []
        c.emailsRequested.connect(asked.append)
        button.click()
        self.assertEqual(asked, [[none]])

    def test_a_found_address_keeps_its_tag_and_no_button(self):
        c = CK.LeadsCockpit()
        c.set_dossiers([_dos("Kunyi", "k@x.com", "valid")])
        row = c._grid.rows()[0]
        self.assertIn("Verified", [p.text() for p in row.pills])
        self.assertNotIn(CK.FIND_EMAIL, [b.text() for b in row.buttons])


if __name__ == "__main__":
    unittest.main()
