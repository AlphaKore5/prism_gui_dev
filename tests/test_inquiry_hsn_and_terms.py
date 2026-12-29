"""Inquiry: a default HSN per product group, and standard terms to start from (23-Dec-2026, "finish building these").

The owner's rate list rarely has HSN codes, so the tax-by-HSN table printed a "—" row. product_terms.csv now takes an HSN column: every item of that group gets it
when its own line has none. And Setup → Terms & conditions gets "Add standard terms": the usual supplier lines the owner does not have yet, appended, never overwriting.
No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import documents  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import product_terms as T  # noqa: E402
from addons.inquiry import profile as P  # noqa: E402
from addons.inquiry.profile_setup import ProfileForm  # noqa: E402
from test_autoquote import _FakeSendWorker  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402
from unittest import mock  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()
RATES = ("Code,Description,Unit,Rate,Group,HSN\n1128K,Office chair mesh back,nos,250,Chairs,\n1129K,Office chair leather,nos,400,Chairs,9401\n"
         "T-55,Meeting table,nos,9000,Tables,\nZ-1,Loose item,nos,5,,\n")


def write(folder, text):
    with open(os.path.join(folder, T.FILENAME), "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)


class TheHsnColumn(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_the_column_is_read_with_its_other_names_and_cleaned(self):
        write(self.folder, "Group,HSN/SAC\nChairs, 9401 \nTables,94-03\nBad,\n")
        got = T.load(self.folder)
        self.assertEqual((got["chairs"].hsn, got["tables"].hsn), ("9401", "9403"))
        self.assertNotIn("bad", got)

    def test_a_group_with_only_an_hsn_is_kept(self):
        write(self.folder, "Group,Payment,HSN\nChairs,,9401\n")
        self.assertEqual(T.load(self.folder)["chairs"].hsn, "9401")

    def test_a_code_is_capped_at_eight_characters(self):
        write(self.folder, "Group,HSN\nChairs,123456789012\n")
        self.assertEqual(T.load(self.folder)["chairs"].hsn, "12345678")

    def test_fill_gives_a_missing_hsn_and_never_replaces_one(self):
        write(self.folder, "Group,HSN\nChairs,9401\nTables,9403\n")
        entries = T.load(self.folder)
        lines = [SimpleNamespace(hsn=""), SimpleNamespace(hsn="1111"), SimpleNamespace(hsn=""), SimpleNamespace(hsn=""), SimpleNamespace(hsn="")]
        items = [SimpleNamespace(group="Chairs"), SimpleNamespace(group="Chairs"), SimpleNamespace(group="tables "), SimpleNamespace(group="")]
        T.fill_hsn(lines, items, entries)
        self.assertEqual([l.hsn for l in lines], ["9401", "1111", "9403", "", ""])               # the 5th line (packing) has no item: left alone

    def test_no_entries_changes_nothing(self):
        lines = [SimpleNamespace(hsn="")]
        T.fill_hsn(lines, [SimpleNamespace(group="Chairs")], {})
        self.assertEqual(lines[0].hsn, "")

    def test_the_template_has_the_column(self):
        T.ensure_template(self.folder)
        self.assertIn("HSN", T.HEADER)
        self.assertTrue(all(e.hsn for e in T.load(self.folder).values()))


class _Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        rates = os.path.join(self.folder, "rates.csv")
        with open(rates, "w", encoding="utf-8") as f:
            f.write(RATES)
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = rates
        self.items = quoting.load_rates(rates)
        write(self.folder, "Group,HSN\nChairs,9401\nTables,9403\n")


class TheQuotation(_Base):
    def window(self, body):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_the_lines_get_their_groups_hsn_and_the_pdf_table_has_real_codes(self):
        q = self.window("1128K x 40\nT-55 x 2")
        self.assertEqual([l.hsn for l in q.quote.lines], ["9401", "9403"])
        page = documents.quotation_html(q.quote, {**self.cfg["inquiry"], "company": "Acme"})
        hsn = page.split("Taxable Value")[1]
        self.assertIn("9401", hsn)
        self.assertIn("9403", hsn)
        self.assertNotIn(">—<", hsn)

    def test_an_item_with_its_own_hsn_keeps_it(self):
        q = self.window("1129K x 40\nT-55 x 2")
        self.assertEqual(q.quote.lines[0].hsn, "9401")

    def test_removing_a_line_keeps_the_codes_in_step(self):
        q = self.window("1128K x 40\nT-55 x 2")
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        self.assertEqual([l.hsn for l in q.quote.lines], ["9403"])

    def test_changing_the_item_changes_the_code(self):
        q = self.window("1128K x 40\n1129K x 3")
        with mock.patch.object(q, "_ask_item", return_value=next(i for i in self.items if i.code == "T-55")):
            q.lines_table.setCurrentCell(0, 0)
            q._change_item()
        self.assertEqual(q.quote.lines[0].hsn, "9403")

    def test_the_single_item_form_too(self):
        q = self.window("please send T-55 x 2")
        self.assertEqual(q.quote.lines[0].hsn, "9403")

    def test_the_automatic_quote_uses_them(self):
        _FakeSendWorker.sent = []
        self.cfg["inquiry"]["auto_quote"] = True
        self.cfg["email"] = {"address": "sales@acme.co.in", "password": "x", "host": "smtp.acme.co.in", "port": 465}
        msg = message(body="Please send 40 pcs of 1128K. Thanks", subject="Order enquiry")
        row = register.from_message(msg)
        register.save([row], mailflow.Paths(self.folder).register_csv)
        result = mailflow.Result()
        result.fetched = 1
        result.new_inquiries = [mailflow.Item("inquiry", message=msg, row=row)]
        seen = []
        real = documents.quotation_files

        def spy(quote, settings, folder):
            seen.append([l.hsn for l in quote.lines])
            return real(quote, settings, folder)
        with _NoSave(), mock.patch.object(UI, "SendWorker", _FakeSendWorker), mock.patch.object(CB.config, "save_artifact"), \
                mock.patch.object(documents, "quotation_files", spy):
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            dialog._checked(result, remember=False)
        self.assertEqual(seen, [["9401"]])


class TheStandardTerms(unittest.TestCase):
    def test_empty_gets_all_of_them(self):
        out = P.add_standard_terms("")
        self.assertEqual(P.terms_list({"terms_text": out}), list(P.STANDARD_TERMS))

    def test_what_the_owner_wrote_stays_first_and_untouched(self):
        mine = "1. Prices are FOR site\nOur own special term"
        out = P.add_standard_terms(mine)
        self.assertTrue(out.startswith(mine))
        self.assertIn("Our own special term", P.terms_list({"terms_text": out}))

    def test_a_term_they_already_have_is_not_added_twice_even_if_typed_differently(self):
        mine = "  " + P.STANDARD_TERMS[2].upper() + "  \n- " + P.STANDARD_TERMS[0]
        out = P.add_standard_terms(mine)
        keys = [" ".join(t.lower().split()) for t in P.terms_list({"terms_text": out})]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), len(P.STANDARD_TERMS))

    def test_pressing_it_twice_changes_nothing_the_second_time(self):
        once = P.add_standard_terms("")
        self.assertEqual(P.add_standard_terms(once), once)

    def test_trailing_blank_lines_are_not_kept(self):
        self.assertFalse(P.add_standard_terms("A term\n\n\n").split("\n")[1] == "")

    def test_the_setup_button_adds_them_to_the_box_and_saves_with_it(self):
        form = ProfileForm({"terms_text": "Only mine"}, context=lambda: {"company": "X", "terms": {}})
        self.addCleanup(form.deleteLater)
        form.standard_terms_btn.click()
        text = form.terms_text.toPlainText()
        self.assertTrue(text.startswith("Only mine"))
        self.assertIn(P.STANDARD_TERMS[0], text)
        self.assertIn(P.STANDARD_TERMS[0], form.value()["terms_text"])
        before = form.terms_text.toPlainText()
        form.standard_terms_btn.click()
        self.assertEqual(form.terms_text.toPlainText(), before)


if __name__ == "__main__":
    unittest.main()
