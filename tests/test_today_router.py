"""Prism Today, stage 9: the bar understands sentences, and changes nothing
without a yes. No test reaches the AI."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import jobs  # noqa: E402
from agentkit import router  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets import today_ai  # noqa: E402
from widgets.today_panel import TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

CUSTOMERS = ["Shah Traders", "Jay Industries", "Narmada Pumps", "Mehta Engineering", "Kiran Pumps"]


def phrasings() -> list:
    with open(os.path.join(HERE, "today_phrasings.txt"), encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return [tuple(part.strip() for part in line.split("|", 1)) for line in lines]


def shown(intents: list) -> str:
    if not intents:
        return "none:"
    first = intents[0]
    return f"{first.kind}:{first.target}" + (f"={first.value}" if first.value else "")


class Understanding(unittest.TestCase):

    def test_at_least_19_in_20_sentences_go_to_the_right_place(self):
        cases = phrasings()
        wrong = [(said, want, shown(router.route(said, CUSTOMERS))) for want, said in cases
                 if shown(router.route(said, CUSTOMERS)).lower() != want.lower()]
        self.assertGreaterEqual(1 - len(wrong) / len(cases), 0.95, wrong)

    def test_nothing_that_changes_what_prism_does_is_guessed_from_a_plain_question(self):
        for want, said in phrasings():
            if want.split(":")[0] in ("page", "view", "addon", "none"):
                self.assertFalse(any(i.changes_something for i in router.route(said, CUSTOMERS)), said)

    def test_a_rule_about_a_customer_nobody_knows_is_not_made_up(self):
        self.assertNotIn("rule_never", [i.kind for i in router.route("never remind Acme Corp", CUSTOMERS)])


class _World(unittest.TestCase):

    def setUp(self):
        base = tempfile.mkdtemp()
        self.cfg = sample_data(os.path.join(base, "inquiries"))
        for patch in (mock.patch.object(CB.config, "save"), mock.patch.object(CB.config, "save_artifact")):
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = TodayPanel(self.cfg, owns=lambda f: True, desk=Desk(os.path.join(base, "today")))
        self.panel._start = lambda worker: worker.run()
        self.opened, self.tasks = [], []
        self.panel.open_addon.connect(self.opened.append)
        self.panel.do_task.connect(self.tasks.append)
        self.asked = []
        self.answer = "none"
        self.panel.ask_ai = lambda text: (self.asked.append(text), self.answer)[1]

    def say(self, sentence: str):
        self.panel.show_home()
        self.panel.bar.setText(sentence)
        self.panel.bar.returnPressed.emit()

    def reminded(self) -> list:
        return [p.action.summary for p in jobs.proposals(self.cfg, date.today())
                if p.action.job == jobs.PAYMENT_REMINDER]


class InTheBar(_World):

    def test_a_sentence_in_gujarati_opens_payments(self):
        self.say("કોના પૈસા બાકી છે")
        self.assertEqual(self.panel._where[:2], ("page", "payments"))
        self.assertEqual(self.asked, [])                     # no AI needed

    def test_a_customers_name_still_brings_their_records_first(self):
        self.assertIn("Mehta Engineering", self.panel.matches("mehta")[0][0])

    def test_a_rule_waits_for_a_yes(self):
        before = self.reminded()
        self.say("never remind Shah Traders")
        self.assertEqual(self.panel._where[0], "confirm")
        self.assertEqual(self.reminded(), before)            # nothing has changed yet
        self.panel.yes_button.click()
        self.assertFalse(any("Shah Traders" in s for s in self.reminded()))
        self.assertTrue(any("Jay Industries" in s for s in self.reminded()))

    def test_saying_no_changes_nothing(self):
        self.say("send follow ups by yourself")
        self.panel.back()
        self.assertEqual(self.panel.desk.automatic_jobs(), set())

    def test_by_yourself_switches_that_one_job_on_after_a_yes(self):
        self.say("send follow ups by yourself")
        self.panel.yes_button.click()
        self.assertEqual(self.panel.desk.automatic_jobs(), {jobs.FOLLOW_UP})
        self.say("ask me before following up")
        self.panel.yes_button.click()
        self.assertEqual(self.panel.desk.automatic_jobs(), set())

    def test_a_price_can_be_typed_as_a_sentence(self):
        self.say("price of 16 mm flange is 480")
        self.panel.yes_button.click()
        self.assertIn("quote:INQ-0146", [p.action.idempotency_key for p in jobs.proposals(self.cfg, date.today())])

    def test_pause_pauses_at_once(self):
        self.say("stop everything")
        self.assertTrue(self.panel.desk.settings().paused)

    def test_an_add_on_is_opened_by_asking_for_it(self):
        self.say("make a boq")
        self.assertEqual(self.opened, ["boq"])


class WhenItDoesNotUnderstand(_World):

    def test_the_ai_may_pick_a_screen(self):
        self.answer = "addon:gerber"
        self.say("can you look at my electronics drawing")
        self.assertEqual((self.opened, self.tasks), (["gerber"], []))

    def test_otherwise_it_becomes_a_job_on_the_task_screen(self):
        self.say("write a poem about monsoon")
        self.assertEqual(self.tasks, ["write a poem about monsoon"])

    def test_the_ai_cannot_change_anything(self):
        for answer in ("rule_auto:payment", "pause:", "send:everything", "garbage"):
            self.answer = answer
            self.say("xyzzy plugh")
        self.assertEqual(self.panel.desk.automatic_jobs(), set())
        self.assertEqual(len(self.tasks), 4)

    def test_offline_it_still_goes_to_the_task_screen(self):
        def offline(text):
            raise OSError("no internet")

        self.panel.ask_ai = offline
        self.say("write a poem about monsoon")
        self.assertEqual(self.tasks, ["write a poem about monsoon"])

    def test_only_a_choice_from_the_list_is_accepted(self):
        for reply, want in (('{"choice": "page:payments"}', "page:payments"), ('{"choice": "delete_all"}', "none"),
                            ('{"choice": ["page:payments"]}', "none"), ("sure!", "none")):
            with mock.patch.object(CB.ai_client, "chat", return_value=reply):
                self.assertEqual(today_ai.pick("hello"), want, reply)


if __name__ == "__main__":
    unittest.main()
