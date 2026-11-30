"""
Inquiry setup — step 5, "Quotation details"
───────────────────────────────────────────
What a professional Indian quotation carries besides the items (profile.py, docs/INQUIRY_SPEC_PACKS.md part 1), asked once:
your company (address, GSTIN, state, contact, PAN, logo), how the number is printed, bank and UPI with the advance asked, packing &
forwarding and the other defaults, the terms & conditions and the jurisdiction. All optional: left empty, the quotation keeps its plain
layout. A plain widget; setup.py saves `value()` to cfg["inquiry"]["profile"].
"""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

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
    def __init__(self, saved: dict | None = None, parent=None):
        super().__init__(parent)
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
        self.jurisdiction = QLineEdit(p.get("jurisdiction", ""))
        self.jurisdiction.setPlaceholderText(i18n.t("Vadodara"))
        form.addRow(i18n.t("Jurisdiction (city):"), self.jurisdiction)
        layout.addWidget(fixed)
        layout.addStretch(1)
        self._preview_number()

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
