"""A long file name never sets how wide a file row has to be.

27 Nov 2026: a Sales task saved a Word file with a very long name and the app
died with a segmentation fault. FileItem shortens the name by calling setText()
inside its own resizeEvent. The name label's minimum width followed that text,
so inside the result screen's scroll area the content flipped between two widths
(900 and 1096 px) until the stack ran out. The label's width must not depend on
its text.
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication            # noqa: E402

from widgets import controls as C                     # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
LONG = "GTU Compiler Design Unit-wise Syllabus Reference " * 6 + ".docx"


def _min_width(item) -> int:
    item.layout().invalidate()
    return item.layout().minimumSize().width()


def test_a_long_name_asks_for_no_more_width_than_a_short_one():
    assert _min_width(C.FileItem(LONG, "Word")) == _min_width(C.FileItem("a.docx", "Word"))


def test_changing_the_shown_name_does_not_change_the_rows_minimum_width():
    item = C.FileItem(LONG, "Word")
    before = _min_width(item)
    item.name.setText("x")
    assert _min_width(item) == before
    item.name.setText(LONG)
    assert _min_width(item) == before


def test_the_full_name_is_still_there_to_read():
    item = C.FileItem(LONG, "Word")
    assert item.name.toolTip() == LONG
    assert LONG in item.accessibleName()
