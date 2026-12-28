"""Full names for half-named rows, found by the free search (prospector/fullnames.py)."""
import unittest
from unittest import mock

from prospector import fullnames, gateway, merge, mobiles
from prospector.apollo import is_half_named, is_preview
from prospector.identity import keys_of
from prospector.models import Lead


def half(name="Neil Pa***l", company="Acme Pvt Ltd", **extra):
    lead = Lead(name=name, title="CEO", company=company)
    lead.extra.update(dict({"apollo_preview": True, "apollo_id": "a1", "company_domain": "acme.in"}, **extra))
    return lead


def said(*names, company="Acme"):
    return [{"name": n, "company": company, "linkedinUrl": "https://www.linkedin.com/in/x"} for n in names]


class TheLookup(unittest.TestCase):
    def find(self, rows):
        with mock.patch.object(gateway, "name_rows", return_value=rows) as ask:
            got = fullnames.find(half())
        self.assertEqual(ask.call_args.args, ("Acme", "Neil"))
        return got

    def test_one_person_who_fits_is_the_answer(self):
        self.assertEqual(self.find(said("Neil Patel", "Neil Shah"))[0], "Neil Patel")

    def test_two_who_fit_another_company_or_nobody_is_no_answer(self):
        for rows in (said("Neil Patel", "Neil Paul"), said("Neil Patel", company="Other Works"), []):
            self.assertIsNone(self.find(rows), rows)

    def test_a_search_that_cannot_be_asked_says_so(self):
        self.assertEqual(self.find(None), fullnames.FAILED)


class ANamedRow(unittest.TestCase):
    def test_it_is_still_opened_for_its_email_but_its_number_can_be_asked_for_now(self):
        lead = half()
        keys = keys_of(lead)
        self.assertTrue(mobiles.needs_name_first(lead))
        merge.name_row(lead, "Neil Patel", "https://www.linkedin.com/in/np")
        self.assertTrue(is_preview(lead))                       # "Find email" still opens it
        self.assertFalse(is_half_named(lead))
        self.assertTrue(mobiles.needs_mobile(lead))
        self.assertFalse(mobiles.needs_name_first(lead))        # no second charge just to learn the name
        self.assertTrue(keys <= keys_of(lead))                  # ticks and "already found" survive


class ShownAsItComes(unittest.TestCase):
    def test_hunters_places_are_kept_until_it_has_answered(self):
        others = [Lead(name=f"Person {i}", company=f"Co {i}") for i in range(20)]
        early = merge.compose([], [], others, 10, waiting=True)
        self.assertEqual(len(early), 4)
        hunted = [half(f"H{i} P.", f"Hunt {i}", apollo_id="", hunter_handle=str(i), company_domain=f"h{i}.in")
                  for i in range(8)]
        final = merge.compose(hunted, [], others, 10)
        self.assertEqual(len(final), 10)
        self.assertEqual(sum(1 for l in final if l.extra.get("hunter_handle")), 6)      # six places in ten are Hunter's


if __name__ == "__main__":
    unittest.main()
