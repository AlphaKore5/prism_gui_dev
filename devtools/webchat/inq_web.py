"""Email Inquiries on the web: the desktop's own inquiry screen (addons/inquiry/dialog.py), drawn as a web page by mirror.py.

    GET  /inquiries                 the page (mirror.html)
    POST /inquiries/open   {tab, record}      a view (pipeline, client, mail, payments) or a list; `record`: one enquiry, or setup:0-4
    POST /inquiries/see|act|upload            as leads_web.py

What differs from the desktop, and why:
  · one reader of the mailbox: "Check my mail now" uses the chat's own check (chat.check), so a mail is never read twice;
  · nothing goes out by itself from here: reminders and quotations are work.py's, after the owner's yes;
  · "Win this back" is written by Prism's AI: there is no browser of the owner's on a server.

shortcut: IndiaMART is asked only when mail is checked from this page; ask it from server.watch_mail too if owners want it with the page closed.
"""
from __future__ import annotations

import copy
import logging
import os
import re
import threading

import licensing

FEATURE = "inbox"
VIEWS = ("pipeline", "client", "mail", "payments")
LISTS = {"to_quote": 0, "waiting": 1, "replies": 2, "orders": 3}        # inquiry_config.TABS
# said on the desktop, not true on the web
WORDS = {
    "Everything Prism produces lands in one folder you choose — the inquiry register, and a folder per inquiry holding the mail and "
    "the drawings. They are ordinary files: the register opens in Excel, and it stays yours whatever happens to Prism.":
        "Your enquiries, mails and drawings are kept with your Prism account. Save the list as Excel at any time from the ⋯ menu.",
    "Prism only READS these mailboxes. It never marks anything as read, never moves anything and never deletes anything — everyone keeps "
    "using Outlook or their phone exactly as before.\n\nPasswords are saved on this computer only. Prism has no server to send them to.":
        "Prism only READS these mailboxes. It never marks anything as read, never moves anything and never deletes anything — everyone keeps "
        "using Outlook or their phone exactly as before.\n\nYour password is locked before it is saved with your Prism account.",
    "Keep everything on this computer — never send any mail to an AI": "Never send any mail to an AI",
    "Telling Prism who your customers and suppliers are makes the sorting right from day one instead of week three — and it keeps their mail "
    "on this computer, because a sender Prism already recognises never has to be looked at by an AI.\n\nOne line each. A whole company works: "
    "type shaktiauto.in and everybody there is covered.":
        "Telling Prism who your customers and suppliers are makes the sorting right from day one instead of week three — and a sender Prism "
        "already recognises never has to be looked at by an AI.\n\nOne line each. A whole company works: type shaktiauto.in and everybody there is covered.",
    "Keep everything on this computer is switched on, so the order is not sent out to be read. Type the fields from the printed order and "
    "everything else carries on as normal.": "Never send any mail to an AI is switched on, so the order is not sent out to be read. Type the "
        "fields from the printed order and everything else carries on as normal.",
    "On this computer I am": "Here I am",
    "Writing it in your browser — this takes a minute or two. Chrome will open by itself; leave it alone until it finishes.":
        "Writing it… this can take a minute.",
}
_mirror = [None]


def merge(base, mine, disk):
    """What the owner changed (base -> mine), put on what is saved now: a check of the mail and a settings window can each hold an older copy."""
    if isinstance(mine, dict) and isinstance(disk, dict):
        base = base if isinstance(base, dict) else {}
        out = {k: merge(base.get(k), v, disk[k]) if k in disk else v for k, v in mine.items()}
        return {**out, **{k: v for k, v in disk.items() if k not in mine and k not in base}}
    if all(isinstance(x, list) and all(isinstance(a, dict) and a.get("address") for a in x) for x in (mine, disk)) and (mine or disk):
        was, now = ({a["address"]: a for a in x} for x in (base if isinstance(base, list) else [], disk))       # mailboxes, by address
        kept = [merge(was.get(a["address"]), a, now[a["address"]]) if a["address"] in now else a for a in mine
                if a["address"] in now or a != was.get(a["address"])]
        have = {a["address"] for a in mine}
        return kept + [a for address, a in now.items() if address not in have and address not in was]
    return disk if mine == base else mine


def start(app, chat, downloads: str, lock, news: list):
    """Called once, on the Qt thread, before the server takes requests. The screen itself is built on first use."""
    from PySide6.QtCore import QThread
    import screen
    from mirror import FRONT, Mirror
    import core_bridge as CB
    if not app.styleSheet():
        screen.style(app, CB.config.load())
    register = CB.get_register()
    load, home = register.load, os.path.realpath(os.path.expanduser("~")) + os.sep

    def own_folders(path):
        """A list brought in from Excel may name any folder of this server, another customer's too: only folders of this customer count."""
        rows = load(path)
        for r in rows:
            if r.get("Folder") and not os.path.realpath(r["Folder"]).startswith(home):
                r["Folder"] = ""
        return rows
    register.load = own_folders
    save = CB.config.save

    def save_changes(cfg):
        root = mirror.root
        if FRONT[0] is mirror and root is not None and QThread.currentThread() is app.thread():
            save(merge(root.base, cfg, CB.config.load()))
            root.base = copy.deepcopy(cfg)
        else:
            save(cfg)
    CB.config.save = save_changes

    def build():
        root = _screen_class()(chat.cfg())
        root.chat, root.lock, root.news, root.mirror = chat, lock, news, mirror
        root.navigate.connect(lambda _where: root.show_view("pipeline"))
        root.attach_to_prism.connect(mirror._offer)
        root.show_view("pipeline")
        return root
    mirror = _mirror[0] = Mirror(app, "inquiries", build, chat.uploads, downloads, chat.share, WORDS)
    return mirror


def _screen_class():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog
    import core_bridge as CB
    import workers
    from addons.inquiry import dialog as D
    drafting = CB.get_drafting()
    drafting.available = lambda _cfg: (True, "")

    class Writer(workers._Worker):
        """DraftWorker's place on a server: the same question, asked of Prism's AI. The bargaining file's words are already in it."""
        progress, done, failed = D.Signal(str), D.Signal(object), D.Signal(str)

        def __init__(self, cfg, prompt, *, purpose="draft", attachments=None):
            super().__init__()
            self.prompt = prompt

        def stop(self):
            pass

        def run(self):
            try:
                self.done.emit(drafting.Draft(text=CB.ai_client.chat("writer", self.prompt, addon="email", feature="web_chat", timeout=180), agent="Prism"))
            except Exception as e:                      # noqa: BLE001 — the screen says it
                self.failed.emit(str(e))
    D.DraftWorker = Writer

    class Screen(D.InquiryDialog):
        chat = lock = news = mirror = None

        def __init__(self, cfg):
            self.base, self.stamp = copy.deepcopy(cfg), None
            super().__init__(cfg)
            self.auto_box.hide()                        # the server always checks by itself; how often is in Setup

        def _is_the_open_screen(self):
            return self.isVisible()

        def _apply_auto_interval(self):
            self._auto.stop()
            self._watcher.stop()

        def _chase_automatically(self):
            pass

        # ── the owner's settings ─────────────────────────────────────
        def open_setup(self, tab: int = 0):
            dialog = D.InquirySetupDialog(self.cfg, self)
            dialog.work_folder.parentWidget().hide()    # where it is kept is ours to choose
            for box in (dialog.auto_quote, dialog.watch_box):
                box.setChecked(False)
                box.hide()
            dialog.auto_minutes.setRange(5, 120)
            dialog.auto_minutes.setValue(int((self.cfg.get("webchat") or {}).get("every") or 20))
            dialog.tabs.setCurrentIndex(int(tab))
            if dialog.exec() == QDialog.Accepted:
                self.cfg = dialog.cfg
                self.cfg["webchat"] = {**(self.cfg.get("webchat") or {}), "every": dialog.auto_minutes.value()}
                CB.config.save(self.cfg)
                self._refresh_register()
                self.status.setText("Saved. Press Check my mail now.")

        # ── one reader of the mailbox ────────────────────────────────
        def check_now(self, quiet: bool = False):
            if quiet:
                return
            if not D.is_ready(self.cfg):
                return self._first_look()
            self.check_btn.setEnabled(False)
            self.progress.setRange(0, 0)
            self.progress.setVisible(True)
            self.status.setText("Reading your mail…")

            def read():
                try:
                    with self.lock:
                        if self.chat.pending or self.chat.asking and not self.chat.asking.startswith("profile:"):
                            words = "Prism Today is waiting for your answer. Give it there first, then check the mail."
                        else:
                            found = self.chat.check(quiet=True) or {"text": "No new enquiry."}
                            words = found["text"]
                            if not words.startswith("No new"):
                                self.news.append(found)
                except Exception:                       # noqa: BLE001
                    logging.getLogger("prism.webchat").exception("the mail check from the page failed")
                    words = "I could not read the mail. Please try again."
                self.mirror.post(lambda: self._checked(words))
            threading.Thread(target=read, daemon=True).start()

        def _checked(self, words: str):
            self.check_btn.setEnabled(True)
            self.progress.setVisible(False)
            self.look_again()
            self.status.setText(words)
            self._pull_indiamart_after_check()

        # ── what the chat or the mail check changed ──────────────────
        def _files(self) -> tuple:
            kinds = CB.get_worklist()
            found = [CB.config.CONFIG_PATH, self._paths().register_csv, *(kinds.path_for(self._root(), k) for k in kinds.KINDS)]
            return tuple(os.stat(p).st_mtime_ns if os.path.exists(p) else 0 for p in found)

        def busy(self) -> bool:
            running = (getattr(self, n, None) for n in ("_worker", "_send_worker", "_draft_worker", "_po_worker", "_im_worker"))
            return bool(self.mirror._dialogs()) or any(w is not None and w.isRunning() for w in running)

        def look_again(self):
            """Read the files again when somebody else wrote them; never under an open window or a mail on its way."""
            if self.stamp == self._files() or self.busy():
                return
            self.cfg = self.chat.cfg()
            self.base = copy.deepcopy(self.cfg)
            with self._one_board():
                self._refresh_register()
                self._render_arrived()
                self._render_replies()
                self._render_orders()
            self.stamp = self._files()

        def go(self, tab: str, record: str):
            if self.mirror._dialogs():
                return                                  # a question is waiting: answer that first
            self.look_again()
            if re.fullmatch(r"setup:[0-4]", record):
                return QTimer.singleShot(0, lambda: self.open_setup(int(record[-1])))
            if tab in LISTS and not record:
                self.show_view("classic")
                self.tabs.setCurrentIndex(LISTS[tab])
            elif tab in VIEWS or record:
                self.show_view(tab if tab in VIEWS and not record else "pipeline")
            if record:
                self._open_card(record)
    return Screen


def call(route: str, data: dict) -> dict:
    if not licensing.has(FEATURE):
        return {"ok": False, "error": "Email Inquiries is not in your plan."}
    mirror = _mirror[0]
    if route not in ("open", "size", "act", "see"):
        return {"ok": False, "error": "Unknown request."}
    if mirror.root is None or route == "open":
        mirror.run(mirror.show, 60)
    root = mirror.root
    if route in ("open", "size"):
        mirror.act_size(data.get("w"))
    if route == "open":
        mirror.post(lambda: root.go(str(data.get("tab") or ""), str(data.get("record") or "")[:80]))
    elif route == "act":
        mirror.post(lambda: mirror.act(data))
    elif route == "see":
        mirror.post(root.look_again)
    view = mirror.run(lambda: next((k for k, i in LISTS.items() if i == root.tabs.currentIndex()), "pipeline") if root._view == "classic" else root._view)
    return {"ok": True, "tab": view, **mirror.answer(str(data.get("seen") or ""), data.get("css") or [])}


def upload(*a) -> dict:
    return _mirror[0].take(*a) if licensing.has(FEATURE) else {"ok": False, "error": "Email Inquiries is not in your plan."}


def picture(name: str) -> bytes:
    return _mirror[0].images.get(name, b"")
