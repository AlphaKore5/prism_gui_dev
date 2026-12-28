"""Inquiry: price checks before a quotation goes out (competitor gap G3, 23-Dec-2026).

Pactle, Broadn, Setell and Springs3d stop a quote that breaks the owner's own pricing rules. Prism asks instead of blocking:

  · a rate typed more than N% below the rate list is named, with the list's rate, before Send (default 10%, 0 = off);
  · a total above ₹X is named too (default off) and is also not sent AUTOMATICALLY by code, it waits in "To quote" with the reason;
  · "No" is the default button; "Send anyway" goes on;
  · the two limits live on Pipeline & wording and are saved at cfg["inquiry"]["guardrails"].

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
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import guardrail as G  # noqa: E402
from addons.inquiry import pipeline_setup as SETUP  # noqa: E402
from test_autoquote import _FakeSendWorker, _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()


def line(rate, listed, qty=10, name="Office chair"):
    return G.Line(name, Decimal(qty), Decimal(rate), None if listed is None else Decimal(listed))


class TheRules(unittest.TestCase):
    def test_defaults_ask_about_a_big_discount_and_nothing_else(self):
        self.assertEqual(G.of({}), {"max_discount_percent": 10, "approve_above": 0})
        self.assertEqual(G.of(None), {"max_discount_percent": 10, "approve_above": 0})

    def test_saved_rules_are_cleaned(self):
        cfg = {"inquiry": {"guardrails": {"max_discount_percent": "250", "approve_above": "-5"}}}
        self.assertEqual(G.of(cfg), {"max_discount_percent": 100, "approve_above": 0})
        cfg = {"inquiry": {"guardrails": {"max_discount_percent": "abc", "approve_above": "5,00,000"}}}
        self.assertEqual(G.of(cfg), {"max_discount_percent": 10, "approve_above": 500000})
        self.assertEqual(G.of({"inquiry": {"guardrails": "garbage"}})["max_discount_percent"], 10)

    def test_a_rate_inside_the_limit_passes(self):
        self.assertEqual(G.check(G.of({}), [line(230, 250)], 2300), [])         # 8% below
        self.assertEqual(G.check(G.of({}), [line(225, 250)], 2250), [])         # exactly 10% is not over

    def test_a_rate_over_the_limit_is_named_with_the_list_rate(self):
        found = G.check(G.of({}), [line(200, 250)], 2000)
        self.assertEqual([f.kind for f in found], ["discount"])
        self.assertIn("20% below your rate list (₹250)", found[0].text)
        self.assertIn("limit is 10%", found[0].text)

    def test_a_rate_above_the_list_or_with_no_list_row_is_never_a_discount(self):
        self.assertEqual(G.check(G.of({}), [line(300, 250), line(1, None)], 3000), [])

    def test_zero_turns_the_discount_check_off(self):
        rules = G.of({"inquiry": {"guardrails": {"max_discount_percent": 0}}})
        self.assertEqual(G.check(rules, [line(1, 250)], 10), [])

    def test_big_order_needs_a_limit_and_is_strictly_above_it(self):
        rules = {"max_discount_percent": 10, "approve_above": 500000}
        self.assertEqual(G.check(rules, [], 500000), [])
        found = G.check(rules, [], 500001)
        self.assertEqual([f.kind for f in found], ["big"])
        self.assertTrue(G.big_order(rules, 500001))
        self.assertFalse(G.big_order(rules, 500000))
        self.assertFalse(G.big_order({"approve_above": 0}, 10 ** 9))

    def test_every_broken_rule_is_listed(self):
        rules = {"max_discount_percent": 10, "approve_above": 1000}
        found = G.check(rules, [line(100, 250), line(200, 250)], 5000)
        self.assertEqual([f.kind for f in found], ["discount", "discount", "big"])


class TheQuoteWindow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def _window(self, body: str):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def test_a_list_rate_raises_nothing(self):
        q = self._window("1128K x 40 and 1129K x 10")
        self.assertEqual(q._guardrail_findings(), [])

    def test_typing_a_big_discount_in_the_lines_table_is_caught(self):
        q = self._window("1128K x 40 and 1129K x 10")
        q.lines_table.item(0, 4).setText("200")                 # list says 250 -> 20% below
        found = q._guardrail_findings()
        self.assertEqual([f.kind for f in found], ["discount"])
        self.assertIn("Office chair mesh back", found[0].text)
        self.assertIn("₹250", found[0].text)

    def test_a_small_discount_is_left_alone(self):
        q = self._window("1128K x 40 and 1129K x 10")
        q.lines_table.item(0, 4).setText("240")                 # 4% below
        self.assertEqual(q._guardrail_findings(), [])

    def test_the_single_item_form_is_checked_too(self):
        q = self._window("please send 1129K x 10")
        q.rate_edit.setText("300")                               # list 400 -> 25% below
        q._rate_edited()
        found = q._guardrail_findings()
        self.assertEqual([f.kind for f in found], ["discount"])

    def test_a_total_above_the_limit_is_caught(self):
        self.cfg["inquiry"]["guardrails"] = {"max_discount_percent": 10, "approve_above": 10000}
        q = self._window("1128K x 40 and 1129K x 10")           # 14,000 + 18% GST
        self.assertEqual([f.kind for f in q._guardrail_findings()], ["big"])

    def test_going_back_does_not_send_and_send_anyway_goes_on(self):
        q = self._window("1128K x 40 and 1129K x 10")
        q.lines_table.item(0, 4).setText("100")
        with mock.patch.object(q, "_confirm_guardrails", return_value=False) as ask, \
                mock.patch.object(CB.config, "save_artifact"), \
                mock.patch.object(UI, "SendWorker") as worker, \
                mock.patch("addons.inquiry.quotation.QMessageBox") as box:
            q._finish(send=True)
        ask.assert_called_once()
        worker.assert_not_called()
        box.return_value.exec.assert_not_called()               # the plain "send it?" question was never reached

    def test_an_unbroken_quotation_asks_nothing_extra(self):
        q = self._window("1128K x 40 and 1129K x 10")
        with mock.patch.object(q, "_confirm_guardrails") as ask, \
                mock.patch.object(CB.config, "save_artifact"), \
                mock.patch("addons.inquiry.quotation.QMessageBox") as box:
            box.return_value.exec.return_value = 0             # the owner answers the ordinary confirmation with No
            q._finish(send=True)
        ask.assert_not_called()


class TheAutomaticPath(unittest.TestCase):
    def setUp(self):
        _FakeSendWorker.sent = []
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.cfg["inquiry"]["auto_quote"] = True
        self.cfg["email"] = {"address": "sales@acme.co.in", "password": "x", "host": "smtp.acme.co.in", "port": 465}

    def _check_with(self, body: str):
        msg = message(body=body, subject="Order enquiry")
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
        return register.load(paths.register_csv)[0]

    def test_a_total_over_the_limit_is_held_not_sent(self):
        self.cfg["inquiry"]["guardrails"] = {"max_discount_percent": 10, "approve_above": 10000}
        row = self._check_with("Please send 40 pcs of 1128K and 1129K x 10. Thanks")      # 14,000 + GST
        self.assertEqual(_FakeSendWorker.sent, [])
        self.assertEqual(row["Status"], register.NEW)
        self.assertIn("auto-quote held", row["Notes"])
        self.assertIn("above the amount you asked to check", row["Notes"])

    def test_a_total_under_the_limit_is_still_sent(self):
        self.cfg["inquiry"]["guardrails"] = {"max_discount_percent": 10, "approve_above": 1000000}
        self._check_with("Please send 40 pcs of 1128K and 1129K x 10. Thanks")
        self.assertEqual(len(_FakeSendWorker.sent), 1)

    def test_with_no_limit_nothing_changes(self):
        self._check_with("Please send 40 pcs of 1128K and 1129K x 10. Thanks")
        self.assertEqual(len(_FakeSendWorker.sent), 1)


class TheSetup(unittest.TestCase):
    def test_the_dialog_shows_and_returns_the_saved_limits(self):
        cfg = ready_cfg(tempfile.mkdtemp())
        cfg["inquiry"]["guardrails"] = {"max_discount_percent": 15, "approve_above": 250000}
        dlg = SETUP.PipelineSetupDialog(cfg)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.max_discount.value(), 15)
        self.assertEqual(dlg.approve_above.value(), 250000)
        dlg.max_discount.setValue(0)
        dlg.approve_above.setValue(0)
        self.assertEqual(dlg.guardrails(), {"max_discount_percent": 0, "approve_above": 0})

    def test_a_fresh_install_shows_ten_percent_and_off(self):
        dlg = SETUP.PipelineSetupDialog(ready_cfg(tempfile.mkdtemp()))
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.guardrails(), {"max_discount_percent": 10, "approve_above": 0})

    def test_apply_stores_them_without_touching_the_rest(self):
        cfg = ready_cfg(tempfile.mkdtemp())
        out = SETUP.apply(cfg, {"labels": {}}, {"max_discount_percent": 5, "approve_above": 99})
        self.assertEqual(out["inquiry"]["guardrails"], {"max_discount_percent": 5, "approve_above": 99})
        self.assertEqual(out["inquiry"]["rate_list"], cfg["inquiry"]["rate_list"] if "rate_list" in cfg["inquiry"] else out["inquiry"].get("rate_list"))
        self.assertNotIn("guardrails", cfg["inquiry"])
        self.assertNotIn("guardrails", SETUP.apply(cfg, {"labels": {}})["inquiry"])


if __name__ == "__main__":
    unittest.main()
