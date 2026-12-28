"""Inquiry: a scanned purchase order is read, not refused (audit item A5, 23-Dec-2026).

core.po stopped at "this is a scan, type the fields". The local OCR (core.ocr) already ships, so a picture, or a PDF with no text layer, is read by it
and labelled "read from a scan, check the figures". Pinned with fake readers, plus one real render of a PDF page. No network, no real ~/.prism."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core_bridge as CB  # noqa: E402
from addons.inquiry import po_scan as S  # noqa: E402

REAL = CB.get_po()
ORDER = ("PURCHASE ORDER No. 4471 dated 12-12-2026\nShakti Auto Industries, Plot 14 GIDC Makarpura, Vadodara\n"
         "1128K Office chair mesh back 40 nos @ 250.00 = 10,000.00\n1129K Office chair leather 10 nos @ 400.00 = 4,000.00\n"
         "Delivery within 2 weeks. Payment 30 days. GST extra as applicable.")


def stub_po(raises=None, returns=""):
    """core.po with text_from replaced: the real POError, advice and looks_scanned, a scripted read."""
    def text_from(path):
        if raises is not None:
            raise raises
        return returns
    return SimpleNamespace(text_from=text_from, POError=REAL.POError, SCANNED_ADVICE=REAL.SCANNED_ADVICE,
                           looks_scanned=REAL.looks_scanned)


class FakeOCR:
    def __init__(self, text="", fail=False):
        self.text, self.fail, self.seen = text, fail, []

    def text_of(self, path):
        self.seen.append(os.path.basename(path))
        if self.fail:
            raise RuntimeError("engine fell over")
        return self.text if isinstance(self.text, str) else self.text.pop(0)


def scanned():
    return stub_po(raises=REAL.POError(REAL.SCANNED_ADVICE))


class ReadingText(unittest.TestCase):
    def test_a_file_with_text_is_read_as_before_and_not_called_a_scan(self):
        ocr = FakeOCR(ORDER)
        self.assertEqual(S.read("x.pdf", po=stub_po(returns="plain text order"), ocr=ocr), ("plain text order", False))
        self.assertEqual(ocr.seen, [])

    def test_a_real_text_file_goes_through_the_real_engine(self):
        path = os.path.join(tempfile.mkdtemp(), "po.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(ORDER)
        self.assertEqual(S.read(path, ocr=FakeOCR(""))[1], False)


class ReadingAPicture(unittest.TestCase):
    def test_a_photo_of_a_po_is_read_by_ocr(self):
        ocr = FakeOCR(ORDER)
        text, was_scan = S.read("po.jpg", po=scanned(), ocr=ocr)
        self.assertTrue(was_scan)
        self.assertIn("4471", text)
        self.assertEqual(ocr.seen, ["po.jpg"])

    def test_every_picture_type_is_tried(self):
        for ext in (".png", ".JPG", ".jpeg", ".tif", ".tiff", ".bmp"):
            self.assertTrue(S.read("po" + ext, po=scanned(), ocr=FakeOCR(ORDER))[1], ext)

    def test_too_little_text_keeps_the_original_advice(self):
        with self.assertRaises(REAL.POError) as caught:
            S.read("po.jpg", po=scanned(), ocr=FakeOCR("PO"))
        self.assertEqual(str(caught.exception), REAL.SCANNED_ADVICE)

    def test_a_broken_ocr_keeps_the_original_advice(self):
        with self.assertRaises(REAL.POError) as caught:
            S.read("po.jpg", po=scanned(), ocr=FakeOCR(fail=True))
        self.assertEqual(str(caught.exception), REAL.SCANNED_ADVICE)


class ReadingAScannedPDF(unittest.TestCase):
    def test_each_page_is_read_and_joined(self):
        ocr = FakeOCR([ORDER, "Page two: terms and conditions of this purchase order, payment and delivery as agreed in writing."])
        calls = []

        def render(path, folder, max_pages=S.MAX_PAGES):
            calls.append((path, os.path.isdir(folder)))
            return [os.path.join(folder, "page1.png"), os.path.join(folder, "page2.png")]
        text, was_scan = S.read("po.pdf", po=scanned(), ocr=ocr, render=render)
        self.assertTrue(was_scan)
        self.assertEqual(ocr.seen, ["page1.png", "page2.png"])
        self.assertIn("4471", text)
        self.assertIn("Page two", text)
        self.assertEqual(calls, [("po.pdf", True)])

    def test_no_renderer_keeps_the_original_advice(self):
        with self.assertRaises(REAL.POError) as caught:
            S.read("po.pdf", po=scanned(), ocr=FakeOCR(ORDER), render=lambda *a, **k: [])
        self.assertEqual(str(caught.exception), REAL.SCANNED_ADVICE)

    def test_the_temporary_pages_are_cleaned_up(self):
        seen = []

        def render(path, folder, max_pages=S.MAX_PAGES):
            seen.append(folder)
            return [os.path.join(folder, "page1.png")]
        S.read("po.pdf", po=scanned(), ocr=FakeOCR(ORDER), render=render)
        self.assertFalse(os.path.exists(seen[0]))


class WhatOcrCannotHelp(unittest.TestCase):
    def test_a_damaged_pdf_is_not_sent_to_ocr(self):
        ocr = FakeOCR(ORDER)
        with self.assertRaises(REAL.POError):
            S.read("x.pdf", po=stub_po(raises=REAL.POError("That PDF couldn't be opened")), ocr=ocr)
        self.assertEqual(ocr.seen, [])

    def test_a_file_type_nobody_reads_is_not_sent_to_ocr(self):
        ocr = FakeOCR(ORDER)
        with self.assertRaises(REAL.POError):
            S.read("x.xyz", po=stub_po(raises=REAL.POError("Prism can't read a .xyz purchase order")), ocr=ocr)
        self.assertEqual(ocr.seen, [])


class TheRealRender(unittest.TestCase):
    def test_a_pdf_page_becomes_a_png(self):
        try:
            import fitz
        except ImportError:
            self.skipTest("PyMuPDF is not installed here, and pypdfium2 draws the same way in the build")
        folder = tempfile.mkdtemp()
        pdf = os.path.join(folder, "one.pdf")
        doc = fitz.open()
        for _ in range(8):
            doc.new_page().insert_text((72, 72), "PURCHASE ORDER 4471")
        doc.save(pdf)
        out = S.render_pdf_pages(pdf, folder, max_pages=3)
        self.assertEqual(len(out), 3)
        self.assertTrue(all(os.path.getsize(p) > 1000 for p in out))

    def test_a_file_that_is_not_a_pdf_renders_nothing(self):
        folder = tempfile.mkdtemp()
        bad = os.path.join(folder, "bad.pdf")
        with open(bad, "wb") as f:
            f.write(b"not a pdf")
        self.assertEqual(S.render_pdf_pages(bad, folder), [])


if __name__ == "__main__":
    unittest.main()
