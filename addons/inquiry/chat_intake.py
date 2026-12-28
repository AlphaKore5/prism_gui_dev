"""
Inquiry — a WhatsApp enquiry becomes a row in the register

Pactle and Broadn take enquiries from WhatsApp as well as mail (competitor gap G1, docs/INQUIRY_COMPETITOR_GAP.md). The WhatsApp add-on is not imported (no add-on may import another): this asks for
the intent names.CHAT_ENQUIRIES through the registry and gets plain data back (addons/whatsapp/contract.py: recent conversations, and one conversation's messages). The OWNER picks which
conversations are enquiries (most WhatsApp chats are not), and only those become rows:

  · the row gets the next inquiry number, its own folder, the customer's name and number, what they first asked as "Product asked", and the date of their first message;
  · the whole conversation is written to the inquiry's history, so the quotation window finds product codes and quantities in it exactly as it does in a mail;
  · the conversation is remembered as "WA:<id>" in the register's "Source ref" column, so it is never added twice, and "Source" says WhatsApp.

Nothing is sent to the customer. Qt-free and engine-free.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime

SOURCE = "WhatsApp"
SOURCE_COLUMN = "Source"
REF_COLUMN = "Source ref"
SNIPPET = 120
NOTE_CHARS = 300
_GREETING = re.compile(r"^(hi|hello|hey|dear|good (morning|afternoon|evening)|namaste|thanks|thank you)\b", re.I)
# "need 40 enclosures", "200 nos": the count they want; not a size such as 40 mm.
_QUANTITY = re.compile(r"\b(?:need|require|want)\D{0,10}?(\d[\d,]*)\b(?!\s*(?:mm|cm|kg|mtr|inch|gauge|swg|x\b))|\b(\d[\d,]*)\s*(?:nos|pcs|pieces|units|sets)\b", re.I)
_DATES = ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d")


@dataclass
class Chat:
    ref: str
    name: str = ""
    phone: str = ""
    messages: list = field(default_factory=list)       # [{"direction", "text", "at"}] oldest first

    @property
    def inbound(self) -> list:
        return [m for m in self.messages if m.get("direction") == "in" and str(m.get("text") or "").strip()]

    @property
    def asked(self) -> str:
        """What they want, on one line: their first message with a number in it, else the first that is not a greeting, else the first.
        The opening message alone is usually "Hi, we saw your work" with the order two messages later."""
        texts = [" ".join(str(m["text"]).split()) for m in self.inbound]
        pick = (next((t for t in texts if any(ch.isdigit() for ch in t)), None)
                or next((t for t in texts if not _GREETING.match(t)), None) or (texts[0] if texts else ""))
        return pick[:SNIPPET]

    @property
    def quantity(self) -> str:
        found = _QUANTITY.search(self.asked)
        return (found.group(1) or found.group(2)).replace(",", "") if found else ""

    @property
    def first_at(self) -> datetime | None:
        return when((self.inbound or self.messages or [{}])[0].get("at"))


def when(text) -> datetime | None:
    text = str(text or "").strip()
    for fmt in _DATES:
        try:
            parsed = datetime.strptime(text.replace("Z", "+0000"), fmt)
        except ValueError:
            continue
        return parsed.replace(tzinfo=None)
    return None


def known_refs(rows: list) -> set:
    return {str(r.get(REF_COLUMN) or "").strip() for r in rows if str(r.get(REF_COLUMN) or "").strip()}


def token(ref: str) -> str:
    return f"WA:{ref}"


def is_added(ref: str, rows: list) -> bool:
    return token(ref) in known_refs(rows)


def row_of(chat: Chat, *, register, number: str, folder: str, today: date | None = None) -> dict:
    row = register.blank_row()
    at = chat.first_at or datetime.combine(today or date.today(), datetime.min.time())
    last_in = (chat.inbound or [{"text": ""}])[-1]["text"]
    row.update({
        "Inquiry no": number, "Date received": at.strftime("%d-%m-%Y"), "Time received": at.strftime("%H:%M") if chat.first_at else "",
        "Customer": chat.name or chat.phone or "WhatsApp customer", "Contact person": chat.name, "Phone": chat.phone,
        "Product asked": chat.asked, "Quantity": chat.quantity, "Status": register.NEW, "Folder": folder,
        "Notes": " · ".join(x for x in ("WhatsApp", " ".join(last_in.split())[:NOTE_CHARS]) if x),
        SOURCE_COLUMN: SOURCE, REF_COLUMN: token(chat.ref),
    })
    return row


def history_text(chat: Chat) -> str:
    lines = [f"WhatsApp conversation with {chat.name or chat.phone or 'a customer'}" + (f" ({chat.phone})" if chat.name and chat.phone else ""), ""]
    for m in chat.messages:
        lines.append(("Customer: " if m.get("direction") == "in" else "You: ") + " ".join(str(m.get("text") or "").split()))
    return "\n".join(lines)


def add_to_register(chats: list, rows: list, *, register, taken=(), root_folder: str = "", history=None, today: date | None = None) -> list:
    """Add each chat not already there, once, as a numbered row with its own folder (rows is extended in place); returns the rows added."""
    added, seen = [], known_refs(rows)
    for chat in chats:
        if not chat.ref or token(chat.ref) in seen:
            continue
        seen.add(token(chat.ref))
        number = register.next_number(rows, taken=taken)
        folder = os.path.join(root_folder, number.replace("/", "-")) if root_folder else ""
        row = row_of(chat, register=register, number=number, folder=folder, today=today)
        if folder:
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError:
                row["Folder"] = ""
        rows.append(row)
        added.append(row)
        if history is not None and row["Folder"]:
            try:
                history.append(row["Folder"], "WhatsApp enquiry", body=history_text(chat))
            except Exception:                           # noqa: BLE001
                pass
    return added
