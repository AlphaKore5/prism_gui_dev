"""Formulas added to the writer's finished workbook, never changing a figure.

The tables here are from different trades on purpose: the step works from
column headings and arithmetic, not from any one product."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import openpyxl                                           # noqa: E402
from PySide6.QtWidgets import QApplication                # noqa: E402

from addons.boq.workers import CadPeekWorker              # noqa: E402
CadPeekWorker.start = lambda self: None
from addons.boq import dialog as BD                       # noqa: E402
from addons.boq import live_formulas as L                 # noqa: E402

_app = QApplication.instance() or QApplication([])


def book(*tables) -> str:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BOQ"
    for table in tables:
        for row in table:
            ws.append(list(row))
        ws.append([None])
    path = os.path.join(tempfile.mkdtemp(), "boq.xlsx")
    wb.save(path)
    return path


def cells(path, sheet="BOQ"):
    return openpyxl.load_workbook(path)[sheet]


PARTS = (
    ("Sr", "Description", "Material", "Cut L (mm)", "Cut W (mm)", "Thk (mm)", "Qty",
     "Wt/Pc (kg)", "Total Wt (kg)"),
    (1, "Table top", "SS304", 1300, 700, 1.5, 2, 10.82, 21.65),
    (2, "Leg", "MS SHS 40x40x2", 900, None, None, 4, 2.15, 8.59),
    (3, "Hinge", "bought-out", None, None, None, 6, None, None),
    ("", "TOTAL", "", None, None, None, None, None, 30.24),
)


class FiguresBecomeFormulasAndStayTheSame(unittest.TestCase):
    def test_pieces_line_totals_and_the_total_row(self):
        path = book(PARTS)
        added, wrong = L.add(path)
        self.assertEqual((added, wrong), (5, 0))
        ws = cells(path)
        self.assertEqual(ws["H2"].value, "=D2*E2*F2*7930/1000000000")
        self.assertEqual(ws["I2"].value, "=H2*G2")
        self.assertTrue(ws["H3"].value.startswith("=(40*40-"))
        self.assertEqual(ws["I5"].value, "=SUM(I2:I4)")
        self.assertIsNone(ws["H4"].value)

    def test_per_unit_and_all_units_with_the_unit_count_not_in_a_column(self):
        path = book((
            ("Part", "Qty per unit", "Wt/Pc (kg)", "Total Wt per unit (kg)",
             "Total Wt, all units (kg)"),
            ("Bracket", 4, 0.5, 2, 6), ("Plate", 1, 8.4, 8.4, 25.2), ("Pin", 2, 0.25, 0.5, 1.5)))
        self.assertEqual(L.add(path), (6, 0))
        ws = cells(path)
        self.assertEqual((ws["D2"].value, ws["E2"].value), ("=C2*B2", "=D2*3"))

    def test_gross_from_net_and_wastage(self):
        path = book((("Raw material", "Net Qty", "Net Wt (kg)", "Wastage", "Gross Wt (kg)"),
                     ("Steel plate", 4.2, 100, "10%", 110), ("Rod", 12, 20, "10%", 22),
                     ("Total", None, 120, None, 132)))
        added, wrong = L.add(path)
        self.assertEqual(wrong, 0)
        ws = cells(path)
        self.assertEqual((ws["E2"].value, ws["C4"].value, ws["E4"].value),
                         ("=C2*(1+0.1)", "=SUM(C2:C3)", "=SUM(E2:E3)"))

    def test_a_calculation_typed_as_text(self):
        path = book((("Part", "Material", "Weight (kg)"),
                     ("Panel", "SS", "0.74×0.71×2×7.93 = 8.33")))
        self.assertEqual(L.add(path), (1, 0))
        self.assertEqual(cells(path)["C2"].value, "=0.74*0.71*2*7.93")


class CalculationsLeftAsText(unittest.TestCase):
    def test_one_with_only_numbers_becomes_a_formula_and_feeds_the_totals(self):
        path = book((("Part", "Qty", "Wt/Pc (kg)", "Total Wt (kg)"),
                     ("Bench top", 2, " =1070*550/1000000*1.219*7.93", 11.38)))
        self.assertEqual(L.add(path)[1], 0)
        ws = cells(path)
        self.assertEqual((ws["C2"].value, ws["C2"].data_type),
                         ("=1070*550/1000000*1.219*7.93", "f"))
        self.assertEqual(ws["D2"].value, "=C2*B2")

    def test_one_with_a_name_in_it_is_left_alone(self):
        for text in (" =L*1", " =M*40", " ={qty}*2", " =L{r}*1", " =TO CONFIRM", " =2**99999"):
            path = book((("Part", "Qty", "Weight (kg)"), ("A", 1, text)))
            self.assertEqual(L.add(path), (0, 0), text)


class WhatDoesNotAddUpIsMarkedNotChanged(unittest.TestCase):
    def test_wrong_line_total_wrong_sum_wrong_written_sum(self):
        path = book((("Part", "Qty", "Wt/Pc (kg)", "Total Wt (kg)"),
                     ("A", 3, 8.4, 20.0), ("B", 2, 1.0, 2.0), ("Total", None, None, 40.0)),
                    (("Note", "Material", "Weight (kg)"), ("C", "MS", "25.2 + 14.1 = 43.0")))
        added, wrong = L.add(path)
        self.assertEqual(wrong, 3)
        ws = cells(path)
        self.assertEqual((ws["D2"].value, ws["D4"].value, ws["C7"].value),
                         (20, 40, "25.2 + 14.1 = 43.0"))
        self.assertIn("25.2", ws["D2"].comment.text)
        listed = [r[1] for r in cells(path, L.CHECK_SHEET).iter_rows(values_only=True) if r[1]]
        self.assertEqual(sorted(listed[1:]), ["C7", "D2", "D4"])

    def test_rounding_is_not_called_a_mistake(self):
        path = book((("Part", "Qty", "Wt/Pc (kg)", "Total Wt (kg)"), ("A", 12, 2.12, 25.38)))
        self.assertEqual(L.add(path), (0, 0))

    def test_a_gross_worked_from_the_unrounded_net_is_not_a_mistake(self):
        path = book((("Raw material", "Net Wt (kg)", "Wastage", "Gross Wt (kg)"),
                     ("Sheet", 100.96, "10%", 111.05), ("Rod", 20, "10%", 22),
                     ("Bar", 30, "10%", 33)))
        self.assertEqual(L.add(path)[1], 0)

    def test_an_unclear_quantity_heading_is_never_doubted(self):
        path = book((("Part", "Qty", "Wt/Pc (kg)", "Total Wt per unit (kg)"), ("A", 3, 8.4, 8.4),
                     ("B", 3, 4.7, 99)))
        self.assertEqual(L.add(path)[1], 0)


class WeightsThatDoNotMatchTheirOwnSize(unittest.TestCase):
    """30 Nov 2026, a trolley test: shelves at 5.7 kg where 1000 x 700 x 1.2 mm
    of stainless is 6.66, and nothing said so."""

    def test_a_sheet_weight_far_from_its_size_is_marked(self):
        path = book((("Part", "Cut L (mm)", "Cut W (mm)", "Thk (mm)", "Qty", "Wt/Pc (kg)"),
                     ("Shelf", 1000, 700, 1.2, 2, 5.7), ("Back", 1000, 500, 1.2, 1, 4.76)))
        added, wrong = L.add(path)
        self.assertEqual(wrong, 1)
        ws = cells(path)
        self.assertEqual(ws["F2"].value, 5.7)
        self.assertTrue(ws["F3"].value.startswith("="))
        self.assertIn("6.59", ws["F2"].comment.text)

    def test_gauge_in_words_and_a_grade_number_are_read_right(self):
        path = book((("Part", "Material", "Cut L (mm)", "Cut W (mm)", "Qty", "Wt/Pc (kg)"),
                     ("Top", "SS304 19 SWG", 1070, 550, 1, 4.741),
                     ("Door", "SS304 18 SWG", 423, 480, 15, 1.963)))
        self.assertEqual(L.add(path), (2, 0))
        path = book((("Part", "Material", "Cut L (mm)", "Qty", "Wt/Pc (kg)"),
                     ("Post", "SS304 SHS 38.1 SHS 2", 914, 4, 2.09)))
        self.assertEqual(L.add(path)[1], 0)

    def test_small_differences_and_parts_with_no_size_are_left_alone(self):
        path = book((("Part", "Cut L (mm)", "Cut W (mm)", "Thk (mm)", "Qty", "Wt/Pc (kg)"),
                     ("Shelf", 1000, 700, 1.2, 2, 6.8), ("Castor", None, None, None, 4, 0.4)))
        self.assertEqual(L.add(path)[1], 0)


class TwoColumnTables(unittest.TestCase):
    def test_a_total_that_does_not_add_up_is_marked(self):
        path = book((("Component", "Net wt per unit (kg)"), ("Top", 5.687), ("Sides", 21.2608),
                     ("Doors", 22.497), ("Total per unit (net)", 60.0)))
        self.assertEqual(L.add(path)[1], 1)


class LeftAlone(unittest.TestCase):
    def test_nothing_to_add_leaves_the_file_untouched(self):
        path = book((("Sr", "Description", "Qty"), (1, "Excavation", 40)))
        before = open(path, "rb").read()
        self.assertEqual(L.add(path), (0, 0))
        self.assertEqual(open(path, "rb").read(), before)

    def test_formulas_already_there_stay(self):
        path = book((("Part", "Qty", "Wt/Pc (kg)", "Total Wt (kg)"), ("A", 3, 2, "=B2*C2")))
        L.add(path)
        self.assertEqual(cells(path)["D2"].value, "=B2*C2")


class OnlyForGeneralJobsAndNeverBlocking(unittest.TestCase):
    def finish(self, industry, side_effect=None):
        d = BD.BoqDialog({"api_key": "k", "openrouter_api_key": "sk-or-test"}, [], None, mode="boq")
        d.industry_combo.setCurrentText(industry)
        d.format_combo.setCurrentIndex(d.format_combo.findData("xlsx"))
        d._worker = mock.Mock()
        done = []
        with mock.patch.object(BD.CB.config, "save"), \
                mock.patch.object(BD.live_formulas, "add", side_effect=side_effect) as add:
            d._on_prism_agent_done("recheck", "Prism Agent Claude",
                                   "| Part | Qty |\n|---|---|\n| A | 2 |",
                                   lambda r, l: done.append(r))
        return add, done, d

    def test_general_gets_the_step_hvac_and_elv_do_not(self):
        self.assertTrue(self.finish("General")[0].called)
        for trade in ("HVAC", "ELV"):
            self.assertFalse(self.finish(trade)[0].called, trade)

    def test_a_failure_there_still_delivers_the_boq(self):
        _add, done, d = self.finish("General", side_effect=ValueError("odd sheet"))
        self.assertEqual(len(done), 1)
        self.assertTrue(os.path.exists(d._deliverable_path))


if __name__ == "__main__":
    unittest.main()
