"""Quoting: the price that goes out, and the two windows around it.

Peeled out of addons/inquiry/dialog.py, which was 4,622 lines and four or
five distinct screens welded together. QuotationDialog alone is a whole
second product surface -- the customer never thinks of "quoting" as part of
"reading the inbox", and it did not need to live in the same file.

Nothing here changed on the way out; this is a move. addons/inquiry/dialog.py
imports these names back and re-exports them, so every existing
`UI.QuotationDialog` in the tests keeps resolving and findChild() keeps
working (it matches on the class object, not on where it was defined).

DRAWING_EXTENSIONS and _warning_css came along because they are the only two
names this surface needed from the parent. Taking them makes the dependency
one-way -- inquiry_dialog imports quotation_dialog and never the reverse --
rather than a cycle held together by deferred imports.
"""
from __future__ import annotations

import os
import shutil
from datetime import date, timedelta
from decimal import Decimal
from PySide6.QtCore import QDate, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog,
    QDialogButtonBox,
    QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QRadioButton, QSizePolicy, QStackedWidget, QTabBar,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout,
    QWidget,
)
import core_bridge as CB
import email_config
import i18n
from widgets.loader import busy_button
import theme
from dialogs.base import PrismDialog
from addons.inquiry import autoquote, availability, buyer_details, customer_prices, documents, guardrail, match_memory, own_sheet, price_source, product_terms, profile, quote_blocks, spec_box, spec_packs
from addons.inquiry.workers import AIMatchWorker
from addons.inquiry.setup import (
    InquirySetupDialog, accounts_of, is_ready, settings_of,
)
from widgets import controls as C
from workers import DraftWorker, InboxCheckWorker, POReadWorker, SendWorker


DRAWING_EXTENSIONS = (".dwg", ".dxf", ".pdf")


def _warning_css() -> str:
    """The tinted "check this before you send it" note.

    There is no `#warning` rule in style.qss and there never was a `[class=…]`
    selector either, so every `setProperty("class", "warning")` in this file
    rendered as ordinary body text — including the one line telling an owner
    that two rows on their rate list matched and Prism might have picked the
    wrong price. That is the highest-consequence sentence in the whole feature
    and it was styled exactly like the paragraph above it.
    """
    return (f"color: {theme.WARN_INK}; background: {theme.WARN_BG};"
            f" border: 1px solid {theme.WARN};"
            f" border-radius: {theme.R_CONTROL}px;"
            f" padding: {theme.SPACE_2}px {theme.SPACE_3}px;")


#: Words that say how big or how many, never what the thing is.
_SIZE_WORDS = frozenset("mm cm mtr meter metre inch ft kg gm mg ltr ml nos no pcs pc piece pieces unit units set sets qty od id".split())


def only_sizes(words: list) -> bool:
    """A rate-list row that shares nothing but sizes with what they wrote is not a match: "do you laser-cut 3mm steel?" priced a
    tension spring because both said mm (28-Dec-2026)."""
    return all(w.replace(".", "").isdigit() or w.lower() in _SIZE_WORDS for w in words)


def confident_match(matches: list) -> bool:
    """Whether the best rate-list row may be shown as a "Confident match".

    quoting.is_confident() is about the margin over the runner-up. On top of
    that: a lone candidate needs two shared words, and a match made of
    numbers alone never counts. Both come from a real quotation that went
    out at ₹12,98,000: "this product, 10 nos" shared nothing with the rate
    list but the quantity, and the row that happened to have a 10 in it
    was priced as if Prism were sure.
    """
    quoting = CB.get_quoting()
    if not matches or not quoting.is_confident(matches):
        return False
    best = matches[0].matched
    if all(word.replace(".", "").isdigit() for word in best):
        return False
    return len(matches) > 1 or len(best) >= 2
def open_in_file_manager(path: str) -> None:
    """Show a folder or file inside Prism (its own viewer, not the OS).

    Worth having: the register and the inquiry folders are the product as far
    as the customer is concerned, and "where did it put it?" is the first
    question. A button beats a path they have to copy.
    """
    if not path or not os.path.exists(path):
        return
    import paths
    paths.open_file(path)


# Written into an inquiry's own folder by Prism itself — never a
# customer's attachment, so never offered as one.
_BOOKKEEPING_FILES = {"history.txt", "image_text.txt"}


def _attachment_files(folder: str) -> list[str]:
    """Every real file a customer sent in this inquiry, full paths,
    name order — everything in the folder except Prism's own bookkeeping."""
    if not folder or not os.path.isdir(folder):
        return []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
           if n not in _BOOKKEEPING_FILES
           and os.path.isfile(os.path.join(folder, n))]


class _AttachmentsDialog(PrismDialog):
    """Every file a customer actually sent with this inquiry — read,
    saved elsewhere, or pulled straight into a Prism prompt, from one
    place, instead of a trip to the file manager for each one.

    `on_attach(path)` is a plain callable, not a signal straight off this
    dialog: it is opened from two different places (the inquiry screen's
    own row, and the quotation window it leads to), and each needs to
    reach main_window's real attach path a different way — see
    InquiryDialog.attach_to_prism and QuotationDialog's own use of it.
    """

    def __init__(self, row: dict, on_attach, parent=None):
        who = row.get("Customer", "") or row.get("Email", "")
        super().__init__(
            i18n.t("Attachments"),
            i18n.t("What {who} sent with {no}.")
            .replace("{who}", who).replace("{no}", row.get("Inquiry no", "")),
            icon="paperclip", parent=parent, closable=True, scrollable=True)
        self.resize(560, 420)
        self.setMinimumSize(420, 280)
        files = _attachment_files(row.get("Folder", ""))
        if not files:
            self.body.addWidget(C.label(i18n.t(
                "Nothing attached to this inquiry yet."),
                level="SUPPORT", wrap=True))
        for path in files:
            self.body.addWidget(self._row(path, on_attach))
        self.body.addStretch(1)
        self.footer.set_primary(
            self.button(i18n.t("Close"), "primary", on_click=self.accept))

    def _row(self, path: str, on_attach) -> QWidget:
        card = C.Card()
        col = card.body(margins=(14, 12, 14, 12), spacing=theme.SPACE_2)
        name = QLabel(os.path.basename(path))
        name.setWordWrap(True)
        col.addWidget(name)
        buttons = QHBoxLayout()
        buttons.setSpacing(theme.SPACE_2)
        buttons.addWidget(C.button(
            i18n.t("View"), "secondary", small=True, icon_name="eye",
            on_click=lambda: open_in_file_manager(path)))
        buttons.addWidget(C.button(
            i18n.t("Save a copy…"), "secondary", small=True,
            icon_name="download",
            on_click=lambda: self._save_copy(path)))
        buttons.addWidget(C.button(
            i18n.t("Attach to Prism"), "primary", small=True,
            icon_name="paperclip",
            on_click=lambda: self._attach(path, on_attach)))
        buttons.addStretch(1)
        col.addLayout(buttons)
        return card

    def _save_copy(self, path: str):
        dest, _ = QFileDialog.getSaveFileName(
            self, i18n.t("Save a copy as…"), os.path.basename(path))
        if not dest:
            return
        try:
            shutil.copy2(path, dest)
        except OSError as e:
            QMessageBox.warning(self, i18n.t("Save a copy"), str(e))

    def _attach(self, path: str, on_attach):
        if on_attach is not None:
            on_attach(path)
        self.accept()


class _ItemPickerDialog(PrismDialog):
    """Choose the rate-list row a line of the mail really meant. A filter box narrows the list as the owner types."""

    def __init__(self, items: list, current=None, parent=None, *, wording: str = ""):
        super().__init__(
            i18n.t("Change the item"),
            (i18n.t("Pick the row of your rate list that \"{words}\" means.").replace("{words}", wording[:80])
             if wording else i18n.t("Pick the row of your rate list this line means.")),
            icon="file", parent=parent, closable=True)
        self.resize(560, 480)
        self.setMinimumSize(420, 320)
        self.items = list(items)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(i18n.t("Type to narrow the list"))
        self.filter.setAccessibleName(i18n.t("Filter the rate list"))
        self.listing = QListWidget()
        self.listing.setAccessibleName(i18n.t("Rate list"))
        self.body.addWidget(self.filter)
        self.body.addWidget(self.listing, 1)
        self._current = current
        self.filter.textChanged.connect(self._fill)
        self.listing.itemDoubleClicked.connect(lambda _i: self.accept())
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(i18n.t("Use this item"), "primary", on_click=self.accept))
        self._fill()

    def _fill(self, *_):
        words = [w for w in self.filter.text().lower().split() if w]
        self.listing.clear()
        for item in self.items:
            label = f"{item.code} — {item.description}".strip(" —") or item.description
            if all(w in label.lower() for w in words):
                entry = QListWidgetItem(label)
                entry.setData(Qt.UserRole, item)
                self.listing.addItem(entry)
                if item is self._current and not words:
                    self.listing.setCurrentItem(entry)
        if self.listing.count() and self.listing.currentRow() < 0:
            self.listing.setCurrentRow(0)

    def chosen(self):
        entry = self.listing.currentItem()
        return entry.data(Qt.UserRole) if entry is not None else None


class _POReviewDialog(PrismDialog):
    """The purchase order against the quotation — the second stop.

    The screen the runtime plan always named as the missing one. Everything
    on it is either read off the order or typed by the owner; accepting
    writes the register and nothing else — no mail moves, nothing is sent.

    The typed-in boxes are not a fallback that appears on failure: they are
    always there, pre-filled when reading worked. Half of real POs are scans
    with no text in them, and the owner holding a printed order must never be
    blocked by Prism's inability to read it.
    """

    def __init__(self, row: dict, order=None, differences: list | None = None,
                 advice: str = "", parent=None):
        super().__init__(
            i18n.t("The order, against the quotation"),
            i18n.t("Check the figures, then accept. Accepting writes the "
                   "register and sends nothing."),
            icon="archive", parent=parent, closable=False)
        self.setWindowTitle(i18n.t("The order, against the quotation"))
        self.resize(720, 620)
        self.setMinimumSize(560, 480)
        layout = self.body
        layout.setSpacing(theme.ROW_GAP)

        who = QLabel("   ·   ".join(part for part in (
            row.get("Inquiry no", ""),
            row.get("Customer", "") or row.get("Email", ""),
            (i18n.t("quoted ₹{value} on {when}")
             .replace("{value}", row.get("Quotation value", ""))
             .replace("{when}", row.get("Quotation date", ""))
             if row.get("Quotation value") else "")) if part))
        who.setWordWrap(True)
        who.setObjectName("h2")
        layout.addWidget(who)

        if advice:
            note = QLabel(advice)
            note.setWordWrap(True)
            note.setStyleSheet(_warning_css())
            layout.addWidget(note)

        if order is not None:
            po = CB.get_po()
            summary = QLabel(po.summary(order, differences or []))
            summary.setWordWrap(True)
            layout.addWidget(summary)

        if differences:
            table = QTableWidget(len(differences), 3)
            table.setHorizontalHeaderLabels(
                [i18n.t("What"), i18n.t("We quoted"),
                 i18n.t("The order says")])
            table.verticalHeader().setVisible(False)
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            table.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.Stretch)
            # The money columns get their full width — "₹1,38,000.…" with the
            # thousands clipped off is the one truncation this dialog exists
            # to prevent.
            table.horizontalHeader().setSectionResizeMode(
                1, QHeaderView.ResizeToContents)
            table.horizontalHeader().setSectionResizeMode(
                2, QHeaderView.ResizeToContents)
            po = CB.get_po()
            for index, diff in enumerate(differences):
                for column, value in enumerate(
                        (diff.field, diff.quoted, diff.ordered)):
                    cell = QTableWidgetItem(str(value))
                    if diff.kind == po.MONEY:
                        # The word is in the cells; the tint says "money"
                        # at arm's length, same palette as everywhere else.
                        # WARN, because a purchase order whose figures differ
                        # from the quotation is precisely the row a person has
                        # to look at before accepting it.
                        cell.setBackground(theme.qcolor(theme.WARN_BG))
                        cell.setForeground(theme.qcolor(theme.WARN_INK))
                    table.setItem(index, column, cell)
            layout.addWidget(table, stretch=1)
        elif order is not None and not advice:
            matches = QLabel(i18n.t(
                "Nothing differs from the quotation — the numbers are the "
                "numbers you sent."))
            matches.setWordWrap(True)
            matches.setObjectName("meta")
            layout.addWidget(matches)

        form = QFormLayout()
        self._number = QLineEdit(getattr(order, "number", "") or "")
        self._number.setPlaceholderText(i18n.t("as printed on the order"))
        form.addRow(i18n.t("PO number:"), self._number)
        when = getattr(order, "date", None)
        self._date = QLineEdit(when.strftime("%d-%m-%Y") if when else "")
        self._date.setPlaceholderText("DD-MM-YYYY")
        form.addRow(i18n.t("PO date:"), self._date)
        value = getattr(order, "value", None)
        self._value = QLineEdit(str(value) if value else "")
        self._value.setPlaceholderText(
            i18n.t("order value — digits only, as printed"))
        form.addRow(i18n.t("Order value:"), self._value)
        layout.addLayout(form)

        note = QLabel(i18n.t(
            "Accepting only writes the register — nothing is sent. The "
            "production sheet comes from the BOQ button on the Inquiries "
            "tab."))
        note.setWordWrap(True)
        note.setObjectName("meta")
        layout.addWidget(note)

        layout.addStretch(1)
        self.footer.add_secondary(
            self.button(i18n.t("Not now"), on_click=self.reject))
        self.footer.set_primary(self.button(
            i18n.t("Accept — mark converted"), "primary", icon_name="check",
            on_click=self._accept))

    def _accept(self):
        if not self.number() or not self.value_text():
            QMessageBox.information(
                self, i18n.t("Purchase order"),
                i18n.t("The PO number and the order value are the two things "
                       "the register cannot do without — they are what the "
                       "month-end figures are made of."))
            return
        self.accept()

    def number(self) -> str:
        return self._number.text().strip()

    def date_text(self) -> str:
        return self._date.text().strip()

    def value_text(self) -> str:
        return self._value.text().strip()


class QuotationDialog(PrismDialog):
    """Price one inquiry, review it, and send it.

    The one screen in this feature where a person is genuinely required. Prism
    picks the rate-list row, does the arithmetic and writes the covering mail;
    what it will not do is put a price in front of a customer on its own.
    """

    SENTENCE_COLUMNS = {6: 210, 7: 150}        # lines-table column → width (px)

    def __init__(self, cfg: dict, row: dict, items: list, parent=None, *,
                 cost_lines: list | None = None):
        super().__init__(
            i18n.t("Prepare a quotation"),
            i18n.t("Prism prices it and writes the covering mail. You check "
                   "the figure and press Send."),
            icon="file", parent=parent, closable=False, scrollable=True)
        self.setWindowTitle(i18n.t("Prepare a quotation"))
        self.resize(860, 820)
        # Lower than before now that the body scrolls (scrollable=True) — a
        # short laptop screen shrinks the window and scrolls the form instead
        # of Qt compressing every row into the one above it, which is what
        # produced the overlapping labels the previous fixed-height body did.
        self.setMinimumSize(620, 460)
        self.cfg, self.row, self.items = dict(cfg), row, items
        self.cost_lines = list(cost_lines or [])
        self.parent_dialog = parent
        self._send_worker = None
        self.quote = None
        # Whether the rate box holds something Prism suggested or something
        # the owner typed over it. A fresh item pick clears this — see
        # _item_picked() — because a different item earns a fresh suggestion,
        # not the last one's leftover override.
        self._rate_dirty = False
        # True only while code, not the owner, is writing into rate_edit —
        # otherwise _set_rate_text()'s own write would set _rate_dirty right
        # back to True the instant it finished clearing it.
        self._populating = False

        quoting = CB.get_quoting()
        # What they typed AND what their picture says: "this product" in the
        # mail with "SS Locker (8 Comp)" in the attached image is one request.
        picture_lines = " ".join(
            ln.strip() for ln in autoquote.picture_text(row).splitlines()
            if ln.strip() and not ln.startswith("["))
        self.matches = [m for m in quoting.match_item(
            f"{row.get('Product asked', '')} {picture_lines}".strip(), items) if not only_sizes(m.matched)]
        # What this wording was sent against before (match_memory.py) comes first.
        self.matches = match_memory.promote(
            self.matches, items, self._memory_folder(), row.get("Product asked", ""), self._customer_key(), quoting.Match)
        self._first_suggestion = self.matches[0].item if self.matches else None
        # Codes are exact: every rate-list code the mail names, with the
        # quantity written beside it. Two or more become a lines table;
        # one prefills the form below; none leaves the fuzzy match to do
        # what it always did.
        self.requests = quoting.find_requests(autoquote.inquiry_text(row), items)
        # item 55 (4 Nov 2026), found live: a real 8-item inquiry, written
        # in words -- "SS Locker (4 Comp) :- 10", one line per product, no
        # catalogue code anywhere -- went through as ONE quotation line,
        # qty 1, a generic description. find_requests() above only ever
        # looks for a code (its own, correct, original design); with none
        # in the mail it returns nothing, and the single-item fuzzy match
        # further down has no way to split a list at all -- it takes one
        # query string and returns one best-guess row.
        #
        # item 56 (4 Nov 2026): the owner's own words, asked for in so
        # many words -- "replace this with the AI as i want this
        # accurate... its ok if the token usage is more but the answer
        # should be accurate... no ask AI buttons needed". Fewer than two
        # code-matched requests now ALWAYS asks DeepSeek (addons/inquiry/
        # ai_match.py) to read the full inquiry text (the raw email,
        # never the 15-words-or-fewer "Product asked" summary alone --
        # see autoquote.inquiry_text()) against the real rate list, no
        # local pre-filter deciding whether it's "worth" asking -- a
        # regex guessing which mails look itemised enough to bother would
        # recreate exactly the blind spot asking an AI is meant to fix. No
        # key configured, or the call itself fails, falls back to
        # find_free_text_requests()'s own local matching (item 55) rather
        # than leaving the screen with nothing -- never a dead end, just a
        # less accurate one. Started at the very end of __init__, once
        # every widget this screen's own _on_ai_matched() touches exists.
        self._unmatched_free_text: list[str] = []
        self._lines_from_free_text = False
        self._lines_from_ai = False
        self._ai_pending = False
        self._ai_worker = None
        api_key = (self.cfg.get("openrouter_api_key") or "").strip()
        self._ai_offered = False
        if len(self.requests) < 2:
            # Local matching shows at once; AI only when the person asks.
            self._ai_offered = bool(api_key)
            free_requests, unmatched = quoting.find_free_text_requests(
                autoquote.inquiry_text(row), items)
            if len(free_requests) >= 2:
                self.requests = free_requests
                self._unmatched_free_text = unmatched
                self._lines_from_free_text = True
                self._apply_memory()
        if self.requests and not self._lines_from_free_text:
            # Priced from codes: an item the mail asks for WITHOUT a code is not in this quotation -- say so, never
            # leave it quietly short (5-Dec-2026: an RFQ's custom spring, 3000 nos, vanished).
            self._unmatched_free_text = autoquote.uncoded_items(autoquote.inquiry_text(row), self.requests)
        self._lines_mode = len(self.requests) >= 2 or self._ai_pending

        layout = self.body
        layout.setSpacing(theme.ROW_GAP)

        # A picture they sent, read by Prism — shown as its own lines
        # below so the person can see the code came off a screenshot and
        # check it, and read once here too for the confidence check.
        picture = autoquote.picture_text(row)

        exact_code_confident = bool(
            self.requests and all(r.confident for r in self.requests))
        # One shared word is not enough to price unattended: confident_match().
        self._confident = confident_match(self.matches) or exact_code_confident
        # is_confident() alone trusts a LONE candidate on any positive
        # score — right for a typed, exact code ("EP" naming the one row
        # that has it), wrong for a picture: OCR can lose the actual
        # product word and leave only a generic one ("SS") matching some
        # unrelated row, with nothing else in the running to disagree.
        # Real case: "SS Locker 8 Comp" misread past recognition, picked
        # an unrelated "SS IPC..." row as a confident match. A picture in
        # the ask gets the stricter bar a close second would otherwise
        # have forced: at least two of the row's own words, not one.
        if (self._confident and not exact_code_confident
                and len(self.matches) == 1
                and len(self.matches[0].matched) < 2
                and picture.strip()):
            self._confident = False

        # Side by side, because the one judgement this whole dialog exists
        # for is comparing these two: what the customer wrote, against what
        # Prism is about to put a price on. Burying the ask in a one-line
        # label above a plain form made that comparison something the owner
        # had to hold in their head; here it stays on screen the whole time.
        compare = QHBoxLayout()
        compare.setSpacing(theme.SPACE_4)

        ask_card = C.Card()
        ask_col = ask_card.body(margins=(16, 14, 16, 16), spacing=theme.SPACE_1)
        ask_title = QLabel(i18n.t("They asked for"))
        ask_title.setObjectName("h6")
        ask_col.addWidget(ask_title)
        asked = QLabel(row.get("Product asked", "")[:220]
                       or i18n.t("(no detail given)"))
        asked.setWordWrap(True)
        ask_col.addWidget(asked)
        ask_qty = QLabel(i18n.t("Quantity: {n}").replace(
            "{n}", row.get("Quantity", "") or _quantity_of(row)))
        ask_qty.setObjectName("meta")
        ask_col.addWidget(ask_qty)
        self._ask_qty = ask_qty
        # `picture` was read above, alongside the confidence check.
        self.picture_label = QLabel("")
        self.picture_label.setWordWrap(True)
        self.picture_label.setObjectName("meta")
        if picture.strip():
            lines = [ln for ln in picture.splitlines() if ln.strip() and not ln.startswith("[")]
            self.picture_label.setText(
                i18n.t("Read from their picture: {text}").replace(
                    "{text}", " · ".join(lines)[:220]))
        self.picture_label.setVisible(bool(picture.strip()))
        ask_col.addWidget(self.picture_label)
        # A real ask: a customer's drawing or spec sheet was always a trip
        # to the file manager away, even from the screen that is ABOUT
        # what they sent. "Attach to Prism" pushes it straight into the
        # main window's own attachment tray — see InquiryDialog.
        ask_col.addWidget(C.button(
            i18n.t("View attachments"), "secondary", small=True,
            icon_name="paperclip", on_click=self._show_attachments))
        ask_col.addStretch(1)
        compare.addWidget(ask_card, stretch=1)

        quote_card = C.Card()
        quote_col = quote_card.body(margins=(16, 14, 16, 16),
                                    spacing=theme.SPACE_1)
        quote_head = QHBoxLayout()
        quote_title = QLabel(i18n.t("You're quoting"))
        quote_title.setObjectName("h6")
        quote_head.addWidget(quote_title, stretch=1)
        # Pill, not a plain label: this is the one signal in the dialog that
        # tells the owner whether to slow down and check Prism's pick, and it
        # needs to read at a glance the way every other status in the app
        # does.
        self.verdict = C.Pill(
            i18n.t("Confident match") if self._confident
            else i18n.t("Check this"),
            "ok" if self._confident else "warn")
        quote_head.addWidget(self.verdict)
        quote_col.addLayout(quote_head)
        # Nothing on the list shares a word with what they wrote: no row is picked for them (see the item box below).
        self._no_match = not self.matches and not self.requests
        self.verdict_detail = QLabel(i18n.t(
            "Nothing on your rate list matches what they wrote. Pick the item yourself.") if self._no_match else i18n.t(
            "Two rows on your rate list are close — check the one Prism "
            "picked before this goes out."))
        self.verdict_detail.setWordWrap(True)
        self.verdict_detail.setStyleSheet(_warning_css())
        self.verdict_detail.setVisible(not self._confident)
        quote_col.addWidget(self.verdict_detail)
        self.quote_line_label = QLabel(i18n.t("Pick an item to see the price."))
        self.quote_line_label.setWordWrap(True)
        quote_col.addWidget(self.quote_line_label)
        self.total_label = QLabel("")
        self.total_label.setStyleSheet(theme.type_css("PAGE_TITLE", theme.ACCENT))
        quote_col.addWidget(self.total_label)
        quote_col.addStretch(1)
        compare.addWidget(quote_card, stretch=1)

        layout.addLayout(compare)

        form = QFormLayout()

        # Where the rate comes from. Shown even when only one source is
        # configured, so the printed quotation's "basis" line is never a
        # surprise — the owner picked it.
        self.source = QComboBox()
        if items:
            self.source.addItem(i18n.t("My rate list"), "rates")
        if self.cost_lines:
            self.source.addItem(i18n.t("My cost sheet (work it out)"), "cost")
        self._own_sheet = own_sheet.of(settings_of(self.cfg))
        if own_sheet.is_set(self._own_sheet):
            self.source.addItem(i18n.t("My own costing Excel"), "excel")
        self.source.currentIndexChanged.connect(self._source_changed)
        form.addRow(i18n.t("Price from:"), self.source)

        self.lines_table = QTableWidget(0, 8)
        self.lines_table.setHorizontalHeaderLabels([
            i18n.t("Code"), i18n.t("Description"), i18n.t("Qty"), i18n.t("Unit"),
            i18n.t("Rate (₹)"), i18n.t("Amount (₹)"), i18n.t("Price from"), i18n.t("Availability")])
        self.lines_table.verticalHeader().setVisible(False)
        self.lines_table.setWordWrap(False)             # one line a row: long sentences elide with "…", the whole thing is the tooltip
        self.lines_table.setSelectionBehavior(QAbstractItemView.SelectItems)
        head = self.lines_table.horizontalHeader()
        head.setSectionResizeMode(1, QHeaderView.Stretch)
        for column in (0, 2, 3, 4, 5):
            head.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        # "Price from" and "Availability" are sentences: a fixed, elided width (the full words are the cell's tooltip) so they never squeeze the
        # Description or push each other off the window.
        for column, width in self.SENTENCE_COLUMNS.items():
            head.setSectionResizeMode(column, QHeaderView.Interactive)
            head.resizeSection(column, width)
        head.setMinimumSectionSize(48)
        self._filling_lines = False
        self.lines_note = C.label("", level="SUPPORT", wrap=True)
        layout.addWidget(self.lines_note)
        # AI matching spends the customer's credits, so it only starts when
        # they press this (shown for a fewer-than-two-code inquiry).
        self.ai_match_btn = self.button(
            i18n.t("Match with AI"), "secondary", icon_name="sparkles",
            on_click=self._on_match_with_ai_clicked,
            tooltip=i18n.t("Ask AI to read the whole mail and match every "
                           "item to your rate list. Uses AI credits."))
        self.ai_match_btn.setVisible(False)
        ai_row = QHBoxLayout()
        ai_row.addWidget(self.ai_match_btn)
        ai_row.addStretch(1)
        layout.addLayout(ai_row)
        layout.addWidget(self.lines_table)
        # A wrong match is fixed here, not by retyping the whole quotation: pick another row of the rate list, or drop the line.
        self.line_actions = QWidget()
        actions = QHBoxLayout(self.line_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        self.change_item_btn = self.button(
            i18n.t("Change item…"), "secondary", on_click=self._change_item,
            tooltip=i18n.t("Pick a different row of your rate list for the selected line."))
        self.remove_line_btn = self.button(
            i18n.t("Remove line"), "secondary", on_click=self._remove_line,
            tooltip=i18n.t("Leave the selected line out of this quotation."))
        self.optional_btn = self.button(
            i18n.t("Make optional"), "secondary", on_click=self._toggle_optional,
            tooltip=i18n.t("An optional or alternative item is priced under the quotation but left out of its total."))
        actions.addWidget(self.change_item_btn)
        actions.addWidget(self.optional_btn)
        actions.addWidget(self.remove_line_btn)
        actions.addStretch(1)
        layout.addWidget(self.line_actions)
        self.line_actions.setVisible(False)
        self.lines_table.currentCellChanged.connect(lambda *_: self._sync_line_buttons())
        # item 56: while DeepSeek is still reading the mail -- shown in
        # place of the lines table/single-item form, neither of which has
        # anything real to show yet. Plain text, not a spinner widget:
        # this dialog has no existing busy/loader plumbing of its own
        # (unlike the live-run windows BOQ/Gerber use) and one label is
        # the smallest honest way to say "this is still working," not
        # "this screen is broken."
        self.ai_loading_label = C.label(i18n.t(
            "Asking AI to match every item in the mail against your rate "
            "list — this can take a few seconds…"), level="SUPPORT", wrap=True)
        layout.addWidget(self.ai_loading_label)
        # item 55: a line of the mail that matched NOTHING on the rate
        # list at all -- never silently dropped. Shown once, plainly,
        # rather than leaving the person to notice the quotation is
        # quietly short by however many items this is.
        self.unmatched_note = QLabel("")
        self.unmatched_note.setWordWrap(True)
        self.unmatched_note.setStyleSheet(_warning_css())
        layout.addWidget(self.unmatched_note)
        # NOT called here: _populate_lines_table() inserts rows, which
        # fires self.lines_table's own itemChanged -> _recalculate() ->
        # _finalise_lines() -> self.preview, a widget this constructor
        # has not reached yet -- the identical crash class the comment on
        # the single-item item_picker.setCurrentIndex() block below
        # already guards against. Called once, safely, at the very end of
        # __init__ instead (self.preview exists by then too).

        self.item_picker = QComboBox()
        # A long item name must not widen the whole form: it pushed the window into sideways scrolling, its left side cut off.
        self.item_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.item_picker.setMinimumContentsLength(24)
        if self._no_match:
            # A price for something they never asked for must not appear by itself: the first row of the list used to.
            self.item_picker.addItem(i18n.t("Pick the item…"), None)
        for match in self.matches:
            self.item_picker.addItem(
                f"{match.item.label}   ·   ₹{quoting.indian_currency(match.item.rate)}"
                f"   ·   {match.reason}", match.item)
        for item in items:
            if all(item is not m.item for m in self.matches):
                self.item_picker.addItem(
                    f"{item.label}   ·   ₹{quoting.indian_currency(item.rate)}", item)
        self.item_row_label = QLabel(i18n.t("Item:"))
        form.addRow(self.item_row_label, self.item_picker)
        # Picking here is a starting point, not the last word — everything
        # below is editable afterwards, and a fresh pick clears any typed-in
        # rate so it doesn't silently carry over onto a different item.
        self.item_picker.currentIndexChanged.connect(self._item_picked)

        # Rate and unit are what used to be locked inside item.rate_for() and
        # item.unit with no way to see or touch them. A newbie whose customer
        # asked to round to a friendly number, or whose rate list doesn't
        # cover a one-off, had no field to type into — only the item picker,
        # which offers exactly the rates already on the list and nothing
        # else. Prism still suggests a number; this is where it stops being
        # the only number.
        self.rate_edit = QLineEdit()
        self.rate_edit.setPlaceholderText(i18n.t("Prism suggests one — type "
                                                  "over it to use your own"))
        self.rate_edit.textChanged.connect(self._rate_edited)
        form.addRow(i18n.t("Rate (per unit):"), self.rate_edit)
        self.unit_edit = QLineEdit()
        self.unit_edit.setPlaceholderText(i18n.t("nos, kg, mtr…"))
        self.unit_edit.textChanged.connect(self._recalculate)
        form.addRow(i18n.t("Unit:"), self.unit_edit)

        # Only the cost-sheet route needs a weight: it is what the per-kg
        # lines multiply. Blank is not zero-by-accident — a cost sheet with a
        # material line and no weight would quote the labour alone, so the
        # recalculation refuses rather than under-quoting, unless a rate has
        # been typed in by hand instead — see _recalculate_from_cost().
        self.description = QLineEdit(row.get("Product asked", "")[:120])
        self.description.textChanged.connect(self._recalculate)
        self.weight = QLineEdit("")
        self.weight.setPlaceholderText(i18n.t("kg per piece — from the drawing"))
        self.weight.textChanged.connect(self._recalculate)
        self.desc_label = QLabel(i18n.t("Describe it:"))
        self.weight_label = QLabel(i18n.t("Weight each:"))
        # A product pack (setup → Files → "What you make") reads the sizes
        # from the enquiry and works the weight and the wording out itself
        # (spec_box.py, docs/INQUIRY_SPEC_PACKS.md); the formula sheet's
        # Materials tab gives each grade its rate per kg.
        self.spec_box = None
        self._sheet = None
        settings = settings_of(self.cfg)
        pack = spec_packs.pack_named(settings.get("spec_pack", ""))
        if pack is not None and (self.cost_lines or own_sheet.is_set(self._own_sheet)):
            try:
                self._sheet = spec_packs.read_formula_sheet(settings.get("cost_sheet", ""), CB.get_quoting(), pack)
            except Exception:                                    # noqa: BLE001 — a plain cost sheet still prices; only the materials are missing
                self._sheet = None
            variants = spec_packs.read_many(autoquote.inquiry_text(row) + "\n" + autoquote.picture_text(row), pack)
            readings = variants[0]
            self.spec_box = spec_box.SpecBox(pack, readings, self._sheet.materials if self._sheet else None, variants=variants)
            self.spec_box.changed.connect(self._spec_changed)
            form.addRow(self.spec_box)
            if "quantity" in readings and not (row.get("Quantity") or "").strip():    # the register had none: the enquiry's own
                self._spec_quantity = spec_packs._fmt(readings["quantity"].value)
                self._ask_qty.setText(i18n.t("Quantity: {n}").replace("{n}", self._spec_quantity))
        form.addRow(self.desc_label, self.description)
        form.addRow(self.weight_label, self.weight)
        # The buyer's state decides CGST + SGST (same state) or IGST — asked only when the quotation details give the seller's state.
        self.buyer_state = None
        seller_state = (profile.of(settings).get("state") or "").strip()
        if seller_state:
            self.buyer_state = QComboBox()
            for _code, name in profile.STATES:
                self.buyer_state.addItem(name, name)
            self.buyer_state.setCurrentIndex(max(self.buyer_state.findData(seller_state), 0))
            self.buyer_state.currentIndexChanged.connect(self._recalculate)
            form.addRow(i18n.t("Buyer's state:"), self.buyer_state)

        # Who the quotation is to, in full (buyer_details.py): typed once, remembered for this buyer.
        known = buyer_details.recall(self._memory_folder(), row)
        self.buyer_address = QPlainTextEdit(known["address"])
        self.buyer_address.setFixedHeight(52)
        self.buyer_address.setPlaceholderText(i18n.t("Buyer's address, as it should print"))
        self.buyer_gstin = QLineEdit(known["gstin"])
        self.buyer_gstin.setPlaceholderText(i18n.t("15-character GSTIN, if they have one"))
        self.buyer_gstin_note = C.label("", "meta", wrap=True)
        self.ship_to = QPlainTextEdit(known["ship_to"])
        self.ship_to.setFixedHeight(52)
        self.ship_to.setPlaceholderText(i18n.t("Only if the goods go to a different address"))
        self.other_ref = QLineEdit(known["other_ref"])
        self.other_ref.setPlaceholderText(i18n.t("Their own reference or PO request number"))
        self.destination = QLineEdit(known["destination"])
        self.destination.setPlaceholderText(i18n.t("Where the goods go"))
        for label, widget in (("Buyer's address:", self.buyer_address), ("Buyer's GSTIN:", self.buyer_gstin), ("", self.buyer_gstin_note),
                              ("Ship to:", self.ship_to), ("Their reference:", self.other_ref), ("Destination:", self.destination)):
            form.addRow(i18n.t(label) if label else "", widget)
        for widget in (self.buyer_address, self.buyer_gstin, self.ship_to, self.other_ref, self.destination):
            widget.textChanged.connect(self._buyer_changed)

        self.quantity = QLineEdit(getattr(self, "_spec_quantity", "") or _quantity_of(row))
        if self.spec_box is not None:
            self.spec_box.picked.connect(self._spring_picked)
        if len(self.requests) == 1:
            only = self.requests[0]
            for index in range(self.item_picker.count()):
                if self.item_picker.itemData(index) is only.item:
                    # Blocked: setCurrentIndex() here fires _item_picked()
                    # -> _recalculate() -> _finalise(), which writes to
                    # self.preview — a widget this constructor hasn't
                    # reached yet (it's built further down). That crashed
                    # with "QuotationDialog object has no attribute
                    # preview" on every recalculation afterward, because
                    # the exception aborted __init__ before self.preview
                    # was ever created. Nothing is lost by blocking it:
                    # _source_changed() at the end of this constructor
                    # already runs the real, full recalculation once
                    # everything exists.
                    self.item_picker.blockSignals(True)
                    self.item_picker.setCurrentIndex(index)
                    self.item_picker.blockSignals(False)
                    break
            if only.confident:
                self.quantity.setText(f"{only.quantity}")
        self.quantity.textChanged.connect(self._recalculate)
        form.addRow(i18n.t("Quantity:"), self.quantity)
        self.single_form = QWidget()
        self.single_form.setLayout(form)
        self.single_form.setVisible(not self._lines_mode)
        layout.addWidget(self.single_form)

        self.workings = QPlainTextEdit()
        self.workings.setReadOnly(True)
        self.workings.setFixedHeight(160)
        self.workings.setObjectName("mono")
        self.workings.setVisible(False)
        layout.addWidget(self.workings)

        recalc = QPushButton(i18n.t("Work out the price"))
        recalc.clicked.connect(self._recalculate)
        layout.addWidget(recalc)
        # More than one item priced one at a time (several springs in one enquiry): each is added to the quotation, then the next is priced.
        self._added: list = []                          # [(QuoteLine, rate-list item or None)] already in the quotation, in order
        self.added_note = C.label("", "meta", wrap=True)
        self.added_note.setVisible(False)
        layout.addWidget(self.added_note)
        add_row = QHBoxLayout()
        self.add_item_btn = self.button(i18n.t("Add to the quotation, price another"), "secondary", on_click=self._add_this_item,
                                        tooltip=i18n.t("Keeps this item in the quotation and clears the boxes for the next one."))
        self.undo_add_btn = self.button(i18n.t("Take the last one back out"), "secondary", on_click=self._undo_add)
        add_row.addWidget(self.add_item_btn)
        add_row.addWidget(self.undo_add_btn)
        add_row.addStretch(1)
        self.add_actions = QWidget()
        self.add_actions.setLayout(add_row)
        layout.addWidget(self.add_actions)
        self.add_actions.setVisible(not self._lines_mode)
        self.undo_add_btn.setVisible(False)

        preview_title = QLabel(i18n.t("The quotation document:"))
        preview_title.setObjectName("h6")
        layout.addWidget(preview_title)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("mono")
        # The quotation itself. A floor on it, because everything else in this
        # column has a fixed height and the stretch alone let the one thing the
        # owner is meant to CHECK collapse to three lines on a short window.
        self.preview.setMinimumHeight(170)
        layout.addWidget(self.preview, stretch=1)

        layout.addWidget(QLabel(i18n.t("The email that carries it:")))
        # Which address the quotation leaves from. A firm that quotes from
        # sales@ and invoices from accounts@ decides that here, on the screen
        # that sends it, rather than in a setting somewhere else. Offered
        # only when there is more than one -- with a single sending account
        # this screen is exactly the screen it was.
        self._senders = email_config.active_senders(self.cfg)
        self.from_box = QComboBox()
        for account in self._senders:
            self.from_box.addItem(
                i18n.t("From: {who}").replace(
                    "{who}", account.get("address", "")))
        if len(self._senders) > 1:
            layout.addWidget(self.from_box)
        self.subject = QLineEdit()
        layout.addWidget(self.subject)
        # `mail_body`, not `body`: PrismDialog owns `self.body` (the content
        # layout), and quietly rebinding it here would break any later use of
        # the scaffold from this class.
        self.mail_body = C.PlainPasteTextEdit()
        self.mail_body.setFixedHeight(130)
        layout.addWidget(self.mail_body)

        # Order matters more here than anywhere else in the app: the old row
        # put Cancel to the RIGHT of the solid accent "Send it", so the last
        # thing under the cursor on the screen that emails a price to a
        # customer was the one button that throws the work away. Primary last,
        # always.
        # The owner asked for this in so many words: before a price goes
        # out, see the customer's ask, our rates, what the job takes, and
        # the quotation, all on one screen.
        self.compare_btn = self.button(i18n.t("Compare side by side"),
                                       "secondary", icon_name="grid",
                                       small=True, on_click=self._compare)
        self.footer.add_utility(self.compare_btn)
        self.save_btn = self.button(i18n.t("Save without sending"),
                                    "secondary", icon_name="file",
                                    small=True,
                                    on_click=lambda: self._finish(send=False))
        self.footer.add_utility(self.save_btn)
        self.footer.add_secondary(
            self.button(i18n.t("Cancel"), on_click=self.reject))
        self.send_btn = self.button(i18n.t("Send it"), "primary",
                                    icon_name="mail",
                                    on_click=lambda: self._finish(send=True))
        self.footer.set_primary(self.send_btn)
        self._sync_buttons()

        # Safe now: every widget _finalise_lines()/_finalise() can reach
        # (self.preview included) exists at this point.
        self._populate_lines_table()
        self.lines_table.itemChanged.connect(self._recalculate)
        # A pack prices from their own Excel, else the cost sheet: start there -- unless the mail names codes on the rate
        # list. Those are priced off the list (5-Dec-2026: "SPR-C-0216: 500 nos" opened on "My own costing Excel", which
        # asked for a wire size the customer never had to give).
        named_codes = any(r.item.code and getattr(r, "match_confident", True) for r in self.requests)
        if self.spec_box is not None:
            cost = -1 if named_codes else self.source.findData("excel")
            if cost < 0 and not named_codes:
                cost = self.source.findData("cost")
            if cost >= 0:
                self.source.blockSignals(True)
                self.source.setCurrentIndex(cost)
                self.source.blockSignals(False)
            self._spec_changed(recalculate=False)
        self._source_changed()
        # item 56: fired last, once every widget _on_ai_matched()/
        # _on_ai_match_failed() touch (lines_table, lines_note, verdict,
        # single_form...) exists -- this screen has no plumbing to defer
        # construction otherwise, and starting the worker any earlier
        # risks the `done` signal landing before __init__ has returned.
        self.ai_match_btn.setVisible(self._ai_offered)

    def _populate_lines_table(self):
        """Fills self.lines_table from self.requests, or shows the "AI is
        still reading the mail" state while item 56's worker is in
        flight -- pulled out of __init__ so _on_ai_matched()/
        _on_ai_match_failed() can call it again once a real answer (or
        none) comes back, instead of duplicating the row-building logic."""
        self.lines_table.setRowCount(0)
        if self._ai_pending:
            self.ai_loading_label.setVisible(True)
            self.lines_note.setVisible(False)
            self.lines_table.setVisible(False)
            self.line_actions.setVisible(False)
            self.unmatched_note.setVisible(False)
            return
        self.ai_loading_label.setVisible(False)
        for r, req in enumerate(self.requests):
            self.lines_table.insertRow(r)
            qty = req.quantity if req.confident else Decimal(1)
            offered = self._offered(req.item, qty)[0]
            cells = [req.item.code, req.item.description, f"{qty}", req.item.unit,
                     f"{offered}", "",
                     self._price_source_text(req.item, qty, offered, req), self._availability_text(req.item, qty)]
            for c, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                if c in (0, 1, 5, 6, 7):
                    cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                if c in (6, 7) and text:
                    cell.setToolTip(text)               # the column is narrow and elides: the whole sentence is here
                if c == 4:
                    breaks = price_source.breaks_text(req.item, lambda v: CB.get_quoting().indian_currency(v).removesuffix(".00"))
                    if breaks:
                        cell.setToolTip(i18n.t("Price breaks") + ": " + breaks)
                if c == 2 and not req.confident:
                    cell.setBackground(theme.qcolor(theme.WARN_BG))
                    cell.setToolTip(i18n.t("No quantity was written next to "
                                           "this code — check it."))
                # item 55/56: a code is exact (find_requests()), but a
                # free-text line -- whether matched locally
                # (find_free_text_requests()) or by AI (ai_match.py) -- is
                # Prism's best GUESS at which rate-list row a line of the
                # mail meant. Shown on the Code/Description cells, not
                # just Qty: the whole row, not only its quantity, is what
                # needs checking here. Always on for an AI match (item
                # 56's own instruction: "we still have to keep check
                # this" -- nothing an AI matched is ever shown as
                # pre-confirmed, regardless of how sure it says it is).
                if c in (0, 1) and not req.match_confident:
                    cell.setBackground(theme.qcolor(theme.WARN_BG))
                    cell.setToolTip(i18n.t(
                        "Prism's best guess for \"{line}\" — not a catalogue "
                        "code, check the row before sending.").replace(
                            "{line}", req.evidence[:120]))
                self.lines_table.setItem(r, c, cell)
        head = self.lines_table.horizontalHeader()
        row_h = self.lines_table.verticalHeader().defaultSectionSize()
        self.lines_table.setFixedHeight(
            head.sizeHint().height() + row_h * max(2, min(8, len(self.requests))) + 4)
        self.lines_table.setVisible(self._lines_mode)
        self.line_actions.setVisible(self._lines_mode)
        self._sync_line_buttons()
        if self._lines_from_ai:
            note = i18n.t(
                "Every item Prism could read from the mail, matched to your "
                "rate list by AI — highlighted rows are not a catalogue "
                "code, check them before sending. Qty and Rate can be "
                "edited.")
        elif self._lines_from_free_text:
            note = i18n.t(
                "Every item Prism could read from the mail, matched to your "
                "rate list by wording (not a catalogue code) — highlighted "
                "rows are Prism's best guess, check them. Qty and Rate can "
                "be edited.")
        else:
            note = i18n.t(
                "Every product code in the mail, priced from your rate list. "
                "Qty and Rate can be edited.")
        self.lines_note.setText(note)
        self.lines_note.setVisible(self._lines_mode)
        self.unmatched_note.setText(i18n.t(
            "Could not match {n} line(s) from the mail to anything on your "
            "rate list — add them yourself if they belong in this "
            "quotation:\n{lines}").replace(
                "{n}", str(len(self._unmatched_free_text))).replace(
                "{lines}", "\n".join(
                    f"  • {ln}" for ln in self._unmatched_free_text)))
        self.unmatched_note.setVisible(bool(self._unmatched_free_text))

    # ── item 56: AI matching for a free-text, no-code inquiry ──────────────
    def _on_match_with_ai_clicked(self):
        self.ai_match_btn.setVisible(False)
        self._ai_pending = True
        self._populate_lines_table()
        self._start_ai_match()

    def _start_ai_match(self):
        api_key = (self.cfg.get("openrouter_api_key") or "").strip()
        self._ai_worker = AIMatchWorker(
            api_key, autoquote.inquiry_text(self.row), self.items)
        self._ai_worker.done.connect(self._on_ai_matched)
        self._ai_worker.failed.connect(self._on_ai_match_failed)
        self._ai_worker.start()

    def _fall_back_to_local_matching(self):
        """No key, or the AI call itself failed -- never a dead end, just
        a less accurate one. Same local matching item 55 already proved
        correct on the owner's own real inquiry and rate list."""
        quoting = CB.get_quoting()
        free_requests, unmatched = quoting.find_free_text_requests(
            autoquote.inquiry_text(self.row), self.items)
        self._ai_pending = False
        if len(free_requests) >= 2:
            self.requests = free_requests
            self._unmatched_free_text = unmatched
            self._lines_from_free_text = True
            self._apply_memory()
        self._lines_mode = len(self.requests) >= 2
        self.single_form.setVisible(not self._lines_mode)
        self.add_actions.setVisible(not self._lines_mode)
        self._populate_lines_table()
        self._recalculate()

    def _on_ai_matched(self, requests: list, unmatched: list):
        self._ai_pending = False
        if len(requests) >= 2:
            self.requests = requests
            self._unmatched_free_text = unmatched
            self._lines_from_ai = True
            self._lines_mode = True
            self._apply_memory()
        else:
            # DeepSeek also found fewer than two usable lines -- fall back
            # to the same local matching a missing key would have used,
            # rather than leaving the screen on its loading state forever.
            self._fall_back_to_local_matching()
            return
        self.single_form.setVisible(not self._lines_mode)
        self.add_actions.setVisible(not self._lines_mode)
        self._populate_lines_table()
        self._recalculate()

    def _on_ai_match_failed(self, error: str):
        QMessageBox.warning(self, i18n.t("Matching the mail"), i18n.t(
            "Couldn't ask AI to match the items in this mail ({error}) — "
            "matching them by wording instead.").replace("{error}", error))
        self._fall_back_to_local_matching()
        self.ai_match_btn.setVisible(True)

    def _compare(self):
        _CompareDialog(self).exec()

    def _show_attachments(self):
        # Relayed through the inquiry screen, not a signal of this
        # dialog's own: InquiryDialog.attach_to_prism is the one thing
        # main_window is actually wired to (see main_window.py), and this
        # window's parent IS that screen whenever it was opened the
        # normal way ("Prepare a quotation" on a row).
        parent = getattr(self, "parent_dialog", None)
        on_attach = (parent.attach_to_prism.emit
                    if parent is not None
                    and hasattr(parent, "attach_to_prism") else None)
        _AttachmentsDialog(self.row, on_attach, self).exec()

    # ── which pricing route ───────────────────────────────────────────────
    def _mode(self) -> str:
        return self.source.currentData() or "rates"

    def _source_changed(self, *_):
        """Show only the boxes the chosen route actually uses.

        Rate, unit and description stay visible either way — see the comment
        above rate_edit — because "let me type the final number myself" is
        just as real a need on the cost-sheet route as on the rate list.
        Only weight is route-specific: it means nothing outside a per-kg
        cost-sheet line."""
        excel = self._mode() == "excel"
        cost = self._mode() == "cost" or excel
        for widget in (self.item_picker, self.item_row_label):
            widget.setVisible(not cost)
        for widget in (self.weight, self.weight_label):
            widget.setVisible(cost and not excel)
        if self.spec_box is not None:
            self.spec_box.setVisible(cost)
        self.verdict.setVisible(not cost)
        self.verdict_detail.setVisible(not cost and not self._confident)
        self.workings.setVisible(cost)
        self._recalculate()

    def _spec_changed(self, *_a, recalculate: bool = True):
        """The sizes changed: the weight, the wording and the material's per-kg line follow, then the price."""
        if self.spec_box is None:
            return
        quoting = CB.get_quoting()
        fig = self.spec_box.figures()
        self._populating = True
        self.weight.setText(spring_weight_text(fig.weight_kg))
        self.description.setText(self.spec_box.description())
        self._populating = False
        if self._sheet is not None:
            self.cost_lines = spec_packs.cost_lines_for(self._sheet, self.spec_box.material(), quoting)
        if recalculate:
            self._recalculate()

    def _buyer_values_now(self) -> dict:
        if not hasattr(self, "buyer_address"):
            return {}
        return {"address": self.buyer_address.toPlainText(), "gstin": self.buyer_gstin.text(), "ship_to": self.ship_to.toPlainText(),
                "other_ref": self.other_ref.text(), "destination": self.destination.text()}

    def _apply_buyer_details(self):
        values = self._buyer_values_now()
        if values:
            buyer_details.apply(self.quote, self.row, {k: buyer_details._clean(v) for k, v in values.items()})

    def _buyer_changed(self, *_):
        """The buyer's details were typed: check the GSTIN, take the state from it (it decides CGST+SGST or IGST), and redraw the quotation."""
        values = self._buyer_values_now()
        text = buyer_details.problem(values)
        self.buyer_gstin_note.setText(i18n.t(text) if text else "")
        state = buyer_details.gstin_state(values.get("gstin", ""))
        if state and self.buyer_state is not None:
            index = self.buyer_state.findData(state)
            if index >= 0 and index != self.buyer_state.currentIndex():
                self.buyer_state.setCurrentIndex(index)          # redraws through its own signal
                return
        if getattr(self, "quote", None) is not None:
            self._recalculate()

    def _remember_buyer_details(self):
        """The quotation is being saved or sent: keep the buyer's details on the inquiry's row and in the buyer book for next time."""
        values = self._buyer_values_now()
        if values:
            try:
                buyer_details.remember(self._memory_folder(), self.row, {k: buyer_details._clean(v) for k, v in values.items()})
            except Exception:                           # noqa: BLE001 — never stops a quotation
                pass

    def _buyer_state(self) -> str:
        return (self.buyer_state.currentData() or "") if self.buyer_state is not None else ""

    def _sync_line_buttons(self):
        row = self.lines_table.currentRow()
        have = 0 <= row < len(self.requests)
        self.change_item_btn.setEnabled(have)
        self.remove_line_btn.setEnabled(have and len(self.requests) > 1)
        chosen_optional = have and bool(getattr(self.requests[row], "optional", False))
        self.optional_btn.setText(i18n.t("Include again") if chosen_optional else i18n.t("Make optional"))
        others = sum(1 for i, req in enumerate(self.requests) if i != row and not getattr(req, "optional", False)) if have else 0
        self.optional_btn.setEnabled(have and (chosen_optional or others > 0))        # a quotation needs at least one item that counts

    def _ask_item(self, current, wording: str):
        """The window that asks which rate-list row a line means (a seam: tests answer it)."""
        dlg = _ItemPickerDialog(self.items, current, self, wording=wording)
        return dlg.chosen() if dlg.exec() == QDialog.Accepted else None

    def _change_item(self):
        """Give the selected line another rate-list row. Quantity stays, the rate follows the new row's list rate (a typed rate does not
        survive a different item), and the line is no longer marked as a guess: the owner chose it."""
        r = self.lines_table.currentRow()
        if not 0 <= r < len(self.requests):
            return
        req = self.requests[r]
        item = self._ask_item(req.item, getattr(req, "evidence", "") or req.item.description)
        if item is None or item is req.item:
            return
        quoting = CB.get_quoting()
        qty_cell = self.lines_table.item(r, 2)
        quantity = quoting.to_decimal(qty_cell.text() if qty_cell else "") or Decimal(1)
        req.item, req.match_confident, req.corrected = item, True, True
        req.remembered = False
        self._filling_lines = True
        try:
            for c, text in ((0, item.code), (1, item.description), (3, item.unit), (4, f"{self._offered(item, quantity)[0]}")):
                cell = self.lines_table.item(r, c)
                if cell is not None:
                    cell.setText(text)
            for c in (0, 1):
                cell = self.lines_table.item(r, c)
                if cell is not None:
                    cell.setBackground(theme.qcolor("#ffffff"))
                    cell.setToolTip("")
        finally:
            self._filling_lines = False
        self._finalise_lines()

    def _included_items(self) -> list:
        return [req.item for req in self.requests if not getattr(req, "optional", False)]

    def _optional_items(self) -> list:
        return [req.item for req in self.requests if getattr(req, "optional", False)]

    def _toggle_optional(self):
        """Price the selected line as an optional or alternative item: printed under the quotation, left out of its total, GST and quantity count. Never the
        last line that counts."""
        r = self.lines_table.currentRow()
        if not 0 <= r < len(self.requests):
            return
        req = self.requests[r]
        if not getattr(req, "optional", False) and sum(1 for x in self.requests if not getattr(x, "optional", False)) <= 1:
            return
        req.optional = not getattr(req, "optional", False)
        self._finalise_lines()
        self._sync_line_buttons()

    def _style_optional_rows(self):
        """Optional rows are drawn in italics with "optional" beside the amount, so the table says what the total counts."""
        self._filling_lines = True
        try:
            for r, req in enumerate(self.requests):
                optional = bool(getattr(req, "optional", False))
                for c in range(self.lines_table.columnCount()):
                    cell = self.lines_table.item(r, c)
                    if cell is None:
                        continue
                    font = cell.font()
                    font.setItalic(optional)
                    cell.setFont(font)
                amount = self.lines_table.item(r, 5)
                if amount is not None:
                    text = amount.text().removesuffix(" · " + i18n.t("optional"))
                    amount.setText(text + (" · " + i18n.t("optional") if optional else ""))
        finally:
            self._filling_lines = False

    def _remove_line(self):
        """Leave the selected line out. The last line cannot be removed (a quotation needs one); a removed line is not remembered."""
        r = self.lines_table.currentRow()
        if not 0 <= r < len(self.requests) or len(self.requests) <= 1:
            return
        del self.requests[r]
        self._filling_lines = True
        try:
            self.lines_table.removeRow(r)
        finally:
            self._filling_lines = False
        self._finalise_lines()
        self._sync_line_buttons()

    def _availability(self) -> dict:
        if not hasattr(self, "_availability_entries"):
            try:
                self._availability_entries = availability.load(self._memory_folder())
            except Exception:                           # noqa: BLE001
                self._availability_entries = {}
        return self._availability_entries

    def _availability_text(self, item, quantity) -> str:
        found = availability.status(self._availability(), getattr(item, "code", ""), CB.get_quoting().to_decimal(quantity) or Decimal(1))
        return i18n.t(found.text) if found else ""

    def _single_items(self) -> list:
        """The rate-list item behind each line of a single-form quotation, in order (None for a line priced from a cost sheet or by hand)."""
        current = self.item_picker.currentData() if self._mode() == "rates" else None
        return [item for _line, item in self._added] + [current]

    def _add_this_item(self):
        """Keep the item on screen in the quotation and clear the boxes for the next one; with a several-item enquiry the next item is loaded."""
        line = getattr(self, "_current_line", None)
        if self.quote is None or line is None or getattr(self, "_lines_mode", False):
            return
        item = self.item_picker.currentData() if self._mode() == "rates" else None
        self._added.append((line, item))
        self._rate_dirty = False
        if self.spec_box is not None and self.spec_box.which is not None and self.spec_box.which.currentIndex() + 1 < self.spec_box.which.count():
            self.spec_box.which.setCurrentIndex(self.spec_box.which.currentIndex() + 1)      # its quantity follows through _spring_picked
        else:
            self.quantity.setText("1")
            self.description.setText("")
        self._sync_added()
        self._recalculate()

    def _undo_add(self):
        if not self._added:
            return
        self._added.pop()
        self._sync_added()
        self._recalculate()

    def _sync_added(self):
        quoting = CB.get_quoting()
        self.added_note.setVisible(bool(self._added))
        self.undo_add_btn.setVisible(bool(self._added))
        self.added_note.setText(i18n.t("Already in the quotation:") + "\n" + "\n".join(
            f"{i}. {line.description.partition(chr(10))[0][:70]} — {line.quantity} {line.unit} × ₹{quoting.indian_currency(line.rate)} = "
            f"₹{quoting.indian_currency(line.amount)}" for i, (line, _item) in enumerate(self._added, 1)))

    def _availability_note(self) -> str:
        """The quotation's note: what is in stock and what is not, per line (availability.py). "" without an availability file."""
        quoting = CB.get_quoting()
        if getattr(self, "_lines_mode", False):
            pairs = []
            for r, req in enumerate(self.requests):
                cell = self.lines_table.item(r, 2)
                pairs.append((req.item.description or req.item.code, req.item.code,
                              quoting.to_decimal(cell.text() if cell else "") or Decimal(1)))
        else:
            pairs = [(item.description or item.code, item.code, line.quantity) for line, item in self._added if item is not None]
            if self._mode() == "rates" and self.item_picker.currentData() is not None:
                item = self.item_picker.currentData()
                pairs.append((item.description or item.code, item.code, quoting.to_decimal(self.quantity.text()) or Decimal(1)))
            if not pairs:
                return ""
        return availability.note(pairs, self._availability())

    def _apply_product_terms(self):
        """This product line's payment, delivery, validity, intro and terms (product_terms.py), when the owner wrote one for the first item's group."""
        if not hasattr(self, "_product_terms"):
            try:
                self._product_terms = product_terms.load(self._memory_folder())
            except Exception:                           # noqa: BLE001
                self._product_terms = {}
        if getattr(self, "_lines_mode", False):
            items = self._included_items()                  # quote.lines holds the lines that count, in this order (optional ones are kept apart)
        elif (self._mode() == "rates" and self.item_picker.currentData() is not None) or self._added:
            items = self._single_items()
        else:
            items = []
        product_terms.apply(self.quote, product_terms.for_items(self._product_terms, items[:1] if items and items[0] is not None else []))
        product_terms.fill_hsn(self.quote.lines, items, self._product_terms)
        product_terms.fill_hsn(getattr(self.quote, "optional_lines", []) or [], self._optional_items() if getattr(self, "_lines_mode", False) else [],
                               self._product_terms)

    def _extra_blocks(self) -> list:
        """Price breaks / foreign-currency equivalent for this quotation (quote_blocks.py), per the owner's switches in Pipeline & wording."""
        extras = quote_blocks.of(self.cfg)
        if not extras["price_breaks"] and not extras["currency"]:
            return []
        if getattr(self, "_lines_mode", False):
            items = [req.item for req in self.requests]
        else:
            items = [i for i in self._single_items() if i is not None]
        quoting = CB.get_quoting()
        return quote_blocks.blocks(extras, items, self.quote.total,
                                   lambda v: quoting.indian_currency(v).removesuffix(".00"))

    def _preview_text(self) -> str:
        quoting = CB.get_quoting()
        text = quoting.render_text(self.quote, settings_of(self.cfg).get("company", ""))
        for heading, lines in getattr(self.quote, "blocks", None) or []:
            text += "\n\n" + i18n.t(heading) + ":\n" + "\n".join("  " + x for x in lines)
        return text

    def _offered(self, item, quantity):
        """(rate, why): what this customer pays for this item (customer_prices.py) — the list rate with why == "" when they have no price of their own."""
        quoting = CB.get_quoting()
        quantity = quoting.to_decimal(quantity) or Decimal(1)
        listed = item.rate_for(quantity)
        if not hasattr(self, "_customer_rules"):
            try:
                self._customer_rules = customer_prices.load(self._memory_folder())
            except Exception:                           # noqa: BLE001
                self._customer_rules = []
        found = customer_prices.offer(self._customer_rules, self.row.get("Email", ""), self.row.get("Customer", ""),
                                      getattr(item, "code", ""), listed)
        return (found.rate, found.why) if found else (listed, "")

    def _spring_picked(self, readings: dict):
        """Another item of a several-item enquiry was picked in the sizes box: its quantity (when the enquiry gave one) becomes the quotation's."""
        if "quantity" in readings:
            text = spec_packs._fmt(readings["quantity"].value)
            self._spec_quantity = text
            self.quantity.setText(text)
            self._ask_qty.setText(i18n.t("Quantity: {n}").replace("{n}", text))

    def _memory_folder(self) -> str:
        """Where match_memory.json lives: the inquiry folder, beside the register."""
        try:
            return self.parent_dialog._root() or ""
        except Exception:                               # noqa: BLE001
            return ""

    def _customer_key(self) -> str:
        return (self.row.get("Email", "") or "").strip().lower()

    def _apply_memory(self):
        """Rows matched by wording or by AI take what the owner sent this customer's wording against before (match_memory.py)."""
        if self._lines_from_ai or self._lines_from_free_text:
            match_memory.apply_to_requests(self._memory_folder(), self.requests, self.items, self._customer_key())

    def _remember_matches(self):
        """The quotation is going out: keep what the owner just confirmed — wording → rate-list code — for next time. A code-matched row
        needs no memory (the mail named the code); a failure to write the file never stops a send."""
        folder, customer = self._memory_folder(), self._customer_key()
        try:
            if getattr(self, "_lines_mode", False):
                for req in self.requests:
                    corrected = getattr(req, "corrected", False)
                    if (corrected or self._lines_from_ai or self._lines_from_free_text) \
                            and getattr(req, "evidence", "") and getattr(req.item, "code", ""):
                        match_memory.remember(folder, req.evidence, req.item.code, customer,
                                              "corrected" if corrected else "sent")
            elif self._mode() == "rates":
                item = self.item_picker.currentData()
                picked = item is not None and item is not getattr(self, "_first_suggestion", None)
                if picked and getattr(item, "code", ""):
                    match_memory.remember(folder, self.row.get("Product asked", ""), item.code, customer, "picked")
        except Exception:                               # noqa: BLE001
            pass

    def _price_source_text(self, item, quantity, rate, req=None) -> str:
        """The "Price from" cell: rate list / slab / typed over by hand, and how the row was tied to the list (price_source.py)."""
        quoting = CB.get_quoting()
        how = (price_source.BY_PICKED if getattr(req, "corrected", False)
               else price_source.BY_MEMORY if getattr(req, "remembered", False)
               else price_source.BY_AI if getattr(self, "_lines_from_ai", False)
               else price_source.BY_WORDS if getattr(self, "_lines_from_free_text", False)
               else price_source.BY_CODE)
        def money(value):
            return quoting.indian_currency(value).removesuffix(".00")
        offered, why = self._offered(item, quantity)
        return i18n.t(price_source.source_of(item, quantity, rate, how, money=money,
                                             offered=offered if why else None, why=why))

    def _lines_from_table(self) -> list:
        quoting = CB.get_quoting()
        lines = []
        for r, req in enumerate(self.requests):
            def text(c):
                cell = self.lines_table.item(r, c)
                return cell.text().strip() if cell else ""
            quantity = quoting.to_decimal(text(2)) or Decimal(1)
            rate = quoting.to_decimal(text(4))
            offered, why = self._offered(req.item, quantity)
            basis = ("customer price" if why else "rate list") if rate == offered else "entered by hand"
            lines.append(quoting.QuoteLine(
                req.item.description or req.item.code, quantity,
                text(3) or req.item.unit, rate, req.item.hsn, basis=basis))
        return lines

    def _numbers_taken(self) -> list:
        """See autoquote.numbers_in_use(); read once for this window."""
        if getattr(self, "_taken", None) is None:
            root = ""
            try:
                root = self.parent_dialog._paths().root
            except Exception:                           # noqa: BLE001
                pass
            self._taken = autoquote.numbers_in_use(root)
        return self._taken

    def _finalise_lines(self):
        quoting = CB.get_quoting()
        settings = settings_of(self.cfg)
        lines = self._lines_from_table()
        counted = [l for l, req in zip(lines, self.requests) if not getattr(req, "optional", False)]
        optional = [l for l, req in zip(lines, self.requests) if getattr(req, "optional", False)]
        rows = getattr(self.parent_dialog, "_register_rows", []) or []
        self.quote = autoquote.build_quotation(self.cfg, self.row, rows, counted,
                                               self._numbers_taken())
        self.quote.optional_lines = optional
        self.quote.buyer_state = self._buyer_state()
        self.quote.terms.notes = self._availability_note()
        self._apply_buyer_details()
        self._apply_product_terms()
        self.quote.blocks = self._extra_blocks()
        self._filling_lines = True
        for r, line in enumerate(lines):
            cell = self.lines_table.item(r, 5)
            if cell is not None:
                cell.setText(quoting.indian_currency(line.amount))
            source = self.lines_table.item(r, 6)
            if source is not None and r < len(self.requests):
                words = self._price_source_text(self.requests[r].item, line.quantity, line.rate, self.requests[r])
                source.setText(words)
                source.setToolTip(words)
            stock = self.lines_table.item(r, 7)
            if stock is not None and r < len(self.requests):
                words = self._availability_text(self.requests[r].item, line.quantity)
                stock.setText(words)
                stock.setToolTip(words)
        self._filling_lines = False
        self.preview.setPlainText(self._preview_text())
        self._style_optional_rows()
        self.quote_line_label.setText(i18n.t("{n} lines").format(n=len(counted))
                                      + (" + " + i18n.t("{n} optional").format(n=len(optional)) if optional else ""))
        self.total_label.setText(f"₹{quoting.indian_currency(self.quote.total)}")
        first = counted[0].description if counted else ""
        if not self.subject.text().strip():
            self.subject.setText(
                f"{i18n.t('Quotation')} {self.quote.number} — {first[:50]}")
        if not self.mail_body.toPlainText().strip():
            self.mail_body.setPlainText(_default_body(self.quote, settings))

    @property
    def quote(self):
        return self._quote

    @quote.setter
    def quote(self, value):
        self._quote = value
        self._sync_buttons()

    def _sync_buttons(self):
        """Send and Save are live only while there is a quotation: with nothing priced they looked ready and did nothing."""
        for name in ("save_btn", "send_btn"):
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(self._quote is not None)

    def _recalculate(self, *_):
        if getattr(self, "_lines_mode", False):
            if not getattr(self, "_filling_lines", False):
                self._finalise_lines()
            return
        if self._mode() == "excel":
            self._recalculate_from_excel()
        elif self._mode() == "cost":
            self._recalculate_from_cost()
        else:
            self._recalculate_from_rates()

    def _item_picked(self, *_):
        """A fresh pick from the list is a fresh start: the description, unit
        and any typed-over rate all reset to what this item actually says,
        rather than keeping the previous item's hand-typed leftovers."""
        item = self.item_picker.currentData()
        if item is not None:
            self._populating = True
            self.description.setText(item.description)
            self.unit_edit.setText(item.unit)
            self._populating = False
            self._rate_dirty = False
            if self._no_match:
                self.verdict_detail.setVisible(False)             # they have picked it now
        self._recalculate()

    def _rate_edited(self, *_):
        """Distinguish the owner typing a number from Prism writing one in —
        only the former should stick through the next recalculation."""
        if self._populating:
            return
        self._rate_dirty = True
        self._recalculate()

    def _set_rate_text(self, rate):
        self._populating = True
        self.rate_edit.setText(f"{rate:.2f}")
        self._populating = False

    def _finalise(self, line, description: str):
        """Everything the two routes share: number it, wrap it in the terms,
        render it, and fill the covering mail if it is still untouched."""
        quoting = CB.get_quoting()
        settings = settings_of(self.cfg)
        rows = getattr(self.parent_dialog, "_register_rows", []) or []
        self._current_line = line
        everything = [added for added, _item in self._added] + [line]
        self.quote = autoquote.build_quotation(self.cfg, self.row, rows, everything,
                                               self._numbers_taken())
        self.quote.optional_lines = []
        self.quote.buyer_state = self._buyer_state()
        self.quote.terms.notes = self._availability_note()
        self._apply_buyer_details()
        self._apply_product_terms()
        self.quote.blocks = self._extra_blocks()
        self.preview.setPlainText(self._preview_text())
        self.quote_line_label.setText(
            (i18n.t("{n} items in this quotation").format(n=len(everything)) + "\n" if len(everything) > 1 else "")
            + f"{description[:80]}\n{line.quantity} {line.unit} × "
            f"₹{quoting.indian_currency(line.rate)} = "
            f"₹{quoting.indian_currency(line.amount)}"
            + (f"\n{i18n.t('Price from')}: {i18n.t(line.basis)}" if line.basis else ""))
        self.total_label.setText(f"₹{quoting.indian_currency(self.quote.total)}")
        if not self.subject.text().strip():
            self.subject.setText(
                f"{i18n.t('Quotation')} {self.quote.number} — {description[:50]}")
        if not self.mail_body.toPlainText().strip():
            self.mail_body.setPlainText(_default_body(self.quote, settings))

    def _recalculate_from_rates(self):
        quoting = CB.get_quoting()
        item = self.item_picker.currentData()
        if item is None:
            if not self._added:
                self.quote = None                                 # nothing chosen: nothing to save or send
                self.preview.setPlainText("")
            self.total_label.setText("")
            self.quote_line_label.setText(i18n.t("Pick an item to see the price."))
            return
        quantity = quoting.to_decimal(self.quantity.text()) or Decimal(1)
        suggested, why = self._offered(item, quantity)
        if self._rate_dirty:
            rate, basis = quoting.to_decimal(self.rate_edit.text()) or suggested, \
                "entered by hand"
        else:
            rate, basis = suggested, ("customer price" if why else "rate list")
            self._set_rate_text(rate)
        description = self.description.text().strip() or item.description
        unit = self.unit_edit.text().strip() or item.unit
        self._finalise(
            quoting.QuoteLine(description, quantity, unit, rate, item.hsn,
                              basis=basis),
            description)

    def _recalculate_from_excel(self):
        """The price their own costing Excel gives (own_sheet.py): the sizes from the enquiry go into the cells they chose, their
        formulas run on a copy in memory, the price cell comes out. Every value put in is shown, so a wrong cell is plain to see."""
        quoting = CB.get_quoting()
        quantity = quoting.to_decimal(self.quantity.text()) or Decimal(1)
        description = self.description.text().strip() or self.row.get("Product asked", "")
        unit = self.unit_edit.text().strip() or "nos"
        if self._rate_dirty:
            rate = quoting.to_decimal(self.rate_edit.text())
            self.workings.setPlainText(i18n.t(
                "Rate entered by hand — your Excel's price is not used for a rate you typed yourself. Clear the rate box to let "
                "Prism work it out again."))
            self._finalise(quoting.QuoteLine(description, quantity, unit, rate, "", basis="entered by hand"), description)
            return
        values = self.spec_box.values() if self.spec_box is not None else {}
        if self.spec_box is not None:
            fig = self.spec_box.figures()
            for key in ("wire", "od", "id", "total_coils", "active_coils"):
                if key not in values and getattr(fig, key, None) is not None:
                    values[key] = getattr(fig, key)
        pack = self.spec_box.pack if self.spec_box is not None else spec_packs.SPRINGS
        out = own_sheet.work_out(self._own_sheet, values, quantity, pack)
        lines = [i18n.t("Put into {file}:").replace("{file}", os.path.basename(self._own_sheet.get("path", "")))]
        lines += [f"  {label:<14} {spec_packs._fmt(v) if not isinstance(v, str) else v:<16} in {ref}" for label, ref, v in out.used]
        if out.problem:
            self.workings.setPlainText("\n".join(lines + ["", i18n.t(out.problem)]))
            self.preview.setPlainText("")
            self.quote = None
            self.total_label.setText("")
            self.quote_line_label.setText(i18n.t("Your sheet could not price this yet."))
            return
        rate = quoting.rupees(out.price)
        lines += ["", i18n.t("Your sheet's price: Rs. {price} per piece ({cell})").replace(
            "{price}", quoting.indian_currency(rate)).replace("{cell}", self._own_sheet.get("price", ""))]
        if out.weight is not None:
            lines.append(i18n.t("Weight each: {kg} kg").replace("{kg}", spec_packs._fmt(round(out.weight, 5))))
        lines.append(i18n.t("For all {n}: Rs. {total}").replace("{n}", f"{quantity:,.0f}").replace(
            "{total}", quoting.indian_currency(quoting.rupees(rate * quantity))))
        self.workings.setPlainText("\n".join(lines))
        self._set_rate_text(rate)
        self._finalise(quoting.QuoteLine(description, quantity, unit, rate, "", basis="your costing Excel"), description)

    def _recalculate_from_cost(self):
        """Run the owner's own formulas and show every line of the working.

        The breakdown is on screen rather than folded into one number because
        this is the number they will be asked to justify on the phone, and a
        rate they cannot explain is a rate they will not send.
        """
        quoting = CB.get_quoting()
        quantity = quoting.to_decimal(self.quantity.text()) or Decimal(1)
        description = self.description.text().strip() or self.row.get(
            "Product asked", "")
        unit = self.unit_edit.text().strip() or "nos"

        # A rate typed by hand skips the formula entirely — the cost sheet is
        # a way to WORK a rate out, not the only way to have one, and an item
        # the sheet has no line for (a one-off, an odd size) should not be
        # stuck without a price just because there is no formula for it.
        if self._rate_dirty:
            rate = quoting.to_decimal(self.rate_edit.text())
            self.workings.setPlainText(i18n.t(
                "Rate entered by hand — the cost-sheet working below is not "
                "shown for a rate you typed yourself. Clear the rate box to "
                "let Prism work it out again."))
            self._finalise(
                quoting.QuoteLine(description, quantity, unit, rate, "",
                                  basis="entered by hand"),
                description)
            return

        weight = quoting.to_decimal(self.weight.text())
        needs_weight = any(line.basis == quoting.PER_KG
                           for line in self.cost_lines)
        if needs_weight and weight <= 0:
            self.workings.setPlainText(i18n.t(
                "Your cost sheet charges for material by the kilogram, so "
                "Prism needs the weight of one piece before it can work "
                "anything out — or type a rate below yourself."))
            self.preview.setPlainText("")
            self.quote = None
            self.total_label.setText("")
            self.quote_line_label.setText(
                i18n.t("Enter the weight to see the price."))
            return

        breakdown = quoting.cost_sheet(self.cost_lines, weight_kg=weight,
                                       quantity=quantity)
        # The label is translated; the quantity is substituted into it. Passing
        # "For 5000" to i18n.t() would put one catalogue entry per quantity
        # anybody ever quotes, and none of them would ever be translated.
        for_all = i18n.t("For all {n}").replace("{n}", f"{quantity:,.0f}")
        # What the QUOTATION will total, which is the rounded rate multiplied
        # out — not the cost. Those two differ by the rounding, and the gap
        # grows with the quantity: at 5,000 pieces a rate rounded down by half
        # a paisa is ₹25 the owner never charged for. Showing only the cost
        # here would have them reading one number on screen and sending
        # another, which is the fastest way to lose their trust in the whole
        # calculation.
        charged = quoting.rupees(breakdown.per_piece * quantity)
        rows = [f"{name:<28} ₹{quoting.indian_currency(amount)}"
                for name, amount in breakdown.lines]
        rows += ["—" * 44,
                 f"{i18n.t('Costs you'):<28} ₹{quoting.indian_currency(breakdown.total)}",
                 f"{i18n.t('Per piece'):<28} ₹{quoting.indian_currency(breakdown.per_piece)}",
                 f"{for_all:<28} ₹{quoting.indian_currency(charged)}"]
        if charged != breakdown.total:
            difference = charged - breakdown.total
            rows.append(i18n.t(
                "The rate is rounded to the paisa, so the quotation comes to "
                "₹{gap} {direction} than the cost above.")
                .replace("{gap}", quoting.indian_currency(abs(difference)))
                .replace("{direction}", i18n.t("more") if difference > 0
                         else i18n.t("less")))
        self.workings.setPlainText("\n".join(rows))

        self._set_rate_text(breakdown.per_piece)
        self._finalise(
            quoting.QuoteLine(description, quantity, unit,
                              breakdown.per_piece, "", basis="cost sheet"),
            description)

    def _guardrail_findings(self) -> list:
        """What the owner's price checks (guardrail.py) say about this quotation before it goes out."""
        quoting = CB.get_quoting()
        lines = []
        if getattr(self, "_lines_mode", False):
            for r, req in enumerate(self.requests):
                def text(c, r=r):
                    cell = self.lines_table.item(r, c)
                    return cell.text().strip() if cell else ""
                quantity = quoting.to_decimal(text(2)) or Decimal(1)
                lines.append(guardrail.Line(req.item.description or req.item.code, quantity,
                                            quoting.to_decimal(text(4)), self._offered(req.item, quantity)[0]))
        elif self._mode() == "rates":
            item = self.item_picker.currentData()
            if item is not None:
                quantity = quoting.to_decimal(self.quantity.text()) or Decimal(1)
                rate = self.quote.lines[0].rate if self.quote and self.quote.lines else item.rate_for(quantity)
                lines.append(guardrail.Line(item.description or item.code, quantity, rate, self._offered(item, quantity)[0]))
        return guardrail.check(guardrail.of(self.cfg), lines, self.quote.total, money=quoting.indian_currency)

    def _confirm_guardrails(self, findings: list) -> bool:
        """The owner's own price rules were broken: show which, and let them send anyway. Default is to go back."""
        box = QMessageBox(QMessageBox.Warning, i18n.t("Check this price"),
                          i18n.t("This quotation breaks your own price checks:") + "\n\n"
                          + "\n".join("• " + i18n.t(f.text) for f in findings)
                          + "\n\n" + i18n.t("Send it anyway?"),
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setTextFormat(Qt.PlainText)
        box.button(QMessageBox.Yes).setText(i18n.t("Send anyway"))
        box.button(QMessageBox.No).setText(i18n.t("Go back"))
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def _finish(self, *, send: bool):
        if self.quote is None:
            return
        self._remember_buyer_details()
        quoting = CB.get_quoting()
        register = CB.get_register()
        parent = self.parent_dialog
        paths = parent._paths()

        folder = self.row.get("Folder", "") or paths.root
        try:
            os.makedirs(folder, exist_ok=True)
            # The CSV is the record Prism reads back; the PDF, on the
            # company's name, is what the customer is sent ([3]).
            written, pdf = documents.quotation_files(
                self.quote, settings_of(self.cfg), folder)
        except Exception as e:
            parent._explain(str(e))
            return
        # The quotation is the literal deliverable this dialog exists to
        # produce — it belongs in Artifacts the same way a rendered reel
        # does, not only in the inquiry's own job folder. Grouped under the
        # inquiry number rather than the quote number: the inquiry number is
        # the stable thread ID across quote → order → payment, so a chase or
        # revision later lands in the SAME folder as the original quote.
        try:
            task = self.row.get("Inquiry no", "") or self.quote.number
            CB.config.save_artifact(pdf or written, self.quote.number,
                                    kind="quote", task=task)
        except Exception:                               # noqa: BLE001
            pass

        if send:
            address = self.row.get("Email", "")
            if not address:
                QMessageBox.information(
                    self, i18n.t("Quotation"),
                    i18n.t("This inquiry has no email address to reply to."))
                return
            # Built rather than QMessageBox.question(...), for one reason:
            # the static helpers give no way to set a text format, and they
            # default to AutoText. `address` is the customer's own From header,
            # so markup in it would render as markup — in the dialog that
            # confirms who is being sent a quotation, and for how much. The
            # confirmation has to say what is actually about to happen.
            sender = self._sender()
            question = i18n.t("Send this quotation to {who} for "
                              "₹{total}, from {from}?").replace(
                "{who}", address).replace(
                "{total}", quoting.indian_currency(self.quote.total)
            ).replace("{from}", sender.get("address", "")
                      or i18n.t("your account"))
            findings = self._guardrail_findings()
            if findings and not self._confirm_guardrails(findings):
                return
            if not pdf:
                # Said before Yes, not after: the customer would otherwise
                # get a CSV the owner thought was a PDF (review F6).
                question = f"{documents.pdf_fallback_note()}\n\n{question}"
            confirm = QMessageBox(
                QMessageBox.Question, i18n.t("Send the quotation"),
                question, QMessageBox.Yes | QMessageBox.No, self)
            confirm.setTextFormat(Qt.PlainText)
            confirm.setDefaultButton(QMessageBox.No)
            if confirm.exec() != QMessageBox.Yes:
                return
            self._remember_matches()
            if not email_config.can_send(self.cfg):
                QMessageBox.information(
                    self, i18n.t("Quotation"),
                    i18n.t("Sending needs your outgoing account set up — "
                           "open the Email spamming add-on once and enter it. "
                           "Reading and sending are separate accounts on "
                           "purpose."))
                return
            busy_button(self.send_btn, True, i18n.t("Sending"))
            self._send_worker = SendWorker(
                email_config.cfg_for_sender(self.cfg, sender),
                [{"email": address,
                  "name": self.row.get("Contact person", "")}],
                self.subject.text(), self.mail_body.toPlainText(),
                [documents.attachment_for(written, pdf)])
            self._send_worker.done.connect(
                lambda sent, failed: self._sent(sent, failed))
            self._send_worker.failed.connect(self._send_failed)
            self._send_worker.start()
            return

        self._record(register, paths, sent=False)
        self.accept()

    def _sender(self) -> dict:
        """The account this quotation goes out from -- whichever the chooser
        is on, else the default. {} means "change nothing", which is what
        `cfg_for_sender()` does with it."""
        index = self.from_box.currentIndex()
        if 0 <= index < len(self._senders):
            return self._senders[index]
        return email_config.default_sender(self.cfg)

    def _sent(self, sent: list, failed: list):
        busy_button(self.send_btn, False)
        if failed:
            self.parent_dialog._explain(failed[0][1])
            return
        self._record(CB.get_register(), self.parent_dialog._paths(), sent=True)
        QMessageBox.information(
            self, i18n.t("Quotation"),
            i18n.t("Sent. The register now shows this inquiry as quoted, and "
                   "Prism will remind you if there is no reply."))
        self.accept()

    def _send_failed(self, message: str):
        busy_button(self.send_btn, False)
        self.parent_dialog._explain(message)

    def _record(self, register, paths, *, sent: bool):
        # A second quotation on a row that already had one is a revision —
        # said so in the sent log, because "we quoted them twice" and "we
        # revised our quotation" are different stories on the phone.
        revised = bool((self.row.get("Quotation no") or "").strip())
        register.mark_quoted(self.row, self.quote.number, self.quote.total)
        if not sent:
            # Saved but not sent is not "Quoted" — the customer has not seen a
            # price, so it must not go on the chase list.
            self.row["Status"] = register.NEW
            self.row["Notes"] = (self.row.get("Notes", "") + " " +
                                 i18n.t("quotation prepared, not sent")).strip()
        try:
            save = getattr(self.parent_dialog, "_save_register", None)
            if save is not None:
                save()          # keeps rows added to the file since it was read
            else:
                register.save(getattr(self.parent_dialog, "_register_rows", []),
                              paths.register_csv)
        except Exception as e:
            self.parent_dialog._explain(str(e))
            return
        if sent:
            log = getattr(self.parent_dialog, "_log_sent", None)
            if log is not None:
                log("revised" if revised else "quotation", self.row,
                    self.subject.text(), body=self.mail_body.toPlainText())


class _CompareDialog(PrismDialog):
    """Four panels side by side, so the owner can hold the customer's ask
    against their own numbers before a price goes out:

        what they asked for  ·  our rates
        materials this job needs  ·  our quotation

    Everything here is read off what the quotation screen already holds —
    the register row, the rate-list matches or cost-sheet lines, the live
    quotation — so it can never disagree with the figure about to be sent.
    Where something is not set up (no cost sheet, no drawing), the panel
    says so in a sentence rather than showing an empty box.
    """

    def __init__(self, quote_dialog, parent=None):
        super().__init__(
            i18n.t("Compare side by side"),
            i18n.t("What they asked for, against what you charge and what "
                   "it takes to make — and the quotation that comes out."),
            icon="grid", parent=parent or quote_dialog, closable=False,
            scrollable=True)
        self.setWindowTitle(i18n.t("Compare side by side"))
        self.resize(1080, 760)
        self.setMinimumSize(760, 520)
        q = quote_dialog
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.CARD_GAP)
        grid.setVerticalSpacing(theme.CARD_GAP)
        panels = [
            ("mail", i18n.t("What they asked for"), self._asked(q)),
            ("file", i18n.t("Our rates"), self._rates(q)),
            ("archive", i18n.t("Materials this job needs"), self._materials(q)),
            ("pencil", i18n.t("Our quotation"), self._quotation(q)),
        ]
        for index, (icon, title, text) in enumerate(panels):
            grid.addWidget(self._panel(icon, title, text),
                           index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        self.body.addStretch(1)
        self.footer.set_primary(
            self.button(i18n.t("Back to the quotation"), "primary",
                        icon_name="check", on_click=self.accept))

    # ── the four panels ───────────────────────────────────────────────────
    @staticmethod
    def _panel(icon: str, title: str, text: str) -> QWidget:
        card = C.Card()
        col = card.body((theme.CARD_PAD, theme.SPACE_4,
                         theme.CARD_PAD, theme.SPACE_4), theme.SPACE_2)
        head = QHBoxLayout()
        head.setSpacing(theme.SPACE_2)
        head.addWidget(C.IconPad(icon, theme.ACCENT, 28, theme.R_CONTROL, 14))
        head.addWidget(C.label(title, level="SECTION"), stretch=1)
        col.addLayout(head)
        col.addWidget(C.hairline())
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setObjectName("mono")
        box.setPlainText(text)
        box.setMinimumHeight(180)
        box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        col.addWidget(box, stretch=1)
        return card

    @staticmethod
    def _asked(q) -> str:
        row = q.row or {}
        lines = []

        def put(label: str, value):
            value = str(value or "").strip()
            if value:
                lines.append(f"{i18n.t(label):<16} {value}")
        put("Inquiry", row.get("Inquiry no"))
        put("Customer", row.get("Customer"))
        put("Contact", row.get("Contact person"))
        put("Email", row.get("Email"))
        put("Phone", row.get("Phone"))
        put("Received", " ".join(p for p in (row.get("Date received"),
                                             row.get("Time received")) if p))
        lines.append("")
        put("They want", row.get("Product asked"))
        put("Quantity", row.get("Quantity"))
        drawings = _CompareDialog._drawings(row)
        put("Drawing", (", ".join(os.path.basename(d) for d in drawings)
                        if drawings else
                        (row.get("Drawing") or i18n.t("No"))))
        if row.get("Notes"):
            lines += ["", i18n.t("Notes"), "  " + row["Notes"]]
        return "\n".join(lines) or i18n.t("Nothing was recorded for this inquiry.")

    @staticmethod
    def _rates(q) -> str:
        quoting = CB.get_quoting()
        lines = []
        if q.matches:
            lines.append(i18n.t("From your rate list — the rows closest to "
                                "what they asked for:"))
            lines.append("")
            for match in q.matches:
                item = match.item
                lines.append(f"  {item.label}")
                lines.append(f"    ₹{quoting.indian_currency(item.rate)} "
                             f"{i18n.t('per')} {item.unit or 'nos'}"
                             + (f"   HSN {item.hsn}" if item.hsn else ""))
                if item.slabs:
                    slabs = ", ".join(
                        f"₹{quoting.indian_currency(rate)} @ {int(minimum):,}"
                        for minimum, rate in sorted(item.slabs))
                    lines.append(f"    {i18n.t('Quantity slabs')}: {slabs}")
                lines.append(f"    {i18n.t('why')}: {match.reason}")
                lines.append("")
        elif q.items:
            lines.append(i18n.t("Nothing on your rate list matches what they "
                                "asked for. Pick a row by hand on the "
                                "quotation screen, or price it from the cost "
                                "sheet."))
            lines.append("")
        if q.cost_lines:
            lines.append(i18n.t("From your cost sheet:"))
            lines.append("")
            basis_words = {quoting.PER_KG: i18n.t("per kg"),
                           quoting.PER_PIECE: i18n.t("per piece"),
                           quoting.PER_LOT: i18n.t("per lot"),
                           quoting.PERCENT: "%"}
            for line in q.cost_lines:
                unit = basis_words.get(line.basis, line.basis)
                figure = (f"{line.rate:g}%" if line.basis == quoting.PERCENT
                          else f"₹{quoting.indian_currency(line.rate)} {unit}")
                lines.append(f"  {line.name:<28} {figure}")
        if not q.items and not q.cost_lines:
            lines.append(i18n.t("No rate list or cost sheet is set up. Add "
                                "one under Setup → Files."))
        rate_now = (q.rate_edit.text() or "").strip()
        if rate_now:
            lines += ["", i18n.t("Rate on the quotation screen now: ₹{rate} "
                                 "per unit").replace("{rate}", rate_now)]
        return "\n".join(lines).rstrip()

    @staticmethod
    def _materials(q) -> str:
        quoting = CB.get_quoting()
        row = q.row or {}
        lines = []
        materials = [l for l in q.cost_lines if l.basis == quoting.PER_KG]
        processes = [l for l in q.cost_lines if l.basis == quoting.PER_PIECE]
        setup = [l for l in q.cost_lines if l.basis == quoting.PER_LOT]
        overheads = [l for l in q.cost_lines if l.basis == quoting.PERCENT]
        weight = quoting.to_decimal(q.weight.text()) if q.weight.text() else None
        quantity = quoting.to_decimal(q.quantity.text()) or Decimal(1)

        if materials:
            lines.append(i18n.t("Material, from your cost sheet:"))
            for line in materials:
                text = f"  {line.name:<28} ₹{quoting.indian_currency(line.rate)} {i18n.t('per kg')}"
                if weight:
                    total_kg = weight * quantity
                    # "225 kg", not "225.000 kg" — Decimal keeps the places
                    # it was typed with, and a kilogram figure read aloud on
                    # the phone does not carry three noughts.
                    kg = f"{total_kg.normalize():f}"
                    text += (f"   → {kg} kg {i18n.t('for')} "
                             f"{quantity:,.0f} {i18n.t('pieces')} = "
                             f"₹{quoting.indian_currency(line.rate * total_kg)}")
                lines.append(text)
            if not weight:
                lines.append("  " + i18n.t("(type the weight of one piece on "
                                           "the quotation screen to see the "
                                           "total material)"))
            lines.append("")
        if processes:
            lines.append(i18n.t("Work on each piece:"))
            for line in processes:
                lines.append(f"  {line.name:<28} ₹{quoting.indian_currency(line.rate)}")
            lines.append("")
        if setup:
            lines.append(i18n.t("Once per order:"))
            for line in setup:
                lines.append(f"  {line.name:<28} ₹{quoting.indian_currency(line.rate)}")
            lines.append("")
        if overheads:
            lines.append(i18n.t("On top:"))
            for line in overheads:
                lines.append(f"  {line.name:<28} {line.rate:g}%")
            lines.append("")
        drawings = _CompareDialog._drawings(row)
        if drawings:
            lines.append(i18n.t("Drawings filed with this inquiry:"))
            for path in drawings:
                lines.append(f"  {os.path.basename(path)}")
            lines.append("  " + i18n.t("(Count quantities from the drawing "
                                       "on the Inquiries tab gives the "
                                       "take-off)"))
        if not q.cost_lines and not drawings:
            lines.append(i18n.t(
                "Your rate list gives a finished price, so the materials "
                "behind it are not listed here. Add a cost sheet under "
                "Setup → Files — material per kg, work per piece, setup per "
                "order — and this panel will show what the job takes."))
        return "\n".join(lines).rstrip()

    @staticmethod
    def _quotation(q) -> str:
        if q.quote is None:
            return i18n.t("Nothing has been priced yet — fill in the "
                          "quotation screen first.")
        quoting = CB.get_quoting()
        settings = settings_of(q.cfg)
        return quoting.render_text(q.quote, settings.get("company", ""))

    @staticmethod
    def _drawings(row: dict) -> list[str]:
        folder = (row or {}).get("Folder", "")
        try:
            if folder and os.path.isdir(folder):
                return [os.path.join(folder, n) for n in sorted(os.listdir(folder))
                        if n.lower().endswith(DRAWING_EXTENSIONS)
                        and not documents.is_ours(n)]
        except OSError:
            pass
        return []


def _quantity_of(row: dict) -> str:
    """The number out of "5000 nos", or 1 when they did not say."""
    import re
    match = re.search(r"[\d,]+", row.get("Quantity", "") or "")
    return match.group(0).replace(",", "") if match else "1"


def _default_body(quote, settings: dict) -> str:
    return autoquote.default_body(quote, settings)


def _default_body_legacy(quote, settings: dict) -> str:
    return i18n.t(
        "Dear Sir,\n\nThank you for your enquiry. Our quotation "
        "{number} is attached, valid for {days} days.\n\n"
        "Delivery: {delivery}\nPayment: {payment}\n\n"
        "Please let us know if you need anything clarified.\n\n"
        "Regards,\n{signature}"
    ).replace("{number}", quote.number).replace(
        "{days}", str(quote.terms.validity_days)).replace(
        "{delivery}", quote.terms.delivery).replace(
        "{payment}", quote.terms.payment).replace(
        "{signature}", settings.get("signature", "") or
        settings.get("company", ""))



def spring_weight_text(weight) -> str:
    """The weight box's text for a worked-out weight ("" when it could not be worked out)."""
    return "" if weight is None else spec_packs._fmt(weight)
