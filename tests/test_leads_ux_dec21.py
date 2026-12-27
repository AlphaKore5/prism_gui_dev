"""21-Dec-2026 — what the team found hard in Leads & Outreach, kept from coming back.

Each class names the complaint it answers. No network, no thread, no key, no real ~/.prism: every store is a temp dir and every
modal is a seam, as in test_leads_cockpit.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt                                    # noqa: E402
from PySide6.QtWidgets import QApplication                       # noqa: E402

import core_bridge  # noqa: F401,E402  (puts prism_terminal/core on sys.path)
from prospector.models import Lead                               # noqa: E402

from addons.leads import cockpit as CK                           # noqa: E402
from test_leads_cockpit import _Workbench                        # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)


def _leads(n=4):
    return [Lead(name=f"Person {i:02d}", title="Plant Head", company=f"Firm {i:02d}",
                 email=f"p{i}@firm{i}.com", fit_score=90 - i) for i in range(n)]


class AFilterChangeKeepsWhoIsStillThere(_Workbench):
    """"When we change a filter, everything we ticked is gone." Whoever is ticked and still in the result stays
    ticked; whoever left the result cannot stay ticked, or an action would reach people nobody can see."""

    def _held(self, wb):
        wb._runs["s1"] = ("s1", "2026-12-20T10:00:00+05:30", _leads(), [], [], {})
        wb._rebuild_pool()
        return wb._cockpit.leads

    def _names(self, ck):
        return [d.lead.name for d in ck.selected()]

    def test_a_search_box_that_still_shows_them_keeps_the_ticks(self):
        wb = self._WB.LeadsWorkbench({})
        ck = self._held(wb)
        ck._table.item(0, 0).setCheckState(Qt.Checked)
        ck._table.item(1, 0).setCheckState(Qt.Checked)
        self.assertEqual(len(self._names(ck)), 2)
        wb._on_query("Person 00")                      # Person 01 leaves the result
        self.assertEqual(self._names(ck), ["Person 00"])
        wb._on_query("")                               # back to everyone: only the one still ticked
        self.assertEqual(self._names(ck), ["Person 00"])

    def test_a_tab_change_keeps_the_ticks_of_people_in_both(self):
        wb = self._WB.LeadsWorkbench({})
        ck = self._held(wb)
        ck._table.item(0, 0).setCheckState(Qt.Checked)
        wb._on_tab("net_new")                          # nobody is saved: all four are Net New
        self.assertEqual(len(self._names(ck)), 1)
        wb._on_tab("saved")                            # nobody is saved: the ticked one is not in this tab
        self.assertEqual(self._names(ck), [])


class AMoreMenuHoldsTheRareTabs(unittest.TestCase):
    """"Eleven tabs in one row, and nowhere to start": six stay on the strip, five sit behind More. Every tab is still in
    _TABS and still reachable by index, by click and by the walkthrough."""

    def setUp(self):
        self.w = CK.LeadsWorkspace(leads_folder=tempfile.mkdtemp())

    def test_only_the_everyday_tabs_are_on_the_strip(self):
        on_strip = [b.text().split("  ")[0] for b in self.w._tabs if not b.isHidden()]
        self.assertEqual(on_strip, ["People", "Companies", "Find buyers", "Lists", "Sequences", "Due today"])
        self.assertEqual(len(self.w._tabs), len(CK._TABS))              # the rest are live, just not drawn

    def test_more_lists_the_rest_and_opens_them(self):
        self.w._open_more()
        names = [a.text() for a in self.w._more_menu.actions()]
        self.assertEqual(names, list(CK._MORE_TABS))
        self.w._more_menu.actions()[2].trigger()                         # Analytics
        self.assertIs(self.w._stack.currentWidget(), self.w._analytics)

    def test_a_tab_behind_more_is_shown_as_more(self):
        self.assertEqual(self.w._more.text(), "More")
        self.w._select(CK._TABS.index("Deals"))
        self.assertEqual(self.w._more.text(), "Deals")
        self.w._select(CK._TABS.index("People"))
        self.assertEqual(self.w._more.text(), "More")

    def test_the_walkthrough_points_at_more_for_a_hidden_tab(self):
        targets = self.w.help_targets()
        self.assertIs(targets["tab_sessions"], self.w._more)
        self.assertIs(targets["tab_people"], self.w._tabs[0])


class ARowSaysWhatPrismHolds(unittest.TestCase):
    """"Every row said Open and nothing said whether Prism had an address": the e-mail and number are on the row, and a
    person nobody has qualified yet does not carry a failure-looking pill."""

    def test_the_row_carries_the_address_and_the_number(self):
        from prospector.models import Dossier
        c = CK.LeadsCockpit()
        lead = Lead(name="Ana R.", title="Head of Ops", company="Acme", email="ana@acme.example", phone="+91 98 0000 0000")
        c.set_dossiers([Dossier(lead=lead)])
        row = c._card_for(0, c._dossiers[0])
        self.assertIn("ana@acme.example", row.spec.subline)
        self.assertIn("+91 98 0000 0000", row.spec.subline)

    def test_no_not_qualified_pill_on_an_unqualified_row(self):
        from prospector.models import Dossier
        c = CK.LeadsCockpit()
        c.set_dossiers([Dossier(lead=Lead(name="Ana R.", company="Acme"), status=CK.UNQUALIFIED)])
        row = c._card_for(0, c._dossiers[0])
        self.assertNotIn("Not qualified", [text for text, _tone in row.spec.pills])


class FindNewPeopleIsAlwaysOnScreen(unittest.TestCase):
    """"On a laptop the button that finds people was below the fold": it lives under the scrolling filters, not in them."""

    def test_it_is_in_the_footer_and_the_filters_scroll_above_it(self):
        from PySide6.QtWidgets import QWidget
        c = CK.LeadsCockpit()
        find = QWidget()
        c.set_find_panel(find)
        self.assertFalse(c._rail_scroll.isAncestorOf(find))
        self.assertTrue(c._rail.isAncestorOf(find))


class AfterASearchYouCanSeeWhatItFound(_Workbench):
    """"We cannot tell what the search added": a link narrows People to the run, and Show everyone widens it again. A new
    search starts from everyone, not from the session that was opened before it."""

    def _older(self, wb):
        wb._runs["s-old"] = ("s-old", "2026-12-01T10:00:00+05:30", _leads(3), [], [], {})
        wb._rebuild_pool()

    def _shown(self, wb):
        ck = wb._cockpit.leads
        return sorted(ck._dossier_at(r).lead.name for r in range(ck._table.rowCount()))

    def test_the_link_narrows_to_the_run_and_show_everyone_widens(self):
        wb = self._WB.LeadsWorkbench({})
        self._older(wb)
        self._finished(wb)                                              # two new people
        self.assertFalse(wb._new_btn.isHidden())
        self.assertIn("2", wb._new_btn.text())
        self.assertEqual(len(self._shown(wb)), 5)
        wb._new_btn.click()
        self.assertEqual(self._shown(wb), ["Kunyi", "Vaibhav"])
        self.assertTrue(wb._new_btn.isHidden())
        self.assertFalse(wb._scope_btn.isHidden())
        self.assertEqual(wb._cockpit.leads._filter_count, 1)            # the scope counts as a filter
        wb._scope_btn.click()
        self.assertEqual(len(self._shown(wb)), 5)

    def test_a_new_search_clears_the_scope_of_an_opened_session(self):
        wb = self._WB.LeadsWorkbench({})
        self._older(wb)
        wb._scope = "s-old"
        wb._scope_btn.show()
        self._finished(wb)
        self.assertEqual(wb._scope, "")
        self.assertTrue(wb._scope_btn.isHidden())
        self.assertEqual(len(self._shown(wb)), 5)

    def test_nothing_new_is_said_in_the_bar_not_in_a_box(self):
        wb = self._WB.LeadsWorkbench({})
        with mock.patch.object(self._WB.QMessageBox, "information") as box:
            wb._jobs = 1
            wb._on_nothing_new("Nothing new: everyone it found was already found.")
        box.assert_not_called()
        self.assertIn("Nothing new", wb._status.text())


class SuccessIsNotAQuestion(_Workbench):
    """A saved or exported list says so in the bar; it does not stop the owner with a box that needs a click."""

    def test_save_to_list_and_export_say_it_in_the_bar(self):
        wb = self._WB.LeadsWorkbench({})
        res, _ = self._finished(wb)
        dossiers = list(res.dossiers)
        with mock.patch.object(self._WB.QMessageBox, "information") as box, \
                mock.patch.object(self._WB.QFileDialog, "getSaveFileName",
                                  return_value=(os.path.join(self._tmp, "out.csv"), "")), \
                mock.patch.object(self._WB.QInputDialog, "getText", return_value=("out", True)):
            wb._export_selected(dossiers)
        box.assert_not_called()
        self.assertIn("Exported", wb._status.text())


class SequenceTouchesGoOutFromDueToday(_Workbench):
    """"Later touches were drafts to copy and paste": Send touch hands a due touch to the owner's own account, after a yes,
    as a follow-up (an opt-out still stops it; having written to them before does not)."""

    def _due(self, email="ana@acme.example"):
        from addons.leads import contacts as CT
        from addons.leads import sequences as SQ
        folder = self._contacts
        lead = Lead(name="Ana Ruiz", title="Head of Ops", company="Acme", email=email)
        CT.save(folder, [lead], via="sequence")
        CT.log_sent(folder, [(lead, "Quick question about Acme")])
        # The first touch went a week ago: the second (after 3 days) is due.
        contact = CT.list_contacts(folder)[0]
        for item in contact.history:
            if item.get("kind") == "sent":
                item["at"] = "2026-12-10T10:00:00+05:30"
        seq = SQ.add(folder, "Follow up", [SQ.Step(0, "Quick question about {company}", "Hi {first_name}"),
                                           SQ.Step(3, "Re: {company}", "Hi {first_name}, any thoughts?")])
        return contact, SQ.standing(contact, seq, today=SQ._day("2026-12-20T10:00:00+05:30"))

    def test_a_due_touch_is_sent_as_a_follow_up_after_a_yes(self):
        wb = self._WB.LeadsWorkbench({})
        _contact, enrolment = self._due()
        self.assertTrue(enrolment.is_due())
        sent = []
        wb._confirm_send_touches = lambda n: (sent.append(("asked", n)) or True)
        wb._run_send = lambda drafts, followup=False: sent.append((len(drafts), followup, drafts[0].subject))
        with mock.patch.object(self._WB.CB.mailer, "is_configured", return_value=True):
            wb._send_touches([enrolment])
        self.assertEqual(sent, [("asked", 1), (1, True, "Re: Acme")])

    def test_a_no_sends_nothing(self):
        wb = self._WB.LeadsWorkbench({})
        _contact, enrolment = self._due()
        wb._confirm_send_touches = lambda n: False
        wb._run_send = mock.Mock()
        with mock.patch.object(self._WB.CB.mailer, "is_configured", return_value=True):
            wb._send_touches([enrolment])
        wb._run_send.assert_not_called()

    def test_a_touch_with_no_address_is_left_out(self):
        wb = self._WB.LeadsWorkbench({})
        _contact, enrolment = self._due(email="")
        wb._confirm_send_touches = lambda n: True
        wb._run_send = mock.Mock()
        with mock.patch.object(self._WB.CB.mailer, "is_configured", return_value=True):
            wb._send_touches([enrolment])
        wb._run_send.assert_not_called()
        self.assertIn("Nothing to send", wb._status.text())

    def test_due_today_offers_the_button_only_when_a_touch_can_go(self):
        from addons.leads.due_today import DueTodayPage
        _contact, enrolment = self._due()
        page = DueTodayPage()
        page.set_contacts([enrolment.contact], touches=[enrolment])
        self.assertFalse(page.send_btn.isHidden())
        got = []
        page.sendTouchesRequested.connect(got.append)
        page.send_btn.click()
        self.assertEqual(len(got[0]), 1)
        page.set_contacts([])
        self.assertTrue(page.send_btn.isHidden())


class SendMeATest(_Workbench):
    """"Every other tool has a test send": the first touch, for a sample person, to the owner's own address and nobody
    else's, and nothing saved or logged."""

    def _fake_worker(self):
        made = []

        class Worker:
            def __init__(self, drafts, cfg, followup=False):
                self.drafts, self.followup = drafts, followup
                made.append(self)
                self.done = mock.Mock()
                self.failed = mock.Mock()
                self.callback = None
                self.done.connect = lambda fn: setattr(self, "callback", fn)
                self.failed.connect = lambda fn: None

            def start(self):
                self.drafts[0].status = "sent"
                self.callback([self.drafts[0].recipient["email"]], [])
        return Worker, made

    def test_the_test_goes_to_the_owner_only(self):
        from addons.leads import sequences as SQ
        wb = self._WB.LeadsWorkbench({"email": {"address": "me@mine.example"}})
        Worker, made = self._fake_worker()
        with mock.patch.object(self._WB, "LeadsSendWorker", Worker), \
                mock.patch.object(self._WB.CB.mailer, "is_configured", return_value=True):
            wb._send_test_touch(SQ.Step(0, "Quick question about {company}", "Hi {first_name}"))
        self.assertEqual(len(made), 1)
        draft = made[0].drafts[0]
        self.assertEqual(draft.recipient["email"], "me@mine.example")
        self.assertEqual(draft.subject, "[Test] Quick question about Sample Co")
        self.assertTrue(made[0].followup)                        # an earlier test must not refuse the next
        self.assertEqual(wb._status.text(), "Test sent to me@mine.example.")
        self.assertEqual(wb._contacts, [])                       # nobody was saved as a contact

    def test_without_an_account_it_asks_for_one_and_sends_nothing(self):
        from addons.leads import sequences as SQ
        wb = self._WB.LeadsWorkbench({})
        Worker, made = self._fake_worker()
        wb._need_account = mock.Mock()
        with mock.patch.object(self._WB, "LeadsSendWorker", Worker):
            wb._send_test_touch(SQ.Step(0, "s", "b"))
        wb._need_account.assert_called_once()
        self.assertEqual(made, [])

    def test_the_button_hands_over_the_first_touch_as_written(self):
        from addons.leads.sequences_page import SequencesPage
        page = SequencesPage()
        page.set_folder(tempfile.mkdtemp()) if hasattr(page, "set_folder") else None
        page.refresh()
        page.new_sequence()
        got = []
        page.testRequested.connect(got.append)
        page.test_btn.click()
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].after_days, 0)


class AFollowUpIsNotRefusedForHavingWrittenBefore(unittest.TestCase):
    """reach.send keeps a "contacted from this address" list so a re-run never mails the same person twice. Every later touch
    of a sequence is to someone already on it, so a follow-up is checked against the opt-out and bounce list only."""

    def setUp(self):
        import prospector.reach as R
        self.R = R
        tmp = tempfile.mkdtemp()
        self._contacted = os.path.join(tmp, "contacted.txt")
        self._machine = os.path.join(tmp, "suppression.txt")
        for path, who in ((self._contacted, "ana@acme.example\n"), (self._machine, "stop@acme.example\n")):
            with open(path, "w", encoding="utf-8") as f:
                f.write(who)
        patches = [mock.patch.object(R, "_contacted_path", lambda sender: self._contacted),
                   mock.patch.object(R, "_suppression_path", lambda: self._machine),
                   mock.patch.object(R, "_suppress", lambda *a, **k: None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _draft(self, email):
        from prospector.models import Dossier
        return self.R.Draft(dossier=Dossier(lead=Lead(name="X", email=email)), subject="s", body="b")

    def _send(self, followup):
        import core_bridge as CB
        cfg = {"email": {"address": "me@mine.example"}}
        a, b = self._draft("ana@acme.example"), self._draft("stop@acme.example")
        with mock.patch.object(CB.mailer, "is_configured", return_value=True), \
                mock.patch.object(CB.mailer, "send_bulk", return_value=(1, [])), \
                mock.patch.object(CB.mailer, "pause_after_send", return_value=0), \
                mock.patch("send_ledger.sent_today", return_value=0), \
                mock.patch("send_ledger.record", return_value=None), \
                mock.patch("email_config.plan_send", return_value=(10, [])):
            self.R.send([a, b], cfg, followup=followup)
        return a.status, b.status

    def test_a_first_contact_is_refused_for_having_written_before(self):
        self.assertEqual(self._send(followup=False), ("skipped", "skipped"))

    def test_a_follow_up_goes_to_someone_written_to_but_not_to_an_opt_out(self):
        self.assertEqual(self._send(followup=True), ("sent", "skipped"))


class ASearchForSeveralPlacesAsksThemApart(unittest.TestCase):
    """"The filter and the people on the right disagree": a free Apollo row names no place, so one combined query for
    Vadodara and Surat left every row's place unknown. Each place is asked on its own and the row carries it."""

    def _search(self, places, **spec_over):
        from prospector import apollo
        from prospector.filters import SearchSpec
        spec = SearchSpec.from_dict({"job_titles": {"include": ["Purchase Manager"]},
                                     "locations": {"include": places}, **spec_over})
        calls = []

        def transport(path, body):
            calls.append((path, body))
            if path != apollo.SEARCH:
                return {}
            where = (body.get("person_locations") or ["?"])
            # each place has its own person
            n = abs(hash(tuple(where))) % 1000
            return {"total_entries": 1, "people": [
                {"id": f"id-{where[0]}", "first_name": where[0], "last_name": "S.", "last_name_obfuscated": True,
                 "title": "Purchase Manager", "has_email": False,
                 "organization": {"name": f"Firm of {where[0]}", "primary_domain": "x.example"}}]}
        leads = apollo.search_people(spec, "", target=10, transport=transport, reveal=False)
        return leads, [b for path, b in calls if path == apollo.SEARCH]

    def test_two_places_are_two_searches_and_each_row_knows_its_place(self):
        leads, bodies = self._search(["Vadodara", "Surat"])
        self.assertEqual(sorted(b["person_locations"][0] for b in bodies), ["Surat", "Vadodara"])
        self.assertTrue(all(len(b["person_locations"]) == 1 for b in bodies))
        self.assertEqual({l.extra["asked_place"] for l in leads}, {"Vadodara", "Surat"})

    def test_one_place_or_an_exclusion_or_too_many_stay_one_search(self):
        from prospector import apollo
        from prospector.filters import SearchSpec
        for places, exclude in ((["Vadodara"], []), (["Vadodara", "Surat"], ["Pune"]),
                                ([f"City {i}" for i in range(apollo.MAX_SPLIT_PLACES + 1)], [])):
            spec = SearchSpec.from_dict({"locations": {"include": places, "exclude": exclude}})
            self.assertEqual(apollo.split_places(spec), [], (places, exclude))

    def test_the_page_then_filters_exactly(self):
        from addons.leads import pool as P
        from prospector.filters import SearchSpec
        leads, _ = self._search(["Vadodara", "Surat"])
        params = {"filters": SearchSpec.from_dict({"locations": {"include": ["Vadodara", "Surat"]}}).to_dict()}
        people = P.build(runs=[("s1", "2026-12-21T10:00:00", leads, [], (), params)])

        def shown(**filters):
            got = P.filter_people(people, SearchSpec.from_dict(filters))
            return sorted(p.lead.extra["asked_place"] for p in got)
        self.assertEqual(shown(locations={"include": ["Vadodara", "Surat"]}), ["Surat", "Vadodara"])
        self.assertEqual(shown(locations={"include": ["Vadodara"]}), ["Vadodara"])     # Surat taken off: only Surat goes
        self.assertEqual(shown(locations={"include": ["Surat"]}), ["Surat"])
        self.assertEqual(shown(locations={"include": ["Mumbai"]}), [])
        self.assertEqual(shown(locations={"exclude": ["Surat"]}), ["Vadodara"])
        self.assertEqual(shown(), ["Surat", "Vadodara"])


class OneNewSequenceButtonOnAnEmptyPage(unittest.TestCase):
    """An empty Sequences page showed two New sequence buttons; the empty card keeps its own."""

    def test_the_header_button_waits_for_a_sequence(self):
        from addons.leads.sequences_page import SequencesPage
        page = SequencesPage()
        page.set_folder(tempfile.mkdtemp()) if hasattr(page, "set_folder") else None
        page.refresh()
        self.assertTrue(page.new_btn.isHidden())
        self.assertFalse(page.empty.isHidden())
        page.new_sequence()
        self.assertFalse(page.new_btn.isHidden())


if __name__ == "__main__":
    unittest.main()
