"""Prism Today, stage 6: finding the owner's files, and leaving alone what it should."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "devtools"))

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from agentkit.desk import Desk  # noqa: E402
from agentkit.files import Files  # noqa: E402
from today_demo import sample_data  # noqa: E402
from widgets.today_panel import Row, TodayPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])


def write(folder: str, name: str, words: str = "") -> str:
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(words)
    return path


def zipped(folder: str, name: str, inner: str, xml: str) -> None:
    with zipfile.ZipFile(os.path.join(folder, name), "w") as z:
        z.writestr(inner, xml)


class Reading(unittest.TestCase):

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.docs = os.path.join(self.base, "docs")
        os.makedirs(self.docs)
        self.files = Files(os.path.join(self.base, "today"))

    def read(self) -> int:
        self.assertEqual(self.files.add(self.docs), "")
        return self.files.refresh()

    def names(self, query: str) -> list:
        return [f.name for f in self.files.search(query)]

    def test_nothing_is_read_until_a_folder_is_ticked(self):
        write(self.docs, "po.txt", "Mehta")
        self.assertEqual(self.files.refresh(), 0)
        self.assertEqual(self.names("mehta"), [])
        self.assertFalse(os.path.exists(self.files.folder))

    def test_a_file_is_found_by_its_name_or_by_what_is_in_it(self):
        write(self.docs, "PO 7781.txt", "From Mehta Engineering\nCall 98250 12345")
        self.read()
        for query in ("7781", "mehta", "98250 12345", "po7781 mehta"):
            self.assertEqual(self.names(query), ["PO 7781.txt"], query)
        self.assertEqual(self.names("narmada"), [])

    def test_word_and_excel_files_are_read(self):
        zipped(self.docs, "letter.docx", "word/document.xml", "<w:p><w:t>Shah Traders</w:t></w:p>")
        zipped(self.docs, "sheet.xlsx", "xl/sharedStrings.xml", "<si><t>Vishwa Valves</t></si>")
        self.read()
        self.assertEqual(self.names("shah traders"), ["letter.docx"])
        self.assertEqual(self.names("vishwa"), ["sheet.xlsx"])

    def test_passwords_keys_id_papers_programs_and_hidden_folders_are_left_alone(self):
        for name in ("passwords.txt", "Aadhaar card.pdf", "Salary March.csv", "server.pem", ".env", "setup.exe",
                     "run.bat", ".ssh/notes.txt", "node_modules/x.txt", "~$open.docx"):
            write(self.docs, name, "findme")
        write(self.docs, "order.txt", "findme")
        self.assertEqual(self.read(), 1)
        self.assertEqual(self.names("findme"), ["order.txt"])

    def test_it_never_changes_a_file(self):
        path = write(self.docs, "a.txt", "keep me")
        before = (os.stat(path).st_mtime_ns, os.listdir(self.docs))
        self.read()
        self.files.search("keep")
        self.assertEqual((os.stat(path).st_mtime_ns, os.listdir(self.docs)), before)

    def test_a_changed_file_is_read_again_and_a_deleted_one_forgotten(self):
        path = write(self.docs, "a.txt", "old words")
        write(self.docs, "b.txt", "stays")
        self.read()
        write(self.docs, "a.txt", "completely new words")
        self.files.refresh()
        self.assertEqual(self.names("completely"), ["a.txt"])
        os.remove(path)
        self.assertEqual(self.files.refresh(), 1)

    def test_removing_a_folder_forgets_what_was_in_it(self):
        write(self.docs, "a.txt", "mehta")
        self.read()
        self.files.remove(self.files.folders()[0])
        self.assertEqual((self.files.folders(), self.names("mehta")), ([], []))

    def test_hidden_folders_and_whole_drives_cannot_be_ticked(self):
        hidden = os.path.join(self.base, ".prism")
        os.makedirs(hidden)
        drive = os.path.splitdrive(self.base)[0] + os.sep
        for path in (hidden, drive, os.path.join(self.base, "not there")):
            self.assertTrue(self.files.add(path), path)
        self.assertEqual(self.files.folders(), [])


class OnTheScreen(unittest.TestCase):

    def setUp(self):
        base = tempfile.mkdtemp()
        self.docs = os.path.join(base, "Customer files")
        self.paper = write(self.docs, "PO 7781.txt", "Purchase order from Mehta Engineering")
        self.panel = TodayPanel(sample_data(os.path.join(base, "inquiries")), owns=lambda f: True,
                                desk=Desk(os.path.join(base, "today")))
        self.panel._start = lambda worker: worker.run()
        self.panel._pick_folder = lambda: self.docs
        self.opened = []
        self.panel._open = self.opened.append
        self.panel.show_files()
        self.panel.add_folder()

    def rows(self) -> list:
        return [r.left for r in self.panel.scroll.widget().findChildren(Row)]

    def test_the_folders_screen_says_how_many_files_it_has(self):
        said = [label.text() for label in self.panel.scroll.widget().findChildren(QLabel)]
        self.assertIn("Files I can find for you: 1", said)

    def test_typing_a_number_finds_the_file_and_opens_it(self):
        self.panel.show_home()
        self.panel.bar.setText("7781")
        self.panel.bar.returnPressed.emit()
        self.assertEqual(self.panel._where, ("file", self.paper))
        self.assertTrue(any("Mehta Engineering" in row for row in self.rows()))     # what it is connected to
        self.panel.open_button.click()
        self.assertEqual(self.opened, [self.paper])

    def test_a_customers_record_lists_their_files(self):
        record = next(r for r in self.panel._records.values() if r.who == "Mehta Engineering")
        self.panel.show_record(record.id)
        self.assertIn("PO 7781.txt", self.rows())


if __name__ == "__main__":
    unittest.main()
