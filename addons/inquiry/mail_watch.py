"""
Inquiry — notice new mail within a minute, instead of waiting for the timer

Setell and Kwantflow read the inbox as mail arrives; Prism checked on a timer the owner set (audit item A6, docs/INQUIRY_COMPETITOR_GAP.md). Real IMAP IDLE (a connection held
open for the server to push on) is the textbook way and is fragile on the cheap hosts these businesses use: servers drop it silently after minutes, firewalls cut it. This is the
dependable version: every minute (INTERVAL) it asks each mailbox one cheap question, "what is your next message number?" (IMAP STATUS, which does not open the folder, change any
flag or read any mail) and compares it with the last answer. A higher number means mail arrived, and the owner's normal check then runs: the same one the timer runs, so
nothing about reading, sorting or registering changes.

Careful with other people's servers: a mailbox that refused the password is left alone for the rest of the session (repeated wrong logins lock accounts), one that failed otherwise
is asked less and less often (1, 2, 4 … up to 10 minutes), and the first answer is only remembered, never acted on. The password is never in an error message. Qt-free.
"""
from __future__ import annotations

import imaplib
import re

INTERVAL = 60            # seconds between questions
BACKOFF_MAX = 600
TIMEOUT = 20


class WatchError(Exception):
    def __init__(self, message: str, auth: bool = False):
        super().__init__(message)
        self.auth = auth


def status(account: dict, timeout: int = TIMEOUT) -> tuple[int, int]:
    """(UIDVALIDITY, UIDNEXT) of the account's folder, by IMAP STATUS. Raises WatchError (auth=True when the password was refused)."""
    host, port = str(account.get("host") or "").strip(), int(account.get("port") or 993)
    folder = account.get("folder") or "INBOX"
    if not host:
        raise WatchError("no mail server set")
    conn = None
    try:
        if port == 143:
            conn = imaplib.IMAP4(host, port, timeout=timeout)
            conn.starttls()
        else:
            conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
        try:
            conn.login(account.get("address", ""), account.get("password", ""))
        except imaplib.IMAP4.error:
            raise WatchError("the mail server did not accept the password", auth=True) from None
        typ, data = conn.status(f'"{folder}"', "(UIDVALIDITY UIDNEXT)")
        if typ != "OK" or not data or not data[0]:
            raise WatchError("the server did not answer for that folder")
        text = data[0].decode("utf-8", "replace") if isinstance(data[0], bytes) else str(data[0])
        validity, nxt = re.search(r"UIDVALIDITY\s+(\d+)", text), re.search(r"UIDNEXT\s+(\d+)", text)
        if not validity or not nxt:
            raise WatchError("the server's answer was not understood")
        return int(validity.group(1)), int(nxt.group(1))
    except WatchError:
        raise
    except (imaplib.IMAP4.error, OSError, TimeoutError) as e:
        raise WatchError(f"could not reach the mail server ({type(e).__name__})") from None
    finally:
        if conn is not None:
            try:
                conn.logout()
            except Exception:                           # noqa: BLE001
                pass


class Watch:
    """What the watcher remembers between questions, per mailbox address."""

    def __init__(self):
        self.seen: dict = {}            # address → (uidvalidity, uidnext) as last answered
        self.failures: dict = {}        # address → consecutive failures
        self.retry_at: dict = {}        # address → earliest time (seconds on the caller's clock) to ask again
        self.refused: set = set()       # addresses whose password was refused: left alone

    def poll(self, accounts: list, now: float, ask=status) -> list:
        """Ask every mailbox that is due; returns the addresses that got new mail since the last answer (never on the first answer)."""
        new = []
        for account in accounts:
            address = (account.get("address") or "").strip().lower()
            if not address or address in self.refused or now < self.retry_at.get(address, 0):
                continue
            try:
                validity, nxt = ask(account)
            except WatchError as e:
                if e.auth:
                    self.refused.add(address)
                    continue
                self.failures[address] = self.failures.get(address, 0) + 1
                self.retry_at[address] = now + min(BACKOFF_MAX, INTERVAL * 2 ** (self.failures[address] - 1))
                continue
            self.failures.pop(address, None)
            self.retry_at.pop(address, None)
            before = self.seen.get(address)
            self.seen[address] = (validity, nxt)
            if before is not None and before[0] == validity and nxt > before[1]:
                new.append(address)
        return new
