"""release_all uploads one file per request, paced, and stops the whole run at
GitHub's first rate-limit refusal (ISS-052: production 2.0.1 uploaded 40 files
per call, kept going after each refusal, and GitHub allowed fewer files every
hour). No network: `gh` is replaced by a fake that records what was asked."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))
sys.path.insert(0, ROOT)

import release_all as R                                     # noqa: E402


class FakeGh:
    """Answers the gh calls upload_missing makes. `uploaded` and `broken` are
    the release's assets; `fail` maps a file name to the stderr of its next
    upload attempts (consumed one per attempt)."""

    def __init__(self, uploaded=(), broken=None, fail=None):
        self.uploaded = set(uploaded)
        self.broken = dict(broken or {})
        self.fail = {k: list(v) for k, v in (fail or {}).items()}
        self.posts, self.deletes = [], []

    def __call__(self, cmd, **_):
        joined = " ".join(cmd)
        if "releases/tags/" in joined:
            return subprocess.CompletedProcess(cmd, 0, "7\n", "")
        if "-X" in cmd and "DELETE" in cmd:
            self.deletes.append(cmd[-1])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "-X" in cmd and "POST" in cmd:
            name = cmd[cmd.index("-X") + 2].split("name=", 1)[1]
            self.posts.append(name)
            if self.fail.get(name):
                return subprocess.CompletedProcess(cmd, 1, "", self.fail[name].pop(0))
            self.uploaded.add(name)
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        if "--paginate" in cmd:
            q = cmd[cmd.index("-q") + 1]
            if '!="uploaded"' in q:
                out = "".join(f"{aid}\t{n}\n" for n, aid in self.broken.items())
            else:
                out = "".join(n + "\n" for n in sorted(self.uploaded))
            return subprocess.CompletedProcess(cmd, 0, out, "")
        raise AssertionError(f"unexpected gh call: {joined}")


class Upload(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.names = ["a.pak", "b.pak", "c.pak"]
        for n in self.names:
            open(os.path.join(self.dir, n), "wb").write(b"x")
        self.expected = {n: n for n in self.names}
        p = mock.patch.object(R.time, "sleep")
        self.sleep = p.start()
        self.addCleanup(p.stop)

    def go(self, gh):
        with mock.patch.object(R.subprocess, "run", gh):
            return R.upload_missing("o/r", "v1-assets-x", self.dir, self.expected)

    def test_one_request_per_missing_file_with_a_pause_between(self):
        gh = FakeGh(uploaded={"a.pak"})
        self.assertEqual(self.go(gh), [])
        self.assertEqual(gh.posts, ["b.pak", "c.pak"])
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list],
                         [R.UPLOAD_PAUSE] * 2)

    def test_a_half_finished_upload_is_deleted_and_sent_again(self):
        gh = FakeGh(uploaded={"a.pak", "c.pak"}, broken={"b.pak": 99, "other.bin": 98})
        self.assertEqual(self.go(gh), [])
        self.assertEqual(gh.deletes, ["repos/o/r/releases/assets/99"])  # not other.bin
        self.assertEqual(gh.posts, ["b.pak"])

    def test_the_first_rate_refusal_stops_without_retrying(self):
        gh = FakeGh(fail={"a.pak": ["HTTP 403: You have exceeded a secondary rate limit"]})
        with self.assertRaises(R.RateLimited):
            self.go(gh)
        self.assertEqual(gh.posts, ["a.pak"])          # no retry, no next file

    def test_a_server_error_is_retried_in_place(self):
        gh = FakeGh(fail={"b.pak": ["HTTP 502: Bad Gateway"]})
        self.assertEqual(self.go(gh), [])
        self.assertEqual(gh.posts, ["a.pak", "b.pak", "b.pak", "c.pak"])
        self.assertIn(R.UPLOAD_RETRY_DELAYS[0], [c.args[0] for c in self.sleep.call_args_list])

    def test_a_client_error_is_not_retried(self):
        gh = FakeGh(fail={"a.pak": ["HTTP 422: Validation Failed (bad name)"]})
        with self.assertRaises(RuntimeError) as cm:
            self.go(gh)
        self.assertNotIsInstance(cm.exception, R.RateLimited)
        self.assertEqual(gh.posts, ["a.pak"])


class WholeRun(unittest.TestCase):
    def test_a_rate_refusal_on_windows_does_not_go_on_to_linux(self):
        tried = []

        def do_platform(repo, tag, run_id, work, platform_tag, *a, **k):
            tried.append(platform_tag)
            raise R.RateLimited("GitHub refused x: HTTP 403 rate limit")

        with mock.patch.object(R, "do_platform", do_platform), \
                mock.patch.object(R, "carry_signed_manifests") as carry, \
                mock.patch.object(R, "run") as run:
            rc = R.main(["v2.0.1-studio", "123", "--flavour", "studio",
                         "--target", "a" * 40, "--stage", "finish",
                         "--work-dir", tempfile.mkdtemp(), "--make-latest",
                         "--carry-from", "v2.0.1-sales"])
        self.assertEqual(tried, ["windows-x64"])
        self.assertNotEqual(rc, 0)
        carry.assert_not_called()
        self.assertFalse(any("--latest" in c.args[0] for c in run.call_args_list))


if __name__ == "__main__":
    unittest.main()
