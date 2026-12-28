"""Inquiry: the TallyPrime-style quotation of the owner's template (23-Dec-2026, "this is the ideal template ... make it better").

Pinned from his sample: seller block with logo/GSTIN/state/contact; Consignee (Ship to) and Buyer (Bill to) with address, GSTIN, state and code, Kind Attn with phone, Place of
Supply; the header grid (number with Rev., Dated, enquiry ref and date, validity in days, other reference, dispatch, destination, payment, delivery); items with a per
column; packing & forwarding, discount, freight and each tax inside the table; Total with the quantities by unit; "INR … Only"; tax by HSN with rate and amount per tax, a
total row, and the paise that add back exactly; the advance with its UPI QR; terms; declaration; E. & O.E.; the footer never split across two pages. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])
import theme  # noqa: E402
theme.load_fonts()

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import buyer_details as BD  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import documents as D  # noqa: E402
from addons.inquiry import profile as P  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

quoting = CB.get_quoting()
PROFILE = {"address": "Plot No. 412, GIDC Makarpura, Vadodara - 390010", "gstin": "24AAXFS1234K1Z5", "state": "Gujarat", "phone": "+91 98250 00000",
           "email": "sales@ambicaeng.example", "pan": "AAXFS1234K", "bank_name": "Bank of Baroda", "account_no": "XXXX XXXX 4567",
           "branch": "Makarpura, Vadodara", "ifsc": "BARB0XXXXXX", "upi_id": "ambicaeng@xxxbank", "advance_percent": "30",
           "number_format": "AEW/QTN/{fy}/{n}", "dispatch": "By road, our transporter", "prepared_by": "Priya Shah, Sales", "jurisdiction": "Vadodara",
           "terms_text": "Warranty 12 months\nGoods once dispatched will not be taken back"}
SETTINGS = {"company": "Shree Ambica Engineering Works", "signature": "Priya Shah", "profile": PROFILE}
VALUES = {"address": "2nd Floor, Shivam Complex, GIDC Ankleshwar - 393002", "gstin": "24AAACN5678M1Z2",
          "ship_to": "Plot D-2/18, GIDC Dahej-II, Bharuch - 392130", "other_ref": "Your call 14-Nov", "destination": "Dahej"}


def quote(state="Gujarat", values=VALUES, extra_lines=()):
    q = quoting.Quotation(number="QTN/26-27/0147", date=date(2026, 11, 28), customer="Narmada Process Equipments", contact="Mr. Rakesh Mehta",
                          email="rakesh@narmada.example", inquiry_no="NPE/PUR/ENQ/1189",
                          lines=[quoting.QuoteLine("Ball Valve\nFull bore\nMake: AEW", Decimal(20), "Nos", Decimal("4850"), "8481"),
                                 quoting.QuoteLine("Pipe Support Bracket", Decimal(150), "Nos", Decimal("380"), "7308"),
                                 quoting.QuoteLine("Pressure Gauge", Decimal(12), "Nos", Decimal("1650"), "9026"),
                                 quoting.QuoteLine("Installation", Decimal(1), "Job", Decimal("25000"), "9987"),
                                 quoting.QuoteLine("Packing & Forwarding", Decimal(1), "lot", Decimal("2000"), "9985"), *extra_lines],
                          terms=quoting.Terms(gst_percent=Decimal(18), payment="30% advance", delivery="FOR site. Lead time 3-4 weeks", validity_days=30))
    q.buyer_state = state
    BD.apply(q, {"Phone": "+91 99090 00000", "Date received": "24-11-2026"}, values)
    return q


class TheNumbers(unittest.TestCase):
    def test_amount_in_words_is_tallys(self):
        self.assertEqual(D._inr_words("231221"), "INR Two Lakh Thirty One Thousand Two Hundred Twenty One Only")
        self.assertEqual(D._inr_words("15694.00"), "INR Fifteen Thousand Six Hundred Ninety Four Only")
        self.assertEqual(D._inr_words("10379.52"), "INR Ten Thousand Three Hundred Seventy Nine and Fifty Two Paise Only")
        self.assertEqual(D._inr_words("12500000"), "INR One Crore Twenty Five Lakh Only")

    def test_quantities_by_unit(self):
        q = quote()
        goods = [l for l in q.lines if not l.description.startswith("Packing")]
        self.assertEqual(D._units_total(goods), "182 Nos + 1 Job")
        self.assertEqual(D._units_total([]), "")

    def test_the_tax_by_code_adds_back_to_the_quotations_own_tax(self):
        rows = D._split_tax([Decimal("33.333"), Decimal("33.333"), Decimal("33.334")], Decimal("100.00"), quoting.rupees)
        self.assertEqual(sum(rows), Decimal("100.00"))
        self.assertEqual(D._split_tax([], Decimal("5"), quoting.rupees), [])

    def test_the_number_format_tokens(self):
        f = lambda fmt: P.printed_number("QTN/26-27/0147", fmt)  # noqa: E731
        self.assertEqual(f("AEW/QTN/{fy}/{n}"), "AEW/QTN/26-27/0147")
        self.assertEqual(f("SGS/QTN/{yy}-{n}"), "SGS/QTN/26-0147")
        self.assertEqual(f("{yyyy}/{n}"), "2026/0147")
        self.assertEqual(f("X/{nonsense}/{n}"), "X//0147")                     # never a raw "{...}" on a customer's quotation
        self.assertEqual(P.printed_number("QTN/26-27/0147-R1", "A/{fy}/{n}"), "A/26-27/0147 Rev. 1")
        self.assertEqual(f(""), "QTN/26-27/0147")


class TheSections(unittest.TestCase):
    def page(self, q=None, settings=SETTINGS):
        return D.quotation_html(q or quote(), settings)

    def test_every_block_of_the_template_is_there(self):
        page = self.page()
        for words in ("QUOTATION", "Shree Ambica Engineering Works", "GSTIN/UIN: 24AAXFS1234K1Z5", "State Name: Gujarat, Code: 24", "Contact: +91 98250 00000",
                      "E-Mail: sales@ambicaeng.example", "Consignee (Ship to)", "Plot D-2/18, GIDC Dahej-II, Bharuch - 392130", "Buyer (Bill to)",
                      "2nd Floor, Shivam Complex", "GSTIN/UIN: 24AAACN5678M1Z2", "Kind Attn: Mr. Rakesh Mehta · +91 99090 00000", "Place of Supply: Gujarat (24)",
                      "Quotation No.", "AEW/QTN/26-27/0147", "Dated", "28-Nov-2026", "Buyer&#x27;s Enquiry Ref.", "NPE/PUR/ENQ/1189", "Enquiry Dated", "24-Nov-2026",
                      "Valid Till", "28-Dec-2026 (30 days)", "Other Ref.", "Your call 14-Nov", "Dispatched through", "By road, our transporter", "Destination", "Dahej",
                      "Mode/Terms of Payment", "30% advance", "Terms of Delivery", "FOR site. Lead time 3-4 weeks", "Subject:",
                      "Sl No.", "Description of Goods", "HSN/SAC", "Quantity", "Rate", ">per<", "Amount", "20 Nos", "Total Tax Amount",
                      "Amount Chargeable (in words)", "Tax Amount (in words)", "Company&#x27;s PAN", "AAXFS1234K", "Bank of Baroda", "Scan to pay advance (any UPI app)",
                      "Terms &amp; Conditions", "Warranty 12 months", "Declaration", "Quotation prepared by", "Authorised Signatory", "SUBJECT TO VADODARA JURISDICTION",
                      "E. &amp; O.E."):
            self.assertIn(words, page, words)

    def test_the_consignee_appears_only_when_there_is_one(self):
        page = self.page(quote(values={**VALUES, "ship_to": ""}))
        self.assertNotIn("Consignee", page)
        self.assertIn(">Buyer<", page)
        self.assertNotIn("Buyer (Bill to)", page)

    def test_detail_lines_stay_on_their_own_lines(self):
        page = self.page()
        self.assertIn("Full bore<br/>Make: AEW", page)

    def test_packing_is_a_charge_under_the_goods_not_a_numbered_item(self):
        page = self.page()
        self.assertEqual(page.count(">Packing &amp; Forwarding<"), 1)
        body = page.split("Description of Goods")[1]
        self.assertLess(body.index("Pressure Gauge"), body.index("Packing &amp; Forwarding"))
        self.assertLess(body.index("Packing &amp; Forwarding"), body.index("Taxable value"))
        self.assertNotIn(">5</td>", body.split("Taxable value")[0])             # items are numbered 1-4; packing has no number

    def test_taxes_sit_inside_the_table_with_their_rate(self):
        page = self.page()
        self.assertIn("CGST @ 9%", page)
        self.assertIn("SGST @ 9%", page)
        self.assertIn("9 %", page)
        self.assertIn("182 Nos + 1 Job", page)

    def test_out_of_state_is_one_igst_line_and_the_place_of_supply_is_theirs(self):
        other = quote("Maharashtra", {**VALUES, "gstin": ""})
        page = self.page(other)
        self.assertIn("IGST @ 18%", page)
        self.assertNotIn("CGST", page)
        self.assertIn("Place of Supply: Maharashtra (27)", page)

    def test_the_hsn_table_has_rate_and_amount_per_tax_and_a_total_row(self):
        q = quote()
        page = self.page(q)
        for words in (">CGST<", ">SGST/UTGST<", ">Rate<", ">Amount<", ">Total Tax Amount<"):
            self.assertIn(words, page, words)
        tax_total = q.gst
        hsn = page.split(">Total Tax Amount<")[1]
        self.assertIn(quoting.indian_currency(q.taxable), hsn)
        self.assertIn(quoting.indian_currency(tax_total), hsn)
        self.assertIn(quoting.indian_currency(tax_total / 2), hsn)

    def test_the_hsn_rows_add_back_to_the_quotes_tax_even_when_a_discount_makes_paise(self):
        q = quote()
        q.terms.discount_percent = Decimal("3.33")
        page = self.page(q)
        self.assertIn(quoting.indian_currency(q.gst), page)
        hsn = page.split(">Total Tax Amount<")[1]
        self.assertIn("<b>" + quoting.indian_currency(q.gst) + "</b>", hsn)

    def test_a_business_that_did_not_set_a_state_still_gets_one_gst_column(self):
        page = D.quotation_html(quote("", {}), {"company": "X"})
        self.assertIn(">GST<", page)
        self.assertNotIn("CGST", page)
        self.assertNotIn("Place of Supply", page)

    def test_validity_is_in_days_and_a_past_one_is_a_date_only(self):
        q = quote()
        q.terms.validity_days = 0
        self.assertNotIn("(0 days)", self.page(q))


class TheQR(unittest.TestCase):
    def setUp(self):
        try:
            import segno  # noqa: F401
        except ImportError:
            self.skipTest("segno is not installed here; the build installs it from requirements.txt")

    def test_the_advance_has_a_qr_that_holds_the_upi_link(self):
        seen = {}
        import segno
        real = segno.make

        def spy(data, **kw):
            seen["data"] = data
            return real(data, **kw)
        with mock.patch.object(segno, "make", spy):
            page = D.quotation_html(quote(), SETTINGS)
        self.assertIn('src="data:image/png;base64,', page)
        self.assertTrue(seen["data"].startswith("upi://pay?pa=ambicaeng@xxxbank"))
        self.assertIn("am=", seen["data"])
        advance = quoting.rupees(quote().total * Decimal("0.30"))
        self.assertIn(f"am={advance:.2f}", seen["data"])
        self.assertIn("tn=AEW", seen["data"])
        self.assertIn("30% advance: Rs.", page)
        self.assertIn("Balance 70% against proforma invoice before dispatch.", page)

    def test_no_upi_id_or_no_advance_no_qr(self):
        for changes in ({"upi_id": ""}, {"advance_percent": "0"}, {"advance_percent": ""}):
            page = D.quotation_html(quote(), {**SETTINGS, "profile": {**PROFILE, **changes}})
            self.assertNotIn("data:image/png", page, changes)

    def test_a_full_advance_has_no_balance_line(self):
        page = D.quotation_html(quote(), {**SETTINGS, "profile": {**PROFILE, "advance_percent": "100"}})
        self.assertNotIn("Balance", page)

    def test_without_the_library_the_quotation_still_prints_with_the_text(self):
        with mock.patch.dict(sys.modules, {"segno": None}):
            page = D.quotation_html(quote(), SETTINGS)
        self.assertNotIn("data:image/png", page)
        self.assertIn("ambicaeng@xxxbank", page)


class ThePDF(unittest.TestCase):
    def pages(self, q, settings=SETTINGS):
        import pypdfium2 as pdfium
        _csv, pdf = D.quotation_files(q, settings, tempfile.mkdtemp())
        self.assertTrue(pdf)
        return [p.get_textpage().get_text_range() for p in pdfium.PdfDocument(pdf)]

    def test_a_page_that_only_just_spills_is_set_smaller_and_a_long_one_is_not(self):
        import pypdfium2 as pdfium
        from PySide6.QtCore import QSizeF
        from PySide6.QtGui import QTextDocument

        def body(n):
            return ('<html><body style="font-family: sans-serif; font-size: 8.5pt;">' + "<p>Line of the quotation</p>" * n
                    + "</body></html>")

        def count(n):
            out = os.path.join(tempfile.mkdtemp(), "x.pdf")
            self.assertTrue(D.html_pdf(body(n), "x", out))
            return len(pdfium.PdfDocument(out))
        lines = 1                                     # the first count that needs a second page on this machine's font
        while True:
            doc = QTextDocument()
            doc.setHtml(body(lines))
            doc.setPageSize(QSizeF(680, 1009))        # A4 less 15 mm margins at 96 dpi
            if doc.pageCount() > 1:
                break
            lines += 1
        self.assertEqual(count(lines), 1)
        self.assertGreater(count(lines * 2), 1)

    def test_a_short_quotation_is_one_page(self):
        pages = self.pages(quote(values={}))
        self.assertEqual(len(pages), 1)

    def test_the_signature_block_is_never_split_from_the_bank_and_terms(self):
        many = [quoting.QuoteLine(f"Fitting type {i}", Decimal(2), "Nos", Decimal(100 + i), "7307") for i in range(1, 15)]
        pages = self.pages(quote(extra_lines=many))
        holding = [i for i, text in enumerate(pages) if "Authorised Signatory" in text]
        self.assertEqual(len(holding), 1)
        text = pages[holding[0]]
        for words in ("PAN", "Bank of Baroda", "Declaration"):
            self.assertIn(words, text, words)
        self.assertTrue(any("Warranty 12 months" in t for t in pages))          # the terms are their own block and may follow on the next page

    def test_a_quotation_like_the_owners_sandbox_one_is_one_page_with_the_footer(self):
        """23-Dec-2026, from his two PDFs: a 2-item quotation had its whole footer pushed to a second page, leaving the first one half empty, while the setup
        preview (one page) showed it all. The footer is now two blocks (bank, QR, declaration and signature; then the terms), each moved only if it does not fit."""
        q = quote(values={"address": "2nd Floor, Shivam Complex, GIDC Ankleshwar - 393002", "gstin": "24AAACS5678M1Z2", "destination": "Ankleshwar"})
        q.lines = [l for l in q.lines if l.description in ("Ball Valve\nFull bore\nMake: AEW", "Pipe Support Bracket")]
        q.lines[0].description = "Office chair mesh back"
        pages = self.pages(q)
        self.assertEqual(len(pages), 1)
        self.assertIn("Authorised Signatory", pages[0])
        self.assertIn("Warranty 12 months", pages[0])

    def test_the_marker_is_removed_and_nothing_else_in_the_page_changes(self):
        html = D.full_quotation_html(quote(), SETTINGS)
        self.assertIn(D.KEEP_TOGETHER, html)
        from PySide6.QtGui import QTextDocument
        doc = QTextDocument()
        doc.setHtml(D._keep_together(html, 700, 1000))
        self.assertIn("Authorised Signatory", doc.toPlainText())
        self.assertNotIn("keep-together", doc.toPlainText())


class TheBuyerDetails(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def row(self, **kw):
        base = {"Customer": "Narmada Process Equipments", "Email": "Rakesh@Narmada.example", "Date received": "24-11-2026", "Phone": "+91 99090 00000"}
        base.update(kw)
        return base

    def test_it_is_remembered_on_the_row_and_for_the_buyer(self):
        row = self.row()
        BD.remember(self.folder, row, VALUES)
        self.assertEqual((row["Buyer address"], row["Buyer GSTIN"], row["Their reference"], row["Destination"]),
                         (VALUES["address"], VALUES["gstin"], "Your call 14-Nov", "Dahej"))
        again = BD.recall(self.folder, self.row())
        self.assertEqual((again["address"], again["gstin"], again["ship_to"]), (VALUES["address"], VALUES["gstin"], VALUES["ship_to"]))
        self.assertEqual((again["other_ref"], again["destination"]), ("", ""))       # one enquiry's, not the buyer's

    def test_the_row_beats_the_book_and_a_blank_clears_the_row_but_not_the_book(self):
        BD.remember(self.folder, self.row(), VALUES)
        row = self.row(**{"Buyer address": "Another address"})
        self.assertEqual(BD.recall(self.folder, row)["address"], "Another address")
        BD.remember(self.folder, row, {**VALUES, "address": ""})
        self.assertNotIn("Buyer address", row)
        self.assertEqual(BD.recall(self.folder, self.row())["address"], VALUES["address"])

    def test_the_book_finds_a_buyer_by_name_when_the_address_differs(self):
        BD.remember(self.folder, self.row(), VALUES)
        other = self.row(Email="purchase2@narmada.example")
        self.assertEqual(BD.recall(self.folder, other)["gstin"], VALUES["gstin"])

    def test_a_damaged_book_is_an_empty_one(self):
        with open(os.path.join(self.folder, BD.FILENAME), "w") as f:
            f.write("{nope")
        self.assertEqual(BD.recall(self.folder, self.row())["address"], "")
        BD.remember(self.folder, self.row(), VALUES)
        self.assertEqual(BD.recall(self.folder, self.row())["address"], VALUES["address"])

    def test_text_is_tidied(self):
        self.assertEqual(BD._clean("  Plot  1 \n\n\tGIDC   Vadodara  \n"), "Plot 1\nGIDC Vadodara")

    def test_the_gstin_gives_the_state_when_it_is_well_formed(self):
        self.assertEqual(BD.gstin_state("27AAACN5678M1Z2"), "Maharashtra")
        self.assertEqual(BD.gstin_state("27AAACN5678"), "")
        self.assertEqual(BD.gstin_state(""), "")
        self.assertNotEqual(BD.problem({"gstin": "123"}), "")
        self.assertEqual(BD.problem({"gstin": ""}), "")

    def test_apply_does_not_override_a_state_already_chosen(self):
        q = quote("Gujarat", {"gstin": "27AAACN5678M1Z2"})
        self.assertEqual(q.buyer_state, "Gujarat")
        q2 = quoting.Quotation(number="QTN/26-27/1", date=date(2026, 11, 28))
        BD.apply(q2, {}, {"gstin": "27AAACN5678M1Z2"})
        self.assertEqual(q2.buyer_state, "Maharashtra")


class TheQuoteWindow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.cfg["inquiry"]["profile"] = dict(PROFILE)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def window(self, **row_extra):
        body = "1128K x 40\n1129K x 10"
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        row.update(row_extra)
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_the_fields_start_from_what_is_known(self):
        BD.remember(self.folder, {"Customer": "Shakti Auto Industries", "Email": "purchase@shaktiauto.in"}, VALUES)
        q = self.window()
        self.assertEqual(q.buyer_gstin.text(), VALUES["gstin"])
        self.assertEqual(q.buyer_address.toPlainText(), VALUES["address"])
        self.assertEqual(q.quote.buyer_gstin, VALUES["gstin"])

    def test_typing_an_out_of_state_gstin_switches_the_tax_to_igst(self):
        q = self.window()
        self.assertEqual([l for l, _r, _a in D.P.tax_lines(q.quote.taxable, Decimal(18), "Gujarat", q.quote.buyer_state, quoting.rupees)], ["CGST", "SGST"])
        q.buyer_gstin.setText("27AAACN5678M1Z2")
        self.assertEqual(q.buyer_state.currentData(), "Maharashtra")
        self.assertEqual(q.quote.buyer_state, "Maharashtra")
        self.assertIn("IGST @ 18%", D.quotation_html(q.quote, {**self.cfg["inquiry"]}))

    def test_a_bad_gstin_is_said_and_changes_nothing(self):
        q = self.window()
        q.buyer_gstin.setText("123")
        self.assertIn("15 characters", q.buyer_gstin_note.text())
        self.assertEqual(q.buyer_state.currentData(), "Gujarat")
        q.buyer_gstin.setText("")
        self.assertEqual(q.buyer_gstin_note.text(), "")

    def test_the_details_reach_the_quotation_the_customer_gets(self):
        q = self.window()
        q.buyer_address.setPlainText("Plot 9, GIDC Vapi")
        q.ship_to.setPlainText("Warehouse, Silvassa")
        q.other_ref.setText("RFQ 77")
        q.destination.setText("Silvassa")
        page = D.quotation_html(q.quote, {**self.cfg["inquiry"]})
        for words in ("Plot 9, GIDC Vapi", "Consignee (Ship to)", "Warehouse, Silvassa", "RFQ 77", "Silvassa"):
            self.assertIn(words, page, words)

    def test_sending_or_saving_remembers_them_for_this_buyer(self):
        q = self.window()
        q.buyer_address.setPlainText("Plot 9, GIDC Vapi")
        q.buyer_gstin.setText("24AAACN5678M1Z2")
        q.destination.setText("Vapi")
        with mock.patch.object(CB.config, "save_artifact"):
            q._finish(send=False)
        self.assertEqual(q.row["Buyer address"], "Plot 9, GIDC Vapi")
        self.assertEqual(q.row["Destination"], "Vapi")
        again = BD.recall(self.folder, {"Customer": q.row["Customer"], "Email": q.row["Email"]})
        self.assertEqual((again["address"], again["gstin"], again["destination"]), ("Plot 9, GIDC Vapi", "24AAACN5678M1Z2", ""))

    def test_the_enquiry_date_and_phone_come_from_the_row(self):
        q = self.window(**{"Phone": "+91 98980 11111", "Date received": "20-11-2026"})
        self.assertEqual(q.quote.enquiry_date, date(2026, 11, 20))
        self.assertEqual(q.quote.buyer_phone, "+91 98980 11111")


if __name__ == "__main__":
    unittest.main()
