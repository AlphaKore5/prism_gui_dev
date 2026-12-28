"""A tiny web server that lives inside Prism and answers only this computer, so the browser page that carries a WhatsApp call's sound can reach the licence
server through the person's seat (call_page.py is the page). Stdlib only, no Qt.

It is not a door into Prism: it binds 127.0.0.1 on a random port; every request must carry a random token made when it started and a Host header naming that
address (so a web page on another site, or a DNS trick, cannot talk to it); it serves one page and six small answers, and does nothing else.

    GET  /call                the page
    GET  /api/info            who is calling                                   (the page writes it with textContent)
    GET  /api/offer           the customer's session description, for an inbound call
    POST /api/answer          this computer's answer     -> calls/accept
    POST /api/start           this computer's offer      -> calls/start   (ringing a customer)
    GET  /api/poll            the call as the service knows it                 -> calls/get
    POST /api/hangup                                                           -> calls/hangup
"""
from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from addons.whatsapp.call_page import PAGE

CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; media-src 'self' blob:; img-src 'self' data:"


class CallHost:
    def __init__(self, platform: Optional[Callable] = None):
        if platform is None:
            from addons.whatsapp import license_client
            platform = license_client.platform
        self._platform = platform
        self.token = secrets.token_urlsafe(24)
        self.port = 0
        self._server: Optional[ThreadingHTTPServer] = None
        self._lock = threading.Lock()
        self._calls: dict = {}                      # our call id -> {"offer": sdp, "who": name}

    # ── lifecycle ───────────────────────────────────────────────────────────
    def start(self) -> int:
        if self._server is not None:
            return self.port
        host = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_a):                          # no console noise
                return

            def _send(self, code: int, body: bytes, ctype: str = "application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, data: dict):
                self._send(code, json.dumps(data).encode("utf-8"))

            def _guard(self):
                """-> (path, query dict) or None when the request was refused (and answered)."""
                if self.headers.get("Host", "") not in ("127.0.0.1:%d" % host.port, "localhost:%d" % host.port):
                    self._json(403, {"message": "not for you"})
                    return None
                parts = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(parts.query).items()}
                if not secrets.compare_digest(q.get("t", ""), host.token):
                    self._json(403, {"message": "not for you"})
                    return None
                return parts.path, q

            def _body(self) -> dict:
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    return json.loads(self.rfile.read(min(n, 200000)) or b"{}") if n else {}
                except (ValueError, OSError):
                    return {}

            def do_GET(self):                                    # noqa: N802
                got = self._guard()
                if got is None:
                    return
                path, q = got
                if path == "/call":
                    return self._send(200, PAGE.encode("utf-8"), "text/html")
                if path.startswith("/api/"):
                    return host._api(self, path[5:], q, None)
                self._json(404, {"message": "no such page"})

            def do_POST(self):                                   # noqa: N802
                got = self._guard()
                if got is None:
                    return
                path, q = got
                if path.startswith("/api/"):
                    return host._api(self, path[5:], q, self._body())
                self._json(404, {"message": "no such page"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, name="prism-call-host", daemon=True).start()
        return self.port

    def stop(self) -> None:
        srv, self._server = self._server, None
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    # ── what the page may ask ───────────────────────────────────────────────
    def expect(self, call_id: str, *, offer: str = "", who: str = "") -> None:
        """Tell the host about a call before its page is opened: the customer's offer (inbound) and their name."""
        with self._lock:
            self._calls[str(call_id or "new")] = {"offer": offer, "who": who}

    def url(self, *, call_id: str = "", direction: str = "in", conversation_id: str = "", who: str = "") -> str:
        self.start()
        if direction == "out":
            call_id = ""
            self.expect("new", who=who)
        from urllib.parse import urlencode
        query = {"t": self.token, "dir": direction}
        if call_id:
            query["call"] = call_id
        if conversation_id:
            query["conv"] = conversation_id
        return "http://127.0.0.1:%d/call?%s" % (self.port, urlencode(query))

    def _api(self, h, name: str, q: dict, body):
        call = q.get("call", "")
        try:
            if name == "info":
                with self._lock:
                    known = self._calls.get(call) or self._calls.get("new") or {}
                return h._json(200, {"who": known.get("who") or ""})
            if name == "offer":
                with self._lock:
                    offer = (self._calls.get(call) or {}).get("offer") or ""
                if not offer:
                    return h._json(404, {"message": "This call is no longer ringing."})
                return h._json(200, {"sdp": offer})
            if name == "answer":
                self._platform("calls/accept", call_id=call, sdp=(body or {}).get("sdp") or "")
                with self._lock:
                    self._calls.pop(call, None)
                return h._json(200, {"ok": True})
            if name == "start":
                out = self._platform("calls/start", conversation_id=(body or {}).get("conversation_id") or "", sdp=(body or {}).get("sdp") or "")
                return h._json(200, {"id": str(out.get("id") or "")})
            if name == "poll":
                c = self._platform("calls/get", call_id=call).get("call") or {}
                return h._json(200, {"call": {k: c.get(k) for k in ("status", "answer_sdp", "duration_s", "error")}})
            if name == "hangup":
                self._platform("calls/hangup", call_id=call)
                return h._json(200, {"ok": True})
        except Exception as exc:                                  # noqa: BLE001  (the page shows the sentence; the licence server's own words are fit to show)
            return h._json(502, {"message": str(exc)[:300] or "That did not work."})
        h._json(404, {"message": "no such answer"})
