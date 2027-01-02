"""Reels and posts, WhatsApp broadcast, finding one person's email, and the plan locks.

Same rule as chat.py: anything that spends or sends waits for a yes.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager

import core_bridge as CB
from failures import maybe_went
import licensing
import setup_steps as S

# method -> the licence feature it needs. Keys are the add-ons' own frozen feature names.
NEEDS = {
    "inbox": ("check", "who", "what", "prepare", "forget", "change", "set_quantities", "set_lines", "open", "_send_quote", "autonomy", "autonomy_set",
              "list_new", "list_add", "lists_view", "answer_see", "answer_enquiry", "answer_reply", "_send_answer"),
    "email": ("outreach", "sample", "outedit", "versions", "approve", "confirm_send", "_send_campaign", "mail_open", "reach_mail", "list_mail", "outreach_server", "_send_by_server"),
    "marketing": ("whatsapp", "wa_reply", "_send_wa", "broadcast", "wa_template", "_send_broadcast", "wa_open", "reach_wa", "reach_agreed", "reach_save", "reach_where", "wa_list", "wa_numbers", "wa_sheet", "wa_blank",
                  "list_wa", "wa_make", "wa_draft", "wa_file", "wa_refile", "_send_template"),
    "leads": ("leads_ask", "_search_leads", "leads_open", "email_find", "_find_email", "reach_find", "_find_for", "daily_leads", "daily_use", "_start_daily"),
    "boq": ("take_drawing", "drawing_help", "drawing_unit", "drawing_rates"),
    "reel": ("reel", "render_reel", "post", "post_see", "post_change", "post_ok", "post_done", "post_picture", "studio_view", "festival_list"),
}
NAMES = {"inbox": "Email Inquiries", "email": "Email Outreach", "marketing": "WhatsApp",
         "leads": "Leads", "reel": "Prism Studio", "boq": "BOQ"}
PAGES = {"inquiries": "inbox", "outreach": "email", "whatsapp": "marketing", "leads": "leads", "studio": "reel"}


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


HEADERS = {"IMAGE": "a picture (JPG or PNG)", "VIDEO": "a video (MP4)", "DOCUMENT": "a document (PDF, Word, Excel or PowerPoint)"}


def file_kind(path: str) -> str:
    """Which kind of WhatsApp message this file can open, or "" for none."""
    mime = mimetypes.guess_type(path)[0] or ""
    return "IMAGE" if mime in ("image/jpeg", "image/png") else "VIDEO" if mime in ("video/mp4", "video/3gpp") else \
        "DOCUMENT" if mime in ("application/pdf", "application/msword", "text/plain") or mime.startswith(("application/vnd.ms-", "application/vnd.openxml")) else ""


def file_header(template: dict) -> str:
    """IMAGE, VIDEO or DOCUMENT when the message opens with a file, else ""."""
    found = next((str(c.get("format") or "").upper() for c in template.get("components") or [] if c.get("type") == "HEADER"), "")
    return found if found in HEADERS else ""


def locked(feature: str) -> dict:
    return _say(f"{NAMES[feature]} is not in your plan.")


def lock_to_plan(cls) -> None:
    for feature, methods in NEEDS.items():
        for name in methods:
            def guarded(self, *a, _f=feature, _m=getattr(cls, name), **k):
                return _m(self, *a, **k) if licensing.has(_f) else locked(_f)
            setattr(cls, name, guarded)


@contextmanager
def render_turn():
    """One video at a time on this machine, whoever asks: the others wait their turn."""
    folder = os.environ.get("PRISM_CHAT_SHARED") or os.path.expanduser("~")
    with open(os.path.join(folder, "render.lock"), "a+") as f:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        yield                                   # closing the file lets the next one in


# a line like this is a request, not an answer
COMMAND = re.compile(r"\?\s*$|^(any|who|what|show|find|send|mail|make|prepare|check|write|change|email|open|go to|take me)\b", re.I)


# words -> (WhatsApp tab, section): what Prism Today opens for "open WhatsApp campaigns", "show my orders"...
WA_PLACES = [(r"business hours|welcome message|away message", "automations", "replies"), (r"flows?|chat ?bot", "automations", "flows"),
             (r"ai agents?|ai bot", "automations", "agents"), (r"automatic messages?|birthday|drip", "automations", "auto"),
             (r"quick repl", "settings", "replies"), (r"opt.?(in|out)|unsubscribe", "settings", "compliance"),
             (r"business profile", "settings", "profile"), (r"api keys?|webhooks?", "settings", "developers"),
             (r"orders?", "shop", "orders"), (r"products?|catalog", "shop", "products"), (r"payments?", "shop", "payments"),
             (r"templates?", "templates", ""), (r"campaigns?|broadcasts?", "campaigns", ""), (r"contacts?|groups?|tags?", "contacts", ""),
             (r"ads?\b", "ads", ""), (r"forms?", "forms", ""), (r"analytics|reports?|stats", "analytics", ""), (r"settings", "settings", ""),
             (r"automations?", "automations", ""), (r"inbox|chats?", "inbox", "")]
WA_OPEN = re.compile(r"\b(open|show|go to|take me to)\b", re.I)


def wa_place(said: str):
    """{"tab", "args"} when the words ask to open a WhatsApp screen, else None."""
    low = said.lower()
    if not WA_OPEN.search(low):
        return None
    opens = re.search(r"\b(open|go to|take me to)\b", low)
    for pattern, tab, section in WA_PLACES:
        if tab == "inbox" and not opens:
            break                                   # "show WhatsApp chats" is answered in the chat itself
        if re.search(r"\b(" + pattern + r")", low) and ("whatsapp" in low or tab in ("shop", "templates", "campaigns", "automations", "forms", "ads")):
            return {"tab": tab, "args": {"sub": section, "section": section} if section else {}, "now": True}
    return {"tab": "inbox", "args": {}, "now": True} if "whatsapp" in low and opens else None


# words -> the Email Outreach tab they open
MAIL_PLACES = [(r"reminders?", "reminders"), (r"accounts?|mailbox", "accounts"), (r"sent", "sent"), (r"new|write|compose", "write"), (r"", "home")]


def mail_place(said: str):
    """{"tab"} when the words ask to open an Email Outreach screen, else None."""
    low = said.lower()
    if not re.search(r"\b(open|go to|take me to)\b", low) or not re.search(r"\b(outreach|deadline reminders?|sending accounts?|sent mails?)\b", low):
        return None
    return {"tab": next(tab for pattern, tab in MAIL_PLACES if re.search(r"\b(" + pattern + r")", low) or not pattern)}


class More:
    # ── setup: what Prism Today asks once (setup_steps.py) ───────────────
    def _steps(self, cfg=None):
        cfg = cfg or self.cfg()
        return [st for st in S.STEPS if S.applies(st, cfg, licensing.has)]

    def known(self) -> dict:
        cfg = self.cfg()
        return {st.key: S.value_of(cfg, st) for st in S.STEPS if S.value_of(cfg, st)}

    def detail(self, key: str) -> str:
        found = self.known().get(key, "")
        return "" if found in ("-", "done") else found

    def _open_steps(self, cfg):
        later = (cfg.get("webprofile") or {}).get("_later")
        return [st for st in self._steps(cfg) if not S.value_of(cfg, st) and "default" not in st.extra and (st.must or not later)]

    def next_question(self, lead: str = "") -> dict | None:
        cfg = self.cfg()
        before = json.dumps(cfg, sort_keys=True, default=str)
        S.derived(cfg)
        if json.dumps(cfg, sort_keys=True, default=str) != before:
            self.save(cfg)
        todo = sorted(self._open_steps(cfg), key=lambda st: not st.must)
        if not todo:
            self.asking = ""
            return None
        return self.ask_step(todo[0], lead, cfg)

    def ask_step(self, st, lead: str = "", cfg=None, change: bool = False) -> dict:
        cfg = cfg or self.cfg()
        mine = [x for x in self._steps(cfg) if "default" not in x.extra]      # those are never asked, only changed
        left = [x for x in mine if not S.value_of(cfg, x)]
        minutes = max(1, round(sum(x.minutes for x in left)))
        done = len(mine) - len(left)
        head = f"{lead}Setup {done + 1} of {len(mine)} · about {minutes} min left · {st.group}\n\n"
        old = S.value_of(cfg, st)
        if change:                                              # one setting, not the round of questions
            head = f"{st.label}" + (f" is now: {S.shown(st, old)}" if old else "") + "\n\n"
        self.asking = "profile:" + st.key
        ask, buttons = st.ask, []
        if st.key == "welcome":
            company, hours = self.detail("company") or "us", self.detail("hours")
            words = {"always": "", "mon-sat 10:00-19:00": " (Mon–Sat, 10 to 7)", "mon-fri 09:00-18:00": " (Mon–Fri, 9 to 6)"}
            self.drafts_wa = {"welcome": f"Namaste, thank you for contacting {company}. Tell us what you need and we will reply shortly.",
                              "away": f"Thank you for your message. We are closed right now{words.get(hours, '')}; we will reply as soon as we open."}
            ask = ("When someone writes on WhatsApp, should I send these?\n\nFirst message:\n" + self.drafts_wa["welcome"]
                   + "\n\nOutside business hours:\n" + self.drafts_wa["away"] + "\n\nType your own words to change them.")
        if st.kind == "form":
            buttons.append(_b("Open the boxes", "form", name=st.target))
        if st.kind == "upload":
            buttons.append(_b("Upload", "upload", kind=st.target))
        if st.kind == "screen":
            ask = f"This one is done on the real screen.\n{st.how}"
            buttons += [_b("Open the screen", "view", name=st.target), _b("Done", "step_done", key=st.key)]
        buttons += [_b(label, "pick_step", key=st.key, value=value) for label, value in st.choices]
        if change and old:
            buttons.append(_b("Leave it as it is", "leave"))
        elif not st.must:
            buttons.append(_b("Skip", "skip_detail", key=st.key))
        if not change and not any(x.must for x in left):
            buttons.append(_b("Finish the rest later", "later"))
        return _say(head + ask, *buttons)

    def answer(self, key: str, said: str) -> dict:
        st = S.BY_KEY[key]
        if key == "welcome":
            return self._welcome(said.strip()[:600])
        value, problem = S.typed(st, said)
        if problem:
            return _say(problem, *[_b(l, "pick_step", key=key, value=v) for l, v in st.choices])
        return self.pick_step(key, value)

    def pick_step(self, key: str, value) -> dict:
        st = S.BY_KEY.get(key)
        if st is None:
            return _say("I don't know that detail.")
        if key == "welcome":
            return self._welcome(value)
        cfg = self.cfg()
        S.write(cfg, st, value)
        self.save(cfg)
        if key in ("hours", "tone"):
            self.wa_sync()
        self.asking = ""
        return self.next_question("Saved. ") or self.ready()

    def _welcome(self, value) -> dict:
        drafts = getattr(self, "drafts_wa", {}) or {}
        if value not in ("ok", "-"):                            # their own words for the first message
            drafts = {**drafts, "welcome": str(value)}
        cfg = self.cfg()
        cfg.setdefault("webprofile", {})["welcome"] = "-" if value == "-" else "ok"
        if value != "-":
            cfg["webprofile"]["wa_messages"] = drafts
        self.save(cfg)
        self.wa_sync()
        self.asking = ""
        return self.next_question("Saved. ") or self.ready()

    def wa_sync(self) -> None:
        """Hours and automatic messages go to the WhatsApp service once a number is connected; until then they wait here."""
        profile = self.cfg().get("webprofile") or {}
        if not licensing.has("marketing") or not profile.get("hours"):
            return
        try:
            current = self._wa("inbox/settings/get").get("settings") or {}
            messages = profile.get("wa_messages") or {}
            on = profile.get("welcome") == "ok"
            current.update(business_hours=S.hours_block(profile["hours"]),
                           welcome={**(current.get("welcome") or {}), "enabled": on, "text": messages.get("welcome", "")},
                           off_hours={**(current.get("off_hours") or {}), "enabled": on, "text": messages.get("away", "")})
            self._wa("inbox/settings/save", settings=current)
        except Exception:                                       # noqa: BLE001 — not connected yet: tried again next time
            pass

    def skip_detail(self, key: str) -> dict:
        st = S.BY_KEY.get(key)
        if st is None:
            return _say("I don't know that detail.")
        if st.must:
            again = self.ask_step(st)
            return _say("This one is needed before that part of Prism can work. Do it now, or later.\n\n" + again["text"],
                        *again["buttons"], _b("Finish setup later", "later"))
        cfg = self.cfg()
        S.write(cfg, st, "-")
        self.save(cfg)
        self.asking = ""
        return self.next_question() or self.ready()

    def step_done(self, key: str) -> dict:
        st = S.BY_KEY.get(key)
        if st is None:
            return _say("I don't know that detail.")
        cfg = self.cfg()
        if not S.value_of(cfg, st):
            cfg.setdefault("webprofile", {})[key] = "done"
            self.save(cfg)
        self.asking = ""
        return self.next_question("Thank you. ") or self.ready()

    def later(self) -> dict:
        cfg = self.cfg()
        cfg.setdefault("webprofile", {})["_later"] = True
        self.save(cfg)
        self.asking = ""
        return _say("Okay. The rest can wait; say \"setup\" any time to finish it.", _b("See setup", "setup_view"))

    def ready(self) -> dict:
        self.asking = ""
        return _say("Setup is done. I will remember all of it. What shall I do?\nSay \"setup\" to see or change anything.",
                    _b("See setup", "setup_view"))

    def setup_view(self) -> dict:
        cfg = self.cfg()
        lines, buttons, group = [], [], ""
        for st in self._steps(cfg):
            if st.group != group:
                group = st.group
                lines.append(f"\n{group}")
            value = S.value_of(cfg, st)
            shown = "skipped" if value == "-" else "done" if value == "done" or st.kind in ("form", "upload", "screen") and value \
                else (value[:50] if value else ("needed" if st.must else "not yet"))
            lines.append(f"{'✓' if value and value != '-' else '•'} {st.label}: {shown}")
        if self._open_steps({**cfg, "webprofile": {**(cfg.get("webprofile") or {}), "_later": False}}):
            buttons.append(_b("Continue setup", "continue_setup"))
        buttons.append(_b("Change something", "change_menu"))
        return _say("Your setup" + "\n".join(lines), *buttons)

    def continue_setup(self) -> dict:
        cfg = self.cfg()
        cfg.setdefault("webprofile", {})["_later"] = False
        self.save(cfg)
        return self.next_question() or self.ready()

    def details(self) -> dict:
        return self.setup_view()

    def change_detail(self, key: str) -> dict:
        st = S.BY_KEY.get(key)
        if st is None:
            return _say("I don't know that detail.")
        return self.ask_step(st, change=True)

    def about_me(self) -> str:
        """For AI prompts: what the owner told us, so it need not guess."""
        words = [(name, self.detail(k)) for k, name in (("company", "Business name"), ("sells", "What you sell"),
                                                         ("contact", "Contact"), ("phone", "Phone"), ("website", "Website"))]
        return "\n".join(f"{name}: {value}" for name, value in words if value)

    def mail_open(self, said: str) -> dict:
        return _say("Opening Email Outreach.", mail=mail_place(said))

    def leads_open(self, said: str) -> dict:
        import leads_web
        return _say("Opening Leads.", leads=leads_web.place(said))

    def wa_open(self, said: str) -> dict:
        place = wa_place(said)
        name = place["tab"].capitalize() + (" · " + place["args"]["sub"] if place["args"].get("sub") else "")
        return _say(f"Opening WhatsApp: {name}.", wa=place)

    # ── lists: who you mailed becomes who Email Inquiries listens for ────
    def lists(self) -> dict:
        return self.cfg().get("weblists") or {}

    def offer_list(self, people: list, why: str) -> dict:
        members = sorted({S.member(p["email"]) for p in people if "@" in p.get("email", "")})
        if not members or not licensing.has("inbox"):
            return {}
        self.list_candidates = members
        return _say(f"{why} Their answers come first in Email Inquiries. Keep these {len(members)} companies as a list too, so their mails always count as enquiries?",
                    _b("Make a new list", "list_new"),
                    *[_b(f"Add to \"{name}\"", "list_add", name=name) for name in list(self.lists())[:5]],
                    _b("No", "list_skip"))

    def list_new(self) -> dict:
        self.asking = "listname"
        return _say("What should I call this list? For example: Ahmedabad dealers, Dec 2026.")

    def list_add(self, name: str, priority: bool | None = None) -> dict:
        members = getattr(self, "list_candidates", [])
        if not members:
            return _say("There is nothing waiting to be added.")
        name = name.strip()[:60] or "My list"
        cfg = self.cfg()
        found = cfg.setdefault("weblists", {}).setdefault(name, {"members": [], "priority": False})
        found["members"] = sorted(set(found["members"]) | set(members))
        S.sync_lists(cfg)
        self.save(cfg)
        self.list_candidates = []
        if found.get("priority"):
            return _say(f"Added {len(members)} to \"{name}\". Their mails come first.", _b("My lists", "lists_view"))
        return _say(f"Added {len(members)} to \"{name}\". Should mails from this list come first, marked ★?",
                    _b("Yes, put them first", "list_priority", name=name, on=True), _b("No", "list_priority", name=name, on=False))

    def list_priority(self, name: str, on: bool) -> dict:
        cfg = self.cfg()
        if name in (cfg.get("weblists") or {}):
            cfg["weblists"][name]["priority"] = bool(on)
            self.save(cfg)
        return _say("Done." + (" Their mails come first, with a ★." if on else ""), _b("My lists", "lists_view"))

    def list_skip(self) -> dict:
        self.list_candidates = []
        return _say("Okay, I added them nowhere.")

    def lists_view(self) -> dict:
        found = self.lists()
        if not found:
            return _say("No lists yet. After you mail a list, I ask whether to keep it.")
        lines = [f"{'★ ' if v.get('priority') else ''}{k}: {len(v.get('members') or [])} companies" for k, v in found.items()]
        return _say("Your lists (mails from them count as enquiries):\n" + "\n".join(lines),
                    *[_b(f"{'Stop putting' if v.get('priority') else 'Put'} \"{k}\" first", "list_priority", name=k,
                         on=not v.get("priority")) for k, v in found.items()][:8])

    def priority_of(self, email: str) -> str:
        """The priority list an address belongs to, or ""."""
        mine = S.member(email or "")
        return next((name for name, v in self.lists().items() if v.get("priority") and mine in (v.get("members") or [])), "")

    # ── Prism Studio: reels and posts ────────────────────────────────────
    def reel(self, said: str = "") -> dict:
        if not self.has_ai():
            return _say("I need your Prism key.", _b("Add Prism key", "form", name="key"))
        if len(said.split()) < 4:
            self.asking = "reel"
            return _say("What should the reel say? Tell me the offer or news, and your contact.")
        engine = CB.get_reel()
        brand, colours = self.brand(), CB.get_brandkit().colours(self.brand())
        prompt = engine.build_prompt("\n".join(x for x in (said, self.about_me(), self.brand_words()) if x) + CB.get_brandkit().block(brand), colours, False)
        if "OUTPUT FORMAT" not in prompt:
            prompt += "\n\n" + engine.spec_instructions()
        try:
            self.spec = engine.parse_spec(self.ai("writer", prompt, timeout=180))
            if colours:
                self.spec["brand"] = colours
        except Exception as e:                                  # noqa: BLE001
            return _say(f"I could not write that reel: {e}", _b("Try again", "reel"))
        self.offer = "render_reel"
        words = []
        for n, scene in enumerate(self.spec.get("scenes", []), 1):
            text = []
            for key in ("lines", "heading", "value", "label", "tail", "caption", "name", "tagline", "tagline_lines", "items", "contact"):
                value = scene.get(key)
                text += value if isinstance(value, list) else [value] if value else []
            words.append(f"{n}. " + " · ".join(str(t) for t in text))
        return _say("This is what the reel will say:\n" + "\n".join(words) + "\n\nShall I make it?",
                    _b("Yes, make the reel", "render_reel"), _b("Write it again", "reel", said=said))

    def render_reel(self) -> dict:
        if not self.spec:
            return self.reel()
        if self.video["running"]:
            return _say("A reel is already being made.", _b("Is it ready?", "reel_ready"))
        path = os.path.join(self.studio, f"reel {time.strftime('%Y-%m-%d %H.%M.%S')}.mp4")
        making = os.path.join(self.uploads, f"reel_{secrets.token_hex(6)}.mp4")      # a half-made one never shows among the finished
        job = self.video = {"running": True, "done": 0, "total": 1, "path": path, "error": "", "seconds": 0.0}
        spec, logo = self.spec, self.logo()

        def run():
            try:
                if logo:
                    spec_now = {**spec, "_assets": CB.get_assets().collect([logo])}
                else:
                    spec_now = spec
                with render_turn():
                    started = time.time()
                    CB.get_reel().render(spec_now, making, on_progress=lambda d, t: job.update(done=d, total=t or 1))
                    os.replace(making, path)
                    job["seconds"] = time.time() - started
            except Exception as e:                              # noqa: BLE001
                job["error"] = str(e)
            finally:
                job["running"] = False
                self.notes.append(self.reel_ready())

        threading.Thread(target=run, daemon=True).start()
        return _say("Making your reel. You can carry on with other things.", _b("Is it ready?", "reel_ready"))

    def reel_ready(self) -> dict:
        job = self.video
        if job["running"]:
            return _say(f"Still making it: {100 * job['done'] // job['total']}%.", _b("Is it ready?", "reel_ready"))
        if job["error"] or not os.path.exists(job["path"]):
            return _say("The reel failed: " + (job["error"] or "nothing has been made yet."), _b("Try again", "render_reel"))
        return _say(f"Your reel is ready (made in {job['seconds']:.0f} seconds).", file=self.share(job["path"]), kind="video")

    def reels(self) -> list:
        """The finished reels, newest first."""
        names = sorted((n for n in os.listdir(self.studio) if n.endswith(".mp4")), reverse=True)[:20]
        return [{"name": n, "url": self.share(os.path.join(self.studio, n))} for n in names]

    def share(self, path: str) -> str:
        doc = secrets.token_urlsafe(8)
        self.docs[doc] = path
        return f"/doc/{doc}"

    # ── WhatsApp broadcast ───────────────────────────────────────────────
    def broadcast(self, tag: str = "") -> dict:
        """To all contacts, or only to those under `tag`."""
        try:
            found = self._wa("templates/list").get("templates") or []
        except Exception as e:                                  # noqa: BLE001
            return _say(f"I could not reach WhatsApp: {e}")
        usable = [t for t in found if str(t.get("status", "")).upper() == "APPROVED"]
        path = self.last_file()
        name, kind = os.path.basename(path), file_kind(path)
        carry = [t for t in usable if kind and file_header(t) == kind]
        waiting = [t["name"] for t in found if str(t.get("status", "")).upper() == "PENDING" and kind and file_header(t) == kind]
        words = ""
        if path and not kind:
            words = f"WhatsApp cannot send {name}. It takes {', '.join(HEADERS.values())}.\n"
        elif path and carry:
            words = f"{name} can go with the messages marked 📎.\n"
        elif path:
            words = f"None of your approved messages can carry {name}. I can write one with it and ask Meta to approve it.\n"
        if waiting:
            words += f"Still waiting for Meta's answer: {', '.join(waiting[:3])}.\n"
        write = _b(f"Write one with {name}" if kind else "Write a new message", "wa_make")
        if not usable:
            return _say((words or "You have no approved message yet.\n") + "WhatsApp only allows an approved message. Meta usually answers within a day.", write, wa={"tab": "templates"})
        return _say(words + "WhatsApp only allows an approved message. Which one should go to " + ("these people?" if tag else "all your contacts?"),
                    *[_b(("📎 " if t in carry else "") + t["name"], "wa_template", name=t["name"], language=t.get("language") or "en_US", tag=tag)
                      for t in [*carry, *(t for t in usable if t not in carry)][:8]], write)

    # ── the file a message opens with ────────────────────────────────────
    def last_file(self) -> str:
        return next((f for f in reversed(self.out["files"]) if os.path.exists(f)), "")

    def wants_file(self) -> bool:
        """The question on screen is the file of a WhatsApp message."""
        f = self.filling
        return self.asking == "wa_blank" and next((kind for key, _label, kind in f.get("blanks") or [] if key not in f["vars"]), "") == "link"

    def _library(self, path: str) -> str:
        """The file into their WhatsApp Media Library; Meta gets it from there when the message goes out."""
        if os.path.getsize(path) > 16 * 1024 * 1024:
            raise ValueError("That file is over 16 MB, the most WhatsApp takes here.")
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        got = self._wa("media/upload", filename=os.path.basename(path), mime=mimetypes.guess_type(path)[0] or "", data=data, _timeout=180)
        return str((got.get("asset") or {})["id"])

    def wa_file(self, path: str) -> dict:
        f, again = self.filling, _b("Upload the file", "upload", kind="wafile")
        self.asking = "wa_blank"
        if file_kind(path) != f["format"]:
            return _say(f"This message opens with {HEADERS[f['format']]}. {os.path.basename(path)} is not one.", again, _b("Don't send", "cancel"))
        try:
            f["vars"]["header"] = {"asset_id": self._library(path)}
        except Exception as e:                                  # noqa: BLE001 — WhatsApp's own words
            return _say(f"That file could not be used: {e}", again, _b("Don't send", "cancel"))
        f["file"], f["ask"] = os.path.basename(path), False
        return self._next_blank()

    def wa_refile(self) -> dict:
        if not self.filling.get("format"):
            return _say("That message has no file.")
        if self.pending and self.pending["kind"] == "wabroadcast":
            self.cancel()                                       # the draft with the old file
        self.filling["vars"].pop("header", None)
        self.filling.update(ask=True, file="")
        return self._next_blank()

    # ── a new message, written here and approved by Meta ─────────────────
    def wa_make(self) -> dict:
        path = self.last_file()
        kind = file_kind(path)
        self.asking = "wa_make"
        return _say((f"It will open with {os.path.basename(path)}. " if kind else "") + "What should the message say? One line is enough, for example: our new 2027 catalogue, reply for a quotation.",
                    _b("Use another file" if kind else "Add a file", "upload", kind="wafile"), _b("Don't make it", "cancel"))

    def wa_draft(self, said: str) -> dict:
        path = self.last_file()
        kind, text = file_kind(path), said
        if self.has_ai():
            text = self.ai("writer", f"Write one short WhatsApp message from a business to its customers. What it says: {said[:600]}. {self.about_me()}\nTwo to four short lines, in the language of that line. "
                           "Do not write a greeting or a subject. No blanks, brackets or placeholders. Invent no facts, prices or offers. Only the message.", timeout=60)
        text = re.sub(r"\{+[^{}]*\}+", "", text).strip(" \n\"'")
        text = re.sub(r"\n{3,}", "\n\n", re.sub(r"^(hello|hi|dear|namaste)\b[^\n,!]{0,40}[,!]\s*", "", text, flags=re.I))[:900].strip()
        if not text:
            return self.wa_make()
        stem = re.sub(r"[^a-z0-9]+", "_", (os.path.splitext(os.path.basename(path))[0] if kind else said).lower()).strip("_")[:30] or "message"
        self.pending = {"id": secrets.token_hex(6), "kind": "watemplate", "name": f"{stem}_{time.strftime('%d%b_%H%M%S').lower()}", "path": path if kind else "", "format": kind,
                        "language": "gu" if re.search(r"[\u0a80-\u0aff]", text) else "hi" if re.search(r"[\u0900-\u097f]", text) else "en_US",
                        "body": f"Hello {{{{1}}}},\n\n{text}"}
        return _say((f"📎 {os.path.basename(path)}\n\n" if kind else "") + self.pending["body"].replace("{{1}}", "[first name]") + "\n\nReply STOP to stop these messages.\n\n"
                    "Nobody gets this yet. Shall I send it to Meta for approval" + (", with the file as the sample?" if kind else "?"),
                    _b("Yes, send for approval", "confirm", id=self.pending["id"]), _b("Write it again", "wa_make"), _b("Don't send", "cancel"))

    def _send_template(self, p) -> dict:
        parts = [{"type": "BODY", "text": p["body"], "example": {"body_text": [["Asha"]]}}, {"type": "FOOTER", "text": "Reply STOP to stop these messages."}]
        try:
            if p["format"]:
                handle = self._wa("templates/upload_sample", asset_id=self._library(p["path"]), format=p["format"].lower(), _timeout=180)["handle"]
                parts.insert(0, {"type": "HEADER", "format": p["format"], "example": {"header_handle": [handle]}})
            self._wa("templates/create", name=p["name"], language=p["language"], category="MARKETING", components=parts)
        except Exception as e:                                  # noqa: BLE001 — WhatsApp's own words, and what Meta wants changed
            issues = "; ".join(str(i.get("message") or "") for i in (getattr(e, "detail", None) or {}).get("issues") or [])
            return _say(f"It was not sent for approval: {e} {issues}".strip(), _b("Write it again", "wa_make"))
        return _say(f"Sent to Meta as {p['name']}. The answer usually comes within a day. Once it is approved, tell me: whatsapp this file to the csv",
                    wa={"tab": "templates"})

    def wa_template(self, name: str, language: str = "en_US", tag: str = "") -> dict:
        from addons.whatsapp.campaigns_page import template_blanks
        try:
            found = self._wa("templates/list").get("templates") or []
        except Exception as e:                                  # noqa: BLE001
            return _say(f"I could not reach WhatsApp: {e}")
        t = next((t for t in found if t.get("name") == name and (t.get("language") or "en_US") == language), None)
        if t is None:
            return _say("That message is no longer in your WhatsApp account.")
        self.filling = {"name": name, "language": language, "tag": tag, "blanks": sorted(template_blanks(t), key=lambda b: b[2] != "link"), "format": file_header(t), "file": "", "ask": False, "vars": {}, "shown": {},
                        "body": next((c.get("text") or "" for c in t.get("components") or [] if c.get("type") == "BODY"), "")}
        return self._next_blank()

    def _filled(self) -> str:
        f = self.filling
        return re.sub(r"\{\{\s*(\d+)\s*\}\}", lambda m: f["shown"].get(m.group(1), m.group()), f["body"])

    def _next_blank(self) -> dict:
        f = self.filling
        todo = next(((k, label, kind) for k, label, kind in f["blanks"] if k not in f["vars"]), None)
        if todo is None:
            self.asking = ""
            return self._ready_wa(f["name"], f["language"], f["tag"], f["vars"])
        key, label, kind = todo
        self.asking = "wa_blank"
        if kind == "link":
            path = self.last_file()
            if path and not f["ask"] and file_kind(path) == f["format"]:
                return self.wa_file(path)
            return _say(f"This message opens with {HEADERS[f['format']]}. Upload it here, or type its web link starting with https://",
                        _b("Upload the file", "upload", kind="wafile"), _b("Don't send", "cancel"))
        details = self.these.get("details") or [] if f["tag"] else []
        return _say(f"{self._filled()}\n\nWhat goes in {label}? Type words that are the same for everyone" + (", or choose what differs for each person." if key.isdigit() else "."),
                    _b("Their first name", "wa_blank", source="first_name"), _b("Their full name", "wa_blank", source="name"),
                    *[_b(f"Their {d.replace('_', ' ')}", "wa_blank", source="attribute", text=d) for d in details[:8]], _b("Don't send", "cancel"))

    def wa_blank(self, source: str = "static", text: str = "") -> dict:
        from addons.whatsapp.campaigns_page import variable_spec
        f = self.filling
        todo = next(((k, kind) for k, _label, kind in f.get("blanks") or [] if k not in f["vars"]), None)
        if todo is None:
            return _say("That message is already filled in.")
        key, kind = todo
        text = text.strip()[:500]
        if kind == "link":
            if not re.match(r"https://\S+\.\S+$", text):
                self.asking = "wa_blank"
                return _say("That is not a web link. Upload the file, or type a link that starts with https://", _b("Upload the file", "upload", kind="wafile"), _b("Don't send", "cancel"))
            f["vars"][key] = {"link": text}
        else:
            if source not in ("static", "first_name", "name", "attribute") or source in ("static", "attribute") and not text:
                return self._next_blank()
            f["vars"][key] = variable_spec(source, text)
            f["shown"][key] = {"first_name": "[first name]", "name": "[full name]", "attribute": f"[{text.replace('_', ' ')}]"}.get(source, text)
        return self._next_blank()

    def _ready_wa(self, name: str, language: str, tag: str, variables: dict) -> dict:
        try:
            made = self._wa("campaigns/create", name=f"Web {name} {time.strftime('%d %b %H:%M')}", template_name=name,
                            language=language, audience={"tags": [tag] if tag else []}, variables=variables, retry={"max": 0})
            cid = made.get("campaign_id")
            report = self._wa("campaigns/preflight", campaign_id=cid).get("preflight") or {}
        except Exception as e:                                  # noqa: BLE001
            return _say(f"I could not prepare it: {e}")
        if not report.get("ok"):
            why = "; ".join(str(x.get("message", "")) for x in report.get("blocking") or []) or "no reason given"
            return _say(f"This cannot be sent yet: {why}")
        self.pending = {"id": secrets.token_hex(6), "kind": "wabroadcast", "campaign": cid, "tag": tag, "name": name}
        cost = (report.get("cost") or {}).get("total")
        gaps = [t for t in self.filling["shown"].values() if t.startswith("[") and t not in ("[first name]", "[full name]")]
        shown = self.filling["file"] or (variables.get("header") or {}).get("link", "")
        return _say((f"📎 {shown}\n\n" if shown else "") + (f"{self._filled()}\n\n" if self.filling["body"] else "") + f"'{name}' will reach {int(report.get('recipients') or 0)} people."
                    + (f"\nAbout Rs. {cost} in Meta's charges (an estimate)." if cost is not None else "")
                    + (f"\nAnyone with no {' or '.join(t.strip('[]') for t in gaps)} saved gets a dash there." if gaps else "")
                    + "\nA sent message cannot be recalled. Send it now?",
                    _b("Yes, send", "confirm", id=self.pending["id"]), *([_b("Use another file", "wa_refile")] if shown else []), _b("Don't send", "cancel"))

    def _send_broadcast(self, p) -> dict:
        try:
            self._wa("campaigns/launch", campaign_id=p["campaign"])
        except Exception as e:                                  # noqa: BLE001
            if maybe_went(e):
                return _say("I can't tell whether the broadcast started. Look at your WhatsApp campaigns before you ask again, "
                            "or people may get it twice.", wa={"tab": "campaigns"})
            return _say(f"Not sent: {e}")
        if p.get("tag"):                                        # who we wrote to: their answers come first
            rows = self.book.rows(self.book.group(p["tag"], "whatsapp"))
            self.book.campaign(p["campaign"], p["name"], time.strftime("%Y-%m-%d %H:%M"), [{"phone": r["mobile"], "person": r["id"]} for r in rows if r["mobile"]])
        return _say("The broadcast has started.")

    # ── one person's email address ───────────────────────────────────────
    def email_find(self, name: str, domain: str) -> dict:
        self.pending = {"id": secrets.token_hex(6), "kind": "leademail", "name": name[:80], "domain": domain[:120]}
        return _say(f"I will look for the email of {name} at {domain}. This uses your Prism credits. Go ahead?",
                    _b("Yes, find it", "confirm", id=self.pending["id"]), _b("No", "cancel"))

    def _find_email(self, p) -> dict:
        from prospector import gateway
        first, _, last = p["name"].partition(" ")
        rows = gateway.find_emails([{"ref": "1", "first_name": first, "last_name": last, "domain": p["domain"]}])
        if rows is None:
            return _say("The search failed. Check your Prism key and credits.")
        address = str(rows[0].get("email") or "") if rows else ""
        if not address:
            return _say("I found no address for that person.")
        import leads_web
        try:
            leads_web.keep(self.cfg(), p["name"], p["domain"], address)
            saved = "Saved in Leads."
        except Exception as e:                                  # noqa: BLE001 — the address was paid for: show it whatever happens
            saved = f"It could not be saved in Leads: {e}"
        return _say(f"{p['name']}: {address}\n{saved}", _b("Add to my mail list", "add_to_list", name=p["name"], address=address))

    def add_to_list(self, name: str, address: str) -> dict:
        if all(r["email"] != address for r in self.out["recipients"]):
            self.out["recipients"].append({"email": address, "name": name})
            self.out["versions"] = []
        return _say(f"Added. {len(self.out['recipients'])} on the list.", _b("Write a mail", "outreach"))


# a name and a company website, as typed: "find email of Rahul Shah at acme.com"
FIND_EMAIL = re.compile(r"e-?mail (?:id |address )?(?:of|for) ([\w.' \-]+?) (?:at|from) ([\w\-]+(?:\.[\w\-]+)+)", re.I)
