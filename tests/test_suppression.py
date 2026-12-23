"""The do-not-contact list (suppression.py): what counts as an entry, how a person or a whole company is
matched, that a reason is kept, and that Leads' Send all, the Email window, the Do Not Contact stage and
the list's own screen all honour it. Temp files only; the conftest gives every test its own list so the
real ~/.prism/outreach_suppressed.txt is never read or written."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox                # noqa: E402

import core_bridge  # noqa: F401,E402
import suppression as S                                                  # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
_REAL_OPTOUTS_PATH = S.optouts_path          # the conftest swaps the module's own for a temp file in every test


class _Temp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "dnc", S.FILE)          # the folder does not exist yet


class WhatCountsAsAnEntry(unittest.TestCase):
    def test_an_address_is_lowercased_and_trimmed(self):
        self.assertEqual(S.normalise("  Asha@Acme.IN "), "asha@acme.in")
        self.assertEqual(S.normalise("<asha@acme.in>,"), "asha@acme.in")

    def test_a_company_is_written_with_an_at_sign(self):
        self.assertEqual(S.normalise("acme.in"), "@acme.in")
        self.assertEqual(S.normalise("@Acme.in"), "@acme.in")

    def test_things_that_are_neither_are_refused(self):
        for bad in ("", "asha", "asha@", "@", "a b", "asha@acme", "http://x", None):
            self.assertEqual(S.normalise(bad), "", bad)

    def test_parse_splits_on_commas_lines_and_spaces_and_reports_the_rest(self):
        valid, rejected = S.parse("email\nasha@acme.in, raj@x.co; @bigco.com\n# a comment\nnonsense asha@acme.in")
        self.assertEqual(valid, ["asha@acme.in", "raj@x.co", "@bigco.com"])
        self.assertEqual(rejected, ["nonsense"])               # the header word "email" is not an error


class Matching(unittest.TestCase):
    def test_an_address_matches_itself_in_any_case(self):
        self.assertTrue(S.matches("Asha@Acme.in", {"asha@acme.in"}))
        self.assertFalse(S.matches("raj@acme.in", {"asha@acme.in"}))

    def test_a_company_entry_covers_everyone_there_and_its_subdomains(self):
        entries = {"@acme.in"}
        self.assertTrue(S.matches("anyone@acme.in", entries))
        self.assertTrue(S.matches("anyone@mail.acme.in", entries))
        self.assertFalse(S.matches("anyone@notacme.in", entries))      # not a suffix match on letters
        self.assertFalse(S.matches("anyone@acme.in.evil.com", entries))

    def test_an_empty_address_never_matches(self):
        self.assertFalse(S.matches("", {"@acme.in"}))
        self.assertFalse(S.matches(None, {"@acme.in"}))


class TheFile(_Temp):
    def test_adding_creates_the_folder_and_says_how_many_were_new(self):
        self.assertEqual(S.add(["a@x.in", "b@x.in", "a@x.in", "junk"], "said stop", "Leads", path=self.path), 2)
        self.assertEqual(S.add(["a@x.in"], path=self.path), 0)
        self.assertEqual(S.load(self.path), {"a@x.in", "b@x.in"})

    def test_the_plain_text_file_stays_a_plain_list_the_owner_can_read(self):
        S.add(["b@x.in", "a@x.in"], "why", path=self.path)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "a@x.in\nb@x.in\n")

    def test_every_entry_remembers_why_where_and_when(self):
        when = datetime(2026, 12, 23, 10, 30).astimezone()
        S.add(["a@x.in"], "marked Do Not Contact", "Leads", path=self.path, now=when)
        (rec,) = S.records(self.path)
        self.assertEqual((rec["entry"], rec["kind"], rec["why"], rec["source"]),
                         ("a@x.in", "address", "marked Do Not Contact", "Leads"))
        self.assertTrue(rec["at"].startswith("2026-12-23T10:30"))

    def test_an_older_entry_with_no_note_is_still_listed_and_sorts_last(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("old@x.in\n")
        S.add(["new@x.in"], "added by hand", path=self.path)
        recs = S.records(self.path)
        self.assertEqual([r["entry"] for r in recs], ["new@x.in", "old@x.in"])
        self.assertEqual(recs[1]["at"], "")

    def test_a_company_is_listed_as_a_company(self):
        S.add(["@acme.in"], path=self.path)
        self.assertEqual(S.records(self.path)[0]["kind"], "company")

    def test_remove_takes_an_entry_and_its_note_off(self):
        S.add(["a@x.in", "b@x.in"], "why", path=self.path)
        self.assertEqual(S.remove(["A@x.in", "nobody@x.in"], path=self.path), 1)
        self.assertEqual(S.load(self.path), {"b@x.in"})
        self.assertEqual([r["entry"] for r in S.records(self.path)], ["b@x.in"])

    def test_a_missing_or_garbled_file_reads_as_empty_and_never_raises(self):
        self.assertEqual(S.load(self.path), set())
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "wb") as f:
            f.write(b"\xff\xfe\x00bad")
        self.assertIsInstance(S.load(self.path), set)
        with open(S.notes_path(self.path), "w", encoding="utf-8") as f:
            f.write("{ not json")
        self.assertEqual(S.add(["a@x.in"], "why", path=self.path), 1)     # a damaged note file does not stop it

    def test_a_list_that_cannot_be_written_returns_zero_instead_of_stopping_a_send(self):
        with mock.patch.object(S, "_write_atomic", side_effect=OSError("disk full")):
            self.assertEqual(S.add(["a@x.in"], path=self.path), 0)
            self.assertEqual(S.remove(["a@x.in"], path=self.path), 0)

    def test_import_text_reports_what_was_not_an_address(self):
        added, rejected = S.import_text("a@x.in\nb@x.in\nnot-one\n", path=self.path)
        self.assertEqual((added, rejected), (2, ["not-one"]))

    def test_the_default_path_follows_the_homes_dot_prism_folder(self):
        with mock.patch("os.path.expanduser", side_effect=lambda p: p.replace("~", "/h")):
            self.assertTrue(_REAL_OPTOUTS_PATH().replace("\\", "/").endswith("/h/.prism/" + S.FILE))


class LeadsSendHonoursIt(_Temp):
    """reach.send: a person, or a whole company, on the list is skipped; a hard bounce adds a note."""

    def _draft(self, email):
        from prospector import reach
        from prospector.models import Dossier, Lead
        lead = Lead(name="Jane Doe", company="Acme", email=email)
        return reach.Draft(dossier=Dossier(lead=lead, verdict="hot"), subject="Hi", body="Hello")

    def _send(self, drafts, answer):
        import core_bridge as CB
        from prospector import reach
        tmp = os.path.dirname(self.path)
        os.makedirs(tmp, exist_ok=True)
        cfg = {"email": {"address": "me@x.in", "folder": os.path.join(tmp, "email"), "send": {"gap_seconds": 0, "jitter_seconds": 0}}}
        with mock.patch.object(reach, "_suppression_path", return_value=self.path), \
                mock.patch.object(reach, "_contacted_path", side_effect=lambda s: os.path.join(tmp, "c", s + ".txt")), \
                mock.patch.object(reach.time, "sleep"), \
                mock.patch.object(CB.mailer, "is_configured", return_value=True), \
                mock.patch.object(CB.mailer, "send_bulk", side_effect=answer) as bulk:
            sent, failed = reach.send(drafts, cfg)
        return sent, failed, bulk

    def test_a_company_on_the_list_is_skipped_and_the_others_are_sent(self):
        S.add(["@acme.in"], "asked to stop", path=self.path)
        drafts = [self._draft("jane@acme.in"), self._draft("raj@other.in")]
        sent, failed, bulk = self._send(drafts, lambda cfg, to, *a, **k: ([to[0]["email"]], []))
        self.assertEqual(sent, ["raj@other.in"])
        self.assertEqual(drafts[0].status, "skipped")
        self.assertEqual(bulk.call_count, 1)

    def test_a_hard_bounce_goes_on_the_list_with_its_reason(self):
        drafts = [self._draft("ghost@x.in")]
        self._send(drafts, lambda cfg, to, *a, **k: ([], [(to[0]["email"], "550 no such user")]))
        (rec,) = S.records(self.path)
        self.assertEqual((rec["entry"], rec["why"]), ("ghost@x.in", "bounced for good"))


class EmailLeavesThemOut(unittest.TestCase):
    """The Email window's `recipients`, called on a stand-in for the window so no Qt window is needed."""

    def _window(self, listed, typed):
        from addons.email import dialog as D
        win = mock.Mock()
        win._list = [{"email": e, "name": ""} for e in listed]
        win._typed = lambda: [{"email": e, "name": ""} for e in typed]
        win._everyone = lambda: D.EmailComposeDialog._everyone(win)
        return D, win

    def test_people_on_the_list_are_left_out_and_counted(self):
        S.add(["stop@x.in", "@bigco.com"], "said stop")        # the conftest's own list
        D, win = self._window(["ok@x.in", "stop@x.in"], ["boss@bigco.com", "new@y.in"])
        self.assertEqual([r["email"] for r in D.EmailComposeDialog.recipients.fget(win)], ["ok@x.in", "new@y.in"])
        self.assertEqual([r["email"] for r in D.EmailComposeDialog.left_out.fget(win)], ["stop@x.in", "boss@bigco.com"])

    def test_with_nobody_listed_everyone_goes(self):
        D, win = self._window(["a@x.in"], ["b@y.in"])
        self.assertEqual(len(D.EmailComposeDialog.recipients.fget(win)), 2)
        self.assertEqual(D.EmailComposeDialog.left_out.fget(win), [])


class TheStageFeedsIt(unittest.TestCase):
    """Marking someone Do Not Contact in Leads puts their address on the list; any other stage does not."""

    def _bench(self):
        from addons.leads.workbench import LeadsWorkbench
        bench = mock.Mock()
        bench._opt_out = lambda leads, why: LeadsWorkbench._opt_out(bench, leads, why)
        bench._sync_dnc_count = mock.Mock()
        return bench

    def test_opting_out_writes_the_address_with_the_reason(self):
        from addons.leads.workbench import LeadsWorkbench
        from prospector.models import Lead
        bench = self._bench()
        n = LeadsWorkbench._opt_out(bench, [Lead(name="A", email="a@x.in"), Lead(name="B", email="")], "marked Do Not Contact")
        self.assertEqual(n, 1)
        self.assertEqual([(r["entry"], r["why"], r["source"]) for r in S.records()], [("a@x.in", "marked Do Not Contact", "Leads")])
        bench._sync_dnc_count.assert_called_once()

    def test_send_all_does_not_count_a_listed_person(self):
        from addons.leads.workbench import LeadsWorkbench
        from prospector import reach
        from prospector.models import Dossier, Lead
        S.add(["@acme.in"], "said stop")
        keep = reach.Draft(dossier=Dossier(lead=Lead(name="K", email="k@other.in"), verdict="hot"), subject="s", body="b")
        drop = reach.Draft(dossier=Dossier(lead=Lead(name="D", email="d@acme.in"), verdict="hot"), subject="s", body="b")
        bench = mock.Mock()
        bench._pending = LeadsWorkbench._pending
        bench._is_removed = lambda lead: False
        self.assertEqual(LeadsWorkbench._sendable(bench, [keep, drop]), [keep])


class TheScreen(_Temp):
    def test_add_import_and_remove(self):
        from addons.leads.dnc_dialog import DncDialog
        dlg = DncDialog(path=self.path)
        self.assertEqual(dlg.rows, [])
        dlg.entry_edit.setText("Asha@Acme.in, @bigco.com")
        dlg._add_typed()
        self.assertEqual({r.record["entry"] for r in dlg.rows}, {"asha@acme.in", "@bigco.com"})
        self.assertIn("Added 2", dlg.note.text())

        src = os.path.join(os.path.dirname(self.path), "list.csv")
        with open(src, "w", encoding="utf-8") as f:
            f.write("email\nraj@x.co\nnot-an-address\n")
        dlg.import_path(src)
        self.assertEqual(len(dlg.rows), 3)
        self.assertIn("1 things", dlg.note.text())

        row = next(r for r in dlg.rows if r.record["entry"] == "raj@x.co")
        row.check.setChecked(True)
        self.assertTrue(dlg.remove_btn.isEnabled())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dlg._remove_ticked()
        self.assertEqual(S.load(self.path), {"asha@acme.in", "@bigco.com"})

    def test_a_typed_non_address_is_explained_and_nothing_is_written(self):
        from addons.leads.dnc_dialog import DncDialog
        dlg = DncDialog(path=self.path)
        dlg.entry_edit.setText("hello there")
        dlg._add_typed()
        self.assertEqual(S.load(self.path), set())
        self.assertIn("not an address", dlg.note.text())

    def test_each_row_says_why_and_when(self):
        from addons.leads.dnc_dialog import describe
        text = describe({"entry": "a@x.in", "kind": "address", "why": "asked to stop", "source": "Leads", "at": "2026-12-23T10:30:00+05:30"})
        self.assertIn("One person", text)
        self.assertIn("asked to stop", text)
        self.assertIn("from Leads", text)
        self.assertIn("23 Dec 2026", text)
        self.assertIn("older entry", describe({"entry": "a@x.in", "kind": "address", "why": "", "source": "", "at": ""}))


if __name__ == "__main__":
    unittest.main()
