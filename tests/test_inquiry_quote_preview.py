"""Setup › Quotation details: the preview of the quotation (4-Dec-2026, Hitarth: "when the details are in, it should look like a
proper quotation — put a demo at the bottom of setup"). These hold it to:

  · the preview drawing the full layout with whatever is filled in, and every missing detail as a marked blank;
  · a quotation that is SENT never carrying a blank;
  · tax shown by HSN code, as Tally prints it;
  · the badge counting what is missing, and "Fill the missing details" putting the cursor in the first empty one.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge  # noqa: F401,E402
from addons.inquiry import documents  # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)

BLANK = "border:1px dashed #d97706"
SETTINGS = {"company": "Shree Ambica Engineering Works",
            "terms": {"gst_percent": 18, "validity_days": 15, "payment": "30% advance", "delivery": "2-3 weeks"},
            "profile": {"address": "Plot 412, GIDC Makarpura", "state": "Gujarat", "prepared_by": "Priya Shah"}}


class ThePreviewQuotation(unittest.TestCase):
    def test_missing_details_are_marked_blanks_in_the_preview_only(self):
        quote = documents.sample_quote(SETTINGS)
        preview = documents.full_quotation_html(quote, SETTINGS, preview=True)
        for words in ("Your GSTIN", "Your PAN", "Bank name · A/c · IFSC", "UPI ID and the advance you ask", "Your jurisdiction city"):
            self.assertIn(words, preview)
        self.assertIn(BLANK, preview)
        sent = documents.full_quotation_html(quote, SETTINGS)
        self.assertNotIn(BLANK, sent)
        self.assertNotIn("Your GSTIN", sent)

    def test_filled_details_print_and_are_not_blanks(self):
        settings = {**SETTINGS, "profile": {**SETTINGS["profile"], "gstin": "24AAXFS1234K1Z5", "pan": "AAXFS1234K",
                                            "bank_name": "Bank of Baroda", "jurisdiction": "Vadodara"}}
        page = documents.full_quotation_html(documents.sample_quote(settings), settings, preview=True)
        for words in ("24AAXFS1234K1Z5", "AAXFS1234K", "Bank of Baroda", "SUBJECT TO VADODARA JURISDICTION"):
            self.assertIn(words, page)
        for blank in ("Your GSTIN", "Your PAN", "Your jurisdiction city"):
            self.assertNotIn(blank, page)

    def test_tax_by_hsn_code(self):
        page = documents.full_quotation_html(documents.sample_quote(SETTINGS), SETTINGS)
        self.assertIn("Taxable Value", page)
        self.assertIn("CGST @ 9%", page)
        self.assertIn("9403", page)

    def test_what_is_missing(self):
        keys = [k for k, _label in documents.missing(SETTINGS)]
        self.assertIn("gstin", keys)
        self.assertNotIn("address", keys)
        self.assertNotIn("company", keys)
        self.assertEqual(documents.missing({"profile": {}})[0][0], "company")


class TheSetupTab(unittest.TestCase):
    def form(self, saved=None):
        from addons.inquiry.profile_setup import ProfileForm
        f = ProfileForm(saved if saved is not None else SETTINGS["profile"],
                        context=lambda: {"company": SETTINGS["company"], "terms": SETTINGS["terms"]})
        self.addCleanup(f.deleteLater)
        return f

    def test_the_badge_counts_whats_missing(self):
        f = self.form()
        n = len(documents.missing({**SETTINGS, "profile": f.value()}))
        self.assertEqual(f.missing_badge.text(), f"{n} details missing")

    def test_opening_it_draws_the_quotation_with_the_tabs_details(self):
        f = self.form()
        f.preview_toggle.setChecked(True)
        text = f.preview.toPlainText()
        self.assertIn("Shree Ambica Engineering Works", text)
        self.assertIn("Your GSTIN", text)

    def test_typing_a_detail_takes_its_blank_away(self):
        f = self.form()
        f.preview_toggle.setChecked(True)
        f.gstin.setText("24AAXFS1234K1Z5")
        f.refresh_preview()                     # what the typing timer calls
        self.assertNotIn("Your GSTIN", f.preview.toPlainText())

    def test_fill_the_missing_details_goes_to_the_first_empty_one(self):
        f = self.form()
        asked = []
        f.gstin.setFocus = lambda *a: asked.append("gstin")     # an offscreen window takes no real focus
        f.focus_missing()
        self.assertEqual(asked, ["gstin"])


if __name__ == "__main__":
    unittest.main()
