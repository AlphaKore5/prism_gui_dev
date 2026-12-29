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
