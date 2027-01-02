"""The shared task list: chat, sidebar and the desktop's own files must agree, and nothing may go twice.

    python devtools/webchat/selfcheck_work.py

Nothing goes online. It runs in a temporary folder.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-work-check-")
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import licensing  # noqa: E402
from addons.inquiry import jobs as J  # noqa: E402

SENT: list = []
AI: list = []


def mail(n, sender, subject, body, **heads):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "s@aarav.example", subject, f"<{n}@x>"
    m["Date"] = format_datetime(datetime.now().astimezone() - timedelta(days=20))
    for k, v in heads.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return CB.get_inbox().parse_message(m.as_bytes(), uid=n)


BOX = [mail(1, "Hiren Mehta <purchase@mehta.example>", "Enquiry", "Please quote BR-12 - 200 nos."),
       mail(2, "Om <om@om.example>", "Enquiry", "Need some fancy thing.")]


def fake_ai(role, prompt, **kw):
    AI.append(role)
    numbers = re.findall(r"(?im)^\W*(?:email|mail)\s*(\d+)", prompt)
    if numbers:
        return "\n".join(f"{n}: inquiry" for n in numbers)
    return "{}" if kw.get("json_mode") else "1: inquiry\n2: inquiry"


def fake_send(cfg, recipients, subject, body, files, **k):
    SENT.append((recipients[0]["email"], subject))
    return [r["email"] for r in recipients], []


CB.ai_client.chat = fake_ai
CB.mailer.send_bulk = fake_send
CB.mailer.verify = lambda cfg: ""
CB.get_inbox().discover = lambda a, p, host="": ({"address": a, "password": p, "host": "imap.example", "port": 993}, "")
licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: f in ("inbox", "email", "reel", "leads"))
licensing.has = lambda f: f in ("inbox", "email", "reel", "leads")
from addons.email import domaincheck  # noqa: E402
domaincheck.check = lambda address: {"ok": True, "items": []}
CB.get_inbox().fetch_new = lambda cfg, state=None, **k: (BOX[:], state or CB.get_inbox().State(1, 2), "")


def group(page):
    return next(g for g in chat.work()["groups"] if g["page"] == page)


def task(page, start):
    found = [t for t in group(page)["tasks"] if t["text"].startswith(start)]
    assert found, f"no {start!r} in {[t['text'] for t in group(page)['tasks']]}"
    return found[0]


chat.submit("mail", {"address": "s@aarav.example", "password": "pw", "imap": "", "smtp": ""})
chat.submit("company", {"company": "Aarav Precision", "signature": "Aarav", "payment": "50% advance", "delivery": "12 days"})
chat.upload("rates", "rates.csv", b"Code,Description,Unit,Rate\nBR-12,L bracket 12 mm,nos,310\n")
assert group("inquiries")["tasks"] == []

# a check: what the desktop would have written is written
cfg = chat.cfg()
cfg["inquiry"].setdefault("knowledge", {})["customers"] = ["mehta.example"]
chat.save(cfg)
chat.check()
root = chat.folder
lists = CB.get_worklist().load(root)
assert len(lists["arrived"]) == 2, "every mail is on All mail, as on the desktop"
assert {r.get("Mailbox") for r in chat.rows()} == {"s@aarav.example"}
assert not J.needs_mail(chat.cfg(), datetime.now()), "the clock knows the mail was read"
t = task("inquiries", "Enquiry from Hiren") if any("Hiren" in x["text"] for x in group("inquiries")["tasks"]) else group("inquiries")["tasks"][-1]
assert "price ready" in t["detail"] and t["buttons"][0]["label"] == "Verify", t
print("enquiries are listed, priced by the program")

rows = chat.rows()
rows[0]["Turn"] = "them"
CB.get_register().save(rows, chat.paths().register_csv)
assert len(group("inquiries")["tasks"]) == 1, "an enquiry waiting on the customer is on the owner's list"
rows[0]["Turn"] = ""
CB.get_register().save(rows, chat.paths().register_csv)

# looking costs no AI and changes nothing
AI.clear()
before = {f: open(os.path.join(root, f), "rb").read() for f in os.listdir(root) if os.path.isfile(os.path.join(root, f))}
for _ in range(3):
    chat.work()
assert not AI and not SENT and before == {f: open(os.path.join(root, f), "rb").read() for f in before}

# Verify -> the quotation -> yes: gone from the list, once
q = chat.do("open", t["buttons"][0]["args"])
q = chat.text("yes")
assert q.get("doc") and not SENT
chat.text("yes")
assert len(SENT) == 1 and not any(t["key"] == x["key"] for x in group("inquiries")["tasks"])
assert any("Quotation sent" in d for d in chat.work()["done"]), chat.work()["done"]
print("a quotation leaves only after a yes, and then shows as done")

# a reply is kept on the list the desktop screen reads
row = next(r for r in chat.rows() if r.get("Quotation no"))
BOX[:] = [mail(3, "Hiren Mehta <purchase@mehta.example>", f"Re: Quotation {row['Quotation no']}", "Can you do a better rate?", In_Reply_To="<q@x>")]
chat.check()
assert len(CB.get_worklist().pending(CB.get_worklist().load(root), "replies")) == 1, "a reply was read and then lost"
assert task("inquiries", "Hiren Mehta replied")["go"]["tab"] == "replies"
print("replies are kept")

# a quiet customer: read, then yes, once
CB.get_worklist().resolve(root, "replies", CB.get_worklist().load(root)["replies"][0]["message_id"])
rows = chat.rows()
row = next(r for r in rows if r.get("Quotation no"))
old = date.today() - timedelta(days=9)
for col in ("Quotation date", "Last contact", "Next follow-up"):
    if row.get(col):
        row[col] = old.strftime("%d-%b-%Y")
row["Status"] = CB.get_register().QUOTED
CB.get_register().save(rows, chat.paths().register_csv)
f = task("inquiries", "Follow up with")
assert f["state"] == "yes"
chat.notes.clear()
chat.work_round()
assert len(SENT) == 1, "nothing goes alone unless the owner said so"
assert sum("Follow up" in n["text"] for n in chat.notes) == 1, "the chat says what the sidebar shows"
chat.work_round()
assert sum("Follow up" in n["text"] for n in chat.notes) == 1, "and says it once"
key = f["buttons"][0]["args"]["key"]
seen = chat.do("work_see", {"key": key})
assert "Subject:" in seen["text"] and len(SENT) == 1
chat.do("work_yes", {"key": key})
again = chat.do("work_yes", {"key": key})
assert len(SENT) == 2, "sent twice"
print("a follow-up is read, approved and sent once")

# "remind them" chosen at setup: goes by itself after the wait, never while paused
cfg = chat.cfg()
cfg["inquiry"]["auto_followup"], cfg["inquiry"]["max_reminders"] = True, 3
chat.save(cfg)
rows = chat.rows()
row = next(r for r in rows if r.get("Quotation no"))
for col in ("Quotation date", "Last contact", "Next follow-up"):
    if row.get(col):
        row[col] = old.strftime("%d-%b-%Y")
CB.get_register().save(rows, chat.paths().register_csv)
monday = date.today() + timedelta(days=7 - date.today().weekday())
now = [datetime.combine(monday, datetime.min.time()).replace(hour=11)]      # in sending hours
chat.desk.clock = lambda: now[0]
J.mail_checked(root, now[0])
chat.work_round()
queued = task("inquiries", "Follow up with")
assert queued["state"] == "queued" and len(SENT) == 2, queued
now[0] += timedelta(minutes=11)
chat.do("work_pause", {"on": True})
chat.work_round()
assert len(SENT) == 2, "it sent while paused"
assert "paused" in chat.text("what is pending?")["text"]
chat.text("start again")
chat.work_round()
assert len(SENT) == 2, "after a pause everything waits the full time again"
now[0] += timedelta(minutes=11)
chat.work_round()
assert len(SENT) == 3, "it never went by itself"
chat.work_round()
assert len(SENT) == 3
assert any("by itself" in n["text"] for n in chat.notes)
now[0] += timedelta(minutes=40)
chat.want_mail = False
chat.work_round()
assert chat.want_mail, "nothing goes until the mail has been read again"
print("reminders go by themselves, can be paused, and wait for unread mail")

# a restart keeps the talk and the list still to be mailed; the folder can be moved
chat.out["recipients"] = [{"email": "a@one.example", "name": "Asha"}, {"email": "b@two.example", "name": "Bharat"}]
chat.out["subject"], chat.out["body"], chat.out["versions"] = "Hello", "Dear {name},", [("Hello", "Dear {name},")]
chat.note_said("me", "hello there")
chat.remember()
real_send = CB.mailer.send_bulk
def one_then_stop(*a, **k):
    chat.job["stop"] = True
    return real_send(*a, **k)
CB.mailer.send_bulk = one_then_stop
cfg = chat.cfg()
cfg.setdefault("email", {})["send"] = {"max_per_day": 50, "gap_seconds": 0}
chat.save(cfg)
chat._send_campaign({"count": 2})
for _ in range(100):
    if not chat.job["running"]:
        break
    time.sleep(0.05)
import chat as chat_mod  # noqa: E402
born = chat_mod.Chat(os.path.join(home, "chat"))
assert [r["email"] for r in born.out["recipients"]] == ["b@two.example"], "someone already mailed is back on the list"
assert born.history()["lines"][-1]["text"] == "hello there"
if os.name != "nt":
    assert os.stat(os.path.join(chat.desk.folder, "chat.json")).st_mode & 0o077 == 0
cfg = chat.cfg()
cfg["inquiry"]["folder"] = os.path.join(home, "Moved")
chat.save(cfg)
assert chat.folder.endswith("Moved") and chat.rows() == [], "the chat still reads the old folder"
print("a restart and a moved folder are safe")

# reading the list never waits for the chat
with server.LOCK:
    done = []
    threading.Thread(target=lambda: done.append(chat.work()), daemon=True).start()
    time.sleep(1.5)
    assert done, "the sidebar waited behind the chat"
print("\nALL CHECKS PASSED")
