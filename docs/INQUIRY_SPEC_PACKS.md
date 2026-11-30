# Inquiry — quotation details and product spec packs

29-Nov-2026. From the cofounder, about a spring maker: recognise ID, OD and the rest in their enquiries, run them through a formula sheet,
and send a quotation in a proper format — built so it does not look made for one client, and can be given to the next similar customer.
The "quotation template" PDF he shared is a sample TallyPrime-style quotation (fictional company), used here as the list of what a
professional Indian quotation carries.

## What exists today

- Setup (`addons/inquiry/setup.py`), step 3 "Your terms": company name, sign-off, GST %, validity, payment, delivery.
- Pricing: a rate list, or a cost sheet (`core.quoting.load_cost_lines`: name, basis `per_kg` / `per_piece` / `per_lot` / `percent`, rate).
  The quote window asks for "weight each" by hand on the cost-sheet route.
- Geometry already in the engine: `core.quoting.spring_wire_weight_kg(wire_dia_mm, outer_dia_mm, total_coils, material)`.
- The PDF (`addons/inquiry/documents.py`): company name, number, dates, a table, subtotal, one GST line, delivery, payment, sign-off.

## Part 1 — quotation details (every customer, every industry)

A new setup step, **"Quotation details"**, saved to `cfg["inquiry"]["profile"]`. Empty = today's plain PDF, so nothing changes for anyone
who skips it.

| Group | Fields |
|---|---|
| Your company | address, GSTIN, state (with its GST code), phone, e-mail, PAN, logo (optional image) |
| Numbering | how the number is printed, e.g. `AEW/QTN/{fy}/{n}` → `AEW/QTN/26-27/0147` (files keep Prism's own `QTN-26-27-0147` name) |
| Money | bank name, account number, IFSC, branch, UPI ID, advance % asked with the order |
| Defaults | packing & forwarding % (HSN 9985), dispatched through, prepared by (name, phone) |
| Fixed text | terms & conditions (one per line, numbered on the PDF), jurisdiction city |

The PDF then carries what the sample shows: the company block, quotation number and date, the enquiry reference, valid till, payment
and delivery terms, the buyer block, a subject line, the items (HSN, quantity, rate, amount), packing & forwarding, **CGST + SGST when the
buyer is in the seller's state and IGST otherwise** (the buyer's state is picked on the quote window, defaulting to the seller's),
the total in words, PAN, bank and UPI details with the advance amount, numbered terms, the declaration, "prepared by", the signatory
and the jurisdiction line.

## Part 2 — product spec packs (one per industry; springs first)

A **pack** is data, not code for one client: the fields to read from an enquiry, how one quotation line is worded, and the formula that
turns the fields into a weight. Adding gaskets or fasteners later is a new pack in `addons/inquiry/spec_packs.py`, not a change to the
quote window.

### What a pack holds

- **Fields**: key, label, unit, the spellings customers use ("ID", "I.D.", "inner dia", "bore"), required or not.
- **Line wording**: e.g. `Compression spring, wire {wire} mm, OD {od} mm, FL {fl} mm, {coils} coils, {material}`.
- **Geometry**: what can be worked out from what (for springs below), and the weight of one piece.
- **Formula sheet template**: the Excel the customer fills once (Part 3).

### The spring pack

Fields read from an enquiry (any order, any spacing, `mm` optional, `Ø` and `dia` understood):

| Field | Spellings | Unit |
|---|---|---|
| Wire diameter `d` | wire dia, wire, WD, d | mm |
| Outer diameter `OD` | OD, O.D., outer dia, outside dia | mm |
| Inner diameter `ID` | ID, I.D., inner dia, inside dia, bore | mm |
| Free length `FL` | free length, FL, L0, length | mm |
| Total coils `Nt` | total coils, coils, turns, N | — |
| Active coils `Na` | active coils, Na | — |
| Material | SS302 / SS304 / SS316, music wire, spring steel, EN42, chrome vanadium, phosphor bronze | — |
| End type | closed & ground, closed, open | — |
| Finish | zinc plated, black oxide, powder coated, oiled | — |
| Type | compression / extension / torsion | — |
| Quantity | qty, nos, pcs | nos |

Geometry (standard; each value can come from the other two):

- `d = (OD − ID) / 2`, `D (mean) = (OD + ID) / 2 = OD − d = ID + d`
- weight of one spring = `π · D · Nt` of wire of diameter `d`, times the material's density (`core.quoting.spring_wire_weight_kg`)
- active coils, when not given: `Na = Nt − 2` for closed ends
- spring rate, shown for checking (not priced): `k = G · d⁴ / (8 · D³ · Na)` N/mm, `G` per material (spring steel 79,300 N/mm²,
  stainless 69,000, phosphor bronze 41,000)

Reading is done on this computer by rules (no AI needed for numbers written as above). A field that cannot be read is left empty and
the quote window says which ones the owner must type; nothing is guessed.

## Part 3 — the formula sheet

Prism makes the sheet (Setup → Files → "Make a formula sheet"), the customer fills in their own figures, and Prism reads it back. Two tabs:

- **Costs** — the cost sheet `core.quoting` already reads: name, basis (`per_kg`, `per_piece`, `per_lot`, `percent`), rate. The template
  is pre-filled with the usual spring lines (coiling, end grinding, heat treatment, finish, setup, overheads %, margin %) at 0 for the
  customer to replace.
- **Materials** — grade, density (kg/m³), rate (₹/kg). The material the enquiry names picks its row: its density makes the weight, its
  rate becomes the first cost line ("Wire — SS302", per kg).

On the quote window, with a pack chosen: the fields read from the enquiry appear in one row of boxes, editable; the weight and the line
wording fill in by themselves; the cost-sheet working shows exactly as today. The owner checks and sends, as before.

## Setup, in order (what to ask a new customer for)

1. Their real quotation (to set the fixed text and numbering).
2. Company, tax, bank and UPI details (Part 1).
3. Their costing method → the formula sheet (Part 3), filled with them.
4. Five to ten past enquiries with the quotes they sent → check Prism's price matches theirs before going live.

## Build steps

1. `spec_packs.py`: the pack model, the spring pack, reading, geometry, line wording, the formula sheet (write and read). Tests.
2. Setup: the "Quotation details" step; the pack picker and "Make a formula sheet" on the Files step. Tests.
3. `documents.quotation_html`: the full layout when a profile is set (today's layout unchanged without one). Tests.
4. The quote window: the spec boxes, auto weight and wording, the buyer's state for the tax split. Tests and renders at 1920 / 1366.
