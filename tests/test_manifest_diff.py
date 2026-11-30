"""devtools/manifest_diff.py: what a content-addressed publish would upload."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools"))
from manifest_diff import to_upload  # noqa: E402


def f(path, sha, size=10, **kw):
    return {"path": path, "sha256": sha, "size": size, "mode": 420, **kw}


class ToUpload(unittest.TestCase):
    def test_only_changed_and_new_contents_are_uploaded(self):
        old = {"files": [f("a", "1"), f("b", "2")]}
        new = {"files": [f("a", "1"), f("b", "3", 7), f("c", "4", 5)]}
        r = to_upload(old, new)
        self.assertEqual({"3": 7, "4": 5}, r["hashes"])
        self.assertEqual(12, r["bytes"])
        self.assertEqual(["b", "c"], r["changed_paths"])
        self.assertEqual(1, r["unchanged_paths"])

    def test_same_content_at_a_new_path_or_twice_is_not_uploaded_again(self):
        old = {"files": [f("a", "1")]}
        new = {"files": [f("a", "1"), f("moved", "1"), f("x", "9"), f("y", "9")]}
        r = to_upload(old, new)
        self.assertEqual({"9": 10}, r["hashes"])          # "moved" is held; x and y count once
        self.assertEqual(["x", "y"], r["paths"])

    def test_the_store_covers_older_releases(self):
        r = to_upload({"files": []}, {"files": [f("a", "7")]}, store={"7"})
        self.assertEqual({}, r["hashes"])

    def test_first_publish_uploads_every_unique_file(self):
        r = to_upload(None, {"files": [f("a", "1"), f("b", "1"), f("c", "2")]})
        self.assertEqual({"1", "2"}, set(r["hashes"]))

    def test_symlinks_and_empty_files_are_never_uploaded(self):
        new = {"files": [{"path": "l", "symlink": "a"}, f("e", "0", 0), f("a", "1")]}
        self.assertEqual({"1"}, set(to_upload(None, new)["hashes"]))

    def test_a_deleted_file_costs_nothing(self):
        r = to_upload({"files": [f("a", "1"), f("gone", "2")]}, {"files": [f("a", "1")]})
        self.assertEqual({}, r["hashes"])


if __name__ == "__main__":
    unittest.main()
