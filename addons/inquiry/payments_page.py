"""
Inquiry — the Payments view
───────────────────────────
The fourth view beside Pipeline / Client file / All mail: every unpaid invoice, totals by age, who to phone today, and on one
invoice: Remind now, Record a payment, Promise to pay, Log a call, Pause reminders, Statement of account. The money rules live
in receivables.py; this file only draws them and asks the owner.

`host` is the InquiryDialog: its settings, register folder and rows, table look, and the letter window every mail goes
through (`_letter`) — so a payment reminder is shown, editable, before it goes, exactly like a quotation reminder.

Modal questions go through small `_ask_*` / `_run` methods so tests replace them instead of opening a window.

Phase 2 (payment_server.py): with "Send reminders from Prism's server" on in Reminder settings, every change here (and every time the
view opens) hands the changed ladders to the server and reads back what it sent and any reply, on a PaymentSyncWorker
(`_start_worker` is the seam tests replace).

Phase 3: an invoice also has the customer's WhatsApp number (from the register's Phone, or asked once and remembered) and, once the
server made it, a pay page with the UPI QR -- "Copy pay link" copies it (or, before that, the plain upi:// link).
"""
from __future__ import annotations

import base64
import os
from datetime import date, timedelta

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import core_bridge as CB
import email_config
import i18n
import theme
from addons.inquiry import payment_server as PS
from addons.inquiry import receivables as R
from dialogs.base import PrismDialog
from widgets import controls as C

FILTERS = (("open", "Unpaid"), ("call", "Call today"), ("overdue", "Overdue"), ("paid", "Paid"))
COLUMNS = ["Customer", "Invoice no", "Pending", "Due on", "Status"]


def _qdate(day: date | None) -> QDate:
    day = day or date.today()
    return QDate(day.year, day.month, day.day)


def _pydate(q: QDate) -> date:
    return date(q.year(), q.month(), q.day())


def _whole(amount) -> str:
    """'Rs. 4,44,600' for a tile: whole rupees, and 'Rs.' because some of Prism's fonts draw the rupee sign as a box."""
    return R.rupees(amount).rsplit(".", 1)[0]


def _date_edit(day: date | None) -> QDateEdit:
    box = QDateEdit(_qdate(day))
    box.setCalendarPopup(True)
    box.setDisplayFormat("dd-MM-yyyy")
    box.setMinimumHeight(C.MIN_TARGET)
    return box


class _Form(PrismDialog):
    """A small form with a sentence on top and OK / Cancel."""

    def __init__(self, title: str, note: str, ok_text: str, parent=None):
        super().__init__(title, "", icon="file-text", parent=parent)
        self.setWindowTitle(title)
        if note:
            caption = QLabel(note)
            caption.setWordWrap(True)
            self.body.addWidget(caption)
        self.form = QFormLayout()
        self.body.addLayout(self.form)
        self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.footer.set_primary(self.button(ok_text, "primary", on_click=self.accept))


class InvoiceDialog(_Form):
    """Add an invoice by hand. The due date follows the invoice date and the customer's credit days."""

    def __init__(self, book: R.Book, *, party: str = "", amount: str = "", email: str = "", credit_days: int = R.DEFAULT_CREDIT_DAYS,
                 parent=None):
        super().__init__(i18n.t("Add an invoice"), i18n.t(
            "For a bill that is not in Tally. Prism works out the due date from the credit days and reminds them "
            "from there."), i18n.t("Add the invoice"), parent)
        self.book, self.usual_credit = book, credit_days
        self.party = QComboBox()
        self.party.setEditable(True)
        self.party.addItems(book.parties())
        self.party.setEditText(party)
        self.ref = QLineEdit()
        self.on = _date_edit(date.today())
        self.amount = QLineEdit(amount)
        self.credit = QSpinBox()
        self.credit.setRange(0, 365)
        self.credit.setSuffix(i18n.t(" days"))
        self.due = C.label("", role="meta")
        self.email = QLineEdit(email)
        self.email.setPlaceholderText(i18n.t("Where reminders go"))
        self.form.addRow(i18n.t("Customer:"), self.party)
        self.form.addRow(i18n.t("Invoice no:"), self.ref)
        self.form.addRow(i18n.t("Invoice date:"), self.on)
        self.form.addRow(i18n.t("Amount:"), self.amount)
        self.form.addRow(i18n.t("Credit:"), self.credit)
        self.form.addRow("", self.due)
        self.form.addRow(i18n.t("E-mail:"), self.email)
        self.party.currentTextChanged.connect(self._party_changed)
        self.credit.valueChanged.connect(self._show_due)
        self.on.dateChanged.connect(self._show_due)
        self._party_changed(party)

    def _party_changed(self, name: str):
        self.credit.setValue(R.credit_days_for(self.book, name, self.usual_credit))
        known = self.book.emails.get(R.party_key(name))
        if known and not self.email.text().strip():
            self.email.setText(known)
        self._show_due()

    def _show_due(self, *_a):
        due = _pydate(self.on.date()) + timedelta(days=self.credit.value())
        self.due.setText(i18n.t("Due on {date}").replace("{date}", R.shown_date(due)))

    def values(self) -> dict:
        return {"party": self.party.currentText().strip(), "ref_no": self.ref.text().strip(),
                "amount": self.amount.text(), "on": _pydate(self.on.date()), "credit_days": self.credit.value(),
                "email": self.email.text().strip()}


class PaymentDialog(_Form):
    def __init__(self, inv: R.Invoice, parent=None):
        super().__init__(i18n.t("Record a payment"), i18n.t(
            "{ref}: {pending} pending. Enter what came in — the full amount, or part of it.").replace(
                "{ref}", inv.ref_no).replace("{pending}", R.rupees(inv.pending)), i18n.t("Record it"), parent)
        self.amount = QLineEdit(f"{inv.pending:.2f}")
        self.on = _date_edit(date.today())
        self.note = QLineEdit()
        self.note.setPlaceholderText(i18n.t("Cheque no, UTR, anything you want to remember"))
        self.form.addRow(i18n.t("Amount received:"), self.amount)
        self.form.addRow(i18n.t("Received on:"), self.on)
        self.form.addRow(i18n.t("Note:"), self.note)


class PromiseDialog(_Form):
    def __init__(self, inv: R.Invoice, parent=None):
        super().__init__(i18n.t("Promise to pay"), i18n.t(
            "They said when they will pay. No reminder goes before that date; if it passes unpaid, the invoice goes on "
            "Call today."), i18n.t("Save the promise"), parent)
        self.by = _date_edit(inv.promise or date.today() + timedelta(days=7))
        self.note = QLineEdit()
        self.note.setPlaceholderText(i18n.t("Who said it, and how"))
        self.form.addRow(i18n.t("Pay by:"), self.by)
        self.form.addRow(i18n.t("Note:"), self.note)


class NoteDialog(_Form):
    def __init__(self, title: str, note: str, label: str, value: str = "", ok_text: str = "", parent=None):
        super().__init__(title, note, ok_text or i18n.t("Save"), parent)
        self.value = QLineEdit(value)
        self.form.addRow(label, self.value)


class PaymentsPage(QWidget):
    """The Payments view. `refresh()` re-reads receivables.json from the register folder."""

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.setObjectName("inquiryPayments")
        self.host = host
        self.book = R.Book()
        self.today = date.today()
        self._filter = "open"
        self._shown: list = []
        self._current_id = ""
        self._error = ""

        col = QVBoxLayout(self)
        col.setContentsMargins(0, theme.SPACE_2, 0, 0)
        col.setSpacing(theme.SPACE_3)

        bar = QHBoxLayout()
        bar.setSpacing(theme.SPACE_2)
        self.filter_slot = QHBoxLayout()
        self.filter_slot.setContentsMargins(0, 0, 0, 0)
        bar.addLayout(self.filter_slot)
        self.search = C.SearchField(i18n.t("Search customer or invoice…"))
        self.search.changed.connect(lambda *_: self._fill_table())
        bar.addWidget(self.search, 1)
        self.import_btn = C.button(i18n.t("Import from Tally…"), "secondary", icon_name="upload",
                                   on_click=self.import_tally)
        self.add_btn = C.button(i18n.t("Add an invoice…"), "secondary", icon_name="plus",
                                on_click=lambda: self.add_invoice())
        self.settings_btn = C.button(i18n.t("Reminder settings…"), "secondary", icon_name="bell",
                                     on_click=self.open_settings)
        bar.addWidget(self.import_btn)
        bar.addWidget(self.add_btn)
        bar.addWidget(self.settings_btn)
        self.calls_btn = C.button(i18n.t("Call history"), "secondary", icon_name="phone", on_click=self.call_history)
        col.addLayout(bar)
        self.server_line = C.label("", role="meta", wrap=True)
        under = QHBoxLayout()                            # not in the bar above: at 1366 a sixth button crushes the search box
        under.addWidget(self.server_line, stretch=1)
        under.addWidget(self.calls_btn, 0, Qt.AlignTop)
        col.addLayout(under)
        self.chips = None
        self._worker = None
        self._sync_again = False
        self._sync_error = ""

        self.stack = QStackedWidget()
        col.addWidget(self.stack, 1)
        self._empty_text = i18n.t(
            "Import Tally's Bills Receivable, or add an invoice by hand. Prism then shows who owes what, how late it "
            "is, and who to phone today.")
        self.empty = C.EmptyState("file-text", i18n.t("No invoices yet"), self._empty_text)
        self.stack.addWidget(self.empty)

        full = QWidget()
        full_col = QVBoxLayout(full)
        full_col.setContentsMargins(0, 0, 0, 0)
        full_col.setSpacing(theme.SPACE_3)
        tiles = QHBoxLayout()
        tiles.setSpacing(theme.SPACE_2)
        self.total_tile = C.MetricCard(i18n.t("Owed to you"), "")
        tiles.addWidget(self.total_tile)
        self.tiles = {}
        for key, label in R.BUCKETS:
            tile = C.MetricCard(i18n.t(label), "")
            self.tiles[key] = tile
            tiles.addWidget(tile)
        full_col.addLayout(tiles)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.table = host._make_table(COLUMNS, stretch=0, fit=(1, 2, 3), fixed={4: 170})
        self.table.itemSelectionChanged.connect(self._selection_changed)
        split.addWidget(self.table)
        self.panel = self._build_panel()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(self.panel)
        scroll.setMinimumWidth(320)
        scroll.setMaximumWidth(480)
        split.addWidget(scroll)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        full_col.addWidget(split, 1)
        self.stack.addWidget(full)

    # ── the invoice panel ──
    def _build_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("paymentsPanel")
        col = QVBoxLayout(panel)
        col.setContentsMargins(theme.SPACE_3, 0, 0, 0)
        col.setSpacing(theme.SPACE_2)
        self.p_title = C.heading("", 4)
        self.p_title.setWordWrap(True)
        self.p_meta = C.label("", role="meta", wrap=True)
        self.p_money = C.label("", wrap=True)
        self.p_status = C.label("", role="meta", wrap=True)
        email_row = QHBoxLayout()
        email_row.setSpacing(theme.SPACE_2)
        self.p_email = C.label("", role="meta", wrap=True)
        email_row.addWidget(self.p_email, 1)
        self.p_email_btn = C.button(i18n.t("Change…"), "tertiary", small=True, on_click=self.change_email)
        email_row.addWidget(self.p_email_btn)
        phone_row = QHBoxLayout()
        phone_row.setSpacing(theme.SPACE_2)
        self.p_phone = C.label("", role="meta", wrap=True)
        phone_row.addWidget(self.p_phone, 1)
        self.p_call_btn = C.button(i18n.t("Call"), "secondary", icon_name="phone", small=True, on_click=self.call_customer)
        phone_row.addWidget(self.p_call_btn)
        self.p_phone_btn = C.button(i18n.t("Change…"), "tertiary", small=True, on_click=self.change_phone)
        phone_row.addWidget(self.p_phone_btn)
        for w in (self.p_title, self.p_meta, self.p_money, self.p_status):
            col.addWidget(w)
        col.addLayout(email_row)
        col.addLayout(phone_row)

        grid = QGridLayout()
        grid.setSpacing(theme.SPACE_2)
        self.btn = {
            "remind": C.button(i18n.t("Remind now"), "secondary", icon_name="send", on_click=self.remind_now),
            "pay": C.button(i18n.t("Record a payment"), "secondary", icon_name="check", on_click=self.record_payment),
            "promise": C.button(i18n.t("Promise to pay"), "secondary", icon_name="calendar", on_click=self.promise),
            "call": C.button(i18n.t("Log a call"), "secondary", icon_name="phone", on_click=self.log_call),
            "pause": C.button(i18n.t("Pause reminders"), "secondary", icon_name="bell", on_click=self.toggle_pause),
            "statement": C.button(i18n.t("Statement of account"), "secondary", icon_name="file-text",
                                  on_click=self.save_statement),
            "link": C.button(i18n.t("Copy pay link"), "secondary", icon_name="copy", on_click=self.copy_pay_link),
        }
        for n, key in enumerate(("remind", "pay", "promise", "call", "pause", "statement", "link")):
            grid.addWidget(self.btn[key], n // 2, n % 2)
        col.addLayout(grid)
        self.remove_btn = C.button(i18n.t("Remove this invoice"), "tertiary", small=True, on_click=self.remove)
        col.addWidget(self.remove_btn, 0, Qt.AlignLeft)
        col.addWidget(C.kicker(i18n.t("Timeline")))
        self.timeline = QListWidget()
        self.timeline.setObjectName("paymentsTimeline")
        self.timeline.setWordWrap(True)
        col.addWidget(self.timeline, 1)
        return panel

    # ── data ──
    def _folder(self) -> str:
        return self.host._root()

    def refresh(self) -> None:
        self.today = date.today()
        self._error = ""
        folder = self._folder()
        try:
            self.book = R.load(folder) if folder else R.Book()
        except R.ReadError as e:
            self.book, self._error = R.Book(), str(e)
        self.import_btn.setEnabled(bool(folder) and not self._error)
        self.add_btn.setEnabled(bool(folder) and not self._error)
        self._fill()
        self.sync()

    def _save(self, sync: bool = True) -> bool:
        try:
            R.save(self._folder(), self.book)
        except OSError as e:
            QMessageBox.warning(self, i18n.t("Payments"), i18n.t(
                "Could not save {file}: {why}").replace("{file}", R.FILENAME).replace("{why}", str(e)))
            return False
        if sync:
            self.sync()
        return True

    # ── Prism's server (payment_server.py) ──
    def _ps(self) -> dict:
        return PS.settings_of(self.host._settings())

    def _sender(self, ps: dict) -> dict:
        senders = email_config.active_senders(self.host.cfg)
        return next((a for a in senders if a.get("address") == ps["sender"]), None) or (senders[0] if senders else {})

    def _show_server_line(self) -> None:
        ps = self._ps()
        if not ps["server"]:
            text = i18n.t("Reminders go only when you press Remind now. Turn on sending from Prism's server in Reminder settings "
                          "to send them on their dates, even with Prism closed.")
        elif self._sync_error:
            text = i18n.t("Prism's server: {why}").replace("{why}", i18n.t(self._sync_error))
        elif self._worker is not None:
            text = i18n.t("Updating Prism's server…")
        else:
            text = (i18n.t("Reminders go from Prism's server, from {address}, at about {hour}:00 on their dates — even with Prism "
                           "closed. A reply stops them.")
                    .replace("{address}", self._sender(ps).get("address", "") or "—").replace("{hour}", str(ps["hour"])))
            if PS.upi_on(ps):
                text += " " + i18n.t("The ticked ones go to WhatsApp too, with a UPI QR.")
        self.server_line.setText(text)

    def _start_worker(self, worker) -> None:
        """Tests replace this with `worker.run()`."""
        worker.start()

    def sync(self) -> None:
        """Hand the changed ladders to the server and read back what it did. One at a time; a change made meanwhile syncs after."""
        ps = self._ps()
        if self._error or not self._folder() or (not ps["server"] and not any(i.synced for i in self.book.invoices)
                                                 and not self.book.removed):
            self._show_server_line()
            return
        if self._worker is not None:
            self._sync_again = True
            return
        plan = PS.plan_sync(self.book, self.host._settings(), self.today)
        if not plan.push and not plan.keys:
            self._show_server_line()
            return
        sender = self._sender(ps)
        if any(p.get("active") for p in plan.push) and not sender:
            self._sync_error = "There is no sending account — set one up in Email Outreach."
            self._show_server_line()
            return
        push = []
        for p in plan.push:
            item = dict(p)
            if PS.wants_statement(p, self.today):
                inv = self.book.find(p["key"])
                data = self._statement_bytes(inv.party) if inv else b""
                if data:
                    item["files"] = [{"name": self._statement_name(inv.party), "mime": "application/pdf",
                                      "data": base64.b64encode(data).decode("ascii")}]
            push.append(item)
        from addons.inquiry.workers import PaymentSyncWorker
        worker = PaymentSyncWorker(sender, ps["mailbox_id"], ps["mailbox_for"] != PS.mailbox_tag(sender), push, plan.keys)
        self._worker, self._sync_error = worker, ""
        worker.done.connect(lambda result: self._synced(plan, sender, result))
        worker.failed.connect(self._sync_failed)
        self._show_server_line()
        self._start_worker(worker)

    def _statement_bytes(self, party: str) -> bytes:
        import tempfile
        folder = tempfile.mkdtemp(prefix="prism-statement-")
        path = self.statement_pdf(party, os.path.join(folder, "statement.pdf"))
        try:
            with open(path, "rb") as fh:
                return fh.read() if path else b""
        except OSError:
            return b""
        finally:
            for name in os.listdir(folder):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
            try:
                os.rmdir(folder)
            except OSError:
                pass

    def _synced(self, plan, sender: dict, result: dict) -> None:
        self._worker = None
        settings = self.host._settings()
        ps = PS.settings_of(settings)
        if result.get("mailbox_id") and (result["mailbox_id"] != ps["mailbox_id"] or ps["mailbox_for"] != PS.mailbox_tag(sender)):
            block = dict(settings.get("payments") or {})
            block.update(mailbox_id=result["mailbox_id"], mailbox_for=PS.mailbox_tag(sender))
            settings["payments"] = block
            self.host.cfg["inquiry"] = settings
            CB.config.save(self.host.cfg)
        # An invoice changed while this sync was out is NOT marked as handed over: its new ladder goes on the next sync.
        for key in list(plan.fingerprints):
            inv = self.book.find(key)
            if inv is not None and PS.fingerprint(PS.payload(inv, ps, settings, self.today)) != plan.fingerprints[key]:
                del plan.fingerprints[key]
        notes = PS.apply_results(self.book, plan, result, self.today)
        self._save(sync=False)
        self._fill()
        if notes:
            self.host.status.setText(i18n.t("Prism's server refused some reminders: {list}").replace("{list}", "; ".join(notes[:3])))
        self._show_server_line()
        if self._sync_again:
            self._sync_again = False
            self.sync()

    def _sync_failed(self, message: str, reason: str) -> None:
        self._worker = None
        self._sync_again = False
        if reason == "FEATURE_NOT_LICENSED":
            message = "Your licence does not include Email inquiry automation on Prism's server. Ask Alphakore."
        self._sync_error = message
        self._show_server_line()

    def open_settings(self) -> None:
        from addons.inquiry.payments_settings import PaymentsSettingsDialog
        settings = self.host._settings()
        dialog = PaymentsSettingsDialog(settings, email_config.active_senders(self.host.cfg), self)
        if not self._run(dialog):
            return
        settings["payments"] = dialog.value()
        self.host.cfg["inquiry"] = settings
        CB.config.save(self.host.cfg)
        self._sync_error = ""
        self._fill()
        self.sync()

    def _fill(self) -> None:
        if self._error or not self.book.invoices:
            self.empty.title.setText(i18n.t("Payments could not be read") if self._error else i18n.t("No invoices yet"))
            self.empty.body.setText(i18n.t(self._error) if self._error else self._empty_text)
            self.stack.setCurrentIndex(0)
            self._set_chips(0, 0)
            return
        self.stack.setCurrentIndex(1)
        ageing = R.ageing(self.book, self.today)
        total = sum((v[0] for v in ageing.values()), R.money(0))
        count = sum(v[1] for v in ageing.values())
        self.total_tile.set_value(_whole(total), i18n.t("{n} invoices").replace("{n}", str(count)))
        for key, (amount, n) in ageing.items():
            self.tiles[key].set_value(_whole(amount),
                                      i18n.t("{n} invoices").replace("{n}", str(n)) if n != 1 else i18n.t("1 invoice"))
        self._set_chips(len(R.call_today(self.book, self.today)),
                        sum(1 for i in self.book.open_invoices() if i.days_late(self.today) > 0))
        self._fill_table()

    def _set_chips(self, calls: int, overdue: int) -> None:
        if self.chips is not None:
            # Hidden and unparented now: deleteLater alone leaves the old row
            # painting over the page until the event loop gets round to it.
            old, self.chips = self.chips, None
            self.filter_slot.removeWidget(old)
            old.hide()
            old.setParent(None)
            old.deleteLater()
        counts = {"open": len(self.book.open_invoices()), "call": calls, "overdue": overdue,
                  "paid": sum(1 for i in self.book.invoices if not i.is_open)}
        self.chips = C.FilterChips([(k, i18n.t(label), counts[k]) for k, label in FILTERS], self._filter)
        self.chips.changed.connect(self.set_filter)
        self.filter_slot.addWidget(self.chips)

    def set_filter(self, key: str) -> None:
        if self.chips is not None and self.chips.current() != key:
            self.chips.set_current(key)            # may come back here through `changed`; the guard above stops it
        self._filter = key
        self._fill_table()

    def _rows(self) -> list:
        """(invoice, reason) for the current filter and search, most urgent first."""
        if self._filter == "call":
            rows = R.call_today(self.book, self.today)
        else:
            pick = {"open": lambda i: i.is_open, "overdue": lambda i: i.is_open and i.days_late(self.today) > 0,
                    "paid": lambda i: not i.is_open}[self._filter]
            rows = [(i, "") for i in self.book.invoices if pick(i)]
            if self._filter == "paid":
                rows.sort(key=lambda p: p[0].paid_on or date.min, reverse=True)
            else:
                rows.sort(key=lambda p: (-p[0].days_late(self.today), -p[0].pending))
        text = self.search.text().strip().lower()
        if text:
            rows = [p for p in rows if text in p[0].party.lower() or text in p[0].ref_no.lower()]
        return rows

    def _fill_table(self) -> None:
        rows = self._rows()
        self._shown = [inv for inv, _why in rows]
        table = self.table
        table.blockSignals(True)
        table.setRowCount(len(rows))
        for r, (inv, why) in enumerate(rows):
            cells = [inv.party, inv.ref_no, R.rupees(inv.pending if inv.is_open else inv.amount),
                     R.shown_date(inv.due), why or R.status_text(inv, self.today)]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(i18n.t(text) if c == 4 else text)
                if c == 4:
                    item.setToolTip(item.text())
                if c == 2:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setData(Qt.UserRole, inv.id)
                table.setItem(r, c, item)
        table.blockSignals(False)
        keep = next((n for n, inv in enumerate(self._shown) if inv.id == self._current_id), 0 if rows else -1)
        if keep >= 0:
            table.selectRow(keep)
        self._selection_changed()

    def current(self) -> R.Invoice | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        n = rows[0].row()
        return self._shown[n] if 0 <= n < len(self._shown) else None

    def select(self, invoice_id: str) -> None:
        self._current_id = invoice_id
        n = next((k for k, inv in enumerate(self._shown) if inv.id == invoice_id), -1)
        if n < 0 and self._filter != "open":
            self.set_filter("open")
            n = next((k for k, inv in enumerate(self._shown) if inv.id == invoice_id), -1)
        if n >= 0:
            self.table.selectRow(n)

    def _selection_changed(self) -> None:
        inv = self.current()
        self._current_id = inv.id if inv else self._current_id
        on = inv is not None
        for w in list(self.btn.values()) + [self.remove_btn, self.p_email_btn, self.p_phone_btn]:
            w.setEnabled(on)
        if not on:
            for w in (self.p_title, self.p_meta, self.p_money, self.p_status, self.p_email, self.p_phone):
                w.setText("")
            self.p_title.setText(i18n.t("Pick an invoice"))
            self.timeline.clear()
            return
        self.p_title.setText(inv.party)
        bits = [i18n.t("Invoice {ref}").replace("{ref}", inv.ref_no)]
        if inv.date:
            bits.append(i18n.t("dated {date}").replace("{date}", R.shown_date(inv.date)))
        if inv.due:
            bits.append(i18n.t("due {date}").replace("{date}", R.shown_date(inv.due)))
        bits.append(i18n.t("from Tally") if inv.source == "tally" else i18n.t("added by hand"))
        if inv.inquiry_no:
            bits.append(inv.inquiry_no)
        self.p_meta.setText(" · ".join(bits))
        self.p_money.setText(i18n.t("Billed {billed} · received {got} · pending {left}")
                             .replace("{billed}", R.rupees(inv.amount))
                             .replace("{got}", R.rupees(inv.amount - inv.pending))
                             .replace("{left}", R.rupees(inv.pending)))
        status = i18n.t(R.status_text(inv, self.today))
        if inv.reminders:
            status += " · " + (i18n.t("1 reminder sent") if inv.reminders == 1 else
                               i18n.t("{n} reminders sent").replace("{n}", str(inv.reminders)))
        why = R.call_reason(inv, self.today)
        if why:
            status += " · " + i18n.t("call them today")
        nxt = PS.next_reminder_text(inv) if inv.is_open and self._ps()["server"] else ""
        if nxt:
            status += "\n" + i18n.t("Next reminder from Prism's server: {when}").replace("{when}", nxt)
        if inv.replied:
            status += "\n" + i18n.t("They replied: {text}").replace("{text}", inv.replied[:200])
        if inv.server_note:
            status += "\n" + i18n.t(inv.server_note)
        ps = self._ps()
        if inv.wa_note and inv.is_open and PS.upi_on(ps):
            status += "\n" + i18n.t("WhatsApp: {why}").replace("{why}", i18n.t(inv.wa_note))
        self.p_status.setText(status)
        address = inv.email or R.email_for(self.book, inv.party, self._register_rows())
        self.p_email.setText(i18n.t("E-mail: {address}").replace("{address}", address) if address
                             else i18n.t("No e-mail yet — Prism asks when you remind them."))
        number = inv.phone or R.phone_for(self.book, inv.party, self._register_rows())
        self.p_phone.setText(i18n.t("WhatsApp: {number}").replace("{number}", R.shown_phone(number)) if number
                             else i18n.t("No WhatsApp number yet."))
        self.p_call_btn.setVisible(bool(number))
        self.btn["link"].setEnabled(inv.is_open and bool(inv.pay_url or PS.upi_ok(ps["upi_vpa"])))
        self.btn["link"].setToolTip(i18n.t("Copies the invoice's pay page (the UPI QR) to paste in a chat or a mail.")
                                    if inv.pay_url else i18n.t("Copies a UPI link for the amount pending."))
        blocked = R.can_remind(inv, self.today)
        self.btn["remind"].setEnabled(not blocked)
        self.btn["remind"].setToolTip(i18n.t(blocked) if blocked else "")
        for key in ("pay", "promise", "pause"):
            self.btn[key].setEnabled(inv.is_open)
        self.btn["pause"].setText(i18n.t("Restart reminders") if inv.replied else
                                  i18n.t("Resume reminders") if inv.paused else i18n.t("Pause reminders"))
        self.remove_btn.setVisible(inv.source == "hand")
        self.timeline.clear()
        for entry in reversed(inv.history):
            what = entry.get("what", "")
            line = f"{R.shown_date(R.parse_date(entry.get('on')))} · {i18n.t(what)}"
            if entry.get("detail"):
                line += f" — {entry['detail']}"
            self.timeline.addItem(line)
        if not inv.history:
            self.timeline.addItem(i18n.t("Nothing recorded yet."))

    def _register_rows(self) -> list:
        return list(getattr(self.host, "_register_rows", []) or [])

    # ── seams the tests replace ──
    def _run(self, dialog: QDialog) -> bool:
        return dialog.exec() == QDialog.Accepted

    def _ask_open_path(self) -> str:
        path, _ = QFileDialog.getOpenFileName(self, i18n.t("Tally's Bills Receivable export"), self._folder(),
                                              i18n.t("Excel or CSV (*.xlsx *.xlsm *.csv *.xls)"))
        return path

    def _ask_save_path(self, suggested: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, i18n.t("Save the statement"), suggested, i18n.t("PDF (*.pdf)"))
        return path

    def _ask_import(self, summary: str, gone: int) -> str:
        """"paid" (mark the gone bills paid), "keep" (leave them), or "" (cancel)."""
        box = QMessageBox(QMessageBox.Question, i18n.t("Import from Tally"), summary, parent=self)
        if gone:
            paid = box.addButton(i18n.t("Import and mark them paid"), QMessageBox.AcceptRole)
            keep = box.addButton(i18n.t("Import, leave them unpaid"), QMessageBox.ActionRole)
        else:
            paid = box.addButton(i18n.t("Import"), QMessageBox.AcceptRole)
            keep = None
        box.addButton(i18n.t("Cancel"), QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        return "paid" if clicked is paid else "keep" if keep is not None and clicked is keep else ""

    def _tell(self, text: str) -> None:
        QMessageBox.information(self, i18n.t("Payments"), text)

    def _confirm(self, text: str) -> bool:
        return QMessageBox.question(self, i18n.t("Payments"), text) == QMessageBox.Yes

    # ── actions ──
    def import_tally(self) -> None:
        path = self._ask_open_path()
        if not path:
            return
        try:
            bills, notes = R.read_tally(path)
        except R.ReadError as e:
            self._tell(i18n.t(str(e)))
            return
        plan = R.plan_tally(self.book, bills)
        lines = [i18n.t("{n} bills read from Tally.").replace("{n}", str(len(bills)))]
        if plan.new:
            lines.append(i18n.t("{n} new invoices.").replace("{n}", str(len(plan.new))))
        if plan.part_paid:
            lines.append(i18n.t("{n} with less pending than before — recorded as payments.").replace(
                "{n}", str(len(plan.part_paid))))
        if plan.changed:
            lines.append(i18n.t("{n} updated to Tally's figures.").replace("{n}", str(len(plan.changed))))
        lines += [i18n.t(n) for n in notes]
        if plan.gone:
            lines.append("")
            lines.append(i18n.t(
                "{n} invoices from earlier imports are no longer in Tally's list ({total}). That usually means they "
                "were paid — unless this export is only part of your customers.").replace(
                    "{n}", str(len(plan.gone))).replace("{total}", R.rupees(sum((i.pending for i in plan.gone),
                                                                              R.money(0)))))
        choice = self._ask_import("\n".join(lines), len(plan.gone))
        if not choice:
            return
        R.apply_tally(self.book, plan, mark_gone_paid=choice == "paid", register_rows=self._register_rows(),
                      today=self.today)
        if self._save():
            no_mail = len({R.party_key(i.party) for i in self.book.open_invoices() if not i.email})
            self.host.status.setText(i18n.t("Imported from Tally.") + (" " + i18n.t(
                "{n} customers have no e-mail yet — Prism asks when you remind them.").replace("{n}", str(no_mail))
                if no_mail else ""))
        self._fill()

    def add_invoice(self, *, party: str = "", amount: str = "", email: str = "", inquiry_no: str = "") -> R.Invoice | None:
        dialog = InvoiceDialog(self.book, party=party, amount=amount, email=email,
                               credit_days=PS.settings_of(self.host._settings())["credit_days"], parent=self)
        while self._run(dialog):
            v = dialog.values()
            try:
                inv = R.add_invoice(self.book, inquiry_no=inquiry_no, today=self.today, **v)
            except ValueError as e:
                self._tell(i18n.t(str(e)))
                continue
            if not inv.phone:
                inv.phone = R.phone_for(self.book, inv.party, self._register_rows())
            if self._save():
                self._fill()
                self.select(inv.id)
                return inv
            return None
        return None

    def _with_current(self, action) -> None:
        inv = self.current()
        if inv is None:
            return
        action(inv)
        if self._save():
            self._fill()
            self.select(inv.id)

    def record_payment(self) -> None:
        inv = self.current()
        if inv is None:
            return
        dialog = PaymentDialog(inv, self)
        if not self._run(dialog):
            return
        try:
            R.record_payment(inv, dialog.amount.text(), _pydate(dialog.on.date()), dialog.note.text().strip())
        except ValueError as e:
            self._tell(i18n.t(str(e)))
            return
        if self._save():
            self._fill()
            self.select(inv.id)

    def promise(self) -> None:
        inv = self.current()
        if inv is None:
            return
        dialog = PromiseDialog(inv, self)
        if self._run(dialog):
            self._with_current(lambda i: R.promise_to_pay(i, _pydate(dialog.by.date()), dialog.note.text().strip(),
                                                          self.today))

    def log_call(self) -> None:
        inv = self.current()
        if inv is None:
            return
        dialog = NoteDialog(i18n.t("Log a call"), i18n.t(
            "What did they say? The invoice leaves Call today for a week. If they gave a date, use Promise to pay."),
            i18n.t("Note:"), ok_text=i18n.t("Log it"), parent=self)
        if self._run(dialog):
            self._with_current(lambda i: R.log_call(i, dialog.value.text().strip(), self.today))

    # ── calling (call_log.py; the windows are dialogs/call_dialog.py) ──
    def call_customer(self) -> None:
        from dialogs.call_dialog import start_call
        inv = self.current()
        if inv is None:
            return
        number = inv.phone or R.phone_for(self.book, inv.party, self._register_rows())
        start_call(self, number=R.shown_phone(number), name=inv.party, source="inquiry", ref=inv.id,
                   on_saved=lambda entry: self._call_noted(inv.id, entry))

    def _call_noted(self, invoice_id: str, entry: dict) -> None:
        """The call goes in the invoice's history too. Only reaching them takes it off Call today, as Log a call does."""
        from dialogs.call_dialog import summary
        inv = next((i for i in self.book.invoices if i.id == invoice_id), None)
        if inv is None:
            return
        if entry.get("outcome") == "spoke":
            R.log_call(inv, summary(entry), self.today)
        else:
            inv.log("Tried to call", summary(entry), self.today)
        if self._save():
            self._fill()
            self.select(inv.id)

    def call_history(self) -> None:
        from dialogs.call_dialog import CallHistoryDialog
        CallHistoryDialog(self, on_saved=self._call_again_noted).exec()

    def _call_again_noted(self, entry: dict) -> None:
        """A call placed from the history window: put it on the invoice it was about, when it was about one."""
        if entry.get("source") == "inquiry" and entry.get("ref"):
            self._call_noted(entry["ref"], entry)

    def toggle_pause(self) -> None:
        """Pause / resume; after a reply, restart (the server carries on with the ladder only when told to)."""
        self._with_current(lambda i: R.restart_after_reply(i, self.today) if i.replied
                           else R.set_paused(i, not i.paused, self.today))

    def remove(self) -> None:
        inv = self.current()
        if inv is None or inv.source != "hand":
            return
        if not self._confirm(i18n.t("Remove invoice {ref} for {party}? Its timeline goes with it.").replace(
                "{ref}", inv.ref_no).replace("{party}", inv.party)):
            return
        R.remove_invoice(self.book, inv)
        self._current_id = ""
        if self._save():
            self._fill()

    def change_email(self) -> None:
        inv = self.current()
        if inv is None:
            return
        address = self._ask_email(inv.party, inv.email or R.email_for(self.book, inv.party, self._register_rows()))
        if address:
            self._with_current(lambda i: R.remember_email(self.book, i.party, address))

    def change_phone(self) -> None:
        inv = self.current()
        if inv is None:
            return
        current = inv.phone or R.phone_for(self.book, inv.party, self._register_rows())
        dialog = NoteDialog(i18n.t("WhatsApp for {party}").replace("{party}", inv.party), i18n.t(
            "The number payment reminders go to on WhatsApp, with the country code for a number outside India. Prism remembers it "
            "for all their invoices."), i18n.t("WhatsApp:"), R.shown_phone(current), i18n.t("Save"), self)
        if not self._run(dialog):
            return
        number = R.clean_phone(dialog.value.text())
        if not number:
            self._tell(i18n.t("That does not look like a WhatsApp number."))
            return
        self._with_current(lambda i: R.remember_phone(self.book, i.party, number))

    def copy_pay_link(self) -> None:
        inv = self.current()
        if inv is None:
            return
        ps = self._ps()
        link = inv.pay_url or (R.upi_link(ps["upi_vpa"], ps["upi_name"], inv.pending, inv.ref_no) if PS.upi_ok(ps["upi_vpa"]) else "")
        if not link:
            self._tell(i18n.t("Add your UPI ID in Reminder settings first."))
            return
        self._copy(link)
        self.host.status.setText(i18n.t("Pay link copied: {link}").replace("{link}", link))

    def _copy(self, text: str) -> None:
        """Tests replace this."""
        QGuiApplication.clipboard().setText(text)

    def _ask_email(self, party: str, current: str = "") -> str:
        dialog = NoteDialog(i18n.t("E-mail for {party}").replace("{party}", party), i18n.t(
            "Where payment reminders for this customer go. Prism remembers it for all their invoices."),
            i18n.t("E-mail:"), current, i18n.t("Save"), self)
        if not self._run(dialog):
            return ""
        address = dialog.value.text().strip()
        if "@" not in address:
            self._tell(i18n.t("That does not look like an e-mail address."))
            return ""
        return address

    def statement_pdf(self, party: str, path: str) -> str:
        from addons.inquiry import documents
        html = R.statement_html(self.book, party, self.today, self.host._settings())
        return documents.html_pdf(html, i18n.t("Statement of account") + f" — {party}", path)

    def _statement_name(self, party: str) -> str:
        safe = "".join(ch for ch in party if ch.isalnum() or ch in " -_").strip() or "customer"
        return f"Statement - {safe} - {self.today.strftime('%d-%m-%Y')}.pdf"

    def save_statement(self) -> None:
        inv = self.current()
        if inv is None:
            return
        path = self._ask_save_path(os.path.join(self._folder(), self._statement_name(inv.party)))
        if not path:
            return
        if self.statement_pdf(inv.party, path):
            self.host.status.setText(i18n.t("Statement saved: {path}").replace("{path}", path))
        else:
            self._tell(i18n.t("The statement could not be written — is a PDF of the same name open?"))

    def remind_now(self) -> None:
        """The reminder that fits today's lateness, shown in the letter window before it goes. From 15 days late the
        statement of account goes with it."""
        inv = self.current()
        if inv is None:
            return
        blocked = R.can_remind(inv, self.today)
        if blocked:
            self._tell(i18n.t(blocked))
            return
        address = inv.email or R.email_for(self.book, inv.party, self._register_rows())
        if not address:
            address = self._ask_email(inv.party)
            if not address:
                return
        if address != inv.email:
            R.remember_email(self.book, inv.party, address)
            self._save()
        subject, opener = R.reminder(inv, self.today, self.host._settings())
        files = []
        if inv.days_late(self.today) >= 15:
            pdf = self.statement_pdf(inv.party, os.path.join(self._folder(), "payments",
                                                             self._statement_name(inv.party)))
            if pdf:
                files.append(pdf)
        linked = self._linked_row(inv)
        row = {"Email": address, "Contact person": (linked or {}).get("Contact person", ""),
               "Customer": inv.party, "Inquiry no": inv.inquiry_no,
               "Folder": (linked or {}).get("Folder") or os.path.join(self._folder(), "payments")}
        invoice_id = inv.id

        def sent(_row):
            try:
                self.book = R.load(self._folder())
            except R.ReadError:
                return
            again = self.book.find(invoice_id)
            if again is not None:
                R.note_reminded(again, subject, self.today)
                self._save()
            self._fill()
            self.select(invoice_id)

        self.host._letter(row, subject, opener, title=i18n.t("Payment reminder"), kind="payment",
                          on_sent=sent, files=files,
                          note=i18n.t("The statement of account is attached.") if files else "")

    def _linked_row(self, inv: R.Invoice) -> dict | None:
        if not inv.inquiry_no:
            return None
        wanted = inv.inquiry_no.strip().upper()
        return next((r for r in self._register_rows() if (r.get("Inquiry no") or "").strip().upper() == wanted), None)
