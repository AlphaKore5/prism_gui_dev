"""
Inquiry — working out a price in the customer's OWN Excel
─────────────────────────────────────────────────────────
A spring maker already prices in an Excel of their own: sizes go into some cells, their formulas do the rest, and one cell is the price
(29/30-Nov-2026, docs/INQUIRY_SPEC_PACKS.md). Prism keeps that sheet as it is. At setup the owner says which cells take the sizes and
which cell is the price; on each enquiry Prism puts the sizes read from the mail into a copy in memory, recalculates, and reads the price
out. The file on disk is never written.

The free Python Excel engines are GPL (pycel) or EUPL (formulas), which a closed desktop app cannot safely ship, so this is our own small
evaluator on openpyxl's formula tokenizer (MIT, already a dependency). It covers what costing sheets use — arithmetic, comparisons, `&`,
references across sheets, ranges and defined names, and the functions in FUNCTIONS — and names exactly which cell uses anything else, at
setup, before anyone relies on it (`problems()`).

Qt-free.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Callable, Optional


_SHEET_REF = re.compile(r"^(?:(?P<sheet>'(?:[^']|'')+'|[^!]+)!)?(?P<ref>.+)$")


class ExcelCalcError(ValueError):
    """Something the sheet cannot be worked out with, in words for the owner (which cell, and why)."""


@dataclass(frozen=True)
class XlError:
    """An Excel error value (#N/A, #DIV/0!, #VALUE!, #REF!, #NAME?, #NUM!) travelling through the formulas, as in Excel."""
    code: str

    def __str__(self):
        return self.code


NA, DIV0, VALUE, REF, NAME, NUM = (XlError(c) for c in ("#N/A", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!"))


def split_ref(text: str, default_sheet: str) -> tuple:
    """("Sheet1", "B3") from "Sheet1!$B$3", "'Cost sheet'!B3" or "B3" (the default sheet)."""
    m = _SHEET_REF.match((text or "").strip())
    if not m:
        raise ExcelCalcError("%r is not a cell address." % text)
    sheet = m.group("sheet") or default_sheet
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return sheet, m.group("ref").replace("$", "").upper()


def ref_text(sheet: str, cell: str) -> str:
    quoted = "'%s'" % sheet.replace("'", "''") if re.search(r"[^A-Za-z0-9_]", sheet) else sheet
    return "%s!%s" % (quoted, cell)


# ── turning a formula into a tree ────────────────────────────────────────────

# openpyxl is loaded when a sheet is first used, not when Prism starts: importing it took about a second of every launch.
Token = None                                    # openpyxl's, set by the first _Parser


def column_index_from_string(letters):
    from openpyxl.utils.cell import column_index_from_string as real
    return real(letters)


def get_column_letter(index):
    from openpyxl.utils.cell import get_column_letter as real
    return real(index)


def range_boundaries(ref):
    from openpyxl.utils.cell import range_boundaries as real
    return real(ref)


class _Parser:
    """Recursive descent over openpyxl's tokens, with Excel's precedence: comparison < & < + − < × ÷ < ^ < unary minus < %."""

    def __init__(self, formula: str):
        global Token
        from openpyxl.formula.tokenizer import Token, Tokenizer
        self.items = [t for t in Tokenizer(formula).items if t.type != Token.WSPACE]
        self.i = 0

    def peek(self) -> Optional[Token]:
        return self.items[self.i] if self.i < len(self.items) else None

    def take(self) -> Token:
        token = self.peek()
        if token is None:
            raise ExcelCalcError("the formula ends too early")
        self.i += 1
        return token

    def parse(self):
        node = self.compare()
        if self.peek() is not None:
            raise ExcelCalcError("did not understand %r" % self.peek().value)
        return node

    def _binary(self, below, ops):
        node = below()
        while True:
            t = self.peek()
            if t is not None and t.type == Token.OP_IN and t.value in ops:
                self.take()
                node = ("op", t.value, node, below())
            else:
                return node

    def compare(self):
        return self._binary(self.concat, ("=", "<>", "<", ">", "<=", ">="))

    def concat(self):
        return self._binary(self.add, ("&",))

    def add(self):
        return self._binary(self.mul, ("+", "-"))

    def mul(self):
        return self._binary(self.power, ("*", "/"))

    def power(self):
        return self._binary(self.unary, ("^",))

    def unary(self):
        t = self.peek()
        if t is not None and t.type == Token.OP_PRE:
            self.take()
            inner = self.unary()
            return ("neg", inner) if t.value == "-" else inner
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while self.peek() is not None and self.peek().type == Token.OP_POST:
            self.take()
            node = ("pct", node)
        return node

    def primary(self):
        t = self.take()
        if t.type == Token.OPERAND:
            if t.subtype == Token.NUMBER:
                return ("num", float(t.value))
            if t.subtype == Token.TEXT:
                return ("text", t.value[1:-1].replace('""', '"'))
            if t.subtype == Token.LOGICAL:
                return ("bool", t.value.upper() == "TRUE")
            if t.subtype == Token.ERROR:
                return ("err", XlError(t.value))
            return ("ref", t.value)
        if t.type == Token.FUNC and t.subtype == Token.OPEN:
            name = t.value[:-1].upper().replace("_XLFN.", "")
            args = []
            if self.peek() is not None and not (self.peek().type == Token.FUNC and self.peek().subtype == Token.CLOSE):
                while True:
                    if self.peek() is not None and self.peek().type == Token.SEP:
                        args.append(("empty",))
                    else:
                        args.append(self.compare())
                    t2 = self.take()
                    if t2.type == Token.SEP:
                        continue
                    if t2.type == Token.FUNC and t2.subtype == Token.CLOSE:
                        break
                    raise ExcelCalcError("did not understand %r in %s()" % (t2.value, name))
            else:
                self.take()
            return ("call", name, args)
        if t.type == Token.PAREN and t.subtype == Token.OPEN:
            node = self.compare()
            close = self.take()
            if close.type != Token.PAREN:
                raise ExcelCalcError("a bracket is not closed")
            return node
        raise ExcelCalcError("did not understand %r" % t.value)


def parse(formula: str):
    text = formula[1:] if formula.startswith("=") else formula
    return _Parser("=" + text).parse()


def functions_in(tree) -> set:
    found = set()
    if isinstance(tree, tuple):
        if tree and tree[0] == "call":
            found.add(tree[1])
            for a in tree[2]:
                found |= functions_in(a)
        else:
            for part in tree[1:]:
                found |= functions_in(part)
    return found


# ── values ───────────────────────────────────────────────────────────────────

class Range:
    """A block of cells, rows of values, as a range argument to SUM or VLOOKUP sees it."""

    def __init__(self, rows: list):
        self.rows = rows

    def values(self) -> list:
        return [v for row in self.rows for v in row]


def _number(v):
    if isinstance(v, XlError):
        return v
    if isinstance(v, Range):
        flat = v.values()
        return _number(flat[0]) if len(flat) == 1 else VALUE
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return VALUE


def _text(v) -> str:
    if isinstance(v, Range):
        flat = v.values()
        v = flat[0] if flat else ""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _scalar(v):
    if isinstance(v, Range):
        flat = v.values()
        return flat[0] if len(flat) == 1 else VALUE
    return v


def _truth(v):
    v = _scalar(v)
    if isinstance(v, XlError):
        return v
    if isinstance(v, str):
        if v.upper() in ("TRUE", "FALSE"):
            return v.upper() == "TRUE"
        return VALUE
    return bool(_number(v))


def _numbers(args) -> list:
    """The numbers in SUM-like arguments: ranges skip text and blanks, as Excel does; an error stops it."""
    out = []
    for a in args:
        if isinstance(a, Range):
            for v in a.values():
                if isinstance(v, XlError):
                    raise _Raise(v)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append(float(v))
        else:
            n = _number(a)
            if isinstance(n, XlError):
                raise _Raise(n)
            out.append(n)
    return out


class _Raise(Exception):
    def __init__(self, error: XlError):
        super().__init__(error.code)
        self.error = error


def _round(x, digits, mode):
    n, d = _number(x), _number(digits)
    if isinstance(n, XlError) or isinstance(d, XlError):
        return n if isinstance(n, XlError) else d
    factor = 10 ** int(d)
    scaled = n * factor
    if mode == "half":
        value = math.floor(abs(scaled) + 0.5 + 1e-9) * (1 if scaled >= 0 else -1)
    elif mode == "up":
        value = math.ceil(abs(scaled) - 1e-9) * (1 if scaled >= 0 else -1)
    else:
        value = math.floor(abs(scaled) + 1e-9) * (1 if scaled >= 0 else -1)
    return value / factor


def _compare(a, b, op):
    a, b = _scalar(a), _scalar(b)
    for v in (a, b):
        if isinstance(v, XlError):
            return v
    if isinstance(a, str) or isinstance(b, str):
        if isinstance(a, str) and isinstance(b, str):
            a, b = a.lower(), b.lower()
        elif isinstance(a, str):
            return {"=": False, "<>": True, "<": False, ">": True, "<=": False, ">=": True}[op]
        else:
            return {"=": False, "<>": True, "<": True, ">": False, "<=": True, ">=": False}[op]
    else:
        a, b = _number(a), _number(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _lookup_match(value, values: list, mode: int):
    """MATCH's rule: mode 0 exact (text case-blind, * and ? wildcards), 1 largest ≤ value (sorted ascending), -1 smallest ≥ value."""
    value = _scalar(value)
    if mode == 0:
        if isinstance(value, str) and any(ch in value for ch in "*?"):
            pattern = re.compile("^" + re.escape(value.lower()).replace(r"\*", ".*").replace(r"\?", ".") + "$")
            return next((i for i, v in enumerate(values) if isinstance(v, str) and pattern.match(v.lower())), None)
        for i, v in enumerate(values):
            if isinstance(value, str) and isinstance(v, str):
                if v.strip().lower() == value.strip().lower():
                    return i
            elif not isinstance(value, str) and not isinstance(v, str) and v is not None and _number(v) == _number(value):
                return i
        return None
    best = None
    for i, v in enumerate(values):
        if v is None or v == "" or isinstance(v, str) != isinstance(value, str):
            continue
        left = v.lower() if isinstance(v, str) else _number(v)
        right = value.lower() if isinstance(value, str) else _number(value)
        if (mode == 1 and left <= right) or (mode == -1 and left >= right):
            best = i
        elif mode == 1:
            break
    return best


def _criteria(criterion) -> Callable:
    """SUMIF / COUNTIF criteria: a value, or ">=10", "<>x", "=abc", with * and ? in text."""
    c = _scalar(criterion)
    if isinstance(c, str):
        m = re.match(r"^(<=|>=|<>|<|>|=)?(.*)$", c)
        op, raw = m.group(1) or "=", m.group(2)
        target = _number(raw) if raw.strip() and not isinstance(_number(raw), XlError) else raw
        if isinstance(target, str) and op in ("=", "<>") and any(ch in target for ch in "*?"):
            pattern = re.compile("^" + re.escape(target.lower()).replace(r"\*", ".*").replace(r"\?", ".") + "$")
            hit = lambda v: isinstance(v, str) and bool(pattern.match(v.lower()))
            return hit if op == "=" else (lambda v: not hit(v))
        return lambda v: _compare(v, target, op) is True
    return lambda v: _compare(v, c, "=") is True


def _fn_sum(args):
    return sum(_numbers(args))


def _fn_vlookup(args, horizontal=False):
    value, table, index = args[0], args[1], int(_number(args[2]))
    approximate = True if len(args) < 4 or args[3] == ("empty",) else _truth(args[3])
    if not isinstance(table, Range):
        return VALUE
    rows = table.rows if not horizontal else [list(col) for col in zip(*table.rows)]
    keys = [r[0] if r else None for r in rows]
    at = _lookup_match(value, keys, 1 if approximate is True else 0)
    if at is None:
        return NA
    if index < 1 or index > len(rows[at]):
        return REF
    return rows[at][index - 1]


def _fn_index(args):
    table = args[0]
    if not isinstance(table, Range):
        return table
    row = int(_number(args[1])) if len(args) > 1 else 1
    col = int(_number(args[2])) if len(args) > 2 else 1
    rows = table.rows
    if len(rows) == 1 and len(args) == 2:                       # a single row: the number picks the column
        row, col = 1, row
    if row < 1 or row > len(rows) or col < 1 or col > len(rows[0]):
        return REF
    return rows[row - 1][col - 1]


def _fn_match(args):
    flat = args[1].values() if isinstance(args[1], Range) else [args[1]]
    mode = int(_number(args[2])) if len(args) > 2 else 1
    at = _lookup_match(args[0], flat, mode)
    return NA if at is None else float(at + 1)


def _fn_xlookup(args):
    look = args[1].values() if isinstance(args[1], Range) else [args[1]]
    back = args[2].values() if isinstance(args[2], Range) else [args[2]]
    at = _lookup_match(args[0], look, 0)
    if at is None:
        return args[3] if len(args) > 3 and args[3] != ("empty",) else NA
    return back[at] if at < len(back) else REF


def _fn_sumif(args, count=False):
    test = _criteria(args[1])
    keys = args[0].values() if isinstance(args[0], Range) else [args[0]]
    vals = (args[2].values() if len(args) > 2 and isinstance(args[2], Range) else keys)
    picked = [vals[i] for i, k in enumerate(keys) if i < len(vals) and test(k)]
    if count:
        return float(len(picked))
    return sum(float(v) for v in picked if isinstance(v, (int, float)) and not isinstance(v, bool))


def _fn_ceiling(args, down=False):
    n = _number(args[0])
    step = _number(args[1]) if len(args) > 1 else 1.0
    if isinstance(n, XlError) or isinstance(step, XlError):
        return VALUE
    if step == 0:
        return 0.0
    q = n / step
    return (math.floor(q + 1e-12) if down else math.ceil(q - 1e-12)) * step


def _num1(f):
    def run(args):
        n = _number(args[0])
        return n if isinstance(n, XlError) else f(n)
    return run


FUNCTIONS = {
    "SUM": _fn_sum,
    "PRODUCT": lambda a: math.prod(_numbers(a)),
    "MIN": lambda a: min(_numbers(a) or [0.0]),
    "MAX": lambda a: max(_numbers(a) or [0.0]),
    "AVERAGE": lambda a: (lambda n: sum(n) / len(n) if n else DIV0)(_numbers(a)),
    "COUNT": lambda a: float(len(_numbers([x for x in a if isinstance(x, Range)])) + sum(
        1 for x in a if not isinstance(x, Range) and not isinstance(_number(x), XlError))),
    "SUMPRODUCT": lambda a: sum(math.prod(_number(v) if not isinstance(_number(v), XlError) else 0.0 for v in col)
                                for col in zip(*[x.values() if isinstance(x, Range) else [x] for x in a])),
    "ROUND": lambda a: _round(a[0], a[1] if len(a) > 1 else 0, "half"),
    "ROUNDUP": lambda a: _round(a[0], a[1] if len(a) > 1 else 0, "up"),
    "ROUNDDOWN": lambda a: _round(a[0], a[1] if len(a) > 1 else 0, "down"),
    "MROUND": lambda a: (lambda n, m: VALUE if isinstance(n, XlError) or isinstance(m, XlError) else
                         (0.0 if m == 0 else math.floor(n / m + 0.5) * m))(_number(a[0]), _number(a[1])),
    "CEILING": _fn_ceiling, "CEILING.MATH": _fn_ceiling, "FLOOR": lambda a: _fn_ceiling(a, down=True),
    "FLOOR.MATH": lambda a: _fn_ceiling(a, down=True),
    "INT": _num1(lambda n: float(math.floor(n))),
    "ABS": _num1(abs),
    "SQRT": _num1(lambda n: math.sqrt(n) if n >= 0 else NUM),
    "POWER": lambda a: _number(a[0]) ** _number(a[1]),
    "MOD": lambda a: (lambda n, d: DIV0 if d == 0 else n - d * math.floor(n / d))(_number(a[0]), _number(a[1])),
    "PI": lambda a: math.pi,
    "AND": lambda a: all(_truth(x) is True for x in a),
    "OR": lambda a: any(_truth(x) is True for x in a),
    "NOT": lambda a: not (_truth(a[0]) is True),
    "VLOOKUP": _fn_vlookup, "HLOOKUP": lambda a: _fn_vlookup(a, horizontal=True),
    "INDEX": _fn_index, "MATCH": _fn_match, "XLOOKUP": _fn_xlookup,
    "CHOOSE": lambda a: a[int(_number(a[0]))] if 1 <= int(_number(a[0])) < len(a) else VALUE,
    "SUMIF": _fn_sumif, "COUNTIF": lambda a: _fn_sumif(a, count=True),
    "CONCATENATE": lambda a: "".join(_text(x) for x in a), "CONCAT": lambda a: "".join(_text(x) for x in a),
    "UPPER": lambda a: _text(a[0]).upper(), "LOWER": lambda a: _text(a[0]).lower(), "TRIM": lambda a: " ".join(_text(a[0]).split()),
    "LEN": lambda a: float(len(_text(a[0]))),
    "VALUE": lambda a: _number(_text(a[0])),
}
LAZY = ("IF", "IFERROR", "IFS", "IFNA")


# ── the workbook ─────────────────────────────────────────────────────────────

class Workbook:
    """The customer's workbook, read once; `calculate` works it out with some cells replaced, without touching the file."""

    def __init__(self, path: str):
        from openpyxl import load_workbook
        try:
            self.book = load_workbook(path, data_only=False)
        except Exception as exc:                                # noqa: BLE001
            raise ExcelCalcError("Couldn't open %s: %s" % (path, exc)) from None
        self.path = path
        self.sheets = list(self.book.sheetnames)
        self._trees: dict = {}
        self._names = {}
        try:
            for name, dn in self.book.defined_names.items():
                self._names[name.upper()] = dn.attr_text
        except Exception:                                       # noqa: BLE001 — older openpyxl: names live elsewhere; ranges still work
            pass

    # what the cell holds as written: a constant, or a formula string
    def raw(self, sheet: str, cell: str):
        if sheet not in self.sheets:
            raise ExcelCalcError("There is no sheet called %r." % sheet)
        value = self.book[sheet][cell].value
        text = getattr(value, "text", None)                     # an ArrayFormula keeps its formula in .text
        return text if isinstance(text, str) else value

    def formula(self, sheet: str, cell: str) -> Optional[str]:
        v = self.raw(sheet, cell)
        return v if isinstance(v, str) and v.startswith("=") else None

    def _tree(self, sheet: str, cell: str, text: str):
        key = (sheet, cell)
        if key not in self._trees:
            try:
                self._trees[key] = parse(text)
            except Exception as exc:                            # noqa: BLE001
                raise ExcelCalcError("%s: couldn't read the formula %s (%s)" % (ref_text(sheet, cell), text, exc)) from None
        return self._trees[key]

    def problems(self, start_refs: list) -> list:
        """Every cell the given cells depend on, followed through the formulas, that uses something not covered: ["Costs!D7 uses
        OFFSET"]. Empty = the sheet can be worked out."""
        out, seen, stack = [], set(), []
        for r in start_refs:
            stack.append(split_ref(r, self.sheets[0]))
        while stack:
            sheet, cell = stack.pop()
            if (sheet, cell) in seen or sheet not in self.sheets:
                continue
            seen.add((sheet, cell))
            text = self.formula(sheet, cell)
            if not text:
                continue
            try:
                tree = self._tree(sheet, cell, text)
            except ExcelCalcError as exc:
                out.append(str(exc))
                continue
            for name in sorted(functions_in(tree) - set(FUNCTIONS) - set(LAZY)):
                out.append("%s uses %s" % (ref_text(sheet, cell), name))
            for ref in _refs_in(tree):
                for s, c in self._expand(ref, sheet):
                    stack.append((s, c))
        return out

    def _expand(self, ref: str, sheet: str) -> list:
        """The cells a reference names, as (sheet, cell)."""
        if ref.upper() in self._names:
            ref = self._names[ref.upper()]
        s, r = split_ref(ref, sheet)
        if s not in self.sheets:
            return []
        if ":" not in r:
            return [(s, r)]
        ws = self.book[s]
        try:
            min_col, min_row, max_col, max_row = range_boundaries(r)
        except ValueError:
            return []
        min_row, max_row = min_row or 1, min(max_row or ws.max_row, ws.max_row)
        min_col, max_col = min_col or 1, min(max_col or ws.max_column, ws.max_column)
        return [(s, "%s%d" % (get_column_letter(c), row)) for row in range(min_row, max_row + 1) for c in range(min_col, max_col + 1)]

    def calculate(self, outputs: list, inputs: Optional[dict] = None) -> dict:
        """{output ref: value} with `inputs` ({ref: value}) put in first. Values are floats, text, True/False, or an XlError."""
        given = {}
        for ref, value in (inputs or {}).items():
            given[split_ref(ref, self.sheets[0])] = value
        memo: dict = {}
        busy: set = set()

        def cell_value(sheet: str, cell: str):
            key = (sheet, cell)
            if key in given:
                v = given[key]
                return float(v) if isinstance(v, (int,)) and not isinstance(v, bool) else v
            if key in memo:
                return memo[key]
            if key in busy:
                raise ExcelCalcError("%s refers back to itself (a circular reference)." % ref_text(sheet, cell))
            text = self.formula(sheet, cell) if sheet in self.sheets else None
            if text is None:
                raw = self.raw(sheet, cell) if sheet in self.sheets else None
                value = float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else raw
            else:
                busy.add(key)
                try:
                    value = evaluate(self._tree(sheet, cell, text), sheet)
                except _Raise as exc:
                    value = exc.error
                finally:
                    busy.discard(key)
                value = _scalar(value)
            memo[key] = value
            return value

        def range_value(ref: str, sheet: str):
            if ref.upper() in self._names:
                ref = self._names[ref.upper()]
            s, r = split_ref(ref, sheet)
            if s not in self.sheets:
                return REF
            if ":" not in r:
                return cell_value(s, r)
            ws = self.book[s]
            min_col, min_row, max_col, max_row = range_boundaries(r)
            min_row, max_row = min_row or 1, min(max_row or ws.max_row, ws.max_row)
            min_col, max_col = min_col or 1, min(max_col or ws.max_column, ws.max_column)
            return Range([[cell_value(s, "%s%d" % (get_column_letter(c), row)) for c in range(min_col, max_col + 1)]
                          for row in range(min_row, max_row + 1)])

        def evaluate(node, sheet):
            kind = node[0]
            if kind == "num" or kind == "text" or kind == "bool":
                return node[1]
            if kind == "err":
                return node[1]
            if kind == "empty":
                return None
            if kind == "ref":
                return range_value(node[1], sheet)
            if kind == "neg":
                n = _number(evaluate(node[1], sheet))
                return n if isinstance(n, XlError) else -n
            if kind == "pct":
                n = _number(evaluate(node[1], sheet))
                return n if isinstance(n, XlError) else n / 100.0
            if kind == "op":
                op, left, right = node[1], evaluate(node[2], sheet), evaluate(node[3], sheet)
                if op == "&":
                    for v in (left, right):
                        if isinstance(_scalar(v), XlError):
                            return _scalar(v)
                    return _text(left) + _text(right)
                if op in ("=", "<>", "<", ">", "<=", ">="):
                    return _compare(left, right, op)
                a, b = _number(left), _number(right)
                for v in (a, b):
                    if isinstance(v, XlError):
                        return v
                if op == "+":
                    return a + b
                if op == "-":
                    return a - b
                if op == "*":
                    return a * b
                if op == "/":
                    return DIV0 if b == 0 else a / b
                if op == "^":
                    try:
                        return a ** b
                    except (ZeroDivisionError, OverflowError, ValueError):
                        return NUM
            if kind == "call":
                name, args = node[1], node[2]
                if name == "IF":
                    test = _truth(evaluate(args[0], sheet))
                    if isinstance(test, XlError):
                        return test
                    branch = args[1] if test else (args[2] if len(args) > 2 else ("bool", False))
                    return evaluate(branch, sheet) if branch != ("empty",) else 0.0
                if name in ("IFERROR", "IFNA"):
                    value = _scalar(evaluate(args[0], sheet))
                    caught = isinstance(value, XlError) and (name == "IFERROR" or value == NA)
                    return evaluate(args[1], sheet) if caught else value
                if name == "IFS":
                    for test, then in zip(args[0::2], args[1::2]):
                        t = _truth(evaluate(test, sheet))
                        if isinstance(t, XlError):
                            return t
                        if t:
                            return evaluate(then, sheet)
                    return NA
                fn = FUNCTIONS.get(name)
                if fn is None:
                    raise ExcelCalcError("%s is not a function Prism can work out yet." % name)
                values = [a if a == ("empty",) else evaluate(a, sheet) for a in args]
                try:
                    return fn(values)
                except _Raise as exc:
                    return exc.error
                except (TypeError, ValueError, IndexError, ZeroDivisionError):
                    return VALUE
            raise ExcelCalcError("did not understand part of a formula")

        out = {}
        for ref in outputs:
            sheet, cell = split_ref(ref, self.sheets[0])
            if sheet not in self.sheets:
                raise ExcelCalcError("There is no sheet called %r." % sheet)
            out[ref] = cell_value(sheet, cell)
        return out

    def grid(self, sheet: str, rows: int = 60, cols: int = 15) -> list:
        """What the owner sees when choosing cells: the written values, formulas shown as their last saved result when the file has one."""
        from openpyxl import load_workbook
        try:
            values = load_workbook(self.path, data_only=True, read_only=True)[sheet]
            cached = [[c for c in row] for row in values.iter_rows(min_row=1, max_row=rows, max_col=cols, values_only=True)]
        except Exception:                                       # noqa: BLE001
            cached = []
        ws = self.book[sheet]
        out = []
        for r in range(1, min(rows, max(ws.max_row, 1)) + 1):
            line = []
            for c in range(1, min(cols, max(ws.max_column, 1)) + 1):
                raw = ws.cell(r, c).value
                shown = cached[r - 1][c - 1] if r - 1 < len(cached) and c - 1 < len(cached[r - 1]) else None
                if isinstance(raw, str) and raw.startswith("="):
                    line.append("" if shown is None else shown)
                else:
                    line.append("" if raw is None else raw)
            out.append(line)
        return out


def _refs_in(tree) -> list:
    out = []
    if isinstance(tree, tuple) and tree:
        if tree[0] == "ref":
            out.append(tree[1])
        elif tree[0] == "call":
            for a in tree[2]:
                out += _refs_in(a)
        else:
            for part in tree[1:]:
                out += _refs_in(part)
    return out


def column_index(letters: str) -> int:
    return column_index_from_string(letters)
