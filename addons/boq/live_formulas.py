"""Turn the writer's typed-in figures into live Excel formulas -- safely.

The AI writes the whole BOQ; how it reads a drawing is not touched. Afterwards
Prism looks at the finished workbook and replaces a number with a formula ONLY
when that formula gives the number already there (to the decimals shown), so no
figure on the sheet ever changes. Where a line total, a sum or a written-out
calculation does NOT give the figure shown, the figure is left as it is, marked,
and listed on a "Formula check" sheet for the person to decide.

Nothing here knows a product or an industry: it works from column headings,
the arithmetic between cells, and total rows. General jobs only (dialog.py)."""
from __future__ import annotations

import re

CHECK_SHEET = "Formula check"
_DENSITIES = (7930, 8000, 7850, 2700)       # kg/m3, tried against the figure shown
_PERCENTS = (0.0, 0.02, 0.03, 0.05, 0.07, 0.08, 0.1, 0.12, 0.15, 0.2)
_ROLES = (
    # the first that fits a heading; the order matters
    ("per_unit_total", r"(total|wt|weight).*per unit"),
    ("all_total", r"(total|wt|weight).*all units"),
    ("each", r"(wt|weight|kg)\s*(/|per)\s*(pc|piece|no)\b|(wt|weight|kg)\b.*\beach\b|unit weight|unit wt"),
    ("gross", r"gross|to order"),
    ("net", r"^net(?!.*\b(qty|quantity|area|length)\b)"),
    ("total", r"total.*(wt|weight|kg)|(wt|weight).*total"),
    ("waste", r"wastage|waste"),
    ("qty_all", r"(qty|quantity|nos).*(all|total)|total (qty|quantity)"),
    ("qty", r"^(qty|quantity|nos)\b|\bqty\b"),
    ("cut_l", r"cut\s*l"),
    ("cut_w", r"cut\s*w"),
    ("fin_l", r"finished\s*l"),
    ("fin_w", r"finished\s*w"),
    ("thk", r"^thk|thickness"),
)
_HEADINGISH = re.compile(r"\b(sr|sl|item|description|part|material|qty|quantity|wt|weight|kg|cut|"
                         r"finished|net|gross|total|thk|thickness)\b", re.I)
_SUM_ROW = re.compile(r"\b(grand\s+|sub[- ]?)?total\b", re.I)
_EXPRESSION = re.compile(r"^\s*([\d.\s()+\-*/×x−]+?)\s*(?:=|≈)\s*([\d,]*\.?\d+)\s*(?:kg)?\s*$")
# "=1070*550/1000000": a calculation left as text, with no result beside it
_BARE = re.compile(r"^\s*=\s*([\d.\s()+\-*/×x−]+?)\s*$")


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _decimals(value: float) -> int:
    text = repr(round(float(value), 6))
    return 0 if text.endswith(".0") else len(text.split(".")[1])


def _rounding(value: float, times: float = 1.0) -> float:
    """How far `times` figures rounded like this one can drift."""
    return abs(times) * 0.5 * 10 ** -_decimals(value) + 1e-9


def _same(result: float, shown: float) -> bool:
    """Does the formula give the figure shown, to the places shown?"""
    places = _decimals(shown)
    return abs(result - shown) <= min(0.5 * 10 ** -places, 0.05) + 1e-9


def _roles(headings: dict) -> dict:
    """{what a column holds: its number}. A column has one meaning."""
    found: dict[str, int] = {}
    for column, text in headings.items():
        clean = " ".join(str(text).lower().split())
        for role, pattern in _ROLES:
            if role not in found and column not in found.values() and re.search(pattern, clean):
                found[role] = column
                break
    return found


def _is_heading(values: list) -> bool:
    texts = [v for v in values if isinstance(v, str) and v.strip()]
    if any(_number(v) is not None for v in values):
        return False
    hits = sum(bool(_HEADINGISH.search(t)) for t in texts)
    # a two-column table ("Part | Net wt (kg)") counts when it names a weight
    return ((len(texts) >= 3 and hits >= 2)
            or (len(texts) == 2 and any(re.search(r"\b(wt|weight|kg)\b", t, re.I) for t in texts)))


_SWG_MM = {10: 3.251, 11: 2.946, 12: 2.642, 13: 2.337, 14: 2.032, 16: 1.626, 18: 1.219,
           19: 1.016, 20: 0.914, 22: 0.711, 24: 0.559, 26: 0.457}
MISMATCH = 0.03          # a weight further than this from its own size is doubted


def _tables(ws):
    """(heading row number, {column: heading}, [data row numbers])."""
    head, columns, rows = 0, {}, []
    for n in range(1, ws.max_row + 2):
        values = [c.value for c in ws[n]] if n <= ws.max_row else []
        empty = not any(v not in (None, "") for v in values)
        if empty or _is_heading(values):
            if head and rows:
                yield head, columns, rows
            head, columns, rows = 0, {}, []
            if not empty:
                head = n
                columns = {c.column: c.value for c in ws[n] if c.value not in (None, "")}
        elif head:
            rows.append(n)


class _Sheet:
    def __init__(self, ws):
        self.ws = ws
        self.added = 0
        self.wrong: list[tuple[str, float, float, str]] = []
        self.written: dict[str, float] = {}      # calculations turned into formulas
        self.live: dict[tuple, float] = {}       # what each new formula works out to

    def at(self, row, column):
        return self.ws.cell(row, column)

    def value(self, row, column):
        return None if column is None else _number(self.at(row, column).value)

    def exact(self, row, column):
        """What Excel will have in the cell: a formula's own unrounded result,
        otherwise the figure typed."""
        if (row, column) in self.live:
            return self.live[(row, column)]
        return self.value(row, column)

    def ref(self, row, column):
        return self.at(row, column).coordinate

    def put(self, cell, formula: str, shown: float, result: float):
        self.live[(cell.row, cell.column)] = result
        cell.value = formula
        places = _decimals(shown)
        cell.number_format = "0" if not places else "0." + "0" * places
        self.added += 1

    def doubt(self, cell, shown: float, expected: float, why: str):
        self.wrong.append((cell.coordinate, shown, expected, why))

    # ── one row ─────────────────────────────────────────────────────────

    def each_piece(self, row, roles, text):
        """Weight of one piece from its size, when that reproduces the figure."""
        column = roles.get("each")
        shown = self.value(row, column)
        if shown is None or shown <= 0:
            return
        found, tried = [], []
        pipe = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", text)
        hollow = re.search(r"\b(shs|rhs|pipe|tube|hollow)\b", text, re.I)
        if not pipe:        # "38.1 SHS 2.0": a square section named by one side
            # (not the "304" of "SS304 SHS")
            square = re.search(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)\s*shs\s*(\d+(?:\.\d+)?)", text, re.I)
            if square:
                pipe = re.match(r"(\S+) (\S+) (\S+)",
                                f"{square[1]} {square[1]} {square[2]}")
        for length in (roles.get("cut_l"), roles.get("fin_l")):
            if self.value(row, length) is None:
                continue
            long = self.value(row, length)
            if hollow and pipe:
                a, b, t = (float(x) for x in pipe.groups())
                for area, written in (
                        (a * b - (a - 2 * t) * (b - 2 * t),
                         f"({a:g}*{b:g}-({a:g}-2*{t:g})*({b:g}-2*{t:g}))"),
                        (2 * (a + b) * t, f"(2*({a:g}+{b:g})*{t:g})")):
                    for d in _DENSITIES:
                        tried.append(area * long * d / 1e9)
                        if _same(area * long * d / 1e9, shown):
                            found.append((f"={written}*{self.ref(row, length)}*{d}/1000000000",
                                          area * long * d / 1e9))
            elif not hollow:
                width = roles.get("cut_w" if length == roles.get("cut_l") else "fin_w")
                wide = self.value(row, width)
                if wide is None:
                    continue
                thick = self.value(row, roles.get("thk"))
                if thick is not None:
                    thickness = [(thick, self.ref(row, roles["thk"]))]
                else:
                    gauge = re.search(r"\b(\d{1,2})\s*swg\b", text, re.I)
                    thickness = ([(_SWG_MM[int(gauge[1])], f"{_SWG_MM[int(gauge[1])]:g}")]
                                 if gauge and int(gauge[1]) in _SWG_MM else
                                 [(float(x), x) for x in
                                  re.findall(r"(\d+(?:\.\d+)?)\s*mm\b", text)
                                  if 0 < float(x) <= 25])          # a thickness, not a size
                for t, written in thickness:
                    for d in _DENSITIES:
                        tried.append(long * wide * t * d / 1e9)
                        if _same(long * wide * t * d / 1e9, shown):
                            found.append((f"={self.ref(row, length)}*{self.ref(row, width)}"
                                          f"*{written}*{d}/1000000000",
                                          long * wide * t * d / 1e9))
            if found:                # the cut size first; stop at the first that fits
                self.put(self.at(row, column), found[0][0], shown, found[0][1])
                return
        if tried:
            nearest = min(tried, key=lambda v: abs(v - shown))
            if abs(nearest - shown) > MISMATCH * max(nearest, shown):
                self.doubt(self.at(row, column), shown, nearest,
                           "weight worked out from its size and thickness")

    def units(self, rows, roles) -> int | None:
        """How many assemblies the "all units" column is for: the same whole
        multiple of the "per unit" column on two lines or more."""
        seen = []
        for row in rows:
            one = self.value(row, roles.get("per_unit_total"))
            every = self.value(row, roles.get("all_total"))
            if one and every:
                seen.append(round(every / one))
        common = max(set(seen), key=seen.count) if seen else 0
        return common if common >= 1 and seen.count(common) >= 2 else None

    def line_totals(self, row, roles, units, headings):
        """A total weight is the weight of one times a quantity. A figure is only
        doubted where the headings leave no other reading of it."""
        each_col = roles.get("each")
        each = self.value(row, each_col)
        for role in ("per_unit_total", "total", "all_total"):
            column = roles.get(role)
            shown = self.value(row, column)
            if shown is None:
                continue
            tries = []  # (Excel's result, typed result, formula, rounding slack, may be doubted)
            if each is not None:
                live = self.exact(row, each_col)
                for quantity in ("qty_all", "qty") if role == "all_total" else ("qty", "qty_all"):
                    count = self.value(row, roles.get(quantity))
                    if count is None:
                        continue
                    heading = str(headings.get(roles[quantity], "")).lower()
                    sure = (role == "total"
                            or (role == "per_unit_total" and "per unit" in heading)
                            or (role == "all_total" and quantity == "qty_all"))
                    tries.append((live * count, each * count,
                                  f"={self.ref(row, each_col)}*{self.ref(row, roles[quantity])}",
                                  _rounding(each, count) + _rounding(shown), sure))
                if role == "per_unit_total":        # one of it in each assembly
                    tries.append((live, each, f"={self.ref(row, each_col)}",
                                  _rounding(each) + _rounding(shown), False))
            per_col = roles.get("per_unit_total")
            per = self.value(row, per_col)
            if role == "all_total" and per is not None and units:
                tries.append((self.exact(row, per_col) * units, per * units,
                              f"={self.ref(row, per_col)}*{units}",
                              _rounding(per, units) + _rounding(shown), True))
            match = next(((r, f) for r, _t, f, _s, _d in tries if _same(r, shown)), None)
            if match:
                self.put(self.at(row, column), match[1], shown, match[0])
                continue
            sure = [t for t in tries if t[4]]
            if sure and all(abs(typed - shown) > slack for _r, typed, _f, slack, _d in tries):
                # more than rounding can explain
                self.doubt(self.at(row, column), shown, sure[0][1], "weight of one x quantity")

    def gross(self, rows, roles):
        """Weight to order from the net weight, and the wastage the table uses."""
        net, gross = roles.get("net"), roles.get("gross")
        if net is None or gross is None:
            return
        percents = {}
        for row in rows:
            a, b = self.value(row, net), self.value(row, gross)
            if a and b is not None:
                percents[row] = next((p for p in _PERCENTS if _same(a * (1 + p), b)), None)
        for row, percent in percents.items():
            a, b = self.value(row, net), self.value(row, gross)
            if a is None or b is None:
                continue
            waste = self.value(row, roles.get("waste"))
            live = self.exact(row, net)
            extra = self.exact(row, roles.get("waste"))
            if waste is not None and _same(live + extra, b):
                self.put(self.at(row, gross),
                         f"={self.ref(row, net)}+{self.ref(row, roles['waste'])}", b, live + extra)
            elif percent is not None and _same(live * (1 + percent), b):
                factor = f"*(1+{percent:g})" if percent else ""
                self.put(self.at(row, gross), f"={self.ref(row, net)}{factor}", b,
                         live * (1 + percent))
            elif percent is None:
                common = [p for p in percents.values() if p is not None]
                if (len(common) >= 2 and len(set(common)) == 1
                        and abs(a * (1 + common[0]) - b)
                        > _rounding(a, 1 + common[0]) + _rounding(b)):
                    self.doubt(self.at(row, gross), b, a * (1 + common[0]),
                               f"net weight plus the {common[0] * 100:g}% used on the other lines")

    def sums(self, columns, rows, roles):
        """A total row adds up the lines above it, back to the last total."""
        summable = {roles[k] for k in ("per_unit_total", "all_total", "total", "net",
                                       "gross", "waste", "qty", "qty_all") if k in roles}
        block: list[int] = []
        for row in rows:
            label = " ".join(str(self.at(row, c).value) for c in sorted(columns)[:3]
                             if isinstance(self.at(row, c).value, str))
            if not _SUM_ROW.search(label):
                block.append(row)
                continue
            for column in summable:
                cell = self.at(row, column)
                shown = _number(cell.value)
                parts = [(r, self.value(r, column)) for r in block]
                numbers = [v for _r, v in parts if v is not None]
                if shown is None or len(numbers) < 2:
                    continue
                live = sum(v for v in (self.exact(r, column) for r in block) if v is not None)
                if _same(live, shown):
                    self.put(cell, f"=SUM({self.ref(block[0], column)}:"
                                   f"{self.ref(block[-1], column)})", shown, live)
                elif (len(numbers) == len(block)     # every line has a figure
                      and abs(sum(numbers) - shown)
                      > sum(_rounding(v) for v in numbers) + _rounding(shown)):
                    self.doubt(cell, shown, sum(numbers), "sum of the lines above")
            block = []

    def written_out(self):
        """A cell typed as a calculation: "0.74 x 0.71 x 2 x 7.93 = 8.33", or
        "=1070*550/1000000" left as text. Only digits and signs are worked out;
        anything with a name in it is left alone."""
        for row in self.ws.iter_rows():
            for cell in row:
                if not isinstance(cell.value, str):
                    continue
                m = _EXPRESSION.match(cell.value)
                bare = None if m else (_BARE.match(cell.value)
                                       if cell.data_type != "f" else None)
                if not (m or bare):
                    continue
                body = re.sub(r"[×x]", "*", (m or bare)[1]).replace("−", "-").strip()
                if not re.search(r"\d\s*[*+/\-]\s*[\d(]", body) or "**" in body:
                    continue
                try:
                    result = float(eval(compile(body, "<cell>", "eval"),   # noqa: S307
                                        {"__builtins__": {}}))
                except Exception:                               # noqa: BLE001
                    continue          # not arithmetic after all
                # with no result written, there is no figure to disagree with
                shown = float(m[2].replace(",", "")) if m else round(result, 3)
                if bare or _same(result, shown):
                    self.put(cell, "=" + body.replace(" ", ""), shown, result)
                    self.written[cell.coordinate] = shown
                elif abs(result - shown) > max(0.005 * abs(shown), _rounding(shown)):
                    # a smaller gap is the rounding of the figures written in it
                    self.doubt(cell, shown, result, f"the calculation written there ({m[1].strip()})")


def add(path: str) -> tuple[int, int]:
    """Add what can be added to the workbook at `path`. Returns (formulas added,
    figures that do not add up). The file is left alone when there is neither."""
    import openpyxl
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.load_workbook(path)
    if CHECK_SHEET in wb.sheetnames:
        return 0, 0
    # An untouched copy supplies every number a check reads, so a cell that has
    # just become a formula still counts as the figure the writer typed.
    typed_book = openpyxl.load_workbook(path)
    sheets = []
    for ws in wb.worksheets:
        if ws.title.lower() in ("inputs", "summary"):
            continue                  # already inputs, and Prism's own sums
        sheet, typed = _Sheet(ws), typed_book[ws.title]
        sheet.written_out()
        for coordinate, shown in sheet.written.items():
            typed[coordinate].value = shown
        sheet.value = lambda row, column, t=typed: (
            None if column is None else _number(t.cell(row, column).value))
        for _head, columns, rows in _tables(typed):
            roles = _roles(columns)
            ordinary = [r for r in rows if not any(
                isinstance(c.value, str) and _SUM_ROW.search(c.value) for c in typed[r][:3])]
            units = sheet.units(ordinary, roles)
            for row in ordinary:
                text = " ".join(str(c.value) for c in typed[row] if isinstance(c.value, str))
                sheet.each_piece(row, roles, text)
                sheet.line_totals(row, roles, units, columns)
            sheet.gross(ordinary, roles)
            sheet.sums(columns, rows, roles)
        sheets.append(sheet)
    added = sum(s.added for s in sheets)
    wrong = [(s, w) for s in sheets for w in s.wrong]
    if not added and not wrong:
        return 0, 0
    mark = PatternFill("solid", fgColor="FFD8A8")
    check = wb.create_sheet(CHECK_SHEET)
    check.append(["Sheet", "Cell", "Figure written", "Prism's arithmetic", "Worked out as"])
    for cell in check[1]:
        cell.font = Font(bold=True)
    for sheet, (ref, shown, expected, why) in wrong:
        cell = sheet.ws[ref]
        cell.fill = mark
        cell.comment = Comment(f"Check: {why} = {expected:.2f}, but {shown:g} is written.", "Prism")
        check.append([sheet.ws.title, ref, shown, round(expected, 2), why])
    check.append([])
    check.append([f"{added} figure(s) are now live formulas, each giving the number the AI wrote."])
    check.append([f"{len(wrong)} figure(s) do not add up. They are left as written and marked "
                  "orange." if wrong else "Nothing checked came out different."])
    for column, width in zip("ABCDE", (22, 8, 16, 20, 60)):
        check.column_dimensions[column].width = width
    for row in check.iter_rows():
        for cell in row[4:5]:
            cell.alignment = Alignment(wrap_text=True)
    wb.save(path)
    return added, len(wrong)
