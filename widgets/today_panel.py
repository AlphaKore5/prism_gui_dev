"""Prism Today: one bar, and a page for only the thing asked about.

It is not a dashboard. The first screen holds a greeting, the bar, the names of
the tools, and one line saying what needs the owner. Everything else appears
only when it is asked for, one thing at a time, and the bar stays at the bottom
of every page so the next thing can be asked from there
(docs/mockups/prism_today.html is the design this follows).

Stages 4 and 5 of docs/PRISM_TODAY_BUILD_PLAN.md: what is ready to go is shown
with the whole message, and goes when the owner presses Send, or by itself for
the jobs the owner has set to "Just do it" — after ten minutes in which it can
be stopped. Everything starts on "Ask me first", and nothing goes twice
(agentkit/desk.py, agentkit/autopilot.py).

It knows no add-on by name. Each one that has something to show says so in its
manifest (`agent=`), and hands over plain data (agentkit/pages.py) that this
file draws. An add-on with nothing to show yet gets a button that opens its own
screen, so nothing Prism can do is out of reach.

It has its own row on the rail; Home is untouched. Switched on by
agentkit.switch; with the switch off this module is never built.
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta

from PySide6.QtCore import QLockFile, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

import identity
import i18n
import licensing
import paths
import theme
from addons import manifest, registry
from agentkit import autopilot, router
from agentkit import pages as P
from agentkit.contracts import Mode
from agentkit.desk import Desk, Item, Queued, Result
from agentkit.files import Files
from agentkit.rules import Verdict
from agentkit.store import JsonStore, StoreDamaged
from widgets import controls as C
from widgets import icons, today_ai, today_tasks
from widgets.today_drawings import DrawingWorker, RefreshWorker
from widgets.today_files import ReadFilesWorker, read_pdf
from workers import _Worker

WIDTH = 700          # one narrow column: there is only ever one thing to read
SHOWN = 6            # rows of a list before "the rest are in the full screen"
LISTED = 60          # rows of one kind on "All records"; the bar finds the rest
TICK_MS = 60_000     # how often Prism looks for something it may do by itself
MAIL_ASK_EVERY = timedelta(minutes=10)     # a mail server that is not answering is not hammered
FILES_MS = 30 * 60_000                     # how often the ticked folders are read again
DRAWINGS_MS = 2 * 60_000                   # how often new mail is looked at for drawings

# The app's stylesheet gives every button its own height and padding, so each
# kind of button here says its own.
_STYLE = """
#todayPanel QFrame#todayCard { background: #FFFFFF; border: 1px solid #E6E5E1; border-radius: 14px; }
#todayPanel QFrame#todayRule { background: #EFEEEA; border: none; }
#todayPanel QPushButton#todayRow {
    background: transparent; border: none; border-radius: 9px; padding: 0; text-align: left;
    min-height: 46px; max-height: 46px; }
#todayPanel QPushButton#todayRow:hover { background: #F6F5F2; }
#todayPanel QPushButton#todayRow:disabled { background: transparent; }
#todayPanel QPushButton#todayChip {
    background: transparent; border: 1px solid #D8D7D2; border-radius: 16px; padding: 0 15px;
    min-height: 30px; max-height: 30px; font-weight: 400; color: #111110; }
#todayPanel QPushButton#todayChip:hover { background: #FFFFFF; border-color: #111110; }
#todayPanel QPushButton#todayNeed {
    background: #FFFFFF; border: 1px solid #E6E5E1; border-radius: 20px; padding: 0;
    min-height: 40px; max-height: 40px; }
#todayPanel QPushButton#todayNeed:hover { border-color: #111110; }
#todayPanel QPushButton#todayLink {
    background: transparent; border: none; padding: 2px 0; color: #6B6A65; text-align: left;
    min-height: 20px; }
#todayPanel QPushButton#todayLink:hover { color: #111110; }
#todayPanel QPushButton#todayUnder {
    background: transparent; border: none; padding: 2px 9px; color: #6B6A65; font-weight: 400;
    text-decoration: underline; min-height: 20px; }
#todayPanel QPushButton#todayUnder:hover { color: #111110; }
#todayPanel QFrame#todayBarBox { background: #FFFFFF; border: 1px solid #D8D7D2; border-radius: 29px; }
#todayPanel QLineEdit#todayBar { background: transparent; border: none; padding: 8px 0; font-size: 16px; }
#todayPanel QPushButton#todayGo {
    background: #111110; border: none; border-radius: 21px; padding: 0;
    min-width: 42px; max-width: 42px; min-height: 42px; max-height: 42px; }
#todayPanel QPushButton#todayGo:hover { background: #2A2A28; }
#todayPanel QPushButton#todaySend {
    background: #111110; color: #FFFFFF; border: none; border-radius: 17px; padding: 0 24px; font-weight: 600;
    min-height: 34px; max-height: 34px; }
#todayPanel QPushButton#todaySend:hover { background: #2A2A28; }
#todayPanel QFrame#todayPreview { background: #F6F5F2; border: none; border-radius: 10px; }
#todayPanel QLineEdit#todayAnswer {
    background: #F6F5F2; border: 1px solid #D8D7D2; border-radius: 10px; padding: 6px 10px; color: #111110; }
#todayPanel QLineEdit#todayAnswer:focus { border-color: #111110; }
#todayPanel QPushButton#todayChoice {
    background: transparent; border: 1px solid #D8D7D2; border-radius: 16px; padding: 0 16px;
    min-height: 30px; max-height: 30px; font-weight: 400; color: #111110; }
#todayPanel QPushButton#todayChoice:hover { border-color: #111110; }
#todayPanel QPushButton#todayChoice:checked {
    background: #111110; border-color: #111110; color: #FFFFFF; font-weight: 600; }
"""


def _text(text: str, size: int = 14, *, muted: bool = False, weight: int = 400, centre: bool = False,
          wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)       # a customer's own words are never markup
    label.setWordWrap(wrap)
    label.setStyleSheet(f"background: transparent; border: none; color: {theme.MUTE if muted else theme.INK};"
                        f" font-size: {size}px; font-weight: {weight};")
    if centre:
        label.setAlignment(Qt.AlignHCenter)
    return label


def _dot() -> QFrame:
    dot = QFrame()
    dot.setFixedSize(8, 8)
    dot.setStyleSheet(f"background: {theme.BRAND_RED}; border: none; border-radius: 4px;")
    return dot


def _clock(when: datetime) -> str:
    return when.strftime("%I:%M %p").lstrip("0").lower()


# Parts of Prism that are not add-ons, and Reel, which has no screen of its own: where the bar can take you.
# (what is shown, the add-on whose licence it needs, if any)
_PLACES = {"reel": ("Make a video", "reel"), "runs": ("Open History", ""), "artifacts": ("Open Artifacts", ""),
           "guide": ("Open the guide", ""), "config": ("Open Settings", "")}


def _indian(amount) -> str:
    """100000 as 1,00,000."""
    digits = str(int(amount))
    head, parts = digits[:-3], [digits[-3:]]
    while head:
        head, parts = head[:-2], [head[-2:]] + parts
    return ",".join(parts)


def _pass_clicks(button: QWidget) -> None:
    """A click on a word inside a button belongs to the button."""
    for child in button.findChildren(QWidget):
        child.setAttribute(Qt.WA_TransparentForMouseEvents)


def _link(text: str, on_click, kind: str = "todayLink") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(kind)
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(lambda *_: on_click())
    return button


def _chip(text: str, on_click) -> QPushButton:
    button = QPushButton(text.replace("&", "&&"))     # a lone & is a keyboard shortcut to Qt
    button.setObjectName("todayChip")
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(lambda *_: on_click())
    return button


def _centred(widgets: list, room: int = WIDTH) -> QVBoxLayout:
    """Buttons in as many centred lines as they need."""
    lines = QVBoxLayout()
    lines.setSpacing(8)
    line: list = []
    used = 0
    for widget in widgets + [None]:
        wide = 0 if widget is None else widget.sizeHint().width() + 8
        if line and (widget is None or used + wide > room):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addStretch(1)
            for item in line:
                row.addWidget(item)
            row.addStretch(1)
            lines.addLayout(row)
            line, used = [], 0
        if widget is not None:
            line.append(widget)
            used += wide
    return lines


class Elided(QLabel):
    """One line that ends in an ellipsis instead of widening the screen."""

    def __init__(self, text: str, *, muted: bool = False, parent=None):
        super().__init__(parent)
        self.full = text.replace("\n", " ")
        self.setTextFormat(Qt.PlainText)
        self.setToolTip(self.full)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setStyleSheet(f"background: transparent; border: none; color: {theme.MUTE if muted else theme.INK};"
                           " font-size: 14px;")
        self.setText(self.full)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.full, Qt.ElideRight, max(self.width(), 20)))


class Row(QPushButton):
    """One line of a list: what on the left, the figure or state on the right."""

    def __init__(self, left: str, right: str = "", on_click=None, parent=None):
        super().__init__(parent)
        self.setObjectName("todayRow")
        self.left, self.right = left, right
        self.setAccessibleName(f"{left} {right}".strip())
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(16)
        layout.addWidget(Elided(left), 1)
        if right:
            shown = _text("", muted=True, wrap=False)
            shown.setText(shown.fontMetrics().elidedText(right.replace("\n", " "), Qt.ElideRight, WIDTH // 2))
            shown.setToolTip(right)
            layout.addWidget(shown)
        if on_click is None:
            self.setEnabled(False)
        else:
            self.setCursor(Qt.PointingHandCursor)
            self.clicked.connect(lambda *_: on_click())
        _pass_clicks(self)


def _card(rows: list) -> QFrame:
    """Rows on one white card, with a hairline between them."""
    card = QFrame()
    card.setObjectName("todayCard")
    inside = QVBoxLayout(card)
    inside.setContentsMargins(6, 6, 6, 6)
    inside.setSpacing(2)
    for i, row in enumerate(rows):
        if i:
            rule = QFrame()
            rule.setObjectName("todayRule")
            rule.setFixedHeight(1)
            inside.addWidget(rule)
        inside.addWidget(row)
    return card


class SendWorker(_Worker):
    """One send, off the screen's thread: a mail server can take a minute."""

    done = Signal(str, object)        # the proposal's key, a desk.Result

    def __init__(self, key: str, job):
        super().__init__()
        self.key, self.job = key, job

    def run(self):
        try:
            result = self.job()
        except Exception as e:                              # noqa: BLE001 — said on screen, never lost
            result = Result(False, "", str(e))
        self.done.emit(self.key, result)


class TodayPanel(QWidget):
    open_addon = Signal(str)          # an add-on's own screen, by key
    open_settings = Signal()
    check_mail = Signal()             # something may go by itself, but the mail has not been read lately
    do_task = Signal(str)             # nothing here understands it: Prism's task screen

    def __init__(self, cfg: dict, parent=None, *, owns=None, desk: Desk | None = None):
        super().__init__(parent)
        self.cfg = cfg
        self._owns = owns or licensing.has
        self.desk = desk or Desk(paths.user_dir("today"))
        self.desk.recover()             # anything half-sent when Prism closed is now "not sure"
        self._busy: set[str] = set()    # proposals being sent right now
        self._said = ""                 # what happened to the last one, shown once
        self._workers: list = []
        self._start = lambda worker: worker.start()      # a test runs it in place
        self._records: dict[str, P.Record] = {}
        self._where: tuple = ("home",)
        self._back: list[tuple] = []
        self.bar: QLineEdit | None = None
        self.asking: dict[str, QFrame] = {}     # the questions on screen
        self._under: QWidget | None = None      # what steps aside while an answer is typed
        self.results: list[tuple[str, object]] = []   # (label, what Enter or a click does)
        self._most = 0                  # how many of them the bar shows
        self._needs_mail = False
        self._asked_for_mail: datetime | None = None
        self.current_cfg = None         # the app sets this: settings may be replaced while Prism runs
        self._lock: QLockFile | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.files = Files(self.desk.folder, read_pdf)
        self._reading: ReadFilesWorker | None = None
        self.files_timer = QTimer(self)
        self.files_timer.timeout.connect(self.read_files)
        self._measuring: DrawingWorker | None = None
        self._refreshing: RefreshWorker | None = None
        self._unmeasurable: set[str] = set()     # could not even be written down: not tried again this run
        self.drawings_timer = QTimer(self)
        self.drawings_timer.timeout.connect(self.look_for_drawings)
        self._pick_folder = lambda: QFileDialog.getExistingDirectory(self, i18n.t("A folder I may read"))
        self._open = lambda path: paths.open_file(path, self)      # Prism's own viewer
        self.ask_ai = today_ai.pick     # a test puts its own here
        self._thinking: today_ai.ThinkWorker | None = None
        self.setObjectName("todayPanel")
        self.setStyleSheet(_STYLE)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        self.dock = QWidget()           # the bar, at the bottom of every page but the first
        self._docked = QVBoxLayout(self.dock)
        self._docked.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.dock)
        self.refresh()

    # ── what the add-ons offer ───────────────────────────────────────────
    def _sources(self) -> list:
        """(manifest, agent) for every owned add-on that has pages."""
        found = []
        for addon in registry.REGISTRY:
            if addon.agent and addon.status == manifest.LIVE and self._owns(addon.feature):
                found.append((addon, registry.resolve(addon.agent)))
        return found

    def _specs(self) -> list:
        return [(addon, agent, spec) for addon, agent in self._sources() for spec in agent.pages]

    def _page(self, key: str):
        for addon, agent, spec in self._specs():
            if spec.key == key:
                return addon, agent.page(self.cfg, key, date.today())
        return None, None

    def ready(self, page: str = "") -> list:
        """(add-on, agent, item) for everything waiting for a yes."""
        found = []
        for addon, agent in self._sources():
            offer = getattr(agent, "proposals", None)
            if offer is None:
                continue
            proposals = [p for p in offer(self.cfg, date.today()) if not page or p.page == page]
            found += [(addon, agent, item) for item in self.desk.waiting(proposals)]
        return found

    def queued(self) -> list:
        """(what is going by itself, add-on, agent, proposal or None)."""
        queued = self.desk.queued()
        if not queued:
            return []
        offered = {}
        for addon, agent in self._sources():
            offer = getattr(agent, "proposals", None)
            for p in (offer(self.cfg, date.today()) if offer else ()):
                offered[p.action.idempotency_key] = (addon, agent, p)
        return [(q, *offered[q.key]) for q in queued if q.key in offered]

    # ── by itself ────────────────────────────────────────────────────────
    def start_clock(self):
        """Called once by the real app. Tests call tick() themselves."""
        self.timer.start(TICK_MS)
        self.files_timer.start(FILES_MS)
        self.drawings_timer.start(DRAWINGS_MS)
        QTimer.singleShot(8_000, self.read_files)
        QTimer.singleShot(5_000, self.look_for_drawings)

    # ── drawings that came in with the mail ──────────────────────────────
    def look_for_drawings(self):
        """Measure the next drawing that has no sheet yet, one at a time. This
        costs nothing and sends nothing, so it needs no yes."""
        if self.current_cfg is not None:
            self.cfg = self.current_cfg()
        self._look_outside()
        if self._measuring is not None:
            return
        sources = self._sources()
        try:
            arrived = [f for _addon, agent in sources if hasattr(agent, "arrived_files")
                       for f in agent.arrived_files(self.cfg)]
            for _addon, agent in sources:
                if not arrived or not hasattr(agent, "to_make"):
                    continue
                todo = [t for t in agent.to_make(self.cfg, arrived) if t[0] not in self._unmeasurable]
                if todo:
                    self._measure(agent, *todo[0])
                    return
        except Exception:                                       # noqa: BLE001 — a file open elsewhere
            logging.getLogger("prism.today").warning("Could not look for drawings", exc_info=True)

    def _look_outside(self):
        """An add-on that lives on a server (WhatsApp) is asked now and then, one at a time."""
        if self._refreshing is not None:
            return
        for _addon, agent in self._sources():
            if hasattr(agent, "refresh") and agent.refresh_due(self.cfg):
                worker = RefreshWorker(agent, self.cfg)
                worker.done.connect(self._refreshed)
                self._refreshing = worker
                self._start(worker)
                return

    def _refreshed(self, _nothing: str):
        self._refreshing = None
        self._redraw_quietly()

    def _measure(self, agent, key: str, files: list):
        worker = DrawingWorker(agent, self.cfg, key, files)
        worker.done.connect(self._measured)
        worker.failed.connect(self._not_measured)
        self._measuring = worker
        self._redraw_quietly()
        self._start(worker)

    def _measured(self, _key: str):
        self._measuring = None
        self._redraw_quietly()
        self.look_for_drawings()

    def _not_measured(self, why: str):
        logging.getLogger("prism.today").warning("Could not keep a drawing's result: %s", why)
        if self._measuring is not None:
            self._unmeasurable.add(self._measuring.key)
        self._measuring = None
        self.look_for_drawings()

    def keeps_working(self) -> bool:
        """Whether Prism has anything to do when nobody is looking."""
        return bool(self.desk.automatic_jobs()) and not self.desk.settings().paused

    def tick(self):
        """One look: line up what may go, and send the one that is due."""
        if self._busy or not self.keeps_working() or not self._only_prism_running():
            return
        if self.current_cfg is not None:
            self.cfg = self.current_cfg()
        try:
            sources = [(agent, self._owns(addon.feature)) for addon, agent in self._sources()
                       if hasattr(agent, "proposals")]
            seen = autopilot.look(self.desk, sources, self.cfg)
        except Exception:                                       # noqa: BLE001 — a file open in Excel
            logging.getLogger("prism.today").warning("Could not look; nothing sent", exc_info=True)
            return
        waited, self._needs_mail = self._needs_mail, seen.needs_mail
        now = self.desk.clock()
        if seen.needs_mail and (self._asked_for_mail is None or now - self._asked_for_mail >= MAIL_ASK_EVERY):
            self._asked_for_mail = now
            self.check_mail.emit()
        if seen.due is not None:
            self._release(seen.due)
        elif seen.changed or waited != seen.needs_mail:
            self._redraw_quietly()

    def _only_prism_running(self) -> bool:
        """Of two copies of Prism, one works by itself."""
        if self._lock is None:
            os.makedirs(self.desk.folder, exist_ok=True)
            self._lock = QLockFile(os.path.join(self.desk.folder, "clock.lock"))
            self._lock.setStaleLockTime(0)          # held as long as that copy lives
        return self._lock.isLocked() or self._lock.tryLock(0)

    def _release(self, due):
        action = due.proposal.action
        agent, cfg, desk = due.agent, self.cfg, self.desk
        self._busy.add(due.key)
        job = agent.jobs[action.job]
        facts = {"licensed": due.licensed, "missing": agent.missing(cfg),
                 "new_recipients": agent.new_recipients(cfg, action)}

        def work():
            return desk.release(due.key, job, lambda stored: agent.run(cfg, stored), **facts)

        self._work(due.key, work, action.summary)

    def _redraw_quietly(self):
        """Something changed underneath: show it, but never wipe what is being typed."""
        if any(card.box.text() != card.question.suggestion for card in self.asking.values()):
            return
        if self.bar is None or not self.bar.text():
            self.refresh()

    def _stop(self, key: str):
        self.desk.stop(key)
        self._said = i18n.t("Stopped. It is waiting for you instead.")
        self.refresh()

    def pause(self, paused: bool):
        self.desk.set_paused(paused)
        self.refresh()

    def choose(self, job_key: str, mode: Mode):
        self.desk.set_mode(job_key, mode)
        self.refresh()
        if mode is Mode.JUST_DO:
            self.tick()                 # line things up now, so they can be seen

    # ── what Prism asks once ─────────────────────────────────────────────
    def questions(self, page: str = "") -> list:
        """(agent, question) for everything waiting to be told."""
        found = []
        for _addon, agent in self._sources():
            ask = getattr(agent, "questions", None)
            if ask:
                found += [(agent, q) for q in ask(self.cfg) if not page or q.page == page]
        return found

    def _ask(self, agent, question) -> QFrame:
        card = QFrame()
        card.setObjectName("todayCard")
        card.question = question
        inside = QVBoxLayout(card)
        inside.setContentsMargins(18, 14, 18, 14)
        inside.setSpacing(6)
        inside.addWidget(_text(question.text, 15, weight=600))
        if question.hint:
            inside.addWidget(_text(question.hint, 13, muted=True))
        row = QHBoxLayout()
        row.setSpacing(10)
        box = QLineEdit(question.suggestion)
        box.setObjectName("todayAnswer")
        box.setAccessibleName(question.text)
        row.addWidget(box, 1)
        save = QPushButton(i18n.t("Save"))
        save.setObjectName("todaySend")
        save.setCursor(Qt.PointingHandCursor)
        row.addWidget(save)
        inside.addLayout(row)
        problem = _text("", 13)
        problem.hide()
        inside.addWidget(problem)
        card.box, card.save, card.problem = box, save, problem

        def keep():
            try:
                agent.answer(self.cfg, question, box.text())
            except (ValueError, OSError) as e:
                problem.setText(str(e))
                problem.show()
                return
            self._said = i18n.t("Got it. I won't ask that again.")
            box.setText(question.suggestion)        # answered: nothing typed is waiting
            self.refresh()
            self.look_for_drawings()                # an answer may finish a sheet

        save.clicked.connect(lambda *_: keep())
        box.returnPressed.connect(keep)
        self.asking[question.key] = card
        return card

    def show_know(self):
        self._said = ""
        self._go(("know",))

    def _draw_know(self):
        """What is still missing, and everything Prism has been told."""
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("What I know"), 30))
        col.addWidget(_text(i18n.t("I ask each thing once. You can change it any time."), 14, muted=True))
        if self._said:
            col.addSpacing(10)
            col.addWidget(_text(self._said, 14, weight=600))
        missing = self.questions("know")
        if missing:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("I still need"), 15, weight=600))
            for agent, question in missing:
                col.addWidget(self._ask(agent, question))
        self.forgets: dict[str, QPushButton] = {}
        for _addon, agent in self._sources():
            rows = getattr(agent, "known", lambda cfg: [])(self.cfg)
            if not rows:
                continue
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("What you have told me"), 15, weight=600))
            for key, name, value in rows:
                card = QFrame()
                card.setObjectName("todayCard")
                inside = QHBoxLayout(card)
                inside.setContentsMargins(18, 10, 18, 10)
                inside.addWidget(Elided(f"{name}: {value}" if value else name), 1)
                if key.startswith(("price:", "never:")):
                    self.forgets[key] = _link(i18n.t("Forget"), lambda a=agent, k=key: self._forget(a, k))
                    inside.addWidget(self.forgets[key])
                col.addWidget(card)
        col.addStretch(1)

    def _forget(self, agent, key: str):
        agent.forget(self.cfg, key)
        self._said = i18n.t("Forgotten. I will ask again when I need it.")
        self.refresh()

    def _was_wrong(self, done):
        self.desk.was_wrong(done)
        for _addon, agent in self._sources():
            forget = getattr(agent, "forget", None)
            if forget:
                for key in done.facts:
                    forget(self.cfg, key)
        self._said = i18n.t("Understood. I will ask you before doing that again.")
        self.refresh()

    # ── the ticked folders ───────────────────────────────────────────────
    def read_files(self):
        if self._reading is not None or not self.files.folders():
            return
        self._reading = ReadFilesWorker(self.files)
        self._reading.done.connect(self._files_read)
        self._start(self._reading)

    def _files_read(self):
        self._reading = None
        if self._where[0] == "files":
            self._redraw_quietly()

    def add_folder(self, path: str = ""):
        path = path or self._pick_folder()
        if not path:
            return
        self._said = self.files.add(path)
        self.read_files()
        self.refresh()

    def remove_folder(self, path: str):
        self.files.remove(path)
        self._said = ""
        self.refresh()

    def _load_records(self):
        self._records = {}
        for _addon, agent in self._sources():
            for record in agent.records(self.cfg, date.today()):
                self._records[record.id] = record
        if self._sources():
            for record in today_tasks.records():
                self._records[record.id] = record

    # ── moving about ─────────────────────────────────────────────────────
    def refresh(self):
        """Read the files again and redraw wherever we are."""
        self._load_records()
        self._draw()

    def arrive(self):
        """Coming to this screen from elsewhere: the bar, with the files read again."""
        self._back.clear()
        self._said = ""
        self._where = ("home",)
        self.refresh()
        if self.drawings_timer.isActive():
            self.look_for_drawings()

    def show_home(self):
        self._back.clear()
        self._go(("home",), remember=False)

    def show_page(self, key: str, asked: str = ""):
        self._go(("page", key, asked))

    def show_record(self, record_id: str):
        if record_id in self._records:
            self._go(("record", record_id))

    def show_done(self):
        self._go(("done",))

    def show_records(self):
        self._go(("records",))

    def show_rules(self):
        self._go(("rules",))

    # ── the first day ────────────────────────────────────────────────────
    def steps(self) -> list:
        """What there is to set up. Each says for itself whether it is done."""
        if not self._specs():
            return []
        found = [P.Step("business", i18n.t("Your business"),
                        i18n.t("Its name, GST number and terms, for quotations and bills."),
                        not self.questions("know"), "know")]
        for _addon, agent in self._sources():
            found += getattr(agent, "setup_steps", lambda cfg: [])(self.cfg)
        found.append(P.Step("files", i18n.t("Tick the folders I may read"),
                            i18n.t("So old papers are found when you type a name or a number."),
                            bool(self.files.folders()), "files"))
        return found

    def _skipped(self) -> set:
        try:
            return set(JsonStore(os.path.join(self.desk.folder, "firstday.json")).load().get("skipped", []))
        except StoreDamaged:
            return set()                            # the worst that happens is being asked again

    def skip_step(self, key: str, skip: bool = True):
        skipped = self._skipped()
        skipped.add(key) if skip else skipped.discard(key)
        JsonStore(os.path.join(self.desk.folder, "firstday.json")).save({"skipped": sorted(skipped)})
        self.refresh()

    def steps_waiting(self) -> list:
        """Neither done nor skipped."""
        skipped = self._skipped()
        return [step for step in self.steps() if not step.done and step.key not in skipped]

    def steps_left(self) -> int:
        return len(self.steps_waiting())

    def show_start(self):
        self._go(("start",))

    def _draw_start(self):
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("Setting up"), 30))
        col.addWidget(_text(i18n.t("Do these in any order. Skip what you like and come back."), 14, muted=True))
        col.addSpacing(16)
        skipped = self._skipped()
        self.setup_cards: dict[str, QFrame] = {}
        for step in self.steps():
            card = QFrame()
            card.setObjectName("todayCard")
            inside = QVBoxLayout(card)
            inside.setContentsMargins(18, 14, 18, 14)
            inside.setSpacing(6)
            inside.addWidget(_text(step.title, 15, weight=600))
            state = i18n.t("Done.") if step.done else i18n.t("Skipped.") if step.key in skipped else step.why
            inside.addWidget(_text(state, 13, muted=True))
            card.buttons = {}
            if not step.done:
                row = QHBoxLayout()
                row.setSpacing(16)
                go = QPushButton(i18n.t("Do it"))
                go.setObjectName("todaySend")
                go.setCursor(Qt.PointingHandCursor)
                go.clicked.connect(lambda *_, where=step.where: self._go_to(where))
                row.addWidget(go)
                card.buttons["go"] = go
                later = step.key in skipped
                other = _link(i18n.t("Ask me again") if later else i18n.t("Skip"),
                              lambda key=step.key, back=later: self.skip_step(key, not back))
                row.addWidget(other)
                card.buttons["skip"] = other
                row.addStretch(1)
                inside.addLayout(row)
            self.setup_cards[step.key] = card
            col.addWidget(card)
        col.addStretch(1)

    def _go_to(self, where: str):
        if where == "know":
            self.show_know()
        elif where == "files":
            self.show_files()
        else:
            self.open_addon.emit(where)

    def show_files(self):
        self._said = ""
        self._go(("files",))

    def show_file(self, path: str):
        self._go(("file", path))

    def back(self):
        self._where = self._back.pop() if self._back else ("home",)
        self._draw()

    def _go(self, where: tuple, remember: bool = True):
        if remember and where != self._where:
            self._back.append(self._where)
        self._where = where
        self._draw()

    def _draw(self):
        self.asking: dict[str, QFrame] = {}
        self._under = None
        self.bar = None
        self.results = []
        while self._docked.count():
            old = self._docked.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        holder = QWidget()
        around = QHBoxLayout(holder)
        around.setContentsMargins(24, 24, 24, 24)
        column = QWidget()
        column.setMaximumWidth(WIDTH)
        self.column = QVBoxLayout(column)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(8)
        around.addStretch(1)
        around.addWidget(column, 100)
        around.addStretch(1)
        kind = self._where[0]
        if kind == "page":
            self._draw_page(self._where[1], self._where[2])
        elif kind == "record":
            self._draw_record(self._where[1])
        elif kind == "done":
            self._draw_done()
        elif kind == "records":
            self._draw_records()
        elif kind == "rules":
            self._draw_rules()
        elif kind == "start":
            self._draw_start()
        elif kind == "know":
            self._draw_know()
        elif kind == "confirm":
            self._draw_confirm(self._where[1])
        elif kind == "files":
            self._draw_files()
        elif kind == "file":
            self._draw_file(self._where[1])
        else:
            self._draw_home()
        if kind != "home":
            self.column.addSpacing(24)
            self.column.addLayout(self._next_asks())
        self.scroll.setWidget(holder)
        self.dock.setVisible(kind != "home")
        if kind != "home":
            self._docked.addWidget(self._draw_dock())

    # ── the start: a bar, and almost nothing else ────────────────────────
    def _draw_home(self):
        col = self.column
        col.addStretch(3)
        hour = datetime.now().hour
        hello = (i18n.t("Good morning, {name}.") if hour < 12 else
                 i18n.t("Good afternoon, {name}.") if hour < 17 else i18n.t("Good evening, {name}."))
        name = (identity.display_name(self.cfg) or "").split(" ")[0]
        col.addWidget(_text(hello.replace("{name}", name) if name else i18n.t("Hello."), 32, centre=True))
        col.addWidget(_text(i18n.t("What do you need?"), 17, muted=True, centre=True))
        col.addSpacing(18)
        col.addWidget(self._bar_box())
        self._found = QVBoxLayout()
        col.addLayout(self._found)
        self._most = LISTED

        # everything under the bar steps aside while an answer is being typed
        self._under = QWidget()
        under = QVBoxLayout(self._under)
        under.setContentsMargins(0, 10, 0, 0)
        under.setSpacing(8)
        chips = [_chip(i18n.t(spec.short), lambda key=spec.key: self.show_page(key))
                 for _addon, _agent, spec in self._specs()]
        self.missing_link = None
        under.addLayout(_centred(chips + self._tool_chips()))
        under.addSpacing(20)
        self._add_waiting(under)
        if self._specs():
            missing = [q for _agent, q in self.questions("know")]
            if missing:
                under.addSpacing(6)
                self.missing_link = _link(
                    i18n.t("Details of your business I still need: {n}").replace("{n}", str(len(missing))),
                    self.show_know, "todayUnder")
                under.addWidget(self.missing_link, 0, Qt.AlignHCenter)
            under.addSpacing(14)
            self.start_link = None
            left = self.steps_waiting()
            first = []
            # business details alone are already asked for on the line above
            if any(step.key != "business" or not missing for step in left):
                self.start_link = _link(i18n.t("Setting up: {n} left").replace("{n}", str(len(left))),
                                        self.show_start, "todayUnder")
                first.append(self.start_link)
            under.addLayout(_centred(first + [
                _link(i18n.t("Everything I did today"), self.show_done, "todayUnder"),
                _link(i18n.t("All records"), self.show_records, "todayUnder"),
                _link(i18n.t("What I do on my own"), self.show_rules, "todayUnder"),
                _link(i18n.t("Files I may read"), self.show_files, "todayUnder"),
                _link(i18n.t("What I know"), self.show_know, "todayUnder")]))
        col.addWidget(self._under)
        col.addStretch(4)
        col.addWidget(_text(self._promise(), 12, muted=True, centre=True))

    def _promise(self) -> str:
        """The line under the bar: what can leave without a click."""
        if not self.desk.automatic_jobs():
            return i18n.t("Nothing is sent until you press Send.")
        if self.desk.settings().paused:
            return i18n.t("Paused. Nothing is sent until you press Send.")
        return i18n.t("What I send by myself waits {n} minutes first, so you can stop it.").replace(
            "{n}", str(int(self.desk.hold.total_seconds() // 60)))

    # ── the bar ──────────────────────────────────────────────────────────
    def _bar_box(self) -> QFrame:
        box = QFrame()
        box.setObjectName("todayBarBox")
        box.setFixedHeight(58)
        shadow = QGraphicsDropShadowEffect(box)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 8)
        faint = QColor(theme.INK)
        faint.setAlpha(22)
        shadow.setColor(faint)
        box.setGraphicsEffect(shadow)
        inside = QHBoxLayout(box)
        inside.setContentsMargins(22, 0, 8, 0)
        self.bar = QLineEdit()
        self.bar.setObjectName("todayBar")
        self.bar.setPlaceholderText(i18n.t("Ask for anything, or type a bill number or a name"))
        self.bar.textChanged.connect(self._typed)
        self.bar.returnPressed.connect(self._enter)
        inside.addWidget(self.bar, 1)
        go = QPushButton()
        go.setObjectName("todayGo")
        go.setAccessibleName(i18n.t("Open"))
        go.setCursor(Qt.PointingHandCursor)
        icons.button_icon(go, "arrow-up", 18, "#FFFFFF")
        go.clicked.connect(lambda *_: self._enter())
        inside.addWidget(go)
        return box

    def _tool_chips(self) -> list:
        """The add-ons with no page here yet: each opens its own screen."""
        covered = {addon.key for addon, _agent, _spec in self._specs()}
        return [_chip(i18n.t(addon.label), lambda key=addon.key: self.open_addon.emit(key))
                for addon in registry.shelf(manifest.RAIL)
                if addon.key not in covered and addon.screen and self._owns(addon.feature)]

    def _next_asks(self) -> QVBoxLayout:
        """Things to ask next, at the very end of a page: they are reached by
        scrolling down, and take no room from the page while it is read."""
        here = self._where[1] if self._where[0] == "page" else ""
        chips = []
        for _addon, agent, spec in self._specs():
            question = getattr(agent, "asks", dict)().get(spec.key)
            if question and spec.key != here:
                chips.append(_chip(question, lambda key=spec.key, q=question: self.show_page(key, q)))
        end = QVBoxLayout()
        end.setContentsMargins(0, 0, 0, 0)
        end.addLayout(_centred(chips + self._tool_chips()[:3]))
        return end

    def _draw_dock(self) -> QWidget:
        """Under a page: what is found, a few things to ask next, and the bar."""
        dock = QWidget()
        around = QHBoxLayout(dock)
        around.setContentsMargins(24, 4, 24, 14)
        column = QWidget()
        column.setMaximumWidth(WIDTH)
        col = QVBoxLayout(column)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        around.addStretch(1)
        around.addWidget(column, 100)
        around.addStretch(1)

        self._found = QVBoxLayout()
        col.addLayout(self._found)
        self._most = 5                  # above the bar there is only so much room
        col.addWidget(self._bar_box())
        col.addWidget(_text(self._promise(), 12, muted=True, centre=True))
        return dock

    def _add_waiting(self, layout):
        """One line, however much is waiting: the first thing, and how many.
        Another when something is going by itself."""
        if self.desk.automatic_jobs() and self.desk.settings().paused:
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(_text(i18n.t("Paused."), 14, wrap=False))
            row.addWidget(_link(i18n.t("Start again"), lambda: self.pause(False), "todayUnder"))
            row.addStretch(1)
            layout.addLayout(row)
        going = self.queued()
        if going:
            queued, _addon, _agent, proposal = going[0]
            words = (i18n.t("Going by itself at {time}: {what}") if len(going) == 1
                     else i18n.t("{n} going by themselves. First at {time}: {what}"))
            words = (words.replace("{n}", str(len(going))).replace("{time}", _clock(queued.due))
                     .replace("{what}", queued.summary))
            row = QHBoxLayout()
            row.addStretch(1)
            self.going = _link(words, lambda key=proposal.page: self.show_page(key), "todayUnder")
            row.addWidget(self.going)
            row.addStretch(1)
            layout.addLayout(row)
        ready = self.ready()
        covered = {item.proposal.record for _a, _g, item in ready}
        covered |= {proposal.record for _q, _a, _g, proposal in going}
        waiting = [(item.proposal.page, item.proposal.action.summary) for _a, _g, item in ready]
        for _agent, question in self.questions():
            if question.page != "know":
                waiting.append((question.page, question.text))
                covered |= set(question.records)
        for _addon, agent, spec in self._specs():
            waiting += [(spec.key, line.left)
                        for line in agent.page(self.cfg, spec.key, date.today()).needs
                        if line.record not in covered]
        if not waiting:
            if self._specs() and not going:
                layout.addWidget(_text(i18n.t("Nothing is waiting for you."), 14, muted=True, centre=True))
            return
        page, first = waiting[0]
        words = (i18n.t("One thing needs you: {what}") if len(waiting) == 1
                 else i18n.t("{n} things need you. First: {what}"))
        words = words.replace("{n}", str(len(waiting))).replace("{what}", first)
        self.waiting = QPushButton()
        self.waiting.setObjectName("todayNeed")
        self.waiting.setAccessibleName(words)
        self.waiting.setCursor(Qt.PointingHandCursor)
        self.waiting.clicked.connect(lambda *_, key=page: self.show_page(key))
        inside = QHBoxLayout(self.waiting)
        inside.setContentsMargins(18, 0, 18, 0)
        inside.setSpacing(10)
        inside.addWidget(_dot())
        shown = _text(words, wrap=False)
        inside.addWidget(shown)
        _pass_clicks(self.waiting)
        self.waiting.setFixedWidth(min(shown.sizeHint().width() + 62, WIDTH))
        layout.addWidget(self.waiting, 0, Qt.AlignHCenter)

    def matches(self, query: str) -> list[tuple[str, str, object]]:
        """(left, right, action) for what is typed. A customer's name or a number
        brings their records first; anything else, what it asks for."""
        asked = query.strip()
        intents = router.route(asked, dict.fromkeys(r.who for r in self._records.values() if r.who))
        if not intents:                  # the start of a page's name
            intents = [router.Intent("page", spec.key) for _a, _g, spec in self._specs()
                       if spec.name.lower().startswith(asked.lower())]
        understood = [row for row in (self._intent_row(i, asked) for i in intents) if row]

        hits = P.search(list(self._records.values()), query)
        records = [(f"{r.title} · {r.subtitle}" if r.subtitle else r.title, r.kind,
                    lambda rid=r.id: self.show_record(rid)) for r in hits]
        files = [(hit.name, i18n.t("File"), lambda path=hit.path: self.show_file(path))
                 for hit in self.files.search(query)] if self._specs() else []
        wanted = [P.plain(w) for w in query.split() if P.plain(w)]
        by_name = any(all(w in P.plain(r.title + " " + r.who) for w in wanted) for r in hits)
        if by_name and not any(i.changes_something for i in intents):
            return records + understood + files
        return understood + records + files

    # ── what a sentence asks for ─────────────────────────────────────────
    def _intent_row(self, intent, asked: str):
        """(left, right, action), or None when it is not something this person has."""
        if not self._specs():
            return None
        if intent.kind == "page":
            spec = next((s for _a, _g, s in self._specs() if s.key == intent.target), None)
            if spec is None:
                return None
            return (i18n.t("Open {where}").replace("{where}", i18n.t(spec.name)), "",
                    lambda: self.show_page(spec.key, asked))
        if intent.kind == "view":
            label, go = {
                "done": (i18n.t("Show what I did today"), self.show_done),
                "records": (i18n.t("Show all records"), self.show_records),
                "rules": (i18n.t("What I do on my own"), self.show_rules),
                "files": (i18n.t("Files I may read"), self.show_files),
                "know": (i18n.t("What I know"), self.show_know),
            }[intent.target]
            return label, "", go
        if intent.kind == "addon":
            addon = registry.by_key(intent.target)
            if addon is None or not addon.screen or not self._owns(addon.feature):
                return None
            return (i18n.t("Open {where}").replace("{where}", i18n.t(addon.label)), "",
                    lambda: self.open_addon.emit(addon.key))
        if intent.kind == "go":
            place = _PLACES.get(intent.target)
            if place is None:
                return None
            label, addon_key = place
            addon = registry.by_key(addon_key) if addon_key else None
            if addon_key and (addon is None or addon.status != manifest.LIVE or not self._owns(addon.feature)):
                return None
            return i18n.t(label), "", lambda: self.open_addon.emit(intent.target)
        if intent.kind == "pause":
            return i18n.t("Pause everything"), "", lambda: (self.pause(True), self.show_rules())
        sentence = self._sentence(intent)
        if sentence is None:
            return None
        return sentence, i18n.t("Check and confirm"), lambda: self._go(("confirm", intent))

    def _sentence(self, intent) -> str | None:
        """What would change, in words. None if nothing here can do it."""
        if intent.kind == "resume":
            return i18n.t("Start sending by myself again")
        if intent.kind == "rule_never":
            return i18n.t("Never remind {who}").replace("{who}", intent.target)
        if intent.kind == "rule_price":
            return i18n.t("Charge Rs. {money} for one “{product}”").replace("{money}", intent.value).replace(
                "{product}", intent.target)
        job = {"payment": i18n.t("payment reminders"), "followup": i18n.t("follow-ups"),
               "quote": i18n.t("quotations")}.get(intent.target)
        if job is None:
            return None
        words = (i18n.t("Ask you before sending {what}") if intent.kind == "rule_ask"
                 else i18n.t("Send {what} by myself"))
        return words.replace("{what}", job)

    def _apply(self, intent):
        """The owner said yes to a typed rule."""
        ends = {"payment": "payment_reminder", "followup": "follow_up", "quote": "send_quote"}
        try:
            if intent.kind == "resume":
                self.pause(False)
            for _addon, agent in self._sources():
                if intent.kind == "rule_never" and hasattr(agent, "never_remind"):
                    agent.never_remind(self.cfg, intent.target)
                elif intent.kind == "rule_price" and hasattr(agent, "tell_price"):
                    agent.tell_price(self.cfg, intent.target, intent.value)
                elif intent.kind in ("rule_ask", "rule_auto"):
                    for job in getattr(agent, "jobs", {}):
                        if job.endswith(ends[intent.target]):
                            self.desk.set_mode(job, Mode.ASK_FIRST if intent.kind == "rule_ask" else Mode.JUST_DO)
        except (ValueError, OSError) as e:
            self._said = str(e)
        else:
            self._said = i18n.t("Done. I will remember that.")
        self._where = ("know",) if intent.kind in ("rule_never", "rule_price") else ("rules",)
        self._draw()

    def _draw_confirm(self, intent):
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("Shall I do this?"), 30))
        col.addSpacing(8)
        col.addWidget(_text(self._sentence(intent) or "", 17))
        if intent.kind == "rule_auto":
            col.addWidget(_text(i18n.t("Each one waits a few minutes first, so you can stop it."), 13, muted=True))
        col.addSpacing(16)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.yes_button = QPushButton(i18n.t("Yes, do that"))
        self.yes_button.setObjectName("todaySend")
        self.yes_button.setCursor(Qt.PointingHandCursor)
        self.yes_button.clicked.connect(lambda *_: self._apply(intent))
        row.addWidget(self.yes_button)
        row.addWidget(_link(i18n.t("No"), self.back))
        row.addStretch(1)
        col.addLayout(row)
        col.addStretch(1)

    # ── when the bar does not understand ─────────────────────────────────
    def _think(self, text: str):
        if self._thinking is not None:
            return
        self._thinking = today_ai.ThinkWorker(self.ask_ai, text)
        self._thinking.done.connect(self._thought)
        self._clear_found()
        self._found.addWidget(_text(i18n.t("One moment…"), 13, muted=True, centre=True))
        self._start(self._thinking)

    def _thought(self, text: str, choice: str):
        self._thinking = None
        kind, _, target = choice.partition(":")
        row = self._intent_row(router.Intent(kind, target), text) if target else None
        if row:
            row[2]()
        else:
            self.do_task.emit(text)

    def _clear_found(self):
        while self._found.count():
            item = self._found.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    def _typed(self, query: str):
        self._clear_found()
        self.results = []
        looking = len(query.strip()) >= 2
        if self._under is not None:                 # only the first screen has things under its bar
            self._under.setVisible(not looking)
        if not looking:
            return
        rows = []
        for left, right, action in self.matches(query)[:self._most]:
            self.results.append((left, action))
            rows.append(Row(left, right, action))
        if rows:
            self._found.addWidget(_card(rows))
        else:
            self._found.addWidget(_text(i18n.t("Nothing found. Press Enter and I will work out what you mean."),
                                        13, muted=True, centre=True))
            self._found.addWidget(_card([Row(i18n.t("Do this as a job"), "", lambda: self.do_task.emit(query))]))

    def _enter(self):
        if self.results:
            self.results[0][1]()
        elif self.bar is not None and len(self.bar.text().strip()) >= 3 and self._specs():
            self._think(self.bar.text().strip())

    # ── the one thing asked about ────────────────────────────────────────
    def _top(self):
        row = QHBoxLayout()
        back = _link(i18n.t("Back"), self.back)
        icons.button_icon(back, "chevron-left", 16, theme.MUTE)
        row.addWidget(back)
        row.addStretch(1)
        self.column.addLayout(row)
        self.column.addSpacing(8)

    def _list(self, title: str, lines, *, dot: bool = False):
        """A heading and a few rows. The rest wait in the full screen."""
        self.column.addSpacing(18)
        head = QHBoxLayout()
        head.setSpacing(8)
        if dot:
            head.addWidget(_dot())
        head.addWidget(_text(title, 15, weight=600, wrap=False))
        head.addStretch(1)
        self.column.addLayout(head)
        rows = []
        for line in lines[:SHOWN]:
            action = ((lambda rid=line.record: self.show_record(rid))
                      if line.record in self._records else None)
            rows.append(Row(line.left, line.right, action))
        self.column.addWidget(_card(rows))
        if len(lines) > SHOWN:
            self.column.addWidget(_text(i18n.t("and {n} more in the full screen").replace(
                "{n}", str(len(lines) - SHOWN)), 12, muted=True))

    def _draw_page(self, key: str, asked: str):
        addon, page = self._page(key)
        self._top()
        col = self.column
        if page is None:
            col.addWidget(_text(i18n.t("Your plan does not include this.")))
            col.addStretch(1)
            return
        col.addWidget(_text(page.title, 30))
        if asked:
            col.addWidget(_text(i18n.t("You asked: “{what}”").replace("{what}", asked), 14))
        col.addWidget(_text(page.does, 14, muted=True))
        if page.problem:
            col.addSpacing(12)
            col.addWidget(_text(page.problem))
        if self._said:
            col.addSpacing(10)
            col.addWidget(_text(self._said, 14, weight=600))
        if self._measuring is not None and any(p.key == key for p in self._measuring.agent.pages):
            col.addSpacing(10)
            col.addWidget(_text(i18n.t("Measuring a drawing now…"), 14, muted=True))
        going = [g for g in self.queued() if g[3].page == key]
        if going:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("Going by itself"), 15, weight=600))
            for queued, owner, agent, proposal in going:
                col.addWidget(self._offer(owner, agent, Item(proposal), queued))
        if self._needs_mail and self.keeps_working():
            col.addSpacing(10)
            col.addWidget(_text(i18n.t("I send by myself only after reading your latest mail. "
                                       "I have not been able to yet."), 13, muted=True))
        ready = self.ready(key)
        if ready:
            col.addSpacing(18)
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(_dot())
            head.addWidget(_text(i18n.t("Ready to send"), 15, weight=600, wrap=False))
            head.addStretch(1)
            col.addLayout(head)
            for owner, agent, item in ready:
                col.addWidget(self._offer(owner, agent, item))
        covered = {item.proposal.record for _a, _g, item in ready}
        covered |= {g[3].record for g in going}
        questions = self.questions(key)
        if questions:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("I need to know"), 15, weight=600))
            for agent, question in questions:
                col.addWidget(self._ask(agent, question))
                covered |= set(question.records)
        needs = [line for line in page.needs if line.record not in covered]
        if needs:
            self._list(i18n.t("Needs you"), needs, dot=not ready)
        if page.figures:
            col.addSpacing(18)
            band = QFrame()
            band.setObjectName("todayCard")
            across = QHBoxLayout(band)
            across.setContentsMargins(20, 14, 20, 14)
            across.setSpacing(20)
            for figure in page.figures:
                one = QVBoxLayout()
                one.setSpacing(3)
                one.addWidget(_text(figure.label, 12, muted=True))
                one.addWidget(_text(figure.value, 22, wrap=False))
                across.addLayout(one, 1)
            col.addWidget(band)
        if page.rows:
            self._list(page.table_title, page.rows)
        if page.done:
            self._list(i18n.t("Sent lately"), page.done[:3])
        col.addSpacing(20)
        row = QHBoxLayout()
        row.addWidget(C.button(i18n.t("Open the full screen"), "secondary",
                               on_click=lambda *_, k=addon.key: self.open_addon.emit(k)))
        row.addStretch(1)
        col.addLayout(row)
        col.addStretch(1)

    # ── something ready to go ────────────────────────────────────────────
    def _why_asking(self, addon, agent, proposal) -> str:
        """For a job set to "Just do it": why this one is waiting all the same."""
        if proposal.action.job not in self.desk.automatic_jobs() or self.desk.settings().paused:
            return ""
        if proposal.action.job in agent.taken(self.cfg) or agent.needs_mail(self.cfg, self.desk.clock()):
            return ""
        held = agent.hold(self.cfg, proposal, self.desk.clock())
        if held:
            return held
        decision = self.desk.would(proposal, agent.jobs[proposal.action.job],
                                   licensed=self._owns(addon.feature), missing=agent.missing(self.cfg),
                                   new_recipients=agent.new_recipients(self.cfg, proposal.action))
        return "" if decision.verdict is Verdict.DO else decision.reason

    def _offer(self, addon, agent, item: Item, queued: Queued | None = None) -> QFrame:
        """One message: what it is, who it goes to, every word of it on request,
        and Send — or, when it is going by itself, when, and Stop."""
        p = item.proposal
        key = p.action.idempotency_key
        card = QFrame()
        card.setObjectName("todayCard")
        card.proposal = p
        inside = QVBoxLayout(card)
        inside.setContentsMargins(18, 14, 18, 14)
        inside.setSpacing(6)
        inside.addWidget(_text(p.action.summary, 15, weight=600))
        goes = i18n.t("Goes at {time}.").replace("{time}", _clock(queued.due)) if queued else ""
        inside.addWidget(_text(" ".join(x for x in (goes, i18n.t("To {who}.").replace("{who}", p.to), p.note) if x),
                               13, muted=True))
        asking = "" if queued or item.state in ("failed", "unsure") else self._why_asking(addon, agent, p)
        if asking:
            inside.addWidget(_text(i18n.t("Asking you because: {why}").replace("{why}", asking), 13))
        preview = QFrame()
        preview.setObjectName("todayPreview")
        words = QVBoxLayout(preview)
        words.setContentsMargins(14, 10, 14, 10)
        words.addWidget(_text(p.subject, 13, weight=600))
        body = _text(p.body, 13)
        # the message exactly as it will go, in a font that has every sign it may use (₹ is not in Geist)
        body.setStyleSheet(body.styleSheet() + " font-family: 'Segoe UI', 'Nirmala UI', 'Noto Sans', sans-serif;")
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        words.addWidget(body)
        preview.setVisible(False)
        card.preview = preview
        inside.addWidget(preview)

        row = QHBoxLayout()
        row.setSpacing(16)
        card.buttons = {}

        def button(name, label, kind, on_click):
            made = QPushButton(label)
            made.setObjectName(kind)
            made.setCursor(Qt.PointingHandCursor)
            made.clicked.connect(lambda *_: on_click())
            card.buttons[name] = made
            row.addWidget(made)

        def read():
            preview.setVisible(not preview.isVisibleTo(card))
            card.buttons["read"].setText(i18n.t("Hide it") if preview.isVisibleTo(card) else i18n.t("Read it"))

        if key in self._busy:
            row.addWidget(_text(i18n.t("Sending…"), 14, muted=True, wrap=False))
        elif queued:
            button("stop", i18n.t("Stop"), "todaySend", lambda: self._stop(key))
            button("send", i18n.t("Send now"), "todayLink", lambda: self.send(addon, agent, p))
            button("read", i18n.t("Read it"), "todayLink", read)
        elif item.state == "unsure":
            inside.addWidget(_text(i18n.t("I can't tell whether this one went. Please look in your Sent folder."), 13))
            button("went", i18n.t("It went"), "todaySend", lambda: self._resolve(key, True))
            button("didnt", i18n.t("It did not go"), "todayLink", lambda: self._resolve(key, False))
            button("read", i18n.t("Read it"), "todayLink", read)
        else:
            if item.state == "failed":
                inside.addWidget(_text(i18n.t("It did not go: {why}").replace("{why}", item.why), 13))
            button("send", i18n.t("Try again") if item.state == "failed" else i18n.t("Send"), "todaySend",
                   lambda: self.send(addon, agent, p))
            button("read", i18n.t("Read it"), "todayLink", read)
            sheet = str(p.action.payload.get("sheet", ""))
            if sheet:
                button("sheet", i18n.t("Open the sheet"), "todayLink", lambda: self._open(sheet))
            button("skip", i18n.t("Not this one"), "todayLink", lambda: self._skip(p))
        row.addStretch(1)
        inside.addLayout(row)
        return card

    def send(self, addon, agent, proposal):
        """The owner pressed Send."""
        key = proposal.action.idempotency_key
        if key in self._busy:
            return
        self._busy.add(key)
        self._said = ""
        cfg, licensed = self.cfg, self._owns(addon.feature)
        job = agent.jobs[proposal.action.job]

        def work():
            return self.desk.send(proposal, job, lambda action: agent.run(cfg, action),
                                  licensed=licensed, missing=agent.missing(cfg))

        self._work(key, work, proposal.action.summary)

    def _work(self, key: str, work, summary: str):
        worker = SendWorker(key, work)
        worker.summary = summary
        worker.done.connect(self._sent)
        self._workers.append(worker)
        self._redraw_quietly()
        self._start(worker)

    def _sent(self, key: str, result: Result):
        self._busy.discard(key)
        summary = next((w.summary for w in self._workers if w.key == key), "")
        self._workers = [w for w in self._workers if w.key != key or w.isRunning()]
        if result.sent:
            self._said = i18n.t("Done: {what}").replace("{what}", summary)
        elif result.state == "unsure":
            self._said = i18n.t("I can't tell whether it went. Please look in your Sent folder.")
        elif result.why:
            self._said = i18n.t("Not sent. {why}").replace("{why}", result.why)
        self._redraw_quietly()

    def _skip(self, proposal):
        self.desk.skip(proposal)
        self._said = i18n.t("Left it. I won't offer that one again.")
        self.refresh()

    def _resolve(self, key: str, it_went: bool):
        self.desk.resolve(key, it_went)
        self._said = ""
        self.refresh()

    # ── what went today, and everything there is ────────────────────────
    def _draw_done(self):
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("Everything I did today"), 30))
        done = self.desk.done_items()
        self.wrongs: dict[str, QPushButton] = {}
        if done:
            col.addWidget(_text(i18n.t("What has gone to your customers today."), 14, muted=True))
            if self._said:
                col.addSpacing(10)
                col.addWidget(_text(self._said, 14, weight=600))
            col.addSpacing(16)
            for d in done:
                card = QFrame()
                card.setObjectName("todayCard")
                inside = QVBoxLayout(card)
                inside.setContentsMargins(18, 10, 18, 10)
                inside.setSpacing(2)
                inside.addWidget(Elided(d.summary))
                row = QHBoxLayout()
                how = i18n.t("by itself, {time}") if d.alone else i18n.t("you sent it, {time}")
                row.addWidget(_text(how.replace("{time}", _clock(d.when)), 13, muted=True, wrap=False))
                row.addStretch(1)
                if d.wrong:
                    row.addWidget(_text(i18n.t("You said this was wrong"), 13, muted=True, wrap=False))
                else:
                    self.wrongs[d.key] = _link(i18n.t("That was wrong"), lambda x=d: self._was_wrong(x))
                    row.addWidget(self.wrongs[d.key])
                inside.addLayout(row)
                col.addWidget(card)
        else:
            col.addWidget(_text(i18n.t("Nothing yet today."), 14, muted=True))
        col.addStretch(1)

    def _draw_rules(self):
        """Every job with "Ask me first" or "Just do it", and one switch to stop it all."""
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("What I do on my own"), 30))
        col.addWidget(_text(i18n.t("For each job, choose whether I check with you first."), 14, muted=True))
        automatic = self.desk.automatic_jobs()
        self.choices: dict[str, dict] = {}
        for _addon, agent in self._sources():
            names = getattr(agent, "job_names", dict)()
            taken = agent.taken(self.cfg) if names else {}
            for key, name in names.items():
                col.addSpacing(10)
                card = QFrame()
                card.setObjectName("todayCard")
                inside = QVBoxLayout(card)
                inside.setContentsMargins(18, 14, 18, 14)
                inside.setSpacing(8)
                inside.addWidget(_text(name, 15, weight=600))
                if key in taken:
                    inside.addWidget(_text(taken[key], 13, muted=True))
                else:
                    row = QHBoxLayout()
                    row.setSpacing(8)
                    self.choices[key] = {}
                    for mode, label in ((Mode.ASK_FIRST, i18n.t("Ask me first")),
                                        (Mode.JUST_DO, i18n.t("Just do it"))):
                        pick = QPushButton(label)
                        pick.setObjectName("todayChoice")
                        pick.setCheckable(True)
                        pick.setChecked((key in automatic) == (mode is Mode.JUST_DO))
                        pick.setCursor(Qt.PointingHandCursor)
                        pick.clicked.connect(lambda *_, k=key, m=mode: self.choose(k, m))
                        self.choices[key][mode] = pick
                        row.addWidget(pick)
                    row.addStretch(1)
                    inside.addLayout(row)
                col.addWidget(card)

        settings = self.desk.settings()
        col.addSpacing(18)
        col.addWidget(_text(i18n.t("Even on “Just do it”"), 15, weight=600))
        for line in (
                i18n.t("I wait {n} minutes before sending, so you can stop it.").replace(
                    "{n}", str(int(self.desk.hold.total_seconds() // 60))),
                i18n.t("I ask first if it is above Rs. {limit}, or if you have never written to them.").replace(
                    "{limit}", _indian(settings.amount_limit)),
                i18n.t("I ask first if they have written to you and you may not have read it."),
                i18n.t("I send between 9 in the morning and 7 in the evening, not on Sundays."),
                i18n.t("I work only while Prism is running, and only after reading your latest mail."),
                i18n.t("Mark payments as received, or I may remind someone who has paid.")):
            col.addWidget(_text(line, 13, muted=True))
        col.addSpacing(18)
        row = QHBoxLayout()
        self.pause_button = C.button(
            i18n.t("Start again") if settings.paused else i18n.t("Pause everything"), "secondary",
            on_click=lambda *_: self.pause(not self.desk.settings().paused))
        row.addWidget(self.pause_button)
        row.addStretch(1)
        col.addLayout(row)
        col.addStretch(1)

    def _draw_records(self):
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("All records"), 30))
        col.addWidget(_text(i18n.t("Open one to see everything connected to it."), 14, muted=True))
        kinds: dict[str, list] = {}
        for record in self._records.values():
            kinds.setdefault(record.kind, []).append(record)
        for kind, records in kinds.items():
            col.addSpacing(18)
            col.addWidget(_text(kind, 15, weight=600))
            col.addWidget(_card([Row(r.title, r.subtitle, lambda rid=r.id: self.show_record(rid))
                                 for r in records[:LISTED]]))
            if len(records) > LISTED:
                col.addWidget(_text(i18n.t("and {n} more: type a name or number below").replace(
                    "{n}", str(len(records) - LISTED)), 12, muted=True))
        if not kinds:
            col.addSpacing(16)
            col.addWidget(_text(i18n.t("Nothing here yet."), 14, muted=True))
        col.addStretch(1)

    # ── one record ───────────────────────────────────────────────────────
    def _draw_record(self, record_id: str):
        self._top()
        col = self.column
        record = self._records.get(record_id)
        if record is None:
            col.addWidget(_text(i18n.t("I cannot find that any more.")))
            col.addStretch(1)
            return
        col.addWidget(_text(record.title, 30))
        col.addWidget(_text(" · ".join(x for x in (record.kind, record.subtitle) if x), 14, muted=True))
        col.addSpacing(16)
        card = QFrame()
        card.setObjectName("todayCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(20, 14, 20, 14)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        for i, (label, value) in enumerate(record.facts):
            grid.addWidget(_text(label, 13, muted=True, wrap=False), i, 0, Qt.AlignTop)
            shown = _text(value)
            shown.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(shown, i, 1)
        col.addWidget(card)
        if record.file or record.dismiss:
            row = QHBoxLayout()
            row.setSpacing(16)
            if record.file:
                self.sheet_button = QPushButton(i18n.t("Open the files") if record.id.startswith("task:")
                                                else i18n.t("Open the sheet"))
                self.sheet_button.setObjectName("todaySend")
                self.sheet_button.setCursor(Qt.PointingHandCursor)
                self.sheet_button.clicked.connect(lambda *_, path=record.file: self._open(path))
                row.addWidget(self.sheet_button)
            if record.dismiss:
                self.dismiss_button = _link(i18n.t("Done with this"), lambda: self._dismiss(record.id))
                row.addWidget(self.dismiss_button)
            row.addStretch(1)
            col.addSpacing(6)
            col.addLayout(row)
        linked = [self._records[rid] for rid in record.links if rid in self._records]
        if linked:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("Everything connected to this"), 15, weight=600))
            col.addWidget(_card([Row(f"{o.title} · {o.subtitle}" if o.subtitle else o.title, o.kind,
                                     lambda rid=o.id: self.show_record(rid)) for o in linked[:SHOWN]]))
        mentioned = self.files.search(record.who, SHOWN) if record.who else []
        if mentioned:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("Files that mention them"), 15, weight=600))
            col.addWidget(_card([Row(f.name, f.changed.strftime("%d %b %Y"), lambda path=f.path: self.show_file(path))
                                 for f in mentioned]))
        col.addStretch(1)

    def _dismiss(self, record_id: str):
        for _addon, agent in self._sources():
            dismiss = getattr(agent, "dismiss", None)
            if dismiss is not None:
                dismiss(self.cfg, record_id)
        self.arrive()

    # ── files ────────────────────────────────────────────────────────────
    def _draw_files(self):
        self._top()
        col = self.column
        col.addWidget(_text(i18n.t("Files I may read"), 30))
        col.addWidget(_text(i18n.t("I look only inside these folders, and never change a file. "
                                   "Passwords, keys and ID papers are left alone."), 14, muted=True))
        if self._said:
            col.addSpacing(10)
            col.addWidget(_text(self._said, 14, weight=600))
        ticked = self.files.folders()
        if ticked:
            col.addSpacing(16)
            for path in ticked:
                card = QFrame()
                card.setObjectName("todayCard")
                inside = QHBoxLayout(card)
                inside.setContentsMargins(18, 12, 18, 12)
                inside.addWidget(Elided(path), 1)
                inside.addWidget(_link(i18n.t("Remove"), lambda p=path: self.remove_folder(p)))
                col.addWidget(card)
            col.addWidget(_text(i18n.t("Reading your files…") if self._reading else
                                i18n.t("Files I can find for you: {n}").replace("{n}", str(self.files.count())),
                                13, muted=True))
        col.addSpacing(16)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(C.button(i18n.t("Add a folder"), "secondary", on_click=lambda *_: self.add_folder()))
        for name, label in (("Documents", i18n.t("Documents")), ("Downloads", i18n.t("Downloads")),
                            ("Desktop", i18n.t("Desktop"))):
            path = os.path.join(os.path.expanduser("~"), name)
            if os.path.isdir(path) and os.path.abspath(path) not in ticked:
                row.addWidget(_chip(label, lambda p=path: self.add_folder(p)))
        row.addStretch(1)
        col.addLayout(row)
        col.addStretch(1)

    def _draw_file(self, path: str):
        self._top()
        col = self.column
        found = self.files.get(path)
        if found is None or not os.path.exists(path):
            col.addWidget(_text(i18n.t("I cannot find that any more.")))
            col.addStretch(1)
            return
        col.addWidget(_text(found.name, 24))
        col.addWidget(Elided(os.path.dirname(path), muted=True))
        col.addWidget(_text(i18n.t("Changed {date}").replace("{date}", found.changed.strftime("%d %b %Y")),
                            13, muted=True))
        col.addSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.open_button = QPushButton(i18n.t("Open the file"))
        self.open_button.setObjectName("todaySend")
        self.open_button.setCursor(Qt.PointingHandCursor)
        self.open_button.clicked.connect(lambda *_: self._open(path))
        row.addWidget(self.open_button)
        row.addWidget(_link(i18n.t("Open its folder"), lambda: self._open(os.path.dirname(path))))
        row.addStretch(1)
        col.addLayout(row)
        everything = P.plain(found.name + " " + found.text)
        linked = [r for r in self._records.values() if r.who and P.plain(r.who) in everything]
        if linked:
            col.addSpacing(18)
            col.addWidget(_text(i18n.t("Everything connected to this"), 15, weight=600))
            col.addWidget(_card([Row(f"{o.title} · {o.subtitle}" if o.subtitle else o.title, o.kind,
                                     lambda rid=o.id: self.show_record(rid)) for o in linked[:SHOWN]]))
        if found.text:
            col.addSpacing(18)
            box = QFrame()
            box.setObjectName("todayCard")
            words = QVBoxLayout(box)
            words.setContentsMargins(18, 14, 18, 14)
            shown = _text(found.text[:700] + ("…" if len(found.text) > 700 else ""), 13)
            shown.setTextInteractionFlags(Qt.TextSelectableByMouse)
            words.addWidget(shown)
            col.addWidget(box)
        col.addStretch(1)
