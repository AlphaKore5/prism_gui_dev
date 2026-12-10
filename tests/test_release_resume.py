"""release_all's resume must not count a half-finished upload as present: GitHub
lists it by name (state "starter") although it cannot be downloaded."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))
sys.path.insert(0, ROOT)

import release_all as R                                     # noqa: E402

ASSETS = [{"name": "whole.pak", "state": "uploaded"},
          {"name": "half.pak", "state": "starter"}]


@unittest.skipUnless(shutil.which("jq"), "needs jq to run gh's -q filter")
class ListAssets(unittest.TestCase):
    def test_a_half_finished_upload_is_not_present(self):
        real = subprocess.run

        def gh(cmd, **_):                       # gh api --paginate ... -q FILTER
            out = real(["jq", "-r", cmd[cmd.index("-q") + 1]],
                       input=json.dumps(ASSETS), capture_output=True, text=True,
                       check=True).stdout
            return subprocess.CompletedProcess(cmd, 0, out, "")

        with mock.patch.object(R.subprocess, "run", gh):
            self.assertEqual(R._list_assets("o/r", 1), {"whole.pak"})


if __name__ == "__main__":
    unittest.main()
