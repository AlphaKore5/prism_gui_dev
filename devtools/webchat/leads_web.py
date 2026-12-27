"""Leads & Outreach on the web: the desktop's own Leads screen (addons/leads/panel.py), drawn as a web page by mirror.py.

    GET  /leads                 the page (mirror.html)
    POST /leads/open   {tab, find}      go to a tab; optionally type words in People's search box
    POST /leads/see    {seen, css}      what is on the screen now
    POST /leads/act    {i, do, ...}     press, type or choose something
    POST /leads/upload                  a file the screen asked for (raw body, X-Pick, X-Filename, X-Done on the last)
"""
from __future__ import annotations

import os
import re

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
