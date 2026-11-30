"""Give the writer a sample spreadsheet whole.

A Prism Agent is a plain chat call: nothing is uploaded, so a spreadsheet
reaches it only as text. The engine's general digest is the first sheet's
profile and its first rows -- enough to route a task, not to follow a sample
BOQ. Found 30 Nov 2026: a four-sheet sample reached the model as six rows of
its summary sheet, so the part-by-part weights it was asked to follow were
never seen."""
from __future__ import annotations

import os

SHEET_EXTS = (".xlsx", ".xlsm", ".csv")
MOST_CHARS = 60_000             # all sample files together
REQUEST_CHARS = 100_000         # the whole prompt, kept under the server's limit
_CUT = "[more rows not shown]"


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        value = round(value, 4)
        if value.is_integer():
            value = int(value)
    return " ".join(str(value).split())


def _trim(lines: list[str], room: int) -> list[str]:
    kept, used = [], 0
    for line in lines:
        used += len(line) + 1
        if used > room:
            return kept + [_CUT]
        kept.append(line)
    return kept


def _workbook_sheets(path: str) -> list[tuple[str, list[str]]]:
    """Every sheet as lines of "a | b | c". A formula with no saved result is
    shown as the formula."""
    import openpyxl
    values = openpyxl.load_workbook(path, read_only=True, data_only=True)
    formulas = openpyxl.load_workbook(path, read_only=True, data_only=False)
    try:
        sheets = []
        for ws in values.worksheets:
            lines = []
            for shown, typed in zip(ws.iter_rows(values_only=True),
                                    formulas[ws.title].iter_rows(values_only=True)):
                cells = [_cell(v if v is not None else f) for v, f in zip(shown, typed)]
                while cells and not cells[-1]:
                    cells.pop()
                if cells:
                    lines.append(" | ".join(cells))
            sheets.append((ws.title, lines))
        return sheets
    finally:
        values.close()
        formulas.close()


def full_text(path: str, room: int = MOST_CHARS) -> tuple[str, bool]:
    """(text, was anything cut). Every sheet gets a share of the room, so a
    long first sheet cannot push the others out."""
    if path.lower().endswith(".csv"):
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            sheets = [("", [line.rstrip("\r\n") for line in f if line.strip()])]
    else:
        sheets = _workbook_sheets(path)
    sizes = [sum(len(line) + 1 for line in lines) for _name, lines in sheets]
    share = [0] * len(sheets)
    left = max(room, 0)
    # smallest first: what a small sheet does not need goes to the larger ones
    order = sorted(range(len(sheets)), key=sizes.__getitem__)
    for done, i in enumerate(order):
        share[i] = min(sizes[i], left // (len(order) - done))
        left -= share[i]
    parts, cut = [], False
    for (name, lines), size, space in zip(sheets, sizes, share):
        if size > space:
            lines, cut = _trim(lines, space), True
        title = [f"### Sheet: {name}"] if name else []
        parts.append("\n".join(title + lines))
    return "\n\n".join(parts), cut


def with_full_sheets(files: list[dict], prompt_chars: int = 0,
                     skip: str = "") -> list[dict]:
    """The same attachments, each spreadsheet carrying all of its rows as text.
    `skip` is Prism's own last deliverable, already in the prompt as the
    previous answer. A file that cannot be read keeps its digest."""
    skip = os.path.abspath(skip) if skip else ""
    wanted = [a for a in files
              if str(a.get("path", "")).lower().endswith(SHEET_EXTS)
              and os.path.abspath(a["path"]) != skip
              and os.path.isfile(a["path"])]
    room = min(MOST_CHARS, REQUEST_CHARS - prompt_chars)
    out = []
    left = len(wanted)
    for att in files:
        if att not in wanted or room <= 0:
            out.append(att)
            continue
        try:
            text, cut = full_text(att["path"], room // left)
        except Exception:                                       # noqa: BLE001
            out.append(att)
        else:
            out.append({**att, "text": text, "profile": "", "truncated": cut})
            room -= len(text)
        left -= 1
    return out
