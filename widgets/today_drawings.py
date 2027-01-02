"""What every add-on that reads drawings shares on Prism Today.

A drawing that came with an enquiry is measured on this computer, a sheet is
written beside it, and the owner is told. An add-on supplies only the
measuring (`measure`) and its words; this does the rest, the same way for all
of them.

Nothing here uses AI or costs credits. Nothing is sent without the owner
pressing Send, and no setting can change that: a measured drawing can be read
wrongly in ways only a person notices (the wrong unit, a layer drawn twice).
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from PySide6.QtCore import Signal

import core_bridge as CB
import i18n
import inquiry_config
from agentkit import drafts as D
from agentkit.contracts import Action, JobSpec, NotSent, Outcome, Proposal, Question, Risk
from agentkit.pages import Line, Page, PageSpec, Record
from workers import _Worker

OUT_DIR = "Prism drafts"
# More questions than this at once reads as a form to fill in.
MOST_ASKS = 3


@dataclass(frozen=True)
class Made:
    """What an add-on got out of the drawings."""

    state: str                              # drafts.READY, CHECK or FAILED
    summary: str
    sheet: str = ""
    total: str = ""
    problems: tuple[str, ...] = field(default=())
    asks: tuple[tuple[str, str, str], ...] = field(default=())
    # For a screen that shows the sheet itself: its lines, its (label, amount) totals and the unit the drawing is in.
    lines: tuple = field(default=())
    totals: tuple = field(default=())
    unit: str = ""


def folder_of(cfg: dict) -> str:
    return (inquiry_config.settings_of(cfg) or {}).get("folder", "")


def fresh_path(folder: str, name: str, ext: str) -> str:
    """A name nothing has yet: a sheet the owner may have edited is never written over."""
    os.makedirs(folder, exist_ok=True)
    path, n = os.path.join(folder, name + ext), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, f"{name} ({n}){ext}")
    return path


def money(value) -> str:
    """113044 as Rs. 1,13,044.00."""
    return "Rs. " + CB.get_quoting().indian_currency(Decimal(value))


def deliver(cfg: dict, recipients: list, subject: str, body: str, files: list) -> tuple[list, list]:
    """The one place a drawing's sheet leaves from: (sent, [(address, why not)])."""
    return CB.mailer.send_bulk(cfg, recipients, subject, body, files)


def send_job(key: str, label: str) -> dict:
    return {key: JobSpec(key, label, Risk.SEND, always_ask=True)}


def page_spec(key: str, name: str, short: str, words: tuple) -> tuple:
    return (PageSpec(key, name, short, words),)


class DrawingAgent:
    addon = ""                              # "boq"

    def settings(self, cfg: dict) -> dict:
        """The business's own settings (rate list, terms, signature), read from
        config. An add-on asks here rather than naming the module that keeps them."""
        return inquiry_config.settings_of(cfg) or {}

    reads: tuple[str, ...] = ()             # file endings it can measure
    jobs: dict = {}                         # empty: this one never sends
    pages: tuple = ()

    # ── what an add-on supplies ──────────────────────────────────────────
    def words(self) -> tuple[str, str, str]:
        """(page title, what it does, what the sheet is called)."""
        raise NotImplementedError

    def measure(self, cfg: dict, paths: list, name: str, out_dir: str, who: str) -> Made:
        raise NotImplementedError

    def answer_for(self, key: str, value: str) -> str:
        """The owner's answer, tidied. Raises ValueError, in words, if it cannot be used."""
        raise ValueError(i18n.t("I cannot use that."))

    def told_line(self, key: str, value: str) -> str:
        return ""

    def asks(self) -> dict:
        return {}

    # ── making drafts ────────────────────────────────────────────────────
    def wants(self, path: str) -> bool:
        return os.path.splitext(path)[1].lower() in self.reads

    def to_make(self, cfg: dict, arrived: list) -> list:
        """(key, files) for every enquiry whose drawings have no draft yet."""
        if not folder_of(cfg):
            return []
        mine: dict[str, list] = {}
        for item in arrived:
            if self.wants(item.path):
                mine.setdefault(item.record, []).append(item)
        if not mine:
            return []
        have = {d.key: d for d in D.Drafts(folder_of(cfg)).all(self.addon)}
        found = []
        for record, files in mine.items():
            key = D.key_for(self.addon, record, [f.path for f in files])
            if key not in have or have[key].state == D.STALE:
                found.append((key, files))
        return found

    def make(self, cfg: dict, key: str, files: list) -> D.Draft:
        """Measure, write the sheet, remember it. Slow: off the screen's thread."""
        first = files[0]
        number = first.record.split(":", 1)[-1].replace("/", "-")
        names = tuple(os.path.basename(f.path) for f in files)
        try:
            made = self.measure(cfg, [f.path for f in files], f"{self.words()[2]} {number}",
                                os.path.join(os.path.dirname(first.path), OUT_DIR), first.who)
        except Exception as e:                              # noqa: BLE001 — a drawing can be anything
            logging.getLogger("prism.today").warning("Could not measure %s", names, exc_info=True)
            made = Made(D.FAILED, i18n.t("I could not read the drawing."), problems=(str(e)[:300],))
        draft = D.Draft(key, self.addon, first.record, first.who, first.email, names, made.state,
                        datetime.now().strftime("%Y-%m-%d %H:%M"), made.summary, made.sheet, made.total,
                        made.problems, made.asks)
        D.Drafts(folder_of(cfg)).save(draft)
        return draft

    # ── the page ─────────────────────────────────────────────────────────
    def _open_drafts(self, cfg: dict) -> list:
        """Drafts whose enquiry is still waiting for a quotation."""
        folder = folder_of(cfg)
        if not folder:
            return []
        drafts = [d for d in D.Drafts(folder).all(self.addon) if d.state != D.DONE]
        if not drafts:
            return []
        register = CB.get_register()
        try:
            rows = register.load(CB.get_mailflow().Paths(folder).register_csv)
        except Exception:                                   # noqa: BLE001
            return []
        waiting = []
        for draft in drafts:
            row = register.find(rows, draft.record.split(":", 1)[-1])
            if (row and (row.get("Status") or register.NEW).strip() == register.NEW
                    and not (row.get("Quotation no") or "").strip()):
                waiting.append(draft)
        return waiting

    def page(self, cfg: dict, key: str, today: date) -> Page:
        title, does, _sheet = self.words()
        if not folder_of(cfg):
            return Page(title, does, problem=i18n.t(
                "Drawings come in with your mail. Set up Email inquiry automation first."))
        drafts = self._open_drafts(cfg)
        needs = tuple(Line(i18n.t("Check {who}'s drawing").replace("{who}", d.who),
                           d.problems[0] if d.problems else d.summary, "draft:" + d.key)
                      for d in drafts if d.state in (D.CHECK, D.FAILED))
        rows = tuple(Line(d.who + " · " + ", ".join(d.files), d.summary, "draft:" + d.key) for d in drafts[:12])
        return Page(title, does, needs, table_title=i18n.t("From drawings"), rows=rows,
                    problem="" if drafts else i18n.t(
                        "No drawings waiting. They appear here when a customer's mail has one attached."))

    def records(self, cfg: dict, today: date) -> list:
        found = []
        for d in self._open_drafts(cfg):
            facts = [(i18n.t("Customer"), d.who), (i18n.t("Drawings"), ", ".join(d.files)),
                     (i18n.t("Result"), d.summary), (i18n.t("Made"), d.made)]
            facts += [(i18n.t("Please check"), problem) for problem in d.problems]
            found.append(Record("draft:" + d.key, i18n.t("Drawing"), d.who + " · " + d.files[0], d.summary,
                                tuple(facts), (d.record,), who=d.who,
                                file=d.sheet if d.sheet and os.path.exists(d.sheet) else "", dismiss=True))
        return found

    def dismiss(self, cfg: dict, record_id: str) -> None:
        key = record_id.split(":", 1)[1]
        if key.split(":", 1)[0] == self.addon:
            D.Drafts(folder_of(cfg)).drop(key)

    # ── what it asks once ────────────────────────────────────────────────
    def questions(self, cfg: dict) -> list:
        found, asked = [], set()
        for draft in self._open_drafts(cfg):
            if draft.state == D.STALE:                      # being made again
                continue
            for key, text, hint in draft.asks:
                if key not in asked and len(found) < MOST_ASKS:
                    asked.add(key)
                    found.append(Question(key, text, self.pages[0].key, ("draft:" + draft.key, draft.record), hint))
        return found

    def answer(self, cfg: dict, question, value: str) -> None:
        store = D.Drafts(folder_of(cfg))
        store.tell(question.key, self.answer_for(question.key, value))
        store.remake(question.key)

    def known(self, cfg: dict) -> list:
        if not folder_of(cfg):
            return []
        lines = ((key, self.told_line(key, value)) for key, value in D.Drafts(folder_of(cfg)).told().items())
        return [(key, line) for key, line in lines if line]

    def forget(self, cfg: dict, key: str) -> None:
        if key.startswith(self.addon + ":"):
            D.Drafts(folder_of(cfg)).untell(key)

    # ── sending, only ever after a yes ───────────────────────────────────
    def proposals(self, cfg: dict, today: date) -> list:
        if not self.jobs:
            return []
        job = next(iter(self.jobs))
        found = []
        for d in self._open_drafts(cfg):
            if d.state != D.READY or not d.email or not os.path.exists(d.sheet):
                continue
            subject, body = self._mail(cfg, d)
            total = Decimal(d.total)
            found.append(Proposal(
                Action(job, "send:" + d.key,
                       i18n.t("Send {who} the {sheet}, {money}").replace("{who}", d.who)
                       .replace("{sheet}", self.words()[2])
                       .replace("{money}", money(total)),
                       amount=total, recipients=(d.email,),
                       payload={"draft": d.key, "sheet": d.sheet, "subject": subject, "body": body, "to": d.email}),
                self.pages[0].key, d.record, d.email, subject, body,
                i18n.t("The sheet goes with it, as it is now.")))
        return found

    def _mail(self, cfg: dict, draft) -> tuple[str, str]:
        settings = inquiry_config.settings_of(cfg) or {}
        sheet = self.words()[2]
        subject = i18n.t("{sheet} for your drawing").replace("{sheet}", sheet)
        body = (i18n.t("Dear Sir,\n\nPlease find attached our {sheet} for the drawing you sent.\n\n"
                       "Regards,\n{signature}")
                .replace("{sheet}", sheet)
                .replace("{signature}", settings.get("signature") or settings.get("company", "")))
        return subject, body

    def missing(self, cfg: dict) -> tuple:
        import email_config                     # not at the top: a build without Email must still start
        found = () if email_config.can_send(cfg) else (i18n.t("an e-mail account to send from"),)
        settings = inquiry_config.settings_of(cfg) or {}
        if not (settings.get("signature") or settings.get("company")):
            found += (i18n.t("your company name"),)
        return found

    # nothing here ever goes by itself (agentkit/autopilot.py)
    def taken(self, cfg: dict) -> dict:
        return {}

    def needs_mail(self, cfg: dict, now) -> bool:
        return False

    def hold(self, cfg: dict, proposal, now) -> str:
        return ""

    def new_recipients(self, cfg: dict, action) -> tuple:
        return ()

    def run(self, cfg: dict, action) -> Outcome:
        waiting = {d.key: d for d in self._open_drafts(cfg)}
        draft = waiting.get(action.payload["draft"])
        if draft is None or draft.state != D.READY or not os.path.exists(action.payload["sheet"]):
            raise NotSent(i18n.t("This drawing has changed since you saw it.") + " " + i18n.t("Nothing was sent."))
        import email_config
        if not email_config.can_send(cfg):
            raise NotSent(i18n.t("There is no e-mail account to send from."))
        sender = email_config.cfg_for_sender(cfg, email_config.default_sender(cfg))
        to, subject = action.payload["to"], action.payload["subject"]
        # An error from here on may or may not have left, so it is not NotSent.
        sent, failed = deliver(sender, [{"email": to, "name": ""}], subject, action.payload["body"],
                               [action.payload["sheet"]])
        if failed:
            why = str(failed[0][1])
            if "timed out" in why.lower() or "disconnect" in why.lower():
                raise RuntimeError(why)
            raise NotSent(why)
        if not sent:
            raise NotSent(i18n.t("Nothing was sent."))
        # It has gone. Writing it down must not turn that into "failed", and one
        # file open in Excel must not stop the others being written.
        number = draft.record.split(":", 1)[-1]
        quote_no = f"{self.addon.upper()}-{number}"
        for step in (lambda: self._mark_quoted(cfg, number, quote_no, draft.total),
                     lambda: CB.get_worklist().log_sent(folder_of(cfg), "quotation", to=to, subject=subject,
                                                        inquiry_no=number, quotation_no=quote_no),
                     lambda: D.Drafts(folder_of(cfg)).drop(draft.key)):
            try:
                step()
            except Exception as e:                          # noqa: BLE001
                logging.getLogger("prism.today").warning("Sent, but could not write it down: %s", e)
        return Outcome.DONE

    def _mark_quoted(self, cfg: dict, number: str, quote_no: str, total: str) -> None:
        """The sheet is the quotation: the enquiry stops asking for one, and is
        followed up like any other."""
        register = CB.get_register()
        path = CB.get_mailflow().Paths(folder_of(cfg)).register_csv
        rows = register.load(path)
        seen = register.row_keys(rows)
        row = register.find(rows, number)
        if row is not None:
            register.mark_quoted(row, quote_no, Decimal(total))
            register.save_merged(rows, path, seen)


class RefreshWorker(_Worker):
    """An add-on that lives on a server asks it, off the screen's thread."""

    done = Signal(str)

    def __init__(self, agent, cfg: dict):
        super().__init__()
        self.agent, self.cfg = agent, cfg

    def run(self):
        try:
            self.agent.refresh(self.cfg)
        except Exception:                                   # noqa: BLE001 — the agent says what it could
            logging.getLogger("prism.today").warning("Could not refresh", exc_info=True)
        self.done.emit("")


class DrawingWorker(_Worker):
    """One enquiry's drawings, measured off the screen's thread."""

    done = Signal(str)                      # the draft's key
    failed = Signal(str)

    def __init__(self, agent: DrawingAgent, cfg: dict, key: str, files: list):
        super().__init__()
        self.agent, self.cfg, self.key, self.files = agent, cfg, key, files

    def run(self):
        try:
            self.agent.make(self.cfg, self.key, self.files)
        except Exception as e:                              # noqa: BLE001 — a full disk, a locked file
            self.failed.emit(str(e))
            return
        self.done.emit(self.key)
