"""
Inquiry — product spec packs
────────────────────────────
A pack is what Prism knows about one kind of product, as DATA, so the next customer in the same trade gets it by picking the pack, and a
new trade is a new pack rather than a change to the quote window (docs/INQUIRY_SPEC_PACKS.md):

    fields      what to read from an enquiry — label, unit, the spellings customers use
    wording     how one quotation line describes the item
    geometry    what can be worked out from what, and the weight of one piece
    sheet       the formula sheet the customer fills once: their costs, and each material's density and rate per kg

The spring pack is the first (29-Nov-2026: a spring maker wants ID, OD and the rest recognised and priced through their formula sheet).

Reading is done on this computer with rules: numbers written beside their names ("OD 20", "Ø20 OD", "wire dia: 2.5 mm"). A field that
cannot be read stays empty and the quote window asks for it; nothing is guessed. Qt-free.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Optional

NUMBER = r"(\d+(?:[.,]\d+)?)"
_AFTER = r"\s*(?:[:=\-–]|is|of)?\s*(?:Ø|ø|dia\.?|diameter)?\s*"


@dataclass
class SpecField:
    key: str
    label: str
    unit: str = "mm"
    names: tuple = ()                   # regex fragments for the spellings customers use
    kind: str = "number"                # number | choice
    choices: tuple = ()                 # (canonical, regex) for a choice field


@dataclass
class Material:
    name: str
    density: Decimal                    # kg/m³
    shear_modulus: Decimal              # G, N/mm²: for the spring rate
    pattern: str = ""
    rate_per_kg: Decimal = Decimal(0)   # from the customer's formula sheet


@dataclass
class Reading:
    value: object
    text: str                           # the words it was read from, shown to the owner


@dataclass
class Pack:
    key: str
    name: str
    item_name: str
    fields: list
    wording: str
    materials: list = field(default_factory=list)

    def field(self, key: str) -> Optional[SpecField]:
        return next((f for f in self.fields if f.key == key), None)


def _dec(value) -> Optional[Decimal]:
    try:
        return Decimal(str(value).replace(",", ".")) if value not in (None, "") else None
    except (InvalidOperation, ValueError):
        return None


# ── the spring pack ──────────────────────────────────────────────────────────

SPRING_MATERIALS = [
    Material("SS 302", Decimal(7920), Decimal(69000), r"ss\s*-?\s*302|aisi\s*302|302\s*ss"),
    Material("SS 304", Decimal(7930), Decimal(69000), r"ss\s*-?\s*304|aisi\s*304|304\s*ss"),
    Material("SS 316", Decimal(7980), Decimal(69000), r"ss\s*-?\s*316|aisi\s*316|316\s*ss"),
    Material("Music wire", Decimal(7850), Decimal(81500), r"music\s*wire|piano\s*wire|astm\s*a\s*228"),
    Material("Chrome vanadium", Decimal(7850), Decimal(77200), r"chrome\s*vanadium|cr\s*-?\s*v\b|50\s*crv\s*4"),
    Material("Chrome silicon", Decimal(7850), Decimal(77200), r"chrome\s*silicon|cr\s*-?\s*si\b"),
    Material("Phosphor bronze", Decimal(8800), Decimal(41000), r"phosphor\s*bronze|ph\.?\s*bronze"),
    Material("EN42", Decimal(7850), Decimal(79300), r"\ben\s*-?\s*42"),
    Material("Spring steel", Decimal(7850), Decimal(79300), r"spring\s*steel|hard\s*drawn|hd\s*wire|ms\s*wire|carbon\s*steel"),
]

SPRINGS = Pack(
    key="springs", name="Springs", item_name="spring",
    fields=[
        SpecField("type", "Type", "", kind="choice", choices=(
            ("Compression", r"compression|comp\.?\s+spring"), ("Extension", r"extension|tension\s+spring"),
            ("Torsion", r"torsion"))),
        SpecField("wire", "Wire dia", "mm", (r"wire\s*(?:dia(?:meter)?|size|thickness|gauge)?", r"\bwd\b", r"\bd\s*(?==)")),
        SpecField("od", "OD", "mm", (r"\bo\.?\s*d\.?(?![a-z])", r"out(?:er|side)\s*dia(?:meter)?")),
        SpecField("id", "ID", "mm", (r"(?<![a-z])i\.?\s*d\.?(?![a-z])", r"in(?:ner|side)\s*dia(?:meter)?", r"\bbore\b")),
        SpecField("free_length", "Free length", "mm", (r"free\s*length", r"\bf\.?\s*l\.?(?![a-z])", r"\bl\s*0\b", r"\blength\b")),
        SpecField("total_coils", "Total coils", "", (r"total\s*(?:coils|turns)", r"(?<!active\s)\bcoils\b", r"(?<!active\s)\bturns\b",
                                                      r"\bnt\b", r"\bn\s*(?==)")),
        SpecField("active_coils", "Active coils", "", (r"active\s*(?:coils|turns)", r"\bna\b")),
        SpecField("material", "Material", "", kind="choice", choices=tuple((m.name, m.pattern) for m in SPRING_MATERIALS)),
        SpecField("ends", "Ends", "", kind="choice", choices=(
            ("Closed & ground", r"closed\s*(?:&|and)\s*ground|ground\s*ends?|c\s*&\s*g"), ("Closed", r"closed\s*ends?"),
            ("Open", r"open\s*ends?"))),
        SpecField("finish", "Finish", "", kind="choice", choices=(
            ("Zinc plated", r"zinc|galvani[sz]ed|\bgi\b"), ("Black oxide", r"black\s*oxide|blackodi[sz]ed|blacken"),
            ("Powder coated", r"powder\s*coat"), ("Oiled", r"\boiled\b|oil\s*dipped"), ("Passivated", r"passivat"))),
        SpecField("quantity", "Quantity", "nos", (r"\bqty\.?", r"quantity", r"\brequired\b", r"\bpcs\b", r"\bnos\b",
                                                  r"\bpieces\b"), kind="number"),
    ],
    wording="{type} spring, wire {wire} mm, OD {od} mm, FL {free_length} mm, {total_coils} coils, {material}{ends}{finish}",
    materials=SPRING_MATERIALS,
)

PACKS = {SPRINGS.key: SPRINGS}


def pack_named(key: str) -> Optional[Pack]:
    return PACKS.get((key or "").strip().lower())


# ── reading an enquiry ───────────────────────────────────────────────────────

def _number_near(text: str, name: str) -> Optional[tuple]:
    """(value, matched words) for a number written just after or just before one of a field's names."""
    after = re.search(r"(?:%s)%s%s\s*(?:mm\b)?" % (name, _AFTER, NUMBER), text, re.I)
    if after:
        return after.group(1), after.group(0).strip()
    before = re.search(r"(?:Ø|ø)?\s*%s\s*(?:mm)?\s*(?:%s)" % (NUMBER, name), text, re.I)
    if before:
        return before.group(1), before.group(0).strip()
    return None


def read_specs(text: str, pack: Pack = SPRINGS) -> dict:
    """{field key: Reading} for every field the enquiry states. Order of the names in each field matters: the specific spelling
    ("total coils") is tried before the loose one ("coils")."""
    text = (text or "").replace("Ø", "Ø")
    out = {}
    for f in pack.fields:
        if f.kind == "choice":
            for canonical, pattern in f.choices:
                m = re.search(pattern, text, re.I)
                if m:
                    out[f.key] = Reading(canonical, m.group(0))
                    break
            continue
        for name in f.names:
            found = _number_near(text, name)
            if found:
                value = _dec(found[0])
                if value is not None and value > 0:
                    out[f.key] = Reading(value, found[1])
                    break
    return out


_SEGMENT_START = re.compile(r"^\s*(?:\(?\d{1,2}[.)\]]\s|(?:spring|item|sr\.?|no\.?)\s*#?\d+\b|[-•*]\s)", re.I)
SIZE_KEYS = ("wire", "od", "id", "free_length", "total_coils", "active_coils")


def _segments(text: str) -> list:
    """The enquiry cut into one piece per item: a blank line, a numbered line ("1.", "2)", "Spring 3"), or a bullet starts a new piece."""
    pieces, current = [], []
    for line in (text or "").splitlines():
        if not line.strip():
            if current:
                pieces.append("\n".join(current))
                current = []
            continue
        if _SEGMENT_START.match(line) and current:
            pieces.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        pieces.append("\n".join(current))
    return pieces


def read_many(text: str, pack: Pack = SPRINGS) -> list:
    """One readings dict per spring when an enquiry describes several (Springs3d and Setell read a list; competitor gap G11, docs/INQUIRY_COMPETITOR_GAP.md).

    A piece counts as a spring when it states at least two sizes (wire, OD, ID, free length, coils). What the enquiry says once for all ("all in SS 304,
    ground ends") is shared with every piece that did not say it itself. Fewer than two such pieces: [the old whole-enquiry reading], so a single spring
    behaves exactly as before. The same spring read twice counts once. Never guesses a size: a size one piece lacks stays empty for the owner."""
    whole = read_specs(text, pack)
    found, seen = [], set()
    for piece in _segments(text):
        got = read_specs(piece, pack)
        if sum(1 for k in SIZE_KEYS if k in got) >= 2:
            # The same spring read twice (the mail is quoted in the register's notes and in the history) is one spring.
            key = tuple(sorted((k, str(v.value)) for k, v in got.items() if k in SIZE_KEYS or k == "quantity"))
            if key not in seen:
                seen.add(key)
                found.append(got)
    if len(found) < 2:
        return [whole]
    for got in found:
        for f in pack.fields:
            if f.kind == "choice" and f.key not in got and f.key in whole:
                got[f.key] = whole[f.key]
    return found


# ── geometry ─────────────────────────────────────────────────────────────────

def material_named(name: str, materials: Optional[list] = None) -> Optional[Material]:
    materials = materials or SPRING_MATERIALS
    key = (name or "").strip().lower()
    return next((m for m in materials if m.name.lower() == key), None) or next(
        (m for m in materials if m.pattern and re.search(m.pattern, key, re.I)), None)


@dataclass
class SpringFigures:
    wire: Optional[Decimal] = None
    od: Optional[Decimal] = None
    id: Optional[Decimal] = None
    mean: Optional[Decimal] = None
    total_coils: Optional[Decimal] = None
    active_coils: Optional[Decimal] = None
    weight_kg: Optional[Decimal] = None
    rate_n_per_mm: Optional[Decimal] = None
    missing: list = field(default_factory=list)          # labels the owner must give before a weight can be worked out
    worked_out: list = field(default_factory=list)       # "ID = OD − 2 × wire" lines, shown so the owner can check


def spring_figures(values: dict, materials: Optional[list] = None) -> SpringFigures:
    """Fill in what follows from what was given — wire from OD and ID, ID from OD and wire, active coils from total — then the weight of
    one spring and, for checking, its rate. `values` holds Decimals (or numbers / text) keyed like the pack's fields."""
    v = {k: _dec(values.get(k)) for k in ("wire", "od", "id", "total_coils", "active_coils")}
    out = SpringFigures()
    wire, od, inner = v["wire"], v["od"], v["id"]
    if wire is None and od is not None and inner is not None and od > inner:
        wire = (od - inner) / 2
        out.worked_out.append("wire = (OD − ID) ÷ 2 = %s mm" % _fmt(wire))
    if od is None and inner is not None and wire is not None:
        od = inner + 2 * wire
        out.worked_out.append("OD = ID + 2 × wire = %s mm" % _fmt(od))
    if inner is None and od is not None and wire is not None:
        inner = od - 2 * wire
        out.worked_out.append("ID = OD − 2 × wire = %s mm" % _fmt(inner))
    total, active = v["total_coils"], v["active_coils"]
    if active is None and total is not None:
        active = total - 2 if total > 2 else total
    if total is None and active is not None:
        total = active + 2
        out.worked_out.append("total coils = active + 2 = %s" % _fmt(total))
    out.wire, out.od, out.id, out.total_coils, out.active_coils = wire, od, inner, total, active
    if wire is None:
        out.missing.append("Wire dia")
    if od is None:
        out.missing.append("OD")
    if total is None:
        out.missing.append("Total coils")
    if out.missing:
        return out
    out.mean = od - wire
    material = material_named(str(values.get("material") or ""), materials) or material_named("Spring steel")
    length_mm = Decimal(str(math.pi)) * out.mean * total
    volume_m3 = Decimal(str(math.pi)) * (wire / 2000) ** 2 * (length_mm / 1000)
    out.weight_kg = (volume_m3 * material.density).quantize(Decimal("0.00001"))
    if active and active > 0 and out.mean > 0:
        out.rate_n_per_mm = (material.shear_modulus * wire ** 4 / (8 * out.mean ** 3 * active)).quantize(Decimal("0.01"))
    return out


def feasibility(values: dict, materials: Optional[list] = None) -> list:
    """What does not add up in a compression spring's sizes (Springs3d checks the same: competitor gap G14, docs/INQUIRY_COMPETITOR_GAP.md). Plain sentences, in
    the order a spring maker would check them, for the owner to read before quoting. WARN, NEVER BLOCK: the owner may know better; nothing here changes a size or a price.

      · OD, ID and wire disagree (OD − ID should be 2 × wire);
      · the wire is so thick the spring has no hole (ID would be zero or less);
      · spring index D/d (mean diameter over wire) outside 4–12: below 4 is hard to coil, above 12 tangles and buckles;
      · solid height (total coils × wire) not below the free length: the spring could not move.
    """
    v = {k: _dec(values.get(k)) for k in ("wire", "od", "id", "free_length", "total_coils")}
    fig = spring_figures(values, materials)
    wire, od, inner = fig.wire, fig.od, fig.id
    out = []
    if v["wire"] is not None and v["od"] is not None and v["id"] is not None:
        if abs((v["od"] - v["id"]) - 2 * v["wire"]) > Decimal("0.05"):
            out.append("OD %s, ID %s and wire %s do not agree: OD − ID should be 2 × wire (%s)." % (
                _fmt(v["od"]), _fmt(v["id"]), _fmt(v["wire"]), _fmt(2 * v["wire"])))
    if wire is not None and od is not None and od <= 2 * wire:
        out.append("The wire (%s mm) is as thick as half the OD (%s mm): there is no hole through the spring." % (_fmt(wire), _fmt(od)))
        return out
    if fig.mean is not None and wire:
        index = fig.mean / wire
        if index < 4:
            out.append("Spring index %s (mean diameter ÷ wire) is below 4: very hard to coil without cracking." % _fmt(index.quantize(Decimal("0.1"))))
        elif index > 12:
            out.append("Spring index %s (mean diameter ÷ wire) is above 12: thin for its size, it will tangle and buckle." % _fmt(index.quantize(Decimal("0.1"))))
    if wire is not None and fig.total_coils is not None and v["free_length"] is not None:
        solid = fig.total_coils * wire
        if solid >= v["free_length"]:
            out.append("Solid height %s mm (%s coils × %s mm) is not below the free length %s mm: this spring could not move." % (
                _fmt(solid), _fmt(fig.total_coils), _fmt(wire), _fmt(v["free_length"])))
    return out


def _fmt(value) -> str:
    d = _dec(value)
    if d is None:
        return ""
    text = f"{d.normalize():f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def describe(values: dict, pack: Pack = SPRINGS) -> str:
    """One quotation line in the pack's wording; a part that is not known is left out, never printed as a blank."""
    parts = {k: _fmt(v) if pack.field(k) and pack.field(k).kind == "number" else str(v or "") for k, v in values.items()}
    if pack is SPRINGS:
        pieces = [f"{parts.get('type') or 'Compression'} spring"]
        for key, words in (("wire", "wire {} mm"), ("od", "OD {} mm"), ("id", "ID {} mm"), ("free_length", "FL {} mm"),
                           ("total_coils", "{} coils")):
            if parts.get(key):
                pieces.append(words.format(parts[key]))
        for key in ("material", "ends", "finish"):
            if parts.get(key):
                pieces.append(parts[key])
        return ", ".join(pieces)
    return pack.wording.format(**{f.key: parts.get(f.key, "") for f in pack.fields})


# ── the formula sheet ────────────────────────────────────────────────────────

SPRING_COSTS = [("Coiling", "per_piece", 0), ("End grinding", "per_piece", 0), ("Heat treatment", "per_kg", 0),
                ("Finish / plating", "per_kg", 0), ("Setup", "per_lot", 0), ("Overheads", "percent", 0), ("Margin", "percent", 0)]


@dataclass
class FormulaSheet:
    costs: list                         # core.quoting.CostLine, in the sheet's order
    materials: list                     # Material, with the customer's density and rate per kg


class FormulaSheetError(ValueError):
    pass


def write_formula_sheet(path: str, pack: Pack = SPRINGS) -> str:
    """The Excel the customer fills once: Costs (name, basis, rate — what core.quoting reads) first, Materials (grade, density, rate per kg)
    second, and a short How-to. Rates are left at 0 for them to replace."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    book = Workbook()
    costs = book.active
    costs.title = "Costs"
    costs.append(["Charge", "Basis", "Rate"])
    for row in SPRING_COSTS:
        costs.append(list(row))
    mats = book.create_sheet("Materials")
    mats.append(["Material", "Density (kg/m3)", "Rate (Rs per kg)"])
    for m in pack.materials:
        mats.append([m.name, float(m.density), 0])
    how = book.create_sheet("How to fill")
    for line in ("Costs: one row per charge. Basis is per_kg (times the weight of one %s), per_piece, per_lot (once per order) or "
                 "percent (of everything above it). Keep the order you work it out in." % pack.item_name,
                 "Materials: your rate per kg for each grade. The material named in the enquiry picks its row; its density gives the "
                 "weight and its rate becomes the first cost line.",
                 "Add rows for anything else you charge. Prism shows every line of the working on the quote before you send it."):
        how.append([line])
    for sheet in (costs, mats):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        sheet.column_dimensions["A"].width = 26
        sheet.column_dimensions["B"].width = 18
        sheet.column_dimensions["C"].width = 18
    how.column_dimensions["A"].width = 120
    book.save(path)
    return path


def read_formula_sheet(path: str, quoting, pack: Pack = SPRINGS) -> FormulaSheet:
    """The customer's costs (as core.quoting cost lines) and materials. `quoting` is core.quoting (CB.get_quoting())."""
    from openpyxl import load_workbook
    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:                                    # noqa: BLE001
        raise FormulaSheetError("Couldn't open the formula sheet: %s" % exc) from None
    names = {s.lower(): s for s in book.sheetnames}
    if "costs" not in names:
        raise FormulaSheetError("The formula sheet has no Costs tab.")
    costs = quoting.load_cost_lines(path)                        # the first tab, read the way every cost sheet is read
    materials = []
    if "materials" in names:
        defaults = {m.name.lower(): m for m in pack.materials}
        for row in list(book[names["materials"]].iter_rows(values_only=True))[1:]:
            if not row or not row[0]:
                continue
            name = str(row[0]).strip()
            base = defaults.get(name.lower()) or material_named(name, pack.materials)
            density = _dec(row[1] if len(row) > 1 else None) or (base.density if base else Decimal(7850))
            rate = _dec(row[2] if len(row) > 2 else None) or Decimal(0)
            materials.append(Material(name, density, base.shear_modulus if base else Decimal(79300),
                                      base.pattern if base else re.escape(name.lower()), rate))
    book.close()
    return FormulaSheet(costs, materials or list(pack.materials))


def cost_lines_for(sheet: FormulaSheet, material_name: str, quoting) -> list:
    """The cost sheet for one job: the chosen material's wire cost per kg first (when the sheet gives it a rate), then the customer's
    own lines in their order."""
    material = material_named(material_name, sheet.materials)
    lines = []
    if material is not None and material.rate_per_kg > 0:
        lines.append(quoting.CostLine("Wire — %s" % material.name, quoting.PER_KG, material.rate_per_kg))
    return lines + list(sheet.costs)
