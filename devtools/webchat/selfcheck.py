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
print("\nALL CHECKS PASSED")
