"""The smooth progress bar: real widgets rendered offscreen, then scanned for
gaps. The owner disliked the chunky block bar (red blocks with gaps) in the
'Sending to Prism AI' panel and the stage strip under it."""
from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import theme  # noqa: E402
from widgets.loader import Loader  # noqa: E402
from widgets.smooth_bar import SmoothBar  # noqa: E402

_app = QApplication.instance() or QApplication([])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RED = QColor(theme.BRAND_RED)
W = 300


def _is_red(c: QColor) -> bool:
    return (abs(c.red() - RED.red()) < 40 and c.green() < 90 and c.blue() < 90)


def _row(img: QImage, y: int) -> list:
    return [_is_red(QColor(img.pixel(x, y))) for x in range(img.width())]


def _runs(flags: list) -> list:
    """(start, length) of each run of red pixels."""
    out, start = [], None
    for x, f in enumerate(flags + [False]):
        if f and start is None:
            start = x
        elif not f and start is not None:
            out.append((start, x - start))
            start = None
    return out


def _bar(value, hi=100, lo=0, width=W) -> QImage:
    b = SmoothBar()
    b.resize(width, 6)
    b.setRange(lo, hi)
    b.setValue(value)
    return b.grab().toImage()


class TheFillIsOneContinuousBar(unittest.TestCase):
    def test_fill_is_a_single_unbroken_run_at_every_value(self):
        for v in (5, 25, 50, 75, 99, 100):
            runs = _runs(_row(_bar(v), 3))
            self.assertEqual(len(runs), 1, f"value {v}: gaps in the fill {runs}")
            start, length = runs[0]
            self.assertLessEqual(start, 1)
            self.assertAlmostEqual(length, W * v / 100, delta=4)

    def test_the_track_is_the_light_neutral_and_the_fill_is_brand_red(self):
        img = _bar(50)
        self.assertTrue(_is_red(QColor(img.pixel(40, 3))))
        right = QColor(img.pixel(W - 40, 3))
        self.assertEqual(right.name().lower(), theme.NEUTRAL[200].lower())

    def test_a_count_range_has_no_block_boundaries(self):
        # 3 of 7 used to draw 3 blocks; now it is one bar 3/7 long
        runs = _runs(_row(_bar(3, hi=7), 3))
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0][1], W * 3 / 7, delta=4)

    def test_value_is_clamped_and_empty_draws_no_fill(self):
        self.assertEqual(_runs(_row(_bar(0), 3)), [])
        runs = _runs(_row(_bar(500), 3))
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0][1], W, delta=3)


class TheProgressBarSurface(unittest.TestCase):
    def test_answers_the_qprogressbar_calls(self):
        b = SmoothBar()
        b.setRange(0, 8)
        b.setValue(2)
        b.setTextVisible(False)
        self.assertEqual((b.minimum(), b.maximum(), b.value()), (0, 8, 2))
        self.assertEqual(b.fraction, 0.25)
        b.setRange(0, 0)
        self.assertIsNone(b.fraction)


class TheFillEasesWhileShown(unittest.TestCase):
    def test_it_glides_rather_than_jumps_and_lands_exactly(self):
        host = QWidget()
        b = SmoothBar(host)
        b.resize(W, 6)
        b.setRange(0, 100)
        host.show()
        b.setValue(0)
        b.setValue(100)
        QTest.qWait(40)
        mid = b.shown_fraction
        self.assertTrue(0.0 < mid < 1.0, mid)
        for _ in range(60):
            if b.shown_fraction == 1.0:
                break
            QTest.qWait(30)
        self.assertEqual(b.shown_fraction, 1.0)
        self.assertFalse(b._tick.isActive())      # idle once it has arrived
        host.close()

    def test_a_hidden_bar_just_shows_the_value(self):
        b = SmoothBar()
        b.setRange(0, 100)
        b.setValue(70)
        self.assertEqual(b.shown_fraction, 0.7)


class TheUnknownLengthBarSlides(unittest.TestCase):
    def _pill(self, phase: float) -> list:
        b = SmoothBar()
        b.resize(W, 6)
        b.setRange(0, 0)
        b._phase = phase
        return _runs(_row(b.grab().toImage(), 3))

    def test_one_solid_pill_that_moves_across_the_track(self):
        starts = []
        for ph in (0.0, 0.25, 0.5, 0.75):
            runs = self._pill(ph)
            self.assertEqual(len(runs), 1, f"phase {ph}: {runs}")
            self.assertGreater(runs[0][1], 60)
            starts.append(runs[0][0])
        # out to the far end at phase 0.5, and back again
        self.assertEqual(starts[:3], sorted(starts[:3]))
        self.assertLess(starts[0], 5)
        self.assertGreater(starts[2], 100)
        self.assertEqual(starts[1], starts[3])

    def test_the_timer_runs_only_while_it_is_shown(self):
        host = QWidget()
        b = SmoothBar(host)
        b.setRange(0, 0)
        self.assertFalse(b._tick.isActive())
        host.show()
        self.assertTrue(b._tick.isActive())
        host.hide()
        self.assertFalse(b._tick.isActive())


class TheStageStripIsOneBarToo(unittest.TestCase):
    def _strip(self, stages, stage, value, hi=100):
        ld = Loader("stages", stages)
        ld.resize(W, 60)
        ld.setRange(0, hi)
        ld.setValue(value)
        ld.set_stage(stage)
        return ld.grab().toImage()

    def test_stage_strip_fill_has_no_gaps_between_stages(self):
        names = ["Measure", "Plan", "Build", "Check"]
        # two stages done, half of the third: 2.5 / 4 of the strip
        runs = _runs(_row(self._strip(names, 2, 50), 28))
        self.assertEqual(len(runs), 1, runs)
        self.assertAlmostEqual(runs[0][1], W * 2.5 / 4, delta=4)

    def test_finished_strip_is_filled_edge_to_edge(self):
        names = ["Measure", "Plan", "Build", "Check"]
        runs = _runs(_row(self._strip(names, 3, 100), 28))
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0][1], W, delta=3)

    def test_unknown_progress_keeps_finished_stages_and_slides_in_the_current(self):
        ld = Loader("stages", ["a", "b", "c", "d"])
        ld.resize(W, 60)
        ld.setRange(0, 0)
        ld.set_stage(1)
        ld._phase = 0.5
        runs = _runs(_row(ld.grab().toImage(), 28))
        self.assertEqual(len(runs), 2, runs)          # done part, then the pill
        self.assertAlmostEqual(runs[0][1], W / 4, delta=4)
        self.assertGreaterEqual(runs[1][0], W / 4)
        self.assertLessEqual(runs[1][0] + runs[1][1], W / 2 + 2)

    def test_the_bare_strip_is_smooth_as_well(self):
        ld = Loader("stages", bare=True)
        ld.resize(W, 8)
        ld.setRange(0, 5)
        ld.setValue(3)
        runs = _runs(_row(ld.grab().toImage(), 3))
        self.assertEqual(len(runs), 1)
        self.assertAlmostEqual(runs[0][1], W * 3 / 5, delta=4)

    def test_the_strip_eases_while_shown(self):
        host = QWidget()
        host.resize(W, 80)
        ld = Loader("stages", ["a", "b"], parent=host)
        ld.setRange(0, 100)
        host.show()
        ld.setValue(0)
        ld.setValue(100)
        QTest.qWait(60)
        self.assertTrue(0.0 < ld._shown < 1.0 or ld._shown == 0.5, ld._shown)
        for _ in range(80):
            if ld._shown >= 0.5:
                break
            QTest.qWait(30)
        self.assertAlmostEqual(ld._shown, 0.5, delta=0.01)   # stage 0 of 2 complete
        host.close()


class NoBlockBarIsLeft(unittest.TestCase):
    def test_the_stylesheet_chunk_has_no_block_width(self):
        qss = open(os.path.join(ROOT, "style.qss"), encoding="utf-8").read()
        chunk = qss.split("QProgressBar::chunk {", 1)[1].split("}", 1)[0]
        self.assertNotIn("width", chunk)
        self.assertNotIn("margin", chunk)

    def test_the_sending_panel_and_other_waits_use_the_smooth_bar(self):
        for rel in ("widgets/send_to_ai.py", "dialogs/component_install.py",
                    "addons/boq/converter_dialog.py"):
            src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
            self.assertNotIn("QProgressBar", src, rel)
            self.assertIn("SmoothBar()", src, rel)

    def test_the_real_sending_panel_bar_is_smooth(self):
        import tempfile
        import widgets.send_to_ai as S
        png = tempfile.mktemp(suffix=".png")
        QImage(40, 30, QImage.Format_RGB32).save(png)
        host = QWidget()
        host.resize(500, 400)
        p = S.SendingPanel(host, png)
        self.assertIsInstance(p.bar, SmoothBar)
        p.bar.setRange(0, 100)
        p.bar.setValue(60)
        p.bar.resize(300, 6)
        runs = _runs(_row(p.bar.grab().toImage(), 3))
        self.assertEqual(len(runs), 1)
        os.remove(png)


if __name__ == "__main__":
    unittest.main()
