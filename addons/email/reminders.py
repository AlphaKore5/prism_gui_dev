"""Deadline reminders: who is to be mailed, when, and what has already gone.

The person keeps a list (name, email, deadline) and one fixed message. The day
after a deadline passes, that person is mailed once. This module is the list
and its rules; `reminder_workers.py` sends, `reminder_dialog.py` shows.

Everything is one JSON file, `reminders.json`, beside the sent log
(`~/Prism Email`). Two rules guard against the one thing that must not happen,
mailing somebody twice:

  - a person is written down as "sending" BEFORE the mail leaves. If Prism dies
    in between, they come back as "check" and are never retried by themselves.
  - a file that exists but cannot be read is never overwritten: it holds who
    has already been mailed.

Stdlib only.
"""
from __future__ import annotations

import csv
import datetime as _dt
import io
import json
import os
import re
import tempfile
import threading
import uuid

from addons.email import sent_log

FILE = "reminders.json"
MAX_ATTEMPTS = 3            # a refused address is tried this many times
RETRY_AFTER = 3600          # seconds between those tries

# What the deadline can be about. English keys; the window translates them.
ABOUT = ("Payment", "Document submission", "Order or delivery", "Renewal",
         "Something else")

# Person states. HANDING and SERVER are for sending from Prism's server: being
# handed over (or handed over with no answer yet: asked again, harmlessly), and
# waiting there for its day. `server_id` holds the reminder's key on the server.
WAITING, SENDING, SENT, FAILED, CHECK, HANDING, SERVER = (
    "waiting", "sending", "sent", "failed", "check", "handing", "server")
BUSY = (SENDING, HANDING)       # rows nobody may change right now

PLACEHOLDERS = ("name", "deadline", "days_late")

_EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun",
           "jul", "aug", "sep", "oct", "nov", "dec")
_LOCK = threading.RLock()


class StoreError(Exception):
    """reminders.json is there but cannot be read."""


# ── the file ──────────────────────────────────────────────────────────────

def path(cfg: dict) -> str:
    return os.path.join(sent_log.folder(cfg), FILE)


def default() -> dict:
    return {"version": 1, "on": False, "about": ABOUT[0], "details": "",
            "subject": "", "body": "", "sender": "", "people": [],
            # "pc" or "server"; and server sends still to be cancelled.
            "where": "pc", "cancel": [],
            "last_check": "", "last_error": ""}


def load(cfg: dict) -> dict:
    target = path(cfg)
    with _LOCK:
        if not os.path.exists(target):
            return default()
        try:
            with open(target, encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict) or not isinstance(raw.get("people", []), list):
                raise ValueError("not a reminder list")
        except (OSError, ValueError) as e:
            raise StoreError(f"{target}: {e}") from e
    data = default()
    data.update(raw)
    data["people"] = [p for p in data["people"] if isinstance(p, dict) and p.get("id")]
    return data


def update(cfg: dict, change) -> dict:
    """Load, apply `change(data)`, save. The only way the file is written, so
    the window and the sender never write over each other's work."""
    with _LOCK:
        data = load(cfg)
        change(data)
        folder = sent_log.folder(cfg)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".reminders-", suffix=".json", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path(cfg))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return data


# ── dates and addresses ───────────────────────────────────────────────────

def valid_email(text: str) -> bool:
    return bool(_EMAIL.fullmatch((text or "").strip()))


def parse_deadline(text: str) -> str:
    """"2026-12-05", "05/12/2026" (day first), "5 Dec 2026", "05-Dec-26" ->
    "2026-12-05". "" when it is not a date. A time after the date is ignored."""
    raw = (text or "").strip().lower().replace(",", " ")
    raw = re.sub(r"[ t]\d{1,2}:\d{2}(:\d{2})?.*$", "", raw).strip()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m:
        return _date(m.group(1), m.group(2), m.group(3))
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})", raw)
    if m:
        return _date(m.group(3), m.group(2), m.group(1))
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?[ -]+([a-z]{3,9})[ -]+(\d{4}|\d{2})", raw)
    if m:
        return _date(m.group(3), _month(m.group(2)), m.group(1))
    m = re.fullmatch(r"([a-z]{3,9})[ -]+(\d{1,2})(?:st|nd|rd|th)?[ -]+(\d{4})", raw)
    if m:
        return _date(m.group(3), _month(m.group(1)), m.group(2))
    return ""


def _month(word: str) -> int:
    key = word[:3]
    return _MONTHS.index(key) + 1 if key in _MONTHS else 0


def _date(year, month, day) -> str:
    year = int(year)
    if year < 100:
        year += 2000
    try:
        return _dt.date(year, int(month), int(day)).isoformat()
    except ValueError:
        return ""


def show_date(iso: str) -> str:
    """"2026-12-05" -> "05 Dec 2026": nobody can read it as the 12th of May."""
    try:
        d = _dt.date.fromisoformat(iso)
    except (ValueError, TypeError):
        return iso or ""
    return f"{d.day:02d} {_MONTHS[d.month - 1].title()} {d.year}"


# ── people ────────────────────────────────────────────────────────────────

def new_person(name: str, email: str, deadline_text: str) -> dict:
    iso = parse_deadline(deadline_text)
    return {"id": uuid.uuid4().hex, "name": (name or "").strip(),
            "email": (email or "").strip().lower(), "deadline": iso,
            "deadline_text": "" if iso else (deadline_text or "").strip(),
            "done": False, "state": WAITING, "sent_on": "", "attempts": 0,
            "last_try": 0, "error": ""}


def complete(person: dict) -> bool:
    return valid_email(person.get("email", "")) and bool(person.get("deadline"))


def add_people(data: dict, people: list) -> int:
    """Add the ones not already listed (same address and same deadline). One
    address with two deadlines is two reminders, and both are kept."""
    have = {(p["email"], p.get("deadline") or p.get("deadline_text", ""))
            for p in data["people"]}
    added = 0
    for p in people:
        key = (p["email"], p.get("deadline") or p.get("deadline_text", ""))
        if key in have:
            continue
        have.add(key)
        data["people"].append(p)
        added += 1
    return added


def find(data: dict, person_id: str) -> dict | None:
    return next((p for p in data["people"] if p["id"] == person_id), None)


def _fresh(person: dict) -> None:
    person.update(state=WAITING, sent_on="", attempts=0, last_try=0, error="",
                  server_id="", tag="")


def queue_cancel(data: dict, person: dict) -> None:
    """Remember that this person's send on the server has to be stopped."""
    entry = {"person": person["id"], "blast": person.get("server_id", "")}
    if entry["blast"] and entry not in data.setdefault("cancel", []):
        data["cancel"].append(entry)


def cancelling(data: dict, person_id: str) -> bool:
    return any(c.get("person") == person_id for c in data.get("cancel") or [])


def on_server(data: dict) -> bool:
    """Is there anything on Prism's server still to look after?"""
    return bool(data.get("cancel")) or any(
        p.get("state") in (HANDING, SERVER) for p in data["people"])


def edit_person(data: dict, person_id: str, field: str, value: str) -> bool:
    """Change a name, address or deadline. A new address or deadline is a new
    reminder, so what happened to the old one is cleared. Refused while that
    person's mail is on its way."""
    person = find(data, person_id)
    if person is None or person["state"] in BUSY:
        return False
    value = (value or "").strip()
    if field == "name":
        person["name"] = value
    elif field == "email":
        value = value.lower()
        if value != person["email"]:
            queue_cancel(data, person)
            person["email"] = value
            _fresh(person)
    elif field == "deadline":
        iso = parse_deadline(value)
        text = "" if iso else value
        if (iso, text) != (person.get("deadline", ""), person.get("deadline_text", "")):
            queue_cancel(data, person)
            person["deadline"], person["deadline_text"] = iso, text
            _fresh(person)
    else:
        return False
    return True


def set_done(data: dict, person_id: str, done: bool) -> None:
    person = find(data, person_id)
    if person is None:
        return
    person["done"] = bool(done)
    # HANDING too: a hand-over with no answer may be on the server, and a stop by key is harmless if it is not.
    if person.get("state") not in (SERVER, HANDING):
        return
    if done:
        queue_cancel(data, person)
    else:                           # ticked by mistake, not yet cancelled
        data["cancel"] = [c for c in data.get("cancel") or []
                          if c.get("blast") != person.get("server_id")]


def try_again(data: dict, person_ids) -> int:
    """Put failed or interrupted ones back in the queue, on the person's word."""
    n = 0
    for p in data["people"]:
        if p["id"] in person_ids and p["state"] in (FAILED, CHECK):
            _fresh(p)
            n += 1
    return n


def remove(data: dict, person_ids) -> None:
    for p in data["people"]:
        if p["id"] in person_ids and p["state"] in (SERVER, HANDING):
            queue_cancel(data, p)
    data["people"] = [p for p in data["people"]
                      if p["id"] not in person_ids or p["state"] == SENDING]


def recover_interrupted(data: dict) -> None:
    """Call only while holding the send lock: nothing can really be sending."""
    for p in data["people"]:
        if p["state"] == SENDING:
            p["state"] = CHECK
            p["error"] = ""


# ── who is due ────────────────────────────────────────────────────────────

def days_late(person: dict, today: _dt.date) -> int:
    try:
        return (today - _dt.date.fromisoformat(person.get("deadline", ""))).days
    except (ValueError, TypeError):
        return 0


def is_due(person: dict, today: _dt.date, now: float) -> bool:
    """The deadline day itself is still in time; the day after is late."""
    if person.get("done") or not complete(person) or days_late(person, today) < 1:
        return False
    if person.get("state") == WAITING:
        return True
    return (person.get("state") == FAILED
            and person.get("attempts", 0) < MAX_ATTEMPTS
            and now - person.get("last_try", 0) >= RETRY_AFTER)


def due(data: dict, today: _dt.date, now: float) -> list:
    return [p for p in data["people"] if is_due(p, today, now)]


# ── the message ───────────────────────────────────────────────────────────

def message_problems(subject: str, body: str) -> list:
    """[(code, detail)] — what stops this message being switched on."""
    problems = []
    if not (subject or "").strip():
        problems.append(("no_subject", ""))
    if not (body or "").strip():
        problems.append(("no_body", ""))
    text = f"{subject or ''}\n{body or ''}"
    for word in re.findall(r"\{([^{}\n]*)\}", text):
        if word not in PLACEHOLDERS:
            problems.append(("unknown", "{%s}" % word))
    for gap in re.findall(r"\[[^\[\]\n]{2,60}\]", text):
        problems.append(("blank", gap))
    return list(dict.fromkeys(problems))


def render(text: str, person: dict, today: _dt.date) -> str:
    """Fill the deadline and the days late. {name} is left for the mailer,
    which fills it for every email Prism sends."""
    return ((text or "")
            .replace("{deadline}", show_date(person.get("deadline", "")))
            .replace("{days_late}", str(days_late(person, today))))


def ai_prompt(about: str, details: str) -> str:
    return (
        "Write ONE reminder email that is sent automatically to a person whose "
        f"deadline has passed. The deadline is about: {about}. What the email "
        f"is and why it is being sent: {details.strip()}\n"
        "Reply with NOTHING except the email, in EXACTLY this format:\n\n"
        "TITLE: <one subject line>\n"
        "BODY:\n"
        "<the full email body>\n\n"
        "Rules: polite and short. The same text goes to everyone, so use only "
        "these placeholders, written exactly like this: {name} (the reader), "
        "{deadline} (the date that passed), {days_late} (days since then). "
        "No square-bracket blanks. Do not invent amounts, invoice numbers, "
        "penalties, names or contact details. Allow that they may already "
        "have acted. Sign off with 'Regards' only."
    )


# ── bringing in a spreadsheet ─────────────────────────────────────────────

_NAME_HEADERS = ("name", "full name", "customer", "customer name", "party",
                 "party name", "client", "contact")
_DATE_HEADERS = ("deadline", "due date", "due", "due on", "payment date",
                 "last date", "date")


def read_csv(file_path: str) -> tuple[list, int]:
    """(people, rows skipped for having no address). A row whose date cannot be
    read is brought in with the text as it was, to be fixed in the table."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            with open(file_path, encoding=encoding, newline="") as f:
                sample = f.read()
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("this file is not a text CSV")
    first_line = sample.split("\n", 1)[0]
    delimiter = max((",", ";", "\t"), key=first_line.count)
    rows = [[c.strip() for c in r]
            for r in csv.reader(io.StringIO(sample), delimiter=delimiter)
            if any(c.strip() for c in r)]
    if not rows:
        return [], 0
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]

    def column_with(test):
        hits = [sum(1 for r in rows if test(r[i])) for i in range(width)]
        return hits.index(max(hits)) if max(hits) else None

    email_col = column_with(_EMAIL.search)
    if email_col is None:
        return [], len(rows)
    has_header = not _EMAIL.search(rows[0][email_col])
    header = [c.lower() for c in rows[0]] if has_header else []
    data = rows[1:] if has_header else rows

    def named(wanted):
        return next((header.index(h) for h in wanted if h in header), None)

    date_col = named(_DATE_HEADERS)
    if date_col is None:
        date_col = column_with(parse_deadline)
    name_col = named(_NAME_HEADERS)
    if name_col is None:
        for i in range(width):
            words = sum(1 for r in data if re.fullmatch(r"[^\d@]+", r[i] or "0"))
            if i not in (email_col, date_col) and data and words * 2 >= len(data):
                name_col = i
                break

    people, skipped = [], 0
    for r in data:
        found = _EMAIL.search(r[email_col])
        if not found:
            skipped += 1
            continue
        people.append(new_person(
            r[name_col] if name_col is not None else "", found.group(0),
            r[date_col] if date_col is not None else ""))
    return people, skipped
