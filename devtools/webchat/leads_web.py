"""Leads & Outreach on the web: the desktop's own Leads screen (addons/leads/panel.py), drawn as a web page by mirror.py.

    GET  /leads                 the page (mirror.html)
    POST /leads/open   {tab, find}      go to a tab; optionally type words in People's search box
    POST /leads/see    {seen, css}      what is on the screen now
    POST /leads/act    {i, do, ...}     press, type or choose something
    POST /leads/upload                  a file the screen asked for (raw body, X-Pick, X-Filename, X-Done on the last)
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time

import licensing

FEATURE = "leads"
TABS = ("people", "companies", "buyers", "sessions", "lists", "searches", "sequences", "analytics", "deals", "today", "stats")
# words in the chat -> a tab, first match wins
PLACES = (("compan|accounts?", "companies"), ("find buyers|buyers?", "buyers"), ("sessions?", "sessions"), ("saved search|searches", "searches"),
          ("lists?", "lists"), ("sequences?", "sequences"), ("analytics", "analytics"), ("deals?|pipeline", "deals"),
          ("due|tasks?", "today"), ("stat", "stats"), ("", "people"))
# said on the desktop, not true on the web
WORDS = {"The file is read on this computer and kept in your Prism folder — it is not sent anywhere.":
         "The file goes to your own Prism account and nowhere else."}
_mirror = [None]


def place(said: str):
    """{"tab"} when the words ask to open a Leads screen, else None."""
    low = said.lower()
    if not re.search(r"\b(open|go to|take me to)\b", low) or not re.search(r"\b(leads?|find buyers|saved search(es)?|sequences?|deals?|pipeline)\b", low):
        return None
    return {"tab": next(tab for pattern, tab in PLACES if not pattern or re.search(r"\b(" + pattern + r")", low))}


def start(app, chat, downloads: str):
    """Called once, on the Qt thread, before the server takes requests. The screen itself is built on first use."""
    import screen
    from mirror import Mirror
    import core_bridge as CB
    if not app.styleSheet():
        screen.style(app, CB.config.load())

    def build():
        from addons.leads.panel import LeadsPanel
        panel = LeadsPanel(CB.config.load())
        panel.navigate.connect(lambda _where: mirror.events.put({"do": "say", "text": "That screen is in the Prism app."}))
        return panel
    mirror = _mirror[0] = Mirror(app, "leads", build, chat.uploads, downloads, chat.share, WORDS)
    return mirror


def call(route: str, data: dict) -> dict:
    if not licensing.has(FEATURE):
        return {"ok": False, "error": "Leads is not in your plan."}
    mirror = _mirror[0]
    if route == "open":
        first = mirror.root is None
        mirror.run(mirror.show, 60)
        mirror.act_size(data.get("w"))
        if first and data.get("small"):                 # on a phone the people come first; Show filters brings the filters back
            mirror.post(lambda: [page.set_filters_shown(False) for page in (mirror.root._workbench._cockpit.leads, mirror.root._workbench._cockpit.companies)])
        tab = data.get("tab")
        if tab in TABS:
            mirror.post(lambda: _go(mirror, tab, str(data.get("find") or "")[:200]))
    elif route == "size":
        mirror.act_size(data.get("w"))
    elif route == "act":
        mirror.post(lambda: mirror.act(data))
    elif route != "see":
        return {"ok": False, "error": "Unknown request."}
    if mirror.root is None:
        mirror.run(mirror.show, 60)
    return {"ok": True, "tab": TABS[mirror.root._workbench._cockpit._stack.currentIndex()],
            **mirror.answer(str(data.get("seen") or ""), data.get("css") or [])}


def _go(mirror, tab: str, find: str) -> None:
    if any(d.isModal() for d in mirror._dialogs()):
        return                                          # a question is waiting: answer that first
    space = mirror.root._workbench._cockpit
    space._select(TABS.index(tab))
    if find and tab == "people":
        space.leads._search.setText(find)


# ── a search asked for in the chat: the screen's own Find new people, so the people found are kept in Leads,
#    nobody already found or removed comes back, and the credits are counted the same way ──────────────────
def folder(cfg: dict, name: str) -> str:
    """Where the Leads screen keeps its sessions, contacts..."""
    import identity
    import workspace
    return workspace.member_dir(identity.current()["mid"], cfg, "leads", name)


def filters_of(industries, titles, places) -> dict:
    """The rail's filters for a search in words. With no job title it looks for the people who decide, as the app does."""
    from addons.leads.workbench import _COMPANY_SEARCH_SENIORITY
    from prospector.filters import SearchSpec
    lines = lambda values: [part.strip() for v in values if isinstance(v, str) for part in v.split(",") if part.strip()][:10] if isinstance(values, list) else []
    titles = lines(titles)
    return SearchSpec.from_dict({"industries": {"include": lines(industries)}, "job_titles": {"include": titles},
                                 "seniority": {"include": [] if titles else list(_COMPANY_SEARCH_SENIORITY)},
                                 "locations": {"include": lines(places)}}).to_dict()


def _bench():
    mirror = _mirror[0]
    if mirror is None:
        raise TimeoutError("Leads is still starting. Try again in a moment.")
    if mirror.root is None:
        mirror.run(mirror.show, 60)
    bench = mirror.root._workbench
    for _ in range(40):                                 # the balance and the prices come from Prism's server
        if bench._credits_worker is None:
            break
        time.sleep(0.25)
    return mirror, bench


def _look(mirror, bench, filters: dict) -> dict:
    """On the Qt thread: may this search run now, and what can it cost at most?"""
    from prospector.filters import SearchSpec
    spec = SearchSpec.from_dict(filters)
    if mirror._dialogs():
        return {"why": "A question is open on the Leads screen. Answer it first."}
    if bench._jobs:
        return {"why": "Leads is busy with another job. Ask me again when it is done."}
    why = bench._missing_key()
    if why or not spec.is_searchable():
        return {"why": why or "Tell me who to look for."}
    pooled = bench._pooled()
    return {"why": "", "cost": bench._pool_search_ceiling(spec, []) if pooled else 0,
            "price": bench._pool_search_meta(spec, []) if pooled else "It uses your own search keys",
            "balance": bench._balance_line() if pooled else "", "target": bench._target.value()}


def search_look(filters: dict) -> dict:
    mirror, bench = _bench()
    return mirror.run(lambda: _look(mirror, bench, filters))


def search_start(filters: dict, target: int, cost: int, done) -> str:
    """Press Find new people with these filters. "" once it runs, else why not. `cost` is what the owner said yes to.
    done(people, words) is called from another thread when it ends."""
    mirror, bench = _bench()

    def press() -> str:
        now = _look(mirror, bench, filters)
        if now["why"]:
            return now["why"]
        if now["cost"] > cost:
            return "The price of this search has changed. Ask me again to see it."
        bench._filters.set_spec(filters)
        bench._active_search_id, bench._active_search_filters = "", None
        bench._target.setValue(target)
        bench._skip_seen.setChecked(True)               # nobody already found comes back
        bench._cockpit._select(0)
        bench._confirm_search = lambda *a: True         # the owner has just said yes to this same cost, in the chat
        try:
            bench._on_prepare()
        finally:
            del bench._confirm_search
        return "" if bench._jobs else bench._status.text() or "The search did not start."
    before = bench._session_id
    why = mirror.run(press)
    if not why:
        threading.Thread(target=_wait, args=(mirror, bench, before, done), daemon=True).start()
    return why


def _last_words(mirror, bench) -> str:
    """How the job ended, on the Qt thread. A box that only says so is closed: it is said in the chat."""
    from PySide6.QtWidgets import QMessageBox
    box = next((d for d in mirror._dialogs() if isinstance(d, QMessageBox) and d.standardButtons() == QMessageBox.StandardButton.Ok), None)
    if box is None:
        return bench._status.text()
    words = box.text()
    bench._status.setText(words)
    box.accept()
    return words


def _until_idle(bench) -> None:
    quiet = 0
    while quiet < 2:                                    # one job can hand over to the next: idle twice is idle
        time.sleep(1)
        quiet = 0 if bench._jobs else quiet + 1


def _wait(mirror, bench, before: str, done) -> None:
    def read():
        if bench._session_id != before:
            return list(getattr(bench._res, "all_leads", None) or []), bench._summary.text()
        return [], _last_words(mirror, bench)
    try:
        _until_idle(bench)
        people, words = mirror.run(read)
    except Exception:                                   # noqa: BLE001 — the chat must hear that it ended
        logging.getLogger("prism.webchat").exception("the search's end could not be read")
        people, words = [], "The search ended, but I could not read the result. Please look on the Leads screen."
    done(people, words)


# ── addresses for people already found: the screen's own Find e-mails and Find phones, with its own question and prices ──
def _find(mirror, bench, keys, what: str, answer) -> tuple:
    """On the Qt thread: press the button for these people. (the question it asked, why not). answer(lines) is what the owner said to it."""
    from addons.leads.cockpit import needs_phone, needs_reveal
    if mirror._dialogs():
        return [], "A question is open on the Leads screen. Answer it first."
    if bench._jobs:
        return [], "Leads is busy with another job. Ask me again when it is done."
    if not bench._pooled():
        return [], "This one uses your own search keys. Please do it on the Leads screen."
    rows = [p.row() for p in bench._people if not keys.isdisjoint(p.keys)]
    rows = [d for d in rows if needs_phone(d)] if what == "phone" else [d for d in rows if needs_reveal(d) or not (d.lead.email or "").strip()]
    if what == "email" and any(needs_reveal(d) for d in rows):
        rows = [d for d in rows if needs_reveal(d)]     # one question at a time: whoever is left can be asked for next
    if not rows:
        return [], "There is nobody here I can look up."
    asked: list = []

    def ask(_title, lines):
        asked[:] = [str(line) for line in lines]
        return answer(asked)
    bench._confirm_pool, bench._confirm_emails = ask, bench._confirm_pool_emails      # always asks, also for ten or fewer
    try:
        (bench._find_phones if what == "phone" else bench._find_emails)(rows)
    finally:
        del bench._confirm_pool, bench._confirm_emails
    return asked, "" if asked else bench._status.text() or "The search did not start."


def find_look(keys, what: str) -> dict:
    mirror, bench = _bench()
    asked, why = mirror.run(lambda: _find(mirror, bench, keys, what, lambda _lines: False))
    if asked:
        asked = asked + ([bench._balance_line()] if bench._balance_line() else [])
    return {"asked": asked, "why": why}


def find_start(keys, what: str, agreed: list, done) -> str:
    """Press it for real. `agreed` is the question the owner said yes to: a different price or number of people is asked again."""
    mirror, bench = _bench()

    def press():
        asked, why = _find(mirror, bench, keys, what, lambda lines: lines == agreed[:len(lines)])
        return why or ("" if bench._jobs else "The price or the people have changed. Ask me again to see it.")
    why = mirror.run(press)
    if why:
        return why

    def wait():
        try:
            _until_idle(bench)
            words = mirror.run(lambda: _last_words(mirror, bench))
        except Exception:                               # noqa: BLE001 — the chat must hear that it ended
            logging.getLogger("prism.webchat").exception("the lookup's end could not be read")
            words = "I could not read the result. Please look on the Leads screen."
        done(words)
    threading.Thread(target=wait, daemon=True).start()
    return ""


def keep(cfg: dict, name: str, company_site: str, email: str) -> None:
    """A person whose address was found from the chat, saved in Leads like one found there."""
    from addons.leads import contacts
    from prospector.models import Lead
    contacts.save(folder(cfg, "contacts"), [Lead(name=name, company=company_site, email=email)], via="email")
    mirror = _mirror[0]
    if mirror is not None and mirror.root is not None:
        mirror.post(mirror.root._workbench.reload_pool)


def found_today(cfg: dict, day: str) -> list:
    """(time, words) for each search finished that day, from either place."""
    from addons.leads import sessions
    out = []
    for s in sessions.list_sessions(folder(cfg, "sessions")):
        n = (s.get("counts") or {}).get("leads") or 0
        if n and str(s.get("created_at", "")).startswith(day):
            out.append((str(s["created_at"])[11:16], f"{n} new {'person' if n == 1 else 'people'} found: {s.get('label', '')}".rstrip(": ")))
    return out


def upload(ident: str, name: str, raw: bytes, more: bool) -> dict:
    """One file of a choice; the screen goes on once the last one is here. An empty name means Cancel."""
    if not licensing.has(FEATURE):
        return {"ok": False, "error": "Leads is not in your plan."}
    mirror = _mirror[0]
    waiting = mirror.__dict__.setdefault("arriving", {}).setdefault(ident, [])
    if name:
        folder = os.path.join(mirror.uploads, os.urandom(4).hex())
        os.makedirs(folder)
        path = os.path.join(folder, re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", os.path.basename(name))[-120:].lstrip(".") or "file")
        with open(path, "wb") as f:
            f.write(raw)
        waiting.append(path)
    if not more:
        mirror.uploaded(ident, mirror.arriving.pop(ident))
    return {"ok": True}


def picture(name: str) -> bytes:
    return _mirror[0].images.get(name, b"") if _mirror[0] else b""
