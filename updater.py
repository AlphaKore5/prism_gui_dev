"""In-app updates.

Phase 0 (shipped 1.3.1, still exactly as it was): know that a newer Prism
exists, and say so. The licence server tells every client, on every lease,
two things it already knew — `latest_version` (advisory) and
`min_supported_version` (enforced server-side). That pair becomes a banner
with a Download button that opens a fixed vendor address. Nothing is fetched
or run.

Phase 1 (this file, added 2026-08-30, see update-research-inapp-download.md):
the real updater — a signed manifest, a staged copy of the new build hash-
verified file by file, a swap on restart via apply_update.py, a rollback if
the new version never confirms it started. Still Qt-free, like licensing/,
so the CLI and tests can use it.

Trust
─────
Phase 0's trust statement still holds for the banner: the two version
strings arrive UNSIGNED beside the signed lease, so they can only ever
*suggest* an update, never cause one. Phase 1 adds a second, separate trust
boundary for the update itself, and it does NOT extend the licence server's
authority to cover it:

  - The manifest is fetched from a FIXED host constant (UPDATE_HOST below),
    never from a URL the licence server or anything else hands us — exactly
    the same rule DEFAULT_SERVER follows in licensing/client.py. The per-file
    assets live in a SEPARATE release, one per (version, platform) — see
    _assets_release_tag — because GitHub caps a release at 1000 assets and
    three platforms' worth of files sharing the manifest's release blew
    past that. Still the same fixed repo (UPDATE_REPO), still never a URL
    handed to us by anything — the tag is derived from the version the
    manifest itself already claims, not a second trust input.
  - The manifest is signed with a key that is NOT the licence server's
    signing key (licensing/keys.py's UPDATE_PRODUCTION/UPDATE_DEVELOPMENT,
    separate from PRODUCTION/DEVELOPMENT) — a licence-server compromise must
    not, by itself, be able to push a malicious "update". See
    update_manifest.py's docstring and update-research-inapp-download.md §4.
  - Nothing downloaded is trusted until its hash matches the manifest, and
    the manifest itself isn't trusted until it verifies AND is newer than
    anything this machine has ever accepted AND hasn't expired. Every one of
    those checks happens before a single byte is written where the running
    install can see it (see stage_update() below) — verify-then-fetch, not
    fetch-then-verify.
"""
from __future__ import annotations

import os
import platform
import sys
import sysconfig
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import app_meta
import channel
import flavour
import licensing
import paths
import update_manifest
from licensing import store
from licensing.status import LicenseState, newer

STATE_FILENAME = "update_state.json"

_DEFAULT: dict[str, Any] = {
    # The version the customer pressed "Not now" on. Compared exactly: a
    # newer release than the one dismissed shows the banner again, which is
    # the point — "not now" means this one, not for ever.
    "dismissed": "",
    "dismissed_at": 0,
    # Phase 1 — the highest manifest version this machine has ever accepted.
    # A manifest for anything at or below this is refused outright, signature
    # or no signature: this is what stops a captured, still-validly-signed
    # manifest for an old, vulnerable version being replayed to force a
    # downgrade (update-research-inapp-download.md §4 requirement #4).
    "highest_seen_version": "",
    # Set by apply_update.check_and_rollback_if_pending() (called from
    # main.py at startup) when the previous launch's update never confirmed
    # it started and had to be rolled back. Surfaced as a banner once, then
    # cleared — see acknowledge_rollback() below.
    "pending_rollback": False,
    "rolled_back_from": "",
    # A version that failed its first launch here and was rolled back. Kept
    # apart from rolled_back_from, which the one-time banner clears, so it
    # can go on stopping that same build being offered again.
    "failed_version": "",
    # Outcomes not yet reported to the licence server (see note_outcome). Kept
    # on disk so an offline launch, or a rollback that relaunches at once,
    # still gets reported by whichever process runs next.
    "outbox": [],
    # A fully staged, verified update waiting for the customer to restart.
    # {version, stage_dir}; the signed manifest it was verified against sits
    # beside it in <stage_dir>.token and is checked again before applying.
    "ready": {},
    # The version that was running when the last update was staged, so the
    # "ok" report after the swap can say what it updated FROM.
    "update_from": "",
}

# Fixed at build time, exactly like licensing/client.py's DEFAULT_SERVER —
# never overridable at runtime in a frozen build, and never a value taken
# from a server response. GitHub's "latest release" direct-download path
# (releases/latest/download/<asset>) always resolves to whatever the CI
# workflow most recently published, the same way app_meta.DOWNLOAD_URL's
# releases/latest page does today.
UPDATE_REPO = "AlphaKore5/prism_gui"
UPDATE_HOST = f"https://github.com/{UPDATE_REPO}/releases/latest/download"

# Repositories to try, in order, when UPDATE_REPO does not answer or serves
# something that fails verification. Same rules as UPDATE_REPO: a literal baked
# into the build, never read from the environment, a config file or a server
# response (tests/test_update_channel.py). The organisation repo is primary and
# the repository every build up to 1.6.10 reads stays here, so a client survives
# either one being unavailable. Releases are published to BOTH
# (devtools/release_all.py), and the old repo must never be deleted, renamed or
# reused: installed copies that predate this list can only ever ask it. Every file is still checked against
# the signed manifest, so a fallback can fail or go stale but cannot install
# anything the update key did not sign. See docs/UPDATE-SYSTEM.md.
UPDATE_FALLBACK_REPOS: tuple[str, ...] = ("HitarthTrivedi/prism_gui",)

# How capable this build's updater is. A manifest may demand a minimum
# (`min_updater`, signed). Raise this only when the updater itself gains an
# ability that a future release will depend on -- see docs/UPDATE-SYSTEM.md.
# 1.6.10 and older have no such number and behave as level 1.
UPDATER_LEVEL = 2

# The per-file assets do NOT live in the same release as the manifest and
# the human-facing archives. GitHub caps a release at 1000 assets — a
# real limit, hit for real shipping v1.4.0 (linux-x64 alone needs 966
# individual files once Playwright's Chromium is in the bundle, and all
# three platforms together need ~2600, nearly 3x the cap, if hosted in
# one release). Each platform's flattened files get their OWN release
# instead, one per (version, platform), tagged deterministically from the
# manifest's own `version` field — never "latest", since three releases
# can't all BE "latest" at once. RELEASING-UPDATES.md's publish step
# creates these alongside the main tagged release.
def _assets_release_tag(version: str, tag: str, part: int = 1) -> str:
    # `part` 1 is the release every build has always used; a build too big
    # for one release (STEP's cadquery stack took 1.6.2 past GitHub's 1000
    # assets) hosts its later files in `-2`, `-3`, … — each file's part is in
    # the signed manifest (update_manifest.assign_parts).
    return f"v{version}-assets-{tag}{update_manifest.parts_suffix(part)}"

# Manifest fetch is a background/launch-time check, same spirit as the
# licence server's default TIMEOUT — fail fast, never make launch wait.
MANIFEST_TIMEOUT = 8
# A manifest is a JSON file list, never a payload — a few hundred files at
# ~150 bytes of JSON each is nowhere near this. Generous on purpose (a big
# release with thousands of files must not trip it) while still bounding a
# compromised/misconfigured host to something Prism can safely buffer at
# every launch's background check.
MANIFEST_MAX_BYTES = 4 * 1024 * 1024
# A file download is not something the customer is passively waiting through
# the way an authorize call is; it has a progress indicator. Generous, but
# still bounded — a hung connection must eventually give up.
FILE_TIMEOUT = 60
# Seconds to wait before the 2nd and 3rd try of the SAME host. Before this, one
# connection reset on one file sent the whole update to the next host and, when
# that was a mirror without the release, failed it with the mirror's 404 (a
# Windows dev 2.0.0 customer, 2026-12-05; ISS-045). A 4xx other than 408/429
# is an answer, not a hiccup, and is not retried.
RETRY_DELAYS: tuple[float, ...] = (2, 5)


# ── the state file (unchanged shape, Phase 1 fields added to _DEFAULT) ──────
def state_path() -> str:
    """~/.prism/update_state.json. Beside license.json, through the same
    user_dir() the tests redirect, so a test can never dismiss a real
    customer's banner.

    A flavour build has its own (update_state-studio.json): flavours share
    ~/.prism, and `ready`, `highest_seen_version` and `failed_version` are facts
    about ONE installed app. In one shared file, Complete's "Restart to update"
    would have applied the copy Studio had staged, and a Complete that updated
    first would have made Studio refuse the same version as already seen."""
    root, ext = os.path.splitext(STATE_FILENAME)
    return os.path.join(licensing.user_dir(), f"{root}{flavour.file_suffix()}{ext}")


def _load() -> dict[str, Any]:
    return store.read_json(state_path(), _DEFAULT)


def _save(data: dict[str, Any]) -> None:
    store.write_json(state_path(), {**_DEFAULT, **data})


# ── what the server said, against what is running (Phase 0, unchanged) ─────
def available(state: LicenseState | None = None,
              running: str | None = None) -> str:
    """The newer version the server knows about, or "" if this IS the newest
    (or nobody has told us otherwise). Never raises: an unparseable answer
    is "no advice", not "update now"."""
    state = licensing.state() if state is None else state
    running = app_meta.VERSION if running is None else running
    latest = (state.latest_version or "").strip()
    return latest if newer(latest, running) else ""


def required(state: LicenseState | None = None,
             running: str | None = None) -> bool:
    """Has the server's floor moved above this build?

    True means the server has ALREADY stopped leasing to this build — the
    refusal is theirs, this only repeats it. The app still opens and History
    still works; what changes is the banner's wording, from "there is a newer
    one" to "update to continue".
    """
    state = licensing.state() if state is None else state
    running = app_meta.VERSION if running is None else running
    return newer((state.min_supported_version or "").strip(), running)


def target(state: LicenseState | None = None,
           running: str | None = None) -> str:
    """The version to tell the customer to get: the newest we know of, or
    failing that the floor itself — a floor with no `latest` beside it is a
    misconfigured server, and the banner should still name a number."""
    state = licensing.state() if state is None else state
    return (available(state, running)
            or (state.min_supported_version or "").strip())


# ── "Not now" (Phase 0, unchanged) ──────────────────────────────────────────
# "Not now" is a postponement, not a refusal: it hid the banner for good and
# the Download button never came back (review finding 6, 2026-10-01). The
# banner returns once this long has passed; Settings always carries the
# "Update available" card with its own Download button in the meantime.
DISMISS_FOR_SECONDS = 24 * 60 * 60


def dismissed(version: str, now: float | None = None) -> bool:
    """Has the customer waved THIS version away, recently enough that the
    banner should stay quiet?"""
    version = (version or "").strip()
    if not version:
        return False
    state = _load()
    if state.get("dismissed") != version:
        return False
    when = state.get("dismissed_at")
    if not isinstance(when, (int, float)):
        return True             # an older state file: keep its old meaning
    now = time.time() if now is None else now
    return 0 <= now - when < DISMISS_FOR_SECONDS


def dismiss(version: str) -> None:
    """Hide the banner for this version. Never raises — a full disk must not
    turn "Not now" into a crash; the worst case is the banner coming back."""
    version = (version or "").strip()
    if not version:
        return
    try:
        _save({**_load(), "dismissed": version, "dismissed_at": int(time.time())})
    except Exception:                               # noqa: BLE001
        pass


def download_url() -> str:
    """Where the Download button falls back to when Phase 1 can't run (no
    manifest, download failed, unsupported platform). Fixed at build time on
    purpose."""
    return app_meta.DOWNLOAD_URL


# ══════════════════════════════════════════════════════════════════════════
# Phase 1 — the real updater
# ══════════════════════════════════════════════════════════════════════════

class UpdateError(Exception):
    """Anything in the Phase 1 pipeline that stops an update from being
    fetched, verified, or staged. Never a reason to crash Prism — every
    caller in main_window.py must catch this and fall back to the Phase 0
    "open the download page" behaviour."""


class UpdaterTooOld(UpdateError):
    """The newest release needs a newer updater than this build has. The
    caller's existing fallback -- the download page -- is exactly right: the
    customer installs the new version once and is current again."""


@dataclass
class UpdateCheck:
    """The result of check_for_update() — a verified, not-yet-downloaded
    manifest. Safe to hold onto and show in a banner; nothing has been
    fetched or written yet beyond the manifest itself."""
    version: str
    manifest: dict[str, Any]
    token: str = ""        # the signed PRSMUv1 text this manifest came from


@dataclass
class StagedUpdate:
    """The result of stage_update() — a complete, hash-verified copy of the
    new version sitting under ~/.prism/updates/<version>/, ready to apply.
    Nothing in the running install has been touched."""
    version: str
    stage_dir: str
    manifest: dict[str, Any]


def updates_root() -> str:
    # licensing.user_dir() takes no arguments — it's a zero-arg wrapper
    # around paths.user_dir(). The variadic one that takes a subdirectory
    # is paths.user_dir(*parts) itself, which every other caller in this
    # codebase (workspace.py, diagnostics.py, i18n.py, integrations/
    # gdrive.py) already uses this way. Calling licensing.user_dir("updates")
    # here was a straight mix-up between the two — TypeError, unconditionally,
    # on every single stage_update() call, since this is the first line it
    # runs. UpdateWorker's blanket `except Exception` then routed that
    # crash into the same "just open the browser" fallback as a genuine
    # "no update available", which is exactly why this went unnoticed: the
    # symptom looked identical to the ordinary no-op case.
    return paths.user_dir("updates")


def stage_root(install_dir: str = "") -> str:
    """Where a staged copy of the next version is built.

    Beside the install when that directory can be written, because the last
    step of the swap is a RENAME and a rename cannot cross volumes: a
    portable Prism on D: with the profile on C: staged perfectly into
    ~/.prism/updates and then failed the final move every time, restoring
    the old tree and reporting nothing. ~/.prism/updates stays the fallback
    for an install folder the customer cannot write to (Program Files, an
    /opt install), where the copy across volumes is slower but works.
    """
    parent = os.path.dirname(os.path.abspath(install_dir)) if install_dir else ""
    if parent:
        candidate = os.path.join(parent, ".prism-update-staging")
        if _writable_dir(candidate):
            return candidate
    return updates_root()


def _writable_dir(path: str) -> bool:
    """Can a folder really be made and written here? Tried, not asked.

    os.access(folder, W_OK) is always True for a folder on Windows, whatever
    its permissions — so a Program Files install "could be written", staging
    tried C:\\Program Files\\.prism-update-staging, and the update died on a
    raw PermissionError instead of falling back to the profile folder.
    """
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".prism-write-probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def note_installed(version: str) -> None:
    """Record the version that has actually started. See stage_update()."""
    _record_seen_version(version)
    try:
        if (_load().get("ready") or {}).get("version") == version:
            clear_ready(remove_files=False)       # the swap already used it up
    except Exception:                                # noqa: BLE001
        pass


def _highest_seen_version() -> str:
    return str(_load().get("highest_seen_version") or "")


def _record_seen_version(version: str) -> None:
    current = _highest_seen_version()
    if not current or newer(version, current):
        try:
            _save({**_load(), "highest_seen_version": version})
        except Exception:                           # noqa: BLE001
            pass


def acknowledge_rollback() -> None:
    """Clear the one-time 'we rolled back a failed update' banner state."""
    try:
        _save({**_load(), "pending_rollback": False, "rolled_back_from": ""})
    except Exception:                                # noqa: BLE001
        pass


def note_rollback(from_version: str) -> None:
    """Called from main.py right after apply_update reports a rollback
    happened, so the banner can say so once."""
    try:
        _save({**_load(), "pending_rollback": True,
              "rolled_back_from": from_version,
              "failed_version": from_version})
    except Exception:                                # noqa: BLE001
        pass


_session: Any = None


def _http():
    """One keep-alive session for the whole update, not a fresh connection
    per file. A release is ~1000 files fetched one after another; opening a
    new TLS connection to github.com and then following its redirect to the
    asset CDN for every one of them is what turned an 80 MB, 111-file
    update into a 25-minute crawl (measured 2026-09-08: 3 s per tiny file
    from a long-running process, 0.3 s from a fresh one — GitHub throttles a
    client that keeps reconnecting). Lazy, so `import updater` stays as
    cheap as licensing/client.py's local-import style keeps it."""
    global _session
    if _session is None:
        import requests  # local import: see module docstring / client.py parity
        _session = requests.Session()
    return _session


def _get(url: str, *, timeout: int, fetch: Callable[..., Any] | None = None,
        max_bytes: int | None = None) -> bytes:
    """The one place Phase 1 touches the network for a GET. `fetch` is an
    injection point for tests — production callers leave it unset and get a
    real `requests.get`, the same local-import-of-requests style
    licensing/client.py uses so `import updater` stays cheap at startup.

    `max_bytes`, when given, bounds only the real-network path: the response
    is streamed and cut off the instant more than `max_bytes` has actually
    arrived, rather than buffered to `.content` first and measured after —
    the latter would still let a compromised or misconfigured host exhaust
    memory/bandwidth before the post-hoc size check ever runs, which is
    exactly the "don't trust Content-Length alone" resource-exhaustion vector
    update-research-inapp-download.md §4 requirement #3 calls out. `fetch`
    test doubles are unaffected — a test already controls exactly what bytes
    come back, so there's nothing for a cap to protect against there."""
    if fetch is not None:
        return fetch(url, timeout=timeout)
    response = _http().get(url, timeout=timeout, stream=True)
    response.raise_for_status()
    if max_bytes is None:
        return response.content
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        total += len(chunk)
        if total > max_bytes:
            response.close()
            raise UpdateError(
                f"Response from {url} exceeded the expected size "
                f"({max_bytes} bytes) — aborted before reading the rest.")
        chunks.append(chunk)
    return b"".join(chunks)


def _final_answer(exc: BaseException) -> bool:
    """True for an error that another try of the same host will not change:
    an HTTP 4xx (other than timeout / rate limit), or our own size cap."""
    if isinstance(exc, UpdateError):
        return True
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return isinstance(status, int) and 400 <= status < 500 and status not in (408, 429)


def _tries(retries: bool = True):
    """Yield once per try of one host, sleeping RETRY_DELAYS between tries."""
    yield
    for wait in (RETRY_DELAYS if retries else ()):
        time.sleep(wait)
        yield


def _short(exc: BaseException) -> str:
    """One line a person can read: HTTP status, or the error's own words."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int):
        return f"HTTP {status}"
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    return text[:160]


def _arch_tag() -> str:
    """x64 / arm64 for the channel name: the architecture of THIS BUILD.

    On Windows, Python 3.12's platform.machine() asks WMI for the hardware, so
    the x64 build running through emulation on a Windows-on-ARM laptop says
    "ARM64". The old lookup had no "ARM64" entry, so that laptop asked for
    `manifest.windows-ARM64.signed`, got a 404 and never saw an update. The
    interpreter's own build (sysconfig: win-amd64 / win-arm64) is the answer
    that matches the files this install actually holds. Mirrored in
    packaging/build.py, which names the build the same way.
    """
    if sys.platform.startswith("win"):
        built = sysconfig.get_platform().lower()
        if built == "win-amd64":
            return "x64"
        if built == "win-arm64":
            return "arm64"
    machine = platform.machine()
    return {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64",
            "arm64": "arm64"}.get(machine.lower(), machine)


def platform_tag() -> str:
    """The exact `<os>-<arch>` string packaging/build.py's STEM uses
    (its OS_TAG-ARCH). Duplicated here rather than imported — build.py is a
    packaging-time script that pulls in PyInstaller/Nuitka machinery and has
    no business being importable from the shipped app.

    Namespaces the manifest and every asset URL below so Linux, Windows and
    macOS — which all publish to the SAME GitHub Release, per build.yml's
    `release` job — never collide on a flattened filename that happens to
    match across OSes. Every platform's build has a file at, say,
    `_internal/base_library.zip`, with completely different bytes each time;
    without this prefix the three platforms' CI jobs would overwrite each
    other's asset of the same flattened name.
    """
    if sys.platform.startswith("win"):
        os_tag = "windows"
    elif sys.platform == "darwin":
        os_tag = "macos"
    else:
        os_tag = "linux"
    arch = _arch_tag()
    if os_tag == "macos":
        # A NEW channel name, deliberately. Every macOS build before 1.4.1
        # swapped `Prism.app/Contents/MacOS` instead of the bundle (see
        # install_dir()); a 1.4.0 Mac that found a manifest on the old
        # `macos-arm64` channel would fetch the new bundle-relative file
        # list, rename Contents/MacOS aside, drop a whole .app tree in its
        # place and never start again. Retiring the old name is the one
        # guard that reaches a binary already on a customer's disk: those
        # clients fetch `manifest.macos-arm64.signed`, get a 404, and take
        # the browser-download fallback — the only safe path for them.
        # Do not publish anything under the old name again.
        return f"{os_tag}-{arch}-app"
    return f"{os_tag}-{arch}"


def update_channel() -> str:
    """The channel this BUILD updates from: platform_tag() for the complete
    Prism, exactly as always, and `<platform_tag>-<flavour>` for a flavour.
    Every manifest and asset name below is built from it, so a Studio never asks
    for the complete Prism's manifest. The flavour is baked at build time
    (flavour.FLAVOUR), like UPDATE_REPO, never read from anywhere at runtime.

    platform_tag() itself stays `<os>-<arch>`: it is also what the outcome
    reports send, and the licence server's `platform` field holds 24 characters.
    """
    return flavour.update_channel(platform_tag())


def _verified(token: str) -> dict[str, Any]:
    """update_manifest.verify() with this build's keys, and then: is it for THIS
    build's channel? The URL alone does not say so: a genuine, signed manifest
    of another flavour published under this one's name by mistake would
    otherwise replace this app with that one. Raises ManifestError."""
    payload = update_manifest.verify(
        token, public_keys=licensing.keys.update_public_keys())
    mine = update_channel()
    update_manifest.check_update_channel(payload, mine,
                                         required=mine != platform_tag())
    return payload


def _repos() -> list[str]:
    """Every repository to try, primary first, duplicates dropped."""
    seen: list[str] = []
    for repo in (UPDATE_REPO, *UPDATE_FALLBACK_REPOS):
        if repo not in seen:
            seen.append(repo)
    return seen


def _host_for(repo: str | None) -> str:
    if repo is None or repo == UPDATE_REPO:
        return UPDATE_HOST
    return f"https://github.com/{repo}/releases/latest/download"


def _manifest_url(repo: str | None = None) -> str:
    return f"{_host_for(repo)}/manifest.{update_channel()}.signed"


def _file_url(version: str, relpath: str, part: int = 1,
              repo: str | None = None) -> str:
    # GitHub release assets can't contain "/" in their filename, so a
    # relative path is flattened for the wire and restored on write. This is
    # a hosting-layer detail, not a security one — the manifest's own `path`
    # field (unflattened) is what every hash check and staged-tree layout is
    # keyed on. Platform-prefixed for the same reason _manifest_url() is.
    #
    # update_manifest.flat_name(), not an inline f-string here: past 255
    # bytes (a real case — Chromium's macOS Framework path) the flattened
    # name has to fall back to a hash, and packaging/flatten_update_assets.py
    # (which wrote the file under this exact name at build time) needs to
    # compute the identical fallback. One function, not two that have to
    # agree by convention.
    #
    # A DIFFERENT release from _manifest_url()'s (see _assets_release_tag
    # above) — `releases/download/<tag>/<asset>`, an explicit tag, never
    # "latest": three platforms' per-file assets living in the shared
    # "latest" release is what hit GitHub's 1000-assets-per-release cap in
    # the first place. `version` comes from the manifest THIS SAME CALLER
    # already verified (see stage_update's `check.version`), never from
    # anywhere else — the tag is derived data, not a second trust input.
    tag = _assets_release_tag(version, update_channel(), part)
    return (f"https://github.com/{repo or UPDATE_REPO}/releases/download/{tag}/"
           f"{update_manifest.flat_name(update_channel(), relpath)}")


def _device_fingerprint() -> str:
    try:
        from licensing import device
        return device.fingerprint(licensing.user_dir())[0]
    except Exception:                                # noqa: BLE001
        return ""


#: Why the last check_for_update() returned None. Codes, sent as the outcome
#: report's reason; main_window turns each into its own sentence.
NONE_REASONS = ("unreachable", "up_to_date", "already_failed", "revoked",
                "not_newer_than_seen", "not_in_rollout")
# Per thread: the quiet background check and the Download button run on
# different threads, and each must read its OWN check's reason.
_last_none = threading.local()


def _set_none(code: str, detail: str) -> None:
    _last_none.value = (code, detail)


def no_update_reason() -> tuple[str, str]:
    """(code, detail) for this thread's last check that found nothing to offer:
    detail is the version the manifest offered, or for "unreachable" each
    host's error."""
    return getattr(_last_none, "value", ("", ""))


def check_for_update(*, running: str | None = None,
                     fetch: Callable[..., Any] | None = None,
                     honour_rollout: bool = False,
                     retries: bool = True) -> UpdateCheck | None:
    """Fetch and verify the manifest; return it if it describes a version
    newer than what's running AND newer than anything this machine has ever
    accepted. Cheap and safe to call at every launch or on a timer — this
    downloads one small signed JSON blob, nothing more, and never raises for
    an ordinary "no update" or "server unreachable" outcome (returns None).

    Raises UpdateError only for something worth logging (a manifest that
    exists but fails verification) — not for "there is no update". The one
    subclass, UpdaterTooOld, means a newer release exists that this build
    cannot install itself.

    `honour_rollout` is for AUTOMATIC offers: a release published at 5% is
    then offered only to the devices inside that 5%. A customer who presses
    Download has asked for the update, so the manual path leaves it False.

    `retries=False` asks each host once: for callers on the UI thread
    (apply_ready), where three tries per host would freeze the window.
    """
    running = app_meta.VERSION if running is None else running
    failed = str(_load().get("failed_version") or "")
    highest = _highest_seen_version()

    def refusal(version: str, revoked: list | None = None) -> str:
        """"" when `version` is worth offering, else the NONE_REASONS code."""
        # A build that already failed its first launch on this machine, and
        # was rolled back, is not offered again. Now that a version counts as
        # accepted only once it has STARTED (note_installed), nothing else
        # would stop the same broken build being downloaded, swapped in,
        # crashing and rolling back on every check. A newer build is offered
        # as normal.
        if version and version == failed:
            return "already_failed"
        if version in (revoked or ()):
            return "revoked"     # withdrawn by the publisher (signed `revoked` list)
        if not newer(version, running):
            return "up_to_date"
        if highest and not newer(version, highest):
            return "not_newer_than_seen"   # something as new was already accepted here
        return ""

    def acceptable(version: str, revoked: list | None = None) -> bool:
        return not refusal(version, revoked)

    # Ask each repository in turn. A host that is down is skipped; one whose
    # manifest does not verify is skipped but remembered, so if NOTHING
    # verifies the failure is still reported rather than looking like "no
    # update". The first manifest that is both genuine and worth offering
    # wins; a genuine but stale one (an out-of-date mirror) does not stop the
    # next host being asked.
    payload = None
    payload_token = ""
    bad: update_manifest.ManifestError | None = None
    unreachable: list[str] = []
    _set_none("", "")
    for repo in _repos():
        raw = None
        for _ in _tries(retries):
            try:
                raw = _get(_manifest_url(repo), timeout=MANIFEST_TIMEOUT,
                           fetch=fetch, max_bytes=MANIFEST_MAX_BYTES)
                break
            except Exception as e:                   # noqa: BLE001 — no network is routine
                problem = e
                if _final_answer(e):
                    break
        if raw is None:
            unreachable.append(f"{repo}: {_short(problem)}")
            continue
        try:
            token = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw
            candidate = _verified(token)
        except update_manifest.ManifestError as e:
            bad = bad or e
            continue
        _revoked_seen.update(candidate.get("revoked") or ())
        if payload is None or newer(candidate["version"], payload["version"]):
            payload, payload_token = candidate, token
        if acceptable(candidate["version"], candidate.get("revoked")):
            payload, payload_token = candidate, token
            break

    if payload is None:
        if bad is not None:
            raise UpdateError(f"Update manifest failed verification: {bad}") from bad
        _set_none("unreachable", "; ".join(unreachable))
        return None
    version = payload["version"]
    why = refusal(version, payload.get("revoked"))
    if why:
        _set_none(why, version)
        return None
    if int(payload.get("min_updater", 0)) > UPDATER_LEVEL:
        raise UpdaterTooOld(
            f"Prism {version} needs a newer updater than this copy has. "
            "Download it once from the Prism download page.")
    if honour_rollout and not update_manifest.in_rollout(
            payload, _device_fingerprint()):
        _set_none("not_in_rollout", version)
        return None

    return UpdateCheck(version=version, manifest=payload, token=payload_token)


def _local_file_matches(install_dir: str, entry: dict[str, Any]) -> bool:
    full = os.path.join(install_dir, entry["path"])
    if "symlink" in entry:
        return os.path.islink(full) and os.readlink(full) == entry["symlink"]
    if not os.path.isfile(full):
        return False
    try:
        if os.path.getsize(full) != entry["size"]:
            return False
        return update_manifest.sha256_file(full) == entry["sha256"]
    except OSError:
        return False


def _files_to_fetch(manifest: dict[str, Any], install_dir: str) -> list[dict[str, Any]]:
    """Files whose manifest entry the local install doesn't already satisfy —
    this is the whole size win (update-research-inapp-download.md §1/§3): a
    code-only release only needs the handful of files that actually changed,
    not the ~210+ MB archive."""
    return [entry for entry in manifest["files"]
           if not _local_file_matches(install_dir, entry)]


def _tree_paths(root: str) -> list[str]:
    """Every file and symlink under `root`, as manifest-style "/" paths.
    Symlinked folders are listed, never followed."""
    out = []
    for here, dirs, names in os.walk(root):
        for name in names + [d for d in dirs if os.path.islink(os.path.join(here, d))]:
            rel = os.path.relpath(os.path.join(here, name), root)
            out.append(rel.replace(os.sep, "/"))
    return out


def _prune_extras(stage_dir: str, files: list[dict[str, Any]]) -> None:
    """Delete what a kept stage holds that this manifest does not list (a
    file of an earlier publish of the same version, or one put there by
    anything else), then the folders left empty."""
    import shutil
    wanted = {e["path"] for e in files}
    for rel in _tree_paths(stage_dir):
        if rel not in wanted:
            full = os.path.join(stage_dir, *rel.split("/"))
            if os.path.isdir(full) and not os.path.islink(full):
                shutil.rmtree(full, ignore_errors=True)
            else:
                os.remove(full)
    for here, dirs, names in os.walk(stage_dir, topdown=False):
        if here != stage_dir and not os.listdir(here):
            os.rmdir(here)


def _verify_tree(stage_dir: str, files: list[dict[str, Any]]) -> None:
    """Every file in the manifest is present in `stage_dir` with the exact
    size and sha256 it declares. Raises UpdateError otherwise. Used when a
    stage is built AND again before a stage that has been waiting is applied.

    Anything in `stage_dir` the manifest does not list fails it too: the swap
    moves the WHOLE folder into the install, so an extra file would be
    installed unchecked (a kept stage from an earlier try, ISS-045 review)."""
    extra = sorted(set(_tree_paths(stage_dir)) - {e["path"] for e in files})
    if extra:
        raise UpdateError(f"{extra[0]}: staged file not in the manifest "
                          "(failed final verification).")
    for entry in files:
        full = os.path.join(stage_dir, entry["path"])
        if "symlink" in entry:
            if not (os.path.islink(full)
                    and os.readlink(full) == entry["symlink"]):
                raise UpdateError(f"{entry['path']}: staged symlink mismatch.")
            continue
        if (not os.path.isfile(full)
                or os.path.getsize(full) != entry["size"]
                or update_manifest.sha256_file(full) != entry["sha256"]):
            raise UpdateError(f"{entry['path']}: staged copy failed final verification.")


#: Room to keep free beyond the bytes of the new tree, so a nearly full disk
#: fails here with a clear message instead of halfway through the copy.
FREE_SPACE_MARGIN = 0.05
FREE_SPACE_FLOOR = 50 * 1024 * 1024


def _check_free_space(where: str, files: list[dict[str, Any]]) -> None:
    """A staged tree is a COMPLETE copy of the new version (unchanged files
    are copied across, not linked), so it needs the whole tree's size free."""
    import shutil
    need = sum(int(e.get("size") or 0) for e in files if "symlink" not in e)
    need = int(need * (1 + FREE_SPACE_MARGIN)) + FREE_SPACE_FLOOR
    try:
        free = shutil.disk_usage(where).free
    except OSError:
        return                       # cannot tell; do not block on a guess
    if free < need:
        raise UpdateError(
            f"not enough disk space to prepare the update: it needs about "
            f"{need // (1024 * 1024)} MB free and {free // (1024 * 1024)} MB is "
            "available. Free some space and try again; nothing has been changed.")


_revoked_seen: set[str] = set()   # versions any verified manifest withdrew
_served_by: list[str] = []      # repositories that supplied files in the current stage


def _fetch_file(version: str, entry: dict[str, Any],
                fetch: Callable[..., Any] | None) -> bytes:
    """One file, verified against its manifest entry, from the first
    repository that serves it correctly.

    Verification happens PER HOST, inside the loop: a mirror that answers with
    a truncated or altered file is treated like one that is down, and the next
    host is asked, instead of the whole update failing on the first bad copy.
    Only bytes whose size and sha256 match the signed manifest are returned.
    """
    import hashlib
    problems: list[tuple[str, Exception]] = []    # the LAST error of each host
    for repo in _repos():
        url = _file_url(version, entry["path"], update_manifest.part_of(entry), repo)
        problem: Exception | None = None
        for _ in _tries():
            try:
                # max_bytes cuts the stream off the instant more than the
                # manifest's declared size has arrived — see _get()'s docstring
                # for why this is done during the read, not afterwards.
                data = _get(url, timeout=FILE_TIMEOUT, fetch=fetch,
                            max_bytes=entry["size"])
            except Exception as e:                   # noqa: BLE001
                problem = e
                if _final_answer(e):
                    break
                continue
            # Exact-size check BEFORE trusting anything else about the payload —
            # never rely on a Content-Length header alone; this checks the bytes
            # actually received (max_bytes only rejects TOO MANY; a short or
            # truncated download still needs catching here).
            if len(data) != entry["size"]:
                problem = UpdateError(f"downloaded {len(data)} "
                                      f"bytes, manifest says {entry['size']}")
                continue
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                problem = UpdateError("hash mismatch after download")
                continue
            if repo not in _served_by:
                _served_by.append(repo)
            return data
        problems.append((repo, problem))
    # Every host's own error, primary first: the primary's is the real cause,
    # and a mirror's 404 must not be the only thing the customer is told.
    error = UpdateError(f"{entry['path']}: could not be downloaded ("
                        + "; ".join(f"{r}: {_short(p)}" for r, p in problems) + ").")
    first = problems[0][1] if problems else None
    error.reason = (reason_code(first) if isinstance(first, UpdateError)
                    else "download_failed")
    raise error


def _drop_other_stages(stage_dir: str) -> None:
    """Remove stage folders (and their .VERSION/.token) of other versions of
    THIS flavour beside `stage_dir`: a failed stage is kept for a resume, and
    without this it would stay for good once a newer version replaced it. The
    update waiting for a restart is left alone; other flavours' are not ours."""
    import re
    import shutil
    # A version never holds "-" ("2.0.1", "2.0.1rc1"), so the complete Prism's
    # pattern cannot take a flavour's "2.0.1-sales".
    pattern = re.compile(r"\d+(\.\d+)+[0-9A-Za-z.]*" + re.escape(flavour.file_suffix()))
    keep = {os.path.normcase(os.path.abspath(p)) for p in
            (stage_dir, str((_load().get("ready") or {}).get("stage_dir") or "")) if p}
    # Both places a stage can be built: beside the install, and the profile
    # folder used when the install folder cannot be written.
    for root in dict.fromkeys((os.path.dirname(stage_dir), updates_root())):
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in names:
            full = os.path.join(root, name)
            if (os.path.normcase(os.path.abspath(full)) in keep
                    or not pattern.fullmatch(name) or not os.path.isdir(full)):
                continue
            shutil.rmtree(full, ignore_errors=True)
            for suffix in (".VERSION", ".token"):
                try:
                    os.remove(full + suffix)
                except OSError:
                    pass


def stage_update(check: UpdateCheck, install_dir: str, *,
                 fetch: Callable[..., Any] | None = None,
                 on_progress: Callable[[int, int], None] | None = None) -> StagedUpdate:
    """Download whatever changed, copy the rest from the current install,
    and verify the WHOLE staged tree against the manifest before returning —
    only a StagedUpdate this function itself has fully re-checked is ever
    handed back. Nothing under `install_dir` is modified; everything happens
    under stage_root(install_dir).

    Raises UpdateError on any verification failure, including partway
    through a download — a half-verified stage is never left "armed" for
    apply_update to pick up.
    """
    import shutil

    manifest = check.manifest
    del _served_by[:]
    # Flavours installed side by side stage in the same folder (stage_root).
    stage_dir = os.path.join(stage_root(install_dir),
                             check.version + flavour.file_suffix())
    # A folder left by an earlier, failed try of the SAME version is kept: each
    # file in it that already matches the signed size and sha256 is used as is,
    # so pressing Download again resumes instead of starting over (ISS-045).
    # Anything that does not match is fetched or copied again below. Folders
    # of OTHER versions of this flavour are of no further use: removed.
    _drop_other_stages(stage_dir)
    try:
        _check_free_space(os.path.dirname(stage_dir), manifest["files"])
    except UpdateError as e:
        note_outcome("failed", check.version, reason=reason_code(e))
        raise
    os.makedirs(stage_dir, exist_ok=True)

    to_fetch = {e["path"] for e in _files_to_fetch(manifest, install_dir)}
    files = manifest["files"]
    total = len(files)

    try:
        for i, entry in enumerate(files):
            dest = os.path.join(stage_dir, entry["path"])
            os.makedirs(os.path.dirname(dest), exist_ok=True)

            if "symlink" in entry:
                if os.path.islink(dest) or os.path.exists(dest):
                    os.remove(dest)
                try:
                    os.symlink(entry["symlink"], dest)
                except OSError as e:
                    # Windows treats creating a symlink as a PRIVILEGE: without
                    # Administrator or Developer Mode it raises WinError 1314,
                    # "A required privilege is not held by the client".
                    #
                    # A Windows bundle should contain no symlinks, so this
                    # should never fire there — but "should" is doing a lot of
                    # work in the one code path that rewrites a customer's
                    # installation, and the alternative is a bare OSError
                    # surfacing after the whole update has been downloaded,
                    # with nothing to tell them what to do. Surfaced on the
                    # first Windows CI run of the suite, as four tests that
                    # create a symlink to exercise this branch.
                    raise UpdateError(
                        f"{entry['path']}: this computer would not let Prism "
                        f"create a shortcut file ({e}). On Windows that needs "
                        "Administrator rights or Developer Mode. Nothing has "
                        "been changed — the update was staged, not applied."
                    ) from e
            elif entry.get("size") == 0:
                # GitHub Releases refuses to host a zero-byte asset at all
                # ("size must be greater than or equal to 1") — confirmed
                # against the real API while publishing 1.3.1's assets, not
                # theorised. There is nothing ambiguous about an empty
                # file's content, so there is nothing to fetch: create it
                # directly. Without this, any release containing so much as
                # one empty file (a Python `py.typed` marker, for instance)
                # would 404 on this path and fail every customer's update.
                open(dest, "wb").close()
                if entry.get("mode"):
                    os.chmod(dest, 0o644 | entry["mode"])
            elif entry["path"] in to_fetch:
                if _local_file_matches(stage_dir, entry):
                    if on_progress:
                        on_progress(i + 1, total)
                    continue                 # verified in an earlier try
                if os.path.islink(dest):
                    os.remove(dest)
                data = _fetch_file(check.version, entry, fetch)
                with open(dest, "wb") as f:
                    f.write(data)
                if entry.get("mode"):
                    os.chmod(dest, 0o644 | entry["mode"])
            else:
                src = os.path.join(install_dir, entry["path"])
                shutil.copy2(src, dest)
                if entry.get("mode"):
                    os.chmod(dest, 0o644 | entry["mode"])

            if on_progress:
                on_progress(i + 1, total)

        # Re-verify the ENTIRE staged tree, including files that were just
        # copied unchanged from the current install -- cheap, and it's what
        # catches a corrupted local copy that happened to match on size
        # alone, or a manifest/build mismatch, before this is ever handed to
        # apply_update.py as "safe to swap in".
        _prune_extras(stage_dir, files)
        _verify_tree(stage_dir, files)
    except Exception as e:
        # Not removed: verified files stay for the next try (see above). The
        # folder is never "ready" -- no .VERSION or token is written -- and the
        # whole tree is verified again before it ever can be.
        note_outcome("failed", check.version, reason=reason_code(e),
                     host=_host_label())
        raise

    # apply_update.perform_apply_and_relaunch() reads the outgoing version
    # from a `<stage_dir>.VERSION` file beside the staged tree, since it runs
    # as a separate process with no manifest of its own to consult, and
    # the version marker must not itself become a file inside install_dir
    # once the swap moves stage_dir into place.
    with open(stage_dir + ".VERSION", "w", encoding="utf-8") as f:
        f.write(check.version)

    # NOT _record_seen_version() any more. Recording the version here — at
    # download time — meant a swap that then failed left the machine
    # believing it had already accepted that version: the next check found
    # "nothing newer", the GUI read that as "no update available" and opened
    # the download page in a browser instead. That is exactly the "it takes
    # me to GitHub instead of updating" a customer reported going from 1.5.2,
    # and it cleared only when a still-newer version was published. The
    # version is recorded when it has actually STARTED — see note_installed(),
    # called from main.py once the window is up.
    try:
        _save({**_load(), "update_from": app_meta.VERSION})
    except Exception:                                # noqa: BLE001
        pass
    note_outcome("downloaded", check.version, host=_host_label())
    return StagedUpdate(version=check.version, stage_dir=stage_dir, manifest=manifest)


# ── reporting outcomes (advisory; see license_server models.UpdateEvent) ────
import threading as _threading

_outbox_lock = _threading.Lock()
OUTBOX_MAX = 20
OUTBOX_MAX_AGE = 14 * 24 * 3600      # a report older than this is no use to anyone


def reason_code(exc: BaseException) -> str:
    """A short, fixed code for why an update failed. Codes, never the message:
    messages can carry file paths, and the server stores shapes only."""
    if getattr(exc, "reason", ""):
        return exc.reason            # set by _fetch_file from the primary host's error
    text = str(exc).lower()
    for needle, code in (("hash mismatch", "hash_mismatch"),
                         ("manifest says", "size_mismatch"),
                         ("could not be downloaded", "download_failed"),
                         ("disk space", "disk_full"),
                         ("shortcut file", "symlink_privilege"),
                         ("final verification", "verify_failed"),
                         ("symlink mismatch", "verify_failed"),
                         ("newer updater", "updater_too_old")):
        if needle in text:
            return code
    return "error"


def _host_label() -> str:
    return ",".join(_served_by)[:80]


def staged_from() -> str:
    """The version the most recent staged update started from."""
    return str(_load().get("update_from") or "")


def note_outcome(result: str, to_version: str, *, reason: str = "",
                 from_version: str | None = None, host: str = "") -> None:
    """Queue one outcome for the licence server. Never raises, never blocks on
    the network: it only writes the queue. report_async() sends it."""
    try:
        entry = {"from_version": app_meta.VERSION if from_version is None else from_version,
                 "to_version": to_version, "platform": platform_tag(),
                 "channel": channel.CHANNEL, "result": result,
                 "reason": reason[:60], "host": host[:80],
                 "queued_at": int(time.time())}
        with _outbox_lock:
            state = _load()
            box = list(state.get("outbox") or [])
            box.append(entry)
            _save({**state, "outbox": box[-OUTBOX_MAX:]})
    except Exception:                                # noqa: BLE001
        pass


def flush_outbox() -> int:
    """Send what is queued. Returns how many were delivered. A server that
    cannot be reached leaves the queue for next time; a server that answers
    "no" drops that entry (retrying a rejection forever helps nobody)."""
    try:
        from licensing import client
        data = store.load(licensing.user_dir())
        license_id = data.get("license_id") or licensing.state().license_id
        if not license_id:
            return 0
        fp = licensing.device_fingerprint()
    except Exception:                                # noqa: BLE001
        return 0
    with _outbox_lock:
        pending = list(_load().get("outbox") or [])
    sent = 0
    now = time.time()
    for entry in pending:
        age = now - float(entry.get("queued_at") or now)
        if age > OUTBOX_MAX_AGE:
            sent += 1                                # too old to be useful: drop
            continue
        body = {k: v for k, v in entry.items() if k != "queued_at"}
        try:
            client.call("/v1/update-report",
                        {"license_id": license_id, "device_fp": fp, **body},
                        app_version=app_meta.VERSION, timeout=8)
        except client.ServerError as e:
            # Our own malformed request will never be accepted: drop it.
            # Anything else (a 5xx, a gateway page, rate limiting) is the
            # server's trouble, not a verdict on the report: keep it.
            if e.code != "INVALID_REQUEST":
                break
        except Exception:                            # noqa: BLE001 -- unreachable etc.
            break                                    # try again next time
        sent += 1
    if sent:
        with _outbox_lock:
            state = _load()
            _save({**state, "outbox": list(state.get("outbox") or [])[sent:]})
    return sent


def report_async() -> None:
    """flush_outbox() on a daemon thread. Cheap when the queue is empty."""
    if not (_load().get("outbox")):
        return
    _threading.Thread(target=flush_outbox, name="prism-update-report",
                      daemon=True).start()


# ── a staged update that waits for the customer to restart ─────────────────
def _token_path(stage_dir: str) -> str:
    return stage_dir.rstrip(os.sep) + ".token"


def clear_ready(*, remove_files: bool = True) -> None:
    import shutil
    try:
        state = _load()
        ready = state.get("ready") or {}
        _save({**state, "ready": {}})
        if remove_files and ready.get("stage_dir"):
            shutil.rmtree(ready["stage_dir"], ignore_errors=True)
            for suffix in (".token", ".VERSION"):
                try:
                    os.remove(ready["stage_dir"].rstrip(os.sep) + suffix)
                except OSError:
                    pass
    except Exception:                                # noqa: BLE001
        pass


def mark_ready(staged: StagedUpdate, check: UpdateCheck) -> None:
    """Remember a finished stage so the app can offer 'restart to update'.
    The signed manifest text is kept beside it: ready_update() checks it, and
    the whole tree against it, again before anything is applied."""
    with open(_token_path(staged.stage_dir), "w", encoding="utf-8") as f:
        f.write(check.token)
    _save({**_load(), "ready": {"version": staged.version,
                                "stage_dir": staged.stage_dir}})


def ready_update(running: str | None = None) -> StagedUpdate | None:
    """The staged update that is still good to apply, or None.

    "Still good" is re-proved every time, not remembered: the signature and
    expiry of the saved manifest, that the version is still newer than what is
    running and has not been revoked or failed, and every file of the staged
    tree against the manifest. Anything off clears it, so a stage that was
    tampered with, half deleted, or overtaken by a newer release is never
    applied.
    """
    running = app_meta.VERSION if running is None else running
    ready = _load().get("ready") or {}
    if not ready:
        return None
    try:
        stage, version = ready["stage_dir"], ready["version"]
        with open(_token_path(stage), encoding="utf-8") as f:
            payload = _verified(f.read())
        if (payload["version"] != version or not newer(version, running)
                or version in (payload.get("revoked") or ())
                or version in _revoked_seen
                or version == str(_load().get("failed_version") or "")):
            raise UpdateError("stage is no longer current")
        if int(payload.get("min_updater", 0)) > UPDATER_LEVEL:
            raise UpdateError("stage needs a newer updater")
        _verify_tree(stage, payload["files"])
        return StagedUpdate(version=version, stage_dir=stage, manifest=payload)
    except Exception:                                # noqa: BLE001
        clear_ready()
        return None


def auto_stage(*, fetch: Callable[..., Any] | None = None,
               on_progress: Callable[[int, int], None] | None = None) -> StagedUpdate | None:
    """The quiet background path: check (honouring the rollout), download,
    verify, and leave the result waiting. Applies nothing -- the customer's
    restart does that (apply_ready). Returns the waiting update, or None when
    there is nothing to offer this device. Raises UpdateError like the manual
    path; the caller decides whether to say anything."""
    try:
        check = check_for_update(fetch=fetch, honour_rollout=True)
    except UpdateError:
        check = None
        if ready_update() is None:
            raise
    # check_for_update just refreshed _revoked_seen, so a waiting update that
    # the publisher has since withdrawn is dropped by ready_update().
    waiting = ready_update()
    if waiting is not None:
        return waiting
    if check is None:
        return None
    staged = stage_update(check, install_dir(), fetch=fetch, on_progress=on_progress)
    mark_ready(staged, check)
    return staged


def apply_ready() -> None:
    """Restart into the waiting update. Raises UpdateError if there is none
    (or it failed its re-check); the caller then falls back to the download
    page, as the manual path always has."""
    try:
        # One try per host: this runs on the UI thread ("Restart now").
        check_for_update(retries=False)   # learn of any revocation since staging; offline is fine
    except Exception:                                # noqa: BLE001
        pass
    staged = ready_update()
    if staged is None:
        raise UpdateError("The update is no longer ready to install.")
    begin_apply(staged, install_dir())


def install_dir() -> str:
    """Root of the installed onedir folder — the directory containing the
    running executable and everything apply_update.py's swap touches.
    `sys.executable` in a frozen PyInstaller build points at the bundled
    executable itself (e.g. `.../Prism/Prism`), so its parent is the
    top-level folder that contains both the exe and `_internal/` — the same
    "extracted folder" update-research-inapp-download.md's whole design is
    built around. Deliberately NOT paths.bundle_dir(): that resolves to
    sys._MEIPASS, which PyInstaller onedir builds may point at a subfolder
    (`_internal/`) rather than the install root, and getting this path wrong
    would make perform_swap() rename the wrong directory.

    On macOS the executable sits INSIDE the bundle — `Prism.app/Contents/
    MacOS/Prism` — and its parent is not the install: renaming
    `Contents/MacOS` out from under a bundle leaves a `Prism.app` with no
    `Contents/Info.plist`, no `Frameworks/`, and a broken code-signature seal,
    which Finder then refuses to open (ISSUES_AND_FIXES.md 3.1). The unit
    that gets swapped there is the whole `.app`, so this walks up to it. CI
    hashes `dist/Prism.app` for the macOS manifest for the same reason: the
    `path` entries have to be relative to the directory this returns.

    Only meaningful for a frozen build — a source checkout has no single
    "installed folder" to swap, so Phase 1 self-update does not apply to it.
    """
    if not paths.is_frozen():
        raise UpdateError("Self-update only applies to a packaged build, "
                          "not a source checkout.")
    import sys
    return bundle_root(sys.executable)


def bundle_root(executable: str) -> str:
    """The directory apply_update.py swaps, for the executable at `executable`.

    A `.app` ancestor wins (macOS bundle); otherwise it is the executable's
    own directory (PyInstaller onedir on Linux/Windows). Pure path logic,
    separated from install_dir() so it can be tested on any OS."""
    exe_dir = os.path.dirname(os.path.abspath(executable))
    probe = exe_dir
    while True:
        if probe.endswith(".app") and os.path.isdir(os.path.join(probe, "Contents")):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            return exe_dir
        probe = parent


def relaunch_argv() -> list[str]:
    """What apply_update should re-exec, before and after the swap. A frozen
    build re-runs its own executable; running from source re-runs
    `python3 main.py` the same way the customer originally launched it."""
    import sys
    if paths.is_frozen():
        return [sys.executable]
    return [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "main.py")]


def begin_apply(staged: StagedUpdate, install_dir: str) -> None:
    """Hand off to apply_update.py: spawn the detached helper that will wait
    for THIS process to exit, then perform the swap. The caller (Qt code in
    main_window.py) must call QApplication.quit() immediately after this
    returns — see apply_update.begin_apply()'s docstring for why the timing
    matters. Kept as a thin pass-through here (rather than importing
    apply_update directly from main_window.py) so every Phase 1 entry point
    a caller needs lives in this one Qt-free module.
    """
    import apply_update

    backup_dir = install_dir.rstrip(os.sep) + ".old"
    apply_update.begin_apply(os.getpid(), install_dir, staged.stage_dir,
                             backup_dir, relaunch_argv())
