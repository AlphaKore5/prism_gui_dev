"""Prism sales chat in the browser, on this computer only.

    python devtools/webchat/server.py

Everything is kept in ~/PrismChat (PRISM_CHAT_HOME to change it), never in your
real Prism settings. It answers only this computer (127.0.0.1).
"""
from __future__ import annotations

import html
import json
import logging
import os
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAX_BODY = 10 * 1024 * 1024
ASSETS = {"/logo.svg": ("prism-logo.svg", "image/svg+xml")}
ASSETS.update({f"/geist-{w}.ttf": (f"fonts/Geist-{w}.ttf", "font/ttf") for w in ("Regular", "Medium", "SemiBold")})


def start_home() -> str:
    """Point HOME away from the real one before any Prism module is imported."""
    home = os.environ.get("PRISM_CHAT_HOME") or os.path.join(os.path.expanduser("~"), "PrismChat")
    os.makedirs(home, exist_ok=True)
    os.environ["HOME"] = os.environ["USERPROFILE"] = home
    if sys.platform != "win32":             # Windows' offscreen mode has no fonts: blank PDFs
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, ROOT)
    return home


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
    import ai_server
    ai_server.install()
    sys.path.insert(0, HERE)
    import chat
    return app, chat.Chat(os.path.join(home, "chat"))


def handler(chat, port: int, token: str):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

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

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self._send(403, b"", "text/plain")
            if self.path == "/":
                with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
                    name = html.escape(chat.cfg()["inquiry"].get("company") or "there")
                    page = f.read().replace("__TOKEN__", token).replace("__NAME__", name)
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
            if self.path in ASSETS:                       # the app's own logo and font
                name, kind = ASSETS[self.path]
                with open(os.path.join(ROOT, "assets", name), "rb") as f:
                    return self._send(200, f.read(), kind)
            path = chat.docs.get(self.path[len("/doc/"):]) if self.path.startswith("/doc/") else None
            if path and os.path.exists(path):
                with open(path, "rb") as f:
                    return self._send(200, f.read(), "application/pdf")
            self._send(404, b"", "text/plain")

        def do_POST(self):
            if self.headers.get("Host") not in hosts or self.headers.get("X-Prism") != token:
                return self._send(403, b"", "text/plain")
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                return self._json({"text": "That file is too big (10 MB at most).", "buttons": []})
            raw = self.rfile.read(size)
            try:
                if self.path == "/upload":
                    from urllib.parse import unquote
                    return self._json(chat.upload(self.headers.get("X-Kind", ""),
                                                  unquote(self.headers.get("X-Filename", "")), raw))
                body = json.loads(raw or b"{}")
                if self.path == "/text":
                    return self._json(chat.text(str(body.get("text", ""))[:2000]))
                if self.path == "/do":
                    return self._json(chat.do(body.get("do", ""), body.get("args") or {}))
                if self.path == "/form":
                    return self._json(chat.submit(body.get("name", ""), body.get("values") or {}))
                if self.path == "/tick":
                    ready = chat.has_ai() and not chat.missing_setup()
                    return self._json(chat.check(quiet=True) if ready and not chat.pending and not chat.asking else None)
                self._send(404, b"", "text/plain")
            except Exception as e:                  # noqa: BLE001 — say it in the chat, keep running
                logging.getLogger("prism.webchat").exception("request failed")
                self._json({"text": f"Something went wrong: {type(e).__name__}: {e}", "buttons": []})

    return Handler


def main() -> int:
    home = start_home()
    _app, chat = make_chat(home)
    port = int(os.environ.get("PRISM_CHAT_PORT", "8765"))
    server = HTTPServer(("127.0.0.1", port), handler(chat, port, secrets.token_urlsafe(24)))
    url = f"http://127.0.0.1:{port}/"
    print(f"Prism chat is at {url}   (data in {home})", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
