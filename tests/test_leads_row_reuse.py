"""A click on the Leads lists keeps the row widgets and changes their words; a kept row still acts on the person it
now shows."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from prospector.models import Dossier, Lead  # noqa: E402
from addons.leads import cockpit as CK, result_rows as RR  # noqa: E402


def people(prefix, n=3, **extra):
    return [Dossier(lead=Lead(name="%s %d" % (prefix, i), company="Acme %d" % i, title="Head", **extra))
            for i in range(n)]


class TheListKeepsItsRows(unittest.TestCase):
    def setUp(self):
        self.c = CK.LeadsCockpit()
        self.addCleanup(self.c.deleteLater)
        self.c._view = "cards"
        self.c.set_dossiers(people("Ana", email="a@acme.example", phone="+91 98000 00000"))

    def rows(self):
        return self.c._grid.rows()

    def test_another_page_of_the_same_shape_reuses_the_widgets_with_the_new_words(self):
        before = list(self.rows())
        self.c.set_dossiers(people("Bina", email="b@acme.example", phone="+91 98111 11111"))
        self.assertEqual([id(r) for r in self.rows()], [id(r) for r in before])
        self.assertEqual([r.name.full_text() for r in self.rows()], ["Bina 0", "Bina 1", "Bina 2"])
        self.assertIn("b@acme.example", self.rows()[0].subline.full_text())
        self.assertEqual(self.rows()[0].face.text(), "B0"[:1])

    def test_a_reused_rows_button_acts_on_who_it_shows_now(self):
        self.c.set_dossiers(people("Ana"))                       # no address: each row offers Find email
        asked = []
        self.c.emailsRequested.connect(asked.extend)
        self.c.set_dossiers(people("Bina"))
        row = self.rows()[1]
        next(b for b, a in zip(row.buttons, row.spec.actions) if a[0] == CK.FIND_EMAIL).click()
        self.assertEqual([d.lead.name for d in asked], [row.spec.name])

    def test_a_row_of_another_shape_is_built_anew_and_spare_rows_go(self):
        before = list(self.rows())
        self.c.set_dossiers(people("Cara", 1))                   # no e-mail: another set of buttons
        self.assertEqual(len(self.rows()), 1)
        self.assertNotIn(id(self.rows()[0]), [id(r) for r in before])

    def test_a_row_being_pressed_is_not_given_to_someone_else(self):
        first = self.rows()[0]
        first.buttons[0].setDown(True)
        self.c.set_dossiers(people("Dev", email="d@acme.example", phone="+91 98222 22222"))
        self.assertNotIn(id(first), [id(r) for r in self.rows()])

    def test_the_tick_boxes_follow_the_reused_rows(self):
        self.c.set_dossiers(people("Esha", email="e@acme.example", phone="+91 98333 33333"))
        self.assertEqual(sorted(self.c._card_cbs), [0, 1, 2])
        self.assertEqual([self.c._card_cbs[r.key] is r.check for r in self.rows()], [True] * 3)


if __name__ == "__main__":
    unittest.main()
