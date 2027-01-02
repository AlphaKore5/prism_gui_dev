"""With Prism Today switched off, the app is the app it was.

One main window per file: see InTheWindow in test_today.py.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import main_window  # noqa: E402
import plans  # noqa: E402
from agentkit import switch  # noqa: E402
from test_gates import GateTest  # noqa: E402

_app = QApplication.instance() or QApplication([])


class SwitchedOff(GateTest):

    def test_home_is_the_home_it_always_was(self):
        self.grant(tuple(plans.FEATURES))
        with mock.patch.object(switch, "is_on", return_value=False):
            win = self._window()
        self.assertIsNone(win.today_panel)
        self.assertNotIn("today", win.sidebar._nav)
        win._show_screen("home")
        self.assertEqual(win.screens.currentIndex(), main_window.HOME)


if __name__ == "__main__":
    unittest.main()
