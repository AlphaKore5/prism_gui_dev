# Promoting a dev release to production

The owner's rule (2026-10-27): until they say **"move to prod"**, every step is built so that,
the moment they do, customers on **1.6.10** (who read Hitarth's repository) see the download
badge and can update. Dev is a rehearsal of exactly what production will do.

`python3 devtools/promote_check.py` is the gate. Run it at the end of every dev release. It
changes nothing; it reads, runs the real-1.6.10 tests, and prints the steps below for the
version in the tree. `--dev-proof` also fetches the published dev release the way a 1.6.10
client would.

## What a 1.6.10 customer does, and so what must be true

| 1.6.10 behaviour | Therefore |
|---|---|
| Reads one address: `HitarthTrivedi/prism_gui`, GitHub's "latest" release | the production release is published there, as a normal (non-pre) release; the organisation copy is a mirror only |
| Trusts one key, `u1` | only the owner's offline key signs it; never CI, never an assistant |
| Never checks by itself. Learns of an update from the licence server's **Production** latest version (the banner) or from Settings > Check for updates | the banner appears only when you raise Production's latest version; a pressed Check for updates works as soon as the signed lists are live |
| Download fetches the signed list and every file, checking size and hash, then restarts | files are published **before** the signed list (so nobody is offered a version with files missing) |
| Ignores signed-list fields it does not know (rollout, min updater, revoke) | those may be used freely; they do not apply to the first hop |
| Rolls back to 1.6.10 if the new build does not start | a build that starts but misbehaves cannot be rolled back automatically; this is why the real-machine checklist exists |

## The steps (who acts)

1. You say "move to prod". Nothing visible changes yet.
2. Push the exact tested commit to `HitarthTrivedi/prism_gui` and tag `v<version>`. **Needs your explicit
   OK in that message.** CI builds the production installers (there are no dev settings in that repository)
   and runs the tests first; the release waits for them.
3. Sign the lists with the production key. **You, offline.**
   `python3 devtools/release_all.py v<version> <run id>` publishes to Hitarth's repository, then mirrors to the
   organisation. One platform first (Windows), then the rest. GitHub allows about 5,000 requests an hour, so a full
   release takes hours and the script resumes.
4. `python3 devtools/check_as_old_client.py --expect-version <version>` must say PASS on every platform. A FAIL
   means customers on that platform will not see the update: fix it, do not raise the banner.
5. Update your own real 1.6.10 installs (Windows first, then Mac), then phone the first customers.
6. Raise Production's latest version in the licence console. It asks first and shows how many computers
   will see the banner.
7. Watch Releases > Who has updated.

## Never

- Promote a commit that was not a dev release (the gate fails it).
- Reuse a production version number.
- Raise the Production banner before step 4 passes: customers would be offered a version that is not there.
- Change the dev numbers to "test" production. Mark a tester's computer as Development instead (console).
- Let a dev build and production share a data folder.

---

# Promoting the three flavours (Studio, Sales, Engineering) to production

Added 2026-12. The owner's decision: **production is `AlphaKore5/prism_gui`** (the organisation). The
dev rehearsal is `AlphaKore5/prism_gui_dev`, tags `v<ver>-studio`, `v<ver>-sales`, `v<ver>-engineering`.
Production uses the **same tag names** and the same pattern: one release per flavour, and ONE `latest`
release that carries every channel's signed manifest.

The sections above describe the Complete build and the old Hitarth-first flow. They still apply to a
Complete release. This section is for the flavours.

## Which repository is the source, which is the mirror

| | Repository | Role |
|---|---|---|
| Flavour releases | `AlphaKore5/prism_gui` | **Source and only copy.** Built, signed with `u1`, served. Never mirrored. |
| The bridge for 1.6.10 | `HitarthTrivedi/prism_gui` | One **Complete** release, then the repository is retired. |

`release_all.py --flavour <f>` without `--dev` publishes to the organisation only, signs with `u1`, and
refuses: the dev repository, Hitarth's repository, any other repository, and any `--mirror`.
With `--dev` it is unchanged (dev repository, `udev2`, refuses both production repositories).
`tests/test_release_mirror.py::Channels` and `tests/test_release_flavours.py::Command` pin all of this.

## Why the bridge is a Complete release, not a copy of a flavour

A 1.6.10 client asks for exactly `releases/latest/download/manifest.<os>-<arch>.signed` and per-file assets
named `<os>-<arch>__<path>` in `v<ver>-assets-<os>-<arch>`. A flavour's files are named
`...-studio` and so on, and (docs/UPDATE-SYSTEM.md 8c) a flavour manifest must never be uploaded under
Complete's name. So a flavour copied to Hitarth's repository is **invisible to 1.6.10**, and
`check_as_old_client.py` would say so (it is the honest test). The bridge is therefore a normal Complete-channel
release of the same version, published there and nowhere else:

    python3 devtools/release_all.py v<version> <run id of a Complete build> --repo HitarthTrivedi/prism_gui --no-mirror

`--no-mirror` is required: the default mirror would create a Complete release on the organisation that GitHub
then serves as `latest`, taking it away from the flavours' carried manifests.

**Open owner decision:** what a 1.6.10 customer is moved to (a Complete 2.0.x build, which has every add-on, or a
specific flavour built under Complete's channel name). Nothing here decides it. Until a Complete 2.0.x build
exists, the bridge cannot be published and 1.6.10 customers stay on 1.6.10.

## The steps (who acts)

`python3 devtools/promote_check.py` accepts the flavours' dev tags (all three `v<ver>-<flavour>` must exist on
the dev repo, each built from this commit or one differing only in docs, tests and tools), checks that the
production workflow exists and is limited to the organisation, and prints this plan with the version filled in.

1. Owner says "move to prod". Nothing visible changes.
2. Push the exact tested commit to `AlphaKore5/prism_gui` (needs the owner's explicit OK) and run the manual
   build for each flavour on it (Build desktop apps > Run workflow). Keep each run id.
3. Per flavour, **open** (CI): Actions > "Publish a flavour release (production)", `stage = open`. It creates
   `v<ver>-<flavour>` at the built commit (not latest) with the installers and unsigned manifests. It only runs
   when `github.repository == 'AlphaKore5/prism_gui'`; on the dev repo or a fork it does nothing.
4. Per flavour, **sign** (the owner, offline, key `u1`; never CI, never an assistant):

       UPDATE_SIGNING_KEY_HEX=... python3 devtools/release_all.py v<ver>-<flavour> <run id> --flavour <flavour> --target <40-char commit> --stage sign

   Without `--dev` it refuses the dev repository by itself.
5. Per flavour, **finish** (CI, no key): the same workflow with `stage = finish`. `carry_from` lists the other
   flavours' release tags, so the final `latest` holds all three channels' manifests. Set `make_latest = true`
   on the **last** one only. A carried manifest never replaces the one just signed for this release's own channel.
6. Check from outside, public URLs, no key: `releases/latest/download/manifest.<os>-<arch>-<flavour>.signed`
   downloads and verifies with the production keys, for every flavour and platform shipped.
7. The bridge (above), then `python3 devtools/check_as_old_client.py --expect-version <version>` must say PASS on
   every platform before anything is announced.
8. Update the owner's own real machines first (Windows, then Mac), then raise Production's latest version in the
   licence console.

## Never (flavours)

- Run `--flavour` with `--dev` against production, or without it against dev: both are refused.
- Mirror a flavour to Hitarth's repository, or publish a Complete release to the organisation while the flavours
  are `latest`.
- Make a flavour release `latest` before all three exist and the carried manifests are on it.
- Enable or dispatch `publish-flavour-prod.yml` before steps 1 and 2.
