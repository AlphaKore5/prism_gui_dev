"""devtools/promote_check.py: the gate for "move to prod". It must refuse the things
that would leave a 1.6.10 customer without the update (a version that is not newer,
a reused production version, a commit that was never a dev release, an engine commit
the build cannot fetch, a release job that does not wait for the tests) and must say
plainly what is left for a human."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))
sys.path.insert(0, ROOT)

import promote_check as P  # noqa: E402


class TheVersion(unittest.TestCase):
    def test_a_version_not_newer_than_the_oldest_customer_is_refused(self):
        for v in ("1.6.10", "1.6.9", "1.5.0", "nonsense"):
            self.assertEqual(P.check_version(v, ["v1.6.10"]).status, P.FAIL, v)

    def test_a_production_version_is_never_reused(self):
        self.assertEqual(P.check_version("1.6.12", ["v1.6.10", "v1.6.12"]).status, P.FAIL)

    def test_it_must_beat_every_production_tag(self):
        self.assertEqual(P.check_version("1.6.11", ["v1.6.10", "v1.6.12"]).status, P.FAIL)

    def test_a_newer_version_passes(self):
        self.assertEqual(P.check_version("1.6.13", ["v1.6.9", "v1.6.10"]).status, P.PASS)

    def test_the_numbers_compare_as_numbers_not_text(self):
        self.assertEqual(P.check_version("1.6.100", ["v1.6.10"]).status, P.PASS)
        self.assertEqual(P.check_version("1.6.9", ["v1.6.10"]).status, P.FAIL)


class TheReleaseGate(unittest.TestCase):
    GOOD = "jobs:\n  release:\n    name: Publish release\n    needs: [build, tests]\n    runs-on: x\n"

    def test_the_real_workflow_passes(self):
        self.assertEqual(P.check_workflow_gate().status, P.PASS)

    def test_a_release_that_does_not_wait_for_the_tests_fails(self):
        self.assertEqual(P.check_workflow_gate(self.GOOD.replace("[build, tests]", "build")).status, P.FAIL)

    def test_a_release_that_waits_for_both_passes(self):
        self.assertEqual(P.check_workflow_gate(self.GOOD).status, P.PASS)


class TheOpenIssues(unittest.TestCase):
    TEXT = ("## Issue log\n"
            "### ISS-020 — Something fixed (2026-10-27) — FIXED\n"
            "### ISS-019 — Needs Windows (2026-10-27) — OPEN, UNVERIFIED\n"
            "### ISS-018 — Fixed but unproven (2026-10-27) — FIXED in code, UNVERIFIED on Windows\n"
            "body text mentioning OPEN is ignored\n")

    def test_only_open_or_unverified_headings_are_listed(self):
        self.assertEqual([i for i, _ in P.open_issues(self.TEXT)], ["ISS-019", "ISS-018"])

    def test_the_real_file_parses(self):
        self.assertIsInstance(P.open_issues(), list)


class TheRepoChecks(unittest.TestCase):
    def test_this_source_ships_as_prod_with_the_right_fallback(self):
        self.assertEqual(P.check_channel_defaults().status, P.PASS)

    def test_a_commit_that_was_never_a_dev_release_blocks(self):
        with mock.patch.object(P, "_run") as run:
            run.return_value = mock.Mock(stdout="", returncode=0)
            self.assertEqual(P.check_dev_tag("1.6.99").status, P.FAIL)

    def later(self, changed, ancestor=True):
        def fake(*cmd, **kw):
            if cmd[:2] == ("git", "rev-parse"):
                return mock.Mock(stdout="aaaa1111\n", returncode=0)
            if cmd[:2] == ("git", "ls-remote"):
                return mock.Mock(stdout="bbbb2222\trefs/tags/v1.6.99\n", returncode=0)
            if cmd[:2] == ("git", "merge-base"):
                return mock.Mock(stdout="", returncode=0 if ancestor else 1)
            return mock.Mock(stdout="\n".join(changed), returncode=0)         # git diff --name-only
        return mock.patch.object(P, "_run", side_effect=fake)

    def test_a_dev_tag_on_an_unrelated_commit_blocks(self):
        with self.later(["main_window.py"], ancestor=False):
            self.assertEqual(P.check_dev_tag("1.6.99").status, P.FAIL)

    def test_later_commits_that_changed_shipped_code_block(self):
        with self.later(["docs/x.md", "main_window.py"]):
            result = P.check_dev_tag("1.6.99")
        self.assertEqual(result.status, P.FAIL)
        self.assertIn("main_window.py", result.detail)

    def test_later_commits_that_only_touched_docs_tests_and_tools_pass(self):
        with self.later(["docs/x.md", "tests/test_a.py", "devtools/promote_check.py", "RELEASE_ISSUES.md"]):
            result = P.check_dev_tag("1.6.99")
        self.assertEqual(result.status, P.PASS)
        self.assertIn("nothing that ships", result.detail)

    def test_the_engine_pointer_counts_as_shipped(self):
        self.assertEqual(P.shipped_changes(["prism_terminal", "docs/a.md"]), ["prism_terminal"])

    def test_how_production_is_built_or_published_counts_as_shipped(self):
        # Found in review 2026-10-28: the first version treated the CI workflow and the publishing
        # tools as harmless, so a change to how production is built could follow the dev release.
        for path in (".github/workflows/build.yml", "devtools/release_all.py", "devtools/sign_manifest.py",
                     "packaging/build.py"):
            self.assertEqual(P.shipped_changes([path]), [path], path)
        self.assertEqual(P.shipped_changes(["devtools/promote_check.py", "tests/test_x.py"]), [])

    def test_a_dev_tag_on_this_commit_passes(self):
        def fake(*cmd, **kw):
            if cmd[:2] == ("git", "rev-parse"):
                return mock.Mock(stdout="aaaa1111\n", returncode=0)
            return mock.Mock(stdout="aaaa1111\trefs/tags/v1.6.99\n", returncode=0)
        with mock.patch.object(P, "_run", side_effect=fake):
            self.assertEqual(P.check_dev_tag("1.6.99").status, P.PASS)

    def test_an_engine_commit_the_build_cannot_fetch_blocks(self):
        def fake(*cmd, **kw):
            if cmd[:2] == ("git", "ls-tree"):
                return mock.Mock(stdout="160000 commit " + "c" * 40 + "\tprism_terminal\n", returncode=0)
            return mock.Mock(stdout="", returncode=1)           # gh api: not found
        with mock.patch.object(P, "_run", side_effect=fake):
            self.assertEqual(P.check_engine_commit().status, P.FAIL)


class TheEngineFolder(unittest.TestCase):
    """RELEASE_ISSUES.md ISS-017: an engine checkout that differs from the recorded commit once got
    committed with `git add -A` and rolled another person's engine update back."""

    def status(self, text):
        return mock.patch.object(P, "_run", return_value=mock.Mock(stdout=text, returncode=0))

    def test_a_modified_engine_folder_blocks_with_the_fix_in_the_message(self):
        with self.status(" M prism_terminal\n"):
            result = P.check_tree_clean()
        self.assertEqual(result.status, P.FAIL)
        self.assertIn("git submodule update", result.detail)
        self.assertIn("git add -A", result.detail)

    def test_ordinary_uncommitted_files_block(self):
        with self.status(" M main_window.py\n"):
            self.assertEqual(P.check_tree_clean().status, P.FAIL)

    def test_a_clean_tree_passes(self):
        with self.status(""):
            self.assertEqual(P.check_tree_clean().status, P.PASS)


class TheFlavourDevRelease(unittest.TestCase):
    """A flavour release is v<ver>-studio / -sales / -engineering on the dev repo, never a plain v<ver>."""

    def fake(self, tags, head="aaaa1111", ancestor=True, changed=()):
        def run(*cmd, **kw):
            if cmd[:2] == ("git", "rev-parse"):
                return mock.Mock(stdout=head + "\n", returncode=0)
            if cmd[:2] == ("git", "ls-remote"):
                lines = [f"{sha}\trefs/tags/{t}" for t, sha in tags.items()
                         if any(a == f"refs/tags/{t}" for a in cmd)]
                return mock.Mock(stdout="\n".join(lines), returncode=0)
            if cmd[:2] == ("git", "merge-base"):
                return mock.Mock(stdout="", returncode=0 if ancestor else 1)
            return mock.Mock(stdout="\n".join(changed), returncode=0)
        return mock.patch.object(P, "_run", side_effect=run)

    ALL = {"v2.0.1-studio": "aaaa1111", "v2.0.1-sales": "aaaa1111", "v2.0.1-engineering": "aaaa1111"}

    def test_the_plain_tag_check_still_fails_for_a_flavour_only_release(self):
        with self.fake(self.ALL):
            self.assertEqual(P.check_dev_tag("2.0.1").status, P.FAIL)

    def test_a_complete_set_of_flavour_tags_on_this_commit_passes(self):
        with self.fake(self.ALL):
            result, flavours = P.check_dev_release("2.0.1")
        self.assertEqual((result.status, flavours), (P.PASS, True))

    def test_a_missing_flavour_blocks_and_names_it(self):
        tags = {k: v for k, v in self.ALL.items() if not k.endswith("sales")}
        with self.fake(tags):
            result, flavours = P.check_dev_release("2.0.1")
        self.assertEqual((result.status, flavours), (P.FAIL, True))
        self.assertIn("sales", result.detail)
        self.assertIn("v2.0.1-sales", result.detail)

    def test_shipped_code_changed_since_one_flavours_build_blocks(self):
        tags = dict(self.ALL, **{"v2.0.1-studio": "bbbb2222"})
        with self.fake(tags, changed=["main_window.py"]):
            result, _ = P.check_dev_release("2.0.1")
        self.assertEqual(result.status, P.FAIL)
        self.assertIn("main_window.py", result.detail)

    def test_only_docs_tests_and_tools_since_the_flavour_builds_passes(self):
        tags = {k: "bbbb2222" for k in self.ALL}
        with self.fake(tags, changed=["docs/a.md", "tests/t.py", "devtools/promote_check.py"]):
            result, flavours = P.check_dev_release("2.0.1")
        self.assertEqual((result.status, flavours), (P.PASS, True))

    def test_a_publisher_change_since_the_flavour_builds_blocks(self):
        tags = {k: "bbbb2222" for k in self.ALL}
        with self.fake(tags, changed=["devtools/release_all.py"]):
            self.assertEqual(P.check_dev_release("2.0.1")[0].status, P.FAIL)

    def test_no_dev_tag_at_all_is_the_old_failure_not_a_flavour_one(self):
        with self.fake({}):
            result, flavours = P.check_dev_release("2.0.1")
        self.assertEqual((result.status, flavours), (P.FAIL, False))

    def test_a_plain_dev_tag_is_still_judged_the_old_way(self):
        with self.fake({"v2.0.1": "aaaa1111"}):
            result, flavours = P.check_dev_release("2.0.1")
        self.assertEqual((result.status, flavours), (P.PASS, False))

    def test_a_flavour_tag_counts_as_its_version_in_the_reuse_check(self):
        self.assertEqual(P._strip_flavour("v2.0.1-studio"), "v2.0.1")
        self.assertEqual(P._strip_flavour("v2.0.1"), "v2.0.1")
        self.assertEqual(P.check_version("2.0.1", ["v1.6.10", "v2.0.1"]).status, P.FAIL)

    def test_prod_tags_read_both_production_repos(self):
        seen = []
        def tags(repo):
            seen.append(repo)
            return {P.PROD_REPO: ["v1.6.10"], P.ORG_REPO: ["v2.0.0-studio", "v2.0.0-sales"]}[repo]
        with mock.patch.object(P, "_repo_tags", side_effect=tags):
            self.assertEqual(P.prod_tags(), ["v1.6.10", "v2.0.0"])
        self.assertEqual(set(seen), {"HitarthTrivedi/prism_gui", "AlphaKore5/prism_gui"})


class TheProductionPublisher(unittest.TestCase):
    def test_the_real_workflow_passes(self):
        self.assertEqual(P.check_prod_publish_workflow().status, P.PASS)

    def test_a_workflow_that_can_run_anywhere_fails(self):
        self.assertEqual(P.check_prod_publish_workflow("jobs:\n  publish:\n    runs-on: x\n").status, P.FAIL)

    def test_a_workflow_for_the_dev_repo_fails(self):
        text = "if: github.repository == 'AlphaKore5/prism_gui_dev'\n"
        self.assertEqual(P.check_prod_publish_workflow(text).status, P.FAIL)

    def test_a_workflow_that_passes_dev_fails_but_a_comment_about_it_does_not(self):
        base = "if: github.repository == 'AlphaKore5/prism_gui'\n"
        self.assertEqual(P.check_prod_publish_workflow(base + "args=(--dev --flavour x)\n").status, P.FAIL)
        self.assertEqual(P.check_prod_publish_workflow(base + "# never passes --dev\n").status, P.PASS)


class TheFlavourPlan(unittest.TestCase):
    def test_it_names_every_tag_the_bridge_and_who_acts(self):
        text = P.plan_flavours_text("2.0.1")
        for expected in ("v2.0.1-studio", "v2.0.1-sales", "v2.0.1-engineering", "AlphaKore5/prism_gui",
                         "--stage sign", "offline, human", "key u1", "needs your explicit OK",
                         "--repo HitarthTrivedi/prism_gui --no-mirror",
                         "check_as_old_client.py --expect-version 2.0.1", "make_latest = true on the LAST one only",
                         "publish-flavour-prod.yml"):
            self.assertIn(expected, text)
        self.assertNotIn("--dev", text)

    def test_the_run_prints_the_flavour_plan_only_for_a_flavour_release(self):
        def go(flavours):
            ok = P.Result(P.PASS, "x")
            out = []
            with mock.patch.object(P, "prod_tags", return_value=[]), \
                 mock.patch.object(P, "check_version", return_value=ok), \
                 mock.patch.object(P, "check_tree_clean", return_value=ok), \
                 mock.patch.object(P, "check_dev_release", return_value=(ok, flavours)), \
                 mock.patch.object(P, "check_engine_commit", return_value=ok), \
                 mock.patch.object(P, "check_channel_defaults", return_value=ok), \
                 mock.patch.object(P, "check_workflow_gate", return_value=ok), \
                 mock.patch.object(P, "check_prod_publish_workflow", return_value=ok) as pub, \
                 mock.patch.object(P, "check_licence_server", return_value=ok), \
                 mock.patch.object(P, "check_open_issues", return_value=ok), \
                 mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                P.main(["--skip-tests"])
            return "\n".join(out), pub.called
        text, checked = go(True)
        self.assertIn("FOR THE THREE FLAVOURS", text)
        self.assertTrue(checked)
        text, checked = go(False)
        self.assertNotIn("FOR THE THREE FLAVOURS", text)
        self.assertFalse(checked)


class TheReport(unittest.TestCase):
    def test_the_plan_names_the_version_and_who_must_act(self):
        text = P.plan_text("1.6.99")
        for expected in ("v1.6.99", "needs your explicit OK", "offline, human", "check_as_old_client.py --expect-version 1.6.99",
                         "Prism 1.6.99 is available", "rolls back to 1.6.10"):
            self.assertIn(expected, text)

    def test_nothing_in_the_plan_is_run_by_the_check(self):
        # The gate reads and tests; it never pushes, tags, signs, publishes or sets a version.
        # Checked on the commands it RUNS (every _run(...) call), not on mentions in lists or text.
        import re
        source = open(os.path.join(ROOT, "devtools", "promote_check.py"), encoding="utf-8").read()
        calls = re.findall(r"_run\(([^)]*)\)", source)
        self.assertTrue(calls)
        for call in calls:
            for forbidden in ('"push"', '"tag"', "release_all", "sign_manifest", '"release"', "UPDATE_SIGNING_KEY_HEX"):
                self.assertNotIn(forbidden, call, f"the gate must not run: {call}")
        self.assertNotIn("UPDATE_SIGNING_KEY_HEX", source)

    def test_exit_code_is_failure_when_anything_failed(self):
        failing = [P.Result(P.FAIL, "version", "x")]
        with mock.patch.object(P, "prod_tags", return_value=[]), \
             mock.patch.object(P, "check_version", return_value=failing[0]), \
             mock.patch.object(P, "check_tree_clean", return_value=P.Result(P.PASS, "a")), \
             mock.patch.object(P, "check_dev_tag", return_value=P.Result(P.PASS, "b")), \
             mock.patch.object(P, "check_engine_commit", return_value=P.Result(P.PASS, "c")), \
             mock.patch.object(P, "check_channel_defaults", return_value=P.Result(P.PASS, "d")), \
             mock.patch.object(P, "check_workflow_gate", return_value=P.Result(P.PASS, "e")), \
             mock.patch.object(P, "check_licence_server", return_value=P.Result(P.PASS, "f")), \
             mock.patch.object(P, "check_open_issues", return_value=P.Result(P.PASS, "g")), \
             mock.patch("builtins.print"):
            self.assertEqual(P.main(["--skip-tests"]), 1)


if __name__ == "__main__":
    unittest.main()
