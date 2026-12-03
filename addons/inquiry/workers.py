"""item 56 (4 Nov 2026) -- the inquiry add-on's own background threads.
Every add-on keeps its own (CONTRIBUTING.md rule 4: every background
thread subclasses workers._Worker) -- AIMatchWorker, PaymentSyncWorker
(30 Nov 2026: payment reminders handed to Prism's server), and
PaymentWhatsAppWorker (1 Dec 2026: is WhatsApp ready; send the reminder
message to Meta).
"""
from __future__ import annotations

from PySide6.QtCore import Signal

from addons.inquiry import ai_match
from workers import _Worker


class AIMatchWorker(_Worker):
    """One DeepSeek completion, matching a free-text inquiry against the
    rate list -- addons/inquiry/quotation.py's own _start_ai_match(). On
    its own thread for the same reason every network call in this app is:
    a quotation screen that freezes for several seconds while a mail is
    matched reads as broken, not as busy."""

    done = Signal(list, list)      # (requests, unmatched)
    failed = Signal(str)

    def __init__(self, api_key: str, inquiry_text: str, items: list):
        super().__init__()
        self.api_key = api_key
        self.inquiry_text = inquiry_text
        self.items = items

    def run(self):
        try:
            requests, unmatched = ai_match.match(
                self.api_key, self.inquiry_text, self.items)
            self.done.emit(requests, unmatched)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e))


class PaymentWhatsAppWorker(_Worker):
    """Ask Prism's server whether payment reminders can go on WhatsApp (email/payments/whatsapp), or send the reminder message to Meta
    for approval (email/payments/whatsapp_setup). Off the GUI thread: submitting uploads a sample QR to Meta first."""

    done = Signal(dict)            # ladder_wa.status(): {"numbers", "template", "public_url", "ready", "note"}
    failed = Signal(str, str)      # (message, reason)

    def __init__(self, route: str):
        super().__init__()
        self.route = route

    def run(self):
        import hosted_mail
        from addons.inquiry import payment_server as PS
        try:
            self.done.emit(dict(hosted_mail.call(PS.DOOR, self.route).get("whatsapp") or {}))
        except hosted_mail.HostedMailError as e:
            self.failed.emit(str(e), e.reason)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e), "error")


class PaymentSyncWorker(_Worker):
    """Hand the changed reminder ladders to Prism's server and read back what it did (payment_server.py). Off the GUI thread because
    connecting the mailbox makes the server try a login, which can take twenty seconds.

    `push` items may carry "files" (the statement, already read here as base64). The mailbox is connected only when there is none on
    the server yet or the sending account changed (`connect`), and once more if the server no longer knows it."""

    done = Signal(dict)            # {"mailbox_id", "ladders", "refused"}
    failed = Signal(str, str)      # (message, reason)

    def __init__(self, sender: dict, mailbox_id: str, connect: bool, push: list, keys: list):
        super().__init__()
        self.sender, self.mailbox_id, self.connect = dict(sender or {}), mailbox_id, connect
        self.push, self.keys = list(push), list(keys)

    def run(self):
        import hosted_mail
        from addons.inquiry import payment_server as PS
        try:
            mid = self.mailbox_id
            active = any(p.get("active") for p in self.push)
            if active and (self.connect or not mid):
                mid = str(hosted_mail.connect(PS.DOOR, self.sender).get("id") or "")
            refused = []
            for batch in PS.batches(self.push):
                try:
                    out = hosted_mail.call(PS.DOOR, "email/payments/sync", mailbox_id=mid, invoices=batch)
                except hosted_mail.HostedMailError as e:
                    if e.reason != "unknown_mailbox" or not active:
                        raise
                    mid = str(hosted_mail.connect(PS.DOOR, self.sender).get("id") or "")
                    out = hosted_mail.call(PS.DOOR, "email/payments/sync", mailbox_id=mid, invoices=batch)
                refused += list(out.get("refused") or [])
            ladders = []
            for keys in PS.batches(self.keys, 500):
                ladders += list(hosted_mail.call(PS.DOOR, "email/payments/list", keys=keys).get("ladders") or [])
            self.done.emit({"mailbox_id": mid, "ladders": ladders, "refused": refused})
        except hosted_mail.HostedMailError as e:
            self.failed.emit(str(e), e.reason)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e), "error")
