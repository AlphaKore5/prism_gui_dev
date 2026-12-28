"""Inquiry: IndiaMART leads pulled into the register (competitor gap G1, 23-Dec-2026).

Uses IndiaMART's documented Pull API shapes (help.indiamart.com/knowledge-base/lms-crm-integration-v2); nothing here ran against IndiaMART live (it
needs the owner's key). Pinned: the URL and its time format, the window and the 5-minute rule, every documented answer (data, empty, 429, 401, other failure,
unreadable), the key never appearing in an error, no lead added twice, the register row a lead becomes (and that it survives a save/load), and the screen's
pull: manual, automatic after a mail check, refused inside 5 minutes, failures shown. No network, no real ~/.prism."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import indiamart as I  # noqa: E402
from addons.inquiry import pipeline_actions as PA  # noqa: E402
from test_inquiry_board import cfg_for  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save
KEY = "SECRET+key/with=chars"


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


def item(ref, **kw):
    base = {"UNIQUE_QUERY_ID": ref, "QUERY_TYPE": "W", "QUERY_TIME": "2026-12-22 14:35:10", "SENDER_NAME": "Ramesh Patel",
            "SENDER_MOBILE": "+91-9825012345", "SENDER_EMAIL": "Ramesh@Shakti.IN", "SENDER_COUNTRY_ISO": "IN",
            "SENDER_COMPANY": "Shakti Auto Industries", "SENDER_CITY": "Vadodara", "SENDER_STATE": "Gujarat",
            "QUERY_PRODUCT_NAME": "Compression spring", "QUERY_MESSAGE": "Need 1128K x 40 nos\nAlso 1129K x 10"}
    base.update(kw)
    return base


def answer(*items, code=200, status="SUCCESS", message=""):
    return {"CODE": code, "STATUS": status, "MESSAGE": message, "TOTAL_RECORDS": len(items), "RESPONSE": list(items)}


class _Reply:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


class TheRequest(unittest.TestCase):
    def test_the_time_format_is_indiamarts_own(self):
        self.assertEqual(I.stamp(datetime(2022, 1, 1, 9, 0, 0)), "01-Jan-202209:00:00")
        self.assertEqual(I.stamp(datetime(2026, 12, 23, 13, 5, 9)), "23-Dec-202613:05:09")

    def test_the_url(self):
        url = I.build_url(KEY, datetime(2026, 12, 20, 9, 0, 0), datetime(2026, 12, 23, 13, 0, 0))
        self.assertTrue(url.startswith("https://mapi.indiamart.com/wservce/crm/crmListing/v2/?glusr_crm_key="))
        self.assertIn("glusr_crm_key=SECRET%2Bkey%2Fwith%3Dchars", url)
        self.assertIn("start_time=20-Dec-202609:00:00", url)
        self.assertIn("end_time=23-Dec-202613:00:00", url)

    def test_the_window_never_exceeds_a_week(self):
        now = datetime(2026, 12, 23, 12, 0)
        self.assertEqual(I.window(now, None), (now - timedelta(days=7), now))
        self.assertEqual(I.window(now, now - timedelta(days=30)), (now - timedelta(days=7), now))
        self.assertEqual(I.window(now, now - timedelta(hours=3)), (now - timedelta(hours=3), now))

    def test_one_call_per_five_minutes(self):
        now = datetime(2026, 12, 23, 12, 0)
        self.assertTrue(I.due(now, None))
        self.assertFalse(I.due(now, now - timedelta(minutes=5)))
        self.assertTrue(I.due(now, now - timedelta(minutes=6)))


class TheAnswer(unittest.TestCase):
    def test_leads_are_read(self):
        pull = I.read_answer(answer(item("A1"), item("A2", QUERY_TYPE="WA")))
        self.assertEqual([l.ref for l in pull.leads], ["A1", "A2"])
        first = pull.leads[0]
        self.assertEqual((first.kind_label, first.email, first.company, first.time), ("Direct enquiry", "ramesh@shakti.in", "Shakti Auto Industries",
                                                                                       datetime(2026, 12, 22, 14, 35, 10)))
        self.assertEqual(pull.leads[1].kind_label, "WhatsApp enquiry")

    def test_every_documented_type_has_a_name(self):
        for code, name in (("W", "Direct enquiry"), ("B", "Buy-lead"), ("P", "Phone call"), ("BIZ", "Catalogue view"), ("WA", "WhatsApp enquiry")):
            self.assertEqual(I.lead_of(item("x", QUERY_TYPE=code.lower())).kind_label, name)

    def test_an_unknown_buyer_has_no_name(self):
        self.assertEqual(I.lead_of(item("x", SENDER_NAME="IndiaMART Buyer")).name, "")

    def test_nothing_new_is_not_an_error(self):
        self.assertEqual(I.read_answer(answer()).leads, [])

    def test_a_lead_with_no_id_is_dropped_and_odd_rows_are_ignored(self):
        pull = I.read_answer(answer(item(""), "junk", None, item("ok")))
        self.assertEqual([l.ref for l in pull.leads], ["ok"])

    def test_an_unreadable_time_is_none_not_a_crash(self):
        self.assertIsNone(I.lead_of(item("x", QUERY_TIME="yesterday-ish")).time)
        self.assertEqual(I.lead_of(item("x", QUERY_TIME="22-Dec-2026 14:35:10")).time, datetime(2026, 12, 22, 14, 35, 10))

    def test_429_says_wait(self):
        with self.assertRaises(I.IndiaMartError) as e:
            I.read_answer(answer(code=429, status="FAILURE", message="once every 5 minutes"))
        self.assertIn("one pull every 5 minutes", str(e.exception))

    def test_401_says_make_a_new_key(self):
        with self.assertRaises(I.IndiaMartError) as e:
            I.read_answer(answer(code=401, status="FAILURE"))
        self.assertIn("Pull API", str(e.exception))

    def test_any_other_failure_carries_their_message(self):
        with self.assertRaises(I.IndiaMartError) as e:
            I.read_answer(answer(code=400, status="FAILURE", message="time gap more than 7 days"))
        self.assertIn("time gap more than 7 days", str(e.exception))

    def test_an_unreadable_payload(self):
        for bad in (None, [], "text", 5):
            with self.assertRaises(I.IndiaMartError):
                I.read_answer(bad)


class TheCall(unittest.TestCase):
    start, end = datetime(2026, 12, 20), datetime(2026, 12, 23)

    def test_a_good_call(self):
        seen = []

        def opener(req, timeout=None):
            seen.append((req.full_url, timeout))
            return _Reply(answer(item("A1")))
        pull = I.fetch(KEY, self.start, self.end, opener=opener)
        self.assertEqual(len(pull.leads), 1)
        self.assertIn("mapi.indiamart.com", seen[0][0])
        self.assertEqual(seen[0][1], I.TIMEOUT)

    def test_no_key_is_asked_for_before_any_call(self):
        called = []
        with self.assertRaises(I.IndiaMartError):
            I.fetch("  ", self.start, self.end, opener=lambda *a, **k: called.append(1))
        self.assertEqual(called, [])

    def test_failures_never_carry_the_key(self):
        errors = [urllib.error.HTTPError(I.URL + "?glusr_crm_key=" + KEY, 503, "down", {}, io.BytesIO(b"")),
                  urllib.error.URLError("dns failed for " + KEY), TimeoutError("slow " + KEY), OSError("net " + KEY)]
        for err in errors:
            def opener(req, timeout=None, err=err):
                raise err
            with self.assertRaises(I.IndiaMartError) as e:
                I.fetch(KEY, self.start, self.end, opener=opener)
            self.assertNotIn("SECRET", str(e.exception))
            self.assertNotIn(KEY, str(e.exception))

    def test_a_non_json_body(self):
        with self.assertRaises(I.IndiaMartError) as e:
            I.fetch(KEY, self.start, self.end, opener=lambda r, timeout=None: _Reply(b"<html>maintenance</html>"))
        self.assertNotIn(KEY, str(e.exception))


class TheRegister(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.history = mock.Mock()

    def add(self, leads, rows=None):
        rows = [] if rows is None else rows
        added = I.add_to_register(leads, rows, register=register, root_folder=self.folder, history=self.history, today=date(2026, 12, 23))
        return rows, added

    def test_a_lead_becomes_a_numbered_row_with_its_folder(self):
        rows, added = self.add(I.read_answer(answer(item("A1"))).leads)
        row = added[0]
        self.assertEqual(rows, added)
        self.assertRegex(row["Inquiry no"], r"^INQ/\d\d-\d\d/0001$")
        self.assertEqual((row["Customer"], row["Contact person"], row["Email"], row["Phone"]),
                         ("Shakti Auto Industries", "Ramesh Patel", "ramesh@shakti.in", "+91-9825012345"))
        self.assertEqual((row["Product asked"], row["Status"], row["Date received"], row["Time received"]),
                         ("Compression spring", register.NEW, "22-12-2026", "14:35"))
        self.assertEqual((row[I.SOURCE_COLUMN], row[I.REF_COLUMN]), ("IndiaMART · Direct enquiry", "IM:A1"))
        self.assertIn("Vadodara, Gujarat", row["Notes"])
        self.assertTrue(os.path.isdir(row["Folder"]))

    def test_the_buyers_words_go_to_the_inquiry_history_where_codes_are_read_from(self):
        _rows, added = self.add(I.read_answer(answer(item("A1"))).leads)
        folder, event = self.history.append.call_args.args[:2]
        self.assertEqual(folder, added[0]["Folder"])
        self.assertEqual(event, "IndiaMART Direct enquiry")
        body = self.history.append.call_args.kwargs["body"]
        self.assertIn("1128K x 40 nos", body)
        self.assertIn("Phone: +91-9825012345", body)

    def test_a_lead_already_there_is_not_added_again_and_none_twice_in_one_pull(self):
        leads = I.read_answer(answer(item("A1"), item("A1"), item("A2"))).leads
        rows, added = self.add(leads)
        self.assertEqual(sorted(r[I.REF_COLUMN] for r in rows), ["IM:A1", "IM:A2"])
        _rows, again = self.add(leads, rows)
        self.assertEqual(again, [])
        self.assertEqual(len(rows), 2)

    def test_numbers_follow_the_rows_already_there(self):
        rows = [register.blank_row()]
        rows[0]["Inquiry no"] = register.next_number([], when=date(2026, 12, 23))
        _r, added = self.add(I.read_answer(answer(item("A1"))).leads, rows)
        self.assertTrue(added[0]["Inquiry no"].endswith("0002"))

    def test_a_buyer_with_nothing_but_a_mobile_still_gets_a_row(self):
        lead = I.lead_of(item("A9", SENDER_NAME="IndiaMART Buyer", SENDER_COMPANY="", SENDER_EMAIL="", QUERY_PRODUCT_NAME="", QUERY_MESSAGE="",
                              QUERY_TYPE="P"))
        _r, added = self.add([lead])
        self.assertEqual((added[0]["Customer"], added[0]["Product asked"]), ("+91-9825012345", ""))
        self.assertEqual(added[0][I.SOURCE_COLUMN], "IndiaMART · Phone call")

    def test_the_source_columns_survive_a_save_and_a_load_and_still_dedupe(self):
        rows, _a = self.add(I.read_answer(answer(item("A1"))).leads)
        path = os.path.join(self.folder, "register.csv")
        register.save(rows, path)
        back = register.load(path)
        self.assertEqual(back[0][I.REF_COLUMN], "IM:A1")
        self.assertEqual(I.new_leads(I.read_answer(answer(item("A1"), item("A3"))).leads, back)[0].ref, "A3")

    def test_a_history_failure_does_not_lose_the_row(self):
        self.history.append.side_effect = OSError("disk")
        rows, added = self.add(I.read_answer(answer(item("A1"))).leads)
        self.assertEqual(len(rows), 1)


class _FakeWorker(QObject):
    done = Signal(object)
    failed = Signal(str)
    script: list = []
    calls: list = []

    def __init__(self, key, start, end):
        super().__init__()
        _FakeWorker.calls.append((key, start, end))

    def isRunning(self):
        return False

    def start(self):
        outcome = _FakeWorker.script.pop(0)
        if isinstance(outcome, Exception):
            self.failed.emit(str(outcome))
        else:
            self.done.emit(outcome)


def dialog_with(settings=None):
    folder = tempfile.mkdtemp()
    register.save([], mailflow.Paths(folder).register_csv)
    cfg = cfg_for(folder)
    if settings is not None:
        cfg["inquiry"]["indiamart"] = settings
    d = UI.InquiryDialog(cfg)
    d.show_view("pipeline")
    return d


class ThePull(unittest.TestCase):
    def setUp(self):
        _FakeWorker.script, _FakeWorker.calls = [], []
        patcher = mock.patch("addons.inquiry.workers.IndiaMartPullWorker", _FakeWorker)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_key_no_call(self):
        d = dialog_with()
        d._pull_indiamart(manual=True)
        d._pull_indiamart_after_check()
        self.assertEqual(_FakeWorker.calls, [])

    def test_a_manual_pull_adds_the_leads_and_remembers_where_it_got_to(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.read_answer(answer(item("A1"), item("A2")))]
        d._pull_indiamart(manual=True)
        self.assertEqual(sorted(r[I.REF_COLUMN] for r in d._register_rows), ["IM:A1", "IM:A2"])
        self.assertEqual(len(d.board.cards), 2)
        saved = d._indiamart_settings()
        self.assertTrue(saved["last_pull"] and saved["last_call"] and saved["key"] == KEY)
        self.assertIn("2 new IndiaMART enquiries", d.status.text())
        on_disk = register.load(mailflow.Paths(d._root()).register_csv)
        self.assertEqual(len(on_disk), 2)

    def test_the_first_pull_reaches_a_week_back_and_the_next_overlaps_an_hour(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.read_answer(answer())]
        d._pull_indiamart(manual=True)
        key, start, end = _FakeWorker.calls[0]
        self.assertEqual((key, (end - start).days), (KEY, 7))
        saved = d._indiamart_settings()
        saved["last_call"] = (datetime.now() - timedelta(minutes=10)).isoformat()
        d.cfg["inquiry"]["indiamart"] = saved
        _FakeWorker.script = [I.read_answer(answer())]
        d._pull_indiamart(manual=True)
        self.assertAlmostEqual((end - _FakeWorker.calls[1][1]).total_seconds(), 3600, delta=5)

    def test_a_second_pull_inside_five_minutes_is_refused_with_a_word(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.read_answer(answer(item("A1")))]
        d._pull_indiamart(manual=True)
        d._pull_indiamart(manual=True)
        self.assertEqual(len(_FakeWorker.calls), 1)
        self.assertIn("one pull every 5 minutes", d.status.text())

    def test_after_a_mail_check_it_pulls_only_with_a_key_and_the_switch_on(self):
        d = dialog_with({"key": KEY, "auto": False})
        d._pull_indiamart_after_check()
        self.assertEqual(_FakeWorker.calls, [])
        d2 = dialog_with({"key": KEY, "auto": True})
        _FakeWorker.script = [I.read_answer(answer())]
        d2._pull_indiamart_after_check()
        self.assertEqual(len(_FakeWorker.calls), 1)

    def test_a_manual_failure_is_explained_and_an_automatic_one_is_only_a_status_line(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.IndiaMartError("IndiaMART did not accept the key.")]
        with mock.patch.object(d, "_explain") as explain:
            d._pull_indiamart(manual=True)
        explain.assert_called_once()
        d2 = dialog_with({"key": KEY})
        _FakeWorker.script = [I.IndiaMartError("IndiaMART did not accept the key.")]
        with mock.patch.object(d2, "_explain") as explain2:
            d2._pull_indiamart(manual=False)
        explain2.assert_not_called()
        self.assertIn("did not accept", d2.status.text())

    def test_a_failed_call_still_counts_for_the_five_minute_rule(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.IndiaMartError("nope")]
        with mock.patch.object(d, "_explain"):
            d._pull_indiamart(manual=True)
            d._pull_indiamart(manual=True)
        self.assertEqual(len(_FakeWorker.calls), 1)

    def test_pulling_the_same_leads_again_adds_nothing(self):
        d = dialog_with({"key": KEY})
        _FakeWorker.script = [I.read_answer(answer(item("A1")))]
        d._pull_indiamart(manual=True)
        saved = d._indiamart_settings()
        saved["last_call"] = (datetime.now() - timedelta(minutes=10)).isoformat()
        d.cfg["inquiry"]["indiamart"] = saved
        _FakeWorker.script = [I.read_answer(answer(item("A1")))]
        d._pull_indiamart(manual=True)
        self.assertEqual(len(d._register_rows), 1)
        self.assertIn("No new IndiaMART enquiries", d.status.text())

    def test_the_key_screen_returns_what_was_typed(self):
        dlg = PA._IndiaMartDialog({"key": "k1", "auto": False, "last_pull": "2026-12-22T10:00:00"})
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.values(), {"key": "k1", "auto": False})
        dlg.key.setText("  k2 ")
        dlg.auto.setChecked(True)
        self.assertEqual(dlg.values(), {"key": "k2", "auto": True})
        self.assertFalse(dlg.pull_now)
        dlg._save_and_pull()
        self.assertTrue(dlg.pull_now)

    def test_saving_the_key_screen_keeps_the_last_pull_times(self):
        d = dialog_with({"key": "old", "last_pull": "2026-12-22T10:00:00", "last_call": "2026-12-22T10:00:00"})
        with mock.patch.object(PA._IndiaMartDialog, "exec", return_value=1), \
                mock.patch.object(PA._IndiaMartDialog, "values", return_value={"key": "new", "auto": True}):
            d._open_indiamart()
        saved = d._indiamart_settings()
        self.assertEqual((saved["key"], saved["last_pull"]), ("new", "2026-12-22T10:00:00"))


if __name__ == "__main__":
    unittest.main()
