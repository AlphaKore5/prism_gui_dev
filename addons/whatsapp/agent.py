"""WhatsApp on Prism Today: which chats are waiting for a person.

The server already answers what it can (bots, AI agents, automations); this
only reports. WhatsApp lives on Prism's server, so it is read in the
background now and then (`refresh`) and the page shows what was last read, and
when. Nothing here sends a message, runs a broadcast or an ad: those cost
money and are done, with the cost shown, on the WhatsApp screen.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime

import i18n
import licensing
import paths
from agentkit.pages import Figure, Line, Page, PageSpec, Record

FRESH = 5 * 60              # seconds before the server is asked again
FILE = "whatsapp_today.json"
SHOWN = 8


def _path() -> str:
    return paths.user_dir(FILE)


def _read() -> dict:
    try:
        with open(_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _name(chat: dict) -> str:
    return chat.get("contact_name") or chat.get("contact_phone") or i18n.t("Someone")


class WhatsAppAgent:
    pages = (PageSpec("whatsapp", "WhatsApp", "WhatsApp", ("whatsapp", "chat", "chats", "messages", "inbox")),)

    def asks(self) -> dict:
        return {"whatsapp": i18n.t("Who is waiting on WhatsApp?")}

    # ── reading the server, off the screen's thread ──────────────────────
    def refresh_due(self, cfg: dict, now: float | None = None) -> bool:
        try:
            if not licensing.state().license_id:            # nothing to ask the server with
                return False
        except Exception:                                   # noqa: BLE001
            return False
        return (now or time.time()) - float(_read().get("at", 0)) >= FRESH

    def refresh(self, cfg: dict) -> None:
        from addons.whatsapp import license_client
        saved = {"at": time.time()}
        try:
            # the same list the inbox shows, which says who is asking for a person
            chats = license_client.platform("inbox/threads", window="live", limit=100).get("conversations") or []
            saved["chats"] = [{k: c.get(k) for k in ("id", "status", "contact_name", "contact_phone", "last_text",
                                                     "last_active_at", "last_direction")} for c in chats if isinstance(c, dict)]
        except Exception as e:                              # noqa: BLE001 — offline, or not set up
            saved["error"] = str(e)[:200]
            saved["chats"] = _read().get("chats", [])      # what was last seen is still worth showing
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        with open(_path(), "w", encoding="utf-8") as f:
            json.dump(saved, f)

    # ── the page ─────────────────────────────────────────────────────────
    def page(self, cfg: dict, key: str, today: date) -> Page:
        title, does = i18n.t("WhatsApp"), i18n.t("Which chats are waiting for a person. I answer nothing myself here.")
        seen = _read()
        if not seen:
            return Page(title, does, problem=i18n.t("I have not looked at WhatsApp yet. I will in a moment."))
        chats = seen.get("chats", [])
        asking = [c for c in chats if c.get("status") == "requesting"]
        needs = tuple(Line(i18n.t("{who} needs a person").replace("{who}", _name(c)),
                           (c.get("last_text") or "")[:80], "chat:" + str(c.get("id"))) for c in asking[:SHOWN])
        when = datetime.fromtimestamp(float(seen.get("at", 0))).strftime("%H:%M")
        figures = (Figure(i18n.t("Need a person"), str(len(asking))), Figure(i18n.t("Chats"), str(len(chats))),
                   Figure(i18n.t("Last looked"), when))
        rows = tuple(Line(_name(c), (c.get("last_text") or "")[:60], "chat:" + str(c.get("id")))
                     for c in chats[:SHOWN] if c.get("status") != "requesting")
        problem = ""
        if seen.get("error"):
            problem = i18n.t("I could not reach WhatsApp: {why}").replace("{why}", seen["error"])
            if chats:
                problem += " " + i18n.t("This is what I saw at {when}.").replace("{when}", when)
        elif not chats:
            problem = i18n.t("No chats yet.")
        return Page(title, does, needs, figures, i18n.t("Other chats"), rows, problem=problem)

    def records(self, cfg: dict, today: date) -> list:
        return [Record("chat:" + str(c.get("id")), i18n.t("Chat"), _name(c), (c.get("last_text") or "")[:80],
                       tuple((a, b) for a, b in ((i18n.t("Phone"), c.get("contact_phone") or ""),
                                                 (i18n.t("Needs a person"),
                                                  i18n.t("Yes") if c.get("status") == "requesting" else ""))
                             if b), who=_name(c))
                for c in _read().get("chats", []) if c.get("id")]


AGENT = WhatsAppAgent()
