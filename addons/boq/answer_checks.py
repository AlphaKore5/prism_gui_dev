"""Look at an answer before the person trusts it.

Found 30 Nov 2026: a job that asked for raw material in KG came back with
"TO CONFIRM" in every weight cell, was saved as a finished BOQ, and nothing
said so. These checks read the answer's own markdown tables; no AI call."""
from __future__ import annotations

import re

_ASKS = re.compile(r"\b(?:kg|kgs|kilograms?|weights?|raw\s+materials?)\b", re.I)
_WEIGHT_HEAD = re.compile(r"\b(?:wt|weight|kgs?)\b", re.I)
# A dash is left alone: it is how a line says "no weight applies here".
_EMPTY = re.compile(
    r"^(?:|\?+|tbc|tbd|to\s+(?:be\s+)?confirm(?:ed)?\b.*|.*\bnot\s+(?:stated|given|available)\b.*)$",
    re.I)
_REF = re.compile(r"\{([^{}]+)\}")


def asks_for_weight(text: str) -> bool:
    return bool(_ASKS.search(text or ""))


def _tables(answer: str):
    """Each markdown table as a list of rows of cells, header first."""
    rows: list[list[str]] = []
    for line in (answer or "").splitlines() + [""]:
        line = line.strip()
        if line.startswith("|"):
            cells = [c.strip().strip("*`").strip() for c in line.strip("|").split("|")]
            if not all(set(c) <= set("-: ") and "-" in c for c in cells):
                rows.append(cells)
        elif rows:
            yield rows
            rows = []


def _label(row: list[str]) -> str:
    return next((c for c in row[:3] if re.search(r"[A-Za-z]", c)), row[0] if row else "")


def weight_gaps(answer: str) -> tuple[list[str], bool]:
    """(the lines that have a weight cell with no weight, is there any weight
    column at all). A formula counts as empty when an input it uses has no
    number."""
    tables = list(_tables(answer))
    blank_inputs = set()
    for rows in tables:
        head = [h.lower() for h in rows[0]]
        if "name" in head and "value" in head:
            name, value = head.index("name"), head.index("value")
            blank_inputs |= {r[name] for r in rows[1:]
                             if len(r) > max(name, value) and not re.search(r"\d", r[value])}
    gaps, found = [], False
    for rows in tables:
        columns = [i for i, h in enumerate(rows[0]) if _WEIGHT_HEAD.search(h)]
        if not columns:
            continue
        found = True
        for row in rows[1:]:
            cells = [row[i] for i in columns if i < len(row)]
            if any(set(_REF.findall(c)) & blank_inputs if c.startswith("=")
                   else _EMPTY.match(c) for c in cells):
                gaps.append(_label(row))
    return gaps, found
