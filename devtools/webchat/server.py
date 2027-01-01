"""Prism Sales in the browser: the chat, and the real desktop screens (screen.py).

    python devtools/webchat/server.py

Everything is kept in ~/PrismChat (PRISM_CHAT_HOME to change it), never in your
real Prism settings. It answers only this computer (127.0.0.1).
"""
from __future__ import annotations

import hashlib
import html
import importlib
import json
import logging
import os
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as _StdServer
from urllib.parse import parse_qs, unquote, urlsplit


class ThreadingHTTPServer(_StdServer):
    request_queue_size = 128      # the stdlib's 5 resets connections when a page asks for its ten files at once


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAX_BODY = 10 * 1024 * 1024
WA_BODY = 23 * 1024 * 1024              # a 16 MB file for WhatsApp, as it travels
ASSETS = {"/logo.svg": ("prism-logo.svg", "image/svg+xml")}
TYPES = {".pdf": "application/pdf", ".mp4": "video/mp4", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
DASHBOARDS = {"inquiries": "inbox", "outreach": "email", "leads": "leads", "whatsapp": "marketing"}
LOCK = threading.Lock()                 # one thing at a time: a request, or the mail check
NEWS: list = []                         # what the mail check found, waiting for the page
ASSETS.update({f"/geist-{w}.ttf": (f"fonts/Geist-{w}.ttf", "font/ttf") for w in ("Regular", "Medium", "SemiBold")})
ASSETS["/geist-mono.ttf"] = ("fonts/GeistMono-Regular.ttf", "font/ttf")


MIRRORS = {"/leads": ("leads_web", "Leads"), "/inquiries": ("inq_web", "Email Inquiries")}


def mirrored(path: str) -> tuple:
    """(the page's module, the rest of the address)"""
    page, _, route = path[1:].partition("/")
    return importlib.import_module(MIRRORS["/" + page][0]), route


def start_home() -> str:
    """Point HOME away from the real one before any Prism module is imported."""
    home = os.environ.get("PRISM_CHAT_HOME") or os.path.join(os.path.expanduser("~"), "PrismChat")
    os.makedirs(home, exist_ok=True)
    os.environ["HOME"] = os.environ["USERPROFILE"] = home
    sys.path.insert(0, ROOT)
    sys.path.insert(0, HERE)
    if sys.platform != "win32":             # Windows' offscreen mode has no fonts: blank PDFs
        import screen
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen:configfile=" + screen.screen_config(home))
    return home


def lock_passwords(config, home: str) -> None:
    """Mailbox passwords are never on disk as typed."""
    from cryptography.fernet import Fernet
    secret = os.environ.get("PRISM_CHAT_SECRET", "")
    if not secret:
        path = os.path.join(home, "secret.key")
        if not os.path.exists(path):
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as f:
                f.write(Fernet.generate_key())
        with open(path, "rb") as f:
            secret = f.read().decode()
    box = Fernet(secret.encode())

    def walk(value, change):
        if isinstance(value, dict):
            return {k: change(v) if k == "password" and isinstance(v, str) and v else walk(v, change)
                    for k, v in value.items()}
        return [walk(v, change) for v in value] if isinstance(value, list) else value

    load, save = config.load, config.save

    def save_locked(cfg):
        disk = load()
        for key in ("webprofile", "webchat", "weblists"):      # a screen holding an older copy must not drop these
            if key not in cfg and key in disk:
                cfg = {**cfg, key: disk[key]}
        save(walk(cfg, lambda v: v if v.startswith("enc:") else "enc:" + box.encrypt(v.encode()).decode()))

    config.load = lambda: walk(load(), lambda v: box.decrypt(v[4:].encode()).decode() if v.startswith("enc:") else v)
    config.save = save_locked


def watch_mail(chat) -> None:
    """Check the mailbox on the server, whether or not anyone has the page open."""
    parent, last = os.getppid(), time.time()
    while True:
        time.sleep(5)
        if os.environ.get("PRISM_CHAT_GATE") and os.getppid() != parent:
            os._exit(0)                 # the front door is gone: do not run on alone
        try:
            with LOCK:
                wish = chat.cfg().get("webchat") or {}
                if not chat.want_mail and time.time() - last < max(5, int(wish.get("every") or 20)) * 60:
                    continue
                last = time.time()
                import licensing
                if not licensing.has("inbox") or chat.missing_setup() or chat.pending or (chat.asking and not chat.asking.startswith("profile:")):
                    continue
                found = chat.check(quiet=True)
            if not found or (wish.get("quiet") is False and found["text"].startswith("No new")):
                continue
            if NEWS and found["text"].startswith("No new") and NEWS[-1]["text"].startswith("No new"):
                NEWS.pop()
            NEWS.append(found)
            del NEWS[:-50]
        except Exception as e:          # noqa: BLE001 — the next round tries again
            logging.getLogger("prism.webchat").exception("mail check failed")
            chat.job_failed("mail", str(e) or type(e).__name__)


def check_key(key: str, release=None) -> dict:
    """Is this key good? The desktop's own activation and the server's own words. `release` frees another computer's seat first."""
    import licensing
    from licensing import store
    try:
        if release is not None:
            licensing.release_device(key, int(release))
        state = licensing.state()
        if state.usable and store.load_key(licensing.user_dir()) == licensing.keyformat.normalise(key):
            # already on this computer: the server allows few activations, so check it with a renewal, as the desktop does
            import app_meta
            state = licensing._apply(licensing.client.refresh(state.license_id, licensing.device_fingerprint(), app_version=app_meta.VERSION))
        else:
            state = licensing.activate(key)
    except licensing.ServerError as e:
        if e.code == "DEVICE_NOT_ACTIVATED":            # its seat was moved away since: take one again
            store.clear(licensing.user_dir())
            licensing.reload()
            return check_key(key)
        full = e.code == "SEAT_LIMIT_REACHED"
        return {"ok": False, "text": e.message, "wrong": e.code == "INVALID_KEY",
                "devices": (e.detail.get("devices") or []) if full else []}
    except licensing.Unreachable:                       # as the desktop: a licence already on this computer keeps working offline
        state = licensing.reload()
        if not state.usable or store.load_key(licensing.user_dir()) != licensing.keyformat.normalise(key):
            return {"ok": False, "wrong": False, "text": "Couldn't reach the licence server. Check this computer's internet connection and try again."}
    if not state.usable:
        return {"ok": False, "wrong": False, "text": state.message or "That key did not work."}
    return {"ok": True, "text": "", "plan": plan()}


def watch_licence() -> None:
    """As the desktop: renew at the start and every ten minutes, so a new plan, an expiry or a withdrawn key is noticed."""
    import licensing
    while True:
        try:
            licensing.refresh(blocking=True)
            licensing.reload()                          # also when offline: the date alone can end a licence
        except Exception:                               # noqa: BLE001 — the next round tries again
            logging.getLogger("prism.webchat").exception("licence refresh failed")
        time.sleep(600)


def plan() -> list:
    import licensing
    return [f for f in ("inbox", "email", "marketing", "leads", "reel", "boq") if licensing.has(f)]


def make_chat(home: str):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])       # PDFs are drawn by Qt
    import core_bridge as CB
    if not CB.config.CONFIG_PATH.startswith(home):
        raise SystemExit("Not starting: this would have used your real Prism settings.")
    # The Keychain is shared with the installed Prism: keep this key in our folder.
    from licensing import store
    store.secretstore.store_key = lambda key: False
    store.secretstore.fetch_key = lambda: ""
    store.secretstore.forget_key = lambda: None
    lock_passwords(CB.config, home)
    import ai_server
    ai_server.install()
    import server_mail
    server_mail.install()
    import chat
    return app, chat.Chat(os.path.join(home, "chat"))


def handler(chat, port: int, token: str, screen=None):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    gate = os.environ.get("PRISM_CHAT_GATE", "")    # set by front.py: nobody else may talk to this copy

    class Handler(BaseHTTPRequestHandler):
        timeout = 15                                # an idle browser connection must not hold the line

        def log_message(self, *a):                  # nothing typed is ever logged
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, code: int = 200):
            self._send(code, json.dumps(value, default=str).encode())

        def allowed(self) -> bool:
            return self.headers.get("Host") in hosts and (not gate or self.headers.get("X-Gate") == gate)

        def do_GET(self):
            if not self.allowed():
                return self._send(403, b"", "text/plain")
            if self.path == "/":
                with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
                    name = html.escape(chat.cfg()["inquiry"].get("company") or "")
                    page = f.read().replace("__TOKEN__", token).replace("__NAME__", name)
                    page = page.replace("__PLAN__", json.dumps(plan())).replace("__HOSTED__", "true" if gate else "false")
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path.split("#")[0] == "/wa":          # the WhatsApp dashboard, on the web
                import wa_web
                with open(os.path.join(HERE, "wa.html"), encoding="utf-8") as f:
                    page = f.read().replace("__TOKEN__", token).replace("__MODE__", wa_web.mode()).replace("__BETA__", os.environ.get("PRISM_WEB_BETA", ""))
                # sets one customer's browser drafts apart from another's; says nothing about who they are
                page = page.replace("__WHO__", hashlib.sha256(os.path.expanduser("~").encode()).hexdigest()[:10])
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path.split("#")[0] == "/mail":        # Email Outreach, on the web
                with open(os.path.join(HERE, "mail.html"), encoding="utf-8") as f:
                    page = f.read().replace("__TOKEN__", token).replace("__WHO__", hashlib.sha256(os.path.expanduser("~").encode()).hexdigest()[:10])
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path in MIRRORS:                      # Leads, Email Inquiries: the desktop's own screen, drawn as a page
                with open(os.path.join(HERE, "mirror.html"), encoding="utf-8") as f:
                    page = f.read().replace("__TOKEN__", token).replace("__BASE__", self.path).replace("__TITLE__", MIRRORS[self.path][1] + " · Prism")
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path.startswith(tuple(m + "/img/" for m in MIRRORS)):
                data = mirrored(self.path)[0].picture(self.path.rsplit("/", 1)[1])
                return self._send(200 if data else 404, data, "image/png")
            if self.path.startswith("/wa-static/"):
                name = os.path.basename(self.path)
                path = os.path.join(HERE, "wa-static", name)
                kind = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png", ".webmanifest": "application/manifest+json"}.get(os.path.splitext(name)[1])
                if kind and os.path.isfile(path):
                    with open(path, "rb") as f:
                        return self._send(200, f.read(), kind)
            if self.path in ASSETS:                       # the app's own logo and font
                name, kind = ASSETS[self.path]
                with open(os.path.join(ROOT, "assets", name), "rb") as f:
                    return self._send(200, f.read(), kind)
            if self.path.startswith("/screen") and screen:
                return self.screen_get()
            path = chat.docs.get(self.path[len("/doc/"):]) if self.path.startswith("/doc/") else None
            if path and os.path.exists(path):
                with open(path, "rb") as f:
                    return self._send(200, f.read(), TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))
            self._send(404, b"", "text/plain")

        def do_POST(self):
            if not self.allowed() or (self.path != "/activate" and self.headers.get("X-Prism") != token):
                return self._send(403, b"", "text/plain")
            size = int(self.headers.get("Content-Length") or 0)
            if size > (WA_BODY if self.path.startswith("/wa/") else MAX_BODY):
                return self._json({"text": "That file is too big (10 MB at most).", "buttons": []})
            raw = self.rfile.read(size)
            if self.path.startswith("/screen/") and screen:
                import mirror
                mirror.FRONT[0] = None
                return self.screen_post(raw)        # never waits behind a long chat answer
            if self.path.startswith("/wa/"):            # the WhatsApp dashboard: its own calls, not queued behind the chat
                import wa_web
                try:
                    data = json.loads(raw or b"{}")
                    return self._json(wa_web.call(self.path[len("/wa/"):], data if isinstance(data, dict) else {}))
                except Exception as e:                  # noqa: BLE001
                    logging.getLogger("prism.webchat").exception("whatsapp request failed")
                    return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})
            if self.path.startswith(tuple(m + "/" for m in MIRRORS)):
                web, route = mirrored(self.path)
                try:
                    if route == "upload":
                        return self._json(web.upload(self.headers.get("X-Pick", ""), unquote(self.headers.get("X-Filename", "")), raw, self.headers.get("X-Done") != "1"))
                    data = json.loads(raw or b"{}")
                    return self._json(web.call(route, data if isinstance(data, dict) else {}))
                except Exception as e:                  # noqa: BLE001
                    logging.getLogger("prism.webchat").exception("%s failed", self.path)
                    return self._json({"ok": False, "error": str(e) if isinstance(e, TimeoutError) else "Something went wrong on our side. Please try again."})
            if self.path.startswith("/mail/"):          # Email Outreach: writing with AI or signing in must not hold up the chat
                import mail_web
                route = self.path[len("/mail/"):]
                try:
                    data = {"raw": raw, "kind": self.headers.get("X-Kind", ""), "name": unquote(self.headers.get("X-Filename", "")),
                            "ok": self.headers.get("X-Done") == "1"} if route == "upload" else json.loads(raw or b"{}")
                    return self._json(mail_web.call(chat, route, data if isinstance(data, dict) else {}, LOCK))
                except Exception as e:                  # noqa: BLE001
                    logging.getLogger("prism.webchat").exception("email outreach request failed")
                    return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"})
            if self.path == "/work":                    # the sidebar only reads: it must not wait behind a long answer
                try:
                    return self._json(chat.work())
                except Exception as e:                  # noqa: BLE001
                    logging.getLogger("prism.webchat").exception("today's work could not be read")
                    return self._json({"groups": [], "done": [], "paused": False, "problem": str(e)})
            with LOCK:
                self.route(raw)
                chat.remember()

        # ── the real desktop screens ─────────────────────────────────────
        def screen_get(self):
            url = urlsplit(self.path)
            if url.path == "/screen":
                seen = (parse_qs(url.query).get("seen") or [""])[0]
                tag, image = screen.run(lambda: screen.frame(seen))
                if not image:
                    return self._send(204, b"", "text/plain")
                self.send_response(200)
                for name, value in (("Content-Type", "image/jpeg"), ("Content-Length", str(len(image))),
                                    ("Cache-Control", "no-store"), ("X-Tag", tag)):
                    self.send_header(name, value)
                self.end_headers()
                return self.wfile.write(image)
            if url.path == "/screen/events":
                out = []
                while not screen.events.empty():
                    e = screen.events.get()
                    if e["do"] == "download":
                        e = {"do": "download", "url": chat.share(e["path"]), "name": os.path.basename(e["path"])}
                    out.append(e)
                return self._json(out)
            self._send(404, b"", "text/plain")

        def screen_post(self, raw):
            import licensing
            try:
                if self.path == "/screen/open":
                    body = json.loads(raw)
                    name = body.get("name", "")
                    if name not in DASHBOARDS:
                        return self._send(404, b"", "text/plain")
                    if not licensing.has(DASHBOARDS[name]):
                        return self._json({"ok": False})
                    screen.post(lambda: screen.open(name, int(body.get("w", 1280)), int(body.get("h", 800)), str(body.get("record") or "")[:80]))
                    return self._json({"ok": True})
                if self.path == "/screen/input":
                    events = json.loads(raw)[:50]
                    for e in events:
                        screen.post(lambda e=e: screen.act(e))
                    return self._json({})
                if self.path == "/screen/upload":           # the answer to a file picker
                    ident = self.headers.get("X-Pick", "")
                    got = screen.picked_so_far = getattr(screen, "picked_so_far", {})
                    if raw:
                        import re
                        name = re.sub(r"[^\w.\- ]", "_", os.path.basename(unquote(self.headers.get("X-Filename", ""))))[:80]
                        path = os.path.join(chat.uploads, name or "file")
                        with open(path, "wb") as f:
                            f.write(raw)
                        got.setdefault(ident, []).append(path)
                    if self.headers.get("X-Done") == "1":
                        screen.uploaded(ident, got.pop(ident, []))
                    return self._json({})
                self._send(404, b"", "text/plain")
            except Exception as e:                  # noqa: BLE001
                logging.getLogger("prism.webchat").exception("screen request failed")
                self._json({"error": str(e)}, 500)

        def _said(self, reply, typed):
            """Answer, and keep both sides of the talk."""
            chat.note_said("me", typed)
            chat.note_said("bot", (reply or {}).get("text", ""))
            self._json(reply)

        def route(self, raw):
            try:
                if self.path == "/activate" and gate:       # the front door asks: is this key good?
                    asked = json.loads(raw)
                    return self._json(check_key(str(asked.get("key", "")), asked.get("release")))
                if self.path == "/upload":
                    return self._json(chat.upload(self.headers.get("X-Kind", ""),
                                                  unquote(self.headers.get("X-Filename", "")), raw))
                body = json.loads(raw or b"{}")
                if self.path == "/text":
                    typed = str(body.get("text", ""))[:2000]
                    return self._said(chat.text(typed), typed)
                if self.path == "/do":
                    reply = chat.do(body.get("do", ""), body.get("args") or {})
                    return self._said(reply, str(body.get("label") or "")[:200]) if body.get("label") else self._json(reply)
                if self.path == "/form":
                    return self._json(chat.submit(body.get("name", ""), body.get("values") or {}))
                if self.path == "/tick":
                    cfg = chat.cfg()
                    chat.here()
                    wish = dict(cfg.get("webchat") or {})       # only what was changed on the page: it can also be set by chat
                    if body.get("every"):
                        wish["every"] = max(5, min(120, int(body["every"])))
                    if "quiet" in body:
                        wish["quiet"] = bool(body["quiet"])
                    if (cfg.get("webchat") or {}) != wish:
                        cfg["webchat"] = wish
                        chat.save(cfg)
                    found, NEWS[:] = NEWS[:], []
                    while chat.notes:                       # one by one: a search may add its news at this moment
                        found.append(chat.notes.pop(0))
                    for note in found:
                        chat.note_said("bot", note.get("text", ""))
                    return self._json(found)
                self._send(404, b"", "text/plain")
            except Exception as e:                  # noqa: BLE001 — say it in the chat, keep running
                logging.getLogger("prism.webchat").exception("request failed")
                self._json({"text": f"Something went wrong: {type(e).__name__}: {e}", "buttons": []})

    return Handler


def run_app(app) -> int:
    """Qt's loop, then a clean way out: Qt aborts the process if a background worker is destroyed while it still runs."""
    code = app.exec()
    import workers
    if not all([w.wait(5000) for w in list(workers._running)]):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)                                      # one is stuck (a slow network call): leave without destroying it
    return code


def main() -> int:
    home = start_home()
    app, chat = make_chat(home)
    import core_bridge as CB
    import screen as screen_mod
    import leads_web
    downloads = os.path.join(home, "Downloads")
    os.makedirs(downloads, exist_ok=True)
    screen = None
    if sys.platform != "win32":
        screen = screen_mod.Screen(app, CB.config.load, chat.uploads, downloads)
        screen_mod.style(app, CB.config.load())
        save = chat.save
        chat.save = lambda cfg: (save(cfg), screen._call.emit(screen.refresh_cfg))
    import inq_web
    inq_web.start(app, chat, downloads, LOCK, NEWS)
    leads_web.start(app, chat, downloads)                   # after screen: its files and links go to whichever page is in use
    port = int(os.environ.get("PRISM_CHAT_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.daemon_threads = True
    port = server.server_port                               # port 0 means "any free one"
    server.RequestHandlerClass = handler(chat, port, secrets.token_urlsafe(24), screen)
    threading.Thread(target=watch_mail, args=(chat,), daemon=True).start()
    threading.Thread(target=watch_licence, daemon=True).start()
    import work
    threading.Thread(target=work.watch, args=(chat, LOCK), daemon=True).start()
    import mail_web
    threading.Thread(target=mail_web.watch, args=(chat,), daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    print(f"Prism chat is at {url}   (data in {home})", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return run_app(app)                                     # the screens need Qt's own loop on this thread


if __name__ == "__main__":
    sys.exit(main())
