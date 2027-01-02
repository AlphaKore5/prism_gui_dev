"""Reels and posts in the owner's own brand: the brand, the festival calendar, drafts, pictures and what is finished.

The dates and which day gets a post are worked out by the program. The AI only writes words and draws pictures.
Nothing is ever published from here: a post is made ready, and the owner downloads it.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from datetime import date, datetime, timedelta

import core_bridge as CB
import festivals
import setup_steps as S

LOG = logging.getLogger("prism.webchat")
AHEAD = 5                               # a festival's draft is ready this many days before
EVERYWHERE = ("New Year's Day", "Christmas")        # the only listed days that are not India's own
WEEK = {1: (1,), 2: (1, 4), 3: (0, 2, 4), 4: (0, 1, 3, 4), 5: (0, 1, 2, 3, 4), 6: (0, 1, 2, 3, 4, 5), 7: tuple(range(7))}
THEMES = ("one thing we sell and who it is for", "a question customers often ask, and its answer", "a useful tip for the people who buy from us",
          "what to check before ordering", "a mistake buyers make, and how to avoid it", "how to get in touch with us and what to send for a quick answer")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3,9})\.?"
_OWN = re.compile(r"^(?:please )?(?:add|remember|note)\s+(?:the |our |my )?(?:festival |date |day )?(.{2,60}?)\s+(?:on|is on)\s+(?:the )?" + _DAY + r"\s*(?:to (?:the|my) (?:calendar|festivals))?$", re.I)
_lock = threading.RLock()


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


def _day(value: str) -> str:
    return date.fromisoformat(value).strftime("%d %b").lstrip("0")


class Studio:
    """Mixed into Chat."""

    # ── the brand, from what setup knows ─────────────────────────────────
    def brand(self) -> dict:
        """The engine's own brand kit: name, tagline, colours, tone and contact. Nothing is invented for a gap."""
        cfg = self.cfg()
        kit = {"name": self.detail("company"), "tagline": self.detail("tagline"), "tone": self.detail("brand_tone"), "contact": self.detail("contact") or self.detail("phone")}
        colour, logo = self.detail("brand_colour"), self.logo(cfg)
        if colour.startswith("#"):
            kit["accent"] = colour
        elif logo:
            kit.update(CB.get_reel().sample_brand([logo]) or {})
        return CB.get_brandkit().clean(kit)

    def logo(self, cfg=None) -> str:
        path = ((cfg or self.cfg())["inquiry"].get("profile") or {}).get("logo") or ""
        return path if os.path.isfile(path) else ""

    def brand_words(self) -> str:
        kit, lines = self.brand(), []
        for name, value in (("Tone", kit.get("tone")), ("Our line", kit.get("tagline")), ("Language", self.detail("post_lang")),
                            ("Our values, and what to avoid", self.detail("culture")), ("Contact to show", ", ".join(kit.get("contact") or []))):
            if value:
                lines.append(f"{name}: {value}")
        return "\n".join(lines)

    # ── the calendar ─────────────────────────────────────────────────────
    def coming(self, days: int, today: date | None = None) -> list:
        """[{name, date}] nearest first: the festivals the owner chose, and the days they added."""
        today, which = today or date.today(), self.detail("festivals")
        found = []
        if which in ("major", "all"):
            abroad = (self.detail("country") or "India").lower() != "india"
            found = [{"name": f["name"], "date": f["date"]} for f in festivals.upcoming(days, today)
                     if (f["name"] in EVERYWHERE if abroad else which == "all" or f["category"] == festivals.MAJOR)]
        for own in (self.cfg().get("webprofile") or {}).get("dates") or []:
            for year in (today.year, today.year + 1):
                try:
                    when = date(year, own["month"], own["day"])
                except (KeyError, TypeError, ValueError):       # 29 February in a common year
                    continue
                if 0 <= (when - today).days <= days:
                    found.append({"name": own["name"], "date": when})
        return sorted(found, key=lambda f: f["date"])

    def own_day(self, said: str) -> dict | None:
        """"add our foundation day on 12 June": a yearly date of their own."""
        got = _OWN.match(said.strip(" .!"))
        month = got and got.group(3).lower()[:3]
        if not got or month not in MONTHS:
            return None
        name, day, month = got.group(1).strip(), int(got.group(2)), MONTHS.index(month) + 1
        try:
            date(2028, month, day)
        except ValueError:
            return _say("That date does not exist. For example: add our foundation day on 12 June.")
        cfg = self.cfg()
        own = cfg.setdefault("webprofile", {}).setdefault("dates", [])
        own[:] = [d for d in own if d.get("name", "").lower() != name.lower()] + [{"name": name, "month": month, "day": day}]
        self.save(cfg)
        return _say(f"Added: {name}, every {day} {MONTHS[month - 1].capitalize()}. I will write its post {AHEAD} days before.", _b("See the calendar", "festival_list"))

    def festival_list(self) -> dict:
        found = self.coming(120)
        if not found:
            return _say("There are no festivals on your calendar for the next four months.", _b("Choose festivals", "change_detail", key="festivals"))
        return _say(f"The next four months. I write each one's post {AHEAD} days before.\nTo add your own: add our foundation day on 12 June.",
                    _b("Which festivals?", "change_detail", key="festivals"), _b("Posts a week", "change_detail", key="posts_week"),
                    table={"columns": ["Day", "Festival"], "rows": [[f["date"].strftime("%a %d %b"), f["name"]] for f in found]})

    # ── posts: kept until used ───────────────────────────────────────────
    def posts(self) -> list:
        try:
            with open(os.path.join(self.studio, "posts.json"), encoding="utf-8") as f:
                return [p for p in json.load(f) if isinstance(p, dict)]
        except FileNotFoundError:
            return []

    def _keep_post(self, post: dict) -> dict:
        path = os.path.join(self.studio, "posts.json")
        with _lock:
            kept = [p for p in self.posts() if p["id"] != post["id"]] + [post]
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(kept[-500:], f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        return post

    def _post(self, ident: str) -> dict | None:
        return next((p for p in self.posts() if p["id"] == ident), None)

    def _write_post(self, title: str, about: str, day: date | None = None, key: str = "", keep: dict | None = None, change: str = "") -> dict:
        ask = ("Write one short social media post with a few hashtags. Invent no facts, prices or offers. Reply with only the post.\n"
               f"{self.about_me()}\n{self.brand_words()}\nAbout: {about[:600]}")
        if change:
            ask += f"\nThe post now:\n{(keep or {}).get('text', '')}\nChange it like this: {change[:400]}"
        text = self.ai("writer", ask, timeout=90).strip()
        if not text:
            raise RuntimeError("the AI sent nothing back")
        return self._keep_post({**(keep or {"id": secrets.token_hex(6), "key": key, "title": title[:80], "about": about[:600], "picture": "",
                                            "day": day.isoformat() if day else "", "at": datetime.now().isoformat(timespec="seconds")}), "text": text, "state": "new"})

    def post(self, said: str = "") -> dict:
        if not self.has_ai():
            return _say("I need your Prism key.", _b("Add Prism key", "form", name="key"))
        if len(said.split()) < 4:
            self.asking = "post"
            return _say("What is the post about?")
        return self.post_see(self._write_post(said, said)["id"])

    def post_see(self, id: str) -> dict:
        p = self._post(id)
        if p is None:
            return _say("That post is no longer here.", _b("All posts", "view", name="studio"))
        picture = os.path.join(self.studio, p["picture"]) if p["picture"] else ""
        more = {"image": self.share(picture)} if picture and os.path.isfile(picture) else {}
        return _say(f"{p['title']}" + (f"\nTo post on {_day(p['day'])}" if p["day"] else "") + f"\n\n{p['text']}",
                    _b("Make the picture (uses credits)" if not more else "Draw the picture again (uses credits)", "post_picture", id=id), _b("Change the words", "post_change", id=id),
                    _b("Make a reel of it", "reel", said=f"{p['title']}. {p['about']}"), *([_b("Approve", "post_ok", id=id)] if p["state"] == "new" else [_b("I have posted it", "post_done", id=id)] if p["state"] == "approved" else []), _b("Delete", "post_drop", id=id), **more)

    def post_change(self, id: str, change: str = "") -> dict:
        p = self._post(id)
        if p is None:
            return self.post_see(id)
        if not change:
            self.asking = "postedit:" + id
            return _say("What should I change in the post?")
        return self.post_see(self._write_post(p["title"], p["about"], keep=p, change=change)["id"])

    def post_ok(self, id: str) -> dict:
        p = self._post(id)
        if p is None:
            return self.post_see(id)
        self._keep_post({**p, "state": "approved"})
        return _say("Approved." + (f" I will remind you to post it on {_day(p['day'])}." if p["day"] else "") + " Copy the words from here and put them on your page: I cannot post there for you.",
                    _b("Open it", "post_see", id=id), _b("I have posted it", "post_done", id=id))

    def post_done(self, id: str) -> dict:
        p = self._post(id)
        if p:
            self._keep_post({**p, "state": "posted"})
        return _say("Noted. It stays in Reels & Posts.")

    def post_drop(self, id: str) -> dict:
        p = self._post(id)
        if p:                                                   # kept in the file, so the same festival is not written again
            self._keep_post({**p, "state": "dropped"})
        return _say("Deleted.", _b("Put it back", "post_back", id=id)) if p else self.post_see(id)

    def post_back(self, id: str) -> dict:
        p = self._post(id)
        if p:
            self._keep_post({**p, "state": "new"})
        return self.post_see(id)

    def post_picture(self, id: str) -> dict:
        p = self._post(id)
        if p is None:
            return self.post_see(id)
        if self.drawing:
            return _say("A picture is already being made. I will show it here when it is ready.")
        self.drawing, cfg = p["title"], self.cfg()
        colours = CB.get_brandkit().colours(self.brand())
        ask = (f"A social media picture for this post. {p['title']}. {p['about']}\nThe post: {p['text'][:700]}\n{self.about_me()}\n{self.brand_words()}"
               + (f"\nBrand colour: {colours['accent']}" if colours.get("accent") else ""))

        def run():
            try:
                made, words = CB.get_image_gen().generate(ask, [], {**cfg, "openrouter_api_key": cfg.get("openrouter_api_key") or CB.ai_client.AI_KEY}, [self.logo(cfg)] if self.logo(cfg) else [])
                if not made:
                    raise RuntimeError(words)
                name = f"post {time.strftime('%Y-%m-%d %H.%M.%S')}{os.path.splitext(made)[1]}"
                shutil.move(made, os.path.join(self.studio, name))
                self._keep_post({**(self._post(id) or p), "picture": name})
                note = self.post_see(id)
            except Exception as e:                              # noqa: BLE001 — Prism's own words: out of credits, too busy...
                note = _say(f"The picture for {p['title']} was not made: {e}", _b("Try again (uses credits)", "post_picture", id=id))
            self.drawing = ""
            self.notes.append(note)
        threading.Thread(target=run, daemon=True).start()
        return _say("Drawing the picture. I will show it here in a minute.")

    def studio_view(self) -> dict:
        names = {"new": "Waiting for your yes", "approved": "Approved", "posted": "Posted"}
        mine = [p for p in reversed(self.posts()) if p["state"] in names][:40]
        nxt = self.coming(30)
        return _say(("Next: " + ", ".join(f"{f['name']} ({_day(f['date'].isoformat())})" for f in nxt[:3]) + ".\n" if nxt else "")
                    + "Your posts and finished reels. Prism makes them ready; you post them yourself.",
                    _b("Write a post", "post"), _b("Make a reel", "reel"), _b("Festival calendar", "festival_list"), _b("My brand", "change_group", name="Brand and posts"),
                    *([_b("Is my reel ready?", "reel_ready")] if self.video["path"] else []), *[_b("See: " + p["title"][:40], "post_see", id=p["id"]) for p in mine[:12]],
                    files=self.reels(), table={"columns": ["Post", "For", "State"], "rows": [[p["title"], _day(p["day"]) if p["day"] else "", names[p["state"]]] for p in mine]})

    def post_tasks(self, today: date) -> list:
        """Posts to approve, and approved ones whose day has come."""
        from work import _task
        now, out = today.isoformat(), []
        for p in sorted((p for p in self.posts() if p["day"] and p["day"] >= now), key=lambda p: p["day"]):
            if p["state"] == "new":
                out.append(_task("post:" + p["id"], p["title"], f"to post on {_day(p['day'])}", "yes", "studio", _b("Read it", "post_see", id=p["id"])))
            elif p["state"] == "approved" and p["day"] == now:
                out.append(_task("postday:" + p["id"], "Post it today: " + p["title"], "", "yours", "studio", _b("See", "post_see", id=p["id"])))
        return out

    # ── by itself: which draft is due. One at a time, and never twice for the same day ─
    def due_post(self, today: date) -> tuple | None:
        have = {p["key"] for p in self.posts() if p["key"]}
        for f in self.coming(AHEAD, today):
            key = f"{f['name']}:{f['date'].isoformat()}"
            if key not in have:
                return f"{f['name']} post", f"a warm greeting to our customers for {f['name']}", f["date"], key
        times = int(self.detail("posts_week") or 0) if (self.detail("posts_week") or "0").isdigit() else 0
        tomorrow = today + timedelta(days=1)                    # written the day before, so there is time to read it
        if times and tomorrow.weekday() in WEEK[min(7, times)]:
            key = "week:" + tomorrow.isoformat()
            if key not in have:
                theme = THEMES[sum(1 for k in have if k.startswith("week:")) % len(THEMES)]
                return f"Post for {tomorrow.strftime('%A')}", theme, tomorrow, key
        return None
