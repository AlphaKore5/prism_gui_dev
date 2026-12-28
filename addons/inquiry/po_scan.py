"""
Inquiry — reading a scanned purchase order

Half of Indian POs are photographs or scanned PDFs. core.po.text_from() stops at "this is a scan, type the fields" (audit item A5, docs/INQUIRY_COMPETITOR_GAP.md);
Mercura and QuotifAI read them. Prism already ships a local OCR (core.ocr, RapidOCR: the picture never leaves the computer), so a scan is read here:

  · a picture file (PNG, JPG, TIFF, BMP) is read by OCR;
  · a PDF with no text layer is drawn page by page (up to MAX_PAGES, pypdfium2 or PyMuPDF, whichever is installed) and each page is read by OCR;
  · if OCR finds too little to be an order, the original advice ("type the fields") is raised unchanged, never an empty order.

OCR reads figures wrongly now and then, so the caller is told the text came from a scan (`scanned=True`) and labels it for the owner to check. The reading
that follows (AI finding the fields, consent, local-only switch) is untouched. The three readers are parameters so tests need no real OCR or PDF engine.
"""
from __future__ import annotations

import os
import tempfile

import core_bridge as CB

MAX_PAGES = 6
RENDER_SCALE = 2.5            # ≈180 dpi: the size at which OCR reads small print on an order
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
SCAN_LABEL = "read from a scan, check the figures"


def render_pdf_pages(path: str, folder: str, max_pages: int = MAX_PAGES) -> list[str]:
    """PNG files of the first pages of a PDF, in `folder`. [] when no renderer is installed or the PDF cannot be drawn."""
    out: list[str] = []
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        for i in range(min(len(pdf), max_pages)):
            target = os.path.join(folder, f"page{i + 1}.png")
            pdf[i].render(scale=RENDER_SCALE).to_pil().save(target)
            out.append(target)
        return out
    except Exception:                                   # noqa: BLE001
        out = []
    try:
        import fitz
        doc = fitz.open(path)
        for i in range(min(len(doc), max_pages)):
            target = os.path.join(folder, f"page{i + 1}.png")
            doc[i].get_pixmap(matrix=fitz.Matrix(RENDER_SCALE, RENDER_SCALE)).save(target)
            out.append(target)
    except Exception:                                   # noqa: BLE001
        return []
    return out


def read(path: str, *, po=None, ocr=None, render=render_pdf_pages) -> tuple[str, bool]:
    """(text, scanned). Raises core.po.POError, with its own advice, when the file cannot be read even by OCR."""
    po = po or CB.get_po()
    try:
        return po.text_from(path), False
    except po.POError as first:
        if str(first) != po.SCANNED_ADVICE:
            raise                                        # damaged, password protected, unsupported: OCR cannot help
        scanned_error = first
    ocr = ocr or CB.get_ocr()
    extension = os.path.splitext(path)[1].lower()
    text = ""
    if extension in IMAGE_EXTENSIONS:
        text = _safe(ocr.text_of, path)
    elif extension == ".pdf":
        with tempfile.TemporaryDirectory(prefix="prism-po-scan-") as folder:
            pages = render(path, folder)
            text = "\n".join(t for t in (_safe(ocr.text_of, p) for p in pages) if t.strip())
    if po.looks_scanned(text, 1):
        raise scanned_error
    return text.strip(), True


def _safe(reader, path: str) -> str:
    try:
        return reader(path) or ""
    except Exception:                                   # noqa: BLE001
        return ""
