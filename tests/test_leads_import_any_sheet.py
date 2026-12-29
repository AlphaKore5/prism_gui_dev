"""Every customer lays a list out their own way. 29-Dec-2026, the owner: an import must not quietly lose any of it."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from prospector import importing as IMP                              # noqa: E402


def _read(text, encoding="utf-8"):
    with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f:
        f.write(text.encode(encoding))
    _name, header, rows = IMP.read_table(f.name)
    os.unlink(f.name)
    return header, rows, IMP.guess_mapping(header, "contacts", rows)


class OtherSpellings(unittest.TestCase):
    def test_the_way_indian_sheets_head_their_columns(self):
        header = ["Name of Company", "Concerned Person", "Designation", "E-mail ID", "Mobile No.", "City/Place", "GST No."]
        self.assertEqual(IMP.guess_mapping(header, "contacts"),
                         ["company", "name", "title", "email", "phone", "city", IMP.CUSTOM])

    def test_a_telling_word_is_enough(self):
        header = ["Party", "Purchase Person", "Their WhatsApp", "Office Website Link"]
        self.assertEqual(IMP.guess_mapping(header, "contacts"), ["company", "name", "phone", "website"])

    def test_a_header_about_the_thing_is_not_the_thing(self):
        self.assertEqual(IMP.guess_mapping(["Contact Owner", "Email Status", "Last Activity"], "contacts",
                                           [["Ravi", "Verified", "2 Dec"]]), [IMP.CUSTOM] * 3)


class WhatTheColumnsHold(unittest.TestCase):
    def test_headers_nobody_could_guess(self):
        header, rows, mapping = _read("A,B,C,D\n"
                                      "Acme Cables Pvt Ltd,\"Asha Rao, Director\",asha@acme.example,98250 12345\n"
                                      "Bolt Security Systems,\"Ravi Shah, Founder\",ravi@bolt.example,+91 98980 54321\n")
        self.assertEqual(mapping, ["company", "name", "email", "phone"])

    def test_a_name_column_full_of_firms_is_the_company(self):
        header, rows, mapping = _read("Name,City\nAcme Cables Pvt Ltd,Surat\nBolt Industries,Rajkot\n")
        self.assertEqual(mapping, ["company", "city"])


class HowTheFileIsSaved(unittest.TestCase):
    def test_a_title_above_the_header(self):
        header, rows, mapping = _read("Vendor list 2026,,\n,,\nCompany Name,Target Person,Email\nAcme,Asha Rao,a@x.example\n")
        self.assertEqual(header, ["Company Name", "Target Person", "Email"])
        self.assertEqual(len(rows), 1)

    def test_no_header_at_all(self):
        header, rows, mapping = _read("Acme Cables Pvt Ltd,asha@acme.example\nBolt Industries,ravi@bolt.example\n")
        self.assertEqual(header, ["Column 1", "Column 2"])
        self.assertEqual(mapping, ["company", "email"])
        self.assertEqual(len(rows), 2)

    def test_semicolons_tabs_and_old_windows_text(self):
        for text, encoding in (("Company;Email\nAcmé;a@x.example\n", "cp1252"), ("Company\tEmail\nAcme\ta@x.example\n", "utf-16")):
            header, rows, mapping = _read(text, encoding)
            self.assertEqual(mapping, ["company", "email"], (text, encoding))


class NothingIsLostQuietly(unittest.TestCase):
    def test_the_outcome_is_counted_before_importing(self):
        header = ["Company", "Name", "Email"]
        rows = [["Acme", "Asha", ""], ["Bolt", "", ""], ["", "", ""], ["", "Founder", ""]]
        self.assertEqual(IMP.outcome(header, rows, ["company", "name", "email"], "contacts"), (1, 1, 1))

    def test_two_columns_under_one_name_both_stay(self):
        leads, _ = IMP.contacts_from_rows(["Name", "Note", "Note"], [["Asha", "one", "two"]], ["name", IMP.CUSTOM, IMP.CUSTOM])
        self.assertEqual(leads[0].extra["custom"], {"Note": "one", "Note (2)": "two"})


if __name__ == "__main__":
    unittest.main()
