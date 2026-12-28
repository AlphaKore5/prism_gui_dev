"""Inquiry — quotation details and product spec packs (docs/INQUIRY_SPEC_PACKS.md), 29-Nov-2026.

A spring maker's enquiries carry ID, OD and the rest; the cofounder wants them recognised, priced through the customer's own formula sheet
and sent as a proper quotation — built so the next customer in the trade gets the same by picking the pack. What must hold:
  * the sizes are read whichever way they are written, and what is not written is named, never guessed;
  * wire from OD and ID (and the reverse), the weight of one spring, and the spring rate are the standard formulas;
  * the formula sheet Prism makes reads back: the customer's costs, and the chosen material's rate per kg as the first line;
  * with quotation details set the PDF carries GSTIN, the number in their format, CGST + SGST within the state and IGST across states,
    packing & forwarding, the total in words, bank and UPI with the advance, and their terms; without them it is unchanged;
  * setup keeps it all, and the quote window fills the weight and the wording from the enquiry.

No network, no real ~/.prism (temp folders, config.save patched), no event loop."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import autoquote, documents  # noqa: E402
from addons.inquiry import profile as P  # noqa: E402
from addons.inquiry import spec_packs as S  # noqa: E402
from addons.inquiry.profile_setup import ProfileForm  # noqa: E402

_app = QApplication.instance() or QApplication([])
q = CB.get_quoting()
ENQUIRY = ("Dear Sir, please quote compression spring: Wire dia 2.5 mm, OD 20mm, Free length 50 mm, total coils 8, SS 304, "
           "closed and ground ends. Qty 500 nos.")
PROFILE = {"address": "Plot 12, GIDC Makarpura\nVadodara – 390010", "gstin": "24ABCDE1234F1Z5", "state": "Gujarat", "pan": "ABCDE1234F",
           "number_format": "SSP/QTN/{fy}/{n}", "bank_name": "Bank of Baroda", "account_no": "XXXX 4567", "ifsc": "BARB0XXXXXX",
           "upi_id": "ssp@bank", "advance_percent": 30, "packing_percent": 2, "jurisdiction": "Vadodara",
           "terms_text": "1. Prices ex-works.\n2) Tolerances as per IS 7906.\n- Interest @ 18% p.a. on delays."}


def _values(text):
    return {k: r.value for k, r in S.read_specs(text).items()}


class ReadingTheSizes(unittest.TestCase):
    def test_the_usual_ways_of_writing_them(self):
        v = _values(ENQUIRY)
        self.assertEqual((v["wire"], v["od"], v["free_length"], v["total_coils"], v["quantity"]),
                         (Decimal("2.5"), Decimal(20), Decimal(50), Decimal(8), Decimal(500)))
        self.assertEqual((v["material"], v["ends"], v["type"]), ("SS 304", "Closed & ground", "Compression"))
        short = _values("Spring ID 15, OD 20, FL 45, 10 coils, music wire. Quantity: 1000")
        self.assertEqual((short["id"], short["od"], short["free_length"], short["total_coils"], short["material"]),
                         (Decimal(15), Decimal(20), Decimal(45), Decimal(10), "Music wire"))
        symbols = _values("Ø2 wire, 22 mm OD, L0=60, N=12, zinc plated, EN42")
        self.assertEqual((symbols["wire"], symbols["od"], symbols["free_length"], symbols["total_coils"], symbols["finish"]),
                         (Decimal(2), Decimal(22), Decimal(60), Decimal(12), "Zinc plated"))

    def test_words_that_merely_contain_id_or_od_are_not_read_as_sizes(self):
        v = _values("Kindly provide your best price for India. Paid 30 days. Product code 12.")
        self.assertNotIn("id", v)
        self.assertNotIn("od", v)

    def test_what_is_not_written_is_named_not_guessed(self):
        fig = S.spring_figures(_values("Spring OD 20, FL 50"))
        self.assertEqual(fig.missing, ["Wire dia", "Total coils"])
        self.assertIsNone(fig.weight_kg)


class TheGeometry(unittest.TestCase):
    def test_wire_from_od_and_id_and_the_weight_and_rate(self):
        fig = S.spring_figures({"od": 20, "id": 15, "total_coils": 8, "material": "SS 304"})
        self.assertEqual((fig.wire, fig.mean, fig.active_coils), (Decimal("2.5"), Decimal("17.5"), Decimal(6)))
        self.assertIn("wire = (OD − ID) ÷ 2 = 2.5 mm", fig.worked_out)
        self.assertEqual(fig.weight_kg, Decimal("0.01712"))           # π·17.5·8 mm of Ø2.5 wire at 7930 kg/m³
        self.assertEqual(fig.rate_n_per_mm, Decimal("10.48"))          # 69000·2.5⁴ / (8·17.5³·6)

    def test_id_from_od_and_wire_and_total_from_active(self):
        fig = S.spring_figures({"od": 22, "wire": 2, "active_coils": 10})
        self.assertEqual((fig.id, fig.total_coils), (Decimal(18), Decimal(12)))

    def test_the_line_wording(self):
        self.assertEqual(S.describe({**_values(ENQUIRY), "id": Decimal(15)}),
                         "Compression spring, wire 2.5 mm, OD 20 mm, ID 15 mm, FL 50 mm, 8 coils, SS 304, Closed & ground")


class TheFormulaSheet(unittest.TestCase):
    def test_the_sheet_prism_makes_reads_back_with_the_customers_figures(self):
        from openpyxl import load_workbook
        path = os.path.join(tempfile.mkdtemp(), "Springs formula sheet.xlsx")
        S.write_formula_sheet(path)
        book = load_workbook(path)
        self.assertEqual(book.sheetnames, ["Costs", "Materials", "How to fill"])
        book["Costs"]["C2"] = 1.2                                       # coiling per piece
        book["Costs"]["C7"] = 10                                        # overheads %
        for row in book["Materials"].iter_rows(min_row=2):
            if row[0].value == "SS 304":
                row[2].value = 310                                      # ₹ per kg
        book.save(path)
        sheet = S.read_formula_sheet(path, q)
        lines = S.cost_lines_for(sheet, "SS 304", q)
        self.assertEqual((lines[0].name, lines[0].basis, lines[0].rate), ("Wire — SS 304", q.PER_KG, Decimal(310)))
        self.assertEqual([l.name for l in lines[1:3]], ["Coiling", "End grinding"])
        done = q.cost_sheet(lines, weight_kg=Decimal("0.01712"), quantity=Decimal(500))
        self.assertEqual(done.total, q.rupees(Decimal("0.01712") * 500 * 310 + Decimal("1.2") * 500) * Decimal("1.1"))

    def test_a_material_without_a_rate_adds_no_wire_line(self):
        path = os.path.join(tempfile.mkdtemp(), "f.xlsx")
        S.write_formula_sheet(path)
        sheet = S.read_formula_sheet(path, q)
        self.assertEqual([l.name for l in S.cost_lines_for(sheet, "EN42", q)][0], "Coiling")


def _quote(state):
    settings = {"company": "Sample Springs", "signature": "R. Patel", "profile": dict(PROFILE),
                "terms": {"gst_percent": 18, "validity_days": 30, "payment": "30% advance", "delivery": "3 weeks"}}
    lines = [q.QuoteLine("Compression spring, wire 2.5 mm\nWeight 0.017 kg each", Decimal(500), "nos", Decimal("18.40"), "7320")]
    quote = autoquote.build_quotation({"inquiry": settings}, {"Customer": "Narmada Process", "Contact person": "Mr. Mehta",
                                                              "Inquiry no": "NPE/1189"}, [], lines)
    quote.buyer_state = state
    return quote, settings


class TheQuotationDocument(unittest.TestCase):
    def test_details_and_the_tax_split_within_and_across_states(self):
        quote, settings = _quote("Gujarat")
        self.assertEqual([l.description for l in quote.lines][-1], "Packing & Forwarding")
        self.assertEqual((quote.lines[-1].hsn, quote.lines[-1].amount), ("9985", Decimal("184.00")))   # 2% of 9,200
        page = documents.quotation_html(quote, settings)
        for words in ("GSTIN/UIN: 24ABCDE1234F1Z5", "SSP/QTN/", "CGST @ 9%", "SGST @ 9%", "Kind Attn", "Mr. Mehta",
                      "Prices ex-works.", "Tolerances as per IS 7906.", "SUBJECT TO VADODARA JURISDICTION", "ssp@bank",
                      "Bank of Baroda", "INR "):
            self.assertIn(words, page)
        self.assertNotIn("IGST", page)
        other, settings = _quote("Maharashtra")
        page = documents.quotation_html(other, settings)
        self.assertIn("IGST @ 18%", page)
        self.assertNotIn("CGST", page)

    def test_the_halves_add_back_to_the_single_gst(self):
        lines = P.tax_lines(Decimal("100.01"), Decimal(18), "Gujarat", "Gujarat", q.rupees)
        self.assertEqual(sum(a for _l, _r, a in lines), q.rupees(Decimal("100.01") * Decimal("0.18")))

    def test_without_details_it_is_still_the_full_layout_with_the_missing_parts_left_out(self):
        """Changed 23-Dec-2026 (was "the plain quotation is unchanged"): the owner wants ONE format, the full Indian one, for every business. What is not
        set is left out, never a blank, a placeholder, or a guess between CGST/SGST and IGST."""
        quote, settings = _quote("Gujarat")
        settings = {**settings, "profile": {}}
        page = documents.quotation_html(quote, settings)
        self.assertNotIn("GSTIN", page)
        for words in ("QUOTATION", "Quotation No.", "Description of Goods", "HSN/SAC", "Amount Chargeable (in words)", "Authorised Signatory"):
            self.assertIn(words, page)
        self.assertNotIn("Your GSTIN", page)
        self.assertNotIn("CGST", page)
        self.assertNotIn("IGST", page)
        self.assertIn("GST @ 18%", page)

    def test_the_printed_number(self):
        self.assertEqual(P.printed_number("QTN/26-27/0147", "AEW/QTN/{fy}/{n}"), "AEW/QTN/26-27/0147")
        self.assertEqual(P.printed_number("QTN/26-27/0147-R1", "AEW/QTN/{fy}/{n}"), "AEW/QTN/26-27/0147 Rev. 1")
        self.assertEqual(P.printed_number("QTN/26-27/0147", ""), "QTN/26-27/0147")

    def test_gstin_and_state(self):
        self.assertEqual(P.state_from_gstin("27AACCN5678M1Z2"), "Maharashtra")
        self.assertEqual(P.gstin_problem("24ABCDE1234F1Z5"), "")
        self.assertTrue(P.gstin_problem("24ABC"))


class TheSetup(unittest.TestCase):
    def test_the_details_form_keeps_what_was_typed_and_reads_the_state_off_the_gstin(self):
        form = ProfileForm({})
        self.addCleanup(form.deleteLater)
        form.gstin.setText("")
        form._gstin_typed("27aaccn5678m1z2")
        self.assertEqual((form.gstin.text(), form.state.currentData()), ("27AACCN5678M1Z2", "Maharashtra"))
        form.number_format.setText("ABC/QTN/{fy}/{n}")
        self.assertIn("ABC/QTN/26-27/0147", form.number_preview.text())
        again = ProfileForm(PROFILE)
        self.addCleanup(again.deleteLater)
        v = again.value()
        self.assertEqual((v["gstin"], v["state"], v["advance_percent"], v["packing_percent"]), ("24ABCDE1234F1Z5", "Gujarat", 30, 2.0))

    def test_setup_saves_the_details_and_the_pack_and_makes_the_sheet(self):
        import addons.inquiry.setup as SETUP
        folder = tempfile.mkdtemp()
        cfg = {"inquiry": {"accounts": [{"address": "sales@acme.co.in", "password": "p", "host": "mail.acme.co.in"}], "folder": folder}}
        dlg = SETUP.InquirySetupDialog(cfg)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.tabs.count(), 5)
        dlg.pack_box.setCurrentIndex(dlg.pack_box.findData("springs"))
        sheet = os.path.join(folder, "springs.xlsx")
        with mock.patch.object(dlg, "_ask_sheet_path", lambda suggested: sheet):
            dlg.make_sheet_btn.click()
        self.assertTrue(os.path.isfile(sheet))
        self.assertEqual(dlg.cost_file.value(), sheet)
        dlg.profile_form.gstin.setText("24ABCDE1234F1Z5")
        with mock.patch.object(SETUP.CB.config, "save") as save, mock.patch.object(dlg, "accept"):
            dlg._save()
        saved = save.call_args[0][0]["inquiry"]
        self.assertEqual((saved["spec_pack"], saved["cost_sheet"], saved["profile"]["gstin"]), ("springs", sheet, "24ABCDE1234F1Z5"))

    def test_a_malformed_gstin_stops_the_save_on_its_step(self):
        import addons.inquiry.setup as SETUP
        cfg = {"inquiry": {"accounts": [{"address": "a@b.in", "password": "p", "host": "h"}], "folder": tempfile.mkdtemp()}}
        dlg = SETUP.InquirySetupDialog(cfg)
        self.addCleanup(dlg.deleteLater)
        dlg.profile_form.gstin.setText("24ABC")
        with mock.patch.object(SETUP.CB.config, "save") as save, mock.patch.object(SETUP.QMessageBox, "information"):
            dlg._save()
        save.assert_not_called()
        self.assertEqual(dlg.tabs.currentIndex(), 4)


class TheQuoteWindow(unittest.TestCase):
    def test_the_sizes_fill_the_weight_and_the_wording_and_the_buyers_state_reaches_the_quote(self):
        from core import mailflow, register
        from addons.inquiry import dialog as UI
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_inquiry_ui import message, ready_cfg
        folder = tempfile.mkdtemp()
        sheet = os.path.join(folder, "springs.xlsx")
        S.write_formula_sheet(sheet)
        from openpyxl import load_workbook
        book = load_workbook(sheet)
        for row in book["Materials"].iter_rows(min_row=2):
            if row[0].value == "SS 304":
                row[2].value = 310
        book["Costs"]["C2"] = 1.2
        book.save(sheet)
        cfg = ready_cfg(folder)
        cfg["inquiry"].update(cost_sheet=sheet, spec_pack="springs", profile=dict(PROFILE))
        row = register.from_message(message(body=ENQUIRY))
        row["Notes"] = ENQUIRY                  # in use the mail body is in the enquiry folder's history; the row carries it here
        register.save([row], mailflow.Paths(folder).register_csv)
        parent = UI.InquiryDialog(cfg)
        self.addCleanup(parent.deleteLater)
        parent._refresh_register()
        win = UI.QuotationDialog(cfg, parent._register_rows[0], [], parent, cost_lines=q.load_cost_lines(sheet))
        self.addCleanup(win.deleteLater)
        self.assertIsNotNone(win.spec_box)
        self.assertEqual(win._mode(), "cost")
        self.assertEqual(win.weight.text(), "0.01712")
        self.assertTrue(win.description.text().startswith("Compression spring, wire 2.5 mm, OD 20 mm, ID 15 mm"))
        self.assertEqual(win.cost_lines[0].name, "Wire — SS 304")
        self.assertIsNotNone(win.quote)
        win.buyer_state.setCurrentIndex(win.buyer_state.findData("Maharashtra"))
        self.assertEqual(win.quote.buyer_state, "Maharashtra")
        win.spec_box.edits["wire"].setText("3")                         # a correction flows through
        self.assertTrue(win.description.text().startswith("Compression spring, wire 3 mm"))


if __name__ == "__main__":
    unittest.main()
