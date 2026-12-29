"""A real list, 29-Dec-2026: 137 companies, a "Target Person" column, one e-mail. One row came in and 136 were thrown away."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prospector import importing as IMP                              # noqa: E402

HEADER = ["Company Name", "Location", "Target Person", "Email"]
ROWS = [["Acme Cables", "Ahmedabad", "Founder/Director (verify)", ""],
        ["Bolt Security", "Rajkot", "Asha Rao, Founder & Chairman", ""],
        ["Cable Co", "Surat", "Ravi Shah, Managing Director", "ravi@example.com"],
        ["Pan Guards", "Pan-India", "Local branch head", ""]]


class TheTargetPersonColumn(unittest.TestCase):
    def setUp(self):
        self.mapping = IMP.guess_mapping(HEADER, "contacts")

    def test_it_is_read_as_the_name(self):
        self.assertEqual(self.mapping, ["company", "location", "name", "email"])

    def test_the_name_and_the_role_are_told_apart(self):
        leads, _skipped = IMP.contacts_from_rows(HEADER, ROWS, self.mapping)
        self.assertEqual([(l.name, l.title) for l in leads], [("Asha Rao", "Founder & Chairman"), ("Ravi Shah", "Managing Director")])

    def test_a_row_with_no_person_is_kept_as_a_company(self):
        kept = IMP.company_only_rows(HEADER, ROWS, self.mapping)
        self.assertEqual([c["name"] for c in kept], ["Acme Cables", "Pan Guards"])
        self.assertEqual(kept[0]["custom"]["Target Person"], "Founder/Director (verify)")

    def test_an_ordinary_name_is_left_alone(self):
        for cell in ("Asha Rao", "Rao, Asha", "John Peter"):
            self.assertEqual(IMP.person_of(cell), (cell, ""))


if __name__ == "__main__":
    unittest.main()
