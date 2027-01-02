"""The WhatsApp dashboard on the web: one door to the same WhatsApp service the desktop add-on uses.

The browser page (wa.html) and Prism Today both call `call(route, data)`. A route is only
let through if the desktop add-on itself makes that call, so the web can do exactly what
the desktop does and nothing more. The service still checks the workspace and plan.
"""
from __future__ import annotations

import glob
import os
import re

import licensing

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(HERE, "..", "..", "addons", "whatsapp")


BUILT = ("campaigns/pause", "campaigns/resume")      # campaigns_page.py joins these from "campaigns/" + the button's action


def _routes() -> frozenset:
    """Every platform route the desktop WhatsApp screens call (the demo files only answer them)."""
    found = set(BUILT)
    for path in glob.glob(os.path.join(ADDON, "*.py")):
        if os.path.basename(path).startswith("demo"):
            continue
        with open(path, encoding="utf-8") as f:
            found.update(re.findall(r"\"([a-z_]+(?:/[a-z_]+){1,3})\"", f.read()))
    return frozenset(r for r in found if r.split("/")[0] not in ("v1", "p", "application", "text", "image", "video", "audio"))


ROUTES = _routes()


def call(route: str, data: dict | None = None) -> dict:
    """{"ok": True, "reply": ...} or {"ok": False, "error": words, "reason": ..., "detail": ...}."""
    if not licensing.has("marketing"):
        return {"ok": False, "error": "WhatsApp is not in your plan.", "reason": "plan_feature"}
    if route == "local/read_document":            # a file to teach an agent: read here as the desktop does, only its text goes on
        return read_document(str((data or {}).get("name") or ""), str((data or {}).get("data") or ""))
    if route == "local/qr":                       # drawn here, with the desktop's own QR maker; nothing leaves the machine
        return qr_svg(str((data or {}).get("text") or ""))
    if route == "local/voice":
        return voice_note(str((data or {}).get("mime") or ""), str((data or {}).get("data") or ""))
    if route == "local/leads_csv":                # the leads with a mobile number, for the import window; the owner still answers its questions
        return leads_csv(str((data or {}).get("who") or ""))
    if route not in ROUTES:
        return {"ok": False, "error": "Prism doesn't do that on WhatsApp.", "reason": "unknown_route"}
    from addons.whatsapp import license_client
    try:
        reply = license_client.platform(route, **dict(data or {}))
        if route == "sso/status" and reply.get("status") == "ready":     # as the desktop: the proof stays here, in memory, and goes with every call
            from addons.whatsapp import sso_state
            sso_state.set_session(reply.get("result") or {})
            reply = {**reply, "result": sso_state.who()}
        return {"ok": True, "reply": reply}
    except license_client.WhatsAppError as e:
        if getattr(e, "reason", "") == "sso_required":
            from addons.whatsapp import sso_state
            sso_state.clear()
        return {"ok": False, "error": str(e), "reason": getattr(e, "reason", ""), "detail": getattr(e, "detail", {}) or {}}


def leads_csv(who: str) -> dict:
    if not licensing.has("leads"):
        return {"ok": False, "error": "Leads is not in your plan."}
    import core_bridge as CB
    import people
    book = people.book()
    book.sync(CB.config.load())
    ids = book.leads(ref=book.newest_search()[1]) if who == "search" else book.leads()
    n = sum(1 for r in book.rows(ids) if r["mobile"])
    return {"ok": True, "reply": {"csv": book.csv(ids), "people": n}} if n else {"ok": False, "error": "None of these leads has a mobile number yet. Find their phones in Leads first."}


def read_document(name: str, data: str) -> dict:
    import base64
    import tempfile
    from addons.whatsapp.agent_knowledge import read_document as read
    suffix = os.path.splitext(os.path.basename(name))[1].lower()[:6]
    try:
        raw = base64.b64decode(data, validate=True)
    except ValueError:
        return {"ok": False, "error": "That file did not arrive whole. Try again."}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "upload" + suffix)
        with open(path, "wb") as f:
            f.write(raw)
        try:
            return {"ok": True, "reply": {"text": read(path)}}
        except ValueError as e:
            return {"ok": False, "error": str(e)}


def voice_note(mime: str, data: str) -> dict:
    """What a browser recorded, as the OGG/Opus WhatsApp plays. The reader is named here, so a made-up file cannot make ffmpeg open anything else."""
    import base64
    import subprocess
    import tempfile

    import imageio_ffmpeg
    reader = {"audio/webm": "matroska", "audio/mp4": "mov", "audio/ogg": "ogg"}.get(mime.split(";")[0].strip().lower())
    if not reader:
        return {"ok": False, "error": "This browser records in a way WhatsApp can't play. Try Chrome or Safari."}
    try:
        raw = base64.b64decode(data, validate=True)
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "in"), os.path.join(tmp, "out.ogg")
            with open(src, "wb") as f:
                f.write(raw)
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", reader, "-i", src, "-vn", "-ac", "1", "-ar", "48000",
                            "-c:a", "libopus", "-b:a", "32k", "-t", "310", out], check=True, timeout=60, capture_output=True)
            with open(out, "rb") as f:
                return {"ok": True, "reply": {"data": base64.b64encode(f.read()).decode()}}
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        return {"ok": False, "error": "The recording could not be read. Try again."}


def qr_svg(text: str) -> dict:
    from addons.whatsapp import qr
    if not text or len(text) > 1000:
        return {"ok": False, "error": "Nothing to put in the QR code."}
    try:
        return {"ok": True, "reply": {"svg": qr.svg(qr.matrix(text))}}
    except qr.QRError as e:
        return {"ok": False, "error": str(e)}


def mode() -> str:
    from addons.whatsapp import demo
    return "demo" if demo.enabled() else "live"


if __name__ == "__main__":                          # self-check: the routes the dashboard needs are all allowed
    need = {"inbox/threads", "inbox/thread", "messages/send_text", "messages/send_template", "contacts/list", "contacts/create",
            "templates/list", "campaigns/create", "campaigns/preflight", "campaigns/launch", "autos/list", "flows/list",
            "catalog/list", "orders/list", "forms/list", "reports/dashboard", "profile/get", "inbox/settings/save"}
    with open(os.path.join(ADDON, "campaigns_page.py"), encoding="utf-8") as f:
        assert '"campaigns/" + action' in f.read(), "the desktop no longer builds the BUILT routes this way"
    missing = need - ROUTES
    assert not missing, missing
    assert "../x" not in ROUTES and all(re.fullmatch(r"[a-z_/]+", r) for r in ROUTES)
    assert qr_svg("https://wa.me/919812345678?text=hi")["reply"]["svg"].startswith("<svg")
    from unittest import mock                       # the company sign-in: its proof stays on this side, the browser gets only who it is
    from addons.whatsapp import license_client, sso_state
    with mock.patch.object(licensing, "has", return_value=True), mock.patch.object(license_client, "platform", return_value={"status": "ready", "result": {"token": "tok-1", "name": "Asha", "email": "a@example.com"}}):
        out = call("sso/status", {"state": "s"})
    assert "tok-1" not in repr(out) and out["reply"]["result"]["name"] == "Asha" and sso_state.token() == "tok-1"
    refused = license_client.PlatformError("Sign in first.", reason="sso_required")
    with mock.patch.object(licensing, "has", return_value=True), mock.patch.object(license_client, "platform", side_effect=refused):
        assert call("contacts/list", {})["reason"] == "sso_required" and sso_state.token() == ""
    print(len(ROUTES), "routes allowed — OK")
