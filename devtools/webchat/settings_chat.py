"""Changing a setting by saying so. A simple one is changed here, with an Undo; a big one gets a button to its own screen.

Every answer goes through setup_steps, which writes it where the desktop's screens read it, so there is one copy only.
A password is only ever typed in a password box.
"""
from __future__ import annotations

import re

import licensing
import setup_steps as S

ASK = re.compile(r"^(?:please |can you |could you |i (?:want|need|would like) to |let'?s )*(?:change|set|update|edit|add|correct|replace|switch|configure|connect|fix)\b|"
                 r"^(?:i|we) (?:have|got) (?:a |an )?(?:new|another|different)\b|^(?:where|how) (?:do|can) i (?:change|set|add|edit|update|connect)\b", re.I)
VALUE = re.compile(r"(?:\bto\b|\bas\b|=|:|\bis\b)\s+(.+)$", re.I)
DEFAULT = re.compile(r"\b(settings?|default|always|usual|every quotation|all quotations|from now)\b", re.I)
ON_THE_DRAFT = ("payment", "delivery", "gst", "validity")       # with a quotation on screen these words are about that quotation
WA = lambda tab, section="": {"wa": {"tab": tab, "args": {"section": section, "sub": section} if section else {}}}

# (words, licence features, what it is called, where it goes). First match wins, so the longer names come first.
TOPICS = [
    (r"whats ?app.*(number|connect)|(number|connect).*whats ?app", ("marketing",), "WhatsApp number", ("open", WA("settings", "connection"))),
    (r"whats ?app.*(profile|about|address|description|details)|business profile", ("marketing",), "WhatsApp business profile", ("open", WA("settings", "profile"))),
    (r"quick repl", ("marketing",), "Quick replies", ("open", WA("settings", "replies"))),
    (r"\bai agent|agent'?s? (knowledge|answers)|teach .*agent", ("marketing",), "WhatsApp AI agent", ("open", WA("automations", "agents"))),
    (r"who gets (the )?chats?|chats? (are )?shared|assign.*chats?|team member", ("marketing",), "Who gets the chat", ("open", WA("settings", "team"))),
    (r"whats ?app.*(template|message)s?\b", ("marketing",), "WhatsApp templates", ("open", WA("templates"))),
    (r"welcome|away message", ("marketing",), "", ("step", "welcome")),
    (r"business hours|working hours|opening hours", ("marketing",), "", ("step", "hours")),
    (r"reply style", ("marketing",), "", ("step", "tone")),
    (r"quot\w* (template|format|layout|design|number)|(template|format|layout) (of|for) (the |my |our )?quot|terms (and|&) conditions|\bpan\b|jurisdiction", ("inbox",), "Quotation details",
     ("open", {"screen": "inquiries", "record": "setup:4"})),
    (r"bank|account number|ifsc|\bupi\b", ("inbox",), "Bank details on quotations", ("form", "bank")),
    (r"(formula|costing) (sheet|excel)", ("inbox",), "Costing sheet", ("open", {"screen": "inquiries", "record": "setup:1"})),
    (r"price list|rate list|catalogue prices", ("inbox",), "", ("step", "rates")),
    (r"customers? list|list of customers", ("inbox",), "", ("step", "customers")),
    (r"discount (rule|limit)|bargain", ("inbox",), "", ("step", "bargain")),
    (r"office hours|sending (hours|days)|send from (prism'?s? )?server", ("email",), "Office hours for sending", ("open", {"mail": {"tab": "write"}})),
    (r"daily limit|mails? (a|per) day|sending speed|\bpace\b|gap between", ("email",), "Sending speed", ("form", "pace")),
    (r"sending (account|address|mailbox)|mailbox|app password|e-?mail (account|address|id|password)|(another|new|second) e-?mail", ("inbox", "email"), "Mailbox", ("form", "mail")),
    (r"how often|check(ing)? (the |my )?mail", ("inbox",), "", ("step", "mail_every")),
    (r"deadline|remind(er)? (for|to|list)", ("email",), "Deadline reminders", ("open", {"mail": {"tab": "reminders"}})),
    (r"reminders?|chas(e|ing)|follow.?ups?|quiet customers", ("inbox",), "", ("step", "chase")),
    (r"signature|signed by", ("inbox", "email"), "", ("step", "signature")),
    (r"\bgstin\b|gst number", ("inbox",), "", ("step", "gstin")),
    (r"\bgst\b", ("inbox",), "", ("step", "gst")),
    (r"payment terms?|terms of payment", ("inbox",), "", ("step", "payment")),
    (r"delivery( time)?", ("inbox",), "", ("step", "delivery")),
    (r"validity|valid for", ("inbox",), "", ("step", "validity")),
    (r"how (we|i) price|pricing method", ("inbox",), "", ("step", "pricing")),
    (r"logo", ("inbox", "reel"), "", ("step", "logo")),
    (r"leads? (a|per|every) day|daily leads?", ("leads",), "", ("step", "leads_daily")),
    (r"days? (for|of) (the )?leads?", ("leads",), "", ("step", "leads_days")),
    (r"who buys|target (customers?|buyers?)|kind of (buyers?|customers?)|buyers\b", ("leads",), "", ("step", "buyers")),
    (r"\barea\b|regions?|cities|where to (look|find)", ("leads",), "", ("step", "area")),
    (r"brand colou?rs?|colou?rs?\b", ("reel",), "", ("step", "brand_colour")),
    (r"tag ?line|slogan", ("reel",), "", ("step", "tagline")),
    (r"brand (tone|voice)|tone of (the |my |our )?posts?", ("reel",), "", ("step", "brand_tone")),
    (r"language of (the |my |our )?posts?|posts? language", ("reel",), "", ("step", "post_lang")),
    (r"culture|values", ("reel",), "", ("step", "culture")),
    (r"festivals?", ("reel",), "", ("step", "festivals")),
    (r"country", ("reel",), "", ("step", "country")),
    (r"posts? (a|per|every) week|weekly posts?", ("reel",), "", ("step", "posts_week")),
    (r"contact (on|for) (the )?(reels?|posts?)", ("reel",), "", ("step", "contact")),
    (r"(company|business|firm) name", S.ANY, "", ("step", "company")),
    (r"what we (sell|make)", S.ANY, "", ("step", "sells")),
    (r"phone|contact number|mobile number", S.ANY, "", ("step", "phone")),
    (r"website", S.ANY, "", ("step", "website")),
    (r"\baddress\b", ("inbox",), "", ("step", "address")),
]
TOPICS = [(re.compile(r"(?:\b|(?<=\W))(?:" + words + ")", re.I), *rest) for words, *rest in TOPICS]


def _b(label, do, **args):
    return {"label": label, "do": do, "args": args}


def _say(text, *buttons, **more):
    return {"text": text, "buttons": list(buttons), **more}


class Settings:
    """Mixed into Chat."""

    def settings_words(self, said: str) -> dict | None:
        """An answer when the line asks to change a setting, else None."""
        plain = said.strip(" .!?")
        if re.match(r"^(change |my |open |show )?settings$", plain, re.I):
            return self.change_menu()
        if not ASK.match(plain):
            return None
        if re.search(r"\b(his|her|their)\b|(?<!let)(?<!company)'s\b|\b(customers?|clients?|people|them|everyone) (about|that)\b", plain.replace("’", "'"), re.I):
            return None                                             # about somebody else, or news to tell: not a setting of ours
        start = ASK.match(plain).end()
        value = VALUE.search(plain, start)
        head = plain[:value.start()] if value else plain            # the setting is named before its new value, never inside it
        found = next((t for t in TOPICS if t[0].search(head)), None) or (None if value is None else next((t for t in TOPICS if t[3][0] != "step" and t[0].search(plain)), None))
        if not found:
            return None
        _words, features, label, (kind, target) = found
        if self.draft and kind == "step" and target in ON_THE_DRAFT and not DEFAULT.search(plain):
            return None
        if not any(licensing.has(f) for f in features):
            return _say("That is not in your plan.")
        if kind == "form":
            return self.form(target)
        if kind == "open":
            return self._show_place(label, target)
        return self.change_value(target, value.group(1)) if value else self.change_detail(target)

    def _show_place(self, label: str, target: dict) -> dict:
        if "wa" in target:
            button = _b("Open " + label, "view", name="whatsapp", **target["wa"])
        elif "mail" in target:
            button = _b("Open " + label, "view", name="outreach", **target["mail"])
        else:
            button = _b("Open " + label, "view", name=target["screen"], record=target["record"])
        return _say(f"{label} is changed on its own screen. This opens it at the right place.", button)

    def change_value(self, key: str, said: str) -> dict:
        """Save one setting said in words, and offer the old one back."""
        st, cfg = S.BY_KEY[key], self.cfg()
        if st.kind in ("form", "upload", "screen") or key == "welcome":
            return self.change_detail(key)
        value, problem = S.typed(st, said) if said != "-" else ("-", "")
        if problem:
            asked = self.change_detail(key)
            asked["text"] = f"{problem}\n\n{asked['text']}"
            return asked
        old = S.value_of(cfg, st)
        S.write(cfg, st, value)
        self.save(cfg)
        self._after_change(key)
        return _say(f"{st.label} is now: {S.shown(st, value)}" + (f"\nBefore: {S.shown(st, old)}" if old and old != "-" else ""),
                    *([_b("Undo", "change_undo", key=key, value=old)] if old and old != str(value) else []))

    def change_undo(self, key: str, value: str) -> dict:
        st = S.BY_KEY.get(key)
        if st is None or st.kind in ("form", "upload", "screen"):
            return _say("I can't undo that one.")
        done = self.change_value(key, str(value))
        return _say(f"Put back. {done['text'].splitlines()[0]}")

    def _after_change(self, key: str) -> None:
        if key in ("hours", "tone"):
            self.wa_sync()

    def leave(self) -> dict:
        self.asking = ""
        return _say("Okay, it stays as it was.")

    # ── by module, for those who would rather look ───────────────────────
    def _places(self, group: str) -> list:
        """Buttons for what has no question of its own."""
        named = {"Email Inquiries": ("Quotation details", "Bank details on quotations", "Costing sheet"), "Email Outreach": ("Office hours for sending", "Sending speed"),
                 "WhatsApp": ("WhatsApp number", "WhatsApp business profile", "Quick replies", "WhatsApp AI agent", "Who gets the chat", "WhatsApp templates")}.get(group, ())
        return [_b(label, "change_place", what=label) for _w, features, label, _t in TOPICS if label in named and any(licensing.has(f) for f in features)]

    def change_place(self, what: str) -> dict:
        found = next((t for t in TOPICS if t[2] == what), None)
        if not found:
            return self.change_menu()
        return self.form(found[3][1]) if found[3][0] == "form" else self._show_place(what, found[3][1])

    def change_menu(self) -> dict:
        groups = list(dict.fromkeys(st.group for st in self._steps()))
        return _say("What should I change? You can also just say it, for example: change delivery time to 10 days.",
                    *[_b(g, "change_group", name=g) for g in groups], _b("Daily work", "routine_view"))

    def change_group(self, name: str) -> dict:
        cfg, lines, buttons = self.cfg(), [], []
        for st in self._steps(cfg):
            if st.group != name or st.key == "wa_number":
                continue
            lines.append(f"• {st.label}: {S.shown(st, S.value_of(cfg, st)) or 'not yet'}")
            buttons.append(_b(st.label, "change_detail", key=st.key))
        return _say(f"{name}\n" + "\n".join(lines) + "\n\nWhich one?", *buttons, *[p for p in self._places(name) if p["label"] not in {b["label"] for b in buttons}])

    def setup_tasks(self) -> list:
        """(key, label, needed) of what setup still lacks, must-haves first. Skipped ones are not shown."""
        cfg = self.cfg()
        left = [st for st in self._steps(cfg) if not S.value_of(cfg, st) and "default" not in st.extra]
        return [(st.key, st.label, st.must) for st in sorted(left, key=lambda st: not st.must)]
