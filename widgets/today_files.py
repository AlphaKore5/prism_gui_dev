"""Reading the ticked folders for Prism Today, off the screen's thread."""
from __future__ import annotations

import logging

from PySide6.QtCore import Signal

from workers import _Worker


def read_pdf(path: str) -> str:
    """The words on the first few pages."""
    from pypdf import PdfReader

    return "\n".join((page.extract_text() or "") for page in PdfReader(path).pages[:5])


class ReadFilesWorker(_Worker):
    done = Signal()

    def __init__(self, files):
        super().__init__()
        self.files = files
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            self.files.refresh(lambda: self._stop)
        except Exception:                                   # noqa: BLE001 — found again next time
            logging.getLogger("prism.today").warning("Could not read the folders", exc_info=True)
        self.done.emit()
