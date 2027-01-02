"""Prism Today, stage 10: a drawing that came with a mail becomes a sheet
waiting for a yes.

The drawings are real files made here and measured by the real engine. No mail
server: the one place a sheet leaves from is replaced.
"""
from __future__ import annotations

import os
import sys
import unittest
import zipfile
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

import ezdxf  # noqa: E402

from test_today_send import Post, _World  # noqa: E402  (makes the QApplication)

import core_bridge as CB  # noqa: E402
from addons.boq.agent import AGENT as BOQ  # noqa: E402
from addons.gerber.agent import AGENT as GERBER, unpack  # noqa: E402
from addons.inquiry.agent import AGENT as INQUIRY  # noqa: E402
from addons.step.agent import AGENT as STEP  # noqa: E402
from agentkit import drafts as D  # noqa: E402
from agentkit.contracts import Mode, NotSent  # noqa: E402
from agentkit.rules import Verdict  # noqa: E402
from widgets import today_drawings  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

ENQUIRY = "INQ-0146"          # Kiran Pumps, not quoted yet


def floor_plan(path: str, units: int = 6, wall: float = 10.0) -> None:
    """A room: walls on one layer, two doors."""
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = units          # 6: metres. 0: the file does not say.
    space = doc.modelspace()
    doc.blocks.new("DOOR-900").add_line((0, 0), (0.9, 0))
    space.add_line((0, 0), (wall, 0), dxfattribs={"layer": "WALLS"})
    space.add_blockref("DOOR-900", (2, 0))
    space.add_blockref("DOOR-900", (6, 0))
    doc.saveas(path)


class _Drawings(_World):
    def setUp(self):
        super().setUp()
        self.cfg["inquiry"]["rate_list"] = ""          # every rate is asked for
        self.where = CB.get_mailflow().Paths(self.cfg["inquiry"]["folder"]).folder_for(ENQUIRY)
        os.makedirs(self.where, exist_ok=True)
        self.sheet_post = Post()
        patch = mock.patch.object(today_drawings, "deliver", self.sheet_post)
        patch.start()
        self.addCleanup(patch.stop)

    def arrives(self, name="site.dxf", **drawing) -> str:
        path = os.path.join(self.where, name)
        floor_plan(path, **drawing)
        return path

    def measure(self, agent=BOQ) -> list:
        arrived = INQUIRY.arrived_files(self.cfg)
        return [agent.make(self.cfg, key, files) for key, files in agent.to_make(self.cfg, arrived)]

    def tell(self, value: str) -> None:
        BOQ.answer(self.cfg, BOQ.questions(self.cfg)[0], value)

    def price_everything(self) -> D.Draft:
        self.measure()
        while BOQ.questions(self.cfg):
            self.tell("100")
            self.measure()
        return D.Drafts(self.cfg["inquiry"]["folder"]).all("boq")[0]


class Measuring(_Drawings):
    def test_a_drawing_becomes_a_sheet_that_asks_for_what_it_lacks(self):
        self.arrives()
        [draft] = self.measure()
        self.assertEqual((draft.state, draft.who), (D.CHECK, "Kiran Pumps"))
        self.assertTrue(os.path.exists(draft.sheet))
        asked = [q.text for q in BOQ.questions(self.cfg)]
        self.assertTrue(any("WALLS" in a for a in asked), asked)
        self.assertTrue(any("DOOR-900" in a for a in asked), asked)
        self.assertEqual(BOQ.proposals(self.cfg, date.today()), [], "a line with no price is never sent")

    def test_the_same_drawing_is_measured_once(self):
        self.arrives()
        self.measure()
        self.assertEqual(self.measure(), [])

    def test_once_every_rate_is_told_it_waits_for_a_yes(self):
        self.arrives()
        draft = self.price_everything()
        self.assertEqual(draft.state, D.READY, draft.problems)
        [offer] = BOQ.proposals(self.cfg, date.today())
        self.assertEqual(offer.to, "purchase@kiranpumps.example")
        # 10 m of wall and two doors at Rs. 100, plus 18% GST
        self.assertEqual(str(offer.action.amount), "1416.00")
        self.assertEqual(self.sheet_post.sent, [], "nothing leaves without Send")

    def test_skip_leaves_a_line_out_for_good(self):
        self.arrives()
        self.measure()
        self.tell("skip")
        [again] = self.measure()
        self.assertEqual(len(again.asks), 1)
        self.assertEqual(len(BOQ.known(self.cfg)), 1)

    def test_a_drawing_that_does_not_say_its_unit_is_asked_about(self):
        self.arrives(units=0, wall=10000)
        [draft] = self.measure()
        self.assertEqual(draft.sheet, "", "no figures until the unit is known")
        [question] = BOQ.questions(self.cfg)
        with self.assertRaises(ValueError):
            BOQ.answer(self.cfg, question, "bananas")
        BOQ.answer(self.cfg, question, "mm")
        [again] = self.measure()
        self.assertTrue(os.path.exists(again.sheet))

    def test_a_revised_drawing_replaces_the_old_sheet_without_writing_over_it(self):
        self.arrives()
        [first] = self.measure()
        self.arrives(wall=250.0)
        os.utime(os.path.join(self.where, "site.dxf"), (1, 1))
        [second] = self.measure()
        self.assertNotEqual(first.sheet, second.sheet)
        self.assertTrue(os.path.exists(first.sheet))
        self.assertEqual(len(D.Drafts(self.cfg["inquiry"]["folder"]).all("boq")), 1)

    def test_a_file_that_cannot_be_read_is_said_once(self):
        with open(os.path.join(self.where, "broken.dxf"), "w") as f:
            f.write("this is not a drawing")
        [draft] = self.measure()
        self.assertIn(draft.state, (D.FAILED, D.CHECK))
        self.assertEqual(self.measure(), [])
        self.assertEqual(len(BOQ.page(self.cfg, "boq", date.today()).needs), 1)

    def test_an_enquiry_already_quoted_is_left_alone(self):
        self.arrives()
        self.change_row(ENQUIRY, Status=CB.get_register().QUOTED)
        self.assertEqual(self.measure(), [])


class Sending(_Drawings):
    def setUp(self):
        super().setUp()
        self.arrives()
        self.draft = self.price_everything()
        [self.offer] = BOQ.proposals(self.cfg, date.today())

    def send(self):
        job = BOQ.jobs[self.offer.action.job]
        return self.desk.send(self.offer, job, lambda a: BOQ.run(self.cfg, a))

    def test_send_goes_once_with_the_sheet(self):
        self.assertTrue(self.send().sent)
        [mail] = self.sheet_post.sent
        self.assertEqual(mail["files"], [self.draft.sheet])
        self.assertEqual(BOQ.proposals(self.cfg, date.today()), [])
        self.send()
        self.assertEqual(len(self.sheet_post.sent), 1)

    def test_a_sent_sheet_is_the_quotation_for_that_enquiry(self):
        self.send()
        row = self.row(ENQUIRY)
        self.assertEqual((row["Status"], row["Quotation no"]), (CB.get_register().QUOTED, "BOQ-" + ENQUIRY))
        self.assertEqual(str(float(row["Quotation value"].replace(",", ""))), str(float(self.draft.total)))
        waiting = [line.record for line in INQUIRY.page(self.cfg, "quotes", date.today()).needs]
        self.assertNotIn("inquiry:" + ENQUIRY, waiting)

    def test_it_can_never_be_set_to_go_by_itself(self):
        self.desk.set_mode("boq.send", Mode.JUST_DO)
        decision = self.desk.would(self.offer, BOQ.jobs["boq.send"], licensed=True, missing=(), new_recipients=())
        self.assertIs(decision.verdict, Verdict.ASK)

    def test_nothing_goes_if_the_enquiry_has_moved_on(self):
        self.change_row(ENQUIRY, Status=CB.get_register().QUOTED)
        with self.assertRaises(NotSent):
            BOQ.run(self.cfg, self.offer.action)
        self.assertEqual(self.sheet_post.sent, [])


class OtherDrawings(_Drawings):
    def test_a_zip_of_board_files_is_a_board_and_its_names_cannot_escape(self):
        path = os.path.join(self.where, "board.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("../../outside.gtl", "G04 copper*")
            z.writestr("notes.docx", "no")
        self.assertTrue(GERBER.wants(path))
        into = os.path.join(self.folder, "unpacked")
        os.makedirs(into)
        self.assertEqual([os.path.relpath(p, into) for p in unpack(path, into)], ["outside.gtl"])

    def test_a_zip_of_anything_else_is_not(self):
        path = os.path.join(self.where, "photos.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("a.jpg", "x")
        self.assertFalse(GERBER.wants(path))

    def test_a_board_outline_is_measured(self):
        outline = ("%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.100000*%\nD10*\nX0Y0D02*\nX50000000Y0D01*\n"
                   "X50000000Y30000000D01*\nX0Y30000000D01*\nX0Y0D01*\nM02*\n")
        with open(os.path.join(self.where, "board.gko"), "w") as f:
            f.write(outline)
        [draft] = self.measure(GERBER)
        self.assertEqual(draft.state, D.CHECK, draft.problems)
        self.assertIn("50.0 x 30.0 mm", draft.summary)
        self.assertTrue(os.path.exists(draft.sheet))
        self.assertEqual(GERBER.proposals(self.cfg, date.today()), [])

    @unittest.skipUnless(CB.get_stepfile().available()[0], "cadquery is not installed")
    def test_a_3d_part_is_measured(self):
        import cadquery
        cadquery.exporters.export(cadquery.Workplane().box(40, 30, 5), os.path.join(self.where, "plate.step"))
        [draft] = self.measure(STEP)
        self.assertEqual(draft.state, D.CHECK, draft.problems)
        self.assertEqual(draft.summary, "1 part measured")
        self.assertTrue(os.path.exists(draft.sheet))


class OnTheScreen(_Drawings):
    def setUp(self):
        super().setUp()
        self.panel = TodayPanel(self.cfg, owns=lambda feature: True, desk=self.desk)
        self.panel._start = lambda worker: worker.run()
        self.opened = []
        self.panel._open = self.opened.append
        self.addCleanup(self.panel.deleteLater)

    def answer(self, value: str):
        key, card = next((k, c) for k, c in self.panel.asking.items() if k.startswith("boq:"))
        card.box.setText(value)
        card.save.click()

    def test_the_whole_way_from_mail_to_send(self):
        self.arrives()
        self.panel.look_for_drawings()
        self.panel.show_page("boq")
        self.answer("450")
        self.answer("3500")
        [(addon, agent, item)] = self.panel.ready("boq")
        self.assertEqual(addon.key, "boq")
        self.panel.send(addon, agent, item.proposal)
        self.assertEqual(len(self.sheet_post.sent), 1)

    def test_a_record_opens_its_sheet_and_can_be_put_away(self):
        self.arrives()
        self.panel.look_for_drawings()
        self.panel.refresh()
        record = next(r for r in self.panel._records.values() if r.id.startswith("draft:"))
        self.panel.show_record(record.id)
        self.panel.sheet_button.click()
        self.assertEqual(self.opened, [record.file])
        self.panel.dismiss_button.click()
        self.assertNotIn(record.id, self.panel._records)
        self.panel.look_for_drawings()
        self.assertEqual(BOQ.page(self.cfg, "boq", date.today()).rows, ())

    def test_a_redraw_never_wipes_a_half_typed_answer(self):
        self.arrives()
        self.panel.look_for_drawings()
        self.panel.show_page("boq")
        card = next(c for k, c in self.panel.asking.items() if k.startswith("boq:"))
        card.box.setText("4")
        self.panel._redraw_quietly()
        self.assertIs(self.panel.asking[card.question.key], card)


if __name__ == "__main__":
    unittest.main()
