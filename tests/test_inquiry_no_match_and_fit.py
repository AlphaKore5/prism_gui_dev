"""Three faults the owner found trying the update (28-Dec-2026): a price appeared for a message that asked for nothing on the
rate list; a WhatsApp greeting was taken as the order; and the quotation window was taller than a laptop screen."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import chat_intake as CI  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from dialogs.base import PrismDialog  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

app = QApplication.instance() or QApplication([])
HELLO = "Hi, we saw your sheet-metal work on LinkedIn."
ORDER = "We need 40 enclosures, 2mm mild steel, powder coated."


class NothingOnTheListMatches(unittest.TestCase):
    def _window(self, body):
        folder = tempfile.mkdtemp()
        cfg = ready_cfg(folder)
        cfg["inquiry"]["rate_list"] = _rates(folder)
        items = CB.get_quoting().load_rates(cfg["inquiry"]["rate_list"])
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(cfg, dialog._register_rows[0], items, dialog)

    def test_no_row_is_picked_and_no_price_appears(self):
        window = self._window(HELLO)
        self.assertIsNone(window.item_picker.currentData())
        self.assertEqual(window.total_label.text(), "")
        self.assertIsNone(window.quote)
        self.assertIn("Nothing on your rate list", window.verdict_detail.text())
        self.assertFalse(window.send_btn.isEnabled() or window.save_btn.isEnabled())

    def test_picking_an_item_prices_it(self):
        window = self._window(HELLO)
        window.item_picker.setCurrentIndex(1)
        self.assertIsNotNone(window.quote)
        self.assertNotEqual(window.total_label.text(), "")
        self.assertTrue(window.send_btn.isEnabled() and window.save_btn.isEnabled())


class SizesAloneAreNotAMatch(unittest.TestCase):
    def test_only_sizes(self):
        from addons.inquiry.quotation import only_sizes
        self.assertTrue(only_sizes(["mm"]))
        self.assertTrue(only_sizes(["6", "mm", "nos"]))
        self.assertFalse(only_sizes(["mm", "steel"]))
        self.assertFalse(only_sizes(["an earlier quotation"]))

    def test_a_shared_unit_picks_no_row(self):
        window = NothingOnTheListMatches._window(self, "Can you laser-cut 3mm SS304?")
        self.assertEqual(window.matches, [])
        self.assertIsNone(window.item_picker.currentData())
        self.assertIsNone(window.quote)

    def test_a_long_item_name_does_not_widen_the_form(self):
        window = NothingOnTheListMatches._window(self, HELLO)
        window.item_picker.addItem("CS-202 — Compression spring 3mm wire 30 OD · matched on " + "word, " * 20)
        self.assertLess(window.item_picker.minimumSizeHint().width(), 600)


class TheOrderNotTheGreeting(unittest.TestCase):
    def chat(self, *texts):
        return CI.Chat("c9", "Asha Patel", "+91 98123 00001", [{"direction": "in", "text": t, "at": ""} for t in texts])

    def test_the_message_with_the_count_is_what_was_asked(self):
        chat = self.chat(HELLO, ORDER, "Yes, sending it now.")
        self.assertEqual((chat.asked, chat.quantity), (ORDER, "40"))

    def test_a_greeting_is_skipped_when_no_message_has_a_number(self):
        chat = self.chat("Hello", "Do you make die springs?")
        self.assertEqual((chat.asked, chat.quantity), ("Do you make die springs?", ""))

    def test_a_size_is_not_a_count(self):
        self.assertEqual(self.chat("We need 40 mm flat bar").quantity, "")


class TheWindowFitsTheScreen(unittest.TestCase):
    def test_a_tall_window_is_shrunk_onto_the_screen(self):
        window = PrismDialog("Tall", scrollable=True)
        window.resize(860, 820)
        window.setMinimumSize(620, 460)
        area = QRect(0, 0, 1536, 816)                  # 1920x1080 at 125%, less the taskbar
        window._fit_on_screen(area)
        self.assertLessEqual(window.height() + 40, area.height())
        self.assertEqual(window.width(), 860)

    def test_a_window_that_fits_is_left_alone(self):
        window = PrismDialog("Small")
        window.resize(560, 420)
        window._fit_on_screen(QRect(0, 0, 1920, 1040))
        self.assertEqual((window.width(), window.height()), (560, 420))


if __name__ == "__main__":
    unittest.main()
