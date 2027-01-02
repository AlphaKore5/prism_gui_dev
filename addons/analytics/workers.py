"""Off-thread loading for Analytics: each service is asked for its numbers in turn, and each answer is handed over as soon as it arrives."""
from __future__ import annotations

from PySide6.QtCore import Signal

from workers import _Worker


class PushWorker(_Worker):
    """Sends one report to the licence server (push.py). Says nothing either way: a report that could not be sent is simply sent next time."""

    done = Signal(bool)

    def __init__(self, days: int, items: list):
        super().__init__()
        self.days, self.items = int(days), list(items)

    def run(self):
        from addons.analytics import push
        self.done.emit(push.send(self.days, self.items))


class ReportWorker(_Worker):
    """Asks every service in `services` ([(key, handler, title)]) for its section over `days` days. A service that fails says why and the
    others still load: one slow or offline service must not blank the page."""

    loaded = Signal(str, dict)           # service key, its section (already cleaned)
    failed = Signal(str, str)            # service key, the reason in words

    def __init__(self, cfg: dict, days: int, services: list):
        super().__init__()
        self.cfg = dict(cfg or {})
        self.days = int(days)
        self.services = list(services)

    def run(self):
        import i18n
        import report_kit as RK
        from addons import registry
        for key, handler, title in self.services:
            try:
                self.loaded.emit(key, RK.clean(registry.resolve(handler)(self.cfg, self.days), title))
            except Exception as exc:                                # noqa: BLE001 — say why, in words, and go on to the next service
                reason = str(exc).strip() or i18n.t("Could not read these numbers right now.")
                self.failed.emit(key, reason)
