"""Email Outreach, 10-Dec-2026: several addresses, several versions, the free list check, Check my domain.

Pure logic only (no Qt, no network): DNS answers are injected.
"""
from __future__ import annotations

import unittest
from collections import Counter
from unittest import mock

from addons.email import campaign, domaincheck, listcheck, versions


def people(n):
    return [{"email": f"p{i}@acme.in", "name": f"P{i}"} for i in range(n)]


class SeveralAddresses(unittest.TestCase):
    def test_turns_split_a_list_evenly(self):
        g = campaign.groups(people(1000), 3, seed=1)
        self.assertEqual(sorted(len(v) for v in g.values()), [333, 333, 334])
        self.assertEqual(sum(len(v) for v in g.values()), 1000)

    def test_everyone_is_sent_once(self):
        g = campaign.groups(people(101), 4, 5, seed=7)
        emails = [p["email"] for v in g.values() for p in v]
        self.assertEqual(sorted(emails), sorted(p["email"] for p in people(101)))

    def test_random_mode_uses_every_address_on_a_long_list(self):
        g = campaign.groups(people(600), 3, mode=campaign.RANDOM, seed=3)
        self.assertTrue(all(len(v) > 100 for v in g.values()))

    def test_versions_are_used_about_equally(self):
        picks = Counter(v for _s, v in campaign.assign(people(1000), 3, 5, seed=2))
        self.assertEqual(set(picks), {0, 1, 2, 3, 4})
        self.assertEqual(set(picks.values()), {200})

    def test_one_address_one_version_is_todays_send(self):
        g = campaign.groups(people(5), 1)
        self.assertEqual([p["email"] for p in g[0]], [p["email"] for p in people(5)])
        self.assertTrue(all(p["version"] == 0 for p in g[0]))

    def test_an_empty_list_or_no_address_assigns_nothing(self):
        self.assertEqual(campaign.assign([], 3), [])
        self.assertEqual(campaign.assign(people(3), 0), [])

    def test_days_to_finish_follows_the_slowest_address(self):
        self.assertEqual(campaign.days_to_finish([334, 333, 333], [100, 100, 100]), 4)
        self.assertEqual(campaign.days_to_finish([500, 500], [100, 0]), 5)
        self.assertEqual(campaign.days_to_finish([0, 10], [0, 0]), 1)

    def test_the_customer_may_choose_any_number_and_is_only_warned(self):
        self.assertFalse(campaign.risky(30))
        self.assertTrue(campaign.risky(100))
        self.assertTrue(campaign.risky(0))          # no limit at all


ORIGINAL_S = "Spring range for {name}"
ORIGINAL_B = ("Hi {name},\nOur 1.6 mm CRCA panels start at Rs 4,500 per set, 45 sets ready by 20 Dec.\n"
              "See https://acme.in/spring or write to sales@acme.in.\nRegards")


class Versions(unittest.TestCase):
    def test_the_question_is_short_and_carries_the_email(self):
        q = versions.question(ORIGINAL_S, ORIGINAL_B, 5)
        self.assertIn("5 different ways", q)
        self.assertIn(ORIGINAL_B, q)
        self.assertLess(len(q.splitlines()), 20)

    def test_parse_reads_each_version(self):
        text = ("=== VERSION 1 ===\nSubject: New spring panels for {name}\n\nHello {name},\nbody one\n\n"
                "=== VERSION 2 ===\n**Subject:** Ready by 20 Dec\n\nbody two\n---\n")
        self.assertEqual(versions.parse(text), [("New spring panels for {name}", "Hello {name},\nbody one"),
                                                ("Ready by 20 Dec", "body two")])

    def test_parse_drops_a_part_without_subject_or_body(self):
        self.assertEqual(versions.parse("=== VERSION 1 ===\nno subject here\n=== VERSION 2 ===\nSubject: x\n"), [])

    def test_a_faithful_version_passes(self):
        b = ("Hello {name},\nWe have 1.6 mm CRCA panels from Rs 4,500 a set; 45 sets can be ready by 20 Dec.\n"
             "Details: https://acme.in/spring, or mail sales@acme.in.\nThanks")
        self.assertEqual(versions.changed_facts(ORIGINAL_S, ORIGINAL_B, "Panels for {name}", b),
                         {"missing": [], "added": []})

    def test_a_changed_price_or_link_is_caught(self):
        b = ("Hello {name},\nPanels from Rs 4,000 a set, 45 sets by 20 Dec, 1.6 mm CRCA.\n"
             "https://acme.in/offer sales@acme.in")
        diff = versions.changed_facts(ORIGINAL_S, ORIGINAL_B, "For {name}", b)
        self.assertIn("4500", diff["missing"])
        self.assertIn("https://acme.in/spring", diff["missing"])
        self.assertIn("4000", diff["added"])

    def test_a_lost_name_blank_is_caught(self):
        diff = versions.changed_facts(ORIGINAL_S, ORIGINAL_B, "Spring range", ORIGINAL_B.replace("{name}", "there"))
        self.assertIn("{name}", diff["missing"])

    def test_usable_marks_bad_versions_and_drops_copies(self):
        found = [(ORIGINAL_S, ORIGINAL_B), ("A", ORIGINAL_B.replace("4,500", "4,000")), ("B", ORIGINAL_B),
                 ("B", ORIGINAL_B)]
        out = versions.usable(ORIGINAL_S, ORIGINAL_B, found)
        self.assertEqual([(v["subject"], v["ok"]) for v in out], [("A", False), ("B", True)])


def fake_lookup(answers):
    calls = []

    def look(domain):
        calls.append(domain)
        return answers.get(domain, listcheck.OK)
    return look, calls


class FreeListCheck(unittest.TestCase):
    def test_each_problem_is_named(self):
        look, _ = fake_lookup({"deadco.in": listcheck.NO_MAIL_SERVER, "slow.in": listcheck.UNKNOWN})
        rows = listcheck.check(["ravi@tata.com", "ravi@gmail", "RAVI@tata.com", "x@mailinator.com",
                                "a@deadco.in", "info@acme.in", "b@slow.in", "a..b@acme.in"], look)
        self.assertEqual([r["status"] for r in rows],
                         ["ok", "bad_format", "duplicate", "throwaway", "no_mail_server", "ok", "unknown", "bad_format"])
        self.assertEqual([r["remove"] for r in rows], [False, True, True, True, True, False, False, True])
        self.assertTrue(rows[5]["role"])

    def test_each_domain_is_looked_up_once(self):
        look, calls = fake_lookup({})
        listcheck.check([f"p{i}@acme.in" for i in range(50)] + ["x@b.in"], look)
        self.assertEqual(calls, ["acme.in", "b.in"])

    def test_summary_counts(self):
        look, _ = fake_lookup({})
        s = listcheck.summary(listcheck.check(["a@acme.in", "bad", "sales@acme.in"], look))
        self.assertEqual((s["ok"], s["bad_format"], s["roles"]), (2, 1, 1))


class ADeadFirstNameServer(unittest.TestCase):
    """12-Dec-2026: the owner's laptop listed a name server that never answered, and every address came back "could not check"."""

    def test_the_next_server_gets_time_and_the_one_that_answered_is_asked_first(self):
        import dns.resolver
        asked = []

        class Answer(list):
            nameserver = "192.168.1.1"

        class Resolver:
            def __init__(self):
                self.nameservers = ["10.0.0.1", "192.168.1.1"]

            def resolve(self, name, kind):
                asked.append((list(self.nameservers), self.timeout, self.lifetime))
                return Answer()

        with mock.patch.object(dns.resolver, "Resolver", Resolver), mock.patch.object(listcheck, "_answered_last", ""):
            listcheck.mail_domain_status("acme.in")
            domaincheck._txt("acme.in")
            domaincheck._mx("acme.in")
        self.assertEqual([servers[0] for servers, _t, _l in asked], ["10.0.0.1", "192.168.1.1", "192.168.1.1"])
        for _servers, per_server, lifetime in asked:
            self.assertGreaterEqual(lifetime, 2 * per_server)


def dns_answers(txt_map, mx_map):
    def txt(name):
        return txt_map.get(name, [])

    def mx(name):
        return mx_map.get(name, [])
    return txt, mx


class CheckMyDomain(unittest.TestCase):
    def states(self, result):
        return {i["name"]: i["state"] for i in result["items"]}

    def test_a_well_set_google_domain_is_all_green(self):
        txt, mx = dns_answers({"acme.in": ["v=spf1 include:_spf.google.com ~all"],
                               "google._domainkey.acme.in": ["v=DKIM1; k=rsa; p=MIIB"],
                               "_dmarc.acme.in": ["v=DMARC1; p=none"]},
                              {"acme.in": ["aspmx.l.google.com"]})
        r = domaincheck.check("sales@acme.in", txt, mx)
        self.assertEqual(r["provider"], "Google Workspace")
        self.assertEqual(set(self.states(r).values()), {"good"})
        self.assertTrue(r["ok"])

    def test_missing_records_come_with_the_line_to_add(self):
        txt, mx = dns_answers({}, {"acme.in": ["acme-in.mail.protection.outlook.com"]})
        r = domaincheck.check("sales@acme.in", txt, mx)
        items = {i["name"]: i for i in r["items"]}
        self.assertEqual(items["SPF"]["fix"]["value"], "v=spf1 include:spf.protection.outlook.com ~all")
        self.assertEqual(items["DMARC"]["fix"], {"type": "TXT", "host": "_dmarc",
                                                 "value": "v=DMARC1; p=none; rua=mailto:sales@acme.in"})
        self.assertIn("Microsoft 365", items["DKIM"]["words"])
        self.assertFalse(r["ok"])

    def test_spf_that_forgets_the_provider_or_allows_everyone(self):
        txt, mx = dns_answers({"a.in": ["v=spf1 include:secureserver.net ~all"]}, {"a.in": ["aspmx.l.google.com"]})
        item = next(i for i in domaincheck.check("x@a.in", txt, mx)["items"] if i["name"] == "SPF")
        self.assertEqual(item["state"], "warn")
        self.assertIn("include:_spf.google.com", item["fix"]["value"])
        txt, mx = dns_answers({"b.in": ["v=spf1 +all"]}, {"b.in": []})
        item = next(i for i in domaincheck.check("x@b.in", txt, mx)["items"] if i["name"] == "SPF")
        self.assertEqual((item["state"], item["fix"]["value"]), ("bad", "v=spf1 ~all"))

    def test_two_spf_lines_are_an_error(self):
        txt, mx = dns_answers({"a.in": ["v=spf1 include:x ~all", "v=spf1 include:y ~all"]}, {"a.in": ["mx.a.in"]})
        self.assertEqual(self.states(domaincheck.check("x@a.in", txt, mx))["SPF"], "bad")

    def test_a_gmail_address_has_nothing_to_set(self):
        r = domaincheck.check("me@gmail.com", *dns_answers({}, {}))
        self.assertTrue(r["free_mail"] and r["ok"])

    def test_offline_is_unknown_not_red(self):
        r = domaincheck.check("x@a.in", lambda n: None, lambda n: None)
        self.assertEqual(self.states(r)["MX"], "unknown")
        self.assertEqual(self.states(r)["SPF"], "unknown")


if __name__ == "__main__":
    unittest.main()
