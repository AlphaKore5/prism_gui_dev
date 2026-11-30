"""The customer's own costing Excel, worked out by Prism (addons/inquiry/excel_calc.py), 30-Nov-2026.

The owner keeps pricing in their own sheet: Prism puts the sizes read from an enquiry into the cells they named, recalculates with its own
evaluator (the free engines are GPL / EUPL), and reads the price cell out. What must hold:
  * the result is what Excel gives for the formulas costing sheets use: arithmetic and precedence, lookups by material, slabs by size,
    quantity breaks, rounding, IF / IFERROR, SUMIF, INDEX / MATCH, sheets with spaces in their names, defined names;
  * anything not covered is named by its cell at setup, a circular reference is said, and the file itself is never written.

No network, no Qt."""
from __future__ import annotations

import hashlib
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook as XL  # noqa: E402
from openpyxl.workbook.defined_name import DefinedName  # noqa: E402

from addons.inquiry import excel_calc as E  # noqa: E402


def spring_book(path: str) -> str:
    """A spring maker's costing sheet, the way they are usually built."""
    wb = XL()
    inp = wb.active
    inp.title = "Inputs"
    for row in (("Wire dia", 2.5), ("OD", 20), ("Total coils", 8), ("Material", "SS 304"), ("Quantity", 500)):
        inp.append(list(row))
    rates = wb.create_sheet("Rate card")
    rates.append(["Material", "Density", "Rs/kg"])
    for row in (("Spring steel", 7850, 95), ("SS 304", 7930, 310), ("Music wire", 7850, 140)):
        rates.append(list(row))
    rates["E1"], rates["F1"] = "Wire from", "Coiling Rs/pc"
    for i, (wire, rate) in enumerate(((0, 0.6), (1, 0.8), (2, 1.2), (3, 1.8), (5, 3)), start=2):
        rates["E%d" % i], rates["F%d" % i] = wire, rate
    calc = wb.create_sheet("Cost sheet")
    calc["A1"], calc["B1"] = "Mean dia", "=Inputs!B2-Inputs!B1"
    calc["A2"], calc["B2"] = "Wire length mm", "=PI()*B1*Inputs!B3"
    calc["A3"], calc["B3"] = "Density", "=VLOOKUP(Inputs!B4,'Rate card'!A2:C4,2,FALSE)"
    calc["A4"], calc["B4"] = "Weight kg", "=PI()*(Inputs!B1/2)^2*B2*B3/10^9"
    calc["A5"], calc["B5"] = "Material Rs", "=B4*INDEX('Rate card'!C2:C4,MATCH(Inputs!B4,'Rate card'!A2:A4,0))"
    calc["A6"], calc["B6"] = "Coiling Rs", "=VLOOKUP(Inputs!B1,'Rate card'!E2:F6,2,TRUE)"
    calc["A7"], calc["B7"] = "Qty factor", "=IF(Inputs!B5>=1000,0.9,IF(Inputs!B5>=500,0.95,1))"
    calc["A8"], calc["B8"] = "Margin", 0.25
    calc["A9"], calc["B9"] = "Price per piece", "=ROUND((B5+B6)*(1+Margin)*B7,2)"
    calc["A10"], calc["B10"] = "Order value", "=B9*Inputs!B5"
    wb.defined_names["Margin"] = DefinedName("Margin", attr_text="'Cost sheet'!$B$8")
    wb.save(path)
    return path


class WorkingOutTheirSheet(unittest.TestCase):
    def setUp(self):
        self.path = spring_book(os.path.join(tempfile.mkdtemp(), "costing.xlsx"))
        self.book = E.Workbook(self.path)

    def expected_price(self, wire, od, coils, rate_kg, density, coiling, qty):
        mean = od - wire
        weight = math.pi * (wire / 2) ** 2 * (math.pi * mean * coils) * density / 1e9
        factor = 0.9 if qty >= 1000 else 0.95 if qty >= 500 else 1
        return round((weight * rate_kg + coiling) * 1.25 * factor + 1e-12, 2)

    def test_the_price_is_what_their_formulas_give(self):
        out = self.book.calculate(["'Cost sheet'!B9", "'Cost sheet'!B4"])
        self.assertAlmostEqual(out["'Cost sheet'!B4"], math.pi * 1.25 ** 2 * (math.pi * 17.5 * 8) * 7930 / 1e9, places=9)
        self.assertEqual(out["'Cost sheet'!B9"], self.expected_price(2.5, 20, 8, 310, 7930, 1.2, 500))

    def test_new_sizes_go_in_and_the_slabs_and_breaks_follow(self):
        out = self.book.calculate(["'Cost sheet'!B9", "'Cost sheet'!B10"],
                                  {"Inputs!B1": 3.2, "Inputs!B2": 25, "Inputs!B3": 10, "Inputs!B4": "music wire", "Inputs!B5": 2000})
        price = self.expected_price(3.2, 25, 10, 140, 7850, 1.8, 2000)
        self.assertEqual(out["'Cost sheet'!B9"], price)               # coiling slab 3–5 mm, 10% off at 2000, case-blind material
        self.assertAlmostEqual(out["'Cost sheet'!B10"], price * 2000)

    def test_the_file_is_never_written(self):
        before = hashlib.sha256(open(self.path, "rb").read()).hexdigest()
        self.book.calculate(["'Cost sheet'!B9"], {"Inputs!B1": 9})
        self.assertEqual(hashlib.sha256(open(self.path, "rb").read()).hexdigest(), before)

    def test_an_unknown_material_is_na_and_iferror_catches_it(self):
        out = self.book.calculate(["'Cost sheet'!B9"], {"Inputs!B4": "Titanium"})
        self.assertEqual(out["'Cost sheet'!B9"], E.NA)

    def test_nothing_unsupported_in_a_normal_sheet(self):
        self.assertEqual(self.book.problems(["'Cost sheet'!B9", "'Cost sheet'!B10"]), [])


class TheFormulas(unittest.TestCase):
    def calc(self, formula, cells=None):
        wb = XL()
        ws = wb.active
        ws.title = "S"
        for ref, value in (cells or {}).items():
            ws[ref] = value
        ws["Z1"] = formula
        path = os.path.join(tempfile.mkdtemp(), "f.xlsx")
        wb.save(path)
        return E.Workbook(path).calculate(["S!Z1"])["S!Z1"]

    def test_precedence_like_excel(self):
        self.assertEqual(self.calc("=-2^2"), 4.0)                    # unary minus binds tighter than ^, as in Excel
        self.assertEqual(self.calc("=2+3*4^2/8-1"), 7.0)
        self.assertEqual(self.calc("=50%*10"), 5.0)
        self.assertEqual(self.calc('="Rs "&ROUND(12.345,2)'), "Rs 12.35")
        self.assertIs(self.calc("=1+1=2"), True)

    def test_rounding_the_way_excel_rounds(self):
        self.assertEqual(self.calc("=ROUND(2.5,0)"), 3.0)              # half away from zero, not banker's
        self.assertEqual(self.calc("=ROUND(-2.5,0)"), -3.0)
        self.assertEqual(self.calc("=ROUNDUP(1.231,2)"), 1.24)
        self.assertEqual(self.calc("=ROUNDDOWN(1.239,2)"), 1.23)
        self.assertEqual(self.calc("=CEILING(7.1,0.5)"), 7.5)
        self.assertEqual(self.calc("=MROUND(7.3,0.5)"), 7.5)

    def test_ranges_lookups_and_conditions(self):
        cells = {"A1": "SS 304", "A2": "EN42", "A3": "SS 304", "B1": 10, "B2": 20, "B3": 30}
        self.assertEqual(self.calc("=SUM(B1:B3)", cells), 60.0)
        self.assertEqual(self.calc('=SUMIF(A1:A3,"SS*",B1:B3)', cells), 40.0)
        self.assertEqual(self.calc('=COUNTIF(B1:B3,">=20")', cells), 2.0)
        self.assertEqual(self.calc('=INDEX(B1:B3,MATCH("en42",A1:A3,0))', cells), 20.0)
        self.assertEqual(self.calc('=XLOOKUP("EN42",A1:A3,B1:B3)', cells), 20.0)
        self.assertEqual(self.calc('=IFERROR(VLOOKUP("X",A1:B3,2,FALSE),"none")', cells), "none")
        self.assertEqual(self.calc("=IF(B1>5,B2,B3)", cells), 20.0)
        self.assertEqual(self.calc("=MAX(B1:B3)-MIN(B1:B3)", cells), 20.0)
        self.assertEqual(self.calc("=SUMPRODUCT(B1:B3,B1:B3)", cells), 1400.0)
        self.assertEqual(self.calc("=B1/0", cells), E.DIV0)

    def test_something_not_covered_is_named_by_its_cell(self):
        wb = XL()
        ws = wb.active
        ws.title = "Calc"
        ws["A1"], ws["A2"] = 5, "=OFFSET(A1,0,0)*2"
        ws["A3"] = "=A2+1"
        path = os.path.join(tempfile.mkdtemp(), "f.xlsx")
        wb.save(path)
        self.assertEqual(E.Workbook(path).problems(["Calc!A3"]), ["Calc!A2 uses OFFSET"])

    def test_a_circular_reference_is_said(self):
        wb = XL()
        ws = wb.active
        ws.title = "C"
        ws["A1"], ws["A2"] = "=A2+1", "=A1+1"
        path = os.path.join(tempfile.mkdtemp(), "f.xlsx")
        wb.save(path)
        with self.assertRaises(E.ExcelCalcError) as caught:
            E.Workbook(path).calculate(["C!A1"])
        self.assertIn("circular", str(caught.exception))

    def test_addresses_with_and_without_a_sheet(self):
        self.assertEqual(E.split_ref("'Cost sheet'!$B$9", "X"), ("Cost sheet", "B9"))
        self.assertEqual(E.split_ref("b3", "Inputs"), ("Inputs", "B3"))
        self.assertEqual(E.ref_text("Cost sheet", "B9"), "'Cost sheet'!B9")


if __name__ == "__main__":
    unittest.main()
