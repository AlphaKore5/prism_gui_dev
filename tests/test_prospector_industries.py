import unittest

from prospector import filters, hunter, industries


class TheIndustryTags(unittest.TestCase):
    def test_every_tag_has_words_that_can_be_searched(self):
        self.assertGreater(len(industries.NAMES), 180)
        for name in industries.NAMES:
            words = filters.industry_words(name)
            self.assertTrue(words and all(words), name)
            for word in words:
                self.assertNotIn("&", word, name)

    def test_a_trade_without_an_industry_number_is_not_asked_of_hunter(self):
        spec = filters.SearchSpec.from_dict({"industries": {"include": ["Springs"]},
                                             "locations": {"include": ["India"]}})
        self.assertEqual(hunter.countries(spec), [])
        spec = filters.SearchSpec.from_dict({"industries": {"include": ["Apparel & Fashion"]},
                                             "locations": {"include": ["India"]}})
        self.assertEqual(hunter.countries(spec), [("IN", "India")])

    def test_half_typed_and_misspelt_words_find_their_tag(self):
        self.assertEqual(industries.starting("garm"), ["Apparel & Fashion"])
        self.assertEqual(industries.close("pharmacutical"), ["Pharmaceuticals"])
        self.assertEqual(industries.close("hydraulics"), [])


if __name__ == "__main__":
    unittest.main()
