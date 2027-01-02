"""Email Outreach on the web, with a pretend mail server, AI and Prism server. Nothing goes online.

    python devtools/webchat/selfcheck_mail.py
"""
import datetime as dt
import os
import re
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
import server  # noqa: E402

os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-mail-check-")
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import licensing  # noqa: E402
import mail_web as M  # noqa: E402
import more  # noqa: E402
from addons.email import domaincheck, listcheck, reminders as R, sent_log, server_send  # noqa: E402

licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: True)
plan = {"email", "inbox"}
licensing.has = lambda f: f in plan
SENT, SERVER, hold = [], [], threading.Event()
hold.set()


def fake_send(cfg, recipients, subject, body, files, delay=0, *, on_progress=None, should_stop=lambda: False, **kw):
    ok, bad = [], []
    for i, r in enumerate(recipients, 1):
        hold.wait(5)
        if should_stop():
            break
        good = "bad" not in r["email"]
        SENT.append((cfg["email"]["address"], r["email"], subject, body.replace("{name}", r["name"] or "there"), [f["name"] for f in files]))
        (ok.append(r["email"]) if good else bad.append((r["email"], "refused")))
        if on_progress:
            on_progress(i, len(recipients), r["email"], good, "" if good else "refused")
    return ok, bad


def fake_server(route, data):
    SERVER.append((route, data))
    if route == "email/mailboxes/connect":
        return {"mailbox": {"id": data["address"], "address": data["address"]}}
    if route == "email/blasts/create":
        return {"blast": {"id": f"b{len(SERVER)}", "total": len(data["recipients"]), "versions": len(data.get("versions") or [])}, "skipped": []}
    return {"plan/get": {"plan": {"plan_name": "Test", "limits": {"addresses": 2, "versions": 5, "followups": 1}}}, "email/mailboxes/list": {"mailboxes": []},
            "email/blasts/list": {"blasts": [{"id": "b1", "subject": "Hi", "state": "sending", "total": 3, "sent": 1}]}}.get(route, {"sent_to": data.get("to")})


def fake_ai(role, prompt, **kw):
    if "VERSION" in prompt:
        return "=== VERSION 1 ===\nSubject: New catalogue 2026 is here\n\nDear {name},\nSee our 2026 catalogue.\n=== VERSION 2 ===\nSubject: Catalogue 2027\n\nDear {name},\nSee our 2027 catalogue."
    if "public contact email" in prompt:
        assert role == "search"
        return "buy@acme.test - purchasing\nx@example.com - no"
    return "TITLE: Payment due\nDear {name}, please pay." if "TITLE" in prompt else "SUBJECT: New catalogue 2026\nDear {name},\nSee our 2026 catalogue."


CB.mailer.send_bulk, CB.ai_client.chat = fake_send, fake_ai
CB.mailer.verify = lambda cfg: "" if cfg["email"]["password"] == "good" else "Wrong password."
server_send.set_transport(fake_server)
domaincheck.check = lambda a: {"domain": a.split("@")[1], "items": [], "free_mail": False, "ok": True}


def ask(route, **data):
    r = M.call(chat, route, data, server.LOCK)
    assert r["ok"], (route, r)
    return r["reply"]


def refused(route, word, **data):
    r = M.call(chat, route, data, server.LOCK)
    assert not r["ok"] and word.lower() in r["error"].lower(), (route, r)


def wait():
    for _ in range(200):
        if not chat.job["running"]:
            return
        time.sleep(0.02)
    raise AssertionError("still sending")


def up(name, raw, kind="file", ok=False):
    return ask("upload", raw=raw, name=name, kind=kind, ok=ok)


# the page uses every route, and no other
js = open(os.path.join(HERE, "wa-static", "mail.js"), encoding="utf-8").read()
called = set(re.findall(r"""\b(?:api|act|post|change)\("([a-z_]+)\"""", js))
assert called == set(M.ROUTES), called ^ set(M.ROUTES)
assert sent_log.folder(chat.cfg()).startswith(home) and R.path(chat.cfg()).startswith(home), "the real home stays out"

# accounts
A = {"address": "s@aarav.test", "password": "good", "host": "smtp.aarav.test", "port": "465", "active": True}
B = {**A, "address": "t@aarav.test"}
refused("accounts_save", "password", accounts=[{**A, "password": ""}])
refused("accounts_save", "at least one", accounts=[{**A, "active": False}])
refused("accounts_save", "twice", accounts=[A, A])
shown = ask("accounts_save", accounts=[A, B])["accounts"]
assert "password" not in shown[0] and shown[0]["saved"]
assert ask("account_test", **{**shown[0], "password": ""})["ok"] and not ask("account_test", **{**A, "password": "bad"})["ok"]
refused("account_test", "again", **{**shown[0], "host": "evil.test", "password": ""})      # a saved password never goes to a new server
assert "good" not in open(CB.config.CONFIG_PATH, encoding="utf-8").read().replace("goodbye", "")
assert ask("smtp", address="a@gmail.com")["host"] == "smtp.gmail.com" and ask("domain")["results"]

# lists and files
people = up("list.csv", b"Name,Email\nAsha,asha@x.test\nRavi,ravi@x.test\nBad,bad@x.test\n")["list"]
refused("upload", "no email", raw=b"a,b\n1,2\n", name="x.csv", kind="list")
pdf = up("../../cat.pdf", b"%PDF-1.4 x")["file"]
assert pdf["name"] == "cat.pdf"
listcheck.check = lambda a: [{"email": x, "words": "bad" if "bad" in x else "ok", "remove": "bad" in x, "status": "bad_format" if "bad" in x else "ok", "role": False} for x in a]
kept = ask("list_check", list=people, to="q@x.test")
assert len(kept["bad"]) == 1 and len(kept["kept"]["list"]) == 2 and kept["kept"]["to"] == "q@x.test"

# writing
d = ask("write", goal="catalogue")
assert ask("find", who="Acme")["found"] == [{"email": "buy@acme.test", "what": "purchasing"}]
v = ask("versions", **d)["found"]
assert [x["ok"] for x in v] == [True, False], v
letter = {**d, "from": "s@aarav.test", "to": "", "list": people, "list_name": "list.csv", "files": [pdf["id"]], "policy": {"gap_seconds": 1, "max_per_run": 2}}
assert ask("preview", **letter)["mails"][0]["body"].startswith("Dear Asha")
assert not ask("look", **{**letter, "subject": ""})["ready"] and "2 of 3" in ask("look", **letter)["button"]
ask("test", **letter)
assert SENT.pop()[1] == "s@aarav.test"

# what is wrong is said with the box it is about, and doubtful things are said before a send
def box(route, **data):
    r = M.call(chat, route, data, server.LOCK)
    assert not r["ok"], r
    return r["field"]


assert [b for b, _w in ask("look", **{**letter, "subject": "", "list": []})["wrong"]] == ["to", "subject"] and not ask("look", **letter)["wrong"]
assert box("write", goal="") == "goal" and box("versions", subject="x", body="") == "body" and box("test", **{**letter, "subject": ""}) == "subject"
assert box("accounts_save", accounts=[A, {**B, "password": "x", "port": "abc"}]) == "1:port" and box("accounts_save", accounts=[A, A]) == "1:address"
assert box("rem_add", name="A", email="a@", deadline="05/12/2026") == "add_email" and box("rem_add", name="A", email="a@x.test", deadline="soon") == "add_deadline"
assert "asha@" in ask("look", **{**letter, "to": "asha@, q@x.test"})["unread"] and not ask("look", **{**letter, "to": "Asha <q@x.test>, "})["unread"]
said = " ".join(ask("ask", **{**letter, "to": "q@x.test", "body": "Hi {name} of {company}"})["warn"])
assert "1 person has no name" in said and "{company}" in said, said
assert not ask("ask", **letter)["warn"]
srv0 = {**letter, "server": True, "rotation": {"s@aarav.test": 10}}
assert box("ask", **{**srv0, "box": {"days": []}}) == "days" and box("ask", **{**srv0, "box": {"followups": [{"body": "x"}, {"body": ""}]}}) == "follow1"

# the unfinished mail is kept, comes back after a restart, and is gone once sent
ask("draft", draft={**letter, "files": [pdf, {"id": "made-up", "name": "x"}], "paths": {"x": "/etc/hosts"}, "junk": 1})
assert ask("state")["draft"]["people"] == 3
chat.mail_files = {}
back = ask("draft")
assert back["draft"]["subject"] == letter["subject"] and back["draft"]["files"] == [pdf] and not back["lost"] and "junk" not in back["draft"] and "paths" not in back["draft"]
assert pdf["id"] in chat.mail_files, "the file can be sent after a restart"
os.rename(chat.mail_files[pdf["id"]]["path"], chat.mail_files[pdf["id"]]["path"] + ".away")
assert ask("draft")["lost"] == ["cat.pdf"]
os.rename(chat.mail_files[pdf["id"]]["path"] + ".away", chat.mail_files[pdf["id"]]["path"])
ask("draft", draft=None)
assert ask("draft") == {"draft": None, "lost": []} and ask("state")["draft"] is None
ask("draft", draft={**letter, "files": [pdf]})

# a send: asked first, once, only the frozen words, logged, the rest kept
refused("send", "out of date", id="nope")
q = ask("ask", **letter)
assert not SENT
ask("send", id=q["id"])
refused("send", "out of date", id=q["id"])
wait()
assert [s[1] for s in SENT] == ["asha@x.test", "ravi@x.test"] and SENT[0][3].startswith("Dear Asha") and SENT[0][4] == ["cat.pdf"]
assert ask("state")["draft"] is None, "a sent mail never comes back as unfinished"
assert ask("sent")["total"] == 1 and "asha@x.test" in ask("sent_export")["csv"]
assert ask("sent_one", id=0)["sent"] == ["asha@x.test", "ravi@x.test"]
rest = ask("job", do="rest")["letter"]
assert [r["email"] for r in rest["list"]] == ["bad@x.test"] and rest["files"]
assert chat.notes and "always count as enquiries" in chat.notes[-1]["text"]

# stop, and one send at a time
hold.clear()
ask("send", id=ask("ask", **{**letter, "policy": {}})["id"])
refused("ask", "already running", **letter)
ask("job", do="stop")
hold.set()
wait()
assert len(SENT) == 2 and ask("job")["job"]["left"] == 3

# cut short by a restart: what went out is still in the record
M._journal(chat.cfg(), {"to": people, "subject": "Half", "body": "x", "attachments": [], "list_name": "", "sender": "s@aarav.test", "sent": ["asha@x.test"], "failed": []})
M.recover(chat.cfg())
M.recover(chat.cfg())
assert [e["subject"] for e in sent_log.load(chat.cfg())].count("Half") == 1

# from the server
assert ask("server_info")["plan"]["limits"]["addresses"] == 2
srv = {**letter, "server": True, "box": {"followups": [{"after_days": 3, "body": "Hi {name}"}]}, "rotation": {"s@aarav.test": 10, "t@aarav.test": 60},
       "versions": [{"subject": v[0]["subject"], "body": v[0]["body"]}]}
assert "t@aarav.test" in ask("look", **srv)["rotation_warn"]
refused("ask", "1 follow-up", **{**srv, "box": {"followups": [{"body": "a"}, {"body": "b"}]}})
refused("ask", "address", **{**srv, "rotation": {}})
out = ask("send", id=ask("ask", **srv)["id"])
made = [x for r, x in SERVER if r == "email/blasts/create"]
assert out["started"] and sorted(m["daily_cap"] for m in made) == [10, 60] and sum(len(m["recipients"]) for m in made) == 3 and len(made[0]["versions"]) == 2
assert ask("compose")["server"] and ask("server")["blasts"][0]["state"] == "sending"
ask("control", do="pause", id="b1")
assert SERVER[-1][0] == "email/blasts/pause"
ask("send", id=ask("ask", **{**letter, "list": people[:1]})["id"])
wait()
assert not ask("compose")["server"] and ask("state")["uses_server"], "a server send stays on the first screen after a normal send"

# reminders: nobody is mailed until it is switched on and confirmed; a late addition asks first
SENT.clear()
yesterday, later = ((dt.date.today() + dt.timedelta(days=n)).strftime("%d/%m/%Y") for n in (-3, 30))
refused("rem_add", "date", name="A", email="a@x.test", deadline="soon")
r = ask("rem_add", name="Asha", email="asha@x.test", deadline=yesterday)
refused("rem_switch", "subject", on=True)
w = ask("rem_write", about="Payment", details="invoice")
ask("rem_save", about="Payment", details="invoice", sender="s@aarav.test", where="pc", **w)
assert ask("rem_switch", on=True)["ask"]["from"] == "s@aarav.test" and not R.load(chat.cfg())["on"] and not SENT


def mailed(n):
    for _ in range(250):
        if len(SENT) >= n and not M._checking.locked():
            return
        time.sleep(0.02)
    raise AssertionError(SENT)


ask("rem_switch", on=True, ok=True)
mailed(1)
refused("rem_save", "off", subject="x")
assert up("p.csv", f"Name,Email,Deadline\nRavi,ravi@x.test,{yesterday}\n".encode(), "people") == {"late": 1} and len(ask("reminders")["people"]) == 1
assert len(up("p.csv", f"Name,Email,Deadline\nRavi,ravi@x.test,{yesterday}\n".encode(), "people", ok=True)["people"]) == 2
mailed(2)
one = ask("rem_add", name="Om", email="om@x.test", deadline=later)["people"][-1]
ask("rem_edit", id=one["id"], field="done", value=True)
refused("rem_retry", "failed", ids=[one["id"]])
assert len(ask("rem_remove", ids=[one["id"]])["people"]) == 2
ask("rem_check")
time.sleep(0.3)
assert len(SENT) == 2 and "off" in ask("rem_switch", on=False)["say"], "each person once"

# Prism Today, and the plan
assert more.mail_place("open outreach reminders") == {"tab": "reminders"} and more.mail_place("open whatsapp campaigns") is None
chat.asking = ""
assert chat.text("open email outreach")["mail"] == {"tab": "home"}
ask("from_chat"), ask("state")
plan.discard("email")
refused("state", "plan")
print("ALL CHECKS PASSED")
sys.stdout.flush()
os._exit(0)
