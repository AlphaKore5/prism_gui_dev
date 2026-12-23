"""Credit-back for bad data, the app's half (the server's is licence-server tests/test_leads_bad_data.py).

An address Prism bought (an Apollo reveal) remembers which charge paid for it. If it then bounces for good
in Send all, or the owner flags it inaccurate, the app tells the server, which gives that one person's share
of the charge back. A fake licence server answers; no network, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from prospector import apollo as A                      # noqa: E402
from prospector import gateway as G                     # noqa: E402
from prospector import reach as R                       # noqa: E402
from prospector.models import Dossier, Lead             # noqa: E402

REF = "leads:reveal-0001:abcdef123456"


class _Server:
    """A licence server that records what it was asked and answers from a table."""

    def __init__(self, **answers):
        self.calls = []
        self.answers = answers

    def __call__(self, path, body):
        self.calls.append((path, dict(body)))
        answer = self.answers.get(path)
        if isinstance(answer, Exception):
            raise answer
        return answer if answer is not None else {}


def _use(server):
    G.set_transport(server)
    return lambda: G.set_transport(None)


class TheRevealRemembersItsCharge(unittest.TestCase):
    def test_every_person_found_carries_the_charge_that_paid_for_them(self):
        server = _Server(**{"/v1/leads/apollo-reveal": {"result": {"matches": [{"id": "ap-1", "name": "Asha Rao"}, {}]},
                                                        "charged": 1, "balance": 9, "ref": REF}})
        self.addCleanup(_use(server))
        found, nobody = G.apollo_reveal([{"id": "ap-1"}, {"id": "ap-2"}])
        self.assertEqual(found["_charge_ref"], REF)
        self.assertEqual(nobody, {})                      # a person Apollo did not find is not tagged

    def test_an_older_server_sends_no_ref_and_nothing_is_tagged(self):
        server = _Server(**{"/v1/leads/apollo-reveal": {"result": {"matches": [{"id": "ap-1", "name": "Asha Rao"}]},
                                                        "charged": 1, "balance": 9}})
        self.addCleanup(_use(server))
        self.assertNotIn("_charge_ref", G.apollo_reveal([{"id": "ap-1"}])[0])

    def test_the_lead_keeps_the_charge_in_its_extras(self):
        person = {"id": "ap-1", "name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha@acme.com",
                  "email_status": "verified", "title": "Head", "organization": {"name": "Acme", "primary_domain": "acme.com"},
                  "_charge_ref": REF}
        lead = A._lead_of(person)
        self.assertEqual(lead.extra["charge_ref"], REF)

    def test_a_person_with_no_charge_has_no_such_extra(self):
        person = {"id": "ap-1", "name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha@acme.com",
                  "title": "Head", "organization": {"name": "Acme"}}
        self.assertNotIn("charge_ref", A._lead_of(person).extra)


class ReportingBadData(unittest.TestCase):
    def test_it_sends_the_charge_the_address_and_its_kind_and_returns_the_credits_back(self):
        server = _Server(**{"/v1/leads/bad-data": {"refunded": 1, "already": False, "balance": 12}})
        self.addCleanup(_use(server))
        self.assertEqual(G.report_bad_data(REF, "  Asha@Acme.com ", "email"), 1)
        (path, body), = server.calls
        self.assertEqual((body["ref"], body["item"], body["kind"]), (REF, "Asha@Acme.com", "email"))

    def test_a_phone_is_reported_as_a_phone_and_anything_else_as_an_email(self):
        server = _Server(**{"/v1/leads/bad-data": {"refunded": 0, "already": True, "balance": 12}})
        self.addCleanup(_use(server))
        G.report_bad_data(REF, "+911234567890", "phone")
        G.report_bad_data(REF, "a@b.in", "whatever")
        self.assertEqual([c[1]["kind"] for c in server.calls], ["phone", "email"])

    def test_already_given_back_is_zero(self):
        self.addCleanup(_use(_Server(**{"/v1/leads/bad-data": {"refunded": 0, "already": True}})))
        self.assertEqual(G.report_bad_data(REF, "a@b.in"), 0)

    def test_the_balance_the_server_reports_is_remembered(self):
        self.addCleanup(_use(_Server(**{"/v1/leads/bad-data": {"refunded": 1, "balance": 33}})))
        G.report_bad_data(REF, "a@b.in")
        self.assertEqual(G._state["balance"], 33)

    def test_it_never_raises_a_failed_call_is_just_no_credit_back(self):
        for bad in (G.GatewayError("UNREACHABLE", "offline"), G.GatewayError("SERVER_OUTDATED", "old")):
            self.addCleanup(_use(_Server(**{"/v1/leads/bad-data": bad})))
            self.assertEqual(G.report_bad_data(REF, "a@b.in"), 0)

    def test_nothing_is_asked_without_a_charge_or_an_address(self):
        server = _Server()
        self.addCleanup(_use(server))
        self.assertEqual((G.report_bad_data("", "a@b.in"), G.report_bad_data(REF, "  ")), (0, 0))
        self.assertEqual(server.calls, [])

    def test_a_garbled_answer_is_zero(self):
        self.addCleanup(_use(_Server(**{"/v1/leads/bad-data": {"refunded": "lots"}})))
        self.assertEqual(G.report_bad_data(REF, "a@b.in"), 0)


class SendAllTakesABounceBack(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.asked = []

    def _draft(self, email, ref=""):
        lead = Lead(name="Jane Doe", company="Acme", email=email)
        if ref:
            lead.extra["charge_ref"] = ref
        return R.Draft(dossier=Dossier(lead=lead, verdict="hot"), subject="Hi", body="Hello")

    def _send(self, drafts, error):
        import core_bridge as CB
        cfg = {"email": {"address": "me@x.in", "folder": os.path.join(self.dir, "email"),
                         "send": {"gap_seconds": 0, "jitter_seconds": 0}}}
        answer = (lambda c, to, *a, **k: ([], [(to[0]["email"], error)]))
        with mock.patch.object(R, "_suppression_path", return_value=os.path.join(self.dir, "s.txt")), \
                mock.patch.object(R, "_contacted_path", side_effect=lambda s: os.path.join(self.dir, "c", s + ".txt")), \
                mock.patch.object(R.time, "sleep"), \
                mock.patch.object(CB.mailer, "is_configured", return_value=True), \
                mock.patch.object(CB.mailer, "send_bulk", side_effect=answer), \
                mock.patch.object(G, "report_bad_data", side_effect=lambda ref, item, kind="email": self.asked.append((ref, item, kind)) or 1):
            return R.send(drafts, cfg)

    def test_a_revealed_address_that_bounces_is_reported_and_the_row_says_so(self):
        d = self._draft("ghost@acme.com", REF)
        self._send([d], "550 5.1.1 no such user")
        self.assertEqual(self.asked, [(REF, "ghost@acme.com", "email")])
        self.assertEqual(d.status, "failed")
        self.assertIn("1 credit given back", d.note)

    def test_an_address_that_was_never_bought_is_not_reported(self):
        self._send([self._draft("pasted@acme.com")], "550 no such user")
        self.assertEqual(self.asked, [])

    def test_a_failure_that_is_not_a_hard_bounce_is_not_reported(self):
        self._send([self._draft("slow@acme.com", REF)], "connection timed out")
        self.assertEqual(self.asked, [])

    def test_a_sent_message_is_never_reported(self):
        import core_bridge as CB
        d = self._draft("ok@acme.com", REF)
        cfg = {"email": {"address": "me@x.in", "folder": os.path.join(self.dir, "email2"), "send": {"gap_seconds": 0, "jitter_seconds": 0}}}
        with mock.patch.object(R, "_suppression_path", return_value=os.path.join(self.dir, "s2.txt")), \
                mock.patch.object(R, "_contacted_path", side_effect=lambda s: os.path.join(self.dir, "c2", s + ".txt")), \
                mock.patch.object(R.time, "sleep"), \
                mock.patch.object(CB.mailer, "is_configured", return_value=True), \
                mock.patch.object(CB.mailer, "send_bulk", side_effect=lambda c, to, *a, **k: ([to[0]["email"]], [])), \
                mock.patch.object(G, "report_bad_data", side_effect=lambda *a, **k: self.asked.append(a) or 1):
            R.send([d], cfg)
        self.assertEqual(self.asked, [])

    def test_no_credit_back_leaves_the_note_alone(self):
        d = self._draft("ghost@acme.com", REF)
        with mock.patch.object(G, "report_bad_data", return_value=0):
            import core_bridge as CB
            cfg = {"email": {"address": "me@x.in", "folder": os.path.join(self.dir, "e3"), "send": {"gap_seconds": 0, "jitter_seconds": 0}}}
            with mock.patch.object(R, "_suppression_path", return_value=os.path.join(self.dir, "s3.txt")), \
                    mock.patch.object(R, "_contacted_path", side_effect=lambda s: os.path.join(self.dir, "c3", s + ".txt")), \
                    mock.patch.object(R.time, "sleep"), \
                    mock.patch.object(CB.mailer, "is_configured", return_value=True), \
                    mock.patch.object(CB.mailer, "send_bulk", side_effect=lambda c, to, *a, **k: ([], [(to[0]["email"], "550 no such user")])):
                R.send([d], cfg)
        self.assertNotIn("given back", d.note or "")


class FlaggingAnAddressInaccurate(unittest.TestCase):
    def test_the_owner_flagging_a_bought_address_asks_for_its_credit_back(self):
        from addons.leads import contacts as CT
        from addons.leads.workbench import LeadsWorkbench
        lead = Lead(name="Jane", company="Acme", email="jane@acme.com")
        lead.extra["charge_ref"] = REF
        bench = mock.Mock()
        bench._ensure_contact = lambda l: True
        bench._contacts_dir = lambda: "unused"
        bench._contacts = []
        said = []
        bench._panel_done = lambda text, rebuild=False: said.append(text)
        with mock.patch.object(CT, "log"), mock.patch.object(CT, "set_stage"), \
                mock.patch.object(G, "report_bad_data", return_value=1) as ask:
            LeadsWorkbench._panel_flag(bench, lead)
        ask.assert_called_once_with(REF, "jane@acme.com", "email")
        self.assertIn("credit for their e-mail was given back", said[0])
        bench._refresh_credits.assert_called_once()

    def test_an_address_the_owner_typed_is_not_reported(self):
        from addons.leads import contacts as CT
        from addons.leads.workbench import LeadsWorkbench
        bench = mock.Mock()
        bench._ensure_contact = lambda l: True
        bench._contacts_dir = lambda: "unused"
        bench._contacts = []
        with mock.patch.object(CT, "log"), mock.patch.object(CT, "set_stage"), \
                mock.patch.object(G, "report_bad_data") as ask:
            LeadsWorkbench._panel_flag(bench, Lead(name="Jane", company="Acme", email="jane@acme.com"))
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
