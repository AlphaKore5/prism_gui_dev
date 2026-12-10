"""Several versions of one message: same meaning, different words (10-Dec-2026).

The owner writes (or Prism drafts) one message; Prism asks the AI for a few
re-wordings, each with its own subject line. Mail that is word-for-word the
same to hundreds of people is easy for spam filters to group; varied wording is
not. Every version must keep the facts: the numbers, links, e-mail addresses
and the {name}-style blanks. `changed_facts` finds a version that lost or
invented one, and the dialog leaves that version out.

Stdlib only. The question is one line plus the format, per the owner's rule
that Prism's prompts stay short.
"""
from __future__ import annotations

import re

DEFAULT_COUNT = 5
MAX_COUNT = 8

_MARK = "=== VERSION"


def question(subject: str, body: str, n: int = DEFAULT_COUNT) -> str:
    """What is asked of the AI: re-word this e-mail n times, keep every fact."""
    n = max(1, min(MAX_COUNT, int(n)))
    return (
        f"Rewrite this email {n} different ways for a cold-outreach send: same meaning, same offer, same facts, "
        "different wording and a different subject line each time. Keep every number, link, email address and "
        "{placeholder} exactly as written. Reply with only the versions, each in this form:\n"
        f"{_MARK} 1 ===\nSubject: ...\n\n<message>\n\n"
        f"--- The email ---\nSubject: {subject.strip()}\n\n{body.strip()}"
    )


_HEAD = re.compile(r"^\s*=+\s*VERSION\s*\d*\s*=*\s*$", re.I | re.M)
_SUBJECT = re.compile(r"^\s*\**\s*Subject\s*\**\s*:\s*(.+)$", re.I | re.M)


def parse(text: str) -> list[tuple[str, str]]:
    """[(subject, body)] from the AI's answer; parts without a subject or a body are dropped."""
    out: list[tuple[str, str]] = []
    for part in _HEAD.split(text or ""):
        m = _SUBJECT.search(part)
        if not m:
            continue
        subject = m.group(1).strip().strip("*").strip()
        body = part[m.end():].strip()
        body = re.sub(r"\n*---\s*$", "", body).strip()
        if subject and body:
            out.append((subject, body))
    return out


_URL = re.compile(r"https?://[^\s<>()\"']+|www\.[^\s<>()\"']+", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_BLANK = re.compile(r"\{[^{}\s]+\}")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def facts(text: str) -> set[str]:
    """The things a re-wording must not change: links, addresses, {blanks} and numbers."""
    text = text or ""
    found = {u.rstrip(".,;:!?") for u in _URL.findall(text)}
    found |= set(_EMAIL.findall(text))
    found |= set(_BLANK.findall(text))
    rest = _BLANK.sub(" ", _EMAIL.sub(" ", _URL.sub(" ", text)))
    found |= {n.replace(",", "") for n in _NUMBER.findall(rest)}
    return found


def changed_facts(original_subject: str, original_body: str, subject: str, body: str) -> dict:
    """{"missing": [...], "added": [...]} — facts of the original the version dropped, and new ones it made up."""
    want = facts(original_subject + "\n" + original_body)
    got = facts(subject + "\n" + body)
    return {"missing": sorted(want - got), "added": sorted(got - want)}


def usable(original_subject: str, original_body: str, found: list[tuple[str, str]]) -> list[dict]:
    """Each parsed version with its check: {"subject", "body", "ok", "missing", "added"}. Duplicates of the
    original or of each other are dropped."""
    seen = {(original_subject.strip().lower(), original_body.strip().lower())}
    out = []
    for subject, body in found:
        key = (subject.strip().lower(), body.strip().lower())
        if key in seen:
            continue
        seen.add(key)
        diff = changed_facts(original_subject, original_body, subject, body)
        out.append({"subject": subject, "body": body, "ok": not diff["missing"] and not diff["added"], **diff})
    return out
