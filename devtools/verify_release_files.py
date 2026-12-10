#!/usr/bin/env python3
"""Check a published release against its SIGNED manifest. Read-only.

    python3 devtools/verify_release_files.py 2.0.1 sales studio engineering \
        --repo AlphaKore5/prism_gui_dev

For each flavour (or `complete`) and platform: download the signed manifest from
the release, verify its signature (the development keys for a `*_dev` repository,
the production keys otherwise) and its channel, then check that every file the
manifest names is on the matching assets release with the signed size and fully
uploaded. A release or part that does not exist yet counts as missing.

Not expected on a release, because GitHub cannot store them and the updater makes
them locally: zero-byte files and symlink entries (update_manifest.is_hosted).

Exit code 0 only when nothing is missing. This is the check that stops a file the
signed manifest names but the CI build output lacked from shipping silently: the
upload step decides from the files it was given, this decides from the manifest.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flavour as FL  # noqa: E402
import update_manifest as UM  # noqa: E402
from licensing import keys as K  # noqa: E402

DEV_REPO = "AlphaKore5/prism_gui_dev"
DEFAULT_PLATFORMS = ("windows-x64", "linux-x64")


def _gh(*args: str) -> tuple[int, str]:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    return r.returncode, r.stdout


def keys_for_repo(repo: str) -> dict[str, str]:
    """Development keys for the dev repository, production keys otherwise."""
    return dict(K.UPDATE_DEVELOPMENT if repo == DEV_REPO or repo.endswith("_dev")
                else K.UPDATE_PRODUCTION)


def release_tags(version: str, flavour: str) -> tuple[str, str]:
    """(release tag holding the manifest, base tag of the assets releases)."""
    base = f"v{version}"
    if flavour == "complete":
        return base, base
    return f"{base}-{FL.identity(flavour)['channel']}", base


def _assets(repo: str, tag: str) -> dict[str, tuple[int, str]] | None:
    """{name: (size, state)} of a release, fully paginated, or None when the
    release does not exist. (`gh release view --json assets` is not used: it
    returns an incomplete list for releases with hundreds of assets.)"""
    rc, out = _gh("api", f"repos/{repo}/releases/tags/{tag}", "-q", ".id")
    if rc:
        return None
    rc, out = _gh("api", "--paginate", f"repos/{repo}/releases/{out.strip()}/assets?per_page=100",
                  "-q", '.[]|[.name,(.size|tostring),.state]|@tsv')
    if rc:
        raise RuntimeError(f"could not list the assets of {tag} in {repo}")
    have = {}
    for line in out.splitlines():
        if line:
            name, size, state = line.split("\t")
            have[name] = (int(size), state)
    return have


def verify_channel(repo: str, manifest_tag: str, base_tag: str, channel: str,
                   public_keys: dict[str, str], required: bool = True) -> list[str]:
    """One platform channel. `required`: the manifest must name its channel
    (every flavour does; the complete Prism's manifests do not). Returns the problems found (empty list = good)."""
    rc, token = _gh("release", "download", manifest_tag, "-R", repo,
                    "-p", f"manifest.{channel}.signed", "-O", "-")
    if rc or not token.strip():
        return [f"{channel}: signed manifest manifest.{channel}.signed not found on {manifest_tag}"]
    try:
        payload = UM.verify(token.strip(), public_keys=public_keys)
        UM.check_update_channel(payload, channel, required=required)
    except UM.ManifestError as e:
        return [f"{channel}: signed manifest refused: {e}"]
    problems: list[str] = []
    cache: dict[int, dict | None] = {}
    for f in payload["files"]:
        if not UM.is_hosted(f):
            continue
        part = UM.part_of(f)
        tag = f"{base_tag}-assets-{channel}{UM.parts_suffix(part)}"
        if part not in cache:
            cache[part] = _assets(repo, tag)
        have, name = cache[part], UM.flat_name(channel, f["path"])
        if have is None:
            problems.append(f"{channel}: MISSING {f['path']} (release {tag} does not exist)")
        elif name not in have:
            problems.append(f"{channel}: MISSING {f['path']} (not on {tag} as {name})")
        elif have[name][1] != "uploaded":
            problems.append(f"{channel}: INCOMPLETE {f['path']} on {tag} (state {have[name][1]})")
        elif have[name][0] != f["size"]:
            problems.append(f"{channel}: WRONG SIZE {f['path']} on {tag}: "
                            f"{have[name][0]} bytes, signed {f['size']}")
    print(f"{channel}: version {payload['version']}, signature OK, channel OK, "
          f"{len(payload['files'])} files, {len(cache)} part(s), {len(problems)} problem(s)")
    return problems


def verify_release(repo: str, version: str, flavours: list[str],
                   platforms: list[str]) -> list[str]:
    problems: list[str] = []
    keys = keys_for_repo(repo)
    for fl in flavours:
        tag, base = release_tags(version, fl)
        for plat in platforms:
            problems += verify_channel(repo, tag, base, FL.update_channel(plat, fl), keys,
                                       required=fl != "complete")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("version", help="e.g. 2.0.1")
    p.add_argument("flavours", nargs="+", help="studio, sales, engineering or complete")
    p.add_argument("--repo", default=DEV_REPO, help=f"default {DEV_REPO}")
    p.add_argument("--platform", action="append", dest="platforms",
                   help=f"repeatable; default {' '.join(DEFAULT_PLATFORMS)}")
    a = p.parse_args(argv)
    problems = verify_release(a.repo, a.version.lstrip("v"), a.flavours,
                              a.platforms or list(DEFAULT_PLATFORMS))
    for line in problems:
        print(line, file=sys.stderr)
    print("RESULT:", "PASS" if not problems else f"FAIL ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
