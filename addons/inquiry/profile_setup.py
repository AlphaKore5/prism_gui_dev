"""
Inquiry setup — step 5, "Quotation details"
───────────────────────────────────────────
What a professional Indian quotation carries besides the items (profile.py, docs/INQUIRY_SPEC_PACKS.md part 1), asked once:
your company (address, GSTIN, state, contact, PAN, logo), how the number is printed, bank and UPI with the advance asked, packing &
forwarding and the other defaults, the terms & conditions and the jurisdiction. All optional: left empty, the quotation keeps its plain
layout. A plain widget; setup.py saves `value()` to cfg["inquiry"]["profile"].
"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QSpinBox, QTextBrowser, QVBoxLayout, QWidget)

import i18n
import theme
from addons.inquiry import profile as P
from widgets import controls as C

EXAMPLE_TERMS = ("Prices are ex-works; GST extra as shown.\n"
                 "Delivery as stated, from receipt of a confirmed purchase order.\n"
                 "Interest @ 18% p.a. on payments delayed beyond the agreed terms.\n"
                 "Goods once dispatched against a confirmed order will not be taken back.")


def _group(title: str) -> tuple:
    card = C.Card()
    col = card.body(margins=(16, 14, 16, 14), spacing=8)
    col.addWidget(C.kicker(i18n.t(title)))
    form = QFormLayout()
    form.setHorizontalSpacing(theme.SPACE_3)
    form.setVerticalSpacing(theme.SPACE_2)
    col.addLayout(form)
    return card, form


class ProfileForm(QWidget):
    """`context()`, when given, returns the rest of the quotation settings ({"company", "signature", "terms"}) from the other setup
    tabs, so the preview at the foot of this one draws the quotation the way it will really go out."""

    def __init__(self, saved: dict | None = None, parent=None, context=None):
        super().__init__(parent)
        self._context = context
        p = dict(saved or {})
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(C.label(i18n.t(
            "What a proper quotation carries besides the items — the way your quotation from Tally or Busy looks. Fill in what you "
            "have; anything left empty is simply not printed, and with none of it the quotation keeps its plain layout."),
            level="SUPPORT", wrap=True))

        company, form = _group("Your company")
        self.address = QPlainTextEdit(p.get("address", ""))
        self.address.setPlaceholderText(i18n.t("Plot 12, GIDC Makarpura\nVadodara – 390010"))
        self.address.setFixedHeight(64)
        form.addRow(i18n.t("Address:"), self.address)
        self.gstin = QLineEdit(p.get("gstin", ""))
        self.gstin.setPlaceholderText("24ABCDE1234F1Z5")
        self.gstin.setMaxLength(15)
        self.gstin.textEdited.connect(self._gstin_typed)
        form.addRow(i18n.t("GSTIN:"), self.gstin)
        self.gstin_note = C.label("", role="meta", wrap=True)
        self.gstin_note.hide()
        form.addRow("", self.gstin_note)
        self.state = QComboBox()
        self.state.addItem(i18n.t("Choose your state"), "")
        for code, name in P.STATES:
            self.state.addItem(f"{name} ({code})", name)
        i = self.state.findData(p.get("state", ""))
        self.state.setCurrentIndex(max(i, 0))
        form.addRow(i18n.t("State:"), self.state)
        self.phone = QLineEdit(p.get("phone", ""))
        self.email = QLineEdit(p.get("email", ""))
        self.pan = QLineEdit(p.get("pan", ""))
        self.pan.setMaxLength(10)
        form.addRow(i18n.t("Phone:"), self.phone)
        form.addRow(i18n.t("E-mail:"), self.email)
        form.addRow(i18n.t("PAN:"), self.pan)
        self.logo = QLineEdit(p.get("logo", ""))
        self.logo.setPlaceholderText(i18n.t("optional — a PNG or JPG of your logo"))
        browse = QPushButton(i18n.t("Browse…"))
        browse.clicked.connect(self._pick_logo)
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo, 1)
        logo_row.addWidget(browse)
        form.addRow(i18n.t("Logo:"), logo_row)
        layout.addWidget(company)

        number, form = _group("How the quotation number is printed")
        self.number_format = QLineEdit(p.get("number_format", ""))
        self.number_format.setPlaceholderText("ABC/QTN/{fy}/{n}")
        self.number_format.textChanged.connect(self._preview_number)
        form.addRow(i18n.t("Format:"), self.number_format)
        self.number_preview = C.label("", role="meta", wrap=True)
        form.addRow("", self.number_preview)
        layout.addWidget(number)

        money, form = _group("Bank and payment")
        self.bank_name = QLineEdit(p.get("bank_name", ""))
        self.account_no = QLineEdit(p.get("account_no", ""))
        self.ifsc = QLineEdit(p.get("ifsc", ""))
        self.branch = QLineEdit(p.get("branch", ""))
        self.upi_id = QLineEdit(p.get("upi_id", ""))
        self.upi_id.setPlaceholderText("yourcompany@bank")
        self.advance = QSpinBox()
        self.advance.setRange(0, 100)
        self.advance.setSuffix(" %")
        self.advance.setValue(int(float(p.get("advance_percent") or 0)))
        for label, w in (("Bank name:", self.bank_name), ("Account number:", self.account_no), ("IFSC:", self.ifsc),
                         ("Branch:", self.branch), ("UPI ID:", self.upi_id), ("Advance with the order:", self.advance)):
            form.addRow(i18n.t(label), w)
        layout.addWidget(money)

        defaults, form = _group("On every quotation")
        self.packing = QDoubleSpinBox()
        self.packing.setRange(0, 25)
        self.packing.setDecimals(1)
        self.packing.setSuffix(" %")
        self.packing.setSpecialValueText(i18n.t("none"))
        self.packing.setValue(float(p.get("packing_percent") or 0))
        form.addRow(i18n.t("Packing & forwarding:"), self.packing)
        self.dispatch = QLineEdit(p.get("dispatch", ""))
        self.dispatch.setPlaceholderText(i18n.t("By road, our transporter"))
        form.addRow(i18n.t("Dispatched through:"), self.dispatch)
        self.prepared_by = QLineEdit(p.get("prepared_by", ""))
        self.prepared_by.setPlaceholderText(i18n.t("Name, Sales"))
        self.prepared_phone = QLineEdit(p.get("prepared_phone", ""))
        form.addRow(i18n.t("Prepared by:"), self.prepared_by)
        form.addRow(i18n.t("Their phone:"), self.prepared_phone)
        layout.addWidget(defaults)

        fixed, form = _group("Terms & conditions")
        self.terms_text = QPlainTextEdit(p.get("terms_text", ""))
        self.terms_text.setPlaceholderText(EXAMPLE_TERMS)
        self.terms_text.setFixedHeight(110)
        form.addRow(i18n.t("One per line:"), self.terms_text)
        self.standard_terms_btn = C.button(i18n.t("Add standard terms"), "secondary", small=True, on_click=self._add_standard_terms)
        self.standard_terms_btn.setToolTip(i18n.t("Adds the usual supplier terms you do not have yet. Edit or delete any line: they are a starting point, not legal advice."))
        form.addRow("", self.standard_terms_btn)
        self.jurisdiction = QLineEdit(p.get("jurisdiction", ""))
        self.jurisdiction.setPlaceholderText(i18n.t("Vadodara"))
        form.addRow(i18n.t("Jurisdiction (city):"), self.jurisdiction)
        layout.addWidget(fixed)
        layout.addWidget(self._preview_section())
        layout.addStretch(1)
        self._preview_number()
        # Anything typed redraws the preview, a moment after the typing stops.
        self._redraw = QTimer(self)
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(300)
        self._redraw.timeout.connect(self.refresh_preview)
        for w in self._fields().values():
            for name in ("textChanged", "currentIndexChanged", "valueChanged"):
                signal = getattr(w, name, None)
                if signal is not None:
                    signal.connect(lambda *_a: self._redraw.start())
                    break

    # ── the preview: the quotation as it will look, with what is missing marked ──
    def _fields(self) -> dict:
        return {"address": self.address, "gstin": self.gstin, "state": self.state, "pan": self.pan, "bank_name": self.bank_name,
                "account_no": self.account_no, "ifsc": self.ifsc, "upi_id": self.upi_id, "prepared_by": self.prepared_by,
                "terms_text": self.terms_text, "jurisdiction": self.jurisdiction, "phone": self.phone, "email": self.email,
                "branch": self.branch, "advance": self.advance, "dispatch": self.dispatch, "prepared_phone": self.prepared_phone,
                "number_format": self.number_format, "packing": self.packing, "logo": self.logo}

    def _preview_section(self) -> QWidget:
        card = C.Card()
        col = card.body(margins=(16, 12, 16, 12), spacing=8)
        head = QHBoxLayout()
        self.preview_toggle = QPushButton(i18n.t("Preview of your quotation"))
        self.preview_toggle.setObjectName("linkBtn")
        self.preview_toggle.setCheckable(True)
        self.preview_toggle.toggled.connect(self._show_preview)
        head.addWidget(self.preview_toggle)
        head.addWidget(C.label(i18n.t("sample items, your details · updates as you type"), role="meta"))
        head.addStretch(1)
        self.missing_badge = QLabel("")
        self.missing_badge.setStyleSheet("QLabel{background:#fef3c7; color:#92400e; border-radius:9px; padding:2px 8px;"
                                         "font-weight:600;}")
        head.addWidget(self.missing_badge)
        col.addLayout(head)
        self.preview = QTextBrowser()
        self.preview.setMinimumHeight(560)
        self.preview.setOpenLinks(False)
        self.preview.hide()
        col.addWidget(self.preview)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.preview_pdf = QPushButton(i18n.t("Open as PDF"))
        self.preview_pdf.clicked.connect(self._open_pdf)
        self.fill_missing = QPushButton(i18n.t("Fill the missing details"))
        self.fill_missing.clicked.connect(self.focus_missing)
        buttons.addWidget(self.preview_pdf)
        buttons.addWidget(self.fill_missing)
        self.preview_buttons = QWidget()
        self.preview_buttons.setLayout(buttons)
        self.preview_buttons.hide()
        col.addWidget(self.preview_buttons)
        self._update_badge()
        return card

    def settings(self) -> dict:
        """The quotation settings as they stand on screen: this tab's details and, from the other tabs, the rest."""
        rest = dict(self._context() or {}) if self._context else {}
        return {**rest, "profile": self.value()}

    def _show_preview(self, is_open: bool) -> None:
        self.preview.setVisible(is_open)
        self.preview_buttons.setVisible(is_open)
        if is_open:
            self.refresh_preview()

    def preview_html(self) -> str:
        from addons.inquiry import documents
        settings = self.settings()
        return documents.full_quotation_html(documents.sample_quote(settings), settings, preview=True)

    def refresh_preview(self) -> None:
        self._update_badge()
        if self.preview.isVisible() or self.preview_toggle.isChecked():
            bar = self.preview.verticalScrollBar()
            at = bar.value()
            self.preview.setHtml(self.preview_html())
            bar.setValue(at)

    def missing(self) -> list:
        from addons.inquiry import documents
        return documents.missing(self.settings())

    def _update_badge(self) -> None:
        n = len(self.missing())
        self.missing_badge.setText(i18n.t("{n} details missing").format(n=n) if n > 1 else
                                   i18n.t("1 detail missing") if n == 1 else i18n.t("Everything is filled in"))
        if not n:
            self.missing_badge.setStyleSheet("QLabel{background:#dcfce7; color:#166534; border-radius:9px; padding:2px 8px;"
                                             "font-weight:600;}")
        self.fill_missing.setEnabled(bool(n)) if hasattr(self, "fill_missing") else None

    def focus_missing(self) -> None:
        """The first empty detail this tab asks for, with the cursor in it. The company name lives on "Your terms"."""
        fields = self._fields()
        for key, _label in self.missing():
            w = fields.get(key)
            if w is not None:
                w.setFocus()
                return

    def _open_pdf(self) -> None:
        import os
        import tempfile
        import viewer
        from addons.inquiry import documents
        path = documents.html_pdf(self.preview_html(), i18n.t("Quotation preview"),
                                  os.path.join(tempfile.mkdtemp(prefix="prism-quote-"), "quotation-preview.pdf"))
        if path:
            viewer.open_file(path, self)           # Prism's own viewer, never the OS (test_file_viewer's guard)

    def _gstin_typed(self, text: str) -> None:
        """A GSTIN's first two digits are its state: picked for the owner, and a malformed one is said at once."""
        upper = text.upper()
        if upper != text:
            pos = self.gstin.cursorPosition()
            self.gstin.setText(upper)
            self.gstin.setCursorPosition(pos)
        state = P.state_from_gstin(upper)
        if state and not self.state.currentData():
            self.state.setCurrentIndex(max(self.state.findData(state), 0))
        problem = P.gstin_problem(upper) if len(upper) >= 15 else ""
        self.gstin_note.setText(i18n.t(problem) if problem else "")
        self.gstin_note.setVisible(bool(problem))

    def _preview_number(self, *_a) -> None:
        fmt = self.number_format.text().strip()
        sample = P.printed_number("QTN/26-27/0147", fmt) if fmt else "QTN/26-27/0147"
        self.number_preview.setText(i18n.t("Printed as {number}. Write fy where the financial year goes and n for the running "
                                           "number, each in curly brackets.").replace("{number}", sample))

    def _pick_logo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, i18n.t("Your logo"), "", i18n.t("Pictures (*.png *.jpg *.jpeg)"))
        if path:
            self.logo.setText(path)

    def problem(self) -> str:
        return P.gstin_problem(self.gstin.text())

    def _add_standard_terms(self):
        """Append the usual supplier terms the owner does not have yet (profile.STANDARD_TERMS); nothing they wrote is changed."""
        self.terms_text.setPlainText(P.add_standard_terms(self.terms_text.toPlainText()))

    def value(self) -> dict:
        return {"address": self.address.toPlainText().strip(), "gstin": self.gstin.text().strip().upper(),
                "state": self.state.currentData() or "", "phone": self.phone.text().strip(), "email": self.email.text().strip(),
                "pan": self.pan.text().strip().upper(), "logo": self.logo.text().strip(),
                "number_format": self.number_format.text().strip(), "bank_name": self.bank_name.text().strip(),
                "account_no": self.account_no.text().strip(), "ifsc": self.ifsc.text().strip().upper(),
                "branch": self.branch.text().strip(), "upi_id": self.upi_id.text().strip(),
                "advance_percent": self.advance.value(), "packing_percent": self.packing.value(),
                "dispatch": self.dispatch.text().strip(), "prepared_by": self.prepared_by.text().strip(),
                "prepared_phone": self.prepared_phone.text().strip(), "terms_text": self.terms_text.toPlainText().strip(),
                "jurisdiction": self.jurisdiction.text().strip()}
