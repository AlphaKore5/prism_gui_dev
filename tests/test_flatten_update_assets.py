"""Tests for packaging/flatten_update_assets.py — the CI-side half of the
flattened-asset naming scheme updater.py's _file_url() fetches by.

The two must never drift apart independently: this asserts against the exact
`<platform_tag>__<path with / as __>` shape, not just "some file got copied".
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
GUI = os.path.dirname(HERE)
sys.path.insert(0, GUI)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sample_jobs  # noqa: E402

# packaging/ has no __init__.py, and collides with the installed `packaging`
# library under `import packaging.flatten_update_assets` — loaded by file
# path instead, same reasoning as the script's own docstring.
_spec = importlib.util.spec_from_file_location(
    "flatten_update_assets", os.path.join(GUI, "packaging", "flatten_update_assets.py"))
flatten_update_assets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flatten_update_assets)


class FlatteningABuildDirectory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Prism")
        os.makedirs(os.path.join(self.root, "_internal"))
        with open(os.path.join(self.root, "Prism"), "w") as f:
            f.write("binary")
        with open(os.path.join(self.root, "_internal", "base_library.zip"), "w") as f:
            f.write("zip-contents")
        self.out = os.path.join(self.tmp.name, "out")

    def test_names_match_platform_tag_double_underscore_scheme(self):
        count = flatten_update_assets.flatten(self.root, self.out, "linux-x64")
        self.assertEqual(count, 2)
        self.assertEqual(
            set(os.listdir(self.out)),
            {"linux-x64__Prism", "linux-x64___internal__base_library.zip"})

    def test_different_platforms_never_collide_on_the_same_relative_path(self):
        # The whole reason for the platform prefix: two platforms sharing a
        # relative path (different bytes each time) must never produce the
        # same output filename in the same directory.
        flatten_update_assets.flatten(self.root, self.out, "linux-x64")
        flatten_update_assets.flatten(self.root, self.out, "windows-x64")
        names = os.listdir(self.out)
        self.assertIn("linux-x64__Prism", names)
        self.assertIn("windows-x64__Prism", names)
        self.assertEqual(len(names), 4)  # 2 files x 2 platforms, none clobbered

    def test_symlinks_are_skipped_not_copied(self):
        # Windows needs Administrator or Developer Mode for this.
        # Without either it is an environment fact, not a bug.
        why = sample_jobs.symlinks_unavailable()
        if why:
            self.skipTest(why)
        os.symlink("Prism", os.path.join(self.root, "prism-link"))
        count = flatten_update_assets.flatten(self.root, self.out, "linux-x64")
        self.assertEqual(count, 2)  # the symlink itself doesn't count
        self.assertNotIn("linux-x64__prism-link", os.listdir(self.out))

    def test_zero_byte_files_are_skipped(self):
        """GitHub Releases refuses a zero-byte asset outright (confirmed
        against the real API publishing 1.3.1 — a `py.typed` marker file
        broke the upload). updater.stage_update() creates these directly
        instead of fetching them, so there's nothing to upload."""
        open(os.path.join(self.root, "py.typed"), "wb").close()
        count = flatten_update_assets.flatten(self.root, self.out, "linux-x64")
        self.assertEqual(count, 2)  # the empty file doesn't count
        self.assertNotIn("linux-x64__py.typed", os.listdir(self.out))


class TheManifestIsTheJudge(unittest.TestCase):
    """Every hosted file the manifest names must come out flattened, or the
    build stops (a missing file would 404 for every client that needs it)."""
    def setUp(self):
        import json
        import update_manifest
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "Prism")
        tpl = os.path.join(self.root, "_internal", "pptx", "templates")
        os.makedirs(tpl)
        for n in ("docx-icon.emf", "pptx-icon.emf", "xlsx-icon.emf"):
            with open(os.path.join(tpl, n), "wb") as f:
                f.write(n.encode() * 50)
        open(os.path.join(tpl, "empty.xml"), "w").close()
        self.out = os.path.join(self.tmp.name, "out")
        self.manifest = os.path.join(self.tmp.name, "m.json")
        with open(self.manifest, "w") as f:
            json.dump(update_manifest.build(self.root, "2.0.1"), f)

    def test_the_real_flatten_copies_every_sibling_emf_and_the_check_passes(self):
        flatten_update_assets.flatten(self.root, self.out, "windows-x64-sales")
        self.assertIn("windows-x64-sales___internal__pptx__templates__xlsx-icon.emf",
                      os.listdir(self.out))
        self.assertEqual(flatten_update_assets.check_against_manifest(
            self.out, self.manifest, "windows-x64-sales"), [])

    def test_a_file_the_output_lacks_is_reported_but_an_empty_one_is_not(self):
        flatten_update_assets.flatten(self.root, self.out, "windows-x64-sales")
        os.remove(os.path.join(self.out, "windows-x64-sales___internal__pptx__templates__xlsx-icon.emf"))
        bad = flatten_update_assets.check_against_manifest(self.out, self.manifest, "windows-x64-sales")
        self.assertEqual(bad, ["missing: _internal/pptx/templates/xlsx-icon.emf"])

    def test_main_exits_non_zero_when_the_output_lacks_a_manifest_file(self):
        with mock.patch.object(flatten_update_assets, "flatten", return_value=0), \
             mock.patch("sys.stderr"), mock.patch("builtins.print"):
            rc = flatten_update_assets.main([self.root, self.out, "windows-x64-sales",
                                             "--manifest", self.manifest])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
