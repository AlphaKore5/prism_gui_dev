"""Hunter's free search as the main source (prospector/hunter.py)."""
import unittest
from unittest import mock

from prospector import filters, gateway, hunter, merge
from prospector.apollo import is_preview
from prospector.identity import keys_of
from prospector.models import Lead


def spec(**more):
    said = {"job_titles": {"include": ["Chief Executive Officer"]}, "locations": {"include": ["India"]},
            "industries": {"include": ["Plastics & Polymers"]}}
    said.update(more)
    return filters.SearchSpec.from_dict(said)


def row(name="Neil P.", position="Managing Director", domain="acme.in", handle="h1"):
    return {"name": name, "position": position, "domain": domain, "company_name": "Acme", "reveal_handle": handle}


class TheSearch(unittest.TestCase):
    def test_it_pages_until_there_are_enough_and_keeps_only_the_titles_asked_for(self):
        pages = {"": {"people": [row(), row("Asha R.", "Sales Manager", handle="h2")], "next": "two"},
                 "two": {"people": [row(), row("Ben S.", "CEO", handle="h3")], "next": ""}}
        with mock.patch.object(gateway, "hunter_search", side_effect=lambda c, i, s, after: pages[after]) as ask:
            got = hunter.search(spec(), 10)
        self.assertEqual([p.name for p in got], ["Neil P.", "Ben S."])
        self.assertEqual(ask.call_args_list[0].args, ("IN", "117", "executive", ""))
        self.assertTrue(is_preview(got[0]))
        self.assertEqual((got[0].extra["company_domain"], got[0].extra["hunter_handle"]), ("acme.in", "h1"))
        self.assertIn("h:neil p|acme.in", keys_of(got[0]))

    def test_what_it_cannot_filter_by_it_does_not_search(self):
        for more in ({"locations": {"include": ["Vadodara"]}}, {"headcount": ["1-10"]},
                     {"companies": {"include": ["Acme"]}}, {"industries": {"include": ["Falconry"]}}):
            self.assertEqual(hunter.countries(spec(**more)), [], more)
        self.assertEqual(hunter.countries(spec()), [("IN", "India")])


class Opening(unittest.TestCase):
    def test_the_row_fills_in_and_only_an_address_that_came_counts(self):
        with mock.patch.object(gateway, "hunter_search", return_value={"people": [row(), row("Ben S.", "CEO", handle="h3")]}):
            people = hunter.search(spec(), 10)
        answer = [{"email": "neil@acme.in", "first_name": "Neil", "last_name": "Patel",
                   "verification": {"status": "valid"}}, None]
        with mock.patch.object(gateway, "hunter_reveal", return_value=answer):
            out = hunter.reveal(people)
        self.assertEqual((out["asked"], out["found"], out["missing"]), (2, 1, 1))
        self.assertEqual((people[0].name, people[0].email, people[0].extra["email_check"]),
                         ("Neil Patel", "neil@acme.in", "valid"))
        self.assertFalse(is_preview(people[0]))
        self.assertIn("h:neil p|acme.in", keys_of(people[0]))          # the next search knows this person
        self.assertTrue(is_preview(people[1]))


class OneList(unittest.TestCase):
    def test_a_full_name_completes_a_hunter_row_and_is_not_listed_twice(self):
        half = Lead(name="Neil P.", title="CEO", company="Acme")
        half.extra.update({"apollo_preview": True, "company_domain": "acme.in"})
        full = Lead(name="Neil Patel", title="CEO", company="Acme Plastics Ltd")
        full.extra.update({"company_domain": "acme.in", "linkedin": "https://www.linkedin.com/in/np"})
        leads, added, named = merge.merge_found([half], [full], 10)
        self.assertEqual((len(leads), named, leads[0].name), (1, 1, "Neil Patel"))
        other = Lead(name="Neil Pa***l", title="CEO", company="Acme")
        other.extra["apollo_preview"] = True
        self.assertEqual(len(merge.merge_found(leads, [other], 10)[0]), 1)


if __name__ == "__main__":
    unittest.main()
