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
    if '"set":[' in prompt and '"change rate to 300"' in prompt:
        return '{"set":[{"n":1,"rate":300}]}'
    if '"set":[' in prompt and '"give 5% discount"' in prompt:
        return '{"discount_percent":5}'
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
old = button(q, "Send quotation")["args"]["id"]
assert not SENT
show("yes", chat.text("yes"))
assert len(SENT) == 1 and SENT[0][0] == "purchase@mehta.example" and SENT[0][2][0].endswith(".pdf")
show("yes again", chat.confirm(old))
assert len(SENT) == 1, "one yes, one send"

# the one box: a name or a number brings up what is on file, and nothing is sent by looking
mehta, om = chat.rows()[0], chat.rows()[1]
for typed_line in ("mehta", "show quotation for Mehta", mehta["Quotation no"], mehta["Inquiry no"].replace("-", " ")):
    r = show(f"look up {typed_line}", chat.text(typed_line))
    assert mehta["Quotation no"] in r["text"] and r.get("doc"), f"{typed_line!r} did not show the quotation"
    assert "250" in r["text"] and "77,500.00" in r["text"] and "91,450.00" in r["text"], "the figures on the sheet"
    assert "Price from: your price list" in r["text"]
r = show("both ask for BR-12", chat.text("BR-12"))
assert [b["do"] for b in r["buttons"]] == ["lookup_open", "lookup_open", "view"], "two enquiries, so ask which"
r = press(r, "Om")
assert "no quotation yet" in r["text"] and chat.pending is None
r = show("make it from there", press(r, "Make the quotation"))
assert "not sure" in r["text"], "Om wrote 2 dozen, so the quantity is asked about"
assert r["card"]["edit"] == "quantities" and r["card"]["lines"][0]["qty"] == "", "an unsure quantity is left for the owner"
r = show("then 24", chat.text("24"))
assert chat.pending and "8,779.20" in r["text"]
assert "Price from: your price list" in r["text"], "every line says where its price came from"
r = show("a round price", chat.text("change rate to 300"))
assert "8,496.00" in r["text"] and "Price from: a price you gave" in r["text"], "a typed price ending in 0 must be taken"
r = show("discount", chat.text("give 5% discount"))
assert "8,071.20" in r["text"] and "Price from: a price you gave, less 5%" in r["text"]
card = r["card"]
assert card["mail"]["to"] == "om@om.example" and card["totals"][-1] == ["Total with GST", "8071.20"]
fix = lambda qty, rate, **more: chat.do("set_lines", {"row": card["row"], "rev": card["rev"], "lines": [{"qty": qty, "rate": rate}], **more})
for bad in ("", "0", "-5", "nan", "Infinity", "ten"):
    assert "Nothing was changed" in fix("24", bad)["text"], f"{bad!r} was taken as a price"
old_card, old_yes = dict(card), button(r, "Send quotation")["args"]["id"]
r = show("fixed on the card", fix("10", "1,000", payment="Full advance"))
card = r["card"]
assert card["totals"][-1] == ["Total with GST", "11800.00"] and card["terms"]["payment"] == "Full advance"
assert card["lines"][0]["source"] == "a price you gave, less 5%" or card["lines"][0]["source"] == "a price you gave"
assert "no longer open" in chat.confirm(old_yes)["text"] and len(SENT) == 1, "an old card cannot send"
assert "no longer open" in chat.do("set_lines", {"row": old_card["row"], "rev": old_card["rev"], "lines": [{"qty": "1", "rate": "1"}]})["text"]
chat.text("mehta")
assert chat.pending is None, "a draft that left the screen cannot be sent by a later yes"
chat.text("yes")
assert len(SENT) == 1
chat.lookup_make(om["Inquiry no"])
assert chat.asking == "qty"
assert "91,450.00" in chat.text("mehta")["text"] and chat.asking == "", "a name is not a quantity"
chat.lookup_make(om["Inquiry no"])
assert "found nothing" in chat.text("INQ-7")["text"] and chat.pending is None, "nor is a number with INQ on it"
assert "found nothing" in chat.text("INQ/26-27/0099")["text"]
assert chat.lookup("find Zebra Traders") is None and chat.lookup("open whatsapp templates") is None
assert chat.lookup("thank you very much") is None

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
assert "not on the web yet" in chat.text("check this gerber")["text"] and "Attach a DXF" in chat.text("make me a BOQ")["text"]
# Prism Today asks once, remembers, and does not swallow a request as an answer
for name in PHRASES:                                     # the real methods back
    delattr(chat, name)
r = show("first question", chat.__class__.hello(chat))
assert chat.asking == "profile:sells", "the business name is already known from setup: " + chat.asking
r = show("a name while setup asks", chat.text("mehta"))
assert "91,450.00" in r["text"] and chat.asking == "profile:sells" and not chat.detail("sells"), "not saved as what they sell"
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
    return chat.confirm(button(chat.prepare(), "Send quotation")["args"]["id"])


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

# ── a drawing in the chat ──
import io                                                    # noqa: E402
import ezdxf                                                 # noqa: E402


def dxf(units: int) -> bytes:
    """A made-up drawing: two cable tray runs (10 m and 5 m) and three brackets."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = units                          # 4 = millimetres, 0 = the file does not say
    block = doc.blocks.new("L bracket 12 mm")
    block.add_circle((0, 0), 6)
    space = doc.modelspace()
    space.add_line((0, 0), (10000, 0), dxfattribs={"layer": "CABLE TRAY"})
    space.add_line((0, 500), (5000, 500), dxfattribs={"layer": "CABLE TRAY"})
    for x in (1000, 2000, 3000):
        space.add_blockref("L bracket 12 mm", (x, 0))
    out = io.StringIO()
    doc.write(out)
    return out.getvalue().encode("utf-8")


chat.asking = ""
chat.out.update(recipients=[], about="", files=[])
r = show("a drawing", chat.upload("attach", "tray.dxf", dxf(4)))
card = r["card"]
rows = {line["item"]: line for line in card["lines"]}
assert (rows["CABLE TRAY"]["qty"], rows["CABLE TRAY"]["unit"], rows["CABLE TRAY"]["rate"]) == ("15", "m", ""), rows
assert (rows["L bracket 12 mm"]["qty"], rows["L bracket 12 mm"]["rate"]) == ("3", "310"), rows
assert "Total length of the lines on layer CABLE TRAY" in rows["CABLE TRAY"]["note"] and "no price yet" in rows["CABLE TRAY"]["note"]
assert "your price list" in rows["L bracket 12 mm"]["note"] and button(r, "Add rates")["primary"]
assert card["totals"][-1][0] == "Total so far, with GST" and os.path.exists(chat.docs[r["doc"][len("/doc/"):]])
order = [line["item"] for line in card["lines"]]
typed = lambda tray: [{"rate": tray if item == "CABLE TRAY" else "310"} for item in order]
assert "Nothing was changed" in chat.drawing_rates(card["row"], card["rev"], typed("-4"))["text"]
assert "no longer open" in chat.drawing_rates(card["row"], "old", typed("450"))["text"]
r = chat.drawing_rates(card["row"], card["rev"], typed("450"))
rows = {line["item"]: line for line in r["card"]["lines"]}
assert rows["CABLE TRAY"]["amount"] == "6750.00" and "a price you gave" in rows["CABLE TRAY"]["note"], rows
assert "your price list" in rows["L bracket 12 mm"]["note"] and r["card"]["totals"][-1] == ["Total with GST", "9062.40"], r["card"]["totals"]
again = chat.upload("drawing", "tray again.dxf", dxf(4))     # the rate is asked once
assert next(l for l in again["card"]["lines"] if l["item"] == "CABLE TRAY")["rate"] == "450"

r = show("no unit in the file", chat.upload("drawing", "nounit.dxf", dxf(0)))
assert "card" not in r and "what unit" in r["text"]
r = press(r, "mm")
assert next(l for l in r["card"]["lines"] if l["item"] == "CABLE TRAY")["qty"] == "15", r["text"]
assert "what unit" in chat.upload("drawing", "nounit.dxf", dxf(0))["text"], "the unit is never carried to another file"
assert "save it as DXF" in chat.upload("drawing", "plan.dwg", b"AC1027")["text"]
assert "could not read" in show("a broken file", chat.upload("drawing", "bad.dxf", b"not a drawing"))["text"]
assert "only in the Prism app" in chat.upload("drawing", "part.step", b"x")["text"]
assert "Attach a DXF" in chat.text("make me a boq")["text"]
chat.out["about"] = "our new catalogue"                      # a mail being written: a drawing is just its attachment
assert "Attached" in chat.upload("attach", "tray.dxf", dxf(4))["text"]
chat.out.update(about="", files=[])

# ── a send that may or may not have left is never sent again alone ──
import time as clock_time                                    # noqa: E402
from failures import maybe_went                              # noqa: E402

assert maybe_went("Connection unexpectedly closed: timed out") and maybe_went("Couldn't reach Prism's server")
assert not maybe_went("550 no such mailbox")


def slow_for(address):
    def send(cfg, recipients, *a, **k):
        TRIES.append(recipients[0]["email"])
        return ([], [(recipients[0]["email"], "timed out")]) if recipients[0]["email"] == address else ([recipients[0]["email"]], [])
    return send


def wait_for_send():
    for _ in range(200):
        if not chat.job["running"]:
            return
        clock_time.sleep(0.1)
    raise AssertionError("the send did not finish")


chat.out.update(recipients=[{"email": "a@bulk.example", "name": "A"}, {"email": "b@bulk.example", "name": "B"}],
                versions=[("Bulk check", "Hello")], files=[], about="x")
import email_config                                          # noqa: E402
chat.save(email_config.with_send_policy(chat.cfg(), {"gap_seconds": 0.5, "jitter_seconds": 0, "max_per_day": 1000, "max_per_run": 0}))
CB.mailer.send_bulk = slow_for("b@bulk.example")
chat.pending = {"id": "bulk", "kind": "campaign", "count": 2}
chat.confirm("bulk")
wait_for_send()
r = show("one did not answer", chat.progress())
assert not chat.out["recipients"], "a timed-out person must not stay on the list"
assert "can't tell" in r["text"] and "b@bulk.example" in r["text"] and chat.job["failed"] == 0, r["text"]
press(r, "They didn't get it")
assert [x["email"] for x in chat.out["recipients"]] == ["b@bulk.example"]
assert "nobody to put back" in chat.put_back()["text"]
chat.out.update(recipients=[], versions=[], about="")

CB.mailer.send_bulk = slow_for("c@ans.example")
chat.pending = {"id": "ans", "kind": "answer", "answer": "none", "to": "c@ans.example", "name": "C", "subject": "Re: x", "body": "y"}
r = chat.confirm("ans")
assert "can't tell" in r["text"] and [b["label"] for b in r["buttons"]] == ["It went", "It didn't: send again"], r
tries = len(TRIES)
assert press(r, "It went")["text"].startswith("Done") and len(TRIES) == tries


def unreachable(*a, **k):
    error = RuntimeError("no reply")
    error.reason = "unreachable"
    raise error


real_wa, chat._wa = chat._wa, unreachable
chat.pending = {"id": "w", "kind": "wa", "chat": 7, "text": "hello"}
assert "can't tell" in chat.confirm("w")["text"]
chat.pending = {"id": "b", "kind": "wabroadcast", "campaign": 1, "tag": "", "name": "n"}
assert "can't tell" in chat.confirm("b")["text"]
chat._wa = real_wa
CB.mailer.send_bulk = fake_send

# ── a daily job that keeps failing is said, once a day ──


def told():
    return [n["text"] for n in chat.notes if "is failing" in n["text"] or "is working again" in n["text"]]


def mailed(count):
    for _ in range(100):
        if len(SENT) >= count:
            return True
        clock_time.sleep(0.1)
    return False


chat.notes.clear()
chat.job_ok("mail")
chat.notes.clear()
sent = len(SENT)
chat.job_failed("posts", "the writer did not answer")
chat.job_failed("posts", "the writer did not answer")
assert not told() and not chat.problems()
chat.job_failed("posts", "the writer did not answer")
assert len(told()) == 1 and "Writing your posts is failing" in told()[0] and mailed(sent + 1), (told(), len(SENT) - sent)
chat.job_failed("posts", "the writer did not answer")
assert len(told()) == 1, "once a day"
assert chat.work()["groups"][0]["title"] == "Not working"
chat.job_ok("posts")
assert told()[-1] == "Writing your posts is working again." and not chat.problems()
assert all(g["title"] != "Not working" for g in chat.work()["groups"])
chat.job_failed("mail", "s@aarav.example: Authentication failed")        # a sign-in problem is said at once
assert "Reading your mail is failing" in told()[-1]
chat.job_ok("mail")

# ── what may go without asking ──
from datetime import datetime, timedelta                     # noqa: E402
from addons.inquiry import jobs as J                         # noqa: E402
from agentkit.contracts import Mode                          # noqa: E402

CB.mailer.send_bulk = fake_send
chat.autonomy_set(J.FOLLOW_UP, False)                      # setup had switched it on
r = show("what may go by itself", chat.autonomy())
assert [(j["key"], j["on"]) for j in r["card"]["jobs"]] == [(J.SEND_QUOTE, False), (J.FOLLOW_UP, False)], r["card"]
assert chat.autonomy_set(J.PAYMENT_REMINDER, True)["text"] == "That one always asks."
assert chat.desk.settings().mode(J.PAYMENT_REMINDER) is Mode.ASK_FIRST
assert press(chat.approvals(), "What may go without asking")["card"]["jobs"]

noon = [datetime(2027, 1, 4, 11, 0)]                          # a Monday, inside office hours
chat.desk.clock, chat.desk.opened = (lambda: noon[0]), noon[0]


def known(uid, address, body):
    """An enquiry from somebody already written to."""
    INBOX.append(mail(uid, f"Buyer <{address}>", "Enquiry", body))
    chat.asking = ""
    chat.check()
    return next(r for r in reversed(chat.rows()) if r["Email"] == address and (r.get("Status") or "New") == "New")["Inquiry no"]


def lined_up():
    return [q.key for q in chat.desk.queued() if q.job == J.SEND_QUOTE]


def minute():
    J.mail_checked(chat.paths().root, noon[0])                # by the test's clock, the mail has just been read
    chat.work_round()


yes_send(enquiry(21, "buy@tara.example"))                    # now a known customer
clear = known(22, "buy@tara.example", "Please quote BR-12 - 40 nos.")
minute()
assert not lined_up(), "switched off, nothing is lined up"
r = chat.autonomy_set(J.SEND_QUOTE, True)
assert r["card"]["jobs"][0]["on"] and "within the limits" in r["card"]["about"]
dozens = known(23, "buy@tara.example", "Please quote BR-12 2 dozen pieces.")
stranger = known(24, "buy@stranger.example", "Please quote BR-12 - 40 nos.")
opened = known(25, "buy@tara.example", "Please quote BR-12 - 60 nos.")
chat.open(opened)
chat.prepare()                                               # the owner is on it
minute()
assert f"quote:{clear}" in lined_up(), lined_up()
assert not {f"quote:{dozens}", f"quote:{stranger}", f"quote:{opened}"} & set(lined_up()), lined_up()
assert any("goes by itself after" in t["detail"] for g in chat.work()["groups"] for t in g["tasks"])
sent = len(SENT)
minute()
assert len(SENT) == sent, "it waits ten minutes"
noon[0] += timedelta(minutes=11)
minute()
assert len(SENT) == sent + 1 and quoted(clear), (len(SENT) - sent, chat.notes[-1:])
assert chat.notes[-1]["text"].startswith("Done by itself")
minute()
assert len(SENT) == sent + 1 and not quoted(dozens) and not quoted(stranger) and not quoted(opened)

pending = known(26, "buy@tara.example", "Please quote BR-12 - 70 nos.")
minute()
assert f"quote:{pending}" in lined_up()
chat.autonomy_set(J.SEND_QUOTE, False)
noon[0] += timedelta(minutes=30)
minute()
assert not lined_up() and len(SENT) == sent + 1 and not quoted(pending)
assert yes_send(pending)["text"].startswith("Sent quotation")  # and the owner can still send it

chat.autonomy_set(J.SEND_QUOTE, True)                        # the mail server goes quiet on one sent by itself
quiet = known(27, "buy@tara.example", "Please quote BR-12 - 80 nos.")
minute()
noon[0] += timedelta(minutes=11)
CB.mailer.send_bulk = failing("timed out")
minute()
CB.mailer.send_bulk = fake_send
assert chat.notes[-1]["text"].startswith("This needs you") and not quoted(quiet), chat.notes[-1]["text"]
minute()
stuck = next(t for g in chat.work(full=True)["groups"] for t in g["tasks"] if t["key"] == f"quote:{quiet}")
assert [b["label"] for b in stuck["buttons"]] == ["It went", "It didn't"], stuck
chat.work_went(f"quote:{quiet}", True)
assert quoted(quiet) and not lined_up()
chat.autonomy_set(J.SEND_QUOTE, False)

chat.autonomy_set(J.FOLLOW_UP, True)
assert chat.cfg()["inquiry"]["auto_followup"] is True and chat.desk.settings().mode(J.FOLLOW_UP) is Mode.JUST_DO
chat.autonomy_set(J.FOLLOW_UP, False)
assert chat.cfg()["inquiry"]["auto_followup"] is False and chat.desk.settings().mode(J.FOLLOW_UP) is Mode.ASK_FIRST
assert chat.text("what can you do without asking")["card"]["jobs"]

print("\nALL CHECKS PASSED")
