"""The two flavour publishing workflows: dev (publish-flavour.yml) and production
(publish-flavour-prod.yml). Each runs on its own repository only, the production one never
passes --dev (so release_all.py signs with u1 and refuses the dev repository), the dev one
always does, neither can hold a signing key, and inputs reach the script through the
environment, never pasted into the shell."""
import os
import re
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(ROOT, ".github", "workflows")


def load(name):
    with open(os.path.join(WF, name), encoding="utf-8") as f:
        text = f.read()
    return yaml.safe_load(text), text


def code(text):
    return re.sub(r"(?m)^\s*#.*$", "", text)


class Both(unittest.TestCase):
    NAMES = ("publish-flavour.yml", "publish-flavour-prod.yml")

    def test_only_a_manual_run_starts_them_and_one_job_does_the_work(self):
        for n in self.NAMES:
            doc, _ = load(n)
            self.assertEqual(list(doc[True]), ["workflow_dispatch"], n)
            self.assertEqual(list(doc["jobs"]), ["publish"], n)

    def test_no_signing_key_or_licence_secret_is_reachable(self):
        for n in self.NAMES:
            _, text = load(n)
            for forbidden in ("UPDATE_SIGNING_KEY", "secrets.", "ADMIN_TOKEN", "sign_manifest"):
                self.assertNotIn(forbidden, code(text), (n, forbidden))

    def test_inputs_reach_the_script_only_through_the_environment(self):
        for n in self.NAMES:
            doc, _ = load(n)
            for step in doc["jobs"]["publish"]["steps"]:
                self.assertNotIn("${{", str(step.get("run", "")), n)


class Dev(unittest.TestCase):
    def test_runs_on_the_dev_repository_only_and_always_passes_dev(self):
        doc, text = load("publish-flavour.yml")
        self.assertEqual(doc["jobs"]["publish"]["if"], "github.repository == 'AlphaKore5/prism_gui_dev'")
        self.assertIn('--dev --flavour "$FLAVOUR"', text)


class Production(unittest.TestCase):
    def test_runs_on_the_organisation_repository_only(self):
        doc, _ = load("publish-flavour-prod.yml")
        self.assertEqual(doc["jobs"]["publish"]["if"], "github.repository == 'AlphaKore5/prism_gui'")

    def test_never_passes_dev(self):
        _, text = load("publish-flavour-prod.yml")
        self.assertNotIn("--dev", code(text))
        self.assertIn('--flavour "$FLAVOUR"', text)

    def test_offers_the_same_stages_and_flavours_as_the_dev_one(self):
        prod, _ = load("publish-flavour-prod.yml")
        dev, _ = load("publish-flavour.yml")
        self.assertEqual(prod[True]["workflow_dispatch"]["inputs"], dev[True]["workflow_dispatch"]["inputs"])

    def test_its_own_concurrency_group_per_tag(self):
        doc, _ = load("publish-flavour-prod.yml")
        self.assertIn("inputs.tag", doc["concurrency"]["group"])
        self.assertFalse(doc["concurrency"]["cancel-in-progress"])

    def test_the_script_it_calls_accepts_exactly_that_command(self):
        """The workflow's arguments, run through release_all's real parser: a flavour tag, no
        --dev -> organisation repo, u1."""
        import sys
        sys.path.insert(0, os.path.join(ROOT, "devtools"))
        sys.path.insert(0, ROOT)
        import release_all as R
        from unittest import mock
        sha = "a" * 40
        with mock.patch.object(R, "create_flavour_release") as create:
            rc = R.main(["--work-dir", tempfile.mkdtemp(), "v2.0.1-studio", "1",
                         "--flavour", "studio", "--target", sha, "--stage", "open", "--only", "windows-x64"])
        self.assertEqual(rc, 0)
        self.assertEqual(create.call_args.args[0], "AlphaKore5/prism_gui")


if __name__ == "__main__":
    unittest.main()
