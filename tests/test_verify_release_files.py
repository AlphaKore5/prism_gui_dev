"""devtools/verify_release_files.py: a release is checked against its SIGNED
manifest, file by file, with `gh` mocked."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))
sys.path.insert(0, ROOT)

import update_manifest as UM                                # noqa: E402
import verify_release_files as V                            # noqa: E402

CHAN = "windows-x64-sales"
BASE = "v2.0.1"
EMF = "_internal/pptx/templates/xlsx-icon.emf"


def _key():
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = Ed25519PrivateKey.generate()
    return (k.private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption()).hex(),
            k.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw).hex())


class Fake:
    """A fake `gh`: one signed manifest, and the assets of each release."""

    def __init__(self, files, releases, token):
        self.files, self.releases, self.token = files, releases, token

    def __call__(self, *args):
        if args[:2] == ("release", "download"):
            return (0, self.token) if self.token else (1, "")
        if args[0] == "api" and "--paginate" not in args:      # release id lookup
            tag = args[1].split("/releases/tags/")[1]
            return (0, tag + "\n") if tag in self.releases else (1, "")
        tag = args[2].split("/releases/")[1].split("/assets")[0]
        return 0, "".join(f"{n}\t{sz}\t{st}\n" for n, (sz, st) in self.releases[tag].items())


class VerifyChannel(unittest.TestCase):
    def setUp(self):
        sec, pub = _key()
        self.sec = sec
        self.keys = {"udevT": pub}
        self.files = [
            {"path": "Prism.exe", "size": 10, "sha256": "0" * 64, "mode": 0},
            {"path": EMF, "size": 130380, "sha256": "1" * 64, "mode": 0},
            {"path": "_internal/empty.txt", "size": 0, "sha256": "2" * 64, "mode": 0},
            {"path": "_internal/link", "symlink": "Prism.exe"},
        ]
        self.good = {
            UM.flat_name(CHAN, "Prism.exe"): (10, "uploaded"),
            UM.flat_name(CHAN, EMF): (130380, "uploaded"),
        }

    def token(self, files=None, channel=CHAN, kid="udevT"):
        return UM.sign({"version": "2.0.1", "update_channel": channel,
                        "files": files or self.files}, self.sec, kid=kid)

    def run_check(self, releases, token=None, files=None):
        fake = Fake(files or self.files, releases,
                    token if token is not None else self.token(files))
        with mock.patch.object(V, "_gh", side_effect=fake):
            return V.verify_channel("org/dev", "v2.0.1-sales", BASE, CHAN, self.keys)

    def test_a_complete_release_passes_and_empty_and_symlink_entries_are_skipped(self):
        self.assertEqual(self.run_check({f"{BASE}-assets-{CHAN}": self.good}), [])

    def test_a_file_the_manifest_names_but_the_release_lacks_is_reported(self):
        have = dict(self.good)
        del have[UM.flat_name(CHAN, EMF)]
        problems = self.run_check({f"{BASE}-assets-{CHAN}": have})
        self.assertEqual(len(problems), 1)
        self.assertIn("MISSING", problems[0])
        self.assertIn("xlsx-icon.emf", problems[0])

    def test_a_wrong_size_is_reported(self):
        have = dict(self.good)
        have[UM.flat_name(CHAN, "Prism.exe")] = (9, "uploaded")
        problems = self.run_check({f"{BASE}-assets-{CHAN}": have})
        self.assertEqual(len(problems), 1)
        self.assertIn("WRONG SIZE", problems[0])

    def test_an_upload_that_never_finished_is_reported(self):
        have = dict(self.good)
        have[UM.flat_name(CHAN, "Prism.exe")] = (10, "starter")
        problems = self.run_check({f"{BASE}-assets-{CHAN}": have})
        self.assertTrue(problems and "INCOMPLETE" in problems[0])

    def test_a_release_not_created_yet_counts_every_file_as_missing(self):
        problems = self.run_check({})
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("MISSING" in p and "does not exist" in p for p in problems))

    def test_each_part_is_read_from_its_own_release(self):
        files = [dict(self.files[0]), dict(self.files[1], part=2)]
        ok = {f"{BASE}-assets-{CHAN}": {UM.flat_name(CHAN, "Prism.exe"): (10, "uploaded")},
              f"{BASE}-assets-{CHAN}-2": {UM.flat_name(CHAN, EMF): (130380, "uploaded")}}
        self.assertEqual(self.run_check(ok, files=files), [])
        ok.pop(f"{BASE}-assets-{CHAN}-2")
        self.assertEqual(len(self.run_check(ok, files=files)), 1)

    def test_a_bad_signature_fails(self):
        _, other_pub = _key()
        self.keys = {"udevT": other_pub}
        problems = self.run_check({f"{BASE}-assets-{CHAN}": self.good})
        self.assertEqual(len(problems), 1)
        self.assertIn("refused", problems[0])

    def test_a_manifest_for_another_channel_fails(self):
        problems = self.run_check({f"{BASE}-assets-{CHAN}": self.good},
                                  token=self.token(channel="windows-x64-studio"))
        self.assertIn("refused", problems[0])

    def test_a_missing_manifest_fails(self):
        problems = self.run_check({}, token="")
        self.assertIn("not found", problems[0])


class Command(unittest.TestCase):
    def test_exit_code_and_listing(self):
        with mock.patch.object(V, "verify_release", return_value=["x: MISSING a"]) as v, \
             mock.patch("sys.stderr"), mock.patch("builtins.print"):
            self.assertEqual(V.main(["v2.0.1", "sales", "--repo", "org/prod"]), 1)
        self.assertEqual(v.call_args.args, ("org/prod", "2.0.1", ["sales"], ["windows-x64", "linux-x64"]))
        with mock.patch.object(V, "verify_release", return_value=[]), mock.patch("builtins.print"):
            self.assertEqual(V.main(["2.0.1", "sales"]), 0)

    def test_dev_repo_uses_dev_keys_and_prod_repo_prod_keys(self):
        import licensing.keys as K
        self.assertEqual(V.keys_for_repo("AlphaKore5/prism_gui_dev"), dict(K.UPDATE_DEVELOPMENT))
        self.assertEqual(V.keys_for_repo("AlphaKore5/prism_gui"), dict(K.UPDATE_PRODUCTION))

    def test_tags(self):
        self.assertEqual(V.release_tags("2.0.1", "sales"), ("v2.0.1-sales", "v2.0.1"))
        self.assertEqual(V.release_tags("1.8.9", "complete"), ("v1.8.9", "v1.8.9"))


if __name__ == "__main__":
    unittest.main()
