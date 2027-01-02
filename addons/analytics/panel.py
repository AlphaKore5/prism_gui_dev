"""The Analytics screen: one page for every service this build has, a range, a tab per service, and a way to keep or send what it says.

An Overview first (what stands out across everything, and each service's first figures), then one tab per service with all of its figures, its
chart and its tables. Each service is asked for its numbers by intent (addons/names.py REPORT_*) on a worker thread; the page fills in as answers
arrive, and a service that cannot answer says why on its own card while the others still show. Nothing here is estimated: a figure is what the
service reported, and the movement beside it is against the same number of days just before the range.
"""
from __future__ import annotations

import os
import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QMenu, QMessageBox, QScrollArea, QVBoxLayout, QWidget

import i18n
import report_kit as RK
import theme
from addons import names, registry
from addons.analytics import export, push, view, words
from addons.analytics.workers import PushWorker, ReportWorker
from widgets import controls as C

STALE_SECONDS = 300
FIRST_REFRESH_MS = 90_000                   # a minute and a half after the window opens, whether or not anyone opens this screen
REFRESH_EVERY_MS = 6 * 3600 * 1000          # then every six hours while Prism is running


def services() -> list:
    """[(key, handler, title, feature)] for every service this build has that offers its numbers (an intent named "report.*"), in the order the
    intents are listed in addons/names.py (WhatsApp, Leads, Email). A build without Leads simply has no Leads tab; a service added tomorrow appears here without this file changing."""
    found = []
    for intent in names.ALL:
        if not intent.startswith(names.REPORT_PREFIX):
            continue
        owner, handler = registry.offering(intent)
        if owner is None or not handler:
            continue
        label = next((o.label for o in owner.offers if o.intent == intent and o.label), owner.label)
        found.append((owner.key, handler, label, owner.feature))
    return found


def licensed(feature: str) -> bool:
    if not feature:
        return True
    try:
        import licensing
        return bool(licensing.has(feature))
    except Exception:                                              # noqa: BLE001 — no licence module to ask means nothing to deny
        return True


class AnalyticsPanel(QWidget):
    TITLE = "Analytics"
    BLURB = "How your WhatsApp, Leads and Email are doing, in one place."

    opened = Signal()               # kept for MainWindow's generic wiring
    navigate = Signal(str)
    open_run = Signal(str)

    def __init__(self, cfg: dict = None, parent=None):
        super().__init__(parent)
        self.cfg = cfg or {}
        self._services = services()
        self._range = words.DEFAULT_RANGE
        self._tab = 0                                   # 0 is the Overview, then one per service
        self._sections: dict = {}
        self._errors: dict = {}
        self._pending: set = set()
        self._token = 0
        self._loaded_at = 0.0
        self._worker = None
        self._denied: set = set()                      # services this licence does not include: not reported, the server knows the plan
        self._pusher = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.download_btn = C.button(i18n.t("Download"), "secondary", "download", on_click=self._download_menu)
        self.save_btn = C.button(i18n.t("Save report"), "secondary", on_click=self.save_report)
        self.mail_btn = C.button(i18n.t("E-mail report"), "primary", on_click=self.email_report)
        self.mail_btn.setVisible(registry.offering(names.SEND_MAIL)[0] is not None)
        self.header = C.PageHeader(i18n.t(self.TITLE), i18n.t(self.BLURB), [self.download_btn, self.save_btn, self.mail_btn])
        root.addWidget(self.header)

        bar = QHBoxLayout()
        bar.setContentsMargins(theme.SPACE_4, theme.SPACE_3, theme.SPACE_4, 0)
        bar.setSpacing(theme.SPACE_3)
        self.tabs = C.Tabs([i18n.t("Overview")] + [title for _k, _h, title, _f in self._services])
        self.tabs.changed.connect(self._set_tab)
        bar.addWidget(self.tabs)
        bar.addStretch(1)
        self.chips = C.FilterChips(words.range_choices(), self._range)
        self.chips.setMinimumWidth(440)
        self.chips.changed.connect(self._set_range)
        bar.addWidget(self.chips)
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        host = QWidget()
        host.setObjectName("analyticsSeeThrough")
        host.setStyleSheet("#analyticsSeeThrough { background: transparent; }")
        self.body = QVBoxLayout(host)
        self.body.setContentsMargins(theme.SPACE_4, theme.SPACE_3, theme.SPACE_4, theme.SPACE_4)
        self.body.setSpacing(theme.SPACE_3)
        scroll.setWidget(host)
        root.addWidget(scroll, stretch=1)
        self._render()
        # So the people who run Prism see this client's numbers even when nobody opens this screen (see push.py).
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_EVERY_MS)
        self._timer.timeout.connect(self._refresh_quietly)
        self._timer.start()
        QTimer.singleShot(FIRST_REFRESH_MS, self._refresh_quietly)

    # ── lifecycle ────────────────────────────────────────────────────────────
    def showEvent(self, event):
        super().showEvent(event)
        try:
            import core_bridge as CB
            self.cfg = CB.config.load()
        except Exception:                                   # noqa: BLE001
            pass
        if time.monotonic() - self._loaded_at > STALE_SECONDS or not self._sections:
            self.reload()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._token += 1                                    # an answer that arrives after we left is not for anyone

    # ── loading ──────────────────────────────────────────────────────────────
    @property
    def days(self) -> int:
        return words.days_for(self._range)

    def _refresh_quietly(self):
        """Load in the background (nobody is looking at the screen) so the numbers are reported; an open screen is left alone."""
        if not self.isVisible() and not self._pending:
            self.reload()

    def reload(self):
        self._token += 1
        token = self._token
        self._sections, self._errors, self._denied = {}, {}, set()
        ask = []
        for key, handler, title, feature in self._services:
            if licensed(feature):
                ask.append((key, handler, title))
            else:
                self._denied.add(key)
                self._sections[key] = RK.unavailable(title, i18n.t("{name} is not part of your plan. Ask us to add it and its numbers will show here.").format(name=title))
        self._pending = {key for key, _h, _t in ask}
        self._loaded_at = time.monotonic()
        if ask:
            worker = ReportWorker(self.cfg, self.days, ask)
            worker.loaded.connect(lambda k, s, t=token: self._got(t, k, s))
            worker.failed.connect(lambda k, m, t=token: self._failed(t, k, m))
            self._worker = worker
            worker.start()
        self._render()

    def _got(self, token: int, key: str, section: dict):
        if token != self._token:
            return
        self._sections[key] = section
        self._pending.discard(key)
        self._render()
        self._report_up()

    def _failed(self, token: int, key: str, message: str):
        if token != self._token:
            return
        self._errors[key] = message
        self._pending.discard(key)
        self._render()
        self._report_up()

    def reportable(self) -> list:
        """[(service, section)] for what the licence server should hear: every service read (with figures or with nothing to say) and every one that
        could not be read, but not one this licence does not include."""
        out = []
        for key, _h, title, _f in self._services:
            if key in self._denied:
                continue
            if key in self._sections:
                out.append((key, self._sections[key]))
            elif key in self._errors:
                out.append((key, RK.unavailable(title, self._errors[key])))
        return out

    def _report_up(self):
        """Once every service has answered, tell the licence server (at most once an hour per range; see push.py)."""
        if self._pending or not push.due(self.days):
            return
        items = self.reportable()
        if items:
            push.mark(self.days)
            self._pusher = PushWorker(self.days, items)
            self._pusher.start()

    def _set_range(self, key: str):
        self._range = key
        self.reload()

    def _set_tab(self, index: int):
        self._tab = index
        self._render()

    def open_service(self, key: str):
        for i, (k, _h, _t, _f) in enumerate(self._services, start=1):
            if k == key:
                self.tabs.set_current(i)
                return

    # ── drawing ──────────────────────────────────────────────────────────────
    def _note_for(self, key: str) -> str:
        if key in self._errors:
            return i18n.t("Could not read these numbers: {why}").format(why=self._errors[key])
        return i18n.t("Loading…") if key in self._pending else ""

    def _render(self):
        view.clear(self.body)
        if not self._services:
            self.body.addWidget(view.message_card(i18n.t("This build of Prism has no service with numbers to show yet.")))
        elif self._tab == 0:
            items = [(k, t, self._sections.get(k), self._note_for(k)) for k, _h, t, _f in self._services]
            for w in view.overview_widgets(items, self.days, self.open_service):
                self.body.addWidget(w)
        else:
            key, _h, title, _f = self._services[self._tab - 1]
            section = self._sections.get(key)
            if section is None:
                self.body.addWidget(view.message_card(self._note_for(key) or i18n.t("Nothing to show yet.")))
            else:
                for w in view.section_widgets(section, self.days):
                    self.body.addWidget(w)
        self.body.addStretch(1)
        done = len(self._services) - len(self._pending)
        self.header.subtitle.setText(i18n.t(self.BLURB) if not self._pending else i18n.t("Loading… {a} of {b} ready").format(a=done, b=len(self._services)))

    # ── keeping what it says ─────────────────────────────────────────────────
    def ready(self) -> list:
        """[(title, section)] for every service that has numbers to show."""
        return [(t, self._sections[k]) for k, _h, t, _f in self._services if k in self._sections and self._sections[k].get("status") == "ok"]

    def _download_menu(self):
        menu = QMenu(self)
        for key, _h, title, _f in self._services:
            action = menu.addAction(title)
            action.setEnabled(key in self._sections and self._sections[key].get("status") == "ok")
            action.triggered.connect(lambda _=False, k=key: self.download(k))
        menu.exec(self.download_btn.mapToGlobal(self.download_btn.rect().bottomLeft()))

    def download(self, key: str, target: str = ""):
        """One service as a spreadsheet-ready CSV (`target` is for tests; a person is asked where to put it)."""
        section = self._sections.get(key)
        if not section or section.get("status") != "ok":
            return
        name = "prism-%s-%s.csv" % (key, datetime.now().strftime("%Y-%m-%d"))
        target = target or QFileDialog.getSaveFileName(self, i18n.t("Save the numbers"), name, "CSV (*.csv)")[0]
        if target:
            self._write(target, export.section_csv(section, self.days), encoding="utf-8-sig")        # the sign Excel looks for, so Hindi and Gujarati names open

    def _report_text(self) -> str:
        return export.report_html(self.ready(), i18n.t("Prism report"), words.range_name(self._range), self.days, datetime.now().strftime("%d %b %Y, %H:%M"))

    def save_report(self, target: str = ""):
        if not self.ready():
            QMessageBox.information(self, i18n.t("Analytics"), i18n.t("There are no numbers to put in a report yet."))
            return
        name = "Prism report %s.html" % datetime.now().strftime("%Y-%m-%d")
        target = target if isinstance(target, str) and target else QFileDialog.getSaveFileName(self, i18n.t("Save the report"), name, "Web page (*.html)")[0]
        if target:
            self._write(target, self._report_text())

    def email_report(self):
        """Save the report in the Prism Reports folder and open an e-mail with it attached, through whoever offers SEND_MAIL."""
        owner, handler = registry.offering(names.SEND_MAIL)
        if owner is None or not self.ready():
            QMessageBox.information(self, i18n.t("Analytics"), i18n.t("There are no numbers to send yet."))
            return
        import paths
        folder = paths.user_folder("Documents", "Prism Reports")
        target = os.path.join(folder, "Prism report %s.html" % datetime.now().strftime("%Y-%m-%d"))
        if self._write(target, self._report_text(), quiet=True):
            registry.resolve(handler)(self, self.cfg, [target])

    def _write(self, target: str, text: str, encoding: str = "utf-8", quiet: bool = False) -> bool:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
            with open(target, "w", encoding=encoding, newline="") as fh:
                fh.write(text)
        except OSError as exc:
            QMessageBox.warning(self, i18n.t("Analytics"), i18n.t("Couldn't save it: {e}").format(e=exc))
            return False
        if not quiet:
            C.show_toast(self, i18n.t("Saved"), target)
        return True
