"""Who sends to whom, and with which version of the message (10-Dec-2026).

A campaign can go out from several connected addresses and with several
versions of the message (same meaning, different words). This file only
decides the split; it sends nothing and imports nothing but the stdlib, so it
is easy to test and the dialog stays thin.

* Addresses: "turns" (round-robin, after a shuffle of the list) or "random".
* Versions: every version gets used about equally, in random order.
* The daily number is the customer's choice, per address. Prism never
  refuses a number; above RISKY_PER_DAY it only warns.
"""
from __future__ import annotations

import math
import random
from typing import Optional, Sequence

TURNS = "turns"
RANDOM = "random"
MODES = (TURNS, RANDOM)

# Above this many cold mails a day from one address, Gmail and Outlook start
# to notice. A warning only -- the customer decides.
RISKY_PER_DAY = 50


def _rng(seed: Optional[int]) -> random.Random:
    return random.Random(seed)


def balanced(n: int, k: int, rng: random.Random) -> list[int]:
    """`n` picks out of `k` choices, each choice used floor(n/k) or ceil(n/k) times, in random order."""
    if k <= 0 or n <= 0:
        return []
    picks = [i % k for i in range(n)]
    rng.shuffle(picks)
    return picks


def assign(recipients: Sequence[dict], n_senders: int, n_versions: int = 1, mode: str = TURNS,
           seed: Optional[int] = None) -> list[tuple[int, int]]:
    """For each recipient, in order: (sender index, version index).

    "turns" spreads people evenly over the addresses (as even as the list
    allows); "random" draws an address for every person, so the counts wobble.
    Versions are always balanced and shuffled, independently of the address.
    """
    n = len(recipients)
    if n == 0 or n_senders <= 0:
        return []
    rng = _rng(seed)
    if mode == RANDOM:
        senders = [rng.randrange(n_senders) for _ in range(n)]
    else:
        senders = balanced(n, n_senders, rng)
    versions = balanced(n, max(1, n_versions), rng)
    return list(zip(senders, versions))


def groups(recipients: Sequence[dict], n_senders: int, n_versions: int = 1, mode: str = TURNS,
           seed: Optional[int] = None) -> dict[int, list[dict]]:
    """The recipients each address will send to. Each person carries `version` (its index) so the
    server, or the results table, knows which version they got. Every address appears, even with no one."""
    out: dict[int, list[dict]] = {i: [] for i in range(max(0, n_senders))}
    for person, (s, v) in zip(recipients, assign(recipients, n_senders, n_versions, mode, seed)):
        out[s].append({**person, "version": v})
    return out


def days_to_finish(counts: Sequence[int], per_day: Sequence[int]) -> int:
    """Working days until the slowest address is done. A per-day of 0 means no limit (one day)."""
    days = 0
    for n, cap in zip(counts, per_day):
        if n <= 0:
            continue
        days = max(days, 1 if not cap else math.ceil(n / cap))
    return days


def risky(per_day: int) -> bool:
    """True when one address is set above the safe-ish daily number (0 = no limit, which is risky too)."""
    return per_day == 0 or per_day > RISKY_PER_DAY
