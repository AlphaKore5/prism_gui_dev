"""The person panel's wording, from the owner's two screenshots of 29-Dec-2026."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from addons.leads import evidence                                    # noqa: E402
from prospector import triage                                        # noqa: E402
from prospector.models import Dimension, Lead                        # noqa: E402


class TheLevelInAScore(unittest.TestCase):
    def test_a_factory_manager_is_not_a_cto(self):
        _score, why = triage.score_lead(Lead(name="S", title="Plant Head and Factory Manager", company="T"), "automation", [])
        self.assertIn("Head-level", why)
        self.assertNotIn("Cto", why)

    def test_a_cto_is_written_as_people_write_it(self):
        self.assertIn("CTO-level", triage.score_lead(Lead(name="S", title="CTO", company="T"), "automation", [])[1])

    def test_a_saved_wrong_level_is_read_again(self):
        self.assertEqual(triage.tidy_reason("Cto-level · matches plant", "Factory Manager"), "Manager-level · matches plant")
        self.assertEqual(triage.tidy_reason("owner of a machine shop", "Owner"), "owner of a machine shop")


class TheQualificationCard(unittest.TestCase):
    def test_unknown_lines_with_one_reason_are_said_once(self):
        same = "The news found doesn't say either way."
        dims = [Dimension("Need", "unknown", same), Dimension("Authority", "pass", "A senior role."), Dimension("Budget", "unknown", same),
                Dimension("Fit", "unknown", "Not enough known about Acme.")]
        self.assertEqual(evidence.unknown_groups(dims), [(["Need", "Budget"], same), (["Fit"], "Not enough known about Acme.")])


class TheNewsUnderWhyNow(unittest.TestCase):
    def test_no_markdown_and_no_second_headline(self):
        title = "Acme builds a new plant | The Times"
        self.assertEqual(evidence.tidy_snippet("# Acme builds a new plant Acme said on Monday ## Jobs [here](https://x.example)", title),
                         "Acme said on Monday Jobs here")
        self.assertEqual(evidence.tidy_snippet("Sales rose 4% - the most in a year.", "Results"), "Sales rose 4% - the most in a year.")


if __name__ == "__main__":
    unittest.main()
