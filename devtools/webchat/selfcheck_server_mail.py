"""The hosted website sends every mail through Prism's server, here a pretend one. Nothing goes online.

    python devtools/webchat/selfcheck_server_mail.py
"""
import os
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
import server  # noqa: E402

os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-server-mail-")
os.environ["PRISM_CHAT_GATE"] = "check"                 # as front.py starts it
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import licensing  # noqa: E402
import mail_web as M  # noqa: E402
import server_mail  # noqa: E402
from addons.email import domaincheck, server_send  # noqa: E402

licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: True)
licensing.has = lambda f: True
domaincheck.check = lambda a: {"ok": True, "items": []}
CB.get_inbox().discover = lambda a, p, host="": ({"address": a, "password": p, "host": "imap.gmail.com", "port": 993}, "")
server_mail.WAIT, server_mail.EVERY = 0.2, 0.01
CALLS, WORLD = [], {"then": "sent", "lose": False}


def fake(route, data):
    CALLS.append((route, data))
    if route.endswith("mailboxes/connect"):
        if data["password"] != "good":
            raise server_send.ServerSendError("Gmail refused the address and password.", "login_refused")
        return {"mailbox": {"id": "m1", "address": data["address"]}}
    if route.endswith("mailboxes/list"):
        return {"mailboxes": [{"address": "me@gmail.com", "waiting": 9, "sent_today": 1, "daily_cap": 50}]}
    if route == server_mail.SYNC:
        if WORLD["lose"]:
            WORLD["lose"] = False
            raise server_send.ServerSendError("no answer", "unreachable")
        item = data["invoices"][0]
        return {"ladders": [{"key": item["key"], "state": "active" if item.get("active", True) else "stopped", "sent": []}], "refused": []}
    if route == server_mail.LIST:
        return {"ladders": [{"key": data["keys"][0], "state": "done", "sent": [{"state": "sent"}]} if WORLD["then"] == "sent" else {"state": "active", "sent": []}]}
    if route.endswith("blasts/create"):
        return {"blast": {"id": "b1", "total": len(data["recipients"])}, "skipped": []}
    return {"plan/get": {"plan": None}}.get(route, {"blasts": []})


server_send.set_transport(fake)
form = {"address": "me@gmail.com", "password": "bad"}
assert "refused" in chat._add_mailbox(chat.cfg(), dict(form))["text"]
assert "connected" in chat._add_mailbox(chat.cfg(), dict(form, password="good"))["text"]
cfg = {"email": {"address": "me@gmail.com", "password": "good", "host": "smtp.gmail.com", "port": 465}}
to = [{"email": "ravi@x.test", "name": "Ravi"}]
assert CB.mailer.send_bulk(cfg, to, "Hi {name}", "Dear {name}", []) == (["ravi@x.test"], [])
sync = [d for r, d in CALLS if r == server_mail.SYNC][-1]["invoices"][0]
assert sync["rungs"][0]["subject"] == "Hi Ravi" and sync["rungs"][0]["body"] == "Dear Ravi"
for WORLD["then"], WORLD["lose"], words in (("stuck", False, "busy with a bulk send"), ("sent", True, "no answer")):
    sent, failed = CB.mailer.send_bulk(cfg, to, "Hi", "Dear", [])
    last = [d for r, d in CALLS if r == server_mail.SYNC][-1]["invoices"][0]
    assert not sent and words in failed[0][1] and last["active"] is False, failed      # taken back, not left waiting

chat.out.update(recipients=[{"email": f"p{i}@x.test", "name": ""} for i in range(3)], subject="New list", body="Dear {name},\nSee it.",
                versions=[("New list", "Dear {name},\nSee it.")])
asked = chat.confirm_send()
assert "Hand it over?" in asked["text"], asked["text"]
assert not [r for r, _d in CALLS if r.endswith("blasts/create")]                        # nothing before the yes
done = chat.confirm(chat.pending["id"])
blast = [d for r, d in CALLS if r.endswith("blasts/create")][-1]
assert len(blast["recipients"]) == 3 and (blast["start_hour"], blast["end_hour"], blast["followups"]) == (0, 24, []) and not chat.out["recipients"], done
import email_config  # noqa: E402
assert not email_config.server_settings(chat.cfg()), "sending now must not change the saved office hours"
start = M.compose(M.Web(chat, server.LOCK), {})
assert start["server"] and start["only_server"] and M.Compose(M.Web(chat, server.LOCK), {"server": False}).from_server()
print("ok: every mail goes through Prism's server")
