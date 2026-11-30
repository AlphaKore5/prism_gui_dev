"""
E-mail sent from Prism's server — the shared client
───────────────────────────────────────────────────
Mail that must go out with Prism closed is kept on Prism's server (the prism-wa service on Render) and sent from the customer's own
mailbox there. Two add-ons use it, and neither may import the other (CONTRIBUTING.md rule 2), so the client lives here, at the root,
like email_config.py:

    Email inquiry automation   payment reminders: one reminder ladder per unpaid invoice   (door "payments", Inquiry licence)
    Email Outreach             sends to a list with follow-ups (addons/email/server_send.py, door "outreach", Email Outreach licence;
                               it keeps its own copy of these few calls until it is moved over to this module)

Every call goes through Prism's licence server, `/v1/<door>/<area>/<action>`, which checks the seat and the licence and names the
workspace: the desktop never names one. Qt-free; the screens call it from a worker. `set_transport` lets tests answer instead of the
server, and a source run can talk straight to a local prism-wa (`direct()`), which an installed build never does.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Optional

TIMEOUT = 60                        # connecting makes the server try a login
RETRIES = 1
_send: Optional[Callable] = None


class HostedMailError(Exception):
    """A refusal or a failure, in words for the owner; `reason` for the screen to act on (login_refused, FEATURE_NOT_LICENSED,
    outdated, unreachable...)."""

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        self.reason = reason


def set_transport(fn: Optional[Callable]) -> None:
    """Tests: fn(door, route, data) -> dict answers instead of the licence server."""
    global _send
    _send = fn


def direct() -> Optional[tuple]:
    """A source run only (an installed build ignores it): PRISM_OUTREACH_DIRECT=<a local prism-wa's address>, PRISM_OUTREACH_TOKEN=<its
    WA_INTERNAL_TOKEN>, PRISM_OUTREACH_TENANT=<a workspace id in its database>. (url, token, tenant) or None."""
    import sys
    url = os.environ.get("PRISM_OUTREACH_DIRECT", "").strip().rstrip("/")
    if not url or getattr(sys, "frozen", False):
        return None
    return url, os.environ.get("PRISM_OUTREACH_TOKEN", ""), os.environ.get("PRISM_OUTREACH_TENANT", "")


def _direct_call(target: tuple, route: str, data: dict) -> dict:
    import urllib.error
    import urllib.request
    url, token, tenant = target
    req = urllib.request.Request(f"{url}/internal/{route}", data=json.dumps({**data, "tenant_id": tenant}).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "X-Internal-Token": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            out = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            out = {}
        raise HostedMailError(str(out.get("message") or f"The local prism-wa answered HTTP {e.code}."),
                              str(out.get("error") or e.code)) from None
    except OSError as e:
        raise HostedMailError(f"Couldn't reach the local prism-wa at {url} ({e}).", "unreachable") from None
    return {k: v for k, v in out.items() if k != "ok"}


def call(door: str, route: str, **data) -> dict:
    """One call through the licence server's /v1/<door>/ to prism-wa's /internal/<route>."""
    if _send is not None:
        return _send(door, route, data)
    target = direct()
    if target is not None:
        return _direct_call(target, route, data)
    import app_meta
    import licensing
    from licensing.client import ServerError, Unreachable
    body = {"license_id": licensing.state().license_id, "device_fp": licensing.device_fingerprint(),
            "app_version": app_meta.VERSION, "data": data}
    try:
        return licensing.client.call(f"/v1/{door}/{route}", body, app_version=app_meta.VERSION, timeout=TIMEOUT, retries=RETRIES)
    except ServerError as e:
        if e.code in ("http_404", "http_405", "http_501"):
            raise HostedMailError("Prism's server can't send these e-mails yet. Ask Alphakore to update it.", "outdated") from e
        raise HostedMailError(e.message, str((e.detail or {}).get("reason") or e.code)) from e
    except Unreachable:
        raise HostedMailError("Couldn't reach Prism's server — check this computer's internet connection and try again.",
                              "unreachable") from None


def connect(door: str, sender: dict) -> dict:
    """The sending account on the server: its address, password and outgoing server, as Prism keeps them (email_config.py). Done
    before handing anything over, so a password changed on this computer is changed there too."""
    port = int(sender.get("port") or 465)
    data = {"address": (sender.get("address") or "").strip(), "password": sender.get("password") or "",
            "smtp_host": (sender.get("host") or "").strip(), "smtp_port": port if port in (465, 587) else 465,
            "from_name": (sender.get("name") or sender.get("from_name") or "").strip()}
    return dict(call(door, "email/mailboxes/connect", **data).get("mailbox") or {})
