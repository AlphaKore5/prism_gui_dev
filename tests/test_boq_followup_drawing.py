"""A BOQ made with the drawing, and everything after it -- for General jobs.

Found 30 Nov 2026: weights asked for in KG came back "TO CONFIRM" and nothing
said so; the follow-up that filled them never saw the drawing again; and the
sample BOQ it was told to follow reached the model as six rows of its first
sheet. HVAC and ELV (CCTV) have their own rules and must not change."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication                # noqa: E402

from addons.boq.workers import CadPeekWorker              # noqa: E402
CadPeekWorker.start = lambda self: None     # the file peek is a real thread; not run in these tests
from addons.boq import answer_checks as AC                # noqa: E402
from addons.boq import dialog as BD                       # noqa: E402
from addons.boq import sample_reader as SR                # noqa: E402

_app = QApplication.instance() or QApplication([])

UNFILLED = """## INPUTS

| Name | Value | Unit | Note |
|---|---|---|---|
| pipe_kg_m | TO CONFIRM | kg/m | not stated |
| height_ft | 3 | ft | spec |

| Sr | Description | Qty | Wt/Pc (kg) | Total Wt (kg) |
|---|---|---|---|---|
| 1 | Columns | 4 | ={pipe_kg_m}*{height_ft} | ={height_ft}*4 |
| 2 | Table top | 3 | TO CONFIRM | **TO CONFIRM** |
| 3 | Hinges | 12 | – | – |
"""

FILLED = """| Sr | Description | Qty | Total Wt (kg) |
|---|---|---|---|
| 1 | Columns | 4 | ={height_ft}*4 |
| 2 | Table top | 3 | 18.7 |
| 3 | Hinges | 12 | – |
"""


class WeightsThatWereAskedForAreChecked(unittest.TestCase):
    def test_unfilled_cells_and_formulas_resting_on_a_blank_input_are_found(self):
        self.assertEqual(AC.weight_gaps(UNFILLED), (["Columns", "Table top"], True))

    def test_a_filled_table_and_a_dash_are_not_gaps(self):
        self.assertEqual(AC.weight_gaps(FILLED), ([], True))

    def test_no_weight_column_at_all_is_reported(self):
        self.assertEqual(AC.weight_gaps("| Sr | Description | Qty |\n|---|---|---|\n| 1 | Columns | 4 |"),
                         ([], False))

    def test_what_counts_as_asking_for_weights(self):
        for text in ("give the raw material in KG", "rebar weight for the slab",
                     "furniture BOQ with weights", "raw materials list"):
            self.assertTrue(AC.asks_for_weight(text), text)
        for text in ("cable lengths for CCTV", "count the sprinklers", ""):
            self.assertFalse(AC.asks_for_weight(text), text)


class _Base(unittest.TestCase):
    def setUp(self):
        self.d = BD.BoqDialog({"api_key": "k", "openrouter_api_key": "sk-or-test"},
                              [], None, mode="boq")
        folder = tempfile.mkdtemp()
        self.drawing = os.path.join(folder, "drawing.pdf")
        with open(self.drawing, "wb") as f:
            f.write(b"%PDF-1.4\n% test\n")
        self.d.cad_path = self.drawing
        self.d.writer_combo.setCurrentText("Prism Agent Claude")

    def send(self, note, verify=False):
        worker = mock.Mock()
        with mock.patch.object(BD, "OpenRouterWriteWorker", return_value=worker) as made:
            self.d._send_followup(note, [BD.CB.files.attach(self.drawing)] if verify else [],
                                  verify=verify)
        return made.call_args.args[1], made.call_args.kwargs["attachments"]


class TheDrawingGoesAgainOnceItHasGone(_Base):
    def test_a_follow_up_after_make_with_drawing_sends_the_drawing(self):
        _prompt, first = self.send(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT, verify=True)
        self.assertEqual(first[0]["kind"], "pdf")
        self.d._raw_result = FILLED
        prompt, again = self.send("make the legs longer")
        self.assertEqual([a["name"] for a in again], ["drawing.pdf"])
        self.assertEqual(again[0]["b64"], first[0]["b64"])
        self.assertIn("The drawing is attached again", prompt)
        self.assertIn("make the legs longer", prompt)

    def test_a_drawing_that_never_went_is_not_sent_by_a_follow_up(self):
        prompt, attachments = self.send("make the legs longer")
        self.assertIsNone(attachments)
        self.assertNotIn("attached again", prompt)

    def test_a_different_drawing_added_later_is_not_sent_by_a_follow_up(self):
        self.send(BD.VERIFY_PROMPT, verify=True)
        other = os.path.join(os.path.dirname(self.drawing), "other.pdf")
        with open(other, "wb") as f:
            f.write(b"%PDF-1.4\n")
        self.d.cad_path = other
        _prompt, attachments = self.send("make the legs longer")
        self.assertIsNone(attachments)

    def test_a_job_reopened_from_history_remembers_it(self):
        for boq, answers, sent in (
                ({"drawing_sent": True}, {}, True),
                ({"drawing_sent": False}, {"recheck": ["x"]}, False),
                ({}, {"recheck": ["x"]}, True),          # saved before it was recorded
                ({}, {"format": ["x"]}, False)):
            with mock.patch.object(self.d, "_offer_followup"):
                self.d._resume_from_history(
                    {"query": "rack", "last_text": "BOQ", "responses": answers,
                     "boq": {"source": self.drawing, **boq}})
            self.assertEqual(self.d._drawing_was_sent(), sent, (boq, answers))


class TheWeightRuleAndTheWarning(_Base):
    def test_the_rule_is_added_only_when_weights_are_asked_for(self):
        for ask in ("give raw material in KG", "steel weight for the shed",
                    "packing cartons with gross weight"):
            self.d.ask.set_text(ask)
            prompt, _ = self.send(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT, verify=True)
            self.assertIn(BD._GENERAL_WEIGHTS, prompt, ask)     # the short rules' own line
            self.d._raw_result = "x"
            later, _ = self.send("change one thing")             # a follow-up: the full note
            self.assertIn(BD._CALCULATE_NOTE, later, ask)
        self.d.ask.set_text("quantities for the false ceiling")
        prompt, _ = self.send(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT, verify=True)
        self.assertNotIn("WEIGHTS.", prompt)
        self.assertNotIn(BD._GENERAL_WEIGHTS, prompt)

    def test_the_new_wording_belongs_to_no_one_industry(self):
        text = (BD._CALCULATE_NOTE + BD.FOLLOWUP_DRAWING_NOTE + BD.FILL_WEIGHTS_PROMPT
                + BD._DRAFT_NOTE + BD._PLAIN_NUMBERS + BD.GENERAL_DRAWING_PROMPT).lower()
        for word in ("sheet", "plate", "pipe", "tube", "rack", "trolley", "caster",
                     "stainless", "ss304", "mm", "feet", "ft"):
            self.assertNotRegex(text, rf"\b{word}s?\b")

    def test_an_answer_with_missing_weights_warns_and_offers_the_fix(self):
        self.d.ask.set_text("give raw material in KG")
        self.d._followup_agent, self.d._followup_stage = "Prism Agent Claude", "recheck"
        with mock.patch("dialogs.followup_dialog.FollowupDialog") as window:
            window.return_value.submitted.return_value = False
            self.d._on_followed_up({"recheck": [UNFILLED]}, {})
        self.assertFalse(self.d.fix_bar.isHidden())
        self.assertIn("2 line(s)", self.d.fix_text.text())
        self.assertIn("weights", [a[0] for a in window.call_args.kwargs["quick_actions"]])
        with mock.patch.object(self.d, "_send_followup") as sent:
            self.d._do_fix()
        sent.assert_called_once_with(BD.FILL_WEIGHTS_PROMPT, [], verify=False)

    def test_no_warning_when_filled_or_never_asked(self):
        for ask, answer in (("raw material in KG", FILLED), ("count the cameras", UNFILLED)):
            self.d.ask.set_text(ask)
            self.d._clear_fix()
            self.d._check_weights(answer)
            self.assertTrue(self.d.fix_bar.isHidden(), ask)
            self.assertEqual(self.d._weight_gaps, [])


class HvacAndElvAreLeftAsTheyWere(_Base):
    """Every way a job can say it is HVAC or CCTV/ELV."""
    ASK = "give raw material weights in KG"

    def jobs(self):
        def card(name):
            self.d.industry_combo.setCurrentText(name)

        def reopened():
            self.d._past_industry = "ELV"

        def own_industry():
            self.d._custom = {"name": "CCTV installers"}

        yield "HVAC card", lambda: card("HVAC"), self.ASK
        yield "ELV card", lambda: card("ELV"), self.ASK
        yield "reopened from History", reopened, self.ASK
        yield "own industry", own_industry, self.ASK
        yield "words: CCTV", lambda: None, "CCTV cabling, " + self.ASK
        yield "words: HVAC", lambda: None, "HVAC ducting, " + self.ASK

    def test_nothing_new_reaches_the_ai_and_no_warning_appears(self):
        for name, choose, ask in self.jobs():
            with self.subTest(name):
                self.setUp()
                choose()
                self.d.ask.set_text(ask)
                self.assertFalse(self.d._general_job())
                self.d.templates = [BD.CB.files.attach(sample_file(self.drawing))]
                first, drawing = self.send(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT,
                                           verify=True)
                self.assertEqual(drawing[0]["name"], "drawing.pdf")    # as before
                self.d._raw_result = UNFILLED
                later, again = self.send("change the quantities")
                self.assertIsNone(again)
                for prompt in (first, later):
                    self.assertNotIn("WEIGHTS.", prompt)
                    self.assertNotIn("FIRST DRAFT", prompt)
                    self.assertNotIn("WRITE FINISHED NUMBERS", prompt)
                    self.assertNotIn("attached again", prompt)
                    self.assertNotIn("### Sheet:", prompt)          # the digest, as before
                self.d._check_weights(UNFILLED)
                self.assertTrue(self.d.fix_bar.isHidden())
                self.assertEqual(self.d._weight_gaps, [])

    def test_a_general_drawing_job_is_asked_for_a_draft_with_figures(self):
        prompt, _ = self.send(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT, verify=True)
        self.assertTrue(prompt.startswith(BD.GENERAL_DRAWING_PROMPT))
        self.assertNotIn(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT, prompt)
        self.assertNotIn("FIRST DRAFT", prompt)          # said once, in the short rules
        again, _ = self.send("change one thing")
        self.assertIn(BD._DRAFT_NOTE, again)
        self.d._drawing_sent = ""
        typed, _ = self.send("change one thing")
        self.assertNotIn("FIRST DRAFT", typed)         # nothing to work it out from

    def test_general_and_other_industries_are_general(self):
        for ask in ("furniture BOQ", "civil work for a shed", "delivery of 12 valves"):
            self.d.ask.set_text(ask)
            self.assertTrue(self.d._general_job(), ask)


def sample_file(beside: str) -> str:
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.title = "Summary"
    wb.active.append(["Item", "Weight"])
    parts = wb.create_sheet("Detail")
    for n in range(80):
        parts.append([n, f"item {n}", 2.417])
    parts.append(["total", "=SUM(C1:C80)"])
    path = os.path.join(os.path.dirname(beside), "sample.xlsx")
    wb.save(path)
    return path


class TheWholeSampleReachesTheWriter(_Base):
    def sample(self):
        return sample_file(self.drawing)

    def test_every_sheet_and_row_is_in_the_prompt(self):
        self.d.templates = [BD.CB.files.attach(self.sample())]
        prompt, _ = self.send("follow the sample")
        self.assertIn("### Sheet: Detail", prompt)
        self.assertIn("79 | item 79 | 2.417", prompt)
        self.assertIn("=SUM(C1:C80)", prompt)       # no saved result: the formula

    def test_a_long_sample_is_cut_but_no_sheet_is_dropped(self):
        text, cut = SR.full_text(self.sample(), room=300)
        self.assertTrue(cut)
        self.assertLess(len(text), 450)
        self.assertIn("### Sheet: Summary", text)
        self.assertIn("### Sheet: Detail", text)

    def test_prisms_own_last_file_and_unreadable_files_keep_their_digest(self):
        own = self.sample()
        att = BD.CB.files.attach(own)
        self.assertEqual(SR.with_full_sheets([att], skip=own), [att])
        broken = os.path.join(os.path.dirname(self.drawing), "broken.xlsx")
        with open(broken, "wb") as f:
            f.write(b"not a workbook")
        att = BD.CB.files.attach(broken)
        self.assertEqual(SR.with_full_sheets([att]), [att])


if __name__ == "__main__":
    unittest.main()
