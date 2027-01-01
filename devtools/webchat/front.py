"""The front door: enter a Prism key, get your own copy of Prism in the browser.

    python devtools/webchat/front.py

Each key has its own folder and its own running copy (server.py), so one
customer can never see another's mail. Copies keep checking mail after the
page is closed. This computer only (127.0.0.1), unless PRISM_WEB_HOST (or
Render) names a public address: then it needs PRISM_TEAM_PASSWORD, and the HTTPS
in front of it is the host's. See RENDER.md. With that password set, a key alone
opens WhatsApp; everything else is in beta testing and asks for the password too.
With DATABASE_URL everything is also kept in that database (store.py), so the site can move: MOVING.md.

shortcut: one beta password for everyone who tests, sessions are forgotten on restart when there is no database, and
there is one render queue; give each person a login of their own before customers use it.
"""
from __future__ import annotations

import atexit
import base64
import hashlib
import hmac
import http.client
import importlib.util
import ipaddress
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as _StdServer


class ThreadingHTTPServer(_StdServer):
    request_queue_size = 128      # the stdlib's 5 resets connections when a page asks for its ten files at once


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAX_BODY = 10 * 1024 * 1024
WA_BODY = 23 * 1024 * 1024              # a 16 MB file for WhatsApp, as it travels
PUBLIC = (os.environ.get("PRISM_WEB_HOST") or os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "").strip().lower()     # online at this address
TEAM = os.environ.get("PRISM_TEAM_PASSWORD", "")
# set by whatsapp.py, outreach.py and leadgen.py: one dashboard alone -> (plan feature, name, page)
ONLY = {"whatsapp": ("marketing", "WhatsApp", "/wa"), "outreach": ("email", "Email Outreach", "/mail"),
        "leads": ("leads", "Leads", "/leads"), "inquiries": ("inbox", "Email Inquiries", "/inquiries")}.get(os.environ.get("PRISM_WEB_ONLY", ""))

# the key's own rules, loaded on their own: importing the licensing package would read real settings
_spec = importlib.util.spec_from_file_location("keyformat", os.path.join(ROOT, "licensing", "keyformat.py"))
keyformat = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(keyformat)

LOGIN = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1, viewport-fit=cover">
<title>Prism</title><style>body{margin:0;box-sizing:border-box;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom);min-height:100dvh;display:grid;grid-template-columns:minmax(0,1fr);place-items:center;background:#EEEDEA;font:15px system-ui,sans-serif}
form{background:#fff;border:1px solid #E6E5E1;border-radius:18px;padding:28px;width:340px;max-width:calc(100vw - 32px);box-sizing:border-box}h2{margin:0 0 14px}
input,button{box-sizing:border-box;width:100%;font:inherit;font-size:16px;min-height:44px;padding:10px 12px;border-radius:10px;border:1px solid #D8D7D2;margin-top:10px}
button{background:#111110;color:#fff;cursor:pointer}p{color:#6B6A65;min-height:20px}#d button{background:#fff;color:#111110;text-align:left}</style>
<form><h2>Prism</h2><label for="k">Enter your Prism key</label><input id="k" type="password" autocomplete="off" required>
<button>Open Prism</button><p id="m" role="status"></p><div id="d"></div></form><script>
document.querySelector("form").onsubmit = e => { e.preventDefault(); login(); };
async function login(release) {
  const m = document.querySelector("#m"), d = document.querySelector("#d"); m.textContent = "Checking your key…"; d.replaceChildren();
  const r = await fetch("/login", { method: "POST", headers: { "X-Login": "1" }, body: JSON.stringify({ key: document.querySelector("#k").value, release }) });
  const out = await r.json();
  if (out.ok) return __NEXT__;
  m.textContent = out.text;
  const seats = (out.devices || []).filter(x => x.id != null);
  if (seats.length) d.append("Pick the computer you no longer use. Its place moves to this one.");
  for (const x of seats) {
    const b = document.createElement("button"); b.type = "button";
    b.textContent = (x.label || x.platform || "Unnamed computer") + (x.last_seen ? " · last used " + new Date(x.last_seen * 1000).toLocaleDateString() : "");
    b.onclick = () => login(x.id); d.append(b);
  }
}</script></html>""".replace("__NEXT__", 'location.pathname === "/" ? location.assign("/wa") : location.reload()' if TEAM and not ONLY else "location.reload()")

# in beta testing: a signed-in key sees this instead, until the beta password is given
BETA = {"/": "Prism Today", "/mail": "Email Outreach", "/leads": "Leads", "/inquiries": "Email Inquiries"}
LOCKED = LOGIN[:LOGIN.index("<form>")] + """<form><h2>__NAME__</h2><p>__NAME__ is in beta testing. WhatsApp is ready to use with your key.</p>
<button type="button" id="w">Open WhatsApp</button><label for="t" style="display:block;margin-top:22px">Beta password</label><input id="t" type="password" autocomplete="off" required>
<button>Open __NAME__</button><p id="m" role="status"></p><div id="d"><button type="button" id="o">Log out</button></div></form><script>
const $ = s => document.querySelector(s), post = (path, data) => fetch(path, { method: "POST", headers: { "X-Login": "1" }, body: JSON.stringify(data) });
$("#w").onclick = () => window.top.location.assign("/wa");
$("#o").onclick = async () => { await post("/logout", {}); window.top.location.assign("/"); };
$("form").onsubmit = async e => {
  e.preventDefault(); $("#m").textContent = "Checking the password…";
  try {
    const out = await (await post("/unlock", { password: $("#t").value })).json();
    if (out.ok) return location.reload();
    $("#m").textContent = out.text;
  } catch { $("#m").textContent = "That did not go through. Please try again."; }
};</script></html>"""


def released(path: str) -> bool:
    """What a key opens without the beta password: WhatsApp, and nothing not named here."""
    return path in ("/wa", "/logo.svg") or path.startswith(("/wa/", "/wa-static/", "/geist-")) and path != "/wa/local/leads_csv"


def visitor(headers, peer: str) -> str:
    """Who is knocking, so one person's wrong tries stop only them. On Render the address is the one its front
    writes in CF-Connecting-IP, which a visitor cannot set (X-Forwarded-For they can). Elsewhere it is the caller's."""
    address = ((headers.get("CF-Connecting-IP") if os.environ.get("RENDER") else "") or peer).strip()
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:                     # one line at home holds a whole /64: it counts as one visitor
        return str(ipaddress.ip_network((ip.packed[:8] + bytes(8), 64)))
    return str(ip)


def computer() -> str:
    return hashlib.sha256(("prism-web:" + PUBLIC).encode()).hexdigest()[:32]


def same_computer(name: str = "", path: str = "/etc/machine-id") -> None:
    """A host like Render starts us on a "new" computer at every restart, and each would take another seat of the key:
    the public address stands for the computer instead, or the name kept in the database, which moves with it."""
    if PUBLIC and sys.platform.startswith("linux"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(name or computer())


def locksmith(secret: str) -> str:
    """The words the owner chose, as the kind of key the passwords are locked with. A real key is used as it is."""
    try:
        if len(base64.urlsafe_b64decode(secret.encode())) == 32:
            return secret
    except ValueError:
        pass
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).decode()


def store_mod():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import store
    return store


class Front:
    def __init__(self, base: str, worker: list | None = None, store=None):
        self.base = base
        self.store = store
        self.moved = False              # another server has the site now
        self.spaces = os.path.join(base, "spaces")
        os.makedirs(self.spaces, exist_ok=True)
        self.worker = worker or [sys.executable, os.path.join(HERE, "server.py")]
        self.gate = secrets.token_urlsafe(24)
        chosen = os.environ.get("PRISM_CHAT_SECRET")
        self.secret = locksmith(chosen) if chosen else self._secret()
        self.copies: dict = {}          # space id -> (process, port)
        self.sessions: dict = store.logins() if store else {}      # mark of a cookie -> space id
        self.wrong: dict = {}           # visitor -> times of their refused passwords and keys
        self.guesses: dict = {}         # space id -> times of its wrong beta passwords
        self.lock = threading.Lock()
        atexit.register(self.close)
        if store:
            threading.Thread(target=self._keep, daemon=True).start()

    def mark(self, cookie: str) -> str:
        """What is kept of a cookie: useless to anyone who reads the database."""
        return hmac.new(self.secret.encode(), cookie.encode(), "sha256").hexdigest()

    def beta(self, cookie: str) -> str:
        """The second cookie, of a login that gave the beta password. It ends with that login, and when the password changes."""
        return hmac.new((self.secret + TEAM).encode(), ("beta " + cookie).encode(), "sha256").hexdigest()

    def unlock(self, space: str, typed: str) -> str:
        """Why not, or "" when the beta password is right. Ten wrong tries stop that key only."""
        with self.lock:
            tries = self.guesses[space] = [t for t in self.guesses.get(space, []) if time.time() - t < 600]
            if len(tries) >= 10:
                return "Too many wrong tries. Try again in ten minutes."
            if not hmac.compare_digest(typed.encode(), TEAM.encode()):
                tries.append(time.time())
                return "That password is wrong."
        return ""

    def _keep(self) -> None:
        """Copy what changed to the database, every few seconds, until another server takes the site."""
        while not self.moved:
            time.sleep(4)
            try:
                self.store.save()
            except store_mod().Moved:
                print("Another server has this site now. This one has saved and stopped.", flush=True)
                self.finish()
            except Exception as e:                              # noqa: BLE001 - the next round tries again
                print("Could not save to the database, trying again:", type(e).__name__, flush=True)

    def finish(self) -> None:
        """Stop every copy, then the last save."""
        with self.lock:
            first, self.moved = not self.moved, True
            self.close()
        if self.store and first:
            self.store.finish()

    def _secret(self) -> str:
        """Locks the mailbox passwords. On a real server set PRISM_CHAT_SECRET, so it is not beside the data."""
        path = os.path.join(self.base, "secret.key")
        if not os.path.exists(path):
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as f:
                f.write(base64.urlsafe_b64encode(os.urandom(32)))
        with open(path, "rb") as f:
            return f.read().decode()

    def start(self, space: str) -> int:
        if self.moved:
            raise RuntimeError("Prism is being updated. Reload in a minute.")
        running = self.copies.get(space)
        if running and running[0].poll() is None:
            return running[1]
        home = os.path.join(self.spaces, space)
        os.makedirs(home, exist_ok=True)
        env = dict({k: v for k, v in os.environ.items() if k not in ("PRISM_TEAM_PASSWORD", "DATABASE_URL")}, PRISM_CHAT_HOME=home, PRISM_CHAT_PORT="0", PRISM_CHAT_GATE=self.gate,
                   PRISM_CHAT_SECRET=self.secret, PRISM_CHAT_SHARED=self.base, PYTHONUNBUFFERED="1", PRISM_WEB_BETA="1" if TEAM and not ONLY else "")
        with open(os.path.join(home, "worker.log"), "a") as log:
            proc = subprocess.Popen(self.worker + ["--no-browser"], env=env, stdout=subprocess.PIPE, stderr=log, text=True)
        port = 0
        for line in proc.stdout:
            if "Prism chat is at" in line:
                port = int(line.split("127.0.0.1:")[1].split("/")[0])
                break
        if not port:
            raise RuntimeError(f"Prism could not start. See {home}/worker.log")
        threading.Thread(target=proc.stdout.read, daemon=True).start()      # or a chatty copy fills the pipe and stops
        self.copies[space] = (proc, port)
        return port

    def stop(self, space: str) -> None:
        running = self.copies.pop(space, None)
        if running:
            running[0].terminate()
            running[0].wait(timeout=10)

    def close(self) -> None:
        for space in list(self.copies):
            self.stop(space)

    def resume(self) -> None:
        """After a restart, every customer's mail checking carries on without them logging in."""
        for space in os.listdir(self.spaces):
            if os.path.exists(os.path.join(self.spaces, space, "active")):
                try:
                    self.start(space)
                except Exception as e:                          # noqa: BLE001
                    print(e, flush=True)

    def ask(self, port: int, method: str, path: str, body: bytes = b"", headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=300)
        try:
            conn.request(method, path, body=body, headers={**(headers or {}), "X-Gate": self.gate})
            res = conn.getresponse()
            return res.status, res.getheader("Content-Type", "text/plain"), res.read(), res.getheader("X-Tag", "")
        finally:
            conn.close()

    def tries(self, who: str) -> int:
        """This visitor's wrong tries in the last ten minutes. Call with the lock held."""
        now = time.time()
        recent = {v: [t for t in times if now - t < 600] for v, times in self.wrong.items()}
        self.wrong = {v: times for v, times in recent.items() if times}
        return len(self.wrong.get(who, ()))

    def missed(self, who: str) -> None:
        self.wrong.setdefault(who, []).append(time.time())

    def login(self, typed: str, release=None, who: str = "") -> tuple[str, dict]:
        """(cookie, {}) when the key is good, ("", {"text": why, "devices": seats to free}) when it is not.
        Ten wrong tries stop the visitor who made them, and nobody else."""
        key = keyformat.normalise(typed)
        if not keyformat.is_well_formed(key):
            return "", {"text": "That does not look like a Prism key. Please check it."}
        with self.lock:
            if self.tries(who) >= 10:
                return "", {"text": "Too many wrong keys. Try again in ten minutes."}
            space = hashlib.sha256(key.encode()).hexdigest()[:24]
            home = os.path.join(self.spaces, space)
            new = not os.path.exists(os.path.join(home, "active"))
            port = self.start(space)
            _status, _kind, raw, _tag = self.ask(port, "POST", "/activate", json.dumps({"key": key, "release": release}).encode())
            answer = json.loads(raw)
            if answer.get("ok") and ONLY and ONLY[0] not in answer.get("plan", []):
                answer = {"ok": False, "text": f"Your key works, but {ONLY[1]} is not in its plan. Ask us to add it."}
            if not answer.get("ok"):
                if answer.get("wrong"):                         # no internet or no free seat is not a guess at a key
                    self.missed(who)
                if new:                                        # nothing of anyone's was ever in it
                    self.stop(space)
                    shutil.rmtree(home, ignore_errors=True)
                return "", {"text": answer.get("text") or "That key did not work.", "devices": answer.get("devices") or []}
            open(os.path.join(home, "active"), "w").close()
            cookie = secrets.token_urlsafe(32)
            self.sessions[self.mark(cookie)] = space
            if self.store:
                try:
                    self.store.login(self.mark(cookie), space)
                except Exception as e:                          # noqa: BLE001 - logged in here all the same
                    print("Could not keep the login in the database:", type(e).__name__, flush=True)
            return cookie, {}


def handler(front: Front, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"} | ({PUBLIC} if PUBLIC else set())

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *a):                  # nothing typed is ever logged
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json", cookie: str | None = None, tag: str = "", name: str = "prism"):
            self.send_response(code)
            if tag:
                self.send_header("X-Tag", tag)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if cookie is not None:
                age = "" if cookie else "; Max-Age=0"
                self.send_header("Set-Cookie", f"{name}={cookie}; HttpOnly; SameSite=Strict; Path=/{"; Secure" if PUBLIC else ""}{age}")
            self.end_headers()
            self.wfile.write(body)

        def _cookie(self, name: str = "prism") -> str:
            found = SimpleCookie(self.headers.get("Cookie", "")).get(name)
            return found.value if found else ""

        def _open(self) -> bool:
            """May this login have this page or answer now?"""
            return not TEAM or released(self.path) or hmac.compare_digest(self._cookie("prism_beta").encode(), front.beta(self._cookie()).encode())

        def _forward(self, method: str, body: bytes = b""):
            space = front.sessions.get(front.mark(self._cookie()))
            if not space:
                return self._send(403, b"", "text/plain")
            if front.store:
                front.store.used = time.time()
            try:
                with front.lock:
                    copy = front.start(space)
            except RuntimeError as e:
                return self._send(503, str(e).encode(), "text/plain")
            keep = {k: v for k, v in self.headers.items() if k.lower() in ("x-prism", "x-kind", "x-filename", "content-type", "x-pick", "x-done")}
            keep["Host"] = f"127.0.0.1:{copy}"
            status, kind, answer, tag = front.ask(copy, method, self.path, body, keep)
            self._send(status, answer, kind, tag=tag)

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self._send(403, b"", "text/plain")
            if self.path in ("/", "/wa", "/mail", "/leads", "/inquiries") and front.mark(self._cookie()) not in front.sessions:       # an app on a phone opens straight at /wa
                page = LOGIN.replace("Open Prism", "Open " + ONLY[1]).replace("<h2>Prism</h2>", f"<h2>Prism {ONLY[1]}</h2>") if ONLY else LOGIN
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path == "/" and ONLY:                       # the one dashboard alone, no chat around it
                self.send_response(302); self.send_header("Location", ONLY[2]); self.send_header("Content-Length", "0"); self.end_headers()
                return
            if self.path == "/wa-static/icon-512.png":          # a phone fetches the home-screen icon without the login; it is only our logo
                with open(os.path.join(HERE, "wa-static", "icon-512.png"), "rb") as f:
                    return self._send(200, f.read(), "image/png")
            if not self._open():
                if self.path in BETA:
                    return self._send(200, LOCKED.replace("__NAME__", BETA[self.path]).encode(), "text/html; charset=utf-8")
                return self._send(403, b"", "text/plain")
            self._forward("GET")

        def do_POST(self):
            if self.headers.get("Host") not in hosts or self.path == "/activate":
                return self._send(403, b"", "text/plain")
            size = int(self.headers.get("Content-Length") or 0)
            if size > (WA_BODY if self.path.startswith("/wa/") else MAX_BODY):
                return self._send(200, json.dumps({"text": "That file is too big (10 MB at most).", "buttons": []}).encode())
            body = self.rfile.read(size)
            if self.path not in ("/login", "/logout", "/unlock"):
                if self.path == "/wa/local/leads_csv" and not self._open():
                    return self._send(200, json.dumps({"ok": False, "error": "Leads is in beta testing. Import a file instead."}).encode())
                return self._forward("POST", body) if self._open() else self._send(403, b"", "text/plain")
            if self.headers.get("X-Login") != "1":          # another website cannot add this header
                return self._send(403, b"", "text/plain")
            if self.path == "/logout":
                mark = front.mark(self._cookie())
                if front.sessions.pop(mark, None) and front.store:
                    front.store.logout(mark)
                return self._send(200, b"{}", cookie="")
            if self.path == "/unlock":
                space = front.sessions.get(front.mark(self._cookie()))
                if not space or not TEAM:
                    return self._send(403, b"", "text/plain")
                try:
                    typed = str(json.loads(body or b"{}").get("password") or "")[:200]
                except (ValueError, AttributeError):
                    typed = ""
                why = front.unlock(space, typed)
                return self._send(200, json.dumps({"ok": not why, "text": why}).encode(), cookie=None if why else front.beta(self._cookie()), name="prism_beta")
            try:
                asked = json.loads(body or b"{}")
                cookie, why = front.login(str(asked.get("key", ""))[:100], asked.get("release"), visitor(self.headers, self.client_address[0]))
            except Exception as e:                          # noqa: BLE001
                cookie, why = "", {"text": str(e)}
            self._send(200, json.dumps({"ok": bool(cookie), **why}).encode(), cookie=cookie or None)

    return Handler


def main() -> int:
    base = os.environ.get("PRISM_CHAT_HOME") or os.path.join(os.path.expanduser("~"), "PrismChat")
    if PUBLIC and len(TEAM) < 12:
        print("Not starting: online, PRISM_TEAM_PASSWORD must be set, 12 letters or more.", flush=True)
        return 1
    url, secret, store = os.environ.get("DATABASE_URL", ""), os.environ.get("PRISM_CHAT_SECRET", ""), None
    if url:
        if len(secret) < 20:
            print("Not starting: with DATABASE_URL, PRISM_CHAT_SECRET must be set, 20 letters or more. Keep a copy: without it the data cannot be read.", flush=True)
            return 1
        store = store_mod().Store(url, secret, base, computer())
        store.claim()
    same_computer(store.machine if store else "")
    front = Front(base, store=store)
    port = int(os.environ.get("PORT") or 10000) if PUBLIC else int(os.environ.get("PRISM_CHAT_PORT", "8765"))
    server = ThreadingHTTPServer(("0.0.0.0" if PUBLIC else "127.0.0.1", port), handler(front, port))
    front.resume()
    url = f"http://127.0.0.1:{port}/"
    print(f"Prism is at {url}   (data in {base})", flush=True)
    if not PUBLIC and "--no-browser" not in sys.argv:
        webbrowser.open(url)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))      # a new version: stop the copies cleanly
    try:
        server.serve_forever()
    finally:
        front.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
