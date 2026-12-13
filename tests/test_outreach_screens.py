"""Email Outreach screens (10-Dec-2026): several sending addresses, versions of the message, Check list, Check my domain, and the
plan's limits — in the compose window and in server_send.

What must hold:
  * one send from several addresses is split between them (turns or random), each at its own daily number, every login tried before
    anything is created, and versions balanced over the list with the original first;
  * a high daily number only warns; the plan's limit on addresses, versions and follow-ups blocks Send with the reason;
  * a send from one address with no versions goes exactly as before (server_send.hand_over);
  * Check list finds the bad addresses and removes them on request; Check my domain shows the lines to add;
  * a server from before plans means "no plan", not an error.

No network (transport and DNS replaced), no real ~/.prism, no event loop."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PRISM_LICENSE_OFFLINE_DEV", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import email_config  # noqa: E402
from addons.email import campaign, listcheck  # noqa: E402
from addons.email import dialog as ED  # noqa: E402
from addons.email import extras as EX  # noqa: E402
from addons.email import server_send as SS  # noqa: E402
from tests.test_email_server_send import Server, _transport, _Worker  # noqa: E402

_app = QApplication.instance() or QApplication([])
A = {"address": "sales@shakti.one", "password": "x", "host": "smtp.gmail.com", "port": 465, "active": True}
B = {"address": "hello@shakti.one", "password": "y", "host": "smtp.gmail.com", "port": 465, "active": True}
C = {"address": "team@shakti.one", "password": "z", "host": "smtp.gmail.com", "port": 465, "active": True}
PEOPLE = [{"email": "p%d@acme.in" % i, "name": "P%d" % i} for i in range(10)]
SETTINGS = {"days": [0, 1, 2, 3, 4], "start_hour": 9, "end_hour": 18, "daily_cap": 20, "gap_min_seconds": 60, "gap_max_seconds": 120,
            "followups": []}


def _cfg(folder: str, accounts=(A, B, C)) -> dict:
    base = {"email": {"folder": folder}, "agents": {"content": "ChatGPT"}}
    base["email"] = {**email_config.account_block(base, [dict(a) for a in accounts]), "folder": folder}
    return base


def _created(data):
    return {"blast": {"id": "b-" + data["mailbox_id"], "total": len(data["recipients"]),
                      **({"versions": len(data["versions"])} if "versions" in data else {})}, "skipped": []}


class HandOverMany(unittest.TestCase):
    def server(self, **answers):
        s = Server({"email/mailboxes/connect": lambda d: {"mailbox": {"id": "m-" + d["address"].split("@")[0]}},
                    "email/blasts/create": _created, **answers})
        _transport(self, s)
        return s

    def test_the_list_is_shared_and_each_address_keeps_its_own_daily_number(self):
        s = self.server()
        out = SS.hand_over_many([(A, 30), (B, 10)], PEOPLE, "Prices", "Dear {name}", [], SETTINGS, seed=1)
        made = s.asked("email/blasts/create")
        self.assertEqual([(d["mailbox_id"], d["daily_cap"], len(d["recipients"])) for d in made], [("m-sales", 30, 5), ("m-hello", 10, 5)])
        self.assertEqual(sorted(r["email"] for d in made for r in d["recipients"]), sorted(p["email"] for p in PEOPLE))
        self.assertTrue(all("versions" not in d for d in made))                      # one wording: nothing extra is sent
        self.assertEqual((len(out["blasts"]), out["failed"], out["versions_ignored"]), (2, [], False))

    def test_every_login_is_tried_before_anything_is_created(self):
        def connect(d):
            if d["address"] == B["address"]:
                raise SS.ServerSendError("smtp.gmail.com refused the address and password.", "login_refused")
            return {"mailbox": {"id": "m1"}}
        s = self.server(**{"email/mailboxes/connect": connect})
        with self.assertRaises(SS.ServerSendError):
            SS.hand_over_many([(A, 30), (B, 10)], PEOPLE, "Prices", "Dear {name}", [], SETTINGS)
        self.assertEqual(s.asked("email/blasts/create"), [])

    def test_versions_go_with_each_persons_choice_balanced_and_the_original_first(self):
        s = self.server()
        wordings = [{"subject": "Prices", "body": "Dear {name}"}, {"subject": "New prices", "body": "Hello {name}"},
                    {"subject": "Our prices", "body": "Hi {name}"}]
        SS.hand_over_many([(A, 0)], PEOPLE[:9], "Prices", "Dear {name}", [], SETTINGS, versions=wordings, seed=3)
        [made] = s.asked("email/blasts/create")
        self.assertEqual(made["versions"], wordings)
        counts = [sum(1 for r in made["recipients"] if r["version"] == v) for v in range(3)]
        self.assertEqual(counts, [3, 3, 3])

    def test_an_old_server_that_ignores_versions_is_noticed(self):
        self.server(**{"email/blasts/create": lambda d: {"blast": {"id": "b", "total": len(d["recipients"])}}})
        out = SS.hand_over_many([(A, 0)], PEOPLE[:2], "Prices", "x", [], SETTINGS,
                                versions=[{"subject": "Prices", "body": "x"}, {"subject": "P2", "body": "y"}])
        self.assertTrue(out["versions_ignored"])

    def test_one_address_refused_at_create_does_not_stop_the_others_and_is_reported(self):
        def create(d):
            if d["mailbox_id"] == "m-hello":
                raise SS.ServerSendError("That is more than your plan allows.", "PLAN_LIMIT_REACHED")
            return _created(d)
        self.server(**{"email/blasts/create": create})
        out = SS.hand_over_many([(A, 0), (B, 0)], PEOPLE, "Prices", "x", [], SETTINGS, seed=2)
        self.assertEqual([b["address"] for b in out["blasts"]], [A["address"]])
        self.assertEqual(out["failed"][0]["address"], B["address"])

    def test_the_plan_and_a_server_from_before_plans(self):
        self.server(**{"plan/get": {"plan": {"plan_name": "Growth", "limits": {"addresses": 2, "versions": 5, "followups": 3}}}})
        self.assertEqual(SS.plan()["limits"]["addresses"], 2)

        def old(_d):
            raise SS.ServerSendError("Prism's server can't send e-mail yet.", "outdated")
        self.server(**{"plan/get": old})
        self.assertIsNone(SS.plan())


class TheWindow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="prism-email-")
        self.dlg = ED.EmailComposeDialog(_cfg(folder), [], None, mode="list")
        self.addCleanup(self.dlg.deleteLater)
        save = mock.patch.object(ED.CB.config, "save")             # never the real config
        save.start()
        self.addCleanup(save.stop)
        self.wa = Server({"email/mailboxes/list": {"mailboxes": []}, "plan/get": {"plan": None}})
        _transport(self, self.wa)
        _Worker.made = []
        worker = mock.patch.object(ED, "ServerSendWorker", _Worker)
        worker.start()
        self.addCleanup(worker.stop)
        self.dlg.to_edit.setText(", ".join(p["email"] for p in PEOPLE))
        self.dlg.subject_edit.setText("Prices")
        self.dlg.body_edit.setPlainText("Dear {name}")
        self.dlg.server_check.setChecked(True)

    def ticks(self):
        return [t for _a, t, _s in self.dlg.rotation_box._rows]

    def spins(self):
        return [s for _a, _t, s in self.dlg.rotation_box._rows]

    def test_addresses_show_with_the_from_one_ticked_and_a_high_number_only_warns(self):
        box = self.dlg.rotation_box
        self.assertFalse(box.isHidden())
        self.assertEqual([t.isChecked() for t in self.ticks()], [True, False, False])
        self.ticks()[1].setChecked(True)
        self.spins()[1].setValue(campaign.RISKY_PER_DAY + 50)
        self.assertIn("hello@shakti.one", box.warn_label.text())
        self.assertTrue(self.dlg.send_btn.isEnabled())                              # warned, never refused
        self.assertIn("About 5 people per address", box.split_label.text())

    def test_one_account_hides_the_addresses(self):
        dlg = ED.EmailComposeDialog(_cfg(tempfile.mkdtemp(), accounts=(A,)), [], None, mode="list")
        self.addCleanup(dlg.deleteLater)
        dlg.server_check.setChecked(True)
        self.assertTrue(dlg.rotation_box.isHidden())

    def test_send_shares_the_list_between_the_ticked_addresses(self):
        self.ticks()[1].setChecked(True)
        self.spins()[0].setValue(30)
        self.spins()[1].setValue(10)
        handed = []
        with mock.patch.object(ED.server_send, "hand_over_many", lambda *a, **kw: handed.append((a, kw)) or {"blasts": [{"total": 10}]}), \
                mock.patch.object(ED.server_send, "hand_over") as single, mock.patch.object(self.dlg, "_confirm_server", lambda q: True):
            self.dlg._send()
        single.assert_not_called()
        (chosen, people, subject, body, _files, _settings), kw = handed[0]
        self.assertEqual([(a["address"], cap) for a, cap in chosen], [("sales@shakti.one", 30), ("hello@shakti.one", 10)])
        self.assertEqual((len(people), subject, kw["mode"], kw["versions"]), (10, "Prices", "turns", [{"subject": "Prices", "body": "Dear {name}"}]))

    def test_one_address_and_no_versions_goes_exactly_as_before(self):
        with mock.patch.object(ED.server_send, "hand_over", lambda *a, **kw: {"blast": {"total": 10}}) as _s, \
                mock.patch.object(ED.server_send, "hand_over_many") as many, mock.patch.object(self.dlg, "_confirm_server", lambda q: True):
            self.dlg._send()
        many.assert_not_called()

    def test_the_plans_limits_block_send_with_the_reason(self):
        self.dlg._on_plan({"plan_name": "Starter", "limits": {"addresses": 1, "versions": 2, "followups": 0}})
        self.ticks()[1].setChecked(True)
        self.assertFalse(self.dlg.send_btn.isEnabled())
        self.assertIn("up to 1 addresses", self.dlg.send_btn.toolTip())
        self.ticks()[1].setChecked(False)
        self.assertTrue(self.dlg.send_btn.isEnabled())
        self.dlg.server_box.add_followup({"after_days": 3, "subject": "", "body": "Nudge"})
        self.dlg._sync()
        self.assertIn("allows 0 follow-up", self.dlg.send_btn.toolTip())

    def test_made_versions_are_offered_and_a_fact_changer_is_left_unticked(self):
        answer = ("=== VERSION 1 ===\nSubject: New prices\n\nHello {name}\n\n"
                  "=== VERSION 2 ===\nSubject: Prices 20% off\n\nDear {name}, 20% off")
        with mock.patch.object(ED.CB.mailer, "is_prompt_echo", lambda t: False):
            self.dlg._versions_stage = "content"
            self.dlg._versions_of = (self.dlg.subject_edit.text(), self.dlg.body_edit.toPlainText())
            self.dlg._on_versions({"content": [answer]}, "Prices", "Dear {name}")
        box = self.dlg.versions_box
        self.assertEqual([t.isChecked() for t in box._ticks], [True, False])
        self.assertEqual(box.count(), 2)
        self.assertEqual(box.chosen("Prices", "Dear {name}")[1]["subject"], "New prices")
        self.dlg.body_edit.setPlainText("Something else now")                     # a new message: the old versions go
        self.assertEqual(box.count(), 1)

    def test_check_list_finds_and_removes_the_bad_ones(self):
        self.dlg.to_edit.setText("ok@acme.in, nope, ok@acme.in, x@mailinator.com, y@dead.example")
        lookup = {"acme.in": listcheck.OK, "dead.example": listcheck.NO_MAIL_SERVER}
        with mock.patch.object(listcheck, "mail_domain_status", lambda d, timeout=4.0: lookup.get(d, listcheck.UNKNOWN)):
            self.dlg._check_list()
        # The To line already drops "nope" and the repeat; the check finds the rest.
        self.assertIn("1 of 3 look fine", self.dlg.check_label.text())
        self.assertEqual(self.dlg.remove_bad_btn.text(), "Remove the 2 bad ones")
        self.dlg._remove_bad()
        self.assertEqual([p["email"] for p in self.dlg.recipients], ["ok@acme.in"])

    def test_make_versions_without_a_subject_says_why_beside_the_button(self):
        self.dlg.subject_edit.setText("")
        self.dlg._make_versions()
        self.assertIn("Write the subject", self.dlg.versions_box.count_label.text())
        self.assertFalse(self.dlg.versions_box.count_label.isHidden())

    def test_the_domain_button_says_it_is_checking_until_the_answer_is_in(self):
        seen = []
        fake = lambda address: seen.append((self.dlg.domain_btn.text(), self.dlg.domain_btn.isEnabled())) or {"domain": "x", "items": []}
        with mock.patch.object(ED.domaincheck, "check", fake), mock.patch.object(self.dlg, "_show_domain", lambda r: None):
            self.dlg._check_domain()
        self.assertEqual(seen[0], ("Checking…", False))
        self.assertEqual((self.dlg.domain_btn.text(), self.dlg.domain_btn.isEnabled()), ("Check my domain", True))

    def test_check_my_domain_shows_each_domain_once(self):
        self.ticks()[1].setChecked(True)
        shown = []
        fake = lambda address: {"domain": address.split("@")[1], "provider": "Google Workspace", "free_mail": False, "ok": False,
                                "items": [{"name": "DMARC", "state": "bad", "found": "", "words": "Missing.",
                                           "fix": {"type": "TXT", "host": "_dmarc", "value": "v=DMARC1; p=none"}}]}
        with mock.patch.object(ED.domaincheck, "check", fake), mock.patch.object(self.dlg, "_show_domain", shown.append):
            self.dlg._check_domain()
        self.assertEqual([r["domain"] for r in shown[0]], ["shakti.one"])
        report = EX.domain_report(shown[0][0])                                    # builds without a window
        self.addCleanup(report.deleteLater)


if __name__ == "__main__":
    unittest.main()
