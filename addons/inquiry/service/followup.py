"""Chasing a quiet quotation: who is due, what to write, and what to write down."""
from __future__ import annotations

import core_bridge as CB
import i18n

# What each kind of mail is called in the inquiry's own history file.
_SENT_EVENTS = {
    "quotation": "Quotation sent",
    "revised": "Revised quotation sent",
    "reminder": "Reminder sent",
    "winback": "Win-back mail sent",
    "payment": "Payment reminder sent",
}


def due_rows(settings: dict, rows: list) -> list:
    """The quotations that have been quiet long enough to chase."""
    return list(CB.get_register().awaiting_followup(
        rows,
        after_days=int(settings.get("followup_days", 2) or 2),
        max_reminders=int(settings.get("max_reminders", 3) or 3)))


def next_due(settings: dict, due: list) -> dict | None:
    """The one to chase unattended now, if the owner has switched that on.

    One at a time, never a batch: three reminders leaving in the same second,
    to three customers who talk to each other, reads as a machine.
    """
    if not settings.get("auto_followup"):
        return None
    return next((r for r in due if r.get("Email")), None)


def reminder_words(settings: dict, row: dict) -> tuple[str, str]:
    """Subject and body for the next reminder on this row.

    The attempt number changes the wording. Three identical nudges in six
    days is not persistence, it is a mail merge, and the customer can
    tell — so the first is a light touch and the third asks straight out
    whether to close the file.
    """
    try:
        sent = int(str(row.get("Reminders sent") or "0").strip() or 0)
    except ValueError:
        sent = 0
    attempt = sent + 1
    signature = settings.get("signature", "") or settings.get("company", "")
    subject = (i18n.t("Reminder: our quotation {no}")
               .replace("{no}", row.get("Quotation no", "")))
    openers = {
        1: i18n.t("We sent you our quotation {no} on {when}. Just making "
                  "sure it reached you."),
        2: i18n.t("Following up on our quotation {no} of {when}. If any "
                  "part of it does not suit, we are glad to revise it."),
        3: i18n.t("This is our last note about quotation {no} of {when}. "
                  "Would you like us to keep this enquiry open, or close "
                  "it for now? Either is perfectly all right."),
    }
    opener = openers.get(attempt, openers[3])
    body = (i18n.t("Dear Sir,\n\n{opener}\n\nRegards,\n{signature}")
            .replace("{opener}", opener
                     .replace("{no}", row.get("Quotation no", ""))
                     .replace("{when}", row.get("Quotation date", "")))
            .replace("{signature}", signature))
    return subject, body


def nudge_words(settings: dict, row: dict) -> tuple[str, str]:
    """The draft shown when the owner presses "Send a reminder" themselves."""
    subject = (i18n.t("Reminder: our quotation {no}")
               .replace("{no}", row.get("Quotation no", "")))
    body = (i18n.t(
        "Dear Sir,\n\nWe sent you our quotation {no} on {when} and have "
        "not yet heard back. Please let us know if you need anything "
        "clarified, or if the requirement has changed.\n\n"
        "Regards,\n{signature}")
        .replace("{no}", row.get("Quotation no", ""))
        .replace("{when}", row.get("Quotation date", ""))
        .replace("{signature}", settings.get("signature", "")
                 or settings.get("company", "")))
    return subject, body


def count_reminder(register_rows: list, row: dict) -> dict:
    """Count a reminder that really went, against the row in the register that
    will be saved, not a copy a list on screen is holding. The caller saves."""
    register = CB.get_register()
    target = register.find(register_rows, row.get("Inquiry no", "")) or row
    register.note_reminder(target)
    return target


def log_sent(root: str, kind: str, row: dict, subject: str, body: str = "") -> None:
    """Write one line to worklist/sent.json — the readable history the
    "Sent so far" line and the reminder column are drawn from — and, with
    the actual mail text, one entry to this inquiry's own history.txt.
    The register's own "Reminders sent" count stays the engine's
    schedule; this is written in the same breath so the two cannot
    disagree. A failure writing the worklist must never undo a send that
    already happened, so it is swallowed rather than raised."""
    if root:
        try:
            CB.get_worklist().log_sent(
                root, kind, to=row.get("Email", ""), subject=subject,
                inquiry_no=row.get("Inquiry no", ""),
                quotation_no=row.get("Quotation no", ""))
        except Exception:           # noqa: BLE001 — see docstring
            pass
    inquiry_folder = row.get("Folder") or root
    if inquiry_folder and body:
        CB.get_history().append(
            inquiry_folder, i18n.t(_SENT_EVENTS.get(kind, "Mail sent")),
            who=row.get("Email", ""), subject=subject, body=body)
