"""What did the owner mean by what they typed in the bar?

A table in code, not the AI: the same words always do the same thing, offline
and at once (plan, section 3.6). Anything it is not sure of comes back as two
or three choices, and anything it does not know comes back empty, for the AI or
the task screen.

A sentence that would change what Prism does ("never remind Shah Traders",
"follow up by yourself") is only ever returned as a request: the screen asks
the owner to confirm it before anything changes.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Intent:
    kind: str               # page, view, addon, go, pause, resume, rule_ask, rule_auto, rule_never, rule_price
    target: str = ""        # "payments"; for a rule: the job, the customer or the product
    value: str = ""         # a price

    @property
    def changes_something(self) -> bool:
        return self.kind.startswith("rule_") or self.kind in ("pause", "resume")


# Each phrase counts for its destination when all its words are there. A longer
# phrase counts for much more than a single word.
_PHRASES: dict[tuple[str, str], str] = {
    ("page", "payments"): """payment;payments;owe;owes;owed;overdue;outstanding;due;collections;unpaid;not paid;
        to pay me;money pending;udhaar;udhar;baaki;baki;vasooli;paisa;bill overdue;પૈસા;બાકી;પેમેન્ટ;ઉઘરાણી""",
    ("page", "quotes"): """quote;quotes;quotation;quotations;enquiry;enquiries;inquiry;inquiries;rfq;asked for a price;
        waiting for reply;bhav;કોટેશન;ઇન્ક્વાયરી;ભાવ""",
    ("view", "done"): """what did you do;what did you send;you did;sent today;went out;sent mails;activity;kya kiya;
        kya bheja;શું કર્યું""",
    ("view", "records"): """all records;records;everything;all customers;list customers;all bills and enquiries;
        sab record;રેકોર્ડ;બધા રેકોર્ડ""",
    ("view", "rules"): """on your own;automatic settings;auto send;by yourself;do automatically;khud kya;
        automatically settings""",
    ("view", "files"): """files;file;folders;folder;ફાઇલ""",
    ("view", "know"): """what do you know;business details;company details;gst;gst number;prices learned;have you learned;
        kya pata""",
    ("addon", "boq"): """boq;bill of quantities;tender estimate;takeoff""",
    ("addon", "gerber"): """gerber;pcb;circuit board;pcb quote;gerber files""",
    ("addon", "step"): """step;step file;3d;3d part;3d model;cad part""",
    ("addon", "email"): """email outreach;bulk email;bulk mail;email campaign;mail to many;newsletter""",
    ("addon", "leads"): """leads;lead;buyers;new buyers;find customers;prospect;prospects;naye customer""",
    ("addon", "whatsapp"): """whatsapp;whats app;વોટ્સએપ""",
    # the rest of Prism, which is still all there
    ("go", "reel"): """video;videos;reel;reels;make a video;short video;ad video;promo video;વિડિયો""",
    ("go", "runs"): """history;past work;old tasks;past tasks;previous tasks;earlier tasks;what did we run""",
    ("go", "artifacts"): """artifacts;saved outputs;my outputs;generated files""",
    ("go", "guide"): """guide;help;how do i;how to;tour;tutorial;support""",
    ("go", "config"): """settings;preferences;licence;license;language;my plan;credits;usage""",
}

_PAUSE = ("pause", "pause everything", "stop everything", "stop sending", "stop all", "hold all", "band karo",
          "kuch mat bhejo", "બંધ કરો", "dont send anything", "do not send anything")
_RESUME = ("resume", "unpause", "start again", "start sending", "chalu karo", "shuru karo", "ચાલુ કરો")

# the three things Prism can send, by the words that name them
_JOBS = (("payment", ("payment", "payments", "payment reminder", "payment reminders", "reminders", "reminder")),
         ("followup", ("follow up", "follow ups", "followup", "followups", "following up")),
         ("quote", ("quote", "quotes", "quotation", "quotations")))
_ASK = ("ask me before", "ask before", "without asking", "never send", "never follow", "se pehle", "puchho", "pucho",
        "dont follow up without", "dont send")
_AUTO = ("always", "automatically", "by yourself", "on your own", "khud bhej", "khud kar")
_NEVER = ("never remind", "never follow up with", "never chase", "dont remind", "do not remind", "stop reminding",
          "dont send reminders to", "do not send reminders to", "reminder mat bhejo", "mat bhejo reminder")

_PRICE = (
    re.compile(r"^(?:the )?(?:price|rate) (?:of|for) (?P<what>.+?) is (?:rs\.? ?|₹ ?)?(?P<money>\d[\d,]*(?:\.\d+)?)$"),
    re.compile(r"^charge (?:rs\.? ?|₹ ?)?(?P<money>\d[\d,]*(?:\.\d+)?) for (?P<what>.+)$"),
)


def words(text: str) -> list[str]:
    """Lower case, split on spaces and punctuation. Gujarati and Hindi vowel
    signs stay part of their word; "don't" becomes "dont"."""
    text = text.lower().replace("'", "").replace("’", "")
    return "".join(ch if unicodedata.category(ch)[0] in "LMN" else " " for ch in text).split()


def _has(said: list[str], phrase: str) -> bool:
    wanted = words(phrase)
    n = len(wanted)
    return any(said[i:i + n] == wanted for i in range(len(said) - n + 1))


def _any(said: list[str], phrases: Iterable[str]) -> bool:
    return any(_has(said, p) for p in phrases)


def _rule(text: str, said: list[str], customers: Iterable[str]) -> Intent | None:
    plain = " ".join(text.strip().rstrip(".?!").split())
    for shape in _PRICE:
        found = shape.match(plain.lower())
        if found:
            start, end = found.span("what")
            return Intent("rule_price", plain[start:end], found.group("money").replace(",", ""))
    if _any(said, _NEVER):
        for name in customers:
            if name and _has(said, name):
                return Intent("rule_never", name)
    job = next((key for key, names in _JOBS if _any(said, names)), "")
    if not job:
        return None
    if _any(said, _ASK):
        return Intent("rule_ask", job)
    if _any(said, _AUTO):
        return Intent("rule_auto", job)
    return None


def _score(said: list[str], phrases: str) -> float:
    total = 0.0
    for phrase in (p.strip() for p in phrases.split(";")):
        wanted = words(phrase)
        if not wanted:
            continue
        if _has(said, phrase):
            total += len(wanted) ** 2
        elif len(wanted) == 1 and len(wanted[0]) >= 6:          # a slip of the finger
            if difflib.get_close_matches(wanted[0], [w for w in said if len(w) >= 5], n=1, cutoff=0.82):
                total += 0.8
    return total


def route(text: str, customers: Iterable[str] = ()) -> list[Intent]:
    """One intent when sure, up to three when not, none when it means nothing
    here."""
    said = words(text)
    if not said:
        return []
    rule = _rule(text, said, customers)
    if rule:
        return [rule]
    if _any(said, _RESUME):
        return [Intent("resume")]
    if _any(said, _PAUSE):
        return [Intent("pause")]
    scored = sorted(((_score(said, phrases), key) for key, phrases in _PHRASES.items()), reverse=True)
    best = scored[0][0]
    if best <= 0:
        return []
    return [Intent(kind, target) for score, (kind, target) in scored if score >= best * 0.9 and score > 0][:3]
