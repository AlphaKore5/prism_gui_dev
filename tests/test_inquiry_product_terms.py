"""Inquiry: a different set of terms for each product line (competitor gap G10, 23-Dec-2026).

product_terms.csv matches the rate list's Group column to a payment, delivery, validity, intro and terms. Pinned: the file's reading, that the FIRST item's group
decides, that blank cells keep the usual terms, that the PDF's numbered terms are replaced only when the line has its own, that the intro joins the covering mail
(manual and automatic), and that without the file nothing changes. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import autoquote, documents  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import product_terms as T  # noqa: E402
from test_autoquote import _FakeSendWorker  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()
RATES = "Code,Description,Unit,Rate,Group\n1128K,Office chair mesh back,nos,250,Chairs\n1129K,Office chair leather,nos,400,Chairs\nT-55,Meeting table,nos,9000,Tables\nZ-1,Loose item,nos,5,\n"
FILE = ("Group,Payment,Delivery,Validity days,Intro,Terms\n"
        "Chairs,50% advance,10 days,7,Chairs are dispatched from stock.,Warranty 1 year;Freight extra\n"
        "Tables,,6 weeks,,,\n")


def write(folder, text):
    with open(os.path.join(folder, T.FILENAME), "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)


class TheFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_no_file_no_terms(self):
        self.assertEqual(T.load(self.folder), {})
        self.assertEqual(T.load(""), {})

    def test_it_is_read(self):
        write(self.folder, FILE)
        got = T.load(self.folder)
        chairs = got["chairs"]
        self.assertEqual((chairs.payment, chairs.delivery, chairs.validity, chairs.intro, chairs.terms),
                         ("50% advance", "10 days", 7, "Chairs are dispatched from stock.", ["Warranty 1 year", "Freight extra"]))
        self.assertEqual((got["tables"].payment, got["tables"].delivery, got["tables"].validity), ("", "6 weeks", None))

    def test_validity_must_be_a_sensible_number_of_days(self):
        write(self.folder, "Group,Validity days,Delivery\nA,10 days,x\nB,0,x\nC,999,x\nD,abc,x\n")
        got = T.load(self.folder)
        self.assertEqual([got[k].validity for k in "abcd"], [10, None, None, None])

    def test_the_first_row_of_a_group_wins_and_empty_rows_are_skipped(self):
        write(self.folder, "Group,Payment\nA,first\nA,second\nB,\n,orphan\n")
        got = T.load(self.folder)
        self.assertEqual(list(got), ["a"])
        self.assertEqual(got["a"].payment, "first")

    def test_a_file_without_a_group_column_or_with_bad_bytes_is_nothing(self):
        write(self.folder, "Name,Payment\nx,y\n")
        self.assertEqual(T.load(self.folder), {})
        with open(os.path.join(self.folder, T.FILENAME), "wb") as f:
            f.write(b"\xff\xfe\x00junk\x80")
        self.assertEqual(T.load(self.folder), {})

    def test_the_template_is_made_once(self):
        path = T.ensure_template(self.folder)
        self.assertEqual(len(T.load(self.folder)), 2)
        write(self.folder, "Group,Payment\nA,mine\n")
        self.assertEqual(T.ensure_template(self.folder), path)
        self.assertEqual(list(T.load(self.folder)), ["a"])

    def test_terms_may_be_separated_by_semicolons_or_lines(self):
        write(self.folder, 'Group,Terms\nA,"one;two\nthree"\n')
        self.assertEqual(T.load(self.folder)["a"].terms, ["one", "two", "three"])


class TheChoiceAndApply(unittest.TestCase):
    def test_the_first_items_group_decides_case_insensitively(self):
        folder = tempfile.mkdtemp()
        write(folder, FILE)
        entries = T.load(folder)
        item = lambda g: SimpleNamespace(group=g)  # noqa: E731
        self.assertEqual(T.for_items(entries, [item(" CHAIRS "), item("Tables")]).delivery, "10 days")
        self.assertEqual(T.for_items(entries, [item("Tables"), item("Chairs")]).delivery, "6 weeks")
        self.assertIsNone(T.for_items(entries, [item("Unknown")]))
        self.assertIsNone(T.for_items(entries, [item("")]))
        self.assertIsNone(T.for_items(entries, []))
        self.assertIsNone(T.for_items({}, [item("Chairs")]))

    def test_blank_cells_keep_the_usual_terms(self):
        folder = tempfile.mkdtemp()
        write(folder, FILE)
        quote = SimpleNamespace(terms=SimpleNamespace(payment="30 days", delivery="2 weeks", validity_days=15))
        T.apply(quote, T.load(folder)["tables"])
        self.assertEqual((quote.terms.payment, quote.terms.delivery, quote.terms.validity_days, quote.intro, quote.terms_override),
                         ("30 days", "6 weeks", 15, "", []))

    def test_none_clears_a_previous_choice(self):
        quote = SimpleNamespace(terms=SimpleNamespace(payment="p", delivery="d", validity_days=1), intro="old", terms_override=["old"])
        T.apply(quote, None)
        self.assertEqual((quote.intro, quote.terms_override), ("", []))


class _Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        rates = os.path.join(self.folder, "rates.csv")
        with open(rates, "w", encoding="utf-8") as f:
            f.write(RATES)
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = rates
        self.cfg["inquiry"]["profile"] = {"terms_text": "Standing term one\nStanding term two"}
        self.items = quoting.load_rates(rates)

    def window(self, body):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def page(self, q):
        return documents.full_quotation_html(q.quote, {**self.cfg["inquiry"], "company": "Acme"})


class TheQuoteWindow(_Base):
    def test_without_the_file_nothing_changes(self):
        q = self.window("1128K x 40\n1129K x 10")
        self.assertEqual((q.quote.terms.payment, q.quote.terms.delivery, q.quote.terms.validity_days), ("advance", "3 weeks", 15))
        self.assertEqual(q.quote.terms_override, [])
        self.assertIn("Standing term one", self.page(q))

    def test_a_product_line_changes_its_terms_and_the_pdf_list(self):
        write(self.folder, FILE)
        q = self.window("1128K x 40\n1129K x 10")
        self.assertEqual((q.quote.terms.payment, q.quote.terms.delivery, q.quote.terms.validity_days), ("50% advance", "10 days", 7))
        page = self.page(q)
        self.assertIn("Warranty 1 year", page)
        self.assertIn("Freight extra", page)
        self.assertNotIn("Standing term one", page)

    def test_the_intro_joins_the_covering_mail_after_the_thank_you(self):
        write(self.folder, FILE)
        body = self.window("1128K x 40\n1129K x 10").mail_body.toPlainText()
        parts = body.split("\n\n")
        self.assertEqual(parts[0], "Dear Sir,")
        self.assertIn("Thank you for your enquiry", parts[1])
        self.assertEqual(parts[2], "Chairs are dispatched from stock.")
        self.assertIn("Delivery: 10 days", body)

    def test_the_first_item_decides_and_another_line_keeps_the_usual_terms(self):
        write(self.folder, FILE)
        q = self.window("T-55 x 2\n1128K x 40")
        self.assertEqual((q.quote.terms.delivery, q.quote.terms.payment), ("6 weeks", "advance"))
        self.assertIn("Standing term one", self.page(q))                     # Tables has no terms of its own

    def test_an_item_with_no_group_uses_the_usual_terms(self):
        write(self.folder, FILE)
        q = self.window("please send Z-1 x 10")
        self.assertEqual(q.quote.terms.delivery, "3 weeks")

    def test_removing_the_first_line_changes_the_line(self):
        write(self.folder, FILE)
        q = self.window("1128K x 40\nT-55 x 2")
        self.assertEqual(q.quote.terms.delivery, "10 days")
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        self.assertEqual(q.quote.terms.delivery, "6 weeks")

    def test_the_single_item_form_too(self):
        write(self.folder, FILE)
        q = self.window("please send 1129K x 10")
        self.assertEqual(q.quote.terms.payment, "50% advance")


class TheAutomaticQuote(_Base):
    def test_the_automatic_mail_uses_them(self):
        _FakeSendWorker.sent = []
        write(self.folder, FILE)
        self.cfg["inquiry"]["auto_quote"] = True
        self.cfg["email"] = {"address": "sales@acme.co.in", "password": "x", "host": "smtp.acme.co.in", "port": 465}
        msg = message(body="Please send 40 pcs of 1128K. Thanks", subject="Order enquiry")
        row = register.from_message(msg)
        register.save([row], mailflow.Paths(self.folder).register_csv)
        result = mailflow.Result()
        result.fetched = 1
        result.new_inquiries = [mailflow.Item("inquiry", message=msg, row=row)]
        with _NoSave(), mock.patch.object(UI, "SendWorker", _FakeSendWorker), mock.patch.object(CB.config, "save_artifact"):
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            dialog._checked(result, remember=False)
        self.assertEqual(len(_FakeSendWorker.sent), 1)
        body = _FakeSendWorker.sent[0].body
        self.assertIn("Chairs are dispatched from stock.", body)
        self.assertIn("Delivery: 10 days", body)

    def test_default_body_without_an_intro_is_as_before(self):
        quote = SimpleNamespace(number="QTN/1", terms=SimpleNamespace(validity_days=15, delivery="3 weeks", payment="advance"))
        body = autoquote.default_body(quote, {"signature": "Sales"})
        self.assertNotIn("\n\n\n", body)
        self.assertEqual(len(body.split("\n\n")), 5)


if __name__ == "__main__":
    unittest.main()
