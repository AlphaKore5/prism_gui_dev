"""The Apollo way (the owner, 25-Nov-2026: "do it the apollo way"): a Find-people search on Apollo is free and
shows people by first name and title; a full name and e-mail are bought only for the people the owner ticks and
reveals. Before this, a search revealed up to "Full names up to" people by itself and the owner saw 120 credits
go on 60 people he never picked.

Held here:
  - the search asks Apollo's free search only, never bulk_match, and its rows are previews;
  - a preview's half name is not an identity (two "Rahul S." at Acme are two people);
  - Find e-mails leaves previews to Reveal; Find phones asks for the COMPANY's number by company alone, so a preview
    gets it without opening their name (the owner, 28-Dec-2026); and no mobile is ever looked up by half a name: Get mobile
    number on a preview asks once for both costs, opens the name, and only then looks the number up (the owner,
    28-Dec-2026: before this a half-named person was offered no mobile at all);
  - Reveal fills the ticked rows in place, charges only for people Apollo finds, and keeps what it bought when a
    refusal comes part-way;
  - the Reveal button is on the bar only while there is someone to reveal, and asks before it spends.

No network, no thread, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402  (puts prism_terminal/core on sys.path)
from prospector import apollo, identity, mobiles                    # noqa: E402
from prospector import gateway as G                                 # noqa: E402

from test_leads_cockpit import _Workbench                         # noqa: E402
from test_leads_credit_pool import FakeServer                     # noqa: E402

SPEC = {"seniority": {"include": ["head"]}}


def card(i, first="Rahul", last="S.", company="Acme", has_email=True):
    return {"id": f"ap{i}", "first_name": first, "last_name_obfuscated": last, "title": "Head of Operations",
            "organization": {"name": company, "primary_domain": "acme.in"}, "has_email": has_email,
            "has_direct_phone": "Yes"}


def person(i, first="Rahul", last="Sharma"):
    return {"id": f"ap{i}", "first_name": first, "last_name": last, "name": f"{first} {last}",
            "title": "Head of Operations", "email": f"{first.lower()}@acme.in", "email_status": "verified",
            "linkedin_url": f"https://linkedin.com/in/{first.lower()}{i}",
            "organization": {"name": "Acme", "primary_domain": "acme.in"}}


class Recorder:
    """Stands in for the transport: answers SEARCH with cards and BULK_MATCH from `found`, remembering each call."""

    def __init__(self, cards, found=None, refuse_after=None):
        self.cards, self.found, self.calls = cards, found or {}, []
        self.refuse_after = refuse_after

    def __call__(self, path, body):
        self.calls.append(path)
        if path == apollo.SEARCH:
            return {"people": self.cards if body.get("page", 1) == 1 else [], "total_entries": len(self.cards)}
        if path == apollo.BULK_MATCH:
            if self.refuse_after is not None and self.calls.count(apollo.BULK_MATCH) > self.refuse_after:
                raise apollo.ApolloError("Your Monid wallet is empty.")
            return {"matches": [self.found.get(d.get("id"), {}) for d in body["details"]]}
        raise AssertionError(path)


class TheSearchIsFree(unittest.TestCase):
    def test_it_asks_the_free_search_only_and_returns_previews(self):
        send = Recorder([card(1), card(2, "Asha", "K.")])
        stats: dict = {}
        leads = apollo.search_people(SPEC, "", target=25, stats=stats, transport=send, reveal=False)
        self.assertNotIn(apollo.BULK_MATCH, send.calls)
        self.assertEqual([l.name for l in leads], ["Rahul S.", "Asha K."])
        self.assertTrue(all(apollo.is_preview(l) for l in leads))
        self.assertEqual(leads[0].title, "Head of Operations")
        self.assertEqual(leads[0].extra["apollo_id"], "ap1")
        self.assertEqual(stats.get("revealed", 0), 0)

    def test_it_stops_at_how_many_the_owner_asked_to_see(self):
        send = Recorder([card(i) for i in range(10)])
        leads = apollo.search_people(SPEC, "", target=4, transport=send, reveal=False)
        self.assertEqual(len(leads), 4)

    def test_two_half_names_at_one_company_are_two_people(self):
        a, b = (apollo._preview_of(apollo._card(card(i), "")) for i in (1, 2))
        self.assertTrue(identity.keys_of(a).isdisjoint(identity.keys_of(b)))


class NothingIsBoughtForHalfAName(unittest.TestCase):
    def test_phone_and_mobile_lookups_leave_previews_alone_and_find_emails_reveals_them(self):
        from addons.leads.cockpit import needs_email, needs_phone, needs_reveal
        from prospector.models import Dossier
        lead = apollo._preview_of(apollo._card(card(1), ""))
        dos = Dossier(lead=lead)
        self.assertTrue(needs_reveal(dos))
        self.assertTrue(needs_email(dos))                   # Find e-mails is what reveals a preview
        self.assertTrue(needs_phone(dos))                   # the company's number needs no name
        self.assertFalse(mobiles.needs_mobile(lead))


class Reveal(unittest.TestCase):
    def previews(self, n):
        return [apollo._preview_of(apollo._card(card(i), "")) for i in range(n)]

    def test_it_fills_the_same_rows_and_charges_only_who_apollo_finds(self):
        rows = self.previews(3)
        send = Recorder([], found={"ap0": person(0), "ap2": person(2, "Asha", "Kumar")})
        out = apollo.reveal_leads(rows, "", transport=send)
        self.assertEqual((out["asked"], out["found"], out["missing"]), (3, 2, 1))
        self.assertEqual(rows[0].name, "Rahul Sharma")
        self.assertEqual(rows[0].email, "rahul@acme.in")
        self.assertFalse(apollo.is_preview(rows[0]))
        self.assertTrue(apollo.is_preview(rows[1]))                     # Apollo did not find them: still a preview
        self.assertEqual(rows[2].name, "Asha Kumar")

    def test_a_refusal_part_way_keeps_what_was_bought(self):
        rows = self.previews(12)                                        # two batches of ten and two
        send = Recorder([], found={f"ap{i}": person(i) for i in range(12)}, refuse_after=1)
        out = apollo.reveal_leads(rows, "", transport=send)
        self.assertEqual(out["found"], 10)
        self.assertTrue(out.get("stopped"))

    def test_a_refusal_before_anything_was_bought_says_why(self):
        send = Recorder([], refuse_after=0)
        with self.assertRaises(apollo.ApolloError):
            apollo.reveal_leads(self.previews(2), "", transport=send)

    def test_batches_asked_side_by_side_fill_the_same_rows(self):
        rows = self.previews(35)
        send = Recorder([], found={f"ap{i}": person(i) for i in range(35)})
        seen = []
        out = apollo.reveal_leads(rows, "", transport=send, at_once=3, on_progress=lambda i, n: seen.append((i, n)))
        self.assertEqual((out["asked"], out["found"], out["missing"]), (35, 35, 0))
        self.assertFalse(any(apollo.is_preview(r) for r in rows))
        self.assertEqual(seen[-1], (35, 35))
        self.assertEqual(send.calls.count(apollo.BULK_MATCH), 4)

    def test_a_person_without_an_address_is_found_but_not_counted_as_an_email(self):
        rows = self.previews(2)
        bare = person(1, "Asha", "Kumar")
        bare.pop("email")
        out = apollo.reveal_leads(rows, "", transport=Recorder([], found={"ap0": person(0), "ap1": bare}))
        self.assertEqual((out["found"], out["emails"]), (2, 1))
        self.assertEqual(rows[1].email, "")

    def test_only_apollos_own_no_is_flagged_before_paying(self):
        said_no = apollo._preview_of(apollo._card(card(0, has_email=False), ""))
        said_yes = apollo._preview_of(apollo._card(card(1, has_email=True), ""))
        unsaid = card(2)
        unsaid.pop("has_email")
        silent = apollo._preview_of(apollo._card(unsaid, ""))
        self.assertEqual([apollo.no_email_here(l) for l in (said_no, said_yes, silent)], [True, False, False])

    def test_someone_already_revealed_is_not_asked_again(self):
        rows = self.previews(1)
        send = Recorder([], found={"ap0": person(0)})
        apollo.reveal_leads(rows, "", transport=send)
        apollo.reveal_leads(rows, "", transport=send)
        self.assertEqual(send.calls.count(apollo.BULK_MATCH), 1)


@pytest.mark.pooled
class TheRevealButton(_Workbench):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(self._WB.LeadsWorkbench, "_refresh_credits", lambda _self: None)
        patch.start()
        self.addCleanup(patch.stop)
        ready = mock.patch.object(G, "ready", lambda op: True)
        ready.start()
        self.addCleanup(ready.stop)

    def bench(self, n=3):
        from prospector.engine import RunResult
        wb = self._WB.LeadsWorkbench({})
        G.set_transport(FakeServer(balance=100))
        self.addCleanup(G.set_transport, None)
        self.addCleanup(G.forget)
        leads = [apollo._preview_of(apollo._card(card(i, f"P{i}"), "")) for i in range(n)]
        res = RunResult(dossiers=[], total_in_sheet=n, signal_source="", all_leads=leads)
        wb._start_export = lambda *a, **k: None
        wb._next_mode = "icp_leads_only"
        wb._next_params = {"mode": "icp_leads_only", "offer": "x"}
        wb._jobs = 1
        wb._on_prepared(res, [])
        return wb, leads

    # One action (the owner, 25-Nov-2026: "reveal should mean find the email for this contact"): Find e-mails
    # reveals an Apollo preview — its e-mail and full name together — and finds anyone else the usual way.
    def test_find_emails_is_the_action_for_a_preview(self):
        wb, _leads = self.bench()
        self.assertTrue(wb._cockpit.leads._emails_wanted)
        self.assertFalse(hasattr(wb._cockpit.leads, "_b_reveal"))      # no second button for the same thing

    def test_find_emails_on_previews_asks_in_credits_first_and_a_no_starts_nothing(self):
        wb, leads = self.bench()
        said = []
        wb._confirm_pool = lambda title, lines: (said.append((title, lines)), False)[1]
        started = []
        with mock.patch.object(self._WB, "LeadsRevealWorker", lambda *a, **k: started.append(a)):
            wb._find_emails([type("D", (), {"lead": l})() for l in leads])
        [(title, lines)] = said
        self.assertEqual(title, "Find e-mails")
        self.assertIn("3 people", lines[0])
        self.assertIn("up to 6 credits", lines[0])
        self.assertEqual(started, [])

    def test_the_question_says_who_has_no_email_before_anything_is_spent(self):
        wb, leads = self.bench(3)
        leads[0].extra["apollo_has_email"] = False
        said = []
        wb._confirm_pool = lambda title, lines: (said.append(lines), False)[1]
        wb._find_emails([type("D", (), {"lead": l})() for l in leads])
        self.assertIn("For 1 of them no address is ready", " ".join(said[0]))

    def test_the_drawer_find_email_link_reveals_a_preview(self):
        wb, leads = self.bench(1)
        asked = []
        wb._reveal_selected = lambda dossiers: asked.append([d.lead for d in dossiers])
        dos = type("D", (), {"lead": leads[0]})()
        wb._panel_enrich(dos, ["email"])
        self.assertEqual(asked, [[leads[0]]])

    def test_others_ticked_with_previews_are_found_after_the_reveal(self):
        wb, leads = self.bench(2)
        from prospector.models import Lead
        other = Lead(name="Bo Lund", company="Globex")
        later = []
        wb._reveal_selected = lambda dossiers: None
        wb._find_emails([type("D", (), {"lead": l})() for l in leads + [other]])
        self.assertEqual([d.lead for d in wb._after_reveal], [other])
        wb._find_emails = lambda dossiers: later.append([d.lead for d in dossiers])
        wb._on_revealed({"asked": 2, "found": 2, "missing": 0})
        self.assertEqual(later, [[other]])


@pytest.mark.pooled
class AMobileForHalfAName(_Workbench):
    bench = TheRevealButton.bench

    def setUp(self):
        super().setUp()
        for target, name, value in ((self._WB.LeadsWorkbench, "_refresh_credits", lambda _self: None),
                                    (G, "ready", lambda op: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def press(self, wb, leads, answer):
        from prospector.models import Dossier
        said, reveals, lookups = [], [], []

        class Worker:
            def __init__(self, into, leads):
                into.append(list(leads))
                self.progress, self.done, self.failed = (mock.MagicMock() for _ in range(3))

            def start(self):
                pass

        wb._confirm_pool = lambda title, lines: (said.append(lines), answer)[1]
        for name, into in (("LeadsRevealWorker", reveals), ("LeadsMobileWorker", lookups)):
            patch = mock.patch.object(self._WB, name, lambda l, cfg, into=into, **kw: Worker(into, l))
            patch.start()
            self.addCleanup(patch.stop)
        wb._find_mobiles([Dossier(lead=l) for l in leads])
        return said, reveals, lookups

    def test_one_question_names_both_costs_and_a_no_spends_nothing(self):
        wb, leads = self.bench(2)
        said, reveals, lookups = self.press(wb, leads, False)
        [lines] = said
        text = " ".join(lines)
        self.assertIn("up to 8 credits", text)                  # 2 numbers x 4
        self.assertIn("up to 4 credits", text)                  # 2 names x 2
        self.assertIn("even if no number turns up", text)
        self.assertEqual((reveals, lookups), ([], []))

    def test_a_yes_opens_the_name_then_looks_the_number_up_without_asking_again(self):
        wb, leads = self.bench(2)
        said, reveals, lookups = self.press(wb, leads, True)
        self.assertEqual((reveals, lookups), ([leads], []))     # the names first, nothing looked up yet
        leads[0].name = "Rahul Sharma"                          # Apollo found one of the two
        leads[0].extra.pop(apollo.PREVIEW)
        wb._on_revealed({"asked": 2, "found": 1, "missing": 1})
        self.assertEqual(lookups, [[leads[0]]])
        self.assertEqual(len(said), 1)

    def test_nobody_opened_means_no_lookup(self):
        wb, leads = self.bench(1)
        _said, _reveals, lookups = self.press(wb, leads, True)
        wb._on_revealed({"asked": 1, "found": 0, "missing": 1})
        self.assertEqual(lookups, [])
        self.assertIn("No mobile number could be looked up", wb._status.text())

    def test_a_later_reveal_never_carries_on_to_a_lookup_left_over(self):
        wb, leads = self.bench(2)
        _said, _reveals, lookups = self.press(wb, leads[:1], True)
        wb._on_failed = lambda msg: None
        wb._jobs = 0                                            # the first reveal died
        wb._confirm_reveal = lambda *a: True
        from prospector.models import Dossier
        wb._reveal_selected([Dossier(lead=leads[1])])
        leads[1].name = "Asha Kumar"
        leads[1].extra.pop(apollo.PREVIEW)
        wb._on_revealed({"asked": 1, "found": 1, "missing": 0})
        self.assertEqual(lookups, [])


@pytest.mark.pooled
class ACompanyPhoneForHalfAName(_Workbench):
    bench = TheRevealButton.bench

    def setUp(self):
        super().setUp()
        for target, name, value in ((self._WB.LeadsWorkbench, "_refresh_credits", lambda _self: None),
                                    (G, "ready", lambda op: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_it_looks_the_company_up_without_opening_any_name(self):
        from prospector.models import Dossier
        wb, leads = self.bench(2)
        asked, opened = [], []

        def worker(into, cfg, **kw):
            asked.append(list(into))
            return mock.MagicMock()

        wb._confirm_pool = lambda title, lines: True
        wb._reveal_selected = lambda *a, **k: opened.append(a)
        with mock.patch.object(self._WB, "LeadsPhoneWorker", worker):
            wb._find_phones([Dossier(lead=l) for l in leads])
        self.assertEqual(asked, [leads])
        self.assertEqual(opened, [])


class TheDrawer(unittest.TestCase):
    """A preview row's drawer offers Find their e-mail (which reveals them), and Get mobile number, which opens the
    name first (the owner, 28-Dec-2026)."""

    def drawer_links(self, lead):
        from PySide6.QtWidgets import QApplication, QPushButton
        QApplication.instance() or QApplication(sys.argv)
        from addons.leads import person as P
        from prospector.models import Dossier
        panel = P.PersonPanel()
        self.addCleanup(panel.deleteLater)
        panel.show_person(P.PersonView(row=Dossier(lead=lead)))
        return [b.text() for b in panel.findChildren(QPushButton)]

    def test_a_preview_offers_find_their_email_and_a_mobile_that_opens_the_name_first(self):
        lead = apollo._preview_of(apollo._card(card(1), ""))
        texts = self.drawer_links(lead)
        self.assertIn("Find their e-mail…", texts)                     # it reveals them
        self.assertIn("Get mobile number…", texts)
        self.assertTrue(mobiles.needs_name_first(lead))
        self.assertFalse(mobiles.needs_mobile(lead))                   # never looked up by half a name


if __name__ == "__main__":
    unittest.main()
