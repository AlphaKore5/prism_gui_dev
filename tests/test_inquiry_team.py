"""Inquiry: give an enquiry to a salesperson, and see "mine" (competitor gap G2, 23-Dec-2026).

Pactle, Setell, Streak and Gmelius assign leads. Pinned:

  · the team is typed once on Pipeline & wording (one name per line); "I am" must be one of them;
  · the assignment is the register's own "Assigned to" column: it survives a save/load of the shared file and a merge with rows added meanwhile;
  · a one-person business (no team) sees nothing new: no filter, no picker, no name on a card;
  · the board filter shows Everyone / My enquiries / Not given to anyone / one person, with counts;
  · the drawer's "Handled by" picker gives or takes back an enquiry; a name that is not on the team is ignored.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import board as BOARD  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import pipeline_setup as SETUP  # noqa: E402
from addons.inquiry import team as T  # noqa: E402
from test_inquiry_board import CASES, cfg_for, row  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


TEAM = {"members": ["Priya Shah", "Ketan Patel"], "me": "Priya Shah"}


def team_cfg(folder, team=None):
    cfg = cfg_for(folder)
    if team is not None:
        cfg["inquiry"]["team"] = team
    return cfg


def dialog_with(rows, team=None):
    folder = tempfile.mkdtemp()
    register.save([dict(r) for r in rows], mailflow.Paths(folder).register_csv)
    d = UI.InquiryDialog(team_cfg(folder, team))
    d.show_view("pipeline")
    return d, folder


def names_on_cards(dialog) -> list[str]:
    # board.cards is rebuilt on every refresh; findChildren would still list cards waiting for deleteLater.
    return sorted(dialog.board.cards)


def card_texts(dialog) -> str:
    return " ".join(w.text() for card in dialog.board.cards.values() for w in card.findChildren(QLabel))


class ThePeople(unittest.TestCase):
    def test_names_are_cleaned(self):
        self.assertEqual(T.clean_names("Priya Shah\n\n  ketan   patel \nPRIYA SHAH, Dev"), ["Priya Shah", "ketan patel", "Dev"])
        self.assertEqual(T.clean_names(None), [])
        self.assertEqual(len(T.clean_names("\n".join(f"P{i}" for i in range(80)))), T.TEAM_MAX)
        self.assertEqual(len(T.clean_names("x" * 200)[0]), T.NAME_MAX)

    def test_me_must_be_on_the_team(self):
        cfg = {"inquiry": {"team": {"members": ["Priya Shah"], "me": "someone else"}}}
        self.assertEqual(T.settings_of(cfg), {"members": ["Priya Shah"], "me": ""})
        cfg = {"inquiry": {"team": {"members": ["Priya Shah"], "me": "priya shah"}}}
        self.assertEqual(T.me(cfg), "Priya Shah")
        self.assertFalse(T.on({}))
        self.assertFalse(T.on({"inquiry": {"team": "garbage"}}))

    def test_assign_and_take_back(self):
        r = {}
        T.assign(r, "  Priya   Shah ")
        self.assertEqual(r[T.COLUMN], "Priya Shah")
        self.assertEqual(T.of(r), "Priya Shah")
        T.assign(r, "")
        self.assertNotIn(T.COLUMN, r)

    def test_filters(self):
        cfg = {"inquiry": {"team": TEAM}}
        mine, other, nobody = {T.COLUMN: "Priya Shah"}, {T.COLUMN: "Ketan Patel"}, {}
        self.assertTrue(all(T.matches(r, T.EVERYONE, cfg) for r in (mine, other, nobody)))
        self.assertEqual([T.matches(r, T.MINE, cfg) for r in (mine, other, nobody)], [True, False, False])
        self.assertEqual([T.matches(r, T.UNASSIGNED, cfg) for r in (mine, other, nobody)], [False, False, True])
        self.assertTrue(T.matches(other, "ketan patel", cfg))
        self.assertFalse(T.matches(mine, T.MINE, {"inquiry": {"team": {"members": ["Priya Shah"]}}}))   # no "me" set

    def test_counts(self):
        cfg = {"inquiry": {"team": TEAM}}
        rows = [{T.COLUMN: "Priya Shah"}, {T.COLUMN: "Priya Shah"}, {T.COLUMN: "Ketan Patel"}, {}]
        c = T.counts(rows, cfg)
        self.assertEqual((c[T.EVERYONE], c[T.UNASSIGNED], c["Priya Shah"], c["Ketan Patel"], c[T.MINE]), (4, 1, 2, 1, 2))


class TheRegisterKeepsIt(unittest.TestCase):
    """The column is one the engine does not list: it must still round-trip and merge."""

    def test_it_survives_save_and_load(self):
        path = os.path.join(tempfile.mkdtemp(), "register.csv")
        r = row(1, "New")
        T.assign(r, "Priya Shah")
        register.save([r, row(2, "New")], path)
        back = register.load(path)
        self.assertEqual([T.of(x) for x in back], ["Priya Shah", ""])

    def test_a_merge_with_rows_added_meanwhile_keeps_it(self):
        path = os.path.join(tempfile.mkdtemp(), "register.csv")
        mine = row(1, "New")
        register.save([mine], path)
        held = register.load(path)
        seen = register.row_keys(held)
        register.save([*register.load(path), row(2, "New")], path)       # a mail check adds a row meanwhile
        T.assign(held[0], "Ketan Patel")
        register.save_merged(held, path, seen)
        back = {x["Inquiry no"]: T.of(x) for x in register.load(path)}
        self.assertEqual(back, {"INQ/26-27/0001": "Ketan Patel", "INQ/26-27/0002": ""})

    def test_a_change_made_on_screen_is_applied_onto_a_changed_file(self):
        path = os.path.join(tempfile.mkdtemp(), "register.csv")
        register.save([row(1, "New")], path)
        rows = register.load(path)
        before = register.snapshot(rows)
        T.assign(rows[0], "Priya Shah")
        register.save_changes(rows, path, before)
        self.assertEqual(T.of(register.load(path)[0]), "Priya Shah")


class TheSetup(unittest.TestCase):
    def test_the_team_and_me_come_back_as_typed(self):
        dlg = SETUP.PipelineSetupDialog(team_cfg(tempfile.mkdtemp(), TEAM))
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.team(), TEAM)
        dlg.team_box.setPlainText("Priya Shah\nKetan Patel\nDev")
        dlg.me_box.setCurrentIndex(dlg.me_box.findData("Dev"))
        self.assertEqual(dlg.team(), {"members": ["Priya Shah", "Ketan Patel", "Dev"], "me": "Dev"})

    def test_removing_me_from_the_list_clears_me(self):
        dlg = SETUP.PipelineSetupDialog(team_cfg(tempfile.mkdtemp(), TEAM))
        self.addCleanup(dlg.deleteLater)
        dlg.team_box.setPlainText("Ketan Patel")
        self.assertEqual(dlg.team(), {"members": ["Ketan Patel"], "me": ""})

    def test_nobody_is_the_default(self):
        dlg = SETUP.PipelineSetupDialog(team_cfg(tempfile.mkdtemp()))
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.team(), {"members": [], "me": ""})

    def test_apply_stores_the_team(self):
        cfg = team_cfg(tempfile.mkdtemp())
        self.assertEqual(SETUP.apply(cfg, {}, None, TEAM)["inquiry"]["team"], TEAM)
        self.assertNotIn("team", SETUP.apply(cfg, {})["inquiry"])


class TheBoard(unittest.TestCase):
    def rows(self):
        a, b, c = row(1, "New"), row(2, "New"), row(3, "New")
        T.assign(a, "Priya Shah")
        T.assign(b, "Ketan Patel")
        return [a, b, c]

    def test_a_business_with_no_team_sees_nothing_new(self):
        d, _ = dialog_with(self.rows())
        self.assertTrue(d.board_who.isHidden())
        self.assertEqual(d.board.who, "")
        self.assertEqual(len(names_on_cards(d)), 3)
        self.assertNotIn("👤", card_texts(d))

    def test_the_filter_lists_everyone_me_nobody_and_each_person_with_counts(self):
        d, _ = dialog_with(self.rows(), TEAM)
        self.assertFalse(d.board_who.isHidden())
        labels = [d.board_who.itemText(i) for i in range(d.board_who.count())]
        self.assertEqual(labels, ["Everyone's enquiries", "My enquiries (1)", "Not given to anyone (1)",
                                  "Priya Shah (1)", "Ketan Patel (1)"])

    def test_my_enquiries_shows_mine_only(self):
        d, _ = dialog_with(self.rows(), TEAM)
        d.board_who.setCurrentIndex(d.board_who.findData(T.MINE))
        self.assertEqual(names_on_cards(d), ["INQ/26-27/0001"])
        d.board_who.setCurrentIndex(d.board_who.findData(T.UNASSIGNED))
        self.assertEqual(names_on_cards(d), ["INQ/26-27/0003"])
        d.board_who.setCurrentIndex(d.board_who.findData("Ketan Patel"))
        self.assertEqual(names_on_cards(d), ["INQ/26-27/0002"])
        d.board_who.setCurrentIndex(0)
        self.assertEqual(len(names_on_cards(d)), 3)

    def test_a_card_names_who_has_it(self):
        d, _ = dialog_with(self.rows(), TEAM)
        texts = card_texts(d)
        self.assertIn("👤 Priya Shah", texts)
        self.assertIn("👤 Ketan Patel", texts)

    def test_the_filter_survives_a_refresh(self):
        d, _ = dialog_with(self.rows(), TEAM)
        d.board_who.setCurrentIndex(d.board_who.findData("Ketan Patel"))
        d._refresh_register()
        self.assertEqual(d.board_who.currentData(), "Ketan Patel")
        self.assertEqual(names_on_cards(d), ["INQ/26-27/0002"])

    def test_saving_a_team_in_setup_shows_the_filter(self):
        d, _ = dialog_with(self.rows())
        with mock.patch.object(SETUP.PipelineSetupDialog, "exec", return_value=1), \
                mock.patch.object(SETUP.PipelineSetupDialog, "pipeline", return_value={}), \
                mock.patch.object(SETUP.PipelineSetupDialog, "team", return_value=TEAM):
            d._open_pipeline_setup()
        self.assertFalse(d.board_who.isHidden())
        self.assertEqual(T.members(d.cfg), TEAM["members"])


class TheDrawer(unittest.TestCase):
    def test_giving_and_taking_back(self):
        d, folder = dialog_with([row(1, "New")], TEAM)
        no = "INQ/26-27/0001"
        d._open_card(no)
        self.assertEqual(d.drawer.handled_by.currentData(), "")
        d.act_on(d._register_rows[0], "assign", name="Ketan Patel")
        self.assertEqual(T.of(register.load(mailflow.Paths(folder).register_csv)[0]), "Ketan Patel")
        self.assertEqual(T.of(d._register_rows[0]), "Ketan Patel")
        d.act_on(d._register_rows[0], "assign", name="")
        self.assertEqual(T.of(register.load(mailflow.Paths(folder).register_csv)[0]), "")

    def test_a_name_off_the_team_is_ignored(self):
        d, folder = dialog_with([row(1, "New")], TEAM)
        d.act_on(d._register_rows[0], "assign", name="Stranger")
        self.assertEqual(T.of(register.load(mailflow.Paths(folder).register_csv)[0]), "")

    def test_the_picker_only_exists_with_a_team(self):
        d, _ = dialog_with([row(1, "New")])
        d._open_card("INQ/26-27/0001")
        self.assertFalse(hasattr(d.drawer, "handled_by"))
        d2, _ = dialog_with([row(1, "New")], TEAM)
        d2._open_card("INQ/26-27/0001")
        self.assertEqual([d2.drawer.handled_by.itemData(i) for i in range(d2.drawer.handled_by.count())],
                         ["", "Priya Shah", "Ketan Patel"])

    def test_someone_removed_from_the_team_still_shows_on_their_enquiries(self):
        r = row(1, "New")
        T.assign(r, "Left The Firm")
        d, _ = dialog_with([r], TEAM)
        d._open_card("INQ/26-27/0001")
        self.assertEqual(d.drawer.handled_by.currentData(), "Left The Firm")

    def test_choosing_in_the_picker_gives_it(self):
        d, folder = dialog_with([row(1, "New")], TEAM)
        d._open_card("INQ/26-27/0001")
        box = d.drawer.handled_by
        box.setCurrentIndex(box.findData("Priya Shah"))
        box.activated.emit(box.currentIndex())
        self.assertEqual(T.of(register.load(mailflow.Paths(folder).register_csv)[0]), "Priya Shah")


if __name__ == "__main__":
    unittest.main()
