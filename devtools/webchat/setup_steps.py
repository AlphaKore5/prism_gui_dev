"""Everything Prism Sales needs to know before it can work, asked once by Prism Today.

Each answer is written where the desktop screens read it, so a detail given in
the chat is already filled in on the real screen, and the other way round.

How setup is kept short:
  · one answer serves every add-on (business name, phone, website, what you sell);
  · what can be worked out is never asked (mail servers, your own domain, your
    state from the GSTIN, the sender address);
  · the usual answer is a one-tap button (GST 18%, valid 30 days, chase after 2 days);
  · must-haves come first; the rest can wait ("Finish later") and is offered again;
  · a list uploaded once feeds Inquiry, Outreach and WhatsApp alike.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com",
             "rediffmail.com", "icloud.com", "ymail.com", "aol.com", "protonmail.com", "proton.me", "zoho.com"}

ANY = ("inbox", "email", "marketing", "leads", "reel")


def _get(cfg: dict, path: str):
    node = cfg
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            return None
    return node


def _set(cfg: dict, path: str, value) -> None:
    parts = path.split(".")
    node = cfg
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


@dataclass
class Step:
    key: str
    label: str
    features: tuple
    ask: str = ""
    kind: str = "text"              # text · number · choice · form · upload · screen
    where: tuple = ()               # config paths the answer is written to
    choices: tuple = ()             # (button label, value) — the usual answers, one tap each
    must: bool = False              # needed before the add-on can work at all
    minutes: float = 0.3            # what it costs the owner, for "about N minutes left"
    target: str = ""                # form name, upload kind or screen name
    how: str = ""                   # for screen steps: where to click
    group: str = "Your business"
    extra: dict = field(default_factory=dict)


STEPS = [
    # ── shared by every add-on ──────────────────────────────────────────
    Step("company", "Business name", ANY, "What is your business called? (as it should print on quotations)",
         where=("inquiry.company", "webprofile.company"), must=True),
    Step("sells", "What you sell", ANY, "What do you sell? One line, for example: MS brackets and fasteners for panel builders.",
         where=("webprofile.sells",), must=True),
    Step("phone", "Phone", ANY, "Which phone number should customers call?",
         where=("inquiry.profile.phone", "webprofile.phone")),
    Step("website", "Website", ANY, "Your website, if you have one.", where=("webprofile.website",),
         choices=(("No website", "-"),)),
    # ── Email Inquiries ─────────────────────────────────────────────────
    Step("mailbox", "Mailbox and app password", ("inbox", "email"), kind="form", target="mail", must=True, minutes=2,
         where=("inquiry.accounts",), group="Email Inquiries",
         ask="Connect the mailbox your customers write to. Type the password in the box, never in the chat."),
    Step("pricing", "How you price", ("inbox",), kind="choice", must=True, group="Email Inquiries",
         ask="How do you work out a price?", where=("webprofile.pricing",),
         choices=(("A price list (catalogue)", "list"), ("A formula (weight, size)", "formula"),
                  ("My own costing Excel", "own"), ("I price each one myself", "hand"))),
    Step("rates", "Price list", ("inbox",), kind="upload", target="rates", must=True, minutes=1, group="Email Inquiries",
         ask="Upload your price list (Excel or CSV with item, rate and unit columns).", where=("inquiry.rate_list",),
         extra={"when": ("pricing", "list")}),
    Step("formula", "Formula or costing sheet", ("inbox",), kind="screen", target="inquiries", must=True, minutes=4,
         group="Email Inquiries", where=("inquiry.cost_sheet", "inquiry.own_sheet"),
         how="On the Email Inquiries screen: Setup → 2 · Files → Make a formula sheet, or Use my own costing Excel.",
         extra={"when": ("pricing", "formula", "own")}),
    Step("signature", "Signed by", ("inbox", "email"), "Whose name signs the quotations and mails?",
         where=("inquiry.signature", "inquiry.profile.prepared_by"), group="Email Inquiries"),
    Step("gstin", "GSTIN", ("inbox",), "Your GSTIN? (I work out your state from it, for CGST/SGST or IGST)",
         where=("inquiry.profile.gstin",), group="Email Inquiries", choices=(("Not registered", "-"),)),
    Step("address", "Address", ("inbox",), "Your address, as it should print on the quotation.",
         where=("inquiry.profile.address",), group="Email Inquiries"),
    Step("gst", "GST on quotations", ("inbox",), kind="choice", where=("inquiry.terms.gst_percent",), group="Email Inquiries",
         ask="Which GST rate goes on your quotations?",
         choices=(("18%", 18), ("12%", 12), ("5%", 5), ("28%", 28), ("No GST", 0))),
    Step("payment", "Payment terms", ("inbox",), kind="choice", where=("inquiry.terms.payment",), group="Email Inquiries",
         ask="Your usual payment terms? Tap one or type your own.",
         choices=(("100% advance", "100% advance with PO"), ("50% advance", "50% advance, balance before dispatch"),
                  ("30 days credit", "30 days credit from invoice"))),
    Step("delivery", "Delivery time", ("inbox",), kind="choice", where=("inquiry.terms.delivery",), group="Email Inquiries",
         ask="Usual delivery time? Tap one or type your own.",
         choices=(("Ex-stock", "Ex-stock"), ("7 days", "7 days from PO"), ("15 days", "15 days from PO"),
                  ("3–4 weeks", "3–4 weeks from PO"))),
    Step("validity", "Quotation valid for", ("inbox",), kind="choice", where=("inquiry.terms.validity_days",),
         group="Email Inquiries", ask="How long is a quotation valid?",
         choices=(("15 days", 15), ("30 days", 30), ("7 days", 7))),
    Step("chase", "Chasing quiet customers", ("inbox",), kind="choice", where=("webprofile.chase",), group="Email Inquiries",
         ask="If a customer goes quiet after a quotation, when should I remind them?",
         choices=(("After 2 days, up to 3 times", "2x3"), ("After 4 days, up to 2 times", "4x2"), ("Never", "0x0"))),
    Step("customers", "Your customers list", ("inbox",), kind="upload", target="customers", minutes=1, group="Email Inquiries",
         ask="Have a list of your customers (Excel or CSV with emails)? Mails from them are never missed.",
         where=("weblists",), choices=(("I'll build it as I go", "-"),)),
    Step("bargain", "Bargaining limits", ("inbox",), kind="upload", target="policy", group="Email Inquiries",
         ask="Any rule on discounts (for example: up to 5% for orders above 1 lakh)? Type it or upload a note.",
         where=("webprofile.bargain",), choices=(("No discounts", "-"),)),
    Step("logo", "Logo", ("inbox", "reel"), kind="upload", target="logo",
         ask="Upload your logo (PNG or JPG). It goes on quotations and posts.", where=("inquiry.profile.logo",)),
    Step("mail_every", "Checking mail", ("inbox",), kind="choice", where=("webchat.every",), group="Email Inquiries",
         ask="How often should I look for new mail, in minutes?", choices=(("Every 10 minutes", 10), ("Every 20 minutes", 20), ("Every hour", 60)),
         extra={"default": "every 20 minutes"}),
    # ── Email Outreach ──────────────────────────────────────────────────
    Step("pace", "Sending speed", ("email",), kind="choice", must=True, where=("webprofile.pace",), group="Email Outreach",
         ask="How fast may I send bulk mail? Slower keeps you out of spam.",
         choices=(("Careful: 50 a day", "50x30"), ("Normal: 150 a day", "150x10"), ("Fast: 300 a day", "300x5"))),
    # ── Leads ───────────────────────────────────────────────────────────
    Step("buyers", "Who buys from you", ("leads",), "Who buys from you? For example: panel builders, OEMs, contractors.",
         where=("webprofile.buyers",), must=True, group="Leads"),
    Step("area", "Where to find buyers", ("leads",), "Which cities or regions should I look in?",
         where=("webprofile.area",), group="Leads", choices=(("All of India", "India"), ("Gujarat", "Gujarat"))),
    Step("leads_daily", "New people a day", ("leads",), kind="choice", where=("webprofile.leads_daily",), group="Leads",
         ask="Should I look for new people by myself every day? I show you the price and ask once before the first search.",
         choices=(("Only when I ask", "-"), ("20 a day", 20), ("50 a day", 50))),
    Step("leads_days", "Days to look for people", ("leads",), kind="choice", where=("webprofile.leads_days",), group="Leads",
         ask="On which days should the daily search run?",
         choices=(("Monday to Saturday", "mon-sat"), ("Monday to Friday", "mon-fri"), ("Every day", "mon-sun")), extra={"default": "every day", "fixed": True}),
    # ── WhatsApp ────────────────────────────────────────────────────────
    Step("wa_number", "WhatsApp number connected", ("marketing",), kind="screen", target="whatsapp", must=True, minutes=8,
         group="WhatsApp", where=("webprofile.wa_number",),
         how="On the WhatsApp screen: Settings → connect your number with Meta (a Facebook window opens in your browser)."),
    Step("hours", "Business hours", ("marketing",), kind="choice", where=("webprofile.hours",), group="WhatsApp",
         ask="When is someone there to answer WhatsApp?",
         choices=(("Mon–Sat, 10 to 7", "mon-sat 10:00-19:00"), ("Mon–Fri, 9 to 6", "mon-fri 09:00-18:00"),
                  ("Always", "always"))),
    Step("welcome", "Welcome and away messages", ("marketing",), kind="choice", where=("webprofile.welcome",),
         group="WhatsApp", ask="", choices=(("Use these", "ok"), ("No automatic messages", "-"))),
    Step("tone", "Reply style", ("marketing",), kind="choice", where=("webprofile.tone",), group="WhatsApp",
         ask="How should suggested WhatsApp replies sound?",
         choices=(("Short and polite, English", "short and polite, in English"),
                  ("Hindi and English mix", "friendly, Hindi-English mix"), ("Gujarati", "polite, in Gujarati"))),
    # ── Prism Studio ────────────────────────────────────────────────────
    Step("contact", "Contact on reels", ("reel",), "Which phone or website should reels and posts show?",
         where=("webprofile.contact",), group="Brand and posts"),
    Step("brand_colour", "Brand colour", ("reel",), kind="choice", where=("brand_kit.accent",), group="Brand and posts",
         ask="What is your main brand colour? Type its code, for example #1F5FBF, or a plain name such as blue.",
         choices=(("Take it from my logo", "logo"),)),
    Step("brand_tone", "How your brand speaks", ("reel",), kind="choice", where=("brand_kit.tone",), group="Brand and posts",
         ask="How should your posts and reels sound? Tap one or say it your way.",
         choices=(("Warm and simple", "warm, plain-spoken"), ("Expert and serious", "expert, serious, exact"), ("Young and lively", "young, lively, light humour"))),
    Step("post_lang", "Language of posts", ("reel",), kind="choice", where=("webprofile.post_lang",), group="Brand and posts",
         ask="Which language should posts be in?", choices=(("English", "English"), ("Hindi and English mix", "Hindi and English mix"), ("Gujarati", "Gujarati")),
         extra={"default": "English"}),
    Step("culture", "Values, and what to avoid", ("reel",), "What does your company stand for, and what should posts never show or say? One or two lines.",
         where=("webprofile.culture",), group="Brand and posts"),
    Step("tagline", "Your line", ("reel",), "Your tagline, exactly as you write it.", where=("brand_kit.tagline",), group="Brand and posts",
         choices=(("No tagline", "-"),), extra={"default": "none"}),
    Step("country", "Country", ("reel",), kind="choice", where=("webprofile.country",), group="Brand and posts",
         ask="Which country's festivals should I follow? I know India's; elsewhere I use New Year, Christmas and the dates you add.",
         choices=(("India", "India"),)),
    Step("festivals", "Festival posts", ("reel",), kind="choice", where=("webprofile.festivals",), group="Brand and posts",
         ask="Should I write a post before festivals? You approve each one.",
         choices=(("The big ones", "major"), ("All of them", "all"), ("No", "-")), extra={"fixed": True}),
    Step("posts_week", "Posts a week", ("reel",), kind="choice", where=("webprofile.posts_week",), group="Brand and posts",
         ask="How many other posts a week should I write for you? You approve each one.",
         choices=(("None", 0), ("2 a week", 2), ("3 a week", 3), ("5 a week", 5))),
]
BY_KEY = {s.key: s for s in STEPS}


COLOURS = {"red": "#C62828", "blue": "#1F5FBF", "navy": "#1B2A49", "green": "#2E7D32", "orange": "#EF6C00", "yellow": "#F9A825",
           "purple": "#6A1B9A", "pink": "#D81B60", "black": "#111111", "grey": "#616161", "gray": "#616161", "brown": "#6D4C41", "teal": "#00796B"}
NUMBERS = {"gst": (0, 100), "validity": (1, 365), "mail_every": (5, 120), "leads_daily": (20, 200), "posts_week": (0, 7)}


def typed(step: Step, said) -> tuple:
    """(value, "") for an answer in words, or (None, what is wrong with it)."""
    said = " ".join(str(said).split())[:600]
    for label, value in step.choices:
        if said.lower() == str(value).lower() or (said.lower() == label.lower() and (value == "-" or step.key not in ("payment", "delivery"))):      # those two print exactly as typed
            return value, ""
    if step.kind == "number" or step.key in NUMBERS:
        found = re.search(r"\d+(?:\.\d+)?", said)
        if not found:
            return None, "Please type a number, or tap one."
        number = float(found.group()) if step.key == "gst" and "." in found.group() else int(float(found.group()))
        low, high = NUMBERS.get(step.key, (0, 10 ** 9))
        return (number, "") if low <= number <= high else (None, f"It can be from {low} to {high}.")
    if step.key == "gstin":
        from addons.inquiry import profile
        said = said.upper().replace(" ", "")
        problem = profile.gstin_problem(said)
        return (None, f"That GSTIN does not look right: {problem}") if problem else (said, "")
    if step.key == "brand_colour":
        colour = COLOURS.get(said.lower()) or (said.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", said) else "")
        return (colour, "") if colour else (None, "I need the colour's code, for example #1F5FBF, or a plain name such as blue.")
    if step.key in ("pace", "chase", "hours", "pricing") or step.extra.get("fixed"):
        return None, "Please tap one of these."
    return (said, "") if said else (None, "Please type it, or tap one.")


def shown(step: Step, value) -> str:
    """A saved value as the owner would say it."""
    value = "" if value is None else str(value)
    if value in ("", "-"):
        return next((label for label, v in step.choices if v == "-"), "left out") if value else str(step.extra.get("default", ""))
    if value == "done" or step.kind in ("form", "upload", "screen"):
        return "done"
    label = next((label for label, v in step.choices if str(v) == value), "")
    return label or (f"every {value} minutes" if step.key == "mail_every" else value[:80])


def value_of(cfg: dict, step: Step) -> str:
    for path in step.where + ("webprofile." + step.key,):      # the last one holds "skipped" and "done"
        found = _get(cfg, path)
        if found not in (None, "", [], {}):
            return found if isinstance(found, str) else str(found)
    return ""


def applies(step: Step, cfg: dict, has) -> bool:
    if not any(has(f) for f in step.features):
        return False
    when = step.extra.get("when")
    return not when or (_get(cfg, "webprofile." + when[0]) in when[1:])


def write(cfg: dict, step: Step, value) -> None:
    """Put one answer everywhere it belongs, and the things that follow from it."""
    if value == "-":
        _set(cfg, "webprofile." + step.key, "-")
        for path in step.where:
            if path.startswith("brand_kit."):               # also read by the desktop's own reels
                _set(cfg, path, "")
        return
    for path in step.where:
        if path not in ("weblists", "inquiry.accounts"):
            _set(cfg, path, value)
    if step.key == "brand_colour" and value == "logo":
        _set(cfg, "brand_kit.accent", "")
        _set(cfg, "webprofile.brand_colour", "logo")
    inquiry = cfg.setdefault("inquiry", {})
    if step.key == "gstin":
        try:
            from addons.inquiry import profile
            state = profile.state_from_gstin(value)
            if state:
                _set(cfg, "inquiry.profile.state", state)
        except Exception:                               # noqa: BLE001 — the state is then asked on the screen
            pass
    if step.key == "chase":
        days, times = (int(x) for x in str(value).split("x"))
        inquiry["followup_days"], inquiry["max_reminders"] = days, times
        inquiry["auto_followup"] = bool(times)
    if step.key == "pace":
        per_day, gap = (int(x) for x in str(value).split("x"))
        block = cfg.setdefault("email", {})
        block["send"] = {**(block.get("send") or {}), "max_per_day": per_day, "gap_seconds": gap}
    if step.key == "company":
        inquiry.setdefault("signature", "")


def derived(cfg: dict) -> None:
    """What follows from what is already known, so it is never asked."""
    inquiry = cfg.setdefault("inquiry", {})
    boxes = inquiry.get("accounts") or []
    if boxes:
        address = boxes[0].get("address", "")
        domain = address.split("@")[-1].lower()
        knowledge = inquiry.setdefault("knowledge", {})
        own = knowledge.setdefault("own_domains", [])
        if domain and domain not in FREE_MAIL and domain not in own:
            own.append(domain)                  # your colleagues' mails are never read as enquiries
        profile = inquiry.setdefault("profile", {})
        profile.setdefault("email", address)
    if inquiry.get("company") and not inquiry.get("signature"):
        inquiry["signature"] = inquiry["company"]
    if inquiry.get("signature"):
        inquiry.setdefault("profile", {}).setdefault("prepared_by", inquiry["signature"])


def member(address: str) -> str:
    """What goes on a list: the whole company's domain, or the address itself for Gmail and the like."""
    address = address.strip().lower()
    domain = address.split("@")[-1]
    return address if domain in FREE_MAIL else domain


def sync_lists(cfg: dict) -> None:
    """Every list's companies are customers to Email Inquiries."""
    knowledge = cfg.setdefault("inquiry", {}).setdefault("knowledge", {})
    customers = set(knowledge.get("customers") or [])
    for found in (cfg.get("weblists") or {}).values():
        customers.update(found.get("members") or [])
    knowledge["customers"] = sorted(customers)


def hours_block(value: str):
    """'mon-sat 10:00-19:00' as the WhatsApp settings keep it."""
    if value == "always":
        return None
    found = re.match(r"(\w{3})-(\w{3}) (\d\d:\d\d)-(\d\d:\d\d)", value or "")
    if not found:
        return None
    days = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
    first, last = days.index(found.group(1)), days.index(found.group(2))
    return {"tz": "Asia/Kolkata", "days": {d: [[found.group(3), found.group(4)]] for d in days[first:last + 1]}}
