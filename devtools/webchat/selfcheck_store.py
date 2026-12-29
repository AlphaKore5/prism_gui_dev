"""The database behind the website, and moving the site to another server with it.

    python devtools/webchat/selfcheck_store.py

Makes a PostgreSQL of its own in a temporary folder and removes it (needs PostgreSQL's initdb on this computer).
The licence server and mailbox are pretend. Nothing goes online.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SECRET = "a long sentence only the owner knows"


def files(base: str, space: str) -> dict:
    out = {}
    for folder, _d, names in os.walk(os.path.join(base, "spaces", space)):
        for n in names:
            full = os.path.join(folder, n)
            out[os.path.relpath(full, os.path.join(base, "spaces", space))] = open(full, "rb").read()
    return out


def small(url: str, tmp: str) -> None:
    """Saving and putting back, without any Prism running."""
    import psycopg
    import store
    one, two = os.path.join(tmp, "one"), os.path.join(tmp, "two")
    top = os.path.join(one, "spaces", "cust")
    os.makedirs(os.path.join(top, "Inquiries", "2026"))
    os.makedirs(os.path.join(one, "spaces", "refused"))
    open(os.path.join(one, "spaces", "refused", "x"), "w").write("a key that was never accepted")
    for name, text in {"active": "", "a.json": '{"n": 1}', "worker.log": "log", "Inquiries/2026/नमस्ते.txt": "नमस्ते"}.items():
        open(os.path.join(top, name), "w", encoding="utf-8").write(text)
    db = sqlite3.connect(os.path.join(top, "people.db"))
    db.execute("pragma journal_mode = wal"); db.execute("create table p (n)"); db.execute("insert into p values (1)"); db.commit()

    s = store.Store(url, SECRET, one, "computer-1")
    s.claim()
    assert s.save() == 4 and s.save() == 0, "the log and a refused key stay out"
    db.execute("insert into p values (2)"); db.commit()                   # only the -wal file changed
    assert s.save() == 1
    db.execute("insert into p values (3)")                                # half a write: not in the copy
    os.utime(os.path.join(top, "people.db")); s.save(); db.rollback()
    open(os.path.join(top, "a.json"), "w").write('{"n": 2}'); os.remove(os.path.join(top, "Inquiries/2026/नमस्ते.txt"))
    assert s.save() == 2
    with psycopg.connect(url) as raw:
        kept = raw.execute("select path, body from prism_web.files").fetchall()
        assert sorted(k[0] for k in kept) == ["a.json", "active", "people.db"] and not any(b'"n"' in bytes(b) or b"SQLite" in bytes(b) for _p, b in kept), "locked"
        raw.execute("select pg_terminate_backend(pid) from pg_stat_activity where pid <> pg_backend_pid() and datname = current_database()")
    open(os.path.join(top, "a.json"), "w").write('{"n": 3}')
    assert s.save() == 1, "a dropped connection is opened again"
    away = os.path.join(tmp, "away"); shutil.move(top, away); s.looked = 0
    assert s.save() == 0, "a folder that vanished is not a deletion"
    shutil.move(away, top)
    looked = s.looked = time.time() - store.BEAT - 1; s.used = 0; s.save()
    assert s.looked == looked, "nobody there: the database is left to sleep"
    s.used = time.time(); s.save(); assert s.looked > looked

    try:
        store.Store(url, "some other sentence, quite long", two)
        raise AssertionError("opened with the wrong secret")
    except SystemExit as e:
        assert "PRISM_CHAT_SECRET" in str(e)

    # another computer, while the first still runs: the first saves its last change and lets go
    os.makedirs(os.path.join(two, "spaces", "cust")); open(os.path.join(two, "spaces", "cust", "stale"), "w").write("old")
    n = store.Store(url, SECRET, two, "computer-2")
    assert n.machine == "computer-1", "the licence seat moves with the database"
    t = threading.Thread(target=n.claim); t.start(); time.sleep(1.5)
    assert t.is_alive(), "it waits for the first"
    open(os.path.join(top, "a.json"), "w").write('{"n": 4}')
    try:
        s.save(); raise AssertionError("not told")
    except store.Moved:
        s.finish()
    t.join(10); assert not t.is_alive()
    got = files(two, "cust")
    assert got["a.json"] == b'{"n": 4}' and "stale" not in got, got.keys()
    assert sqlite3.connect(os.path.join(two, "spaces", "cust", "people.db")).execute("select n from p").fetchall() == [(1,), (2,)]
    aside = [d for d in os.listdir(two) if d.startswith("older-")]
    assert os.path.exists(os.path.join(two, aside[0], "cust", "stale")), "what was here is kept aside"
    # the first cannot write any more
    open(os.path.join(top, "a.json"), "w").write("late")
    try:
        s.save(); raise AssertionError("an old server wrote")
    except store.Moved:
        pass
    # the same disk again after a crash: what it had not saved yet is newer, and wins
    open(os.path.join(two, "spaces", "cust", "a.json"), "w").write('{"n": 5}')
    n.db.close()
    with psycopg.connect(url) as raw:
        raw.execute("update prism_web.server set seen = now() - interval '5 minutes'")
    again = store.Store(url, SECRET, two); again.claim()
    assert files(two, "cust")["a.json"] == b'{"n": 5}' and again.save() == 1
    again.finish()
    print("saving, putting back and handing over: ok")


def site(url: str, tmp: str) -> None:
    """Two whole sites: a customer sets up on the first, and carries on at the second without logging in."""
    import front
    import store
    key = front.keyformat.generate()
    os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(key): ["inbox", "email", "marketing", "leads"]})
    os.environ["PRISM_CHAT_SECRET"] = SECRET
    os.environ["DATABASE_URL"] = "must-not-reach-a-customers-copy"
    worker = [sys.executable, os.path.join(HERE, "selfcheck_front.py"), "worker"]

    def opened(base):
        s = store.Store(url, SECRET, base); s.claim()
        door = front.Front(base, worker=worker, store=s)
        srv = front.ThreadingHTTPServer(("127.0.0.1", 0), None)
        srv.RequestHandlerClass = front.handler(door, srv.server_port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return door, srv

    def web(srv, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=100)
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        return res.status, dict(res.getheaders()), res.read()

    def token(srv, cookie):
        return {"Cookie": cookie, "X-Prism": re.search(r'TOKEN = "([^"]+)"', web(srv, "GET", "/", Cookie=cookie)[2].decode()).group(1)}

    old, old_srv = opened(os.path.join(tmp, "render-1"))
    new = None
    try:
        _s, h, raw = web(old_srv, "POST", "/login", json.dumps({"key": key}), **{"X-Login": "1"})
        assert json.loads(raw)["ok"], raw
        cookie = h["Set-Cookie"].split(";")[0]
        web(old_srv, "POST", "/form", json.dumps({"name": "mail", "values": {"address": "s@aarav.example", "password": "sup3r-secret", "imap": "", "smtp": ""}}), **token(old_srv, cookie))
        new, new_srv = opened(os.path.join(tmp, "render-2"))               # another account, the old one still on
        assert old.moved and not old.copies and web(old_srv, "GET", "/", Cookie=cookie)[0] == 503, "the old one has stepped aside"
        new.resume(); assert len(new.copies) == 1, "daily work carries on by itself"
        said = json.loads(web(new_srv, "POST", "/do", json.dumps({"do": "view", "args": {"name": "settings"}}), **token(new_srv, cookie))[2])
        assert "s@aarav.example" in said["text"], said
        cfg = [v for k, v in files(new.base, os.listdir(new.spaces)[0]).items() if b"enc:" in v]
        assert cfg and not any(b"sup3r-secret" in v for v in files(new.base, os.listdir(new.spaces)[0]).values())
        web(new_srv, "POST", "/logout", "{}", Cookie=cookie, **{"X-Login": "1"})
        assert not new.store.logins(), "logged out everywhere"
        print("kept for one customer:", ", ".join(sorted(p for _s, p in new.store.known)))
        print("a customer moved to another server without logging in: ok")
    finally:
        old.finish()
        if new:
            new.finish()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if not shutil.which("initdb"):
        print("SKIPPED: PostgreSQL is not installed on this computer")
        return
    tmp = tempfile.mkdtemp(prefix="prism-store-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    pg = os.path.join(tmp, "pg")
    subprocess.run(["initdb", "-D", pg, "-U", "prism", "-A", "trust", "-E", "UTF8", "--locale=C"], check=True, stdout=subprocess.DEVNULL)
    server = subprocess.Popen(["postgres", "-D", pg, "-p", str(port), "-h", "127.0.0.1", "-k", ""], stderr=open(os.path.join(tmp, "pg.log"), "w"), env={**os.environ, "LC_ALL": "C"})
    try:
        import psycopg
        for _ in range(50):
            try:
                with psycopg.connect(f"postgresql://prism@127.0.0.1:{port}/postgres", autocommit=True) as db:
                    db.execute("create database a"); db.execute("create database b")
                break
            except psycopg.OperationalError:
                time.sleep(0.2)
        else:
            raise RuntimeError(open(os.path.join(tmp, "pg.log")).read())
        small(f"postgresql://prism@127.0.0.1:{port}/a", os.path.join(tmp, "small"))
        site(f"postgresql://prism@127.0.0.1:{port}/b", os.path.join(tmp, "site"))
        print("ALL CHECKS PASSED")
    finally:
        server.send_signal(signal.SIGINT); server.wait(20)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
