"""
Inquiry — remember how a customer's wording was matched to the rate list

QuotifAI says "every correction improves later matches" and Setell keeps a pricing memory; Conexiom learns from corrections (competitor gap G7,
docs/INQUIRY_COMPETITOR_GAP.md). Prism matched every mail from scratch: the same customer writing "SS Locker 8 comp" a month later was guessed at again,
and an AI that was wrong once could be wrong every time.

What is remembered is only a CODE: wording → the rate-list code the owner sent the quotation with. Never a price, never a quantity — the rate and
description are always read back out of today's rate list, so a changed price is picked up and a code that has left the list is simply not used.

  · when: the owner SENDS a quotation whose lines were matched by wording or by AI (the table already marked them "check this"), or whose item they picked
    from the list themselves in the single-item form. Nothing is learned from a quotation that is only previewed or abandoned.
  · scope: by customer address first, then for any customer ("" scope), so one buyer's shorthand does not have to be learned twice.
  · where: `match_memory.json` in the inquiry folder, an ordinary file that stays the owner's (like the register); delete it to forget everything.

Qt-free and engine-free; the dialog passes the rate-list rows and the engine's Match class in.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import date

FILENAME = "match_memory.json"
MAX_ENTRIES = 5000
WORDING_MAX = 160

_QTY = re.compile(
    r"(?:\bqty\.?\s*[:\-]?\s*\d[\d,]*(?:\.\d+)?\s*[a-z]*\b"
    r"|\b\d[\d,]*(?:\.\d+)?\s*(?:pcs?|pieces?|nos?|numbers?|units?|sets?|pairs?|kgs?|mtrs?|meters?|metres?)\b\.?"
    r"|\bx\s*\d[\d,]*\b|\b(?:quantity|qty)\b)", re.I)
# "SS Locker (4 Comp) :- 10": the quantity at the end of a line after a colon or dash.
_TRAILING_QTY = re.compile(r"\s*[:=\-\u2013\u2014]+\s*\d[\d,]*(?:\.\d+)?\s*(?:[a-z]{1,5}\.?)?\s*$")
_BULLET = re.compile(r"^\s*(?:\(?\d{1,3}[.)\]]\s+|[-*•]\s+)")


def wording_key(text: str) -> str:
    """The customer's words with the quantity taken out, lower case, one space between words. "40 pcs SS Locker (8 Comp)" and "ss locker 8 comp  x 12" are
    the same item; "spring 2 mm" and "spring 3 mm" are not (digits that are not a quantity stay)."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    text = _BULLET.sub("", first)
    text = _QTY.sub(" ", _TRAILING_QTY.sub(" ", text.lower()))
    text = re.sub(r"[^a-z0-9.\u0900-\u097f]+", " ", text)
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", text)
    return " ".join(text.split())[:WORDING_MAX]


def _path(folder: str) -> str:
    return os.path.join(folder, FILENAME)


def load(folder: str) -> dict:
    """{"scope|wording": {"code", "uses", "last", "source"}} — an unreadable or foreign file is an empty memory, never an error."""
    try:
        with open(_path(folder), encoding="utf-8") as f:
            data = json.load(f)
        entries = data.get("entries") if isinstance(data, dict) else None
        return {k: v for k, v in (entries or {}).items() if isinstance(v, dict) and v.get("code")}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(folder: str, entries: dict) -> None:
    os.makedirs(folder, exist_ok=True)
    if len(entries) > MAX_ENTRIES:                       # keep the most recently used
        keep = sorted(entries.items(), key=lambda kv: kv[1].get("last", ""), reverse=True)[:MAX_ENTRIES]
        entries = dict(keep)
    fd, tmp = tempfile.mkstemp(prefix=FILENAME + ".", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "entries": entries}, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, _path(folder))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _scopes(customer: str) -> list[str]:
    customer = str(customer or "").strip().lower()
    return [customer, ""] if customer else [""]


def recall(folder: str, text: str, customer: str = "", entries: dict | None = None) -> str:
    """The code this customer's wording was matched to before ("" when none): their own entry first, then anyone's."""
    wording = wording_key(text)
    if not wording or not folder:
        return ""
    entries = load(folder) if entries is None else entries
    for scope in _scopes(customer):
        hit = entries.get(f"{scope}|{wording}")
        if hit:
            return str(hit["code"])
    return ""


def remember(folder: str, text: str, code: str, customer: str = "", source: str = "sent", today: date | None = None) -> bool:
    """Keep `text → code` for this customer and for everyone. False when there is nothing worth keeping (no wording, no code, no folder)."""
    wording, code = wording_key(text), str(code or "").strip()
    if not wording or not code or not folder:
        return False
    entries = load(folder)
    stamp = (today or date.today()).isoformat()
    for scope in _scopes(customer):
        slot = entries.get(f"{scope}|{wording}") or {"uses": 0}
        entries[f"{scope}|{wording}"] = {"code": code, "uses": int(slot.get("uses", 0)) + 1, "last": stamp, "source": source}
    _save(folder, entries)
    return True


def forget(folder: str, text: str, customer: str = "") -> int:
    """Drop what is remembered for this wording (this customer's and the general one). Returns how many entries went."""
    wording = wording_key(text)
    entries = load(folder)
    gone = [k for k in (f"{scope}|{wording}" for scope in _scopes(customer)) if k in entries]
    for k in gone:
        entries.pop(k)
    if gone:
        _save(folder, entries)
    return len(gone)


def apply_to_requests(folder: str, requests: list, items: list, customer: str = "") -> int:
    """For each free-text request (wording or AI matched) whose wording was matched before, use that rate-list row and mark it `remembered` and
    confident. A code no longer on the list is ignored. Returns how many were changed."""
    if not folder or not requests:
        return 0
    entries = load(folder)
    if not entries:
        return 0
    by_code = {str(i.code).strip().lower(): i for i in items if getattr(i, "code", "")}
    changed = 0
    for req in requests:
        code = recall(folder, getattr(req, "evidence", "") or "", customer, entries)
        item = by_code.get(code.strip().lower()) if code else None
        if item is None:
            continue
        req.item = item
        req.match_confident = True
        req.remembered = True
        changed += 1
    return changed


def promote(matches: list, items: list, folder: str, text: str, customer: str, make_match):
    """The single-item form's suggestions with the remembered row first and confident (`make_match(item, score, matched)` is the engine's Match)."""
    code = recall(folder, text, customer)
    item = next((i for i in items if code and str(getattr(i, "code", "")).strip().lower() == code.strip().lower()), None)
    if item is None:
        return matches
    top = max([getattr(m, "score", 0) for m in matches] + [1.0])
    rest = [m for m in matches if m.item is not item]
    return [make_match(item, top * 2, ["an earlier quotation"])] + rest
