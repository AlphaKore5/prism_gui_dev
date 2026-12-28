"""One list out of two sources (prospector/merge.py), and the words an industry is searched by."""
import unittest

from prospector import filters, merge
from prospector.apollo import PREVIEW, is_half_named, is_preview
from prospector.models import Lead


def _half(name="Khaysh Po***s", company="Unique Plastics"):
    lead = Lead(name=name, title="CEO", company=company)
    lead.extra[PREVIEW] = True
    lead.extra["apollo_id"] = "a1"
    return lead


def _full(name="Khaysh Poonawals", company="Unique Plastics Pvt Ltd", link="https://www.linkedin.com/in/kp"):
    lead = Lead(name=name, title="Chief Executive Officer", company=company)
    lead.extra["linkedin"] = link
    return lead


class AHalfNameIsCompleted(unittest.TestCase):
    def test_the_same_person_gets_the_name_and_the_link(self):
        leads, added, named = merge.merge_found([_half()], [_full()], 10)
        self.assertEqual((len(leads), added, named), (1, 0, 1))
        self.assertEqual(leads[0].name, "Khaysh Poonawals")
        self.assertEqual(leads[0].extra["linkedin"], "https://www.linkedin.com/in/kp")
        self.assertEqual(leads[0].extra["apollo_id"], "a1")
        self.assertTrue(leads[0].extra["free_name"])            # named, and its e-mail still comes by opening it
        self.assertFalse(is_half_named(leads[0]))

    def test_another_surname_or_company_is_another_person(self):
        for other in (_full(name="Khaysh Patel"), _full(company="Unity Plastics")):
            leads, added, named = merge.merge_found([_half()], [other], 10)
            self.assertEqual((len(leads), added, named), (2, 1, 0))
            self.assertTrue(is_preview(leads[0]))

    def test_nobody_is_listed_twice_or_past_the_limit(self):
        a, b = _full(name="Asha Rao", link="u1"), _full(name="Ben Shah", link="u2")
        leads, added, _ = merge.merge_found([a], [a, b, _full(name="Cyrus Dalal", link="u3")], 2)
        self.assertEqual(([x.name for x in leads], added), (["Asha Rao", "Ben Shah"], 1))


class TheFreeSearch(unittest.TestCase):
    def spec(self):
        return filters.SearchSpec.from_dict({"job_titles": {"include": ["CEO"]}, "locations": {"include": ["India"]},
                                             "industries": {"include": ["Plastics & Polymers"]}})

    def test_each_query_asks_differently(self):
        self.assertEqual(merge.free_queries(self.spec()), [
            {"title": "CEO", "location": "India", "keywords": "plastics"},
            {"title": "CEO", "location": "India", "keywords": "polymers"},
            {"description": "CEO of plastics companies in India"},
            {"description": "CEO of polymers companies in India"}])

    def test_a_row_outside_the_filters_or_half_empty_is_left_out(self):
        rows = [{"name": "Asha Rao", "title": "CEO", "company": "Acme", "location": "Pune, India",
                 "linkedinUrl": "https://www.linkedin.com/in/asha"},
                {"name": "Far Away", "title": "CEO", "company": "Acme", "location": "Berlin, Germany"},
                {"name": "No Company", "title": "CEO", "company": "", "location": "India"}]
        got = merge.free_leads(rows, self.spec())
        self.assertEqual([(x.name, x.industry) for x in got], [("Asha Rao", "Plastics & Polymers")])
        self.assertEqual(got[0].extra["linkedin"], "https://www.linkedin.com/in/asha")


class AnIndustryIsSearchedByItsWords(unittest.TestCase):
    def test_a_joined_name_is_split(self):
        self.assertEqual(filters.industry_words("Plastics & Polymers"), ["plastics", "polymers"])
        self.assertEqual(filters.industry_words("Nuts & Bolts"), ["Nuts", "Bolts"])
        self.assertEqual(filters.industry_words("Cement"), ["Cement"])

    def test_no_suggested_industry_is_searched_with_an_ampersand(self):
        for label in filters.INDUSTRY_SUGGESTIONS:
            for word in filters.industry_words(label):
                self.assertNotIn("&", word, label)


if __name__ == "__main__":
    unittest.main()
