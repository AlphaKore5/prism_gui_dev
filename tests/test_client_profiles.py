"""One intern, several clients (client_profiles.py): each client keeps its own folder, key and files."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import client_profiles as P
import licensing
from licensing import secretstore, store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "PRSM-11111-11111-11111-1111K"


class Ring:
    """A password store that lives in a dict."""
    def __init__(self):
        self.d = {}

    def set_password(self, service, account, key):
        self.d[account] = key

    def get_password(self, service, account):
        return self.d.get(account)

    def delete_password(self, service, account):
        del self.d[account]


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.ring = Ring()
        self.sent = []
        for p in (mock.patch.object(P, "_base", self.base), mock.patch.object(P, "_client", {}), mock.patch.object(P, "leaving", False),
                  mock.patch.object(secretstore, "_keyring", lambda: self.ring),
                  mock.patch.object(licensing, "device_fingerprint", lambda: "f" * 16),
                  mock.patch.object(licensing.client, "call", self.call),
                  mock.patch.object(licensing.client, "activate", self.activate),
                  mock.patch.object(licensing.client, "deactivate", lambda *a, **k: self.sent.append(("release", a[0]))),
                  mock.patch.object(licensing.token, "verify", lambda tok, **k: {"cust": tok})):
            p.start()
            self.addCleanup(p.stop)

    def call(self, endpoint, body, **_):
        self.sent.append((endpoint, body["key"]))
        return {"intern_id": "int_1", "name": "Ravi"}

    def activate(self, key, fp, **kw):
        self.sent.append(("activate", kw["intern_key"]))
        return {"token": self.customer, "license_id": "lic_" + self.customer}

    def add(self, customer, name=""):
        self.customer = customer
        return P.add(KEY, name)

    def test_an_ordinary_prism_is_untouched(self):
        self.assertEqual((P.signed_in(), P.clients(), P.current(), P.files_dir(), P.key_account()), (False, [], {}, "", ""))
        self.assertEqual(P.enter(["main.py", "--client", "aaaaaaaaaaaa"]), {})
        secretstore.store_key("plain")
        self.assertEqual(self.ring.d, {"licence-key": "plain"})

    def test_two_clients_keep_their_own_key_and_folder_and_the_normal_key_survives(self):
        secretstore.store_key("the normal key")
        P.sign_in(KEY)
        a, b = self.add("Asha Steel"), self.add("Bharat: Panels / Co.")
        self.assertEqual([c["name"] for c in P.clients()], ["Asha Steel", "Bharat: Panels / Co."])
        self.assertEqual(b["folder"], "Bharat Panels Co")
        self.assertEqual(self.ring.d["licence-key"], "the normal key")
        self.assertEqual(len(self.ring.d), 4)
        self.assertEqual(store.load(os.path.join(P._home(a["id"]), ".prism"))["token"], "Asha Steel")
        self.assertEqual([s[1] for s in self.sent if s[0] == "activate"], [licensing.keyformat.normalise(KEY)] * 2)
        with mock.patch.object(P, "_client", a):
            self.assertEqual(secretstore.fetch_key(), licensing.keyformat.normalise(KEY))
            self.assertTrue(P.files_dir().endswith(os.path.join("Prism Clients", "Asha Steel")))
        text = open(os.path.join(self.base, ".prism", "interns.json"), encoding="utf-8").read()
        self.assertNotIn(licensing.keyformat.normalise(KEY), text)      # no key in the file when there is a password store

    def test_adding_a_client_twice_keeps_one_tile_and_two_same_names_get_two_folders(self):
        P.sign_in(KEY)
        first = self.add("Asha")
        self.assertEqual(self.add("Asha")["id"], first["id"])
        self.assertEqual(self.add("Other", "Asha")["folder"], "Asha 2")
        self.assertEqual(len(P.clients()), 2)

    def test_removing_a_client_takes_only_theirs(self):
        P.sign_in(KEY)
        a, b = self.add("A"), self.add("B")
        P.remove(a["id"])
        self.assertFalse(os.path.exists(P._home(a["id"])))
        self.assertTrue(os.path.isdir(P._home(b["id"])))
        self.assertIn(("release", "lic_A"), self.sent)
        self.assertNotIn(P._slot(a["id"]), self.ring.d)
        with self.assertRaises(ValueError):
            P.sign_out()
        P.remove(b["id"])
        P.sign_out()
        self.assertFalse(P.signed_in())
        self.assertEqual(self.ring.d, {})

    def test_a_folder_that_cannot_be_deleted_keeps_the_client_on_the_list(self):
        P.sign_in(KEY)
        a = self.add("A")
        with mock.patch.object(P.shutil, "rmtree", side_effect=PermissionError("in use")), self.assertRaises(OSError):
            P.remove(a["id"])
        self.assertEqual(len(P.clients()), 1)

    def test_a_client_is_never_reactivated_without_the_intern_key(self):
        P.sign_in(KEY)
        a = self.add("A")
        self.sent.clear()
        with mock.patch.object(P, "_client", a), mock.patch.object(licensing, "_apply", lambda *x, **k: "state"):
            licensing.activate(KEY)
            self.assertEqual(self.sent, [("activate", licensing.keyformat.normalise(KEY))])
            self.ring.d.pop("intern-key:int_1")
            with self.assertRaises(licensing.ServerError):
                licensing.activate(KEY)
        self.assertEqual(len(self.sent), 1)

    def test_stopped_is_told_and_no_internet_is_not(self):
        P.sign_in(KEY)
        for error, said in ((licensing.ServerError("INTERN_STOPPED", "stopped"), "stopped"), (licensing.Unreachable("x"), "")):
            with mock.patch.object(licensing.client, "call", side_effect=error):
                self.assertEqual(P.still_allowed(), said)

    def test_a_new_process_opens_only_a_listed_client_before_anything_reads_home(self):
        P.sign_in(KEY)
        a = self.add("A")
        code = ("import sys, json; sys.path.insert(0, %r)\nimport os, channel, client_profiles\nclient_profiles.enter(sys.argv)\n"
                "import core_bridge, paths, licensing.secretstore as s\n"
                "print(json.dumps([os.path.expanduser('~'), core_bridge.config.CONFIG_PATH, paths.user_dir(), s._slot('')]))" % ROOT)
        env = {**os.environ, "HOME": self.base, "USERPROFILE": self.base}
        def run(client):
            out = subprocess.run([sys.executable, "-c", code, "--client", client], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr[-500:])
            return json.loads(out.stdout.strip().splitlines()[-1])
        home = P._home(a["id"])
        self.assertEqual(run(a["id"]), [home, os.path.join(home, ".prism", "config.json"), os.path.join(home, ".prism"), P._slot(a["id"])])
        again = code.replace("client_profiles.enter(sys.argv)\n", "client_profiles.enter(sys.argv); client_profiles.enter(sys.argv)\n")
        out = subprocess.run([sys.executable, "-c", again + "\nprint(client_profiles._base)", "--client", a["id"]], env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip().splitlines()[-1], self.base)       # twice is the same as once
        for bad in ("bbbbbbbbbbbb", "../../x"):
            self.assertEqual(run(bad)[0], self.base)


if __name__ == "__main__":
    unittest.main()
