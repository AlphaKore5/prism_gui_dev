"""Retry, resume and an honest reason when the in-app update cannot run (ISS-045).

A Windows dev 2.0.0 customer pressed Download on 2026-12-05: one file's
connection reset on the dev repo, the updater went straight to the production
mirror, which has no dev release, failed on its 404, deleted every file it had
already verified, and opened the production download page in a browser without
a word. These tests hold each part of the fix.
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import updater                                           # noqa: E402
from test_updater_phase1 import Harness                  # noqa: E402

DEV = "org/prism_dev"
MIRROR = "old/prism"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _entry(path, content):
    data = content.encode()
    return {"path": path, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


class _HTTP404(Exception):
    """What requests raises for a 404: an error carrying the response."""
    def __init__(self):
        super().__init__("404 Client Error: Not Found")
        self.response = types.SimpleNamespace(status_code=404)


class Retry(Harness):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(updater, "UPDATE_REPO", DEV),
                  mock.patch.object(updater, "UPDATE_FALLBACK_REPOS", (MIRROR,)),
                  mock.patch.object(updater, "UPDATE_HOST",
                                    f"https://github.com/{DEV}/releases/latest/download"),
                  mock.patch.object(updater, "RETRY_DELAYS", (0, 0))):
            p.start()
            self.addCleanup(p.stop)
        # Its own parent: staging happens BESIDE the install, and a shared
        # /tmp/.prism-update-staging would hand one test's files to the next.
        self.install_dir = os.path.join(tempfile.mkdtemp(prefix="prism-retry-"), "install")
        os.makedirs(self.install_dir)
        self.files = [_entry(f"f{i}", f"content of file {i}") for i in range(5)]
        self.token = self._sign({"version": "2.0.0", "files": self.files})

    def serve(self, table):
        """fetch() answering from {url: bytes | Exception | [answers in turn]}."""
        self.calls = []

        def fetch(url, *, timeout):
            self.calls.append(url)
            got = table.get(url, _HTTP404())
            if isinstance(got, list):
                got = got.pop(0) if len(got) > 1 else got[0]
            if isinstance(got, Exception):
                raise got
            return got
        return fetch

    def url(self, path, repo=DEV):
        return updater._file_url("2.0.0", path, 1, repo)

    def everything(self, repo=DEV):
        table = {updater._manifest_url(DEV): self.token.encode()}
        for e, i in zip(self.files, range(5)):
            table[self.url(e["path"], repo)] = f"content of file {i}".encode()
        return table

    def test_a_host_that_fails_once_then_answers_still_stages(self):
        table = self.everything()
        table[self.url("f2")] = [ConnectionResetError("connection reset"),
                                 b"content of file 2"]
        table[updater._manifest_url(DEV)] = [ConnectionResetError("reset"),
                                            self.token.encode()]
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        self.assertIsNotNone(check, "the manifest fetch must be retried too")
        staged = updater.stage_update(check, self.install_dir, fetch=fetch)
        with open(os.path.join(staged.stage_dir, "f2")) as f:
            self.assertEqual(f.read(), "content of file 2")
        self.assertNotIn(self.url("f2", MIRROR), self.calls,
                         "a retry of the dev repo must come before the mirror")

    def test_a_host_that_always_fails_names_its_own_error_not_the_mirrors_404(self):
        table = self.everything()
        table[self.url("f2")] = ConnectionResetError("connection reset by peer")
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        with self.assertRaises(updater.UpdateError) as caught:
            updater.stage_update(check, self.install_dir, fetch=fetch)
        text = str(caught.exception)
        self.assertIn(f"{DEV}: connection reset by peer", text)
        self.assertIn(f"{MIRROR}: HTTP 404", text)
        self.assertLess(text.index(DEV), text.index(MIRROR))
        self.assertEqual(self.calls.count(self.url("f2")), 3)       # three tries
        self.assertEqual(self.calls.count(self.url("f2", MIRROR)), 1)  # 404 is final
        self.assertEqual(updater.reason_code(caught.exception), "download_failed")
        outbox = updater._load()["outbox"]
        self.assertEqual(outbox[-1]["result"], "failed")
        self.assertEqual(outbox[-1]["reason"], "download_failed")

    def test_damaged_bytes_from_the_primary_keep_their_reason_code(self):
        table = self.everything()
        table[self.url("f2")] = b"CONTENT OF FILE 2"            # right size, wrong hash
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        with self.assertRaises(updater.UpdateError) as caught:
            updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertEqual(updater.reason_code(caught.exception), "hash_mismatch")

    def test_a_retry_after_a_failure_at_file_n_fetches_only_from_n(self):
        table = self.everything()
        good = table[self.url("f3")]
        table[self.url("f3")] = ConnectionResetError("reset")
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        with self.assertRaises(updater.UpdateError):
            updater.stage_update(check, self.install_dir, fetch=fetch)
        stage_dir = os.path.join(updater.stage_root(self.install_dir), "2.0.0")
        self.assertFalse(os.path.exists(stage_dir + ".VERSION"),
                         "a failed stage must never look ready")

        table[self.url("f3")] = good
        fetch = self.serve(table)
        staged = updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertEqual(self.calls, [self.url("f3"), self.url("f4")])
        self.assertEqual(staged.stage_dir, stage_dir)

    def test_a_kept_file_that_was_changed_is_fetched_again(self):
        table = self.everything()
        table[self.url("f3")] = ConnectionResetError("reset")
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        with self.assertRaises(updater.UpdateError):
            updater.stage_update(check, self.install_dir, fetch=fetch)
        stage_dir = os.path.join(updater.stage_root(self.install_dir), "2.0.0")
        with open(os.path.join(stage_dir, "f1"), "w") as f:
            f.write("content of file X")                    # same size, other bytes
        fetch = self.serve(self.everything())
        updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertIn(self.url("f1"), self.calls)
        with open(os.path.join(stage_dir, "f1")) as f:
            self.assertEqual(f.read(), "content of file 1")


    def test_older_failed_stages_are_removed_and_other_flavours_kept(self):
        root = updater.stage_root(self.install_dir)
        for name in ("1.9.0", "1.9.0-studio", "notes"):
            os.makedirs(os.path.join(root, name))
        open(os.path.join(root, "1.9.0.VERSION"), "w").close()
        fetch = self.serve(self.everything())
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertEqual(sorted(os.listdir(root)),
                         ["1.9.0-studio", "2.0.0", "2.0.0.VERSION", "notes"])


class NoUpdateReasons(Harness):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(updater, "UPDATE_REPO", DEV),
                  mock.patch.object(updater, "UPDATE_FALLBACK_REPOS", ()),
                  mock.patch.object(updater, "UPDATE_HOST",
                                    f"https://github.com/{DEV}/releases/latest/download"),
                  mock.patch.object(updater, "RETRY_DELAYS", (0, 0))):
            p.start()
            self.addCleanup(p.stop)

    def check(self, version="2.0.0", running="1.0.0", revoked=(), **kw):
        token = self._sign({"version": version, "files": [], "revoked": list(revoked)})
        return updater.check_for_update(
            running=running, fetch=lambda url, *, timeout: token.encode(), **kw)

    def test_each_reason_is_recorded(self):
        def down(url, *, timeout):
            raise ConnectionResetError("connection reset")
        self.assertIsNone(updater.check_for_update(running="1.0.0", fetch=down))
        self.assertEqual(updater.no_update_reason(),
                         ("unreachable", f"{DEV}: connection reset"))

        self.assertIsNone(self.check(running="2.0.0"))
        self.assertEqual(updater.no_update_reason(), ("up_to_date", "2.0.0"))

        updater._save({**updater._load(), "failed_version": "2.0.0"})
        self.assertIsNone(self.check())
        self.assertEqual(updater.no_update_reason(), ("already_failed", "2.0.0"))
        updater._save({**updater._load(), "failed_version": ""})

        self.assertIsNone(self.check(revoked=["2.0.0"]))
        self.assertEqual(updater.no_update_reason(), ("revoked", "2.0.0"))

        updater.note_installed("3.0.0")
        self.assertIsNone(self.check())
        self.assertEqual(updater.no_update_reason(), ("not_newer_than_seen", "2.0.0"))

    def test_a_found_update_clears_the_last_reason(self):
        self.check(running="2.0.0")
        self.assertIsNotNone(self.check())
        self.assertEqual(updater.no_update_reason(), ("", ""))

    def test_every_reason_has_its_own_sentence(self):
        from main_window import update_reason_text
        texts = {code: update_reason_text(code, "2.0.0")
                 for code in updater.NONE_REASONS}
        self.assertEqual(len(set(texts.values())), len(updater.NONE_REASONS))
        fallback = update_reason_text("", "")
        self.assertNotIn(fallback, texts.values())
        self.assertIn("org/x: HTTP 404",
                      update_reason_text("unreachable", "org/x: HTTP 404"))


class DownloadButton(Harness):
    """The none/failed paths of MainWindow._open_download, with a stand-in
    window and a worker that answers at once: no browser, the reason shown,
    an outcome queued."""

    def run_download(self, emit):
        import main_window

        class FakeWorker:
            def __init__(self):
                for name in ("progress", "staged", "none", "failed"):
                    setattr(self, name, types.SimpleNamespace(
                        connect=lambda slot, n=name: setattr(self, "_" + n, slot)))

            def start(self):
                emit(self)

        shown = []
        window = types.SimpleNamespace(
            _workers=[], _ready_update=None,
            _show_update_problem=shown.append,
            _open_download_fallback=mock.Mock())
        with mock.patch.object(main_window.paths, "is_frozen", return_value=True), \
                mock.patch.object(main_window, "LoadingDialog"), \
                mock.patch.object(main_window, "UpdateWorker", FakeWorker), \
                mock.patch.object(main_window.QDesktopServices, "openUrl") as opened, \
                mock.patch.object(updater, "report_async"):
            main_window.MainWindow._open_download(window)
        self.assertFalse(opened.called, "no browser may open without a click")
        window._open_download_fallback.assert_not_called()
        return shown

    def test_none_shows_the_reason_and_queues_an_outcome(self):
        shown = self.run_download(lambda w: w._none("unreachable", f"{DEV}: HTTP 404"))
        self.assertEqual(len(shown), 1)
        self.assertIn(f"{DEV}: HTTP 404", shown[0])
        last = updater._load()["outbox"][-1]
        self.assertEqual((last["result"], last["reason"]), ("failed", "unreachable"))

    def test_none_with_a_version_reports_that_version(self):
        self.run_download(lambda w: w._none("already_failed", "2.0.0"))
        last = updater._load()["outbox"][-1]
        self.assertEqual((last["to_version"], last["reason"]), ("2.0.0", "already_failed"))

    def test_failure_shows_the_message(self):
        shown = self.run_download(lambda w: w._failed("f2: could not be downloaded (x)"))
        self.assertIn("f2: could not be downloaded (x)", shown[0])


class DevBuildHasNoMirror(unittest.TestCase):
    def test_patched_dev_updater_lists_only_the_dev_repo(self):
        sys.path.insert(0, os.path.join(ROOT, "packaging"))
        import build
        with open(os.path.join(ROOT, "channel.py"), encoding="utf-8") as f:
            channel_src = f.read()
        with open(os.path.join(ROOT, "updater.py"), encoding="utf-8") as f:
            updater_src = f.read()
        _, patched = build.patch_channel(channel_src, updater_src, "someone/prism_dev")
        scope: dict = {}
        line = [l for l in patched.splitlines() if l.startswith("UPDATE_FALLBACK_REPOS")]
        self.assertEqual(line, ["UPDATE_FALLBACK_REPOS: tuple[str, ...] = ()"])
        exec("from __future__ import annotations\n" + line[0], scope)
        self.assertEqual(scope["UPDATE_FALLBACK_REPOS"], ())
        with mock.patch.object(updater, "UPDATE_REPO", "someone/prism_dev"), \
                mock.patch.object(updater, "UPDATE_FALLBACK_REPOS",
                                  scope["UPDATE_FALLBACK_REPOS"]):
            self.assertEqual(updater._repos(), ["someone/prism_dev"])
        self.assertIn('("HitarthTrivedi/prism_gui",)', updater_src)    # input untouched
        with self.assertRaises(SystemExit):
            build.patch_channel(channel_src,
                                updater_src.replace("UPDATE_FALLBACK_REPOS", "X"),
                                "someone/prism_dev")


if __name__ == "__main__":
    unittest.main()
