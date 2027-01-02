"""The screen an intern sees first: their clients, and a way to add one. A click opens Prism as that client."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout

import client_profiles
import i18n
import licensing
import theme
from dialogs.base import PrismDialog
from dialogs.license_dialog import format_key
from widgets import controls as C
from widgets import icons
from workers import _Worker


class _Call(_Worker):
    """One slow client_profiles call off the UI thread. Every failure comes back as words."""

    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self._fn, self._args = fn, args

    def run(self):
        try:
            self.ok.emit(self._fn(*self._args))
        except licensing.ServerError as e:
            self.failed.emit(e.message)
        except licensing.Unreachable:
            self.failed.emit(i18n.t("Could not reach Prism's server. Check the internet and try again."))
        except OSError:
            self.failed.emit(i18n.t("Some of this client's files are still in use. Close Prism's browser windows and try again."))
        except Exception as e:                          # noqa: BLE001
            self.failed.emit(i18n.t("That did not work: {error}").format(error=e))


def _picture(name: str, place: int) -> QLabel:
    """Two initials on a colour. Neighbours never share one, so a client is recognised before the name is read."""
    hues = [back for back, _ink in theme.REGISTER_TONES["dark"].values()]
    avatar = C.Avatar(name, 84, hue=hues[place % len(hues)])
    avatar.setText("".join(word[0] for word in name.split()[:2]).upper() or "?")
    return avatar


class _Tile(QPushButton):
    def __init__(self, name: str, picture: QLabel, on_click):
        super().__init__()
        self.setObjectName("clientTile")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(168)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setStyleSheet(
            f"#clientTile {{ background: transparent; border: 2px solid transparent; border-radius: {theme.R_CONTROL}px; }}"
            f"#clientTile:hover, #clientTile:focus {{ background: {theme.NEUTRAL[100]}; border-color: {theme.INK}; }}")
        col = QVBoxLayout(self)
        col.setContentsMargins(theme.SPACE_2, theme.SPACE_3, theme.SPACE_2, theme.SPACE_2)
        col.setSpacing(theme.SPACE_2)
        col.addWidget(picture, 0, Qt.AlignHCenter)
        label = QLabel(name)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        label.setStyleSheet(theme.type_css("BODY") + " background: transparent;")
        col.addWidget(label, 1)
        for child in (picture, label):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.clicked.connect(on_click)


class AddClientDialog(PrismDialog):
    def __init__(self, parent=None):
        super().__init__(i18n.t("Add a client"), i18n.t("Type the client's Prism licence key. It does not use up one of their computers."),
                         icon="key", parent=parent, body_spacing=theme.SPACE_2)
        self.setMinimumWidth(520)
        self._worker = None
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("PRSM-XXXXX-XXXXX-XXXXX-XXXXX")
        self.key_edit.setAccessibleName(i18n.t("Licence key"))
        self.key_edit.textEdited.connect(self._typed)
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(60)
        self.name_edit.setPlaceholderText(i18n.t("Leave empty to use the name on the licence"))
        self.name_edit.setAccessibleName(i18n.t("Name to show"))
        for text, box in ((i18n.t("Licence key"), self.key_edit), (i18n.t("Name to show"), self.name_edit)):
            self.body.addWidget(C.meta(text))
            self.body.addWidget(box)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setStyleSheet(f"color: {theme.ERR_INK};")
        self.message.hide()
        self.body.addWidget(self.message)
        self.cancel = self.footer.add_secondary(self.button(i18n.t("Cancel"), on_click=self.reject))
        self.go = self.footer.set_primary(self.button(i18n.t("Add client"), "primary", on_click=self._add))
        self.go.setEnabled(False)

    def _typed(self, text: str):
        at_end = self.key_edit.cursorPosition() == len(text)
        if at_end and not text.endswith("-"):
            self.key_edit.setText(format_key(text))
        self.go.setEnabled(licensing.keyformat.is_well_formed(self.key_edit.text()))

    def _busy(self, on: bool):
        for w in (self.key_edit, self.name_edit, self.go, self.cancel):
            w.setEnabled(not on)
        self.go.setText(i18n.t("Adding…") if on else i18n.t("Add client"))

    def _add(self):
        self._busy(True)
        self.message.hide()
        self._worker = _Call(client_profiles.add, self.key_edit.text(), self.name_edit.text(), parent=self)
        self._worker.ok.connect(lambda _client: (self._busy(False), self.accept()))
        self._worker.failed.connect(self._failed)
        self._worker.start()

    def _failed(self, text: str):
        self._busy(False)
        self.message.setText(text)
        self.message.show()

    def reject(self):
        if self._worker is None or not self._worker.isRunning():    # never leave a half-added client behind
            super().reject()

    def done(self, result: int):
        if self._worker is not None:
            self._worker.wait()
        super().done(result)


class ClientPicker(PrismDialog):
    def __init__(self, parent=None, check: bool = True):
        name = client_profiles.intern_name()
        super().__init__(i18n.t("Who are you working for?"),
                         i18n.t("Signed in as {name}. Every client is kept apart: settings, mail, contacts and history.").format(name=name),
                         icon="users", parent=parent, scrollable=True)
        self.resize(820, 560)
        self._managing = False
        self._blocked = ""
        self._worker = None
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet(f"color: {theme.ERR_INK}; background: {theme.ERR_BG}; border: 1px solid {theme.ERR_LINE};"
                                  f" border-radius: {theme.R_CONTROL}px; padding: {theme.SPACE_2}px {theme.SPACE_3}px;")
        self.notice.hide()
        self.body.addWidget(self.notice)
        self.grid = C.CardGrid(min_col_width=150, max_columns=5)
        self.body.addWidget(self.grid)
        self.body.addStretch(1)
        self.out = self.footer.add_utility(self.button(i18n.t("Sign out"), on_click=self._sign_out))
        self.manage = self.footer.add_secondary(self.button(i18n.t("Remove a client"), on_click=self._toggle_manage))
        self.footer.add_secondary(self.button(i18n.t("Quit"), on_click=self.reject))
        self._fill()
        if check:
            self._worker = _Call(client_profiles.still_allowed, parent=self)
            self._worker.ok.connect(self._checked)
            self._worker.start()

    def _fill(self):
        self.grid.clear()
        listed = client_profiles.clients()
        for place, c in enumerate(listed):
            tile = _Tile(c["name"], _picture(c["name"], place), lambda _=False, c=c: self._chosen(c))
            tile.setEnabled(self._managing or not self._blocked)
            self.grid.add(tile).show()
        if not self._managing:
            plus = QLabel()
            plus.setPixmap(icons.pixmap("plus", 40, theme.INK))
            plus.setFixedSize(84, 84)
            plus.setAlignment(Qt.AlignCenter)
            self.add_tile = self.grid.add(_Tile(i18n.t("Add client"), plus, self._add))
            self.add_tile.setEnabled(not self._blocked)
            self.add_tile.show()
        self.manage.setVisible(bool(listed))
        self.manage.setText(i18n.t("Done") if self._managing else i18n.t("Remove a client"))
        self.out.setEnabled(not listed)
        self.out.setToolTip(i18n.t("Remove the clients first") if listed else "")

    def _say(self, text: str):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def _checked(self, reason: str):
        self._blocked = reason
        self._say(reason)
        self._fill()

    def _toggle_manage(self):
        self._managing = not self._managing
        self._say(i18n.t("Click the client you want to remove.") if self._managing else self._blocked)
        self._fill()

    def _add(self):
        if AddClientDialog(self).exec():
            self._fill()

    def _chosen(self, client: dict):
        if self._managing:
            self._remove(client)
            return
        self.setEnabled(False)
        client_profiles.relaunch(client["id"])
        self.accept()

    def _remove(self, client: dict):
        box = QMessageBox(self)
        box.setWindowTitle(i18n.t("Remove a client"))
        box.setTextFormat(Qt.PlainText)
        box.setText(i18n.t("Remove {name} from this computer?").format(name=client["name"]))
        box.setInformativeText(i18n.t("Their settings, contacts, sign-ins and history here are deleted and cannot be brought back. "
                                      "Finished files in the Prism Clients folder stay."))
        yes = box.addButton(i18n.t("Remove"), QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        if box.clickedButton() is not yes:
            return
        self.setEnabled(False)
        self._worker = _Call(client_profiles.remove, client["id"], parent=self)
        self._worker.ok.connect(lambda _none: self._removed(""))
        self._worker.failed.connect(self._removed)
        self._worker.start()

    def _removed(self, problem: str):
        self.setEnabled(True)
        self._managing = bool(client_profiles.clients()) and self._managing
        self._fill()
        self._say(problem or self._blocked)

    def _sign_out(self):
        client_profiles.sign_out()
        client_profiles.relaunch()
        self.accept()

    def done(self, result: int):
        self.hide()
        if self._worker is not None:
            self._worker.wait()         # a thread still running when Prism exits is a crash report
        super().done(result)
