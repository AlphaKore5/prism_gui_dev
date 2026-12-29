"""Inquiry: one quotation layout for everyone (the owner, 23-Dec-2026).

He compared the PDF a business with no Setup → Quotation details gets (a bare table: no HSN, no tax by code, no amount in words, no terms) with the full Indian
layout and said the full one is the format to generate. So the quotation PDF is the full layout for every business; what is set is printed, what is not is left out.
Pinned on a quotation from a business that set nothing but its name: the sections of the full layout are all there, no blank or placeholder is printed, and tax is one
GST line (not a guess between CGST+SGST and IGST) until a state is set, after which it splits as before. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons.inquiry import documents  # noqa: E402

_app = QApplication.instance() or QApplication([])      # drawing the PDF needs one (without it fonts are missing and the process can die)

# Same cause as test_inquiry_files: no system font offscreen, so a PDF has no extractable text unless Prism's vendored fonts are loaded, as at start-up.
import theme  # noqa: E402
theme.load_fonts()

quoting = CB.get_quoting()
SETTINGS = {"company": "Sandbox Engineering", "signature": "Sales"}


def quote(**kw):
    q = quoting.Quotation(number="QTN/26-27/0103", date=date(2026, 12, 23), customer="Shakti Auto Industries", contact="Rakesh Patel",
                          email="purchase@shaktiauto.in", inquiry_no="INQ/26-27/0001",
                          lines=[quoting.QuoteLine("Office chair mesh back", Decimal(40), "nos", Decimal("237.50"), "9401", basis="rate list"),
                                 quoting.QuoteLine("Office chair leather", Decimal(10), "nos", Decimal("380"), "", basis="rate list")],
                          terms=quoting.Terms(payment="50% advance", delivery="10 days", validity_days=7))
    for k, v in kw.items():
        setattr(q, k, v)
    return q


def text(path):
    from pypdf import PdfReader
    return " ".join(" ".join(page.extract_text().split()) for page in PdfReader(path).pages)


class TheSections(unittest.TestCase):
    def test_every_section_of_the_full_layout_is_there_for_a_business_with_no_details(self):
        page = documents.quotation_html(quote(), SETTINGS)
        for words in ("QUOTATION", "Sandbox Engineering", "Buyer", "Shakti Auto Industries", "Kind Attn: Rakesh Patel", "purchase@shaktiauto.in",
                      "Quotation No.", "QTN/26-27/0103", "Dated", "23-Dec-2026", "Buyer&#x27;s Enquiry Ref.", "INQ/26-27/0001", "Valid Till", "30-Dec-2026",
                      "Mode/Terms of Payment", "50% advance", "Terms of Delivery", "10 days", "Subject:", "Quotation for Office chair mesh back and more",
                      "Sl No.", "Description of Goods", "HSN/SAC", "Quantity", "Rate", "per", "Amount", "9401", "40 Nos", "237.50", "9,500.00",
                      "Taxable value", "Total", "15,694.00", "Amount Chargeable (in words)", "INR Fifteen Thousand Six Hundred Ninety Four Only",
                      "Tax Amount (in words)", "Declaration", "for Sandbox Engineering", "Authorised Signatory", "This is a Computer Generated Document"):
            self.assertIn(words, page, words)

    def test_what_is_not_set_is_left_out_not_blanked(self):
        page = documents.quotation_html(quote(), SETTINGS)
        for absent in ("GSTIN", "Company&#x27;s PAN", "Bank Details", "Advance with order", "UPI", "JURISDICTION", "State Name", "Quotation prepared by",
                       "border:1px dashed #d97706", "Your ", "{yy}", "{n}", "{fy}", "None"):
            self.assertNotIn(absent, page, absent)

    def test_tax_is_one_line_until_a_state_is_set(self):
        page = documents.quotation_html(quote(), SETTINGS)
        self.assertIn("GST @ 18%", page)
        self.assertNotIn("CGST", page)
        self.assertNotIn("IGST", page)
        self.assertIn("2,394.00", page)                                   # 13,300 x 18%

    def test_the_tax_by_code_table_follows_the_single_line(self):
        page = documents.quotation_html(quote(), SETTINGS)
        self.assertIn("Taxable Value", page)
        after = page.split("Taxable Value")[1]
        self.assertIn(">GST</th>", after)
        self.assertIn("18%", after)

    def test_with_a_state_it_splits_as_before(self):
        same = documents.quotation_html(quote(), {**SETTINGS, "profile": {"state": "Gujarat"}})
        self.assertIn("CGST @ 9%", same)
        self.assertIn("SGST @ 9%", same)
        other = documents.quotation_html(quote(buyer_state="Maharashtra"), {**SETTINGS, "profile": {"state": "Gujarat"}})
        self.assertIn("IGST @ 18%", other)

    def test_the_total_is_the_same_whichever_way_tax_is_shown(self):
        q = quote()
        self.assertEqual(q.total, Decimal("15694.00"))
        for settings in (SETTINGS, {**SETTINGS, "profile": {"state": "Gujarat"}}):
            self.assertIn("15,694.00", documents.quotation_html(q, settings))

    def test_a_business_with_no_name_at_all_still_prints(self):
        page = documents.quotation_html(quote(), {})
        self.assertIn("Description of Goods", page)
        self.assertNotIn("for </b>", page)

    def test_customer_text_is_still_escaped(self):
        page = documents.quotation_html(quote(customer="KJ <Pharmatech> & Co"), SETTINGS)
        self.assertIn("KJ &lt;Pharmatech&gt; &amp; Co", page)
        self.assertNotIn("<Pharmatech>", page)

    def test_the_details_that_are_set_still_print(self):
        profile = {"address": "Plot 42, GIDC Makarpura", "gstin": "24AAACS1234F1Z5", "state": "Gujarat", "pan": "BUKHPA3323",
                   "bank_name": "State Bank of India", "terms_text": "Warranty 1 year", "jurisdiction": "Vadodara"}
        page = documents.quotation_html(quote(), {**SETTINGS, "profile": profile})
        for words in ("Plot 42, GIDC Makarpura", "GSTIN/UIN: 24AAACS1234F1Z5", "BUKHPA3323", "State Bank of India", "Warranty 1 year",
                      "SUBJECT TO VADODARA JURISDICTION"):
            self.assertIn(words, page, words)


class ThePDF(unittest.TestCase):
    def test_the_pdf_a_business_with_no_details_gets_is_the_full_layout(self):
        _csv, pdf = documents.quotation_files(quote(), SETTINGS, tempfile.mkdtemp())
        self.assertTrue(pdf)
        got = text(pdf)
        for words in ("QUOTATION", "Quotation No.", "Description of Goods", "HSN/SAC", "Amount Chargeable (in words)", "Authorised Signatory",
                      "15,694.00", "INR"):            # the amount in words is pinned on the HTML: "fi" and "ff" become ligature glyphs in PDF text
            self.assertIn(words, got, words)
        self.assertNotIn("Subtotal", got)


if __name__ == "__main__":
    unittest.main()
