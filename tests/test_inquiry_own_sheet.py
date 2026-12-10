"""Pricing in the customer's OWN costing Excel (own_sheet.py, own_sheet_dialog.py, the quote window's "My own costing Excel"), 30-Nov-2026.

The owner shows Prism which cells of their sheet take the sizes and which cell is the price; on each enquiry Prism fills the sizes it read,
recalculates a copy in memory and reads the price out. What must hold:
  * the price is the one their sheet gives for the enquiry's sizes; a size their sheet needs but the enquiry lacks is named;
  * a lookup that fails shows as the sheet's own #N/A with the cell, not a made-up price; an edit to the file is picked up;
  * setup: choose the file, click the cells in turn, "Try it" shows the price; anything not covered is named by its cell;
  * the quote window starts on their Excel, shows what went into which cell, and prices the line with their figure;
  * the Inquiry screen opens the quote window with only their Excel set up.

No network, no real ~/.prism (temp folders, config.save patched), no event loop."""
from __future__ import annotations

import math
import os
import sys
import tempfile
import time
import unittest
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import own_sheet as O  # noqa: E402
from addons.inquiry import spec_packs as S  # noqa: E402
from test_inquiry_excel_calc import spring_book  # noqa: E402

_app = QApplication.instance() or QApplication([])
q = CB.get_quoting()
MAPPING_INPUTS = {"wire": "Inputs!B1", "od": "Inputs!B2", "total_coils": "Inputs!B3", "material": "Inputs!B4", "quantity": "Inputs!B5"}
ENQUIRY = ("Please quote compression spring: wire dia 2.5 mm, OD 20 mm, free length 50 mm, total coils 8, SS 304, closed and ground "
           "ends. Qty 500 nos.")


def expected(wire, od, coils, rate_kg, density, coiling, qty):
    weight = math.pi * (wire / 2) ** 2 * (math.pi * (od - wire) * coils) * density / 1e9
    factor = 0.9 if qty >= 1000 else 0.95 if qty >= 500 else 1
    return Decimal(str(round((weight * rate_kg + coiling) * 1.25 * factor + 1e-12, 2)))


def mapping(folder=None):
    path = spring_book(os.path.join(folder or tempfile.mkdtemp(), "costing.xlsx"))
    return {"path": path, "inputs": dict(MAPPING_INPUTS), "price": "'Cost sheet'!B9", "weight": "'Cost sheet'!B4"}


class ThePrice(unittest.TestCase):
    def test_the_enquirys_sizes_give_their_sheets_price(self):
        out = O.work_out(mapping(), {"wire": Decimal("2.5"), "od": Decimal(20), "total_coils": Decimal(8), "material": "SS 304"},
                         Decimal(500))
        self.assertEqual(out.problem, "")
        self.assertEqual(out.price, expected(2.5, 20, 8, 310, 7930, 1.2, 500))
        self.assertAlmostEqual(float(out.weight), math.pi * 1.25 ** 2 * (math.pi * 17.5 * 8) * 7930 / 1e9, places=9)
        self.assertIn(("Material", "Inputs!B4", "SS 304"), out.used)

    def test_a_size_their_sheet_needs_is_named(self):
        out = O.work_out(mapping(), {"wire": 2.5, "od": 20}, 500)
        self.assertIsNone(out.price)
        self.assertEqual(out.problem, "Still needed for your sheet: Total coils, Material.")

    def test_a_failed_lookup_is_their_na_with_the_cell(self):
        out = O.work_out(mapping(), {"wire": 2.5, "od": 20, "total_coils": 8, "material": "Titanium"}, 500)
        self.assertIsNone(out.price)
        self.assertIn("#N/A in 'Cost sheet'!B9", out.problem)

    def test_an_edit_to_the_file_is_picked_up(self):
        m = mapping()
        values = {"wire": 2.5, "od": 20, "total_coils": 8, "material": "SS 304"}
        first = O.work_out(m, values, 500).price
        from openpyxl import load_workbook
        time.sleep(0.05)
        book = load_workbook(m["path"])
        book["Rate card"]["C3"] = 400                                   # SS 304 now Rs 400 a kg
        book.save(m["path"])
        os.utime(m["path"], None)
        self.assertEqual(O.work_out(m, values, 500).price, expected(2.5, 20, 8, 400, 7930, 1.2, 500))
        self.assertNotEqual(first, expected(2.5, 20, 8, 400, 7930, 1.2, 500))


class TheSetupWindow(unittest.TestCase):
    def setUp(self):
        from addons.inquiry.own_sheet_dialog import OwnSheetDialog
        self.m = mapping()
        self.dlg = OwnSheetDialog({})
        self.addCleanup(self.dlg.deleteLater)
        with mock.patch.object(self.dlg, "_ask_file", lambda: self.m["path"]):
            self.dlg.choose_file()

    def click(self, sheet, row, col):
        self.dlg.sheet_box.setCurrentIndex(self.dlg.sheet_box.findText(sheet))
        self.dlg._cell_clicked(row, col)

    def test_clicking_the_cells_in_turn_maps_them_and_try_it_gives_the_price(self):
        self.assertEqual(self.dlg.sheet_box.count(), 3)
        self.assertFalse(self.dlg.save_btn.isEnabled())
        self.click("Inputs", 0, 1)                                       # wire → Inputs!B1, then OD is chosen next
        self.click("Inputs", 1, 1)
        for key, ref in (("total_coils", "Inputs!B3"), ("material", "Inputs!B4"), ("quantity", "Inputs!B5"),
                         ("price", "'Cost sheet'!B9")):
            self.dlg.refs[key].setText(ref)
        self.assertEqual((self.dlg.refs["wire"].text(), self.dlg.refs["od"].text()), ("Inputs!B1", "Inputs!B2"))
        self.assertTrue(self.dlg.save_btn.isEnabled())
        self.dlg.sample.setPlainText(ENQUIRY)
        out = self.dlg.try_it()
        self.assertEqual(out.price, expected(2.5, 20, 8, 310, 7930, 1.2, 500))
        self.assertIn("Your sheet gives a price of Rs. ", self.dlg.result.text())
        self.dlg._save()
        self.assertEqual(self.dlg.mapping["price"], "'Cost sheet'!B9")

    def test_anything_not_covered_is_named_by_its_cell(self):
        from openpyxl import load_workbook
        book = load_workbook(self.m["path"])
        book["Cost sheet"]["B6"] = "=OFFSET('Rate card'!F2,0,0)"
        book.save(self.m["path"])
        self.dlg.load(self.m["path"])
        for key, ref in MAPPING_INPUTS.items():
            self.dlg.refs[key].setText(ref)
        self.dlg.refs["price"].setText("'Cost sheet'!B9")
        self.assertFalse(self.dlg.issues.isHidden())
        self.assertIn("'Cost sheet'!B6 uses OFFSET", self.dlg.issues.text())


class InSetupAndTheQuoteWindow(unittest.TestCase):
    def test_setup_keeps_the_mapping_and_chooses_the_spring_pack(self):
        import addons.inquiry.setup as SETUP
        folder = tempfile.mkdtemp()
        m = mapping(folder)
        cfg = {"inquiry": {"accounts": [{"address": "sales@acme.co.in", "password": "p", "host": "h"}], "folder": folder}}
        dlg = SETUP.InquirySetupDialog(cfg)
        self.addCleanup(dlg.deleteLater)
        with mock.patch.object(dlg, "_own_sheet_dialog", lambda mapping, pack: dict(m)):
            dlg.own_sheet_btn.click()
        self.assertEqual(dlg.pack_box.currentData(), "springs")
        self.assertIn("costing.xlsx", dlg.own_sheet_note.text())
        with mock.patch.object(SETUP.CB.config, "save") as save, mock.patch.object(dlg, "accept"):
            dlg._save()
        saved = save.call_args[0][0]["inquiry"]
        self.assertEqual((saved["own_sheet"]["price"], saved["spec_pack"]), ("'Cost sheet'!B9", "springs"))

    def _window(self, cfg_extra=None):
        from core import mailflow, register
        from addons.inquiry import dialog as UI
        from test_inquiry_ui import message, ready_cfg
        folder = tempfile.mkdtemp()
        cfg = ready_cfg(folder)
        cfg["inquiry"].update(spec_pack="springs", own_sheet=mapping(folder), **(cfg_extra or {}))
        row = register.from_message(message(body=ENQUIRY))
        row["Notes"] = ENQUIRY
        register.save([row], mailflow.Paths(folder).register_csv)
        parent = UI.InquiryDialog(cfg)
        self.addCleanup(parent.deleteLater)
        parent._refresh_register()
        return UI, parent, cfg

    def test_the_quote_window_prices_from_their_sheet_and_shows_the_cells(self):
        UI, parent, cfg = self._window()
        win = UI.QuotationDialog(cfg, parent._register_rows[0], [], parent, cost_lines=[])
        self.addCleanup(win.deleteLater)
        self.assertEqual(win._mode(), "excel")
        price = expected(2.5, 20, 8, 310, 7930, 1.2, 500)
        self.assertEqual(win.quote.lines[0].rate, price)
        self.assertEqual(win.quote.lines[0].basis, "your costing Excel")
        text = win.workings.toPlainText()
        self.assertIn("in Inputs!B1", text)
        self.assertIn("Quantity: 500", win._ask_qty.text())
        self.assertIn("Your sheet's price: Rs. ", text)
        win.spec_box.combos["material"].setCurrentIndex(win.spec_box.combos["material"].findData("Music wire"))
        self.assertEqual(win.quote.lines[0].rate, expected(2.5, 20, 8, 140, 7850, 1.2, 500))

    def test_a_mail_naming_rate_list_codes_opens_on_the_rate_list(self):
        # 5-Dec-2026: with the spring pack set up, "SPR-C-0216: 500 nos" opened on "My own costing Excel", which asked
        # for a wire size the customer never had to give. Codes on the list are priced off the list.
        from core import mailflow, register
        from addons.inquiry import dialog as UI
        from test_inquiry_ui import message, ready_cfg
        folder = tempfile.mkdtemp()
        cfg = ready_cfg(folder)
        cfg["inquiry"].update(spec_pack="springs", own_sheet=mapping(folder))
        rates = os.path.join(folder, "rates.csv")
        with open(rates, "w", encoding="utf-8") as f:
            f.write("Code,Description,Unit,Rate\nSPR-C-0216,Compression spring 1.6 wire,nos,4.80\n"
                    "SPR-E-0310,Extension spring 1.2 wire,nos,5.20\n")
        items = CB.get_quoting().load_rates(rates)
        body = "Kindly quote:\nSPR-C-0216  -  500 nos\nSPR-E-0310  -  200 nos"
        row = register.from_message(message(body=body))
        row["Notes"] = body
        register.save([row], mailflow.Paths(folder).register_csv)
        parent = UI.InquiryDialog(cfg)
        self.addCleanup(parent.deleteLater)
        parent._refresh_register()
        win = UI.QuotationDialog(cfg, parent._register_rows[0], items, parent, cost_lines=[])
        self.addCleanup(win.deleteLater)
        self.assertEqual(win._mode(), "rates")
        self.assertEqual([(l.description[:10], l.quantity) for l in win.quote.lines],
                         [("Compressio", Decimal("500")), ("Extension ", Decimal("200"))])

    def test_the_inquiry_screen_opens_it_with_only_their_excel(self):
        UI, parent, cfg = self._window()
        parent.table.selectRow(0) if hasattr(parent, "table") else None
        opened = []
        with mock.patch.object(UI, "QuotationDialog") as Q, mock.patch.object(parent, "_selected_row",
                                                                             lambda: parent._register_rows[0]):
            Q.return_value.exec.return_value = 0
            parent._prepare_quotation()
            opened = Q.call_args_list
        self.assertEqual(len(opened), 1)


if __name__ == "__main__":
    unittest.main()
