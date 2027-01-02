"""One list of people: the same person is joined, a stranger is not, and whoever we wrote to comes first when they answer.

    python devtools/webchat/selfcheck_people.py

Nothing goes online. It runs in a temporary folder.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-people-check-")
os.environ["PRISM_WHATSAPP_DEMO"] = "1"
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import leads_web  # noqa: E402
import licensing  # noqa: E402
from addons.leads import contacts  # noqa: E402
from prospector.models import Lead  # noqa: E402

SENT: list = []
BOX: list = []
HAS = ("inbox", "email", "reel", "leads", "marketing")
licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: f in HAS)
licensing.has = lambda f: f in HAS


def fake_ai(role, prompt, **kw):
    numbers = re.findall(r"(?im)^\W*(?:email|mail)\s*(\d+)", prompt)
    if numbers:
        return "\n".join(f"{n}: other" for n in numbers)          # the sorting AI is unsure: an answer must still be seen
    return "{}" if kw.get("json_mode") else "Subject: New valves\nDear {name}, we have new valves."


def fake_send(cfg, recipients, subject, body, files, **k):
    SENT.append((recipients[0]["email"], subject))
    return [r["email"] for r in recipients], []


CB.ai_client.chat = fake_ai
CB.mailer.send_bulk = fake_send
CB.mailer.verify = lambda cfg: ""
CB.get_inbox().discover = lambda a, p, host="": ({"address": a, "password": p, "host": "imap.example", "port": 993}, "")
CB.get_inbox().fetch_new = lambda cfg, state=None, **k: (BOX[:], state or CB.get_inbox().State(1, 2), "")
from addons.email import domaincheck  # noqa: E402
domaincheck.check = lambda address: {"ok": True, "items": []}
chat.submit("mail", {"address": "s@aarav.example", "password": "pw", "imap": "", "smtp": ""})
chat.submit("company", {"company": "Aarav", "signature": "Aarav", "payment": "", "delivery": ""})
chat.asking = ""

# Leads saves four people; the office line of one company is on two of them
store = leads_web.folder(chat.cfg(), "contacts")
office = {"phones": [{"number": "+912652334455", "kind": "landline"}], "location": "Vadodara, Gujarat"}
found = [Lead(name="Hiren Mehta", company="Mehta Panels Pvt Ltd", email="hiren@mehta.example", phone="98250 11111", extra={"location": "Vadodara, Gujarat"}),
         Lead(name="Asha Rao", company="Volt Works", email="asha@volt.example", phone="+912652334455", extra=dict(office)),
         Lead(name="Om Shah", company="Volt Works", phone="+912652334455", extra=dict(office)),
         Lead(name="Ravi Jain", company="Surat Controls", email="ravi@surat.example", extra={"location": "Surat, Gujarat"}),
         Lead(name="Do Notmail", company="Gone Ltd", email="gone@gone.example")]
contacts.save(store, found, via="save")
contacts.set_stage(store, found[4], "Do Not Contact")
chat.refresh_people()
book = chat.book
ids = book.leads()
assert len(ids) == 4, "one record each; a shared office number joined two people, or 'do not contact' was offered"
assert [r["name"] for r in book.rows(ids) if r["mobile"]] == ["Hiren Mehta"], "a landline is not a WhatsApp number"

# "send this to these": the list, the sample, the yes, all as usual
r = chat.text("mail my leads in Vadodara about our new valves")
assert "2 people on the mail list" in r["text"] and "1 person left out" in r["text"], r["text"]
assert {p["email"] for p in chat.out["recipients"]} == {"hiren@mehta.example", "asha@volt.example"} and chat.out["about"] == "our new valves" and not SENT
chat.submit("pace", {"per_day": "50", "gap": "1"})
r = chat.do("approve", {})
chat.do("confirm", {"id": chat.pending["id"]})
while chat.job["running"]:
    time.sleep(0.1)
assert len(SENT) == 2
chat.refresh_people()
subject = SENT[0][1]
assert book.wrote_to("hiren@mehta.example")["subject"] == subject and book.wrote_to("accounts@mehta.example"), "someone else at the company counts too"
assert not book.wrote_to("x@stranger.example")
r = chat.text("mail my leads about the exhibition")
assert "2 of them had a mail from you before" in r["text"], r["text"]
chat.reach_mail(fresh=True)
assert [p["email"] for p in chat.out["recipients"]] == ["ravi@surat.example"], "written to before, and still on the list"
assert "Do Notmail" not in str(chat.text("people")), "a removed person is shown"
print("leads go to the mail list; nobody left out comes back")


def mail(n, sender, subject, body, days=0, **heads):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "s@aarav.example", subject, f"<{n}@x>"
    m["Date"] = format_datetime(datetime.now().astimezone() + timedelta(minutes=5) - timedelta(days=days))
    for k, v in heads.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return CB.get_inbox().parse_message(m.as_bytes(), uid=n)


BOX[:] = [mail(1, "Hiren Mehta <hiren@mehta.example>", "Quotation needed", "Please quote 20 valves."),
          mail(2, "Asha Rao <asha@volt.example>", "Re: New valves", "Do you also deliver to Surat?"),
          mail(3, "Shop <shop@stranger.example>", "Hello", "Buy our pens."),
          mail(4, "Asha Rao <asha@volt.example>", "Old mail", "Written long before.", days=30),
          mail(5, "Asha Rao <asha@volt.example>", "Out of office", "I am away.", Auto_Submitted="auto-replied")]
r = chat.check()
assert "★ Hiren Mehta" in r["text"] and f'you sent "{subject}"' in r["text"], r["text"]
assert [a["subject"] for a in book.answers()] == ["Re: New valves"], "an answer was lost, or a stranger, a robot or an old mail was taken for one"
tasks = next(g for g in chat.work()["groups"] if g["page"] == "inquiries")["tasks"]
assert tasks[0]["text"].startswith("★ Enquiry from Hiren") and tasks[1]["text"].startswith("★ Asha Rao answered"), [t["text"] for t in tasks]
chat.check()
assert len(book.answers()) == 1, "read twice, listed twice"
answer = book.answers()[0]["id"]
assert "deliver to Surat" in chat.do("answer_see", {"id": answer})["text"]
r = chat.do("answer_reply", {"id": answer})
assert len(SENT) == 2, "a reply left without a yes"
chat.do("confirm", {"id": chat.pending["id"]})
assert SENT[-1][0] == "asha@volt.example" and not book.answers()
book.settle(answer, "new")
before = len(chat.rows())
assert "deliver to Surat" in chat.do("answer_enquiry", {"id": answer})["text"]
assert len(chat.rows()) == before + 1
told = chat.text("what do we know about Asha Rao")["text"]
assert "they answered" in told and "Enquiry INQ" in told, told
print("whoever we wrote to comes first when they answer")

# WhatsApp: asked about consent, saved under a tag, shown with its cost, sent only on a yes
r = chat.text("whatsapp my leads in Vadodara")
assert "Did these people agree?" in r["text"], r["text"]
chat.do("reach_agreed", {})
r = chat.text("enquiry form")
assert "saved in WhatsApp under the tag leads-" in r["text"], r["text"]
assert all(b["args"].get("tag", "").startswith("leads-") for b in r["buttons"] if b["do"] == "wa_template"), "the campaign would go to every contact"
assert book.known_number("919825011111")["name"] == "Hiren Mehta"
print("WhatsApp takes the same people, with the consent question")

# numbers pasted in the chat, a message with blanks, and nothing before the yes
CALLS, real_wa = [], chat._wa
chat._wa = lambda route, **d: (CALLS.append((route, d)), real_wa(route, **d))[1]
r = chat.text("whatsapp these numbers: Ravi Patel 98250 22222, Meena 9898033333, 9898033333, 12345678")
assert "2 people with a mobile number" in r["text"] and "12345678" in r["text"] and "agree" in r["text"], r["text"]
assert not any(c[0].startswith("contacts/") for c in CALLS), "saved before the owner said they agreed"
chat.do("reach_agreed", {})
r = chat.text("shop counter")
b = next(b for b in r["buttons"] if b["do"] == "wa_template")
r = chat.do("wa_template", b["args"])
assert "What goes in {{1}}" in r["text"], r["text"]
r = chat.do("wa_blank", {"source": "first_name"})
assert "[first name]" in r["text"] and "{{2}}" in r["text"], r["text"]
r = chat.text("steel gates")
assert "steel gates" in r["text"] and "Send it now?" in r["text"], r["text"]
made = next(d for c, d in CALLS if c == "campaigns/create")
assert made["variables"] == {"1": {"source": "field", "field": "first_name"}, "2": {"source": "static", "value": "steel gates"}} and made["audience"]["tags"][0].startswith("list-"), made
assert not any(c == "campaigns/launch" for c, _d in CALLS)
chat.do("confirm", {"id": chat.pending["id"]})
assert sum(c == "campaigns/launch" for c, _d in CALLS) == 1
who = book.known_number("919825022222")
assert who["name"] == "Ravi Patel" and [m["channel"] for m in book.story(who["id"])["messages"]] == ["whatsapp"], who
r = chat.upload("wacsv", "dealers.csv", "Name,Mobile,City\nOm,9825044444,Surat\nJay,9825055555,\n".encode())
assert "2 people with a mobile number" in r["text"] and chat.these["sheet"]["details"] == ["City"], (r["text"], chat.these)
assert "heading must be" in chat.upload("wacsv", "x.csv", b"Colour,Size\nred,2\n")["text"]
assert "Paste the numbers" in chat.text("send a whatsapp message to a list of numbers")["text"]
chat.asking = ""

# one CSV serves mail and WhatsApp; the attached file opens the WhatsApp message
def pressed(reply, do):
    return next((b for b in reply["buttons"] if b["do"] == do), None)


chat.out.update(recipients=[], files=[], versions=[], about="", subject="", body="")
CALLS.clear()
assert "Give me the list first" in chat.text("whatsapp this attachment to the csv")["text"]
BOTH = b"Name,Email,Mobile\nOm,om@one.example,9825044444\nJay,jay@two.example,9825055555\n"
r = chat.upload("csv", "both.csv", BOTH)
assert "2 email addresses and 2 mobile numbers" in r["text"] and pressed(r, "list_mail") and pressed(r, "list_wa"), r
chat.upload("attach", "catalogue.pdf", b"%PDF-1.4 x")
r = chat.text("whatsapp this attachment to the csv i gave you")
assert "2 people with a mobile number" in r["text"] and not chat.out["about"], (r["text"], chat.out)
assert "Email them, or WhatsApp them" in chat.text("broadcast this")["text"]
assert "2 addresses found" in chat.text("by email")["text"] and chat.asking == "about"
assert "2 people with a mobile number" in chat.text("whatsapp this file to the csv")["text"]
chat.do("reach_agreed", {})
r = chat.text("shop counter")
assert "None of your approved messages can carry catalogue.pdf" in r["text"] and pressed(r, "wa_make"), r
chat.do("wa_make", {})
r = chat.text("send our new 2027 catalogue, ask for a quotation")
assert "Hello [first name]" in r["text"] and "approval" in r["text"] and not any(c == "templates/create" for c, _d in CALLS), r
r = chat.do("confirm", {"id": chat.pending["id"]})
assert "Sent to Meta" in r["text"], r
new = next(d for c, d in CALLS if c == "templates/create")
assert new["components"][0]["format"] == "DOCUMENT" and new["components"][0]["example"]["header_handle"][0], new
assert "Still waiting" in chat.broadcast("x")["text"]
from addons.whatsapp import demo_platform  # noqa: E402
next(t for t in demo_platform._state()["templates"] if t["name"] == new["name"])["status"] = "APPROVED"       # Meta said yes
CALLS.clear()
r = chat.broadcast(next(iter([chat.filling.get("tag") or ""])))
b = pressed(r, "wa_template")
assert b["label"] == "📎 " + new["name"], r
r = chat.do("wa_template", b["args"])
assert "What goes in {{1}}" in r["text"], r                       # the file went in by itself
r = chat.do("wa_blank", {"source": "first_name"})
made = next(d for c, d in CALLS if c == "campaigns/create")
assert made["variables"]["header"]["asset_id"] and "📎 catalogue.pdf" in r["text"] and not any(c == "campaigns/launch" for c, _d in CALLS), (made, r["text"])
r = chat.do("wa_refile", {})
assert "opens with a document" in r["text"] and pressed(r, "upload")["args"]["kind"] == "wafile", r
assert "is not one" in chat.upload("wafile", "photo.png", b"x")["text"]
assert "📎 new.pdf" in chat.upload("wafile", "new.pdf", b"%PDF-1.4 y")["text"]
chat.do("cancel", {})
assert "2 people with a mobile number" in chat.upload("csv", "phones.csv", b"Name,Mobile\nOm,9825044444\nJay,9825055555\n")["text"]
assert chat.list_words("Mail my customers about our new catalogue") is None and chat.list_words("our new price list, ask for a quotation") is None

# a size is not a quantity
from decimal import Decimal  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402
from chat import sizes_not_counts  # noqa: E402
assert sizes_not_counts([NS(quantity=Decimal(12))], "Please quote 200 nos L bracket 12 mm BR-12.") and \
    not sizes_not_counts([NS(quantity=Decimal(200))], "Please quote 200 nos L bracket 12 mm BR-12.") and not sizes_not_counts([NS(quantity=Decimal(12))], "12 nos of the 12 mm bracket")

# every address and every version used about equally, and not always the same pair
import email_config  # noqa: E402
import chat as chat_module  # noqa: E402
SENT, real_bulk, real_active, real_pol, real_sleep = [], CB.mailer.send_bulk, email_config.active_senders, email_config.send_policy, chat_module.time.sleep
CB.mailer.send_bulk = lambda cfg, rec, sub, body, files, **k: (SENT.append((cfg["email"]["email"] if "email" in cfg["email"] else str(cfg["email"].get("address")), sub)), ([x["email"] for x in rec], []))[1]
email_config.active_senders = lambda cfg: [{"address": f"s{i}@d{i}.example", "password": "x", "host": "h", "port": 465} for i in range(5)]
email_config.send_policy = lambda cfg: {"gap_seconds": 0, "jitter_seconds": 0, "max_per_run": 0, "max_per_day": 50}
chat.out.update(recipients=[{"email": f"p{i}@x.example", "name": ""} for i in range(100)], versions=[(f"v{i}", "b") for i in range(5)], files=[])
chat._send_campaign({"count": 100})
for _ in range(400):
    if not chat.job["running"]:
        break
    real_sleep(0.05)
from collections import Counter  # noqa: E402
assert len(SENT) == 100 and set(Counter(v for _a, v in SENT).values()) == {20} and set(Counter(a for a, _v in SENT).values()) == {20}, (chat.job, Counter(SENT))
assert len(set(SENT)) > 12, Counter(SENT)
CB.mailer.send_bulk, email_config.active_senders, email_config.send_policy = real_bulk, real_active, real_pol
chat.out.update(recipients=[], versions=[], files=[])
chat.job = {"running": False, "sent": 0, "failed": 0, "total": 0, "stop": False, "note": ""}
print("one CSV for mail and WhatsApp, the file in the message, sizes, and the shared-out send")

# a campaign started on the WhatsApp screen: on each person's history once, and one set for later on the calendar
later = (datetime.now().astimezone() + timedelta(days=3)).isoformat()
page = [{"phone": "919825011111", "name": "Hiren", "status": "read"}, {"phone": "919825066666", "name": "New Person", "status": "delivered"}, {"phone": "919825077777", "name": "Left Out", "status": "skipped"}]
listed = [{"id": "m1", "name": "Diwali by hand", "status": "done", "sent": 2, "failed": 0, "started_at": "2026-12-20T05:00:00+00:00", "kind": "broadcast"},
          {"id": "m2", "name": "New year", "status": "scheduled", "sent": 0, "schedule_at": later}]
asked = []
chat._wa = lambda route, **d: (asked.append(route), {"campaigns": listed} if route == "campaigns/list" else {"recipients": page})[1]
for _ in range(2):
    chat._read_sent = 0.0
    chat.read_campaigns()
hiren = book.story(book.known_number("919825011111")["id"])["messages"]
assert [m["subject"] for m in hiren].count("Diwali by hand") == 1 and asked.count("campaigns/recipients") == 1, (hiren, asked)
assert book.known_number("919825066666")["name"] == "New Person" and book.known_number("919825077777") is None
shown = chat.calendar()
assert any("New year" in row[2] and row[1] == "WhatsApp" for row in shown["table"]["rows"]), shown
chat._wa = real_wa
print("WhatsApp: pasted numbers, a CSV, blanks, history and the calendar")

# do not contact: off the chat's list and off the Outreach page's
import mail_web as M  # noqa: E402
from addons.email import server_send  # noqa: E402
HANDED = []


def fake_server(route, data):
    HANDED.append((route, data))
    if route == "email/mailboxes/connect":
        return {"mailbox": {"id": data["address"], "address": data["address"]}}
    if route == "email/blasts/create":
        return {"blast": {"id": "b1", "total": len(data["recipients"])}, "skipped": []}
    return {"plan/get": {"plan": {"limits": {"addresses": 2, "versions": 5, "followups": 1}}}, "email/mailboxes/list": {"mailboxes": []}, "email/blasts/list": {"blasts": []}}.get(route, {})


server_send.set_transport(fake_server)
chat.out.update(recipients=[{"email": "gone@gone.example", "name": "Do Notmail"}, {"email": "ravi@surat.example", "name": "Ravi"}], subject="Hello", body="Dear {name},\nNew valves.", versions=[], files=[], about="valves")
r = chat.do("approve", {})
assert "1 left out" in r["text"] and "People now: 1 of 1" in r["text"], r["text"]
got = M.call(chat, "look", {"list": [{"email": "gone@gone.example"}, {"email": "a@b.example"}], "subject": "x", "body": "y"}, server.LOCK)["reply"]
assert got["people"] == 1 and "do not contact" in got["who"], got

# the same send through the Outreach page's own sender: office hours and a follow-up, after a yes
with server.LOCK:                                       # as the server calls it: a second look for the lock would hang here
    r = chat.do("outreach_server", {})
    assert "Follow-up 1" in r["text"] and "When:" in r["text"] and "ravi@surat.example" in r["text"], r["text"]
    assert not any(c == "email/blasts/create" for c, _d in HANDED), "handed over without a yes"
    r = chat.do("confirm", {"id": chat.pending["id"]})
blast = next(d for c, d in HANDED if c == "email/blasts/create")
assert [p["email"] for p in blast["recipients"]] == ["ravi@surat.example"] and len(blast["followups"]) == 1 and not chat.out["recipients"], (blast, r)
print("bulk mail goes through Outreach's sender; do not contact is kept")
print("ALL PASSED")
