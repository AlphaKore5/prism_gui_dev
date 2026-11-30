"""Email Outreach's own background work: calls to Prism's server for "Send from the server" (server_send.py)."""
from __future__ import annotations

from PySide6.QtCore import Signal

from workers import _Worker


class ServerSendWorker(_Worker):
    """One call to the server off the UI thread: handing a send over makes the server try a login and upload the attachments, which can
    take a while."""
    done = Signal(object)
    failed = Signal(str, str)               # message, reason

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs

    def run(self):
        try:
            self.done.emit(self.fn(*self.args, **self.kwargs))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(str(e) or e.__class__.__name__, str(getattr(e, "reason", "") or ""))
