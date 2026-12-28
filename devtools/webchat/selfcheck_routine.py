"""Settings by chat, the daily work, posts, approvals, calendar and report. Money is spent only as agreed, and never twice a day.

    python devtools/webchat/selfcheck_routine.py

Nothing goes online. It runs in a temporary folder; the search and the AI are pretend.
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
os.environ["PRISM_CHAT_HOME"] = tempfile.mkdtemp(prefix="prism-routine-check-")
home = server.start_home()
_app, chat = server.make_chat(home)
import core_bridge as CB  # noqa: E402
import leads_web  # noqa: E402
import licensing  # noqa: E402
import reports  # noqa: E402
import setup_steps as S  # noqa: E402

HAS = ("inbox", "email", "leads", "reel", "marketing")
licensing.state = lambda: SimpleNamespace(license_id="lic_check", has=lambda f: f in HAS)
licensing.has = lambda f: f in HAS
STARTED, WRITTEN = [], []
COST = [40]
CB.ai_client.chat = lambda role, prompt, **kw: "{}" if kw.get("json_mode") else (WRITTEN.append(prompt), "A post. #ours")[1]
leads_web.search_look = lambda filters: {"why": "", "cost": COST[0], "price": f"up to {COST[0]} credits", "balance": "", "target": 50}


def start(filters, target, cost, done):
    if COST[0] > cost:
        return "The price of this search has changed. Ask me again to see it."
    STARTED.append((target, cost))
    return ""


leads_web.search_start = start
know = lambda key: S.value_of(chat.cfg(), S.BY_KEY[key])
chat.wa_sync = lambda: None

# ── settings by chat ─────────────────────────────────────────────────────
r = chat.text("change delivery time to 10 days")
assert know("delivery") == "10 days" and "10 days" in r["text"], r
chat.text("please set the delivery to 15 days from PO")
r = chat.text("change delivery time to 3 weeks")
undo = next(b for b in r["buttons"] if b["do"] == "change_undo")
chat.do("change_undo", undo["args"])
assert know("delivery") == "15 days from PO", know("delivery")
r = chat.text("check my mail every 500 minutes")
assert "120" in r["text"] and know("mail_every") == "", (r, know("mail_every"))
chat.do("leave", {})
chat.text("check my mail every 10 minutes")
assert chat.cfg()["webchat"]["every"] == 10
for said, do, arg in (("change my quotation template", "view", "inquiries"), ("I want to add another email account for outreach", None, "mail"),
                      ("we have a new whatsapp number", "view", "whatsapp"), ("change the bank details", None, "bank"), ("update office hours", "view", "outreach")):
    r = chat.text(said)
    assert (r["form"]["name"] if do is None else r["buttons"][0]["args"]["name"]) == arg, (said, r)
assert chat.settings_words("update my customers about the new price list") is None and chat.settings_words("change Mr Shah's phone number to 98") is None
chat.draft = {"x": 1}
assert chat.settings_words("change delivery to 5 days") is None, "with a quotation on screen these words are about it"
chat.draft = None
chat.submit("bank", {"bank_name": "SBI", "ifsc": "SBIN0001"})
assert chat.cfg()["inquiry"]["profile"]["bank_name"] == "SBI"
assert "Settings" not in str(chat.change_group("Email Inquiries")) and all(b["do"] in chat.ACTIONS or b["do"] in ("view", "upload") for b in chat.change_menu()["buttons"])

# ── new people every day: one yes, one search a day, never dearer ────────
NOW = [datetime(2027, 3, 15, 10, 0)]
chat.desk.clock = lambda: NOW[0]
chat.text("20 leads a day")
chat._leads_round(NOW[0])
assert not STARTED, "nothing may be spent before the yes"
r = chat.text("find 25 panel builders in Vadodara every day")
assert chat.pending["kind"] == "daily" and not STARTED, r
chat.text("yes")
chat._leads_round(NOW[0])
chat._leads_round(NOW[0])
assert STARTED == [(25, 40)], STARTED
assert "still looking" in chat._search_leads({"words": "x"})["text"]
chat._daily_found([], "")
chat._leads_round(NOW[0] + timedelta(hours=2))
assert len(STARTED) == 1, "once a day"
COST[0] = 60
chat._leads_round(NOW[0] + timedelta(days=1))
assert len(STARTED) == 1 and "costs more" in chat.notes[-1]["text"] and not chat._state()["leads"]["agreed"]
COST[0] = 40
chat.text("find 25 panel builders in Vadodara every day"), chat.text("yes"), chat.text("stop daily leads")
chat._leads_round(NOW[0] + timedelta(days=2))
assert len(STARTED) == 1, "stopped means stopped"

# ── brand and posts ──────────────────────────────────────────────────────
chat.text("change brand colour to blue")
assert chat.brand()["accent"] == "#1F5FBF"
chat.change_value("festivals", "The big ones"), chat.change_value("country", "India")
assert [f["name"] for f in chat.coming(10, date(2027, 3, 15))] == ["Holi"]
NOW[0] = datetime(2027, 3, 19, 10, 0)
chat.desk.set_paused(True)
chat.routine_round()
assert not WRITTEN, "paused means nothing by itself"
chat.desk.set_paused(False)
chat._posts_round(NOW[0]), chat._posts_round(NOW[0])
assert len(WRITTEN) == 1 and [p["title"] for p in chat.posts()] == ["Holi post"], "one draft for one festival"
post = chat.posts()[0]
assert [t["state"] for t in chat.post_tasks(date(2027, 3, 19))] == ["yes"] and not chat.post_tasks(date(2027, 3, 23))
chat.do("post_drop", {"id": post["id"]})
chat._posts_round(NOW[0])
assert len(WRITTEN) == 1, "a deleted post is not written again"
chat.do("post_back", {"id": post["id"]}), chat.do("post_ok", {"id": post["id"]})
assert [t["state"] for t in chat.post_tasks(date(2027, 3, 22))] == ["yours"]
assert "12 Jun" in chat.text("add our foundation day on 12 June")["text"]
assert chat.coming(5, date(2027, 6, 10))[0]["name"].endswith("foundation day") or chat.coming(5, date(2027, 6, 10))[0]["name"] == "foundation day"
chat.change_value("country", "Dubai")
assert not [f for f in chat.coming(10, date(2027, 3, 15)) if f["name"] == "Holi"], "India's dates are not another country's"

# ── approvals, calendar, report ──────────────────────────────────────────
soon = (date.today() + timedelta(days=3)).isoformat()
chat._keep_post({**post, "id": "soon", "key": "k", "title": "Offer post", "day": soon, "state": "new"})
r = chat.text("show my approvals")
assert "Offer post" in r["text"] and any(b["do"] == "post_see" for b in r["buttons"]), r
assert any("Offer post" in row[2] for row in chat.text("calendar")["table"]["rows"])
assert reports.period("week", True, date(2027, 1, 1)) == (date(2026, 12, 21), date(2026, 12, 27))
assert reports.period("month", True, date(2027, 1, 5)) == (date(2026, 12, 1), date(2026, 12, 31))
for said in ("weekly report", "report for last month", "this week's report"):
    r = chat.text(said)
    assert ["Enquiries received", "0", "0"] in r["table"]["rows"], (said, r)
seen = chat.work()
assert any(g["title"] == "Setup left" for g in seen["groups"]) and seen["every"] == 10
assert "Setup left" not in chat.work_report()["text"]
for name in ("approvals", "calendar", "report", "studio", "settings"):
    assert chat.view(name)["text"]

chat.asking = "profile:company"
assert chat.text("calendar")["table"] and know("company") != "calendar", "asked in the middle of setup"

# ── while you were away ──────────────────────────────────────────────────
assert chat.away() == "", "nothing to tell after a moment"
chat._put(seen=(datetime.now() - timedelta(hours=9)).isoformat(timespec="seconds"))
chat._keep_post({**post, "id": "fresh", "key": "k2", "state": "new", "at": datetime.now().isoformat(timespec="seconds")})
assert "While you were away" in chat.hello()["text"] and "While you were away" not in chat.hello()["text"]
print("settings by chat, daily work, posts, approvals, calendar and report: all good", flush=True)
os._exit(0)
