"""The front door with two customers: separate copies, plan locks, locked passwords, a real reel.

    python devtools/webchat/selfcheck_front.py

The licence server, AI, mailbox and WhatsApp are pretend; the reel is really made (needs FFmpeg).
Nothing goes online. It runs in a temporary folder.
"""
from __future__ import annotations

import glob
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def fake_worker() -> None:
    """server.py with pretend outsides. Runs as each customer's copy."""
    import server
    keys, real_make = json.loads(os.environ["FAKE_KEYS"]), server.make_chat

    def make(home):
        app, chat = real_make(home)
        import core_bridge as CB
        import licensing
        plan_file = os.path.join(home, "plan.json")

        def state():
            from licensing.status import LicenseState
            found = json.load(open(plan_file)) if os.path.exists(plan_file) else None
            if not found:
                return LicenseState()
            return LicenseState(status="valid", plan="test", customer="Aarav Precision", features=frozenset(found),
                                license_id="lic", license_ends=int(time.time()) + 10**7, token_expires=int(time.time()) + 10**7)

        def activate(key):
            if keys.get(key) == ["full"]:                                      # every seat taken until one is released
                raise licensing.ServerError("SEAT_LIMIT_REACHED", "Every seat is in use.", {"devices": [{"id": 7, "label": "Old laptop"}]})
            if key not in keys:
                raise licensing.ServerError("INVALID_KEY", "unknown key")
            json.dump(keys[key], open(plan_file, "w"))
            return state()

        licensing.state, licensing.activate, licensing.reload = state, activate, state
        licensing.refresh = lambda blocking=False: state()
        def release_device(key, device_id):
            assert device_id == 7
            keys[key] = ["marketing"]

        licensing.release_device = release_device
        licensing.has = lambda f: state().has(f)
        Authorization = licensing.Authorization                            # no licence server in this check
        licensing.authorize = lambda feature="core", action="run": Authorization(allowed=state().has(feature) or feature == "core")
        CB.get_inbox().discover = lambda a, p, host="": ({"address": a, "password": p, "host": "imap.example", "port": 993}, "")
        CB.mailer.verify = lambda cfg: ""
        spec = {"fps": 30, "scenes": [{"type": "statement", "seconds": 3, "lines": ["New brackets", "in stock"]},
                                      {"type": "endcard", "seconds": 3, "name": "Aarav", "tagline_lines": ["call", "today"],
                                       "contact": "aarav.example"}]}
        CB.ai_client.chat = lambda role, prompt, **kw: json.dumps(spec) if "OUTPUT FORMAT" in prompt else "A post. #new"
        answers = {"templates/list": {"templates": [{"name": "offer", "status": "APPROVED", "components": []}]},
                   "campaigns/create": {"campaign_id": "c1"},
                   "campaigns/preflight": {"preflight": {"ok": True, "recipients": 7, "cost": {"total": 6.2}}},
                   "campaigns/launch": {}}
        chat._wa = lambda route, **data: answers[route]
        return app, chat

    server.make_chat = make
    sys.exit(server.main())


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    import front
    sales, studio = front.keyformat.generate(), front.keyformat.generate()
    full = front.keyformat.generate()
    os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(sales): ["inbox", "email", "marketing", "leads"],
                                          front.keyformat.normalise(studio): ["reel"],
                                          front.keyformat.normalise(full): ["full"]})
    base = tempfile.mkdtemp(prefix="prism-front-check-")
    door = front.Front(base, worker=[sys.executable, os.path.abspath(__file__), "worker"])
    server = front.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = server.server_port
    server.RequestHandlerClass = front.handler(door, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def web(method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=200)
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        return res.status, dict(res.getheaders()), res.read()

    def login(key):
        status, headers, raw = web("POST", "/login", json.dumps({"key": key}), **{"X-Login": "1"})
        cookie = headers.get("Set-Cookie", "").split(";")[0]
        token = ""
        if cookie:
            page = web("GET", "/", Cookie=cookie)[2].decode()
            token = re.search(r'TOKEN = "([^"]+)"', page).group(1)
        return json.loads(raw), {"Cookie": cookie, "X-Prism": token}, raw

    def do(who, path, body):
        status, _h, raw = web("POST", path, json.dumps(body), **who)
        assert status == 200, (path, status)
        return json.loads(raw)

    try:
        # wrong tries stop the one who makes them, not the whole team
        team, front.TEAM = front.TEAM, "the team password"
        try:
            for _ in range(10):
                assert "wrong" in door.login("x", team="no", who="203.0.113.9")[1]["text"]
            assert "Too many" in door.login("x", team=front.TEAM, who="203.0.113.9")[1]["text"]
            assert "Prism key" in door.login("x", team=front.TEAM, who="198.51.100.4")[1]["text"], "a teammate still gets in"
        finally:
            front.TEAM = team
            door.wrong.clear()
        said = {"CF-Connecting-IP": "203.0.113.9"}
        render = os.environ.pop("RENDER", None)
        assert front.visitor(said, "10.0.0.1") == "10.0.0.1", "off Render the header is only words"
        os.environ["RENDER"] = "true"
        assert front.visitor(said, "10.0.0.1") == "203.0.113.9"
        assert front.visitor({}, "2001:db8::1") == front.visitor({}, "2001:db8::2") != front.visitor({}, "2001:db9::1")
        os.environ.pop("RENDER")
        if render:
            os.environ["RENDER"] = render

        assert b"Enter your Prism key" in web("GET", "/")[2]
        assert web("POST", "/text", "{}")[0] == 403, "no login, no Prism"
        assert not login("hello")[0]["ok"], "a typo is refused"
        assert not login(front.keyformat.generate())[0]["ok"] and not os.listdir(door.spaces), "an unknown key leaves nothing"
        # every seat taken: the old computers are offered, and picking one lets this one in
        out = login(full)[0]
        assert not out["ok"] and out["devices"][0]["label"] == "Old laptop" and sum(map(len, door.wrong.values())) == 1, "no free seat is not a wrong key"
        cookie, _why = door.login(full, 7)
        assert cookie
        door.stop(door.sessions.pop(door.mark(cookie)))
        import shutil
        shutil.rmtree(door.spaces); os.makedirs(door.spaces)

        out, a, _ = login(sales)
        assert out["ok"]
        out, b, _ = login(studio)
        assert out["ok"] and len(os.listdir(door.spaces)) == 2

        # the plan
        assert "not in your plan" in do(a, "/text", {"text": "make a reel about our new brackets offer"})["text"]
        assert "not in your plan" in do(b, "/text", {"text": "any enquiries?"})["text"]
        assert "not in your plan" in do(b, "/do", {"do": "broadcast"})["text"]

        # separate copies, and the password is locked on disk
        do(a, "/form", {"name": "mail", "values": {"address": "s@aarav.example", "password": "sup3r-secret", "imap": "", "smtp": ""}})
        assert "s@aarav.example" in do(a, "/do", {"do": "view", "args": {"name": "settings"}})["text"]
        assert "s@aarav.example" not in do(b, "/do", {"do": "view", "args": {"name": "settings"}})["text"]
        files = [p for p in glob.glob(base + "/**", recursive=True, include_hidden=True) if os.path.isfile(p)]
        assert any(b"enc:" in open(p, "rb").read() for p in files)
        assert not any(b"sup3r-secret" in open(p, "rb").read() for p in files), "password found in plain text"
        assert web("POST", "/do", "{}", Cookie=a["Cookie"], **{"X-Prism": b["X-Prism"]})[0] == 403

        # WhatsApp broadcast waits for a yes
        r = do(a, "/text", {"text": "send a broadcast"})
        r = do(a, "/do", r["buttons"][0])
        assert "7 people" in r["text"]
        assert "started" in do(a, "/text", {"text": "yes"})["text"]

        # a real reel
        r = do(b, "/text", {"text": "make a reel about our new brackets offer"})
        assert "New brackets" in r["text"], r
        do(b, "/text", {"text": "yes"})
        for _ in range(600):
            r = do(b, "/do", {"do": "reel_ready"})
            if not r["text"].startswith("Still"):
                break
            time.sleep(0.5)
        assert r.get("file"), r
        status, headers, video = web("GET", r["file"], Cookie=b["Cookie"])
        assert status == 200 and headers["Content-Type"] == "video/mp4" and video[4:8] == b"ftyp"
        assert web("GET", r["file"], Cookie=a["Cookie"])[0] == 404, "another customer cannot fetch it"
        print(f"reel: 6 seconds of video. {r['text']} {len(video) // 1024} KB")

        if os.name != "nt":
            for space, (proc, _p) in door.copies.items():
                kb = subprocess.run(["ps", "-o", "rss=", "-p", str(proc.pid)], capture_output=True, text=True).stdout.strip()
                print(f"memory for one customer: {int(kb) // 1024} MB")

        # a phone fetches the home-screen icon signed out, and nothing else
        assert web("GET", "/wa-static/icon-512.png")[1]["Content-Type"] == "image/png"
        assert web("GET", "/wa-static/core.js")[0] == 403

        # after a restart the copies come back on their own, and logout ends the session
        door.close()
        door.resume()
        assert len(door.copies) == 2
        web("POST", "/logout", "{}", Cookie=a["Cookie"], **{"X-Login": "1"})
        assert web("POST", "/do", "{}", **a)[0] == 403
        print("ALL CHECKS PASSED")
    finally:
        door.close()
        server.shutdown()


if __name__ == "__main__":
    fake_worker() if sys.argv[1:2] == ["worker"] else main()
