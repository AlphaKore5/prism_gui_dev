"""Today's work: the one task list that the chat, the right sidebar and the manual screens share.

It keeps no list of its own to go stale. Every look is read from the files the add-ons' own screens write,
through the desktop's own Prism Today (agentkit: what may go alone, what waits for a yes, and a ledger so that
nothing is ever sent twice). No AI is used anywhere in this file.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import date, datetime, timedelta

import core_bridge as CB
import inquiry_config
import licensing
import paths
import send_ledger
from autonomy_web import WORDS as AUTONOMY
from addons import registry
from addons.inquiry import jobs as J
from agentkit import autopilot
from agentkit.contracts import Mode
from agentkit.desk import Desk
from agentkit.ledger import BadTransition

LOG = logging.getLogger("prism.webchat")
# the add-on's key -> its page on the web
PLACES = {"inquiry": ("inquiries", "Email Inquiries"), "email": ("outreach", "Email Outreach"),
          "leads": ("leads", "Leads"), "whatsapp": ("whatsapp", "WhatsApp")}
SHOWN = 5                       # tasks of one add-on in the sidebar; the rest are one click away
KEPT = 200                      # lines of the chat kept
MAIL_ASK_EVERY = timedelta(minutes=10)
PAUSE = re.compile(r"^(please )?(pause|stop|hold) (everything|all|all work)$", re.I)
RESUME = re.compile(r"^(please )?(resume|unpause|start again)( everything| all| all work)?$", re.I)
REPORT = re.compile(r"^(status|report|todays? (work|report)|what (is|are|did) (happening|pending|left|you (doing|do|done))( today)?|"
                    r"whats (happening|pending|left|going on)( today)?|what did you do today)$", re.I)


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


class _Web:
    """Inquiry's agent as the web uses it. On the desktop the Inquiry window chases quiet customers by itself; here
    this clock does it, so the owner's "remind them" is this clock's order, not another sender to keep clear of."""

    def __init__(self, agent, chat):
        self._agent, self._chat = agent, chat

    def __getattr__(self, name):
        return getattr(self._agent, name)

    def taken(self, cfg):
        found = {k: v for k, v in self._agent.taken(cfg).items() if k != J.FOLLOW_UP}
        found[J.PAYMENT_REMINDER] = "Payment reminders always ask first here."      # never by itself on this screen
        return found

    def hold(self, cfg, proposal, now) -> str:
        return self._agent.hold(cfg, proposal, now) or self._chat.why_not_alone(cfg, proposal)

    def run(self, cfg, action):
        return self._chat.send_alone(cfg, action) if action.job == J.SEND_QUOTE else self._agent.run(cfg, action)


class Work:
    """Mixed into Chat."""

    def start_work(self) -> None:
        self.desk = Desk(paths.user_dir("today"))           # the folder the desktop's Prism Today uses
        self.desk.recover()                                 # half-sent when Prism stopped: "not sure", never sent again alone
        self.shown: dict = {}                               # reminders the owner has read, waiting for a yes
        self.want_mail = False
        self._asked_mail: datetime | None = None
        self._disk = threading.Lock()
        self._kept = ""
        self.log: list = []
        saved = self._read("chat.json")
        self.log = [x for x in saved.get("log") or [] if isinstance(x, dict)][-KEPT:]
        self.focus = str(saved.get("focus") or "")
        self.spec = saved.get("spec") or None
        self.these = saved.get("these") or {}
        if isinstance(saved.get("out"), dict):
            self.out.update(saved["out"])

    # ── what must survive a restart ──────────────────────────────────────
    def _read(self, name: str) -> dict:
        path = os.path.join(self.desk.folder, name)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            LOG.exception("%s could not be read", name)
            if os.path.exists(path):
                os.replace(path, path + ".damaged")         # kept, never written over
            return {}

    def _write(self, name: str, text: str) -> None:
        os.makedirs(self.desk.folder, exist_ok=True)
        path = os.path.join(self.desk.folder, name)
        with os.fdopen(os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".tmp", path)

    def remember(self) -> None:
        """The chat and the mail begun in it. Called after every answer, and after every mail that leaves."""
        with self._disk:
            text = json.dumps({"log": self.log, "focus": self.focus, "spec": self.spec, "out": self.out, "these": self.these}, ensure_ascii=False, default=str)
            if text != self._kept:
                self._write("chat.json", text)
                self._kept = text

    def note_said(self, who: str, text: str) -> None:
        if text:
            self.log = [*self.log, {"who": who, "text": str(text)[:4000], "at": datetime.now().strftime("%d %b, %H:%M")}][-KEPT:]

    def history(self) -> dict:
        return _say("", lines=self.log[-60:])

    # ── the list ─────────────────────────────────────────────────────────
    def agents(self) -> list:
        """(add-on, its agent) for what this plan has and the web shows."""
        found = []
        for addon in registry.REGISTRY:
            if addon.key in PLACES and addon.agent and licensing.has(addon.feature):
                agent = registry.resolve(addon.agent)
                found.append((addon, _Web(agent, self) if addon.key == "inquiry" else agent))
        return found

    def work(self, full: bool = False) -> dict:
        """Everything on the list, by add-on. Only reads, so it never waits for the chat. `full` leaves nothing out."""
        most = 1000 if full else SHOWN
        cfg, today, groups = self.cfg(), date.today(), []
        try:
            self.refresh_people()
        except Exception:                                   # noqa: BLE001 — the list below is still true without it
            LOG.exception("the people list could not be refreshed")
        for addon, agent in self.agents():
            page, title = PLACES[addon.key]
            group = {"page": page, "title": title, "tasks": [], "figures": [], "problem": "", "more": 0}
            try:
                tasks = self._running(page)
                tasks += self._inquiry_tasks(cfg, agent, today) if addon.key == "inquiry" else self._needs(cfg, agent, page, today, group)
                if addon.key == "inquiry":
                    group["figures"] = [[f.label, f.value] for f in agent.page(cfg, "quotes", today).figures][:2]
                group["tasks"], group["more"] = tasks[:most], max(0, len(tasks) - most)
            except Exception as e:                          # noqa: BLE001 — one add-on's bad file must not hide the others
                LOG.exception("%s could not be read for the task list", addon.key)
                group["problem"] = f"I could not read this: {e}"
            groups.append(group)
        if licensing.has("reel"):
            group = {"page": "studio", "title": "Reels & Posts", "tasks": self._running("studio"), "figures": [], "problem": "", "more": 0}
            try:
                tasks = group["tasks"] + self.post_tasks(today)
                group["tasks"], group["more"] = tasks[:most], max(0, len(tasks) - most)
            except Exception as e:                          # noqa: BLE001
                LOG.exception("the posts could not be read")
                group["problem"] = f"I could not read this: {e}"
            groups.append(group)
        failing = self.problems()
        if failing:
            groups.insert(0, {"page": "home", "title": "Not working", "figures": [], "problem": "", "more": 0,
                              "tasks": [_task("alert:" + job, name + " is failing", why, "failed", "home") for job, name, why in failing]})
        left = self.setup_tasks()
        if left:
            groups.append({"page": "settings", "title": "Setup left", "tasks": [_task("setup:" + key, label, "needed" if must else "", "setup", "settings", _b("Set up", "change_detail", key=key))
                                                                                for key, label, must in left[:most]], "figures": [], "problem": "", "more": max(0, len(left) - most)})
        wish = cfg.get("webchat") or {}
        return {"groups": groups, "done": self._done(cfg, today), "paused": self.desk.settings().paused, "every": int(wish.get("every") or 20), "quiet": bool(wish.get("quiet", True))}

    def _running(self, page: str) -> list:
        if page == "outreach" and self.job["running"]:
            j = self.job
            return [_task("job", "Sending your mails", f"{j['sent']} of {j['total']} sent" + (f", {j['failed']} failed" if j["failed"] else ""),
                          "running", page, _b("Stop", "stop"), progress=[j["sent"] + j["failed"], j["total"]])]
        if page == "leads" and self.hunt:
            return [_task("hunt", "Finding people", self.hunt, "running", page, tab="people")]
        if page == "studio" and self.video["running"]:
            return [_task("reel", "Making your reel", "", "running", page, progress=[self.video["done"], self.video["total"]])]
        return []

    def _needs(self, cfg, agent, page: str, today, group) -> list:
        tasks = []
        for spec in agent.pages:
            seen = agent.page(cfg, spec.key, today)
            group["figures"] += [[f.label, f.value] for f in seen.figures][:2]
            for line in seen.needs:
                go = {}
                if page == "whatsapp" and line.record.startswith("chat:"):
                    go = {"tab": "inbox", "args": {"conversation_id": line.record[5:]}}
                elif page == "outreach":
                    go = {"tab": "reminders"}
                tasks.append(_task(line.record or line.left, line.left, line.right, "yours", page, **go))
        return self._chats_first(tasks) if page == "whatsapp" else tasks

    def _chats_first(self, tasks: list) -> list:
        """Chats of people we found or wrote to come first, and are listed even when nobody asked for a person."""
        from addons.whatsapp import agent
        first, listed = [], {t["key"]: t for t in tasks}
        for c in agent._read().get("chats") or []:
            who = self.book.known_number(c.get("contact_phone"))
            if not who:
                continue
            task = listed.pop("chat:" + str(c.get("id")), None)
            if task is None and c.get("last_direction") == "in":
                task = _task(f"chat:{c.get('id')}:{c.get('last_active_at')}", f"{who['name'] or c.get('contact_name') or c.get('contact_phone')} wrote on WhatsApp",
                             (c.get("last_text") or "")[:80], "yours", "whatsapp", tab="inbox", args={"conversation_id": str(c.get("id"))})
            if task:
                task["text"] = "★ " + task["text"]
                first.append(task)
        return first + list(listed.values())

    def _inquiry_tasks(self, cfg, agent, today) -> list:
        folder = J._folder(cfg)
        if not folder:
            return []
        register, tasks, page = CB.get_register(), [], "inquiries"
        for a in self.book.answers():
            tasks.append(_task("answer:" + a["id"], f"★ {a['sender'] or a['address']} answered your mail", a["subject"], "yours", page, _b("Read", "answer_see", id=a["id"])))
        fresh, others = [], []
        lists = CB.get_worklist().load(folder)
        for kind, words in (("orders", "Order from {who}"), ("replies", "{who} replied")):
            for e in reversed(CB.get_worklist().pending(lists, kind)):
                tasks.append(_task(f"{kind}:{e.get('message_id')}", words.format(who=e.get("from_name") or e.get("from_addr") or "a customer"),
                                   e.get("subject", ""), "yours", page, tab=kind, record=e.get("inquiry_no", "")))
        offered = {p.action.idempotency_key: p for p in agent.proposals(cfg, today)}
        ready = {p.record: p for p in offered.values() if p.action.job == J.SEND_QUOTE}
        steps = inquiry_config.pipeline_of(cfg)
        for row in reversed(J.rows(cfg)):
            if J._status(row) != register.NEW or (row.get("Quotation no") or "").strip() or register.stage_of(row, steps)[1] == "them":
                continue                                    # quoted, or the customer has been asked for details
            number, quote = row.get("Inquiry no", ""), ready.get("inquiry:" + row.get("Inquiry no", ""))
            detail = row.get("Product asked", "") + (f" · price ready, {J._money(quote.action.amount)}" if quote else "")
            first = self.wrote_first(row)
            (fresh if first else others).append(_task("new:" + number, ("★ " if first else "") + "Enquiry from " + self._name(row), detail, "yours", page,
                                                      _b("Verify", "open", no=number), record=number) | {"priced": bool(quote)})
        going = [_task(q.key, q.summary, f"goes by itself after {q.due:%H:%M}", "queued", page, _b("Stop", "work_stop", key=q.key))
                 for q in self.desk.queued() if q.key in offered]
        tasks = going + fresh + tasks + others              # what will go by itself is on top, where it can be stopped;
                                                            # then an enquiry from someone we wrote to
        for item in self.desk.waiting(list(offered.values())):
            p, key = item.proposal, item.proposal.action.idempotency_key
            if p.action.job == J.SEND_QUOTE and item.state != "unsure":
                continue                                    # its enquiry above says "price ready"
            if item.state == "unsure":
                tasks.append(_task(key, p.action.summary, "I can't tell if it went. Look in your Sent folder.", "failed", page,
                                   _b("It went", "work_went", key=key, went=True), _b("It didn't", "work_went", key=key, went=False)))
            else:
                tasks.append(_task(key, p.action.summary, item.why or p.to, "failed" if item.state == "failed" else "yes", page, _b("Read it", "work_see", key=key)))
        return tasks

    def _done(self, cfg, today) -> list:
        """What has gone out today, whichever screen it was sent from."""
        done, day = [], today.isoformat()
        if licensing.has("inbox") and J._folder(cfg):
            from addons.inquiry.agent import _sent_line
            done += [(e.get("time", ""), _sent_line(e.get("kind", ""), e.get("to", ""))) for e in CB.get_worklist().load(J._folder(cfg)).get("sent", [])
                     if e.get("date") == day]
        if licensing.has("email"):
            counts: dict = {}
            for e in send_ledger.load(cfg):
                if e.get("date") == day and e.get("sent"):
                    at, n = counts.get(e.get("subject", ""), ("", 0))
                    counts[e.get("subject", "")] = (max(at, e.get("time", "")), n + len(e["sent"]))
            done += [(at, f"{n} mail{'s' if n != 1 else ''} sent: {subject}") for subject, (at, n) in counts.items()]
        if licensing.has("leads"):
            import leads_web
            done += leads_web.found_today(cfg, day)
        return [f"{at}  {what}".strip() for at, what in sorted(done, reverse=True)[:6]]

    # ── the same list, said in the chat ──────────────────────────────────
    def work_report(self) -> dict:
        seen, lines, buttons = self.work(), [], []
        for g in seen["groups"]:
            if g["page"] == "settings":                     # what setup lacks is not today's work
                continue
            if g["problem"]:
                lines.append(f"{g['title']}: {g['problem']}")
            elif g["tasks"]:
                lines.append(f"{g['title']}:")
                lines += [f"• {t['text']}" + (f" ({t['detail']})" if t["detail"] else "") for t in g["tasks"]]
                if g["more"]:
                    lines.append(f"• and {g['more']} more")
                buttons += [dict(b, label=f"{b['label']}: {t['text']}"[:60]) for t in g["tasks"] if t["state"] in ("yours", "yes") for b in t["buttons"]]
        if seen["done"]:
            lines += ["Done today:"] + ["• " + d for d in seen["done"]]
        if seen["paused"]:
            lines.insert(0, "I am paused: nothing goes by itself.")
            buttons.insert(0, _b("Start again", "work_pause", on=False))
        return _say("\n".join(lines) or "Nothing is waiting for you.", *buttons[:6])

    def _offered(self, key: str):
        cfg = self.cfg()
        for addon, agent in self.agents():
            for p in (agent.proposals(cfg, date.today()) if hasattr(agent, "proposals") else ()):
                if p.action.idempotency_key == key:
                    return addon, agent, p
        return None

    def work_see(self, key: str) -> dict:
        found = self._offered(key)
        if not found or found[2].action.job == J.SEND_QUOTE:    # a quotation is approved on its PDF, in chat.py
            return _say("That one is no longer waiting. It was done, or they have answered.")
        self.shown[key] = found
        p = found[2]
        return _say(f"To: {p.to}\nSubject: {p.subject}\n\n{p.body}" + (f"\n\n{p.note}" if p.note else "") + "\n\nSend it?",
                    _b("Yes, send", "work_yes", key=key), _b("Not this one", "work_skip", key=key))

    def work_yes(self, key: str) -> dict:
        found = self.shown.pop(key, None)                   # exactly the words that were read, once
        if not found:
            return self.work_see(key)
        addon, agent, p = found
        cfg = self.cfg()
        done = self.desk.send(p, agent.jobs[p.action.job], lambda action: agent.run(cfg, action), licensed=licensing.has(addon.feature), missing=agent.missing(cfg))
        if done.sent:
            return _say("Done: " + p.action.summary)
        if done.state == "unsure":
            return _say("I can't tell whether it went. Please look in your Sent folder.")
        return _say("Not sent. " + (done.why or "It was already dealt with."))

    def work_skip(self, key: str) -> dict:
        found = self.shown.pop(key, None) or self._offered(key)
        if found:
            self.desk.skip(found[2])
        return _say("Left it. I won't offer that one again.")

    def work_stop(self, key: str) -> dict:
        self.desk.stop(key)
        return _say("Stopped. It is waiting for your yes instead.")

    def work_went(self, key: str, went: bool) -> dict:
        try:
            self.desk.resolve(key, bool(went))
        except BadTransition:                               # the button was pressed a second time
            return _say("That is already noted.")
        if key.startswith("quote:"):
            if went:
                self.quote_went(key)
                return _say("Noted. I have marked it as quoted.")
            return _say("Noted. Nothing has been sent again.",
                        _b("Prepare it again", "open", no=key[len("quote:"):]))
        return _say("Noted." if went else "Noted. It is back on your list.")

    def work_pause(self, on: bool) -> dict:
        self.desk.set_paused(bool(on))
        if not on:
            return _say("I am working again.")
        also = ""
        if self.job["running"]:
            self.job["stop"], also = True, " The bulk mail stops after the one going now."
        return _say("Paused. Nothing goes by itself until you say so." + also, _b("Start again", "work_pause", on=False))

    def work_words(self, said: str):
        """An answer when the typed line is about the work itself, else None."""
        low = re.sub(r"[?!.,'’]+", "", said).strip()
        if PAUSE.match(low):
            return self.work_pause(True)
        if RESUME.match(low):
            return self.work_pause(False)
        if AUTONOMY.match(low) and licensing.has("inbox"):
            return self.autonomy()
        return self.work_report() if REPORT.match(low) else None

    # ── by itself, every minute ──────────────────────────────────────────
    def work_round(self) -> None:
        """The desktop's own minute: line up what may go alone, send the one that is due, tell the chat what is new."""
        cfg = self.cfg()
        sources = [(agent, True) for _addon, agent in self.agents() if hasattr(agent, "proposals")]
        if sources:
            chase = Mode.JUST_DO if cfg["inquiry"].get("auto_followup") else Mode.ASK_FIRST       # asked at setup
            if self.desk.settings().mode(J.FOLLOW_UP) is not chase:
                self.desk.set_mode(J.FOLLOW_UP, chase)
            look = autopilot.look(self.desk, sources, cfg)
            now = self.desk.clock()
            if look.needs_mail and (self._asked_mail is None or now - self._asked_mail >= MAIL_ASK_EVERY):
                self._asked_mail, self.want_mail = now, True        # a reply may be unread: read the mail before anything goes
            if look.due is not None:
                action, agent = look.due.proposal.action, look.due.agent
                done = self.desk.release(look.due.key, agent.jobs[action.job], lambda stored: agent.run(cfg, stored), licensed=look.due.licensed,
                                         missing=agent.missing(cfg), new_recipients=agent.new_recipients(cfg, action))
                if done.sent:
                    self.notes.append(_say("Done by itself: " + action.summary))
                elif done.state in ("failed", "unsure"):
                    self.notes.append(_say(f"This needs you: {action.summary}. {done.why}"))
        self._tell_new()

    def _tell_new(self) -> None:
        """Say once in the chat what has come up. New enquiries are left out: the mail check has just said those."""
        told = self._read("told.json").get("keys") or []
        new = [t for g in self.work()["groups"] for t in g["tasks"]
               if t["key"] not in told and (t["state"] == "yes" or (g["page"] in ("whatsapp", "studio") and t["state"] == "yours"))]
        if not new:
            return
        self._write("told.json", json.dumps({"keys": (told + [t["key"] for t in new])[-2000:]}))
        buttons = [dict(b, label=f"{b['label']}: {t['text']}"[:60]) for t in new for b in t["buttons"]][:5]
        chats = [t for t in new if t["page"] == "whatsapp"]
        self.notes.append(_say("Waiting for you:\n" + "\n".join("• " + t["text"] for t in new), *buttons,
                               **({"wa": {"tab": "inbox", "args": chats[0]["go"].get("args") or {}}} if chats else {})))


def _task(key, text, detail, state, page, *buttons, progress=None, **go) -> dict:
    """state: running · queued (goes by itself) · yes (read and approve) · yours (needs the owner) · failed"""
    return {"key": str(key), "text": text, "detail": detail or "", "state": state, "page": page, "go": go, "buttons": list(buttons), "progress": progress}


def watch(chat, lock) -> None:
    time.sleep(20)
    while True:
        try:
            for _addon, agent in chat.agents():             # WhatsApp is read from Prism's server, off the chat's turn
                if hasattr(agent, "refresh") and agent.refresh_due(chat.cfg()):
                    agent.refresh(chat.cfg())
            try:
                chat.read_whatsapp()
                chat.read_campaigns()
            except Exception:                               # noqa: BLE001 — offline, or not set up: tried again in an hour
                LOG.warning("WhatsApp's contacts could not be read onto the people list")
            with lock:
                chat.work_round()
            chat.job_ok("work")
            chat.routine_round()                            # outside the lock: writing and searching take time
        except Exception as e:                              # noqa: BLE001 — a file open in Excel: the next minute tries again
            LOG.exception("could not look at today's work; nothing was sent")
            chat.job_failed("work", str(e) or type(e).__name__)
        time.sleep(60)
