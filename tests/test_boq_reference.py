"""Three things that had to be redone every time, 30 Nov 2026: the sample BOQ,
the file format, and finding the BOQ tool again from History."""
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
from addons.boq import reference                          # noqa: E402
import main_window as MW                                  # noqa: E402

_app = QApplication.instance() or QApplication([])


def make_file(name="my sample.csv", text="Item,Qty\nBolt,4\n") -> str:
    path = os.path.join(tempfile.mkdtemp(), name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def dialog(cfg, mode="boq"):
    return BD.BoqDialog(cfg, [], None, mode=mode)


def references(d):
    return [a["name"] for a in d.templates if a.get("reference")]


class _Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        patch = mock.patch.object(BD.CB.config, "CONFIG_PATH",
                                  os.path.join(folder, "config.json"))
        patch.start()
        self.addCleanup(patch.stop)
        save = mock.patch.object(BD.CB.config, "save")
        self.saved = save.start()
        self.addCleanup(save.stop)
        self.cfg = {"api_key": "k"}


class TheReferenceStaysUntilRemoved(_Base):
    def test_set_once_it_is_there_in_the_next_window_even_if_the_original_moves(self):
        source = make_file()
        d = dialog(self.cfg)
        self.assertEqual(references(d), [])
        d._keep_reference(source)
        self.assertTrue(self.saved.called)
        os.remove(source)
        again = dialog(self.cfg)
        self.assertEqual(references(again), ["my sample.csv"])
        self.assertIn("my sample.csv", again.reference_label.text())
        self.assertFalse(again.reference_remove_btn.isHidden())

    def test_it_goes_to_the_writer(self):
        d = dialog(dict(self.cfg, openrouter_api_key="sk-or-test"))
        d._keep_reference(make_file())
        d.writer_combo.setCurrentText("Prism Agent Claude")
        worker = mock.Mock()
        with mock.patch.object(BD, "OpenRouterWriteWorker", return_value=worker) as made:
            d._send_followup("make it", [], verify=False)
        self.assertIn("Bolt | 4", made.call_args.args[1].replace(",", " | "))
        self.assertIn("SAMPLE/REFERENCE DOCUMENT", made.call_args.args[1])

    def test_removing_it_removes_prisms_copy_not_the_persons_file(self):
        source = make_file()
        d = dialog(self.cfg)
        d._keep_reference(source)
        kept = reference.path_for(self.cfg, "General")
        d._remove_reference()
        self.assertTrue(os.path.exists(source))
        self.assertFalse(os.path.exists(kept))
        self.assertEqual(references(d), [])
        self.assertEqual(references(dialog(self.cfg)), [])
        self.assertTrue(d.reference_remove_btn.isHidden())

    def test_a_new_one_replaces_the_old(self):
        d = dialog(self.cfg)
        d._keep_reference(make_file("first.csv"))
        d._keep_reference(make_file("second.csv"))
        self.assertEqual(references(d), ["second.csv"])
        self.assertEqual(os.listdir(os.path.dirname(reference.path_for(self.cfg, "General"))),
                         ["second.csv"])

    def test_a_general_reference_never_reaches_hvac_or_elv(self):
        d = dialog(self.cfg)
        d._keep_reference(make_file())
        for trade in ("HVAC", "ELV"):
            d.industry_combo.setCurrentText(trade)
            self.assertEqual(references(d), [], trade)
        d.industry_combo.setCurrentText("General")
        self.assertEqual(references(d), ["my sample.csv"])

    def test_the_same_file_attached_by_hand_is_not_sent_twice(self):
        source = make_file()
        d = dialog(self.cfg)
        d._keep_reference(source)
        d.templates = [BD.CB.files.attach(source)]
        d._sync_reference()
        self.assertEqual(len(d.templates), 1)

    def test_bom_has_its_own_file_format_and_shares_nothing_by_accident(self):
        d = dialog(self.cfg)
        d.format_combo.setCurrentIndex(d.format_combo.findData("xlsx"))
        self.assertEqual(dialog(self.cfg, "bom")._wanted_format(), "")


class TheFileFormatStays(_Base):
    def test_the_choice_is_there_next_time_until_changed(self):
        d = dialog(self.cfg)
        self.assertEqual(d._wanted_format(), "")
        d.format_combo.setCurrentIndex(d.format_combo.findData("xlsx"))
        self.assertTrue(self.saved.called)
        self.assertEqual(dialog(self.cfg)._wanted_format(), "xlsx")
        d.format_combo.setCurrentIndex(d.format_combo.findData(""))
        self.assertEqual(dialog(self.cfg)._wanted_format(), "")

    def test_reopening_a_job_does_not_change_it(self):
        self.cfg["boq_file_format"] = "xlsx"
        d = dialog(self.cfg)
        with mock.patch.object(d, "_offer_followup"):
            d._resume_from_history({"query": "Bill of Quantities — x", "last_text": "t"})
        self.assertEqual(d._wanted_format(), "xlsx")


class HistoryOpensABoqInTheBoqTool(unittest.TestCase):
    RECORD = {"addon": "boq", "query": "Bill of Quantities — a table",
              "last_text": "done", "responses": {"recheck": ["done"]}}

    def test_which_runs_are_the_boq_tools(self):
        mode = MW.MainWindow._boq_mode_of
        self.assertEqual(mode(self.RECORD), "boq")
        self.assertEqual(mode(dict(self.RECORD, query="Bill of Materials — x")), "bom")
        for other in ({}, None, {"query": "make a post"}, {"addon": "inquiry"}):
            self.assertEqual(mode(other), "")

    def test_a_follow_up_from_history_goes_to_the_boq_tool(self):
        win = mock.Mock()
        win._boq_mode_of = MW.MainWindow._boq_mode_of
        MW.MainWindow._follow_up_from_history(win, dict(self.RECORD))
        win._open_boq_run.assert_called_once()
        win._offer_followup_for_dialog.assert_not_called()

    def test_clicking_the_run_does_too(self):
        import json
        path = make_file("run.json", json.dumps(self.RECORD))
        win = mock.Mock()
        win._boq_mode_of = MW.MainWindow._boq_mode_of
        win._is_step_run.return_value = False
        MW.MainWindow._open_run_record(win, path)
        self.assertEqual(win._open_boq_run.call_args.args[0]["_path"], path)
        win._open_thread.assert_not_called()

    def test_the_tool_is_opened_with_the_job_loaded(self):
        win = mock.Mock()
        win._boq_mode_of = MW.MainWindow._boq_mode_of
        win._authorized_then.side_effect = lambda _f, _a, then: then()
        made = mock.Mock()
        win._need_addon.return_value = made
        with mock.patch.object(MW.QTimer, "singleShot", side_effect=lambda _ms, f: f()):
            MW.MainWindow._open_boq_run(win, self.RECORD)
        made.return_value.resume_run.assert_called_once_with(self.RECORD)
        made.return_value.exec.assert_called_once()


if __name__ == "__main__":
    unittest.main()
