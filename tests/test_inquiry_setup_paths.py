"""Setup's file boxes take a path pasted from Windows' "Copy as path" (5-Dec-2026): it comes wrapped in quotes, and
saved with them no file has that name, so every quotation ran with no rate list and nothing said why."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge  # noqa: F401,E402
from addons.inquiry.setup import _Picker  # noqa: E402

_app = QApplication.instance() or QApplication([])


class APastedPath(unittest.TestCase):
    def test_copy_as_path_quotes_are_dropped(self):
        p = _Picker('  "C:\\Users\\me\\Rate list - springs.xlsx"  ')
        self.addCleanup(p.deleteLater)
        self.assertEqual(p.value(), "C:\\Users\\me\\Rate list - springs.xlsx")

    def test_single_quotes_too_and_a_plain_path_is_untouched(self):
        for typed, saved in (("'D:\\lists\\rates.csv'", "D:\\lists\\rates.csv"),
                             ("D:\\lists\\rates.csv", "D:\\lists\\rates.csv"),
                             ('D:\\a "quoted" name.csv', 'D:\\a "quoted" name.csv'),
                             ("", "")):
            p = _Picker(typed)
            self.addCleanup(p.deleteLater)
            self.assertEqual(p.value(), saved)


if __name__ == "__main__":
    unittest.main()
