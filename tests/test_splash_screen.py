"""The animated splash (widgets/splash_screen.py): it moves, it is started the right way, and it can never stop Prism opening.

Frames are drawn with grab(); no event loop runs and no process is started.
"""
from __future__ import annotations

import sys
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from widgets import splash_screen

_app = QApplication.instance() or QApplication([])


class TheSplash(unittest.TestCase):
    def test_the_light_moves(self):
        window = splash_screen.Splash("Starting…")
        self.addCleanup(window.deleteLater)
        frames = []
        for seconds in (0.1, 0.9, 1.4):
            window.seconds = seconds
            frames.append(window.grab().toImage())
        self.assertNotEqual(frames[0], frames[1])
        self.assertNotEqual(frames[1], frames[2])

    def test_the_installed_app_runs_itself_and_a_source_run_runs_the_file(self):
        with mock.patch.object(splash_screen.paths, "is_frozen", lambda: True):
            self.assertEqual(splash_screen.command("Hi"), [sys.executable, "--splash", "Hi"])
        with mock.patch.object(splash_screen.paths, "is_frozen", lambda: False):
            exe, script, flag, text = splash_screen.command("Hi")
        self.assertTrue(script.endswith("main.py"))
        self.assertEqual((exe, flag, text), (sys.executable, "--splash", "Hi"))

    def test_a_splash_that_cannot_start_is_not_an_error(self):
        with mock.patch.object(splash_screen.subprocess, "Popen", side_effect=OSError("blocked")):
            self.assertIsNone(splash_screen.start("Hi"))
        splash_screen.stop(None)


if __name__ == "__main__":
    unittest.main()
