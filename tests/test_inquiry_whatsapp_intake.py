"""Inquiry: WhatsApp enquiries into the register (competitor gap G1, 23-Dec-2026, "finish building these").

No add-on imports another: Inquiry asks the registry for the intent names.CHAT_ENQUIRIES and WhatsApp answers with plain data. Pinned: the intent's wiring (declared, offered once,
wanted), WhatsApp's answer shape from the licence-server client (faked), the owner choosing which conversations count, the row each becomes (number, folder, history, source columns),
that none is added twice, that nothing is sent, and the screen's menu, picker and worker. No network, no real ~/.prism."""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

import core_bridge as CB  # noqa: E402
from addons import names, registry  # noqa: E402
from core import mailflow, register  # noqa: E402
from addons.inquiry import chat_intake as CI  # noqa: E402
from addons.inquiry import dialog as UI  # noqa: E402
from addons.inquiry import pipeline_actions as PA  # noqa: E402
from addons.inquiry.workers import ChatWorker  # noqa: E402
from addons.whatsapp import contract as WC  # noqa: E402
from test_inquiry_board import cfg_for  # noqa: E402

_app = QApplication.instance() or QApplication([])
_REAL_SAVE = CB.config.save


def setUpModule():
    CB.config.save = lambda cfg: None


def tearDownModule():
    CB.config.save = _REAL_SAVE


CONVERSATIONS = [
    {"id": "c1", "contact_name": "Ramesh Patel", "contact_phone": "+91 98250 11111", "last_text": "Please send rate for 1128K x 40", "last_active_at": "2026-12-22T10:00:00+00:00",
     "last_direction": "in"},
    {"id": "c2", "contact_name": "", "contact_phone": "+91 99090 22222", "last_text": "ok thanks", "last_active_at": "2026-12-21T09:00:00", "last_direction": "in"},
    {"id": "c3", "contact_name": "Dev", "contact_phone": "+91 90000 33333", "last_text": "Sent you the catalogue", "last_active_at": "2026-12-23T08:00:00", "last_direction": "out"},
]
THREADS = {
    "c1": [{"direction": "out", "text": "Hello, how can we help?", "created_at": "2026-12-22T09:59:00"},
           {"direction": "in", "text": "Hi, need quote for 1128K x 40 nos", "created_at": "2026-12-22T09:55:00"},
           {"direction": "in", "text": "also 1129K x 10", "created_at": "2026-12-22T09:56:00"}, {"direction": "in", "text": "   ", "created_at": "2026-12-22T09:57:00"}],
    "c2": [{"direction": "in", "text": "Kya rate hai spring ka?", "created_at": "2026-12-21T09:00:00"}],
}


def fake_client():
    client = mock.Mock()
    client.list_conversations.side_effect = lambda: copy.deepcopy(CONVERSATIONS)
    client.get_thread.side_effect = lambda ref: copy.deepcopy(THREADS.get(ref, []))
    return client


class TheIntent(unittest.TestCase):
    def test_it_is_declared_offered_once_and_wanted(self):
        self.assertIn(names.CHAT_ENQUIRIES, names.ALL)
        owner, handler = registry.offering(names.CHAT_ENQUIRIES)
        self.assertEqual((owner.key, handler), ("whatsapp", "addons.whatsapp.contract:chat_enquiries"))
        inquiry = next(a for a in registry.REGISTRY if a.key == "inquiry")
        self.assertIn(names.CHAT_ENQUIRIES, inquiry.wants)
        self.assertIs(registry.resolve(handler), WC.chat_enquiries)


class TheOffer(unittest.TestCase):
    def test_the_list_is_plain_data_newest_first(self):
        with mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": fake_client()}):
            rows = WC.chat_enquiries({}, "list")
        self.assertEqual([r["ref"] for r in rows], ["c3", "c1", "c2"])
        self.assertEqual(rows[1], {"ref": "c1", "name": "Ramesh Patel", "phone": "+91 98250 11111", "last_text": "Please send rate for 1128K x 40",
                                   "last_at": "2026-12-22T10:00:00+00:00", "last_direction": "in"})

    def test_a_conversation_with_no_id_is_dropped_and_the_list_is_capped(self):
        client = mock.Mock()
        client.list_conversations.return_value = [{"id": ""}] + [{"id": str(i), "last_active_at": f"2026-01-{i % 28 + 1:02d}"} for i in range(100)]
        with mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": client}):
            rows = WC.chat_enquiries({}, "list")
        self.assertEqual(len(rows), WC.LIST_LIMIT)

    def test_a_thread_is_oldest_first_with_empty_messages_left_out(self):
        with mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": fake_client()}):
            thread = WC.chat_enquiries({}, "thread", ref="c1")
        self.assertEqual([(m["direction"], m["text"]) for m in thread],
                         [("in", "Hi, need quote for 1128K x 40 nos"), ("in", "also 1129K x 10"), ("out", "Hello, how can we help?")])
        with mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": fake_client()}):
            self.assertEqual(WC.chat_enquiries({}, "thread", ref=""), [])


def chat(ref="c1", **kw):
    base = {"c1": ("Ramesh Patel", "+91 98250 11111"), "c2": ("", "+91 99090 22222")}.get(ref, ("", ""))
    messages = [{"direction": m["direction"], "text": m["text"], "at": m["created_at"]} for m in sorted(THREADS.get(ref, []), key=lambda m: m["created_at"])]
    return CI.Chat(ref, kw.get("name", base[0]), kw.get("phone", base[1]), kw.get("messages", messages))


class TheRows(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.history = mock.Mock()

    def add(self, chats, rows=None):
        rows = [] if rows is None else rows
        return rows, CI.add_to_register(chats, rows, register=register, root_folder=self.folder, history=self.history, today=date(2026, 12, 23))

    def test_a_chat_becomes_a_numbered_row_with_a_folder(self):
        rows, added = self.add([chat("c1")])
        row = added[0]
        self.assertRegex(row["Inquiry no"], r"^INQ/\d\d-\d\d/0001$")
        self.assertEqual((row["Customer"], row["Contact person"], row["Phone"], row["Status"]), ("Ramesh Patel", "Ramesh Patel", "+91 98250 11111", register.NEW))
        self.assertEqual(row["Product asked"], "Hi, need quote for 1128K x 40 nos")
        self.assertEqual((row["Date received"], row["Time received"]), ("22-12-2026", "09:55"))
        self.assertEqual((row[CI.SOURCE_COLUMN], row[CI.REF_COLUMN]), ("WhatsApp", "WA:c1"))
        self.assertIn("also 1129K x 10", row["Notes"])
        self.assertTrue(os.path.isdir(row["Folder"]))

    def test_an_unnamed_customer_is_listed_by_their_number(self):
        _rows, added = self.add([chat("c2")])
        self.assertEqual((added[0]["Customer"], added[0]["Contact person"]), ("+91 99090 22222", ""))

    def test_the_whole_conversation_goes_to_the_history_where_codes_are_read(self):
        self.add([chat("c1")])
        folder, event = self.history.append.call_args.args[:2]
        body = self.history.append.call_args.kwargs["body"]
        self.assertEqual(event, "WhatsApp enquiry")
        self.assertIn("Customer: Hi, need quote for 1128K x 40 nos", body)
        self.assertIn("Customer: also 1129K x 10", body)
        self.assertIn("You: Hello, how can we help?", body)
        self.assertIn("(+91 98250 11111)", body)

    def test_a_chat_is_never_added_twice(self):
        rows, _a = self.add([chat("c1"), chat("c1")])
        self.assertEqual(len(rows), 1)
        _r, again = self.add([chat("c1"), chat("c2")], rows)
        self.assertEqual([r[CI.REF_COLUMN] for r in again], ["WA:c2"])
        self.assertTrue(CI.is_added("c1", rows))
        self.assertFalse(CI.is_added("c9", rows))

    def test_a_chat_with_no_ref_or_no_messages_is_still_safe(self):
        rows, added = self.add([CI.Chat("", "X"), CI.Chat("c7", "Y", "+91 1", [])])
        self.assertEqual([r[CI.REF_COLUMN] for r in rows], ["WA:c7"])
        self.assertEqual(rows[0]["Product asked"], "")
        self.assertEqual(rows[0]["Date received"], "23-12-2026")                     # no message to take a date from: today

    def test_the_source_columns_survive_a_save_and_a_load(self):
        rows, _a = self.add([chat("c1")])
        path = os.path.join(self.folder, "register.csv")
        register.save(rows, path)
        self.assertEqual(register.load(path)[0][CI.REF_COLUMN], "WA:c1")

    def test_dates_are_read_in_the_shapes_the_server_sends(self):
        for text in ("2026-12-22T09:55:00", "2026-12-22T09:55:00+00:00", "2026-12-22T09:55:00.123456Z", "2026-12-22 09:55:00", "2026-12-22"):
            self.assertEqual(CI.when(text).date(), date(2026, 12, 22), text)
        self.assertIsNone(CI.when("yesterday"))
        self.assertIsNone(CI.when(None))


class TheScreen(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(folder).register_csv)
        self.d = UI.InquiryDialog(cfg_for(folder))
        self.d.show_view("pipeline")
        self.addCleanup(self.d.close)
        patcher = mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": fake_client()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_worker(self, worker):
        """Run a ChatWorker's work on this thread (no event loop in tests) and deliver its signal."""
        worker.run()

    def test_the_menu_offers_it_when_whatsapp_is_in_this_build(self):
        titles = [a.text() for a in self.d.more_menu.actions()]
        self.assertIn("Add from WhatsApp…", titles)

    def test_the_menu_does_not_offer_it_when_nothing_offers_the_intent(self):
        folder = tempfile.mkdtemp()
        register.save([], mailflow.Paths(folder).register_csv)
        with mock.patch("addons.registry.offering", return_value=(None, "")):
            d = UI.InquiryDialog(cfg_for(folder))
            d.show_view("pipeline")
            self.addCleanup(d.close)
        self.assertNotIn("Add from WhatsApp…", [a.text() for a in d.more_menu.actions()])

    def test_the_worker_lists_and_imports_through_the_handler(self):
        got = []
        w = ChatWorker(WC.chat_enquiries, {}, "list")
        w.done.connect(got.append)
        w.run()
        self.assertEqual([r["ref"] for r in got[0]], ["c3", "c1", "c2"])
        w2 = ChatWorker(WC.chat_enquiries, {}, "import", [{"ref": "c1", "name": "Ramesh Patel", "phone": "+91 98250 11111"}])
        w2.done.connect(got.append)
        w2.run()
        self.assertEqual((got[1][0].ref, got[1][0].name, len(got[1][0].messages)), ("c1", "Ramesh Patel", 3))

    def test_a_failing_handler_is_a_message_not_a_crash(self):
        errors = []
        w = ChatWorker(mock.Mock(side_effect=RuntimeError("licence server down")), {}, "list")
        w.failed.connect(errors.append)
        w.run()
        self.assertEqual(errors, ["licence server down"])

    def test_ticking_two_conversations_adds_them_and_only_them(self):
        chosen = [{"ref": "c1", "name": "Ramesh Patel", "phone": "+91 98250 11111"}, {"ref": "c2", "name": "", "phone": "+91 99090 22222"}]
        with mock.patch.object(self.d, "_ask_chats", return_value=chosen), mock.patch("addons.inquiry.workers.ChatWorker.start", lambda self_: self_.run()):
            self.d._chats_listed(copy.deepcopy(CONVERSATIONS))
        refs = sorted(r[CI.REF_COLUMN] for r in self.d._register_rows)
        self.assertEqual(refs, ["WA:c1", "WA:c2"])
        on_disk = register.load(mailflow.Paths(self.d._root()).register_csv)
        self.assertEqual(len(on_disk), 2)
        self.assertIn("2 WhatsApp enquiries added.", self.d.status.text())
        self.assertEqual(len(self.d.board.cards), 2)

    def test_ticking_nothing_adds_nothing(self):
        with mock.patch.object(self.d, "_ask_chats", return_value=[]), mock.patch("addons.inquiry.workers.ChatWorker.start", lambda self_: self_.run()):
            self.d._chats_listed(copy.deepcopy(CONVERSATIONS))
        self.assertEqual(self.d._register_rows, [])

    def test_picking_the_same_conversation_again_adds_nothing_new(self):
        chosen = [{"ref": "c1", "name": "Ramesh Patel", "phone": "+91 98250 11111"}]
        with mock.patch.object(self.d, "_ask_chats", return_value=chosen), mock.patch("addons.inquiry.workers.ChatWorker.start", lambda self_: self_.run()):
            self.d._chats_listed(copy.deepcopy(CONVERSATIONS))
            self.d._chats_listed(copy.deepcopy(CONVERSATIONS))
        self.assertEqual(len(self.d._register_rows), 1)
        self.assertIn("Nothing new to add.", self.d.status.text())

    def test_the_picker_ticks_only_what_can_be_added(self):
        rows = [{CI.REF_COLUMN: "WA:c1"}]
        dlg = PA._ChatPickerDialog(copy.deepcopy([{"ref": c["id"], "name": c["contact_name"], "phone": c["contact_phone"], "last_text": c["last_text"],
                                                  "last_at": c["last_active_at"], "last_direction": c["last_direction"]} for c in CONVERSATIONS]), rows)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.listing.count(), 3)
        self.assertIn("(already in the register)", dlg.listing.item(0).text() + dlg.listing.item(1).text() + dlg.listing.item(2).text())
        for i in range(dlg.listing.count()):
            item = dlg.listing.item(i)
            if item.flags() & PA.Qt.ItemIsUserCheckable:
                item.setCheckState(PA.Qt.Checked)
        self.assertEqual(sorted(c["ref"] for c in dlg.chosen()), ["c2", "c3"])

    def test_nothing_is_sent_to_any_customer(self):
        client = fake_client()
        client.send_reply = mock.Mock()
        with mock.patch.dict(sys.modules, {"addons.whatsapp.license_client": client}), \
                mock.patch.object(self.d, "_ask_chats", return_value=[{"ref": "c1", "name": "R", "phone": "1"}]), \
                mock.patch("addons.inquiry.workers.ChatWorker.start", lambda self_: self_.run()):
            self.d._chats_listed(copy.deepcopy(CONVERSATIONS))
        client.send_reply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
