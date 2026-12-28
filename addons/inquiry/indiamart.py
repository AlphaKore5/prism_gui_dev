"""
Inquiry — IndiaMART leads pulled straight into the register

Pactle, Broadn and IndiaMART's own CRM partners pull enquiries by API instead of waiting for the notification mail (competitor gap G1,
docs/INQUIRY_COMPETITOR_GAP.md). IndiaMART's "Lead Manager Pull API" (help.indiamart.com/knowledge-base/lms-crm-integration-v2, read 23-Dec-2026):

  GET https://mapi.indiamart.com/wservce/crm/crmListing/v2/?glusr_crm_key=<key>&start_time=01-Jan-202209:00:00&end_time=06-Jan-202213:00:00

  · the owner makes the key in their own IndiaMART seller account (Lead Manager → Import/Export Leads → Pull API; a paid account); it stops working if unused for 7 days;
  · at most a 7-day window; at most one call every 5 minutes (CODE 429), more than 5 a minute blocks the key for 15 minutes;
  · each lead has a UNIQUE_QUERY_ID (used here so a lead is never added twice), QUERY_TYPE (W direct enquiry, B buy-lead, P phone call, BIZ catalogue view,
    WA WhatsApp enquiry), QUERY_TIME, SENDER_NAME ("IndiaMART Buyer" when unknown), SENDER_MOBILE and/or SENDER_EMAIL, SENDER_COUNTRY_ISO; the rest is optional;
  · data older than 365 days, tenders, replies and call attempts are not in it.

This module is the whole of it, Qt-free: build the window, call, read the answer, turn leads into register rows. Nothing here was run against IndiaMART live
(it needs the owner's key); the tests use the documented answer shapes. The key is the owner's secret: never logged, never in an error message.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

URL = "https://mapi.indiamart.com/wservce/crm/crmListing/v2/"
MAX_WINDOW_DAYS = 7
MIN_GAP_SECONDS = 5 * 60 + 30            # IndiaMART says one call per 5 minutes; half a minute spare
FIRST_PULL_DAYS = 7                      # the first pull reaches back a week (the most one call allows)
TIMEOUT = 40
SOURCE_COLUMN = "Source"
REF_COLUMN = "Source ref"

TYPES = {"W": "Direct enquiry", "B": "Buy-lead", "P": "Phone call", "BIZ": "Catalogue view", "WA": "WhatsApp enquiry"}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_TIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d-%b-%Y", "%Y-%m-%d")


class IndiaMartError(Exception):
    """Always says what to do next; never contains the key."""


@dataclass
class Lead:
    ref: str
    kind: str = ""
    time: datetime | None = None
    name: str = ""
    mobile: str = ""
    email: str = ""
    company: str = ""
    city: str = ""
    state: str = ""
    country: str = ""
    product: str = ""
    message: str = ""
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def kind_label(self) -> str:
        return TYPES.get(self.kind, self.kind or "Enquiry")


@dataclass
class Pull:
    leads: list
    total: int = 0


def stamp(when: datetime) -> str:
    """01-Jan-202209:00:00 — IndiaMART's own format, day-month-year then the time with no space (as in their examples)."""
    return f"{when.day:02d}-{_MONTHS[when.month - 1]}-{when.year}{when:%H:%M:%S}"


def window(now: datetime, last: datetime | None) -> tuple[datetime, datetime]:
    """From where the last pull got to (a week back the first time, never more than a week) up to now."""
    floor = now - timedelta(days=MAX_WINDOW_DAYS)
    start = floor if last is None or last < floor else last
    return start, now


def due(now: datetime, last_call: datetime | None) -> bool:
    return last_call is None or (now - last_call).total_seconds() >= MIN_GAP_SECONDS


def build_url(key: str, start: datetime, end: datetime) -> str:
    q = urllib.parse.quote
    return f"{URL}?glusr_crm_key={q(key, safe='')}&start_time={q(stamp(start), safe=':')}&end_time={q(stamp(end), safe=':')}"


def _when(text) -> datetime | None:
    text = str(text or "").strip()
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def lead_of(item: dict) -> Lead | None:
    """One answer row → Lead. A row with no UNIQUE_QUERY_ID cannot be kept without risking doubles, so it is dropped."""
    if not isinstance(item, dict):
        return None
    ref = _clean(item.get("UNIQUE_QUERY_ID"))
    if not ref:
        return None
    name = _clean(item.get("SENDER_NAME"))
    return Lead(ref=ref, kind=_clean(item.get("QUERY_TYPE")).upper(), time=_when(item.get("QUERY_TIME")),
                name="" if name.lower() == "indiamart buyer" else name,
                mobile=_clean(item.get("SENDER_MOBILE")), email=_clean(item.get("SENDER_EMAIL")).lower(),
                company=_clean(item.get("SENDER_COMPANY")), city=_clean(item.get("SENDER_CITY")), state=_clean(item.get("SENDER_STATE")),
                country=_clean(item.get("SENDER_COUNTRY_ISO")), product=_clean(item.get("QUERY_PRODUCT_NAME")),
                message=str(item.get("QUERY_MESSAGE") or "").strip(), raw=item)


def read_answer(payload) -> Pull:
    """IndiaMART's JSON → Pull, or an IndiaMartError that says what to do. 200 with an empty list is a normal "nothing new"."""
    if not isinstance(payload, dict):
        raise IndiaMartError("IndiaMART answered with something Prism could not read. Try again in a few minutes.")
    code = payload.get("CODE")
    if code == 429:
        raise IndiaMartError("IndiaMART allows one pull every 5 minutes. Prism will try again after the next mail check.")
    if code == 401:
        raise IndiaMartError("IndiaMART did not accept the key. Make a new one in your IndiaMART seller account "
                             "(Lead Manager → Import/Export Leads → Pull API) and paste it in again.")
    if payload.get("STATUS") == "FAILURE" or (code not in (None, 200)):
        message = _clean(payload.get("MESSAGE")) or "no reason given"
        raise IndiaMartError(f"IndiaMART refused the request: {message}")
    leads = [lead for lead in (lead_of(i) for i in (payload.get("RESPONSE") or [])) if lead is not None]
    return Pull(leads, int(payload.get("TOTAL_RECORDS") or len(leads)))


def fetch(key: str, start: datetime, end: datetime, opener=urllib.request.urlopen) -> Pull:
    key = (key or "").strip()
    if not key:
        raise IndiaMartError("Paste your IndiaMART Pull API key first.")
    try:
        with opener(urllib.request.Request(build_url(key, start, end), headers={"User-Agent": "Prism"}), timeout=TIMEOUT) as answer:
            body = answer.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise IndiaMartError(f"IndiaMART answered {e.code}. Try again in a few minutes.") from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        raise IndiaMartError(f"Could not reach IndiaMART ({type(reason).__name__}). Check the internet connection.") from None
    try:
        payload = json.loads(body)
    except ValueError:
        raise IndiaMartError("IndiaMART answered with something Prism could not read. Try again in a few minutes.") from None
    return read_answer(payload)


def known_refs(rows: list) -> set:
    return {str(r.get(REF_COLUMN) or "").strip() for r in rows if str(r.get(REF_COLUMN) or "").strip()}


def new_leads(leads: list, rows: list) -> list:
    """The leads not already in the register, each once (by UNIQUE_QUERY_ID)."""
    seen, out = known_refs(rows), []
    for lead in leads:
        token = f"IM:{lead.ref}"
        if token not in seen:
            seen.add(token)
            out.append(lead)
    return out


def row_of(lead: Lead, *, register, number: str, folder: str, today: date | None = None) -> dict:
    """A register row for a lead. The enquiry's own words go to the inquiry folder's history (the quotation window reads codes from there), a short form to Notes."""
    row = register.blank_row()
    when = lead.time or datetime.combine(today or date.today(), datetime.min.time())
    where = ", ".join(x for x in (lead.city, lead.state) if x)
    product = lead.product or (lead.message.splitlines()[0][:120] if lead.message else "")
    row.update({
        "Inquiry no": number, "Date received": when.strftime("%d-%m-%Y"), "Time received": when.strftime("%H:%M") if lead.time else "",
        "Customer": lead.company or lead.name or lead.email or lead.mobile, "Contact person": lead.name,
        "Email": lead.email, "Phone": lead.mobile, "Product asked": product, "Status": register.NEW, "Folder": folder,
        "Notes": " · ".join(x for x in (f"IndiaMART {lead.kind_label}", where, lead.message[:300].replace("\n", " ")) if x),
        SOURCE_COLUMN: f"IndiaMART · {lead.kind_label}", REF_COLUMN: f"IM:{lead.ref}",
    })
    return row


def history_text(lead: Lead) -> str:
    bits = [f"IndiaMART {lead.kind_label}"]
    for label, value in (("From", lead.name or lead.company), ("Company", lead.company), ("Phone", lead.mobile), ("Email", lead.email),
                         ("Where", ", ".join(x for x in (lead.city, lead.state, lead.country) if x)), ("Product", lead.product)):
        if value:
            bits.append(f"{label}: {value}")
    if lead.message:
        bits += ["", lead.message]
    return "\n".join(bits)


def add_to_register(pull_leads: list, rows: list, *, register, taken=(), root_folder: str = "", history=None, today: date | None = None) -> list:
    """Add each new lead to `rows` (in place) as a numbered row with its own inquiry folder; returns the rows added. `history.append(folder, event, body=)` is
    the engine's log writer (optional)."""
    added = []
    for lead in new_leads(pull_leads, rows):
        number = register.next_number(rows, taken=taken)
        folder = os.path.join(root_folder, number.replace("/", "-")) if root_folder else ""
        row = row_of(lead, register=register, number=number, folder=folder, today=today)
        if folder:
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError:
                row["Folder"] = ""
        rows.append(row)
        added.append(row)
        if history is not None and row["Folder"]:
            try:
                history.append(row["Folder"], f"IndiaMART {lead.kind_label}", body=history_text(lead))
            except Exception:                           # noqa: BLE001
                pass
    return added
