"""Inquiry: a customer's own prices (competitor gap G6, 23-Dec-2026).

Pactle, Setell, QuotifAI and Broadn price a repeat buyer differently. customer_prices.csv, an ordinary file beside the register, holds them:
a discount % or a fixed rate, for one code or all, for an address, a domain or a name. Pinned:

  · the file's reading, the most-specific-wins order, rate over discount, rounding to paise;
  · the quote window offers the customer's price, labels it ("Customer price (5% off your list)"), and a typed-over rate still wins;
  · the price checks measure a discount against THEIR price, not the list (a customer's agreed 15% is not a warning);
  · the automatic quote-by-code uses it; the rate list itself is untouched.

No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import autoquote  # noqa: E402
from addons.inquiry import customer_prices as P  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from test_autoquote import _FakeSendWorker, _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()
CUSTOMER = "purchase@shaktiauto.in"


def write(folder, text):
    with open(os.path.join(folder, P.FILENAME), "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)


class TheFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_no_file_no_rules(self):
        self.assertEqual(P.load(self.folder), [])
        self.assertEqual(P.load(""), [])

    def test_a_template_is_made_once_and_never_overwritten(self):
        path = P.ensure_template(self.folder)
        self.assertEqual(len(P.load(self.folder)), 3)
        write(self.folder, "Customer,Code,Discount %,Rate\nme@x.in,,7,\n")
        self.assertEqual(P.ensure_template(self.folder), path)
        self.assertEqual([r.customer for r in P.load(self.folder)], ["me@x.in"])

    def test_columns_may_be_in_any_order_with_friendly_names(self):
        write(self.folder, "Price,Party,Item code,Discount\n,Acme Ltd,A1,4%\n230,@acme.in,A2,\n")
        rules = P.load(self.folder)
        self.assertEqual([(r.customer, r.code, r.discount, r.rate) for r in rules],
                         [("Acme Ltd", "A1", Decimal("4"), None), ("@acme.in", "A2", None, Decimal("230"))])

    def test_unusable_rows_are_skipped(self):
        write(self.folder, "Customer,Code,Discount %,Rate\n,,5,\nme@x.in,,,\nme@x.in,,150,\nme@x.in,,abc,\nok@x.in,,5,\n")
        self.assertEqual([r.customer for r in P.load(self.folder)], ["ok@x.in"])

    def test_a_file_without_a_customer_column_is_ignored(self):
        write(self.folder, "Name,Rate\nx,5\n")
        self.assertEqual(P.load(self.folder), [])

    def test_a_binary_file_is_no_rules(self):
        with open(os.path.join(self.folder, P.FILENAME), "wb") as f:
            f.write(b"\xff\xfe\x00\x01 not csv \x80")
        self.assertEqual(P.load(self.folder), [])


class TheChoice(unittest.TestCase):
    def rules(self, text):
        folder = tempfile.mkdtemp()
        write(folder, "Customer,Code,Discount %,Rate\n" + text)
        return P.load(folder)

    def test_a_discount_comes_off_the_list_and_is_rounded_to_paise(self):
        o = P.offer(self.rules("a@x.in,,5,\n"), "a@x.in", "", "Z", "333.33")
        self.assertEqual((o.rate, o.why), (Decimal("316.66"), "5% off your list"))

    def test_nobody_else_gets_it(self):
        self.assertIsNone(P.offer(self.rules("a@x.in,,5,\n"), "b@x.in", "", "Z", 100))
        self.assertIsNone(P.offer(self.rules("a@x.in,,5,\n"), "", "", "Z", 100))

    def test_an_address_beats_a_domain_beats_a_name(self):
        rules = self.rules("@x.in,,10,\nShakti Auto,,20,\na@x.in,,5,\n")
        self.assertEqual(P.offer(rules, "a@x.in", "Shakti Auto", "Z", 100).rate, Decimal("95.00"))
        self.assertEqual(P.offer(rules, "b@x.in", "Shakti Auto", "Z", 100).rate, Decimal("90.00"))
        self.assertEqual(P.offer(rules, "b@y.in", " shakti   AUTO ", "Z", 100).rate, Decimal("80.00"))

    def test_a_code_line_beats_an_all_items_line_and_other_codes_are_skipped(self):
        rules = self.rules("a@x.in,,5,\na@x.in,t-55,12,\n")
        self.assertEqual(P.offer(rules, "a@x.in", "", "T-55", 100).rate, Decimal("88.00"))
        self.assertEqual(P.offer(rules, "a@x.in", "", "1128K", 100).rate, Decimal("95.00"))

    def test_a_fixed_rate_beats_a_discount_on_the_same_line_level(self):
        rules = self.rules("a@x.in,T-55,10,95\n")
        o = P.offer(rules, "a@x.in", "", "T-55", 100)
        self.assertEqual((o.rate, o.why), (Decimal("95.00"), "agreed rate"))

    def test_a_domain_must_end_the_address(self):
        rules = self.rules("@x.in,,10,\n")
        self.assertIsNone(P.offer(rules, "a@notx.in.evil.com", "", "Z", 100))
        self.assertIsNotNone(P.offer(rules, "A@X.IN", "", "Z", 100))


class TheQuoteWindow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def window(self, body="1128K x 40 and 1129K x 10"):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_without_a_file_nothing_changes(self):
        q = self.window()
        self.assertEqual(q.quote.subtotal, Decimal("14000.00"))
        self.assertEqual(q.lines_table.item(0, 6).text(), "Rate list · code in the mail")

    def test_the_customers_price_is_offered_and_said(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,10,\n")
        q = self.window()
        self.assertEqual(q.quote.subtotal, Decimal("12600.00"))                  # 40 x 225 + 10 x 360
        self.assertEqual(q.lines_table.item(0, 6).text(), "Customer price (10% off your list) · code in the mail")
        self.assertEqual(q.quote.lines[0].basis, "customer price")

    def test_a_typed_rate_still_wins(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,10,\n")
        q = self.window()
        q.lines_table.item(0, 4).setText("200")
        self.assertEqual(q.quote.lines[0].rate, Decimal("200"))
        self.assertEqual(q.quote.lines[0].basis, "entered by hand")
        self.assertIn("By hand — their price says ₹225", q.lines_table.item(0, 6).text())

    def test_their_agreed_discount_is_not_a_warning_but_going_lower_is(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,15,\n")        # 15% is over the 10% limit against the list
        q = self.window()
        self.assertEqual(q._guardrail_findings(), [])
        q.lines_table.item(0, 4).setText("150")                                       # 36% under THEIR 212.50
        self.assertEqual([f.kind for f in q._guardrail_findings()], ["discount"])
        self.assertIn("₹212.5", q._guardrail_findings()[0].text)

    def test_the_single_item_form_uses_it_too(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},1129K,,350\n")
        q = self.window("please send 1129K x 10")
        self.assertEqual(q.quote.lines[0].rate, Decimal("350.00"))
        self.assertEqual(q.quote.lines[0].basis, "customer price")
        self.assertIn("Price from: customer price", q.quote_line_label.text())

    def test_changing_the_item_takes_the_customers_price_for_the_new_one(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},T-55,,8000\n")
        q = self.window()
        q.lines_table.setCurrentCell(0, 0)
        with mock.patch.object(q, "_ask_item", return_value=next(i for i in self.items if i.code == "T-55")):
            q._change_item()
        self.assertEqual(Decimal(q.lines_table.item(0, 4).text()), Decimal("8000.00"))

    def test_the_rate_list_itself_is_not_touched(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,10,\n")
        self.window()
        self.assertEqual(quoting.load_rates(self.cfg["inquiry"]["rate_list"])[0].rate, Decimal("250"))


class TheAutomaticQuote(unittest.TestCase):
    def setUp(self):
        _FakeSendWorker.sent = []
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.cfg["inquiry"]["auto_quote"] = True
        self.cfg["email"] = {"address": "sales@acme.co.in", "password": "x", "host": "smtp.acme.co.in", "port": 465}

    def test_plan_uses_the_rules_it_is_given(self):
        items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])
        row = register.from_message(message(body="Please send 40 pcs of 1128K"))
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,10,\n")
        plain = autoquote.plan(row, items)
        priced = autoquote.plan(row, items, rules=P.load(self.folder))
        self.assertEqual(plain.lines[0].rate, Decimal("250"))
        self.assertEqual((priced.lines[0].rate, priced.lines[0].basis), (Decimal("225.00"), "customer price"))

    def test_the_automatic_send_charges_the_customers_price(self):
        write(self.folder, f"Customer,Code,Discount %,Rate\n{CUSTOMER},,10,\n")
        msg = message(body="Please send 40 pcs of 1128K and 1129K x 10. Thanks", subject="Order enquiry")
        row = register.from_message(msg)
        paths = mailflow.Paths(self.folder)
        register.save([row], paths.register_csv)
        result = mailflow.Result()
        result.fetched = 1
        result.new_inquiries = [mailflow.Item("inquiry", message=msg, row=row)]
        with _NoSave(), mock.patch.object(UI, "SendWorker", _FakeSendWorker), mock.patch.object(CB.config, "save_artifact"):
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            dialog._checked(result, remember=False)
        self.assertEqual(len(_FakeSendWorker.sent), 1)
        self.assertIn("12,600.00", _FakeSendWorker.sent[0].body)


if __name__ == "__main__":
    unittest.main()
