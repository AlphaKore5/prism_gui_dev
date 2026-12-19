"""Prism Today, stage 12: the rest of Prism is still one sentence away, and past
tasks can be found from the bar."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons import manifest, registry  # noqa: E402
from agentkit.desk import Desk  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets import today_tasks  # noqa: E402
from widgets.today_panel import _PLACES, TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])


class _World(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.runs = os.path.join(self.base, "runs")
        os.makedirs(self.runs)
        for patch in (mock.patch.object(CB.config, "RUNS_DIR", self.runs),
                      mock.patch.object(CB.config, "save"), mock.patch.object(CB.config, "save_artifact")):
            patch.start()
            self.addCleanup(patch.stop)
        today_tasks._cache["key"] = None
        self.cfg = sample_data(os.path.join(self.base, "inquiries"))
        self.panel = self.make(lambda feature: True)
        self.opened = []
        self.panel.open_addon.connect(self.opened.append)

    def make(self, owns) -> TodayPanel:
        panel = TodayPanel(self.cfg, owns=owns, desk=Desk(os.path.join(self.base, "today")))
        panel._start = lambda worker: worker.run()
        self.addCleanup(panel.deleteLater)
        return panel

    def run_file(self, name: str, **record) -> None:
        with open(os.path.join(self.runs, name), "w", encoding="utf-8") as f:
            json.dump(record, f)

    def typed(self, text: str) -> list:
        return self.panel.matches(text)


class Places(_World):
    def test_a_video_is_one_sentence_away(self):
        [(left, _right, go)] = self.typed("make a video")
        self.assertEqual(left, "Make a video")
        go()
        self.assertEqual(self.opened, ["reel"])

    def test_history_settings_artifacts_and_help_are_too(self):
        for said, key in (("show my history", "runs"), ("open artifacts", "artifacts"), ("open settings", "config"),
                          ("how do I add a rate list", "guide")):
            self.opened.clear()
            self.typed(said)[0][2]()
            self.assertEqual(self.opened, [key], said)

    def test_a_video_is_not_offered_to_someone_who_has_not_bought_it(self):
        panel = self.make(lambda feature: feature != "reel")
        self.assertEqual(panel.matches("make a video"), [])

    def test_every_live_add_on_can_be_reached_from_the_bar(self):
        """The guard for "nothing is unreachable": a page, a button under the bar, or a sentence."""
        pages = {addon.key for addon, _agent, _spec in self.panel._specs()}
        chips = {addon.key for addon in registry.shelf(manifest.RAIL) if addon.screen}
        said = {key for key, (_label, owner) in _PLACES.items() if owner}
        lost = [addon.key for addon in registry.REGISTRY
                if addon.status == manifest.LIVE and (addon.screen or addon.dialog)
                and addon.key not in pages | chips | said and addon.provided_by not in pages | chips | said]
        self.assertEqual(lost, [])

    def test_every_place_the_bar_can_open_is_one_the_app_understands(self):
        source = open(os.path.join(ROOT, "main_window.py"), encoding="utf-8").read()
        handled = source.split("    def _handle_command(", 1)[1].split("\n    def ", 1)[0]
        for key in _PLACES:
            self.assertIn(f'"{key}"', handled, key)


class FirstDay(_World):
    def step(self, key):
        return next(s for s in self.panel.steps() if s.key == key)

    def test_a_step_is_done_because_it_is_so_not_because_it_was_ticked(self):
        self.assertFalse(self.step("files").done)
        folder = os.path.join(self.base, "papers")
        os.makedirs(folder)
        self.panel.files.add(folder)
        self.assertTrue(self.step("files").done)
        self.assertTrue(self.step("mail").done)          # the sample business has one
        self.assertTrue(self.step("prices").done)

    def test_the_first_screen_says_how_many_are_left_and_opens_them(self):
        self.assertIn(str(self.panel.steps_left()), self.panel.start_link.text())
        self.panel.start_link.click()
        self.assertEqual(self.panel._where, ("start",))
        self.assertEqual(set(self.panel.setup_cards), {"business", "mail", "prices", "files"})

    def test_business_details_are_not_asked_for_twice_on_the_first_screen(self):
        folder = os.path.join(self.base, "papers")
        os.makedirs(folder)
        self.panel.files.add(folder)
        self.panel.refresh()
        self.assertIsNotNone(self.panel.missing_link)
        self.assertIsNone(self.panel.start_link)

    def test_every_step_can_be_skipped_and_taken_up_again(self):
        left = self.panel.steps_left()
        self.panel.show_start()
        self.panel.setup_cards["files"].buttons["skip"].click()
        self.assertEqual(self.panel.steps_left(), left - 1)
        self.assertEqual(self.make(lambda f: True).steps_left(), left - 1, "remembered after a restart")
        self.panel.setup_cards["files"].buttons["skip"].click()
        self.assertEqual(self.panel.steps_left(), left)

    def test_do_it_goes_where_the_thing_is_set(self):
        self.panel.show_start()
        self.panel.setup_cards["files"].buttons["go"].click()
        self.assertEqual(self.panel._where, ("files",))
        self.cfg["inquiry"]["rate_list"] = ""
        self.panel.show_start()
        self.panel.setup_cards["prices"].buttons["go"].click()
        self.assertEqual(self.opened, ["inquiry"])


class Tasks(_World):
    def test_a_finished_task_is_found_by_what_was_asked(self):
        self.run_file("run_1.json", query="Write a tender note for the flange order", addon="boq",
                      timestamp=time.time(), artifacts=self.base)
        self.panel.refresh()
        [(left, _right, go)] = [m for m in self.typed("tender note") if "tender" in m[0].lower()][:1]
        go()
        self.assertEqual(self.panel._where, ("record", "task:run_1.json"))
        self.assertEqual(self.panel._records["task:run_1.json"].file, self.base)

    def test_a_save_that_cannot_be_read_is_skipped_not_fatal(self):
        with open(os.path.join(self.runs, "run_2.json"), "w") as f:
            f.write("{ nope")
        self.run_file("run_3.json", query="a real one", timestamp=time.time())
        self.assertEqual([r.title for r in today_tasks.records()], ["a real one"])

    def test_only_the_latest_are_read(self):
        for n in range(today_tasks.MOST + 5):
            self.run_file(f"run_{n}.json", query=f"task {n}", timestamp=n)
            os.utime(os.path.join(self.runs, f"run_{n}.json"), (n + 1, n + 1))
        self.assertEqual(len(today_tasks.records()), today_tasks.MOST)

    def test_a_new_save_is_seen_without_restarting(self):
        self.assertEqual(today_tasks.records(), [])
        self.run_file("run_9.json", query="something new", timestamp=time.time())
        self.assertEqual(len(today_tasks.records()), 1)

    def test_reading_the_saves_changes_nothing(self):
        self.run_file("run_4.json", query="leave me alone", timestamp=time.time())
        before = {n: os.path.getmtime(os.path.join(self.runs, n)) for n in os.listdir(self.runs)}
        today_tasks.records()
        self.assertEqual(before, {n: os.path.getmtime(os.path.join(self.runs, n)) for n in os.listdir(self.runs)})


if __name__ == "__main__":
    unittest.main()
