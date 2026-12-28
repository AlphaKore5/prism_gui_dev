"""Inquiry: remember how a customer's wording was matched (competitor gap G7, 23-Dec-2026).

QuotifAI says every correction improves later matches; Setell keeps a pricing memory. Pinned:

  · the wording key drops the quantity and keeps the digits that describe the item;
  · only a CODE is remembered, never a price or quantity; the customer's own entry beats the general one;
  · a code that has left the rate list is ignored; a damaged file is an empty memory;
  · the quote window uses it for wording/AI-matched rows (and says so in "Price from") and for the single-item suggestion;
  · it learns only when the quotation is SENT, and only wording/AI-matched rows or an item the owner picked themselves;
  · a quotation that is previewed or abandoned teaches nothing.

No network, no real ~/.prism."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import match_memory as M  # noqa: E402
from test_autoquote import _rates  # noqa: E402
from test_inquiry_ui import _NoSave, message, ready_cfg  # noqa: E402

_app = QApplication.instance() or QApplication([])
quoting = CB.get_quoting()

MAIL = "Office chair mesh back :- 40\nMeeting table 6 seat :- 3"


class TheKey(unittest.TestCase):
    def test_the_quantity_is_not_part_of_the_wording(self):
        keys = {M.wording_key(t) for t in ("40 pcs SS Locker (8 Comp)", "ss locker 8 comp  x 12", "1. SS Locker (8 Comp) :- 10",
                                           "SS Locker (8 Comp) qty 5 nos")}
        self.assertEqual(keys, {"ss locker 8 comp"})

    def test_digits_that_describe_the_item_stay(self):
        self.assertNotEqual(M.wording_key("compression spring 2 mm qty 500"), M.wording_key("compression spring 3 mm qty 500"))
        self.assertEqual(M.wording_key("Qty 3000 nos custom spring OD 20 ID 15"), "custom spring od 20 id 15")

    def test_empty_is_empty(self):
        self.assertEqual(M.wording_key(""), "")
        self.assertEqual(M.wording_key(None), "")
        self.assertEqual(M.wording_key("   \n  "), "")
        self.assertEqual(M.wording_key("500 nos"), "")

    def test_only_the_first_line_counts(self):
        self.assertEqual(M.wording_key("SS Locker\nsecond line"), "ss locker")


class TheStore(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_remember_and_recall(self):
        self.assertTrue(M.remember(self.folder, "SS Locker (8 Comp) :- 10", "L8", "buyer@acme.in"))
        self.assertEqual(M.recall(self.folder, "40 pcs ss locker (8 comp)", "buyer@acme.in"), "L8")
        self.assertEqual(M.recall(self.folder, "ss locker 8 comp", "other@zed.in"), "L8")           # the general entry
        self.assertEqual(M.recall(self.folder, "ss locker 4 comp", "buyer@acme.in"), "")

    def test_the_customers_own_entry_beats_the_general_one(self):
        M.remember(self.folder, "pass box", "PB1", "a@x.in")
        M.remember(self.folder, "pass box", "PB2", "b@y.in")                    # general is now PB2 (last wins)
        self.assertEqual(M.recall(self.folder, "pass box", "a@x.in"), "PB1")
        self.assertEqual(M.recall(self.folder, "pass box", "b@y.in"), "PB2")
        self.assertEqual(M.recall(self.folder, "pass box", "c@z.in"), "PB2")

    def test_it_counts_uses_and_stamps_the_day(self):
        M.remember(self.folder, "pass box", "PB1", "a@x.in", today=date(2026, 12, 1))
        M.remember(self.folder, "pass box qty 4", "PB1", "a@x.in", today=date(2026, 12, 9))
        entry = M.load(self.folder)["a@x.in|pass box"]
        self.assertEqual((entry["uses"], entry["last"], entry["code"]), (2, "2026-12-09", "PB1"))

    def test_nothing_worth_keeping_is_not_kept(self):
        self.assertFalse(M.remember(self.folder, "", "PB1"))
        self.assertFalse(M.remember(self.folder, "pass box", ""))
        self.assertFalse(M.remember("", "pass box", "PB1"))
        self.assertFalse(os.path.exists(os.path.join(self.folder, M.FILENAME)))

    def test_forget(self):
        M.remember(self.folder, "pass box", "PB1", "a@x.in")
        self.assertEqual(M.forget(self.folder, "pass box", "a@x.in"), 2)
        self.assertEqual(M.recall(self.folder, "pass box", "a@x.in"), "")
        self.assertEqual(M.forget(self.folder, "pass box", "a@x.in"), 0)

    def test_a_damaged_or_foreign_file_is_an_empty_memory(self):
        path = os.path.join(self.folder, M.FILENAME)
        for text in ("not json {", "[1, 2]", json.dumps({"entries": "x"}), json.dumps({"entries": {"|a": "oops", "|b": {"nocode": 1}}})):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(M.load(self.folder), {})
            self.assertEqual(M.recall(self.folder, "a", ""), "")
        self.assertTrue(M.remember(self.folder, "a", "A1"))             # and it can be written over
        self.assertEqual(M.recall(self.folder, "a", ""), "A1")

    def test_the_file_is_plain_readable_json_beside_the_register(self):
        M.remember(self.folder, "pass box", "PB1", "a@x.in")
        with open(os.path.join(self.folder, M.FILENAME), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["version"], 1)
        self.assertEqual(set(data["entries"]), {"a@x.in|pass box", "|pass box"})
        self.assertEqual([f for f in os.listdir(self.folder) if f.endswith(".tmp") or f.startswith(M.FILENAME + ".")], [])

    def test_the_memory_is_capped_keeping_the_newest(self):
        with mock.patch.object(M, "MAX_ENTRIES", 3):
            for i in range(5):
                M.remember(self.folder, f"item {i}", f"C{i}", today=date(2026, 12, 1 + i))
        self.assertEqual(sorted(e["code"] for e in M.load(self.folder).values()), ["C2", "C3", "C4"])


class TheRequests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.items = quoting.load_rates(_rates(self.folder))
        self.by = {i.code: i for i in self.items}

    def req(self, evidence, code="T-55"):
        return SimpleNamespace(item=self.by[code], quantity=3, evidence=evidence, match_confident=False)

    def test_a_remembered_wording_replaces_the_guess_and_is_confident(self):
        M.remember(self.folder, "Office chair mesh back", "1129K", "a@x.in")
        r = self.req("Office chair mesh back :- 40")
        self.assertEqual(M.apply_to_requests(self.folder, [r], self.items, "a@x.in"), 1)
        self.assertEqual(r.item.code, "1129K")
        self.assertTrue(r.match_confident and r.remembered)

    def test_a_code_no_longer_on_the_list_is_ignored(self):
        M.remember(self.folder, "Office chair mesh back", "GONE-1", "a@x.in")
        r = self.req("Office chair mesh back :- 40")
        self.assertEqual(M.apply_to_requests(self.folder, [r], self.items, "a@x.in"), 0)
        self.assertEqual(r.item.code, "T-55")
        self.assertFalse(r.match_confident)
        self.assertFalse(hasattr(r, "remembered"))

    def test_an_unremembered_wording_is_left_alone(self):
        M.remember(self.folder, "something else", "1129K")
        r = self.req("Office chair mesh back :- 40")
        self.assertEqual(M.apply_to_requests(self.folder, [r], self.items, ""), 0)

    def test_code_matching_is_not_case_sensitive(self):
        M.remember(self.folder, "mesh chair", "1128k")
        r = self.req("mesh chair x 4")
        M.apply_to_requests(self.folder, [r], self.items, "")
        self.assertEqual(r.item.code, "1128K")

    def test_promote_puts_the_remembered_row_first(self):
        M.remember(self.folder, "Office chair", "1129K", "a@x.in")
        matches = quoting.match_item("Office chair", self.items)
        out = M.promote(matches, self.items, self.folder, "Office chair", "a@x.in", quoting.Match)
        self.assertEqual(out[0].item.code, "1129K")
        self.assertTrue(quoting.is_confident(out))
        self.assertEqual(out[0].reason, "matched on an earlier quotation")
        self.assertEqual(sum(1 for m in out if m.item.code == "1129K"), 1)
        self.assertIs(M.promote(matches, self.items, self.folder, "unrelated", "a@x.in", quoting.Match), matches)


class TheQuoteWindow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.cfg = ready_cfg(self.folder)
        self.cfg["inquiry"]["rate_list"] = _rates(self.folder)
        self.items = quoting.load_rates(self.cfg["inquiry"]["rate_list"])

    def _window(self, body=MAIL, product=None):
        row = register.from_message(message(body=body))
        row["Product asked"] = product or body
        register.save([row], mailflow.Paths(self.folder).register_csv)
        with _NoSave():
            dialog = UI.InquiryDialog(self.cfg)
            dialog._refresh_register()
            return UI.QuotationDialog(self.cfg, dialog._register_rows[0], self.items, dialog), dialog

    def _send(self, q, answer=True):
        with mock.patch.object(CB.config, "save_artifact"), mock.patch("addons.inquiry.quotation.QMessageBox") as box:
            box.return_value.exec.return_value = box.Yes if answer else box.No
            q._finish(send=True)

    def test_without_memory_the_free_text_lines_are_marked_as_guesses(self):
        q, _d = self._window()
        self.assertEqual(q.lines_table.rowCount(), 2)
        self.assertIn("matched by wording", q.lines_table.item(0, 6).text())
        self.assertFalse(any(getattr(r, "remembered", False) for r in q.requests))

    def test_a_remembered_wording_is_used_and_said(self):
        mem = M.wording_key("Office chair mesh back")
        M.remember(self.folder, "Office chair mesh back", "1129K", "purchase@shaktiauto.in")
        q, _d = self._window()
        row = next(r for r in range(q.lines_table.rowCount()) if "chair" in q.lines_table.item(r, 1).text().lower())
        self.assertEqual(q.lines_table.item(row, 0).text(), "1129K")
        self.assertIn("remembered from an earlier quotation", q.lines_table.item(row, 6).text())
        self.assertTrue(mem)

    def test_sending_teaches_it_and_going_back_does_not(self):
        q, _d = self._window()
        self._send(q, answer=False)
        self.assertEqual(M.load(self.folder), {})
        self._send(q, answer=True)
        self.assertEqual(M.recall(self.folder, "Meeting table 6 seat", "purchase@shaktiauto.in"), "T-55")
        self.assertEqual(M.recall(self.folder, "Office chair mesh back", ""), "1128K")

    def test_a_rate_is_never_remembered(self):
        q, _d = self._window()
        q.lines_table.item(0, 4).setText("1")
        self._send(q)
        self.assertNotIn("1", {str(v.get("code")) for v in M.load(self.folder).values()})
        with open(os.path.join(self.folder, M.FILENAME), encoding="utf-8") as f:
            self.assertNotIn("rate", f.read().lower())

    def test_a_row_matched_by_code_teaches_nothing(self):
        q, _d = self._window(body="1128K x 40 and 1129K x 10")
        self._send(q)
        self.assertEqual(M.load(self.folder), {})

    def test_an_item_the_owner_picked_is_remembered_but_the_first_suggestion_is_not(self):
        body = "please quote office chair"
        q, _d = self._window(body=body, product="office chair")
        self.assertEqual(q._mode(), "rates")
        first = q.item_picker.currentData()
        self._send(q)
        self.assertEqual(M.load(self.folder), {}, first.code)
        other = next(i for i in self.items if i.code != first.code)
        q2, _d2 = self._window(body=body, product="office chair")
        q2.item_picker.setCurrentIndex(q2.item_picker.findData(other))
        self._send(q2)
        self.assertEqual(M.recall(self.folder, "office chair", "purchase@shaktiauto.in"), other.code)

    def test_the_next_window_suggests_the_remembered_item_first(self):
        M.remember(self.folder, "office chair", "T-55", "purchase@shaktiauto.in")
        q, _d = self._window(body="please quote office chair", product="office chair")
        self.assertEqual(q.item_picker.currentData().code, "T-55")


if __name__ == "__main__":
    unittest.main()
