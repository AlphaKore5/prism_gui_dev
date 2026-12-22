"""Opening an add-on is counted, so the operator console can say which add-ons a customer uses.

A valid lease opens an add-on with no round trip to the licence server, so unless the app reports it nobody ever knows.
"""
from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import licensing                                        # noqa: E402
import main_window                                      # noqa: E402


class AnAddOnOpeningIsReported(unittest.TestCase):
    def open(self, action: str, allowed: bool = True):
        """Press the button; answer the licence check at once, as the worker would."""
        answer = licensing.Authorization(allowed, message="no" if not allowed else "")

        class Worker:
            def __init__(self, *a):
                self.done = SimpleNamespace(connect=lambda fn: setattr(self, "proceed", fn))

            def start(self):
                self.proceed(answer)

        window = SimpleNamespace(statusBar=lambda: mock.Mock(), _workers=[], _run_id="run_1")
        opened = mock.Mock()
        with mock.patch.object(main_window, "AuthorizeWorker", Worker), \
                mock.patch.object(main_window, "QMessageBox"), \
                mock.patch.object(licensing, "require", return_value=True), \
                mock.patch.object(licensing.meter, "record") as record, \
                mock.patch.object(licensing, "report_usage") as send:
            main_window.MainWindow._authorized_then(window, "boq", action, opened)
        return opened, record, send

    def test_an_opened_add_on_is_recorded_by_its_feature_and_sent(self):
        opened, record, send = self.open("addon")
        opened.assert_called_once()
        record.assert_called_once_with("addon", stage="boq")
        send.assert_called_once_with("run_1")

    def test_a_run_is_not_counted_as_an_opening(self):
        opened, record, send = self.open("run")
        opened.assert_called_once()
        record.assert_not_called()
        send.assert_not_called()

    def test_a_refusal_counts_nothing(self):
        opened, record, send = self.open("addon", allowed=False)
        opened.assert_not_called()
        record.assert_not_called()


if __name__ == "__main__":
    unittest.main()
