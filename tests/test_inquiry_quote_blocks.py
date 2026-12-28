"""Inquiry: price breaks and a foreign-currency equivalent on the quotation (competitor gaps G9 and G16, 23-Dec-2026).

Both optional, both switched on in Pipeline & wording → On the quotation. Pinned: the saved switches are cleaned (a currency needs a known code AND a rate),
the wording of each block, that they print on the PDF, in the preview and in the covering mail (also the automatic one), that the lines and totals are
untouched, and that the setup screen saves them. No network, no real ~/.prism."""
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
from addons.inquiry import documents  # noqa: E402
from addons.inquiry import pipeline_setup as SETUP  # noqa: E402
from addons.inquiry import quote_blocks as B  # noqa: E402
from test_autoquote import _FakeSendWorker  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()
RATES = ("Code,Description,Unit,Rate,Rate @ 100,Rate @ 500\n1128K,Office chair mesh back,nos,250,235,220\n"
         "1129K,Office chair leather,nos,400,,\nT-55,Meeting table 6 seat,nos,9000,,\n")


def money(v):
    return format(Decimal(str(v)).normalize(), "f")


class TheSwitches(unittest.TestCase):
    def test_default_is_off_and_rupees_only(self):
        self.assertEqual(B.of({}), {"price_breaks": False, "currency": "", "rate": Decimal(0)})
        self.assertEqual(B.of(None)["currency"], "")

    def test_a_currency_needs_a_known_code_and_a_rate(self):
        def got(**kw):
            return B.of({"inquiry": {"extras": kw}})
        self.assertEqual(got(currency="usd", rate="92.5")["currency"], "USD")
        self.assertEqual(got(currency="USD", rate=0)["currency"], "")
        self.assertEqual(got(currency="USD", rate="abc")["currency"], "")
        self.assertEqual(got(currency="XYZ", rate=90)["currency"], "")
        self.assertEqual(got(currency="USD", rate=-3)["rate"], Decimal(0))
        self.assertEqual(B.of({"inquiry": {"extras": "junk"}})["price_breaks"], False)


class TheBlocks(unittest.TestCase):
    items = quoting.load_rates(tempfile.mkdtemp() and (lambda p: (open(p, "w", encoding="utf-8").write(RATES), p)[1])(
        os.path.join(tempfile.mkdtemp(), "r.csv")))

    def test_breaks_are_listed_for_items_that_have_them_once(self):
        lines = B.price_breaks([self.items[0], self.items[1], self.items[0]], money)
        self.assertEqual(lines, ["Office chair mesh back: 1+ ₹250 · 100+ ₹235 · 500+ ₹220"])

    def test_equivalent(self):
        extras = {"currency": "USD", "rate": Decimal("92")}
        self.assertEqual(B.equivalent("16520", extras), "USD 179.57 at ₹92 per USD")
        self.assertEqual(B.equivalent("16520", {"currency": "", "rate": 0}), "")
        self.assertEqual(B.equivalent("x", extras), "")
        self.assertEqual(B.equivalent(0, {"currency": "EUR", "rate": "100.50"}), "EUR 0.00 at ₹100.5 per EUR")

    def test_nothing_on_nothing_shown(self):
        self.assertEqual(B.blocks(B.of({}), self.items, 1000, money), [])

    def test_both_on(self):
        extras = {"price_breaks": True, "currency": "USD", "rate": Decimal("92")}
        got = B.blocks(extras, self.items, "9200", money)
        self.assertEqual([h for h, _l in got], ["Price breaks", "Equivalent"])
        self.assertEqual(got[1][1], ["USD 100.00 at ₹92 per USD"])

    def test_breaks_on_with_no_item_that_has_any_prints_no_block(self):
        self.assertEqual(B.blocks({"price_breaks": True, "currency": "", "rate": 0}, [self.items[1]], 10, money), [])


class _Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.rates = os.path.join(self.folder, "rates.csv")
        with open(self.rates, "w", encoding="utf-8") as f:
            f.write(RATES)
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = self.rates
        self.items = quoting.load_rates(self.rates)

    def window(self, body="1128K x 40\n1129K x 10"):
        row = register.from_message(message(body=body))
        row["Product asked"] = body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog)

    def extras(self, **kw):
        self.cfg["inquiry"]["extras"] = kw


class TheQuoteWindow(_Base):
    def test_off_by_default_nothing_changes(self):
        q = self.window()
        self.assertEqual(q.quote.blocks, [])
        self.assertNotIn("Price breaks", q.preview.toPlainText())

    def test_price_breaks_reach_the_quote_the_preview_the_pdf_and_the_mail(self):
        self.extras(price_breaks=True)
        q = self.window()
        self.assertEqual(q.quote.blocks, [("Price breaks", ["Office chair mesh back: 1+ ₹250 · 100+ ₹235 · 500+ ₹220"])])
        self.assertIn("Price breaks:\n  Office chair mesh back: 1+ ₹250", q.preview.toPlainText())
        page = documents.full_quotation_html(q.quote, {"company": "Acme", "terms": {}, "profile": {}})
        self.assertIn("Price breaks", page)
        self.assertIn("100+ ₹235", page)
        self.assertIn("Price breaks:\nOffice chair mesh back", documents.plain_summary(q.quote))

    def test_the_lines_and_totals_are_untouched(self):
        plain = self.window().quote.total
        self.extras(price_breaks=True, currency="USD", rate=92)
        self.assertEqual(self.window().quote.total, plain)

    def test_the_equivalent_follows_the_total(self):
        self.extras(currency="USD", rate=92)
        q = self.window()
        want = (q.quote.total / 92).quantize(Decimal("0.01"))
        self.assertEqual(q.quote.blocks, [("Equivalent", [f"USD {want:,.2f} at ₹92 per USD"])])
        q.lines_table.item(0, 2).setText("80")
        self.assertNotIn(f"{want:,.2f}", q.quote.blocks[0][1][0])
        self.assertIn(f"{(q.quote.total / 92).quantize(Decimal('0.01')):,.2f}", q.quote.blocks[0][1][0])

    def test_a_removed_line_leaves_its_breaks_out(self):
        self.extras(price_breaks=True)
        q = self.window()
        q.lines_table.setCurrentCell(0, 0)
        q._remove_line()
        self.assertEqual(q.quote.blocks, [])

    def test_the_single_item_form_gets_them_too(self):
        self.extras(price_breaks=True, currency="EUR", rate=100)
        q = self.window("please send 1128K x 10")
        self.assertEqual([h for h, _l in q.quote.blocks], ["Price breaks", "Equivalent"])


class TheAutomaticMail(_Base):
    def test_the_automatic_quote_carries_them_in_its_mail(self):
        _FakeSendWorker.sent = []
        self.cfg["inquiry"]["auto_quote"] = True
        self.cfg["email"] = {"address": "sales@acme.co.in", "password": "x", "host": "smtp.acme.co.in", "port": 465}
        self.extras(price_breaks=True, currency="USD", rate=92)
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
        self.assertIn("Price breaks:", body)
        self.assertIn("per USD", body)


class TheSetup(unittest.TestCase):
    def dlg(self, extras=None):
        cfg = ready_cfg(tempfile.mkdtemp())
        if extras is not None:
            cfg["inquiry"]["extras"] = extras
        d = SETUP.PipelineSetupDialog(cfg)
        self.addCleanup(d.deleteLater)
        return d

    def test_a_fresh_install_shows_everything_off(self):
        self.assertEqual(self.dlg().extras(), {"price_breaks": False, "currency": "", "rate": 0})

    def test_saved_values_come_back_and_can_be_changed(self):
        d = self.dlg({"price_breaks": True, "currency": "AED", "rate": 25.2})
        self.assertEqual(d.extras(), {"price_breaks": True, "currency": "AED", "rate": 25.2})
        d.fx_code.setCurrentIndex(0)
        self.assertEqual(d.extras(), {"price_breaks": True, "currency": "", "rate": 0})
        d.breaks_box.setChecked(False)
        d.fx_code.setCurrentIndex(d.fx_code.findData("USD"))
        d.fx_rate.setValue(92)
        self.assertEqual(d.extras(), {"price_breaks": False, "currency": "USD", "rate": 92})

    def test_apply_stores_them(self):
        cfg = ready_cfg(tempfile.mkdtemp())
        out = SETUP.apply(cfg, {}, None, None, {"price_breaks": True, "currency": "", "rate": 0})
        self.assertEqual(out["inquiry"]["extras"]["price_breaks"], True)
        self.assertNotIn("extras", SETUP.apply(cfg, {})["inquiry"])


if __name__ == "__main__":
    unittest.main()
