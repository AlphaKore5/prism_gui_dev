"""Get mobile numbers asks Exa first (3-Dec-2026), then the Monid sources for whoever Exa missed.

Measured on 199 people a customer had already checked: Exa found the right mobile for 50% of
them, the Monid sources 41%, the two together 62%. These hold the app to:

  · Exa asked first, ten people to a run, with who the person is and never a number;
  · the people Exa did not find, and only them, sent on to /mobile-find;
  · every read of one run carrying the same idempotency key (a number is charged once);
  · a number kept only on the row that names the person, never a desk line, and a foreign
    number only for someone not in India (the same rules as the server's copy);
  · an older server that has no Exa route never being asked it.

No network, no thread, no key, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge  # noqa: F401,E402
from prospector import exa_mobiles as X               # noqa: E402
from prospector import gateway as G                   # noqa: E402
from prospector import mobiles as M                   # noqa: E402
from prospector.models import Lead                    # noqa: E402

MOBILE = "+919825012345"


def lead(name="Asha Rao", company="Acme Works", domain="acme.com", title="Head of IT", **extra):
    l = Lead(name=name, title=title, company=company)
    l.extra = dict(extra, company_domain=domain) if domain else dict(extra)
    return l


class FakeServer:
    """/v1/leads/status, /mobile-batch-start, /mobile-batch-read and /mobile-find."""

    def __init__(self, exa_ready=True):
        self.calls: list = []
        self.exa_ready = exa_ready
        self.exa = {}                   # first name -> number Exa returns
        self.pending_reads = 0
        self.monid = {"phone": "", "kind": "", "provider": ""}
        self.taken = None               # cut the batch to the first n people

    def __call__(self, path, body):
        op = path.rsplit("/", 1)[-1]
        self.calls.append((op, body))
        if op == "status":
            return {"balance": 100, "rates": {}, "ready": {"mobile_exa": self.exa_ready, "mobile": True}}
        if op == "mobile-batch-start":
            refs = [p["ref"] for p in body["people"]][:self.taken]
            return {"run_id": "agent_run_x%d" % len(self.calls), "asked": len(refs), "refs": refs,
                    "balance": 100}
        if op == "mobile-batch-read":
            if self.pending_reads:
                self.pending_reads -= 1
                return {"result": {"state": "pending", "results": []}, "units": 0, "charged": 0, "balance": 100}
            results = [{"ref": p["ref"], "phone": self.exa[p["first_name"]], "kind": "mobile", "provider": "exa"}
                       for p in body["people"] if p["first_name"] in self.exa]
            return {"result": {"state": "done", "results": results}, "units": len(results),
                    "charged": 4 * len(results), "balance": 100}
        if op == "mobile-find":
            found = bool(self.monid.get("phone"))
            return {"result": dict(self.monid), "units": int(found), "charged": 4 if found else 0, "balance": 100}
        raise AssertionError(path)

    def ops(self, op):
        return [b for o, b in self.calls if o == op]


@pytest.mark.pooled
class ExaFirstOnThePool(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        G.set_transport(self.server)
        patch = mock.patch.object(G, "_auth_body", lambda **extra: {
            "license_id": "L-TEST", "device_fp": "D-TEST", "app_version": "0.0.0", **extra})
        patch.start()
        self.addCleanup(patch.stop)
        G.status()                                      # the server names what it can do
        self.addCleanup(G.forget)

    def find(self, leads):
        with mock.patch.object(X.time, "sleep", lambda s: None):
            return M.find(leads, {})

    def test_exa_is_asked_first_and_only_its_misses_go_on_to_monid(self):
        self.server.exa = {"Asha": MOBILE}
        self.server.monid = {"phone": "+919811112222", "kind": "mobile", "provider": "ai_ark"}
        asha, ravi = lead(), lead(name="Ravi Shah", domain="beta.com", company="Beta")
        out = self.find([asha, ravi])
        self.assertEqual([b["first_name"] for b in self.server.ops("mobile-find")], ["Ravi"])
        self.assertEqual((asha.phone, ravi.phone), (MOBILE, "+919811112222"))
        self.assertEqual(out["by"], {"exa": 1, "ai_ark": 1})
        self.assertEqual((out["found"], out["given"]), (2, 2))

    def test_the_request_names_the_person_and_never_carries_a_number(self):
        self.find([lead(phone_hint="x")])
        person = self.server.ops("mobile-batch-start")[0]["people"][0]
        self.assertEqual(set(person), {"ref", "first_name", "last_name", "company", "title", "industry",
                                       "domain", "country"})
        self.assertEqual((person["first_name"], person["last_name"], person["title"]), ("Asha", "Rao", "Head of IT"))

    def test_every_read_of_one_run_carries_the_same_key(self):
        self.server.exa = {"Asha": MOBILE}
        self.server.pending_reads = 2
        self.find([lead()])
        keys = {b["idem_key"] for b in self.server.ops("mobile-batch-read")}
        self.assertEqual(len(self.server.ops("mobile-batch-read")), 3)
        self.assertEqual(len(keys), 1)

    def test_ten_people_to_a_run(self):
        people = [lead(name="P%s Kumar" % chr(65 + i), domain="d%d.com" % i) for i in range(23)]
        self.find(people)
        self.assertEqual([len(b["people"]) for b in self.server.ops("mobile-batch-start")], [10, 10, 3])

    def test_people_the_server_did_not_take_are_not_read_but_go_on_to_monid(self):
        self.server.taken = 1
        a, b = lead(), lead(name="Ravi Shah", domain="beta.com")
        self.find([a, b])
        self.assertEqual(len(self.server.ops("mobile-batch-read")[0]["people"]), 1)
        self.assertEqual([x["first_name"] for x in self.server.ops("mobile-find")], ["Asha", "Ravi"])

    def test_a_person_with_a_mobile_already_is_never_asked(self):
        has = lead(phones=[{"number": MOBILE, "scope": "person", "kind": "mobile"}])
        self.find([has])
        self.assertEqual(self.server.ops("mobile-batch-start"), [])
        self.assertEqual(self.server.ops("mobile-find"), [])

    def test_the_same_person_twice_is_asked_and_charged_once(self):
        # 5-Dec-2026: "Yogendra Kumar" and "Yogendra Kumar PMP" at CNH were two rows of one list, and the same mobile
        # was bought twice. One is asked; both get the number.
        self.server.exa = {"Yogendra": MOBILE}
        one = lead(name="Yogendra Kumar", company="CNH", domain="cnh.com")
        two = lead(name="Yogendra Kumar PMP", company="CNH Industrial Pvt Ltd", domain="cnh.com")
        two.company = "CNH"
        out = self.find([one, two])
        self.assertEqual(sum(len(b["people"]) for b in self.server.ops("mobile-batch-start")), 1)
        self.assertEqual((one.phone, two.phone), (MOBILE, MOBILE))
        self.assertEqual((out["found"], out["given"]), (1, 2))
        self.assertEqual(M.same_person_key(lead(name="Dr. Arvind A R", company="Ashok Leyland Ltd")),
                         M.same_person_key(lead(name="Arvind A R", company="Ashok Leyland")))

    def test_the_follow_on_to_find_phones_says_so_to_the_server(self):
        self.server.exa = {"Asha": MOBILE}
        ravi = lead(name="Ravi Shah", domain="beta.com", company="Beta")
        with mock.patch.object(X.time, "sleep", lambda s: None):
            M.find([lead(), ravi], {}, follow_on=True)
        self.assertTrue(all(b.get("follow_on") is True for b in self.server.ops("mobile-batch-start")))
        self.assertTrue(all(b.get("follow_on") is True for b in self.server.ops("mobile-batch-read")))
        self.assertTrue(all(b.get("follow_on") is True for b in self.server.ops("mobile-find")))
        self.find([lead(name="Ana Ruiz", domain="g.com", company="G")])       # an ordinary lookup sends no flag
        self.assertNotIn("follow_on", self.server.ops("mobile-batch-start")[-1])

    def test_an_older_server_is_never_asked_the_exa_route(self):
        G.forget()
        self.server.exa_ready = False
        G.set_transport(self.server)
        G.status()
        self.find([lead()])
        self.assertEqual(self.server.ops("mobile-batch-start"), [])
        self.assertEqual(len(self.server.ops("mobile-find")), 1)


class ReadingExaRows(unittest.TestCase):
    PEOPLE = [{"ref": "L0", "first_name": "Asha", "last_name": "Rao", "country": ""},
              {"ref": "L1", "first_name": "Bikas", "last_name": "Panda", "country": ""},
              {"ref": "L2", "first_name": "Sujith", "last_name": "M", "country": "United Arab Emirates"}]

    def test_the_rules(self):
        got = [{"ref": "L0", "name": "Asha Rao", "phones": ["+91 98250 12345"]},
               {"ref": "L1", "name": "Gagandeep Singh", "phones": ["+91 99933 47673"]},   # someone else's row
               {"ref": "L2", "name": "Sujith M", "phones": ["+971 58104 3445"]}]
        self.assertEqual(X.read(self.PEOPLE, got), [
            {"ref": "L0", "phone": MOBILE, "kind": "mobile", "provider": "exa"},
            {"ref": "L2", "phone": "+971581043445", "kind": "unknown", "provider": "exa"}])

    def test_a_foreign_number_for_someone_in_india_and_a_desk_line_are_dropped(self):
        got = [{"ref": "L0", "name": "Asha Rao", "phones": ["+1 450-467-5459"]},
               {"ref": "L1", "name": "Bikas Panda", "phones": ["0265 2345678"]}]
        self.assertEqual(X.read(self.PEOPLE, got), [])


class ExaFirstDirect(unittest.TestCase):
    """The developer's own Exa key: this machine asks Exa, then the Monid waterfall."""

    def test_direct_mode_asks_exa_with_the_key_then_monid_for_the_rest(self):
        bodies = []

        def start(body, key, why=None):
            bodies.append((body, key))
            return "agent_run_direct01"

        def get(run_id, key, why=None):
            return {"status": "completed", "output": {"structured": {"rows": [
                {"ref": "L0", "name": "Asha Rao", "phones": [MOBILE]}]}}}
        asked = []

        def waterfall(first, last, domain, *, key, company="", title=""):
            asked.append(first)
            return {"number": "", "kind": "", "provider": "", "tried": [("ai_ark", "none")]}
        asha, ravi = lead(), lead(name="Ravi Shah", domain="beta.com")
        with mock.patch.object(X.phones, "agent_start", start), mock.patch.object(X.phones, "agent_get", get), \
                mock.patch.object(M.phone_waterfall, "find", waterfall), mock.patch.object(G, "pooled", lambda: False):
            out = M.find([asha, ravi], {"exa_api_key": "EXA-K", "monid_api_key": "MON-K"})
        self.assertEqual(bodies[0][1], "EXA-K")
        self.assertEqual(bodies[0][0]["effort"], "medium")
        self.assertLessEqual(bodies[0][0]["budget"]["maxCostDollars"], 1.0)
        self.assertEqual(asha.phone, MOBILE)
        self.assertEqual(asked, ["Ravi"])
        self.assertEqual(out["by"], {"exa": 1})


if __name__ == "__main__":
    unittest.main()
