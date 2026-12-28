"""The board stays quick with many inquiries: each column builds its first cards only, and a run of steps that
each ask for the board draws it once."""
import os
import tempfile
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_inquiry_ui import message, ready_cfg  # noqa: E402  (sets up the engine and the app)
from PySide6.QtWidgets import QPushButton  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import board as B, dialog as UI  # noqa: E402


class ManyInquiries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        rows = []
        for i in range(B.CARDS_AT_ONCE * 2 + 5):
            row = register.from_message(message(sender="c%d@x.example" % i))
            row["Inquiry no"] = "INQ/%04d" % i
            row["Customer"] = "Customer %d" % i
            row["Date received"] = date.today().strftime("%d-%m-%Y")
            rows.append(row)
        register.save(rows, mailflow.Paths(folder).register_csv)
        self.dialog = UI.InquiryDialog(ready_cfg(folder))
        self.addCleanup(self.dialog.deleteLater)
        self.total = len(rows)

    def column(self):
        return self.dialog.board.column_widgets["inquiry"]

    def test_a_column_builds_its_first_cards_and_show_more_builds_the_rest(self):
        board = self.dialog.board
        self.assertEqual(len(board.cards), B.CARDS_AT_ONCE)
        self.assertEqual(self.column().held, self.total - B.CARDS_AT_ONCE)
        self.column().findChild(QPushButton, "boardMore").click()
        self.assertEqual(len(board.cards), 2 * B.CARDS_AT_ONCE)
        self.column().findChild(QPushButton, "boardMore").click()
        self.assertEqual((len(board.cards), self.column().held), (self.total, 0))

    def test_a_search_finds_an_inquiry_that_had_no_card(self):
        board = self.dialog.board
        hidden = next("INQ/%04d" % i for i in range(self.total) if "INQ/%04d" % i not in board.cards)
        board.set_query(hidden)
        self.assertEqual(list(board.cards), [hidden])

    def test_opening_the_screen_draws_the_board_once(self):
        with mock.patch.object(self.dialog.board, "refresh", wraps=self.dialog.board.refresh) as drawn:
            self.dialog.enter()
        self.assertEqual(drawn.call_count, 1)


if __name__ == "__main__":
    unittest.main()
