"""People appear one after another while a search runs, and are named afterwards (the owner, 28-Dec-2026)."""
import unittest
from unittest import mock
from PySide6.QtCore import Qt

from addons.leads.workers import NameFillWorker
from prospector import fullnames
from prospector.models import Lead


def lead(i):
    out = Lead(name=f"Neil P{i}.", company=f"Co {i}")
    out.extra.update({"apollo_preview": True, "apollo_id": str(i)})
    return out


class TheNameFiller(unittest.TestCase):
    def run_it(self, answers):
        worker = NameFillWorker([lead(i) for i in range(len(answers))])
        worker.AT_ONCE = 1
        told: list = []
        worker.named.connect(lambda l, name, link: told.append(name), Qt.DirectConnection)     # no event loop here
        with mock.patch.object(fullnames, "find", side_effect=answers) as ask:
            worker.run()
        return told, ask.call_count

    def test_each_row_is_answered_in_list_order(self):
        self.assertEqual(self.run_it([("Neil Patel", ""), None]), (["Neil Patel", ""], 2))

    def test_it_gives_up_when_the_search_stops_answering(self):
        self.assertEqual(self.run_it([fullnames.FAILED] * 8), ([], 3))


if __name__ == "__main__":
    unittest.main()
