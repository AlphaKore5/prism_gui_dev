"""General BOQ jobs, 30 Nov 2026: the write-up goes under a role the server
lets think first, the cutting allowance is said once from a box, and a drawing
job gets one short set of rules. HVAC and ELV keep everything as it was."""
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
CadPeekWorker.start = lambda self: None
from addons.boq import dialog as BD                       # noqa: E402
from addons.boq import openrouter_writer as W             # noqa: E402

_app = QApplication.instance() or QApplication([])


class TheRole(unittest.TestCase):
    def call(self, agent, general, side_effect=None):
        seen = []

        def chat(*a, **k):
            seen.append(k["role"])
            if side_effect:
                return side_effect(k["role"])
            return "| A | 1 |"

        with mock.patch.object(W.CB.ai_client, "active", return_value=True), \
                mock.patch.object(W.CB.openrouter, "openrouter_chat", side_effect=chat):
            text = W.write(agent, "p", "k", general=general)
        return text, seen

    def test_general_claude_jobs_use_the_thinking_role_others_do_not(self):
        self.assertEqual(self.call("Prism Agent Claude", True)[1], [W.GENERAL_ROLE])
        self.assertEqual(self.call("Prism Agent Claude", False)[1], ["boq.agent_a"])
        self.assertEqual(self.call("Prism Agent Deep", True)[1], ["boq.agent_b"])

    def test_a_server_without_the_role_yet_gets_the_old_one(self):
        def refuse(role):
            if role == W.GENERAL_ROLE:
                raise W.CB.ai_client.AiError("INVALID_REQUEST", "x", {"role": role}, 400)
            return "done"

        text, seen = self.call("Prism Agent Claude", True, refuse)
        self.assertEqual((text, seen[-1]), ("done", "boq.agent_a"))

    def test_any_other_refusal_is_not_hidden(self):
        def refuse(role):
            raise W.CB.ai_client.AiError("INSUFFICIENT_CREDITS", "no credits", {}, 402)

        with self.assertRaises(W.CB.ai_client.AiError):
            self.call("Prism Agent Claude", True, refuse)


class _Window(unittest.TestCase):
    def setUp(self):
        self.d = BD.BoqDialog({"api_key": "k", "openrouter_api_key": "sk-or-test"}, [], None,
                              mode="boq")
        drawing = os.path.join(tempfile.mkdtemp(), "drawing.pdf")
        with open(drawing, "wb") as f:
            f.write(b"%PDF-1.4\n")
        self.d.cad_path = drawing
        self.d.writer_combo.setCurrentText("Prism Agent Claude")

    def make(self):
        with mock.patch.object(BD, "OpenRouterWriteWorker", return_value=mock.Mock()) as w:
            self.d._send_followup(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT,
                                  [BD.CB.files.attach(self.d.cad_path)], verify=True)
        return w.call_args.args[1], w.call_args.kwargs["general"]


class GeneralAndTheTradesWithTheirOwnRules(_Window):
    def test_general_gets_the_role_the_box_and_the_short_rules(self):
        self.d.allowance_box.setValue(100)
        self.d.ask.set_text("locker BOQ, weights in KG, and add scrap")
        prompt, general = self.make()
        self.assertTrue(general)
        self.assertFalse(self.d.allowance_row.isHidden())
        self.assertTrue(prompt.startswith(BD.GENERAL_DRAWING_PROMPT))
        self.assertIn("CUTTING ALLOWANCE: 100 mm", prompt)
        self.assertNotIn("SCRAP/WASTAGE ALLOWANCE", prompt)   # said once, not twice

    def test_no_allowance_set_sends_none(self):
        prompt, _ = self.make()
        self.assertNotIn("CUTTING ALLOWANCE", prompt)

    def test_hvac_and_elv_keep_everything(self):
        for trade in ("HVAC", "ELV"):
            self.setUp()
            self.d.industry_combo.setCurrentText(trade)
            self.d.allowance_box.setValue(100)
            prompt, general = self.make()
            self.assertFalse(general, trade)
            self.assertTrue(self.d.allowance_row.isHidden(), trade)
            self.assertTrue(prompt.startswith(BD.MAKE_WITH_DRAWING_NO_MEASUREMENT_PROMPT), trade)
            self.assertNotIn("CUTTING ALLOWANCE", prompt)


if __name__ == "__main__":
    unittest.main()
