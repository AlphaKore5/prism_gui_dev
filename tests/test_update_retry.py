"""Retry, resume and an honest reason when the in-app update cannot run (ISS-050).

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

    def test_pre_releases_and_the_profile_folder_are_cleaned_too(self):
        root = updater.stage_root(self.install_dir)
        home = updater.updates_root()
        self.assertNotEqual(root, home)
        for where, name in ((root, "2.0.0rc1"), (home, "1.9.0"), (home, "1.9.0-sales")):
            os.makedirs(os.path.join(where, name))
        fetch = self.serve(self.everything())
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertNotIn("2.0.0rc1", os.listdir(root))
        self.assertEqual(os.listdir(home), ["1.9.0-sales"])

    def test_the_update_waiting_for_a_restart_is_not_cleaned(self):
        waiting = os.path.join(updater.updates_root(), "1.9.0")
        os.makedirs(waiting)
        updater._save({**updater._load(), "ready": {"version": "1.9.0", "stage_dir": waiting}})
        fetch = self.serve(self.everything())
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        updater.stage_update(check, self.install_dir, fetch=fetch)
        self.assertTrue(os.path.isdir(waiting))

    # ── a kept stage holds only what the manifest lists (Harsh's review, finding 1)
    def _fail_at_f3(self):
        table = self.everything()
        table[self.url("f3")] = ConnectionResetError("reset")
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        with self.assertRaises(updater.UpdateError):
            updater.stage_update(check, self.install_dir, fetch=fetch)
        return check, os.path.join(updater.stage_root(self.install_dir), "2.0.0")

    def test_a_republished_version_that_dropped_a_file_does_not_stage_the_old_file(self):
        self._fail_at_f3()
        files = [f for f in self.files if f["path"] != "f1"]
        token = self._sign({"version": "2.0.0", "files": files})
        table = self.everything()
        table[updater._manifest_url(DEV)] = token.encode()
        fetch = self.serve(table)
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        staged = updater.stage_update(check, self.install_dir, fetch=fetch)
        updater._verify_tree(staged.stage_dir, check.manifest["files"])
        self.assertFalse(os.path.exists(os.path.join(staged.stage_dir, "f1")))

    def test_a_file_dropped_into_a_kept_stage_is_not_installed(self):
        check, stage_dir = self._fail_at_f3()
        os.makedirs(os.path.join(stage_dir, "sub"))
        for rel in ("planted.dll", os.path.join("sub", "x.dll")):
            with open(os.path.join(stage_dir, rel), "w") as f:
                f.write("not from the manifest")
        staged = updater.stage_update(check, self.install_dir,
                                      fetch=self.serve(self.everything()))
        self.assertFalse(os.path.exists(os.path.join(staged.stage_dir, "planted.dll")))
        self.assertFalse(os.path.exists(os.path.join(staged.stage_dir, "sub")))

    def test_verify_tree_refuses_a_file_the_manifest_does_not_list(self):
        fetch = self.serve(self.everything())
        check = updater.check_for_update(running="1.0.0", fetch=fetch)
        staged = updater.stage_update(check, self.install_dir, fetch=fetch)
        with open(os.path.join(staged.stage_dir, "planted.dll"), "w") as f:
            f.write("added after staging")
        with self.assertRaises(updater.UpdateError):
            updater._verify_tree(staged.stage_dir, check.manifest["files"])

    def test_restart_now_asks_each_host_once(self):
        def down(url, *, timeout):
            self.calls.append(url)
            raise ConnectionResetError("reset")
        self.calls = []
        self.assertIsNone(updater.check_for_update(running="1.0.0", fetch=down,
                                                   retries=False))
        self.assertEqual(len(self.calls), 2)          # dev repo, mirror: once each
        with mock.patch.object(updater, "check_for_update") as checked, \
                mock.patch.object(updater, "ready_update", return_value=None):
            with self.assertRaises(updater.UpdateError):
                updater.apply_ready()
        checked.assert_called_once_with(retries=False)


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

    def test_the_reason_belongs_to_the_thread_that_checked(self):
        import threading
        self.check(running="2.0.0")
        other = threading.Thread(target=lambda: self.check(revoked=["2.0.0"]))
        other.start()
        other.join()
        self.assertEqual(updater.no_update_reason(), ("up_to_date", "2.0.0"))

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
        self.assertNotIn("org/x", update_reason_text("unreachable", "org/x: HTTP 404"),
                         "host errors belong in the details, not the sentence")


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
            _show_update_problem=lambda *a: shown.append(a),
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
        text, detail = shown[0]
        self.assertNotIn(DEV, text)
        self.assertEqual(detail, f"{DEV}: HTTP 404")
        last = updater._load()["outbox"][-1]
        self.assertEqual((last["result"], last["reason"]), ("failed", "unreachable"))

    def test_harmless_answers_are_not_reported_as_failed_updates(self):
        for code in ("up_to_date", "not_newer_than_seen", "not_in_rollout", "revoked"):
            with self.subTest(code=code):
                shown = self.run_download(lambda w, c=code: w._none(c, "2.0.0"))
                self.assertEqual(len(shown), 1)
                self.assertFalse(updater._load().get("outbox"))

    def test_none_with_a_version_reports_that_version(self):
        self.run_download(lambda w: w._none("already_failed", "2.0.0"))
        last = updater._load()["outbox"][-1]
        self.assertEqual((last["to_version"], last["reason"]), ("2.0.0", "already_failed"))

    def test_failure_shows_a_plain_sentence_with_the_error_in_details(self):
        error = f"_internal/x.dll: could not be downloaded ({DEV}: reset)."
        shown = self.run_download(lambda w: w._failed(error))
        text, detail = shown[0]
        self.assertNotIn("_internal", text)
        self.assertIn("carries on", text)
        self.assertEqual(detail, error)

    def test_a_full_disk_says_so_in_the_sentence(self):
        error = "not enough disk space to prepare the update: it needs about 900 MB"
        shown = self.run_download(lambda w: w._failed(error))
        self.assertEqual(shown[0][0], error)


class RestartNowAndSettings(Harness):
    def test_restart_now_failing_its_recheck_explains_and_opens_no_browser(self):
        import main_window
        shown = []
        window = types.SimpleNamespace(
            _active_run=None, _ready_update=object(),
            refresh_licence_ui=mock.Mock(),
            _show_update_problem=lambda *a: shown.append(a),
            _open_download_fallback=mock.Mock())
        with mock.patch.object(updater, "apply_ready",
                               side_effect=updater.UpdateError("stage is no longer current")), \
                mock.patch.object(main_window.QDesktopServices, "openUrl") as opened:
            main_window.MainWindow._apply_ready_update(window)
        self.assertFalse(opened.called)
        window._open_download_fallback.assert_not_called()
        self.assertIsNone(window._ready_update)
        self.assertEqual(shown[0][1], "stage is no longer current")

    def test_settings_download_goes_through_the_in_app_update(self):
        """Settings' Download opened the browser directly, never the in-app
        update (Harsh's review, finding 2). Clicked on the real panel."""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QPushButton
        app = QApplication.instance() or QApplication([])
        from widgets import settings_panel as SP
        panel = SP.SettingsPanel({})
        self.addCleanup(panel.deleteLater)
        asked = []
        panel.download_requested.connect(lambda: asked.append(True))
        card = panel._action_card("Update available", "Prism 9.9.9 is available.",
                                  download=True)
        self.addCleanup(card.deleteLater)
        button = [b for b in card.findChildren(QPushButton) if b.text() == "Download"]
        self.assertEqual(len(button), 1)
        with mock.patch.object(SP.QDesktopServices, "openUrl") as opened:
            button[0].click()
        self.assertEqual(asked, [True])
        self.assertFalse(opened.called, "Settings must not open the browser itself")
        with open(os.path.join(ROOT, "main_window.py"), encoding="utf-8") as f:
            self.assertIn("settings_panel.download_requested.connect(self._open_download)",
                          f.read())
        del app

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
