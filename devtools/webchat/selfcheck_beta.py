"""A key alone opens WhatsApp; every other part asks for the beta password, on the server and not only on the page.

    python devtools/webchat/selfcheck_beta.py [folder for screenshots]

The licence server is pretend and WhatsApp shows its sample data. Nothing goes online.
"""
import http.client
import json
import os
import re
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if sys.argv[1:2] == ["worker"]:
    import selfcheck_front
    selfcheck_front.fake_worker()
    sys.exit()

PASSWORD = "only-for-testers"
os.environ.update(PRISM_TEAM_PASSWORD=PASSWORD, PRISM_WHATSAPP_DEMO="1")
base = os.environ["PRISM_CHAT_HOME"] = os.environ["HOME"] = tempfile.mkdtemp(prefix="prism-beta-check-")
import front                                                                       # noqa: E402
from playwright.sync_api import sync_playwright                                    # noqa: E402

KEY, OTHER = front.keyformat.generate(), front.keyformat.generate()
os.environ["FAKE_KEYS"] = json.dumps({front.keyformat.normalise(k): ["inbox", "email", "marketing", "leads", "reel"] for k in (KEY, OTHER)})
PAGES = ("/", "/mail", "/leads", "/inquiries")


def main() -> None:
    door = front.Front(base, worker=[sys.executable, os.path.abspath(__file__), "worker"])
    srv = front.ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = srv.server_port
    srv.RequestHandlerClass = front.handler(door, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def web(method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=100)
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        res = conn.getresponse()
        return res.status, res.getheader("Set-Cookie", "").split(";")[0], res.read().decode("utf-8", "replace")

    def sign_in(key):
        _s, cookie, raw = web("POST", "/login", {"key": key}, **{"X-Login": "1"})
        assert json.loads(raw)["ok"], raw
        return cookie

    def unlock(cookie, word):
        _s, beta, raw = web("POST", "/unlock", {"password": word}, Cookie=cookie, **{"X-Login": "1"})
        return beta, json.loads(raw)

    try:
        first = web("GET", "/")[2]
        assert "Enter your Prism key" in first and "password</label>" not in first, "only the key is asked"
        assert web("POST", "/unlock", {"password": PASSWORD}, **{"X-Login": "1"})[0] == 403, "the password is no way in without a key"
        a, b = sign_in(KEY), sign_in(OTHER)

        # the key alone: WhatsApp works, and its page's own token opens nothing else
        page = web("GET", "/wa", Cookie=a)[2]
        me = {"Cookie": a, "X-Prism": re.search(r'TOKEN = "([^"]+)"', page).group(1)}
        assert web("GET", "/wa-static/core.js", Cookie=a)[0] == 200
        assert json.loads(web("POST", "/wa/campaigns/list", {}, **me)[2])["ok"]
        for path in PAGES:
            seen = web("GET", path, Cookie=a)[2]
            assert "Beta password" in seen and "TOKEN" not in seen, path
        for path in ("/text", "/do", "/form", "/tick", "/upload", "/work", "/mail/home", "/leads/open", "/inquiries/open", "/screen/open", "/anything"):
            assert web("POST", path, {"text": "hi"}, **me)[0] == 403, path
        for path in ("/doc/x", "/screen", "/screen/events", "/leads/img/1", "/mail?x", "//mail", "/wa/../mail"):
            status, _c, seen = web("GET", path, Cookie=a)
            assert status in (403, 404) or "Beta password" in seen, path
        assert "beta testing" in web("POST", "/wa/local/leads_csv", {"who": "all"}, **me)[2], "Leads is not read through WhatsApp"

        # the password opens the rest, for this login only
        assert unlock(a, "wrong") == ("", {"ok": False, "text": "That password is wrong."})
        beta, out = unlock(a, PASSWORD)
        assert out["ok"] and beta.startswith("prism_beta=")
        full = f"{a}; {beta}"
        for path in PAGES:
            assert "TOKEN" in web("GET", path, Cookie=full)[2], path
        assert web("POST", "/work", {}, **{**me, "Cookie": full})[0] == 200
        assert "Beta password" in web("GET", "/", Cookie=f"{b}; {beta}")[2], "not for another login"
        for _ in range(10):
            unlock(b, "guess")
        assert "Too many" in unlock(b, PASSWORD)[1]["text"] and unlock(a, PASSWORD)[1]["ok"], "guessing stops only the one who guesses"
        front.TEAM = "a-new-password"
        assert "Beta password" in web("GET", "/", Cookie=full)[2] and "TOKEN" in web("GET", "/wa", Cookie=full)[2], "a new password locks the beta, not WhatsApp"
        front.TEAM = PASSWORD
        web("POST", "/logout", {}, Cookie=a, **{"X-Login": "1"})
        assert "Enter your Prism key" in web("GET", "/", Cookie=full)[2] and web("POST", "/wa/campaigns/list", {}, **me)[0] == 403

        # as a person does it, on a computer and on a phone
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Exception:
                browser = p.chromium.launch()
            for width, height in ((1280, 860), (375, 812)):
                view = browser.new_context(viewport={"width": width, "height": height}).new_page()
                errors: list = []
                view.on("pageerror", lambda e: errors.append(str(e)))
                shot = lambda name: sys.argv[1:] and view.screenshot(path=os.path.join(sys.argv[1], f"{name}_{width}.png"))
                view.goto(f"http://127.0.0.1:{port}/")
                view.fill("#k", KEY); view.get_by_role("button", name="Open Prism").click()
                view.wait_for_url("**/wa*"); view.locator(".crow").first.wait_for(timeout=30000); shot("whatsapp")
                view.locator("#back").click(); view.locator("#t").wait_for(); shot("locked")
                assert view.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
                view.fill("#t", "nope"); view.keyboard.press("Enter"); view.get_by_text("That password is wrong.").wait_for()
                view.fill("#t", PASSWORD); view.keyboard.press("Enter"); view.locator("#box").wait_for(); shot("open")
                assert not errors, errors
            browser.close()
        print("ALL CHECKS PASSED", flush=True)
    finally:
        door.close()
        srv.shutdown()


if __name__ == "__main__":
    main()
