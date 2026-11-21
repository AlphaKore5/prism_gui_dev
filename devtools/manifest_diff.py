"""devtools/manifest_diff.py - which files must be uploaded for a release.

Pure computation for the content-addressed publish design
(artifacts/publish-content-addressed-2026-11-22.md). Given the manifest that
is already published and the one about to be, plus the set of hashes the store
already holds, say what is missing. It uploads nothing and calls no network.

    python devtools/manifest_diff.py OLD.json NEW.json [--store hashes.txt]

Hosted entries only (see update_manifest.is_hosted): symlinks and empty files
are recreated from the manifest and never uploaded.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from update_manifest import is_hosted  # noqa: E402


def to_upload(old: dict | None, new: dict, store: set[str] | None = None) -> dict:
    """Files of `new` whose content the store does not hold.

    The store is every hash in `old` plus `store` (hashes known to be uploaded
    from earlier releases). Identical contents under several paths count once.
    Returns {"hashes": {sha256: size}, "paths": [...], "bytes": int,
             "changed_paths": [...], "unchanged_paths": int}."""
    have = set(store or ())
    old_by_path = {}
    for e in (old or {}).get("files", []):
        if is_hosted(e):
            have.add(e["sha256"])
            old_by_path[e["path"]] = e["sha256"]
    need: dict[str, int] = {}
    changed, same = [], 0
    for e in new.get("files", []):
        if not is_hosted(e):
            continue
        if old_by_path.get(e["path"]) == e["sha256"]:
            same += 1
            continue
        changed.append(e["path"])
        if e["sha256"] not in have:
            need.setdefault(e["sha256"], e["size"])
    paths = [e["path"] for e in new.get("files", []) if is_hosted(e) and e["sha256"] in need]
    return {"hashes": need, "paths": paths, "bytes": sum(need.values()),
            "changed_paths": changed, "unchanged_paths": same}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--store", help="text file, one sha256 per line, already uploaded")
    a = ap.parse_args(argv)
    load = lambda p: json.load(open(p, encoding="utf-8"))
    store = set(open(a.store).read().split()) if a.store else None
    r = to_upload(load(a.old), load(a.new), store)
    print(f"{len(r['hashes'])} files to upload, {r['bytes'] / 1e6:.1f} MB "
          f"({len(r['changed_paths'])} changed paths, {r['unchanged_paths']} unchanged)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
