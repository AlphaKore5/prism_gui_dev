"""The whole conversation with a pretend mailbox, AI and mail server.

    python devtools/webchat/selfcheck.py

Nothing goes online. It runs in a temporary folder.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from email.message import EmailMessage
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")            # a Windows console cannot print the bullets otherwise

os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-chat-check-")
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import licensing  # noqa: E402

SENT: list = []


def mail(n, sender, subject, body):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "s@aarav.example", subject, f"<{n}@x>"
    m["Date"] = "Sat, 19 Dec 2026 10:00:00 +0530"
    m.set_content(body)
    return CB.get_inbox().parse_message(m.as_bytes(), uid=n)


INBOX = [mail(1, "Hiren Mehta <purchase@mehta.example>", "Enquiry", "Please quote BR-12 - 200 nos."),
         mail(2, "Om <om@om.example>", "Enquiry", "Need BR-12 2 dozen pieces.")]


def fake_ai(role, prompt, **kw):
    if '"lines":[' in prompt:
        return '{"lines":[]}'
    if '"set":[' in prompt:
        return '{"set":[{"n":1,"qty":250,"rate":999}]}'
    if "Rewrite this email" in prompt:
        return "\n".join(f"=== VERSION {i} ===\nSubject: New catalogue ({w})\n\nDear {{name}},\nOur {w} catalogue is attached.\n"
                         for i, w in enumerate(("new", "latest", "fresh", "updated", "recent"), 1))
    if "Write one short business email" in prompt:
        return "Subject: New catalogue\nDear {name},\nOur new catalogue is attached."
    if '"intent"' in prompt:
        return '{"intent":"other"}'
    numbers = re.findall(r"(?im)^\W*(?:email|mail)\s*(\d+)", prompt)
    if numbers:
        return "\n".join(f"{n}: inquiry" for n in numbers)
    return "{}" if kw.get("json_mode") else "1: inquiry\n2: inquiry"


from licensing import store  # noqa: E402
assert store.secretstore.store_key("x") is False and store.secretstore.fetch_key() == "", "the Keychain stays out"
CB.ai_client.chat = fake_ai
licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: True)
CB.get_inbox().discover = lambda a, p, host="": ({"address": a, "password": p, "host": "imap.example", "port": 993}, "")
CB.mailer.verify = lambda cfg: ""
from addons.email import domaincheck  # noqa: E402
domaincheck.check = lambda address: {"ok": True, "items": []}
import setup_steps as S  # noqa: E402
CB.get_inbox().fetch_new = lambda cfg, state=None, **k: (INBOX[:], state or CB.get_inbox().State(1, 2), "")


def fake_send(cfg, recipients, subject, body, files, **k):
    SENT.append((recipients[0]["email"], subject, [f["name"] for f in files]))
    return [r["email"] for r in recipients], []


CB.mailer.send_bulk = fake_send


def button(reply, label):
    return next(b for b in reply["buttons"] if b["label"].startswith(label))


def press(reply, label):
    b = button(reply, label)
    return chat.do(b["do"], b["args"])


def show(title, reply):
    print(f"\n--- {title}\n{reply['text'][:420]}\n  [{' | '.join(b['label'] for b in reply['buttons'])}]")
    return reply


chat.submit("mail", {"address": "s@aarav.example", "password": "pw", "imap": "", "smtp": ""})
chat.submit("company", {"company": "Aarav Precision", "signature": "Aarav", "payment": "50% advance", "delivery": "12 days"})
chat.upload("rates", "rates.csv", b"Code,Description,Unit,Rate\nBR-12,L bracket 12 mm,nos,310\n")

show("any enquiries?", chat.text("are their any inquiries?"))
chat.focus = chat.rows()[0]["Inquiry no"]
show("who", chat.text("who is it from?"))
show("what", chat.text("what are the materials is he asking for"))
q = show("yes prepare", chat.text("yes"))
assert q.get("doc") and "73,160" in q["text"] and not SENT, "a draft must be shown, and nothing sent"
q = show("change", chat.text("make the qty 250"))
assert "91,450" in q["text"], "qty changed; the AI's own rate 999 must be ignored"
old = button(q, "Yes, send")["args"]["id"]
assert not SENT
show("yes", chat.text("yes"))
assert len(SENT) == 1 and SENT[0][0] == "purchase@mehta.example" and SENT[0][2][0].endswith(".pdf")
show("yes again", chat.confirm(old))
assert len(SENT) == 1, "one yes, one send"

chat.open(chat.rows()[1]["Inquiry no"])
r = show("2 dozen", chat.prepare())
assert "not sure" in r["text"] and chat.pending is None, "a doubtful quantity is asked about, not sent"
r = show("24", chat.text("24"))
assert "8,779.20" in r["text"]
show("not an enquiry", chat.text("this is not an inquiry forget this"))
assert len(chat.rows()) == 1 and chat.pending is None and len(SENT) == 1

show("outreach", chat.text("send my customers the update about our new catalogue please"))
show("csv", chat.upload("csv", "people.csv", b"email,name\na@one.example,Asha\nb@two.example,Bharat\n"))
s = show("sample", chat.text("yes"))
v = show("versions", press(s, "Good"))
p = show("approve", press(v, "Approve"))
assert p.get("form"), "pace is asked the first time"
c = show("pace", chat.submit("pace", {"per_day": "50", "gap": "1"}))
assert len(SENT) == 1
show("yes send", chat.text("yes"))
for _ in range(100):
    if not chat.job["running"]:
        break
    time.sleep(0.1)
show("progress", chat.progress())
assert len(SENT) == 3 and chat.out["recipients"] == []
for name in ("inquiries", "outreach", "settings"):
    chat.view(name)
# every line GUIDE.md teaches goes where it says
PHRASES = {
    "check": ["any enquiries?", "are there any inquiries?", "did any new mail come?"],
    "who": ["who is it from?", "who sent it?"],
    "what": ["what is he asking for?", "what materials is he asking for?"],
    "prepare": ["prepare the quotation", "make a quotation"],
    "change": ["make the qty 250", "change rate to 300", "give 5% discount", "delivery 7 days", "remove item 2"],
    "forget": ["this is not an enquiry", "forget this"],
    "outreach": ["mail my customers about our new catalogue", "I have a CSV, send them an update about our new product"],
    "whatsapp": ["show whatsapp chats"],
    "leads_ask": ["find buyers in Vadodara"],
}
went = []
for name in PHRASES:
    setattr(chat, name, lambda *a, _n=name, **k: went.append(_n) or {"text": "", "buttons": []})
for name, lines in PHRASES.items():
    for line in lines:
        chat.draft, chat.pending, chat.asking, chat.offer, went[:] = {"lines": []}, None, "", "", []
        chat.text(line)
        assert went == [name], f"{line!r} went to {went}, not {name}"
assert "not on the web yet" in chat.text("make me a BOQ")["text"]
# Prism Today asks once, remembers, and does not swallow a request as an answer
for name in PHRASES:                                     # the real methods back
    delattr(chat, name)
r = show("first question", chat.__class__.hello(chat))
assert chat.asking == "profile:sells", "the business name is already known from setup: " + chat.asking
r = chat.text("brackets and fasteners")
assert chat.detail("sells") == "brackets and fasteners"
typed = {"phone": "98250 00000", "website": "aarav.example", "signature": "Rahul Shah", "address": "Plot 12, GIDC Makarpura",
         "buyers": "panel builders", "area": "Gujarat", "contact": "98250 00000", "gstin": "24AAACA1234A1Z5"}
for _ in range(40):
    if not chat.asking.startswith("profile:"):
        break
    key = chat.asking.split(":")[1]
    step = S.BY_KEY[key]
    if key in typed:
        r = chat.text(typed[key])
    elif step.kind == "screen":
        r = chat.do("step_done", {"key": key})
    elif step.choices:
        r = press(r, step.choices[0][0])
    else:
        r = chat.text("skip")
assert "Setup is done" in r["text"], r["text"]
cfg = chat.cfg()
assert cfg["inquiry"]["terms"]["gst_percent"] == 18 and cfg["inquiry"]["followup_days"] == 2
assert cfg["inquiry"]["profile"]["prepared_by"] == cfg["inquiry"]["signature"] == "Aarav", "a name given once is used for both"
assert cfg["inquiry"]["profile"]["state"], "the state comes from the GSTIN"
assert "aarav.example" in cfg["inquiry"]["knowledge"]["own_domains"], "your own domain is worked out, not asked"
assert cfg["email"]["send"]["max_per_day"] == 50, "a pace already chosen is not asked again"
assert chat.next_question() is None, "never asked twice"
chat.change_detail("delivery")
chat.text("7 days")
assert chat.cfg()["inquiry"]["terms"]["delivery"] == "7 days"
chat.change_detail("area")
went = []
chat.check = lambda *a, **k: went.append("check") or {"text": "", "buttons": []}
chat.text("any enquiries?")
assert went == ["check"] and chat.detail("area") == "Gujarat", "a question was taken as the answer"
del chat.check
assert "Your setup" in chat.text("setup")["text"]

# who you mailed becomes who Email Inquiries listens for
offer = chat.notes.pop()
assert "2 companies" in offer["text"], offer["text"]
chat.do("list_new", {})
r = chat.text("Vadodara dealers")
r = press(r, "Yes, put them first")
cfg = chat.cfg()
assert {"one.example", "two.example"} <= set(cfg["inquiry"]["knowledge"]["customers"])
assert chat.priority_of("purchase@one.example") == "Vadodara dealers"
assert S.member("someone@gmail.com") == "someone@gmail.com", "never all of Gmail"
# Prism Today opens the WhatsApp dashboard where it is asked to
from more import wa_place  # noqa: E402
assert wa_place("open whatsapp campaigns")["tab"] == "campaigns"
assert wa_place("show my orders")["args"]["sub"] == "orders"
assert wa_place("open WhatsApp business hours")["args"]["sub"] == "replies"
assert wa_place("open whatsapp")["tab"] == "inbox"
assert wa_place("any enquiries?") is None and wa_place("show me the quotation") is None
chat.change_detail("company")
r = chat.text("open whatsapp templates")
assert chat.detail("company") != "open whatsapp templates", "a request was saved as the business name"
assert r["wa"]["tab"] == "templates" and r["wa"]["now"], r

# ── a quotation never goes twice ──
TRIES: list = []


def failing(why):
    def send(cfg, recipients, *a, **k):
        TRIES.append(recipients[0]["email"])
        return [], [(recipients[0]["email"], why)]
    return send


def enquiry(uid, address):
    INBOX.append(mail(uid, f"Buyer <{address}>", "Enquiry", "Please quote BR-12 - 100 nos."))
    chat.asking = ""
    chat.check()
    return next(r for r in chat.rows() if r["Email"] == address)["Inquiry no"]


def yes_send(no):
    chat.open(no)
    return chat.confirm(button(chat.prepare(), "Yes, send")["args"]["id"])


def quoted(no):
    return CB.get_register().find(chat.rows(), no).get("Quotation no")


one = enquiry(3, "buy@kiran.example")
CB.mailer.send_bulk = failing("550 no such mailbox")
assert yes_send(one)["text"].startswith("Not sent: 550") and not quoted(one)
CB.mailer.send_bulk = failing("Connection unexpectedly closed: timed out")      # refused before: it may be tried again
r = show("the server goes quiet", yes_send(one))
assert "can't tell" in r["text"] and len(TRIES) == 2 and not quoted(one), r["text"]
CB.mailer.send_bulk = fake_send
before = len(SENT)
r = show("asked again", yes_send(one))
assert "can't tell" in r["text"] and len(SENT) == before, "it may have gone, so it must not be sent again"
press(r, "It went")
assert quoted(one) and len(SENT) == before
assert "already noted" in press(r, "It went")["text"]

two = enquiry(4, "buy@nila.example")
CB.mailer.send_bulk = failing("timed out")
r = yes_send(two)
press(r, "It didn't")
CB.mailer.send_bulk = fake_send
assert yes_send(two)["text"].startswith("Sent quotation") and quoted(two) and len(SENT) == before + 1

three = enquiry(5, "buy@ojas.example")                  # it goes, and the register cannot be written
register = CB.get_register()
save, register.save_merged = register.save_merged, lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
assert yes_send(three)["text"].startswith("Sent quotation") and not quoted(three)
register.save_merged = save
r = show("the register missed it", yes_send(three))
assert "already gone" in r["text"] and quoted(three) and len(SENT) == before + 2

print("\nALL CHECKS PASSED")
