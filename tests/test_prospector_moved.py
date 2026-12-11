"""Check who's moved (3-Dec-2026): 36 of 252 people in a customer's list had left the company it
named. These hold the app to:

  · asking only about people with a name and a company not checked in the last 30 days;
  · recording what came back on the lead (still there / moved, where now, when checked);
  · a person who moved becoming a new lead at their new company, without their old e-mail
    or number;
  · reading a profile's CURRENT job the way the server does;
  · never asking when there is neither the credit pool nor an Exa key.

No network, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date, timedelta
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from prospector import gateway as G                   # noqa: E402
from prospector import moved as MV                    # noqa: E402
from prospector.models import Lead                    # noqa: E402


def lead(name="Rohit Raghav", company="Ather Energy", title="Manager", **extra):
    l = Lead(name=name, title=title, company=company, email="rohit@ather.example", phone="+919711997759")
    l.extra = dict(extra)
    return l


class Server:
    def __init__(self):
        self.calls = []
        self.answers = {}                   # name -> (still_at, employer, title)

    def __call__(self, path, body):
        op = path.rsplit("/", 1)[-1]
        self.calls.append((op, body))
        if op == "status":
            return {"balance": 100, "rates": {}, "ready": {"person_check": True}}
        if op == "person-check":
            rows = []
            for p in body["people"]:
                still, employer, title = self.answers.get(p["name"], ("unknown", "", ""))
                rows.append({"ref": p["ref"], "still_at": still, "employer": employer, "title": title,
                             "profile_url": "https://linkedin.com/in/x" if employer else ""})
            return {"result": {"results": rows}, "units": len(rows), "charged": len(rows), "balance": 90}
        raise AssertionError(path)


@pytest.mark.pooled
class OnThePool(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        G.set_transport(self.server)
        patch = mock.patch.object(G, "_auth_body", lambda **extra: {
            "license_id": "L-TEST", "device_fp": "D-TEST", "app_version": "0.0.0", **extra})
        patch.start()
        self.addCleanup(patch.stop)
        G.status()
        self.addCleanup(G.forget)

    def test_what_came_back_is_recorded_on_each_lead(self):
        self.server.answers = {"Rohit Raghav": ("no", "Reliance Industries Limited", "DGM"),
                               "Asha Rao": ("yes", "Acme Works", "Head of IT")}
        rohit, asha, nobody = lead(), lead("Asha Rao", "Acme Works"), lead("Chirag Shah", "Gamma")
        out = MV.check([rohit, asha, nobody], {})
        self.assertEqual((out["asked"], out["moved"], out["still"], out["unknown"]), (3, 1, 1, 1))
        self.assertEqual(MV.moved(rohit)["employer"], "Reliance Industries Limited")
        self.assertIsNone(MV.moved(asha))
        self.assertEqual(rohit.extra["job"]["checked_at"], date.today().isoformat())

    def test_only_name_company_and_title_are_sent(self):
        MV.check([lead()], {})
        person = self.server.calls[-1][1]["people"][0]
        self.assertEqual(set(person), {"ref", "name", "company", "title"})

    def test_someone_checked_this_month_is_not_asked_again(self):
        fresh = lead(job={"still_at": "yes", "checked_at": (date.today() - timedelta(days=3)).isoformat()})
        stale = lead("Asha Rao", job={"still_at": "yes", "checked_at": (date.today() - timedelta(days=40)).isoformat()})
        MV.check([fresh, stale], {})
        asked = [p["name"] for op, b in self.server.calls if op == "person-check" for p in b["people"]]
        self.assertEqual(asked, ["Asha Rao"])

    def test_ten_to_a_call(self):
        people = [lead("Person %s Kumar" % chr(65 + i)) for i in range(23)]
        MV.check(people, {})
        self.assertEqual([len(b["people"]) for op, b in self.server.calls if op == "person-check"], [10, 10, 3])


class OnALead(unittest.TestCase):
    def test_the_monthly_reminder_counts_only_whos_due(self):
        today = date(2026, 12, 3)
        due = MV.due([lead(), lead("A B", job={"checked_at": "2026-11-30"}), lead("C D", job={"checked_at": "2026-10-01"}),
                      lead("", "X")], today)
        self.assertEqual([l.name for l in due], ["Rohit Raghav", "C D"])

    def test_a_person_who_moved_becomes_a_lead_at_the_new_company(self):
        old = lead(linkedin_url="https://linkedin.com/in/old")
        MV.apply(old, {"still_at": "no", "employer": "Reliance Industries Limited", "title": "DGM",
                       "profile_url": "https://linkedin.com/in/rohitraghav91"})
        new = MV.at_new_company(old)
        self.assertEqual((new.name, new.company, new.title), ("Rohit Raghav", "Reliance Industries Limited", "DGM"))
        self.assertEqual((new.email, new.phone), ("", ""))          # those were the old company's
        self.assertEqual(new.extra["moved_from"], "Ather Energy")
        self.assertEqual(new.extra["linkedin_url"], "https://linkedin.com/in/rohitraghav91")
        self.assertEqual(old.company, "Ather Energy")              # the old record is untouched

    def test_no_new_company_for_someone_still_there(self):
        still = lead()
        MV.apply(still, {"still_at": "yes", "employer": "Ather Energy"})
        self.assertIsNone(MV.at_new_company(still))


class ReadingAProfile(unittest.TestCase):
    def test_the_current_job_from_the_profile(self):
        res = {"url": "https://linkedin.com/in/rohit", "entities": [{"properties": {
            "name": "Rohit Raghav", "workHistory": [
                {"title": "DGM", "dates": {"from": "2026-08-01", "to": None},
                 "company": {"name": "Reliance Industries Limited"}},
                {"title": "Lead", "dates": {"from": "2025-04-01", "to": "2026-08-01"},
                 "company": {"name": "Ather Energy"}}]}}]}
        got = MV.read_profile({"ref": "M0", "name": "Rohit Raghav", "company": "Ather Energy"}, [res])
        self.assertEqual((got["still_at"], got["employer"], got["title"]), ("no", "Reliance Industries Limited", "DGM"))

    def test_someone_elses_profile_is_not_read_as_theirs(self):
        res = {"entities": [{"properties": {"name": "Rohith R", "workHistory": [
            {"title": "x", "dates": {"from": "2022-01-01", "to": None}, "company": {"name": "Ather Energy"}}]}}]}
        got = MV.read_profile({"ref": "M0", "name": "Rohit Raghav", "company": "Ather Energy"}, [res])
        self.assertEqual(got["still_at"], "unknown")

    def test_same_company_reads_past_legal_words(self):
        self.assertTrue(MV.same_company("Bharat Forge Ltd.", "Bharat Forge Limited"))
        self.assertFalse(MV.same_company("Tata Motors", "Tata Consumer Products"))


class Direct(unittest.TestCase):
    def test_without_the_pool_or_an_exa_key_nothing_is_asked(self):
        with mock.patch.dict(os.environ, {"EXA_API_KEY": ""}), mock.patch.object(G, "pooled", lambda: False):
            out = MV.check([lead()], {}, ask_direct=lambda a, k: self.fail("asked"))
        self.assertEqual(out["failed"], 1)
        self.assertIn("Exa key", out["why"][0])

    def test_with_an_exa_key_each_person_is_asked_with_it(self):
        keys = []

        def ask(asked, key):
            keys.append(key)
            return {"ref": asked["ref"], "still_at": "yes", "employer": "Ather Energy", "title": "",
                    "profile_url": "u"}
        with mock.patch.object(G, "pooled", lambda: False):
            out = MV.check([lead()], {"exa_api_key": "EXA-K"}, ask_direct=ask)
        self.assertEqual((keys, out["still"]), (["EXA-K"], 1))


if __name__ == "__main__":
    unittest.main()


class WithExaDecisions(unittest.TestCase):
    """4-Dec-2026: Exa Decisions answer "still there?" with a probability from the same search."""

    ASKED = {"ref": "M0", "name": "Asha Rao", "company": "Mercedes Benz India", "title": "Manager"}

    def test_the_questions_name_the_person_and_the_company(self):
        d = MV.decisions_for(self.ASKED)
        self.assertIn("Asha Rao", d["decisionPrompt"])
        self.assertEqual(d["questions"]["currently_at"]["type"], "noul")
        self.assertEqual(set(d["questions"]["company_status"]["criteria"]), {"operating", "acquired", "shut_down"})

    def test_a_sure_yes_beats_company_names_that_read_differently(self):
        res = {"url": "u", "entities": [{"properties": {"name": "Asha Rao", "workHistory": [
            {"title": "Lead", "dates": {"from": "2024-01-01", "to": None},
             "company": {"name": "Mercedes-Benz Research and Development India"}}]}}]}
        got = MV.read_profile(self.ASKED, [res], {"answers": {
            "currently_at": {"type": "noul", "noul": 0.91},
            "company_status": {"type": "choice", "choice": "operating", "probabilities": {"operating": 0.98}}}})
        self.assertEqual((got["still_at"], got["still_at_p"], got["company_status"]), ("yes", 0.91, "operating"))

    def test_without_a_sure_answer_the_profile_decides(self):
        res = {"url": "u", "entities": [{"properties": {"name": "Asha Rao", "workHistory": [
            {"title": "DGM", "dates": {"from": "2026-01-01", "to": None}, "company": {"name": "Tata Motors"}}]}}]}
        got = MV.read_profile(self.ASKED, [res], {"answers": {"currently_at": {"type": "refusal"}}})
        self.assertEqual((got["still_at"], got["still_at_p"]), ("no", None))

    def test_what_came_back_is_kept_on_the_lead(self):
        l = lead()
        MV.apply(l, {"still_at": "yes", "still_at_p": 0.88, "company_status": "acquired"})
        self.assertEqual((l.extra["job"]["still_at_p"], l.extra["job"]["company_status"]), (0.88, "acquired"))

    # 5-Dec-2026: Ather's VP of Analytics was reported as moved to a dental clinic -- another person with the same
    # name -- on an answer Exa was only 45% sure of. Unsure is never a move, and the stranger's job is not kept.
    def test_an_unsure_answer_with_a_stranger_s_profile_is_unknown(self):
        res = {"url": "u", "entities": [{"properties": {"name": "Asha Rao", "workHistory": [
            {"title": "Associate Dentist", "dates": {"from": "2025-01-01", "to": None},
             "company": {"name": "Anurag Diagnostic and Health Care"}}]}}]}
        got = MV.read_profile(self.ASKED, [res], {"answers": {"currently_at": {"type": "noul", "noul": 0.45}}})
        self.assertEqual((got["still_at"], got["still_at_p"]), ("unknown", 0.45))

    def test_a_server_s_unsure_no_is_stored_as_unknown_without_the_stranger(self):
        l = lead()
        MV.apply(l, {"still_at": "no", "still_at_p": 0.45, "employer": "Anurag Diagnostic", "title": "Associate Dentist",
                     "profile_url": "https://linkedin.com/in/someone-else"})
        self.assertEqual(l.extra["job"]["still_at"], "unknown")
        self.assertEqual((l.extra["job"]["employer"], l.extra["job"]["profile_url"]), ("", ""))
        self.assertIsNone(MV.moved(l))

    def test_a_sure_no_is_still_a_move(self):
        l = lead()
        MV.apply(l, {"still_at": "no", "still_at_p": 0.11, "employer": "Reliance Industries Limited",
                     "title": "Deputy General Manager"})
        self.assertEqual(MV.moved(l)["employer"], "Reliance Industries Limited")

    def test_an_unsure_no_stored_earlier_is_not_shown_as_a_move(self):
        l = lead()
        l.extra = {"job": {"still_at": "no", "still_at_p": 0.45, "employer": "Anurag Diagnostic",
                           "checked_at": "2026-12-05"}}
        self.assertIsNone(MV.moved(l))
