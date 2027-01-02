"""Telling Prism's licence server how this customer's numbers look, so the people who run Prism can see every client on one console screen.

What leaves the computer is report_kit.for_the_licence_server: headline figures with how they moved, a chart of counts by day and plain-words
notes. No table, so no campaign, team member, mailbox, subject, contact or deal name. It goes over the same seat-checked channel as every other
call to the licence server (licensing.client), on a worker thread, and failing to send is never shown to the customer: the numbers are theirs first.
It follows the same on/off choice as Pulse (Settings), and a developer's source checkout never sends.
"""
from __future__ import annotations

import time

import report_kit as RK

ROUTE = "/v1/analytics/snapshot"
MIN_GAP = 3600                      # one report per range per hour is plenty; the screen may be reloaded many times
_last: dict = {}


def due(days: int, now: float = None) -> bool:
    return (now if now is not None else time.monotonic()) - _last.get(days, -MIN_GAP - 1) >= MIN_GAP


def mark(days: int) -> None:
    """A report for this range was just handed to the sender (sent or not): the next is an hour away, so being offline does not mean trying on every reload."""
    _last[int(days)] = time.monotonic()


def payload(days: int, items: list) -> dict:
    """The body to send for [(service, section)]: only services that were read (ok or empty) or genuinely failed to read. A service the licence does not
    include is not reported: that is a plan fact the server already knows."""
    return {"days": int(days), "sections": [RK.for_the_licence_server(service, section) for service, section in items]}


def send(days: int, items: list) -> bool:
    """Send one report. True when the server took it. Never raises: no licence, no network or an older server all just mean 'not now'."""
    if not items:
        return False
    try:
        import app_meta
        import licensing
        import pulse
        if not pulse.active():                                     # the customer's own on/off choice in Settings, and never a developer's checkout
            return False
        from licensing.client import call
        state = licensing.state()
        if not state.license_id:
            return False
        body = {"license_id": state.license_id, "device_fp": licensing.device_fingerprint(), "app_version": app_meta.VERSION, **payload(days, items)}
        call(ROUTE, body, app_version=app_meta.VERSION, timeout=15, retries=1)
    except Exception:                                              # noqa: BLE001 — best effort, and the customer is told nothing
        return False
    return True
