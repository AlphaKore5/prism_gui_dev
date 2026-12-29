"""WhatsApp calling in the app (docs/WHATSAPP_COMPETITOR_GAP.md G2): the ring, answering, ringing a customer back.

    CallsWatcher        while the WhatsApp screen is open, asks every few seconds whether a customer is ringing, and says so once per call
    IncomingCallDialog  "Asha Patel is calling on WhatsApp" with Answer and Decline; closes by itself when the call stops ringing
    ring_back()         the Call button in a chat: ring if the customer has allowed it, else offer to ask them
    open_call()         the call itself opens in the person's browser (call_host.py / call_page.py), which carries the sound

A person is told about a ring only while the WhatsApp screen is open in Prism. The ring lasts about a minute.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices

import i18n
import theme
from addons.whatsapp import ui
from dialogs.base import PrismDialog
from widgets import controls as C

POLL_MS = 3000
RING_SECONDS = 60

_host = None


def host():
    """The one local call host for this run of Prism, started the first time a call needs it."""
    global _host
    if _host is None:
        from addons.whatsapp.call_host import CallHost
        _host = CallHost()
        _host.start()
    return _host


def open_browser(url: str) -> None:
    """Open an address in the person's own browser. A function of its own so a test can stand in for the browser."""
    QDesktopServices.openUrl(QUrl(url))


def open_call(call: dict) -> str:
    """Open an inbound call (a dict from calls/incoming) for answering. -> the address opened."""
    h = host()
    h.expect(call["id"], offer=call.get("offer_sdp") or "", who=call.get("contact_name") or call.get("contact_phone") or "")
    url = h.url(call_id=call["id"], direction="in")
    open_browser(url)
    return url


def open_outbound(conversation_id: str, who: str) -> str:
    url = host().url(direction="out", conversation_id=conversation_id, who=who)
    open_browser(url)
    return url


def who_of(call: dict) -> str:
    return call.get("contact_name") or call.get("handle") or call.get("contact_phone") or i18n.t("A customer")


class CallsWatcher(QObject):
    ringing = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._seen: set = set()
        self._token = 0
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.look)
        self.available = True                            # becomes False when the service says calling is not there, so we stop asking

    def start(self):
        if self.available:
            self._timer.start()
            self.look()

    def stop(self):
        self._timer.stop()
        self._token += 1

    def look(self):
        token = self._token
        ui.call(self, "calls/incoming", {}, done=lambda r, t=token: self._got(t, r), failed=lambda m, d, t=token: self._failed(t, m, d))

    def _failed(self, token: int, message: str, detail: dict):
        if token != self._token:
            return
        if (detail or {}).get("reason") in ("plan_feature", "plan_limit") or "not found" in (message or "").lower():
            self.available = False                       # a plan without calling, or a server that does not have it: stop asking
            self._timer.stop()

    def say(self, message: str, error: bool = False):    # ui.call's default failure hook: a missed look is not worth a message
        return

    def _got(self, token: int, reply: dict):
        if token != self._token:
            return
        now = {c["id"]: c for c in reply.get("calls") or []}
        self._seen &= set(now)                           # a call that stopped ringing may be seen again if it somehow rings again
        for cid, call in now.items():
            if cid not in self._seen:
                self._seen.add(cid)
                self.ringing.emit(call)


class IncomingCallDialog(PrismDialog):
    """A customer is ringing. Answer opens the call in the browser; Decline tells WhatsApp. It goes away by itself when the ring ends."""
    answered = Signal(dict)

    def __init__(self, call: dict, parent=None):
        who = who_of(call)
        super().__init__(i18n.t("{who} is calling on WhatsApp").format(who=who), i18n.t("Your browser will ask to use the microphone."), icon="phone", parent=parent)
        self.call = call
        self._left = int(call.get("seconds_left") or RING_SECONDS)
        self.clock = C.label("", level="SUPPORT", colour=theme.NEUTRAL[600])
        self.body.addWidget(self.clock)
        self.note = ui.note()
        self.body.addWidget(self.note)
        self.body.addStretch(1)
        self.decline_btn = self.button(i18n.t("Decline"), on_click=self.decline)
        self.footer.add_secondary(self.decline_btn)
        self.answer_btn = self.button(i18n.t("Answer"), "primary", on_click=self.answer)
        self.footer.set_primary(self.answer_btn)
        self.resize(420, 240)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self._show_clock()
        self.timer.start()

    def say(self, message: str, error: bool = False):
        (self.note.error if error else self.note.ok)(message)

    def _show_clock(self):
        self.clock.setText(i18n.t("Ringing · {s} s left").format(s=max(self._left, 0)))

    def tick(self):
        self._left -= 1
        self._show_clock()
        if self._left <= 0:
            self.timer.stop()
            self.reject()

    def answer(self):
        self.timer.stop()
        try:
            open_call(self.call)
        except Exception as exc:                                      # noqa: BLE001
            self.note.error(str(exc) or i18n.t("The call page could not be opened."))
            return
        self.answered.emit(self.call)
        self.accept()

    def decline(self):
        self.timer.stop()
        self.decline_btn.setEnabled(False)
        ui.call(self, "calls/reject", {"call_id": self.call["id"]}, done=lambda _r: self.reject(), failed=lambda m, _d: self.reject())

    def done(self, result):
        self.timer.stop()
        super().done(result)


def ring_back(owner, conversation_id: str, who: str, then=None) -> None:
    """The Call button. A customer who has allowed calls is rung at once; otherwise the person is offered the request. `owner` is any widget (it parents dialogs)."""
    def got(reply: dict):
        if reply.get("allowed"):
            open_outbound(conversation_id, who)
            if then:
                then("ringing")
            return
        if reply.get("state") == "requested":
            C.show_toast(owner, i18n.t("Waiting for their answer"), i18n.t("{who} has not allowed it yet. They need to allow calls from the button on your message. A typed “Yes” does not count.").format(who=who))
            return
        if ui.confirm(owner, i18n.t("Ask {who} first?").format(who=who),
                      i18n.t("WhatsApp only lets you call someone who said yes. Prism will send them WhatsApp's own \"May we call you?\" message.")):
            ui.call(owner, "calls/ask_permission", {"conversation_id": conversation_id},
                    done=lambda _r: C.show_toast(owner, i18n.t("Asked"), i18n.t("You can ring {who} once they allow calls from the button on your message. A typed “Yes” does not count.").format(who=who)))
    ui.call(owner, "calls/permission", {"conversation_id": conversation_id}, done=got)
