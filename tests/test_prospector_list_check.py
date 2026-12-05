"""Check a list (3-Dec-2026): a customer's own contact file checked, not imported — who has moved,
and each person's mobile looked up BLIND (from name, designation and company) and compared with
the list's own number. These hold it to:

  · the list's numbers never being sent to any lookup;
  · same / different / not found / no number on the list, read the way the 3-Dec check read them
    (an Indian number with or without +91, and an "Alternate Number" column, all count);
  · a report with one row per person, written as .xlsx;
  · the Import menu's entry pricing the check before it runs, and adding nobody to Leads.

No network, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from prospector import exa_mobiles as X               # noqa: E402
from prospector import gateway as G                   # noqa: E402
from prospector import list_check as LC               # noqa: E402
from prospector.models import Lead                    # noqa: E402


def lead(name, company, phone="", alt="", title="Manager", email=""):
    l = Lead(name=name, title=title, company=company, phone=phone, email=email)
    l.extra = {"custom": {"Alternate Number": alt}} if alt else {}
    return l


class Server:
    def __init__(self):
        self.calls = []
        self.exa = {}                       # first name -> number
        self.moved = {}                     # name -> employer now

    def __call__(self, path, body):
        op = path.rsplit("/", 1)[-1]
        self.calls.append((op, body))
        if op == "status":
            return {"balance": 1000, "rates": {}, "ready": {"mobile_exa": True, "person_check": True, "mobile": True}}
        if op == "person-check":
            rows = [{"ref": p["ref"], "still_at": "no" if p["name"] in self.moved else "yes",
                     "employer": self.moved.get(p["name"], p["company"]), "title": "",
                     "profile_url": "https://linkedin.com/in/x"} for p in body["people"]]
            return {"result": {"results": rows}, "units": len(rows), "charged": len(rows), "balance": 900}
        if op == "mobile-batch-start":
            return {"run_id": "agent_run_list01", "refs": [p["ref"] for p in body["people"]], "balance": 900}
        if op == "mobile-batch-read":
            res = [{"ref": p["ref"], "phone": self.exa[p["first_name"]], "kind": "mobile", "provider": "exa"}
                   for p in body["people"] if p["first_name"] in self.exa]
            return {"result": {"state": "done", "results": res}, "units": len(res), "charged": 4 * len(res),
                    "balance": 900}
        if op == "mobile-find":
            return {"result": {"phone": "", "kind": "", "provider": ""}, "units": 0, "charged": 0, "balance": 900}
        raise AssertionError(path)

    def sent(self):
        return [b for _op, b in self.calls]


@pytest.mark.pooled
class CheckingAList(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        G.set_transport(self.server)
        patch = mock.patch.object(G, "_auth_body", lambda **extra: {
            "license_id": "L-TEST", "device_fp": "D-TEST", "app_version": "0.0.0", **extra})
        patch.start()
        self.addCleanup(patch.stop)
        sleep = mock.patch.object(X.time, "sleep", lambda s: None)
        sleep.start()
        self.addCleanup(sleep.stop)
        G.status()
        self.addCleanup(G.forget)

    def people(self):
        return [lead("Asha Rao", "Acme Works", phone="9825012345", email="asha@acme.example"),
                lead("Ravi Shah", "Beta Tools", phone="+91 98111 12222"),
                lead("Chirag Shah", "Gamma Fab", phone="7000000001", alt="9811133333"),
                lead("Dina Patel", "Delta Co", phone="9000011111"),
                lead("Esha Iyer", "Eta Ltd")]

    def test_the_verdicts(self):
        self.server.exa = {"Asha": "+919825012345", "Ravi": "+919999999999", "Chirag": "+919811133333",
                           "Esha": "+919822222222"}
        self.server.moved = {"Ravi Shah": "Omega Motors"}
        out = LC.check(self.people(), {})
        v = {r["name"]: r["verdict"] for r in out["rows"]}
        self.assertEqual(v["Asha Rao"], LC.VERDICTS["same"])
        self.assertEqual(v["Ravi Shah"], LC.VERDICTS["different"])
        self.assertEqual(v["Chirag Shah"], LC.VERDICTS["same"])          # the Alternate Number column
        self.assertEqual(v["Dina Patel"], LC.VERDICTS["not_found"])
        self.assertEqual(v["Esha Iyer"], LC.VERDICTS["none_on_list"])
        self.assertEqual((out["counts"]["same"], out["counts"]["moved"]), (2, 1))
        ravi = next(r for r in out["rows"] if r["name"] == "Ravi Shah")
        self.assertEqual((ravi["still_at"], ravi["now_employer"]), ("No — moved", "Omega Motors"))

    def test_an_unsure_move_stored_earlier_is_couldnt_tell_and_names_no_stranger(self):
        # 5-Dec-2026: the report said a VP had "moved" to a dental clinic -- another person with the name, on a 45%
        # answer stored before the rule. Checked this month, so not asked again: the report reads it by the rule.
        from datetime import date
        people = self.people()
        people[0].extra = {"job": {"still_at": "no", "still_at_p": 0.45, "employer": "Anurag Diagnostic",
                                   "title": "Associate Dentist", "profile_url": "https://x/someone-else",
                                   "checked_at": date.today().isoformat()}}
        out = LC.check(people, {})
        asha = next(r for r in out["rows"] if r["name"] == "Asha Rao")
        self.assertEqual((asha["still_at"], asha["now_employer"], asha["now_title"], asha["profile_url"]),
                         ("Couldn't tell", "", "", ""))

    def test_what_prism_already_found_is_reused_not_bought_again(self):
        # 5-Dec-2026: a list of people looked up an hour earlier cost 52 credits, 46 of them for answers Prism had.
        from datetime import date
        today = date.today().isoformat()
        known = lead("Asha Rao", "Acme Works Pvt Ltd")
        known.extra = {"phones": [{"number": "+919825012345", "kind": "mobile", "scope": "person",
                                   "provider": "exa"}],
                       "job": {"still_at": "yes", "employer": "Acme Works", "checked_at": today}}
        people = self.people()
        self.assertEqual(LC.to_ask(people, [known]), (4, 4))       # Asha needs nothing; the other four both
        out = LC.check(people, {}, known=[known])
        asha = next(r for r in out["rows"] if r["name"] == "Asha Rao")
        self.assertEqual(asha["verdict"], LC.VERDICTS["same"])
        asked = [p["name"] for op, b in self.server.calls if op == "person-check" for p in b["people"]]
        asked += [p["first_name"] for op, b in self.server.calls if op == "mobile-batch-start" for p in b["people"]]
        self.assertNotIn("Asha Rao", asked)
        self.assertNotIn("Asha", asked)

    def test_a_number_from_a_list_is_never_reused_as_found(self):
        known = lead("Asha Rao", "Acme Works", phone="9825012345")   # came with a number: nothing a lookup found
        self.assertEqual(LC.to_ask(self.people(), [known]), (5, 5))

    def test_the_lists_own_numbers_are_never_sent(self):
        LC.check(self.people(), {})
        sent = repr(self.server.sent())
        for digits in ("9825012345", "9811112222", "7000000001", "9811133333", "9000011111"):
            self.assertNotIn(digits, sent)

    def test_the_report_is_an_xlsx_with_a_row_per_person(self):
        out = LC.check(self.people(), {})
        path = os.path.join(tempfile.mkdtemp(), "checked.xlsx")
        LC.write_report(out["rows"], path)
        from openpyxl import load_workbook
        ws = load_workbook(path).active
        self.assertEqual([c.value for c in ws[1]], [label for _k, label in LC.COLUMNS])
        self.assertEqual(ws.max_row, 6)


class ReadingNumbers(unittest.TestCase):
    def test_numbers_are_read_the_way_the_sheet_writes_them(self):
        self.assertEqual(LC.list_numbers(lead("A B", "C", phone="+91-98250 12345|9811122233")),
                         ["9825012345", "9811122233"])
        self.assertEqual(LC.list_numbers(lead("A B", "C", phone="")), [])

    def test_verdict(self):
        self.assertEqual(LC.verdict(["9825012345"], "+919825012345"), "same")
        self.assertEqual(LC.verdict(["9825012345"], "+919999999999"), "different")
        self.assertEqual(LC.verdict(["9825012345"], ""), "not_found")
        self.assertEqual(LC.verdict([], "+919825012345"), "none_on_list")


from test_leads_cockpit import _FakeSignal, _Workbench  # noqa: E402


class _FakeListWorker:
    made: list = []

    def __init__(self, leads, cfg, known=None):
        self.leads, self.started, self.known = leads, False, known
        self.progress, self.done, self.failed = _FakeSignal(), _FakeSignal(), _FakeSignal()
        _FakeListWorker.made.append(self)

    def start(self):
        self.started = True


class FromTheImportMenu(_Workbench):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(self._WB.LeadsWorkbench, "_refresh_credits", lambda _self: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        _FakeListWorker.made = []
        orig = self._WB.LeadsListCheckWorker
        self._WB.LeadsListCheckWorker = _FakeListWorker
        self.addCleanup(setattr, self._WB, "LeadsListCheckWorker", orig)

    @pytest.mark.pooled
    def test_the_file_is_read_priced_and_handed_to_the_worker_and_nobody_is_added(self):
        wb = self._WB.LeadsWorkbench({})
        G.set_transport(Server())
        self.addCleanup(G.set_transport, None)
        self.addCleanup(G.forget)
        patch = mock.patch.object(G, "_auth_body", lambda **e: {"license_id": "L", "device_fp": "D", **e})
        patch.start()
        self.addCleanup(patch.stop)
        wb._on_credits(G.status())
        asked = []
        wb._confirm_list_check = lambda n: asked.append(n) or True
        csv_path = os.path.join(tempfile.mkdtemp(), "list.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write("Industry,Company,Person Name,Designation,Contact Number\n"
                    "Auto,Acme Works,Asha Rao,Head of IT,9825012345\n"
                    "Auto,Beta Tools,Ravi Shah,Manager,9811112222\n"
                    "Auto,,,,\n")
        contacts_before = list(wb._contacts)
        wb._check_list_file(csv_path)
        self.assertEqual(asked, [2])
        [worker] = _FakeListWorker.made
        self.assertEqual([l.name for l in worker.leads], ["Asha Rao", "Ravi Shah"])
        self.assertTrue(worker.started)
        self.assertEqual(wb._contacts, contacts_before)

    def test_the_import_menu_offers_it(self):
        wb = self._WB.LeadsWorkbench({})
        texts = [a.text() for a in wb._cockpit.leads._import_btn.menu().actions()]
        self.assertTrue(any(t.startswith("Check a list") for t in texts))


if __name__ == "__main__":
    unittest.main()
