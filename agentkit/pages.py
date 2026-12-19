"""What an add-on shows on Prism Today, as plain data.

An add-on describes its page and its records; one set of widgets draws them all
(widgets/today_panel.py). An add-on declares where to find this in its manifest:

    agent="addons.inquiry.agent:AGENT"

and the object there has:

    pages                           a tuple of PageSpec
    page(cfg, key, today) -> Page
    records(cfg, today) -> list of Record
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PageSpec:
    key: str                          # "quotes"
    name: str                         # "Quotes and enquiries"
    short: str                        # "Quotes": the button on Home
    words: tuple[str, ...] = ()       # typing one of these opens the page


@dataclass(frozen=True)
class Step:
    """One thing to set up on the first day. Done or not is read, never ticked."""

    key: str
    title: str
    why: str
    done: bool
    where: str                        # an add-on's key, "know" or "files"


@dataclass(frozen=True)
class Figure:
    label: str
    value: str


@dataclass(frozen=True)
class Line:
    left: str
    right: str = ""
    record: str = ""                  # the id of the record it opens, if any


@dataclass(frozen=True)
class Page:
    title: str
    does: str = ""
    needs: tuple[Line, ...] = ()      # waiting for the owner
    figures: tuple[Figure, ...] = ()
    table_title: str = ""
    rows: tuple[Line, ...] = ()
    done: tuple[Line, ...] = ()       # what has been sent: text, when
    problem: str = ""                 # why there is nothing to show, in words


@dataclass(frozen=True)
class Record:
    id: str                           # "inquiry:INQ-7", "invoice:ab12"
    kind: str                         # "Enquiry", "Bill"
    title: str
    subtitle: str = ""
    facts: tuple[tuple[str, str], ...] = ()
    links: tuple[str, ...] = field(default=())
    extra: str = ""                   # more to search in, not shown
    who: str = ""                     # the customer, for finding their files
    file: str = ""                    # a sheet Prism made, to open from the record
    dismiss: bool = False             # the owner may say "done with this"


def plain(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def search(records: list[Record], query: str, limit: int = 8) -> list[Record]:
    """Records in which every word typed appears. Spaces, dashes and slashes do
    not matter, so "inq7" finds INQ-7. A hit in the title comes first."""
    words = [w for w in (plain(w) for w in query.split()) if w]
    if not words:
        return []
    found = []
    for record in records:
        title = plain(record.title + " " + record.id.split(":", 1)[-1])
        everything = title + plain(" ".join(
            [record.kind, record.subtitle, record.extra] + [value for _label, value in record.facts]))
        if all(w in everything for w in words):
            found.append((0 if all(w in title for w in words) else 1, record))
    found.sort(key=lambda pair: pair[0])
    return [record for _rank, record in found[:limit]]
