"""What an add-on hands to the agent, as plain data."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Mapping


class Risk(Enum):
    """What happens in the outside world if the job runs."""

    READ = "read"           # looks at mail, files, Tally
    PREPARE = "prepare"     # drafts something nobody else sees
    SEND = "send"           # reaches another person
    SPEND = "spend"         # costs money or credits
    PUBLISH = "publish"     # anyone can see it
    COMMIT = "commit"       # accepts an order, writes into the books


# Reading and drafting change nothing outside Prism.
INWARD = frozenset({Risk.READ, Risk.PREPARE})
# These always need a yes. No setting can switch that off.
ALWAYS_ASK = frozenset({Risk.SPEND, Risk.PUBLISH, Risk.COMMIT})


class Mode(Enum):
    JUST_DO = "just_do"
    ASK_FIRST = "ask_first"


@dataclass(frozen=True)
class JobSpec:
    """One kind of work an add-on can do, e.g. "inquiry.send_quote"."""

    key: str
    label: str                      # what the owner reads on the rules screen
    risk: Risk
    needs: tuple[str, ...] = ()     # details that must be filled: ("company.bank",)
    always_ask: bool = False        # for a sending job that must never be automatic

    @property
    def may_be_automatic(self) -> bool:
        return not self.always_ask and self.risk not in ALWAYS_ASK


@dataclass(frozen=True)
class Action:
    """One concrete thing to do: this quote, to this person.

    `idempotency_key` names the thing itself, not the attempt: the same quote
    found twice has the same key, and the ledger lets it run once.
    """

    job: str
    idempotency_key: str
    summary: str                            # "Send Mehta Engineering their quote, ₹84,252"
    amount: Decimal | None = None
    recipients: tuple[str, ...] = ()
    facts_used: tuple[str, ...] = ()        # learned facts it relies on
    discount: bool = False
    payload: Mapping[str, object] = field(default_factory=dict)   # JSON-safe

    def __post_init__(self) -> None:
        for name in ("job", "idempotency_key", "summary"):
            if not getattr(self, name).strip():
                raise ValueError(f"an action needs a {name}")
        if self.amount is not None and not isinstance(self.amount, Decimal):
            raise TypeError("amount is money: give it as a Decimal")


@dataclass(frozen=True)
class Proposal:
    """Something ready to go and waiting for a yes: the action, and exactly
    what the owner is saying yes to."""

    action: Action
    page: str                 # which page of Prism Today it belongs on
    record: str               # the record it is about
    to: str
    subject: str
    body: str
    note: str = ""            # "The quotation PDF goes with it."


@dataclass(frozen=True)
class Arrived:
    """A file a customer sent, for whichever add-on can read it."""

    path: str
    record: str               # the enquiry it came with: "inquiry:INQ-7"
    who: str
    email: str = ""


@dataclass(frozen=True)
class Question:
    """Something Prism needs to be told, once."""

    key: str                  # "price:16mmflange", "company.gstin"
    text: str                 # "What do you charge for one 16 mm flange?"
    page: str                 # which page of Prism Today asks it
    records: tuple[str, ...] = ()   # what is waiting on the answer
    hint: str = ""            # "Last time you charged Rs. 480."
    suggestion: str = ""      # filled into the box, for the owner to keep or change


class Outcome(Enum):
    """How a run ended. UNSURE: it may or may not have left, so never retry it alone."""

    DONE = "done"
    FAILED = "failed"
    UNSURE = "unsure"


class NotSent(Exception):
    """Raised by a job that knows nothing left the computer, so it is safe to try again."""
