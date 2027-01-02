"""The daily work Prism does by itself, and the short report of it when the owner comes back.

The clock, the dates and the counting are plain program code. The AI is called only to write a post that is due.
Spending is fixed beforehand: the owner says yes once to a daily search and its highest price, and a dearer one is
asked again. Nothing here sends anything to anybody.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta

import licensing
from agentkit.contracts import Mode
import send_ledger

LOG = logging.getLogger("prism.webchat")
START, END = 9, 20                      # by the server's clock
TRIES, WAIT = 3, timedelta(minutes=30)  # a job that fails is tried this often in a day
AWAY = timedelta(hours=4)
DAYS = {"mon-sat": (0, 6), "mon-fri": (0, 5), "mon-sun": (0, 7)}
DAILY = re.compile(r"\b(every ?day|each day|daily|(?:a|per) day)\b", re.I)
_VIEW = re.compile(r"^(?:(?:show|open|see) )?(?:my |your |the )?(?:daily work|routine|schedule|automations?|automatic work)$|^what do you do (?:every day|daily|by yourself)$", re.I)
_STOP = re.compile(r"^(?:please )?(?:stop|turn off|cancel|no more) (?:the |my )?(?:daily|weekly|automatic) (leads?|searche?s?|people|posts?)\b", re.I)
_MAIL = re.compile(r"\b(?:check|read|look at) (?:my |the )?(?:(?:e-?)?mails?|inbox|mailbox)\b.*?\b(?:every|each) (\d+)? ?(min|hour|hr)", re.I)
_POSTS = re.compile(r"\b(\d+|one|two|three|four|five) (?:social (?:media )?)?posts? (?:a|per|every|each) week\b", re.I)
_LEADS = re.compile(r"^(?:please )?(?:(?:find|get|give|search)(?: me)? )?(\d{1,4}) (?:new )?(?:leads?|buyers?|people|customers?) (?:every ?day|each day|daily|(?:a|per) day)$", re.I)


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


class Routine:
    """Mixed into Chat."""

    def _state(self) -> dict:
        return self._read("routine.json")

    def _put(self, **changes) -> None:
        with self._disk:
            self._write("routine.json", json.dumps({**self._state(), **changes}, ensure_ascii=False))

    def _number(self, key: str) -> int:
        said = self.detail(key)
        return int(said) if said.isdigit() else 0

    # ── typed ────────────────────────────────────────────────────────────
    def routine_words(self, said: str) -> dict | None:
        plain = said.strip(" ?.!")
        if _VIEW.match(plain):
            return self.routine_view()
        stop = _STOP.match(plain)
        if stop:
            return self.routine_stop("posts" if stop.group(1).lower().startswith("post") else "leads")
        mail = _MAIL.search(plain)
        if mail:
            return self.change_value("mail_every", str(int(mail.group(1) or 1) * (1 if mail.group(2).lower() == "min" else 60)))
        posts = _POSTS.search(plain)
        if posts and not re.search(r"\babout\b", plain, re.I):
            many = posts.group(1).lower()
            return self.change_value("posts_week", {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}.get(many, many))
        leads = _LEADS.match(plain)
        if leads:
            done = self.change_value("leads_daily", leads.group(1))
            return self.daily_leads() if self.detail("buyers") and licensing.has("leads") and self.detail("leads_daily") == leads.group(1) else done
        if DAILY.search(plain) and licensing.has("leads") and re.match(r"(?:please |can you )?(?:find|get|search|look for)\b", plain, re.I) and not re.search(r"e-?mail|festival|post", plain, re.I):
            return self.leads_ask(plain)
        return None

    def routine_view(self) -> dict:
        lines, buttons, agreed = [], [], (self._state().get("leads") or {}).get("agreed")
        if licensing.has("inbox"):
            every = int((self.cfg().get("webchat") or {}).get("every") or 20)
            lines.append(f"• Mail: checked every {every} minutes, enquiries sorted and priced")
            lines.append("• Quiet customers: " + ("reminded by themselves" if self.cfg()["inquiry"].get("auto_followup") else "I ask you before each reminder"))
            quotes = self.desk.settings().mode("inquiry.send_quote") is Mode.JUST_DO
            lines.append("• Quotations: " + ("sent by themselves when the mail is clear" if quotes else "I ask you before each one"))
            buttons += [_b("How often to check mail", "change_detail", key="mail_every"), _b("What may go without asking", "autonomy")]
        if licensing.has("leads"):
            many = self._number("leads_daily")
            days = {"mon-sat": "Monday to Saturday", "mon-fri": "Monday to Friday"}.get(self.detail("leads_days"), "every day")
            if many and agreed:
                lines.append(f"• Leads: up to {agreed['target']} new people a day ({agreed['words']}), {days}, at most {agreed['cost']} credits each time")
                buttons.append(_b("Stop daily leads", "routine_stop", what="leads"))
            elif many:
                lines.append(f"• Leads: {many} a day chosen, waiting for your yes to the price")
                buttons.insert(0, _b("See the price", "daily_leads"))
            else:
                lines.append("• Leads: only when you ask")
            buttons.append(_b("Leads a day", "change_detail", key="leads_daily"))
        if licensing.has("reel"):
            weekly, which = self._number("posts_week"), self.detail("festivals")
            lines.append(f"• Posts: {weekly or 'no'} drafts a week" + (", and one before each festival" if which in ("major", "all") else ""))
            buttons += [_b("Posts a week", "change_detail", key="posts_week"), _b("Calendar", "calendar")]
        paused = self.desk.settings().paused
        buttons.append(_b("Start again", "work_pause", on=False) if paused else _b("Pause everything", "work_pause", on=True))
        return _say(("I am paused.\n" if paused else "") + "What I do by myself:\n" + "\n".join(lines) + "\n\nMails to new people always wait for your yes.", *buttons)

    def routine_stop(self, what: str) -> dict:
        if what == "leads":
            self._put(leads={})
            self.change_value("leads_daily", "-")
            return _say("Stopped. I search for people only when you ask.")
        self.change_value("posts_week", "0")
        return _say("Stopped the weekly posts. Festival posts carry on.", _b("Which festivals?", "change_detail", key="festivals"))

    # ── new people every day ─────────────────────────────────────────────
    def _daily_from(self) -> str:
        return f"{self.detail('buyers')}|{self.detail('area')}"

    def daily_leads(self) -> dict:
        """Show the search and its highest price, and ask once for every day."""
        many = self._number("leads_daily")
        if not many:
            return self.change_detail("leads_daily")
        if not self.detail("buyers"):
            return self.change_detail("buyers")
        return self.leads_ask(f"find {many} {self.detail('buyers')}" + (f" in {self.detail('area')}" if self.detail("area") else "") + " every day", setup=True)

    def _start_daily(self, p) -> dict:
        cfg = self.cfg()
        cfg.setdefault("webprofile", {})["leads_daily"] = str(p["target"])
        self.save(cfg)
        self._put(leads={"agreed": {k: p[k] for k in ("filters", "target", "cost", "words", "from")}})
        return _say(f"Done. I will look for {p['words']} {self._days_words()}, after {START} in the morning. A search dearer than {p['cost']} credits is asked first.",
                    _b("Stop daily leads", "routine_stop", what="leads"), _b("See daily work", "routine_view"))

    def _days_words(self) -> str:
        return {"mon-sat": "Monday to Saturday", "mon-fri": "Monday to Friday"}.get(self.detail("leads_days"), "every day")

    def _leads_round(self, now: datetime) -> None:
        many, state, today = self._number("leads_daily"), self._state().get("leads") or {}, now.date().isoformat()
        first, last = DAYS.get(self.detail("leads_days"), (0, 7))
        if not many or not licensing.has("leads") or not first <= now.weekday() < last or state.get("ran") == today or self.hunt:
            return
        agreed = state.get("agreed")
        if not agreed or agreed["target"] != max(20, many) or (agreed["from"] and agreed["from"] != self._daily_from()):
            want = f"{many}|{self._daily_from()}"
            if state.get("asked") != want and self.detail("buyers"):        # said once; the sidebar's setup keeps it
                self._put(leads={**state, "agreed": None, "asked": want})
                self.notes.append(_say(f"You want {many} new people a day. I need your yes to the price first.", _b("See the price", "daily_leads")))
            return
        tried = state.get("tried") or {}
        tried = tried if tried.get("day") == today else {"day": today, "n": 0, "at": ""}
        if tried["at"] and now - datetime.fromisoformat(tried["at"]) < WAIT:
            return
        import leads_web
        self._put(leads={**state, "ran": today, "tried": tried})             # before it starts: a crash must not spend twice
        self.hunt = agreed["words"]
        try:
            why = leads_web.search_start(agreed["filters"], agreed["target"], agreed["cost"], self._daily_found)
        except Exception as e:                                              # noqa: BLE001 — it did not start
            LOG.exception("the daily search did not start")
            why = str(e) or type(e).__name__
        if not why:
            return
        self.hunt = ""
        if why.startswith("The price of this search has changed"):
            self._put(leads={**state, "agreed": None, "asked": f"{many}|{self._daily_from()}"})
            return self.notes.append(_say("The daily search costs more now, so I did not run it.", _b("See the price", "daily_leads")))
        self.job_failed("leads", why)
        tried = {"day": today, "n": tried["n"] + 1, "at": now.isoformat()}
        over = tried["n"] >= TRIES
        self._put(leads={**state, "tried": tried, **({"ran": today} if over else {})})
        if over:
            self.notes.append(_say(f"Today's search for new people did not run: {why}", _b("Open Leads", "leads_open", said="open leads")))

    def _daily_found(self, people: list, words: str) -> None:
        asked, self.hunt = self.hunt, ""
        if people:
            self.job_ok("leads")
        if not people:
            return self.notes.append(_say(f"Today's search ({asked}) brought nobody new. {words}"))
        ids = []
        try:
            self.refresh_people()
            ids = self.book.ids_of(people)
        except Exception:                                                   # noqa: BLE001 — they are safe in Leads
            LOG.exception("the people found could not be put on the shared list")
        self._put(found={"ids": ids, "words": asked})                       # not "these people": the owner may be busy with others
        self.notes.append(_say(f"Today's search found {len(people)} new {'person' if len(people) == 1 else 'people'}: {asked}. They are saved in Leads.",
                               *([_b("Use them: mail or WhatsApp", "daily_use")] if ids else []), _b("Open in Leads", "leads_open", said="open leads"),
                               table={"columns": ["Name", "Title", "Company"], "rows": [[x.name, x.title, x.company] for x in people[:10]]}))

    def daily_use(self) -> dict:
        found = self._state().get("found") or {}
        if not found.get("ids"):
            return _say("No daily search has found anyone yet.")
        self.these = {"ids": found["ids"], "at": time.strftime("%Y-%m-%d %H:%M:%S"), "words": found.get("words", ""), "about": ""}
        return _say(f"{len(found['ids'])} people: {found.get('words', '')}. How should I write to them?",
                    *([_b("By e-mail", "reach_mail")] if licensing.has("email") else []), *([_b("On WhatsApp", "reach_wa")] if licensing.has("marketing") else []))

    # ── posts, and mails left from yesterday ─────────────────────────────
    def _posts_round(self, now: datetime) -> None:
        if not licensing.has("reel") or not self.has_ai():
            return
        due = self.due_post(now.date())
        if not due:
            return
        state, today = self._state().get("posts") or {}, now.date().isoformat()
        state = state if state.get("day") == today else {"day": today, "n": 0, "at": ""}
        if state["n"] >= TRIES or (state["at"] and now - datetime.fromisoformat(state["at"]) < WAIT):
            return
        self._put(posts={"day": today, "n": state["n"] + 1, "at": now.isoformat()})
        self._write_post(*due)                                              # the sidebar and the chat say it is ready
        self.job_ok("posts")
        self._put(posts={"day": today, "n": 0, "at": ""})

    def _mail_round(self, now: datetime) -> None:
        today, left = now.date().isoformat(), len(self.out["recipients"])
        if not left or not self.out["versions"] or self.job["running"] or not licensing.has("email") or self._state().get("mail_left") == today:
            return
        cfg = self.cfg()
        last = max((str(e.get("date", "")) for e in send_ledger.load(cfg) if e.get("subject") in {v[0] for v in self.out["versions"]}), default="")
        if last and last < today:                                           # a send the owner approved, cut short by the daily limit
            self._put(mail_left=today)
            self.notes.append(_say(f"{left} people are still waiting for your mail \"{self.out['versions'][0][0]}\". Shall I show today's part?", _b("See it", "confirm_send")))

    def routine_round(self) -> None:
        """Every minute, outside the chat's turn. One job that fails must not stop the others."""
        now = self.desk.clock()
        if self.desk.settings().paused or not START <= now.hour < END:
            return
        for job in (self._report_round, self._leads_round, self._posts_round, self._mail_round):
            try:
                job(now)
            except Exception as e:                                          # noqa: BLE001 — tried again, a few times a day
                LOG.exception("%s failed", job.__name__)
                self.job_failed({"_leads_round": "leads", "_posts_round": "posts", "_mail_round": "reminders"}.get(job.__name__, "report"),
                                str(e) or type(e).__name__)

    # ── while you were away ──────────────────────────────────────────────
    def here(self, force: bool = False) -> None:
        """The page is open. Noted now and then, so the next visit knows since when to report."""
        now = datetime.now()
        if force or self._here is None or now - self._here > timedelta(minutes=5):
            self._here = now
            self._put(seen=now.isoformat(timespec="seconds"), rows=len(self.rows()) if licensing.has("inbox") else 0)

    def away(self) -> str:
        """"While you were away" in a few lines, or "" after a short absence."""
        state = self._state()
        try:
            since = datetime.fromisoformat(state.get("seen") or "")
        except ValueError:
            return ""
        if datetime.now() - since < AWAY:
            return ""
        cfg, at, lines = self.cfg(), since.isoformat(timespec="seconds"), []

        def line(n, one, many):
            if n > 0:
                lines.append(f"• {n} {one if n == 1 else many}")
        if licensing.has("inbox"):
            line(len(self.rows()) - int(state.get("rows") or 0), "new enquiry", "new enquiries")
            line(sum(1 for a in self.book.answers() if str(a["at"]).replace(" ", "T") > at), "answer to your mails", "answers to your mails")
        if licensing.has("email"):
            line(sum(len(e.get("sent") or []) for e in send_ledger.load(cfg) if f"{e.get('date', '')}T{e.get('time', '')}" > at), "mail sent", "mails sent")
        if licensing.has("leads"):
            import leads_web
            from addons.leads import sessions
            line(sum((s.get("counts") or {}).get("leads") or 0 for s in sessions.list_sessions(leads_web.folder(cfg, "sessions"))
                     if str(s.get("created_at", "")).replace(" ", "T") > at), "new person found", "new people found")
        if licensing.has("reel"):
            line(sum(1 for p in self.posts() if p["state"] == "new" and p["at"] > at), "post ready", "posts ready")
        return "While you were away:\n" + "\n".join(lines) + "\n\n" if lines else ""
