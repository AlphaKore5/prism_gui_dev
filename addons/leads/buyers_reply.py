"""
Find buyers — the reply, for the owner to send
──────────────────────────────────────────────
"Write a reply" on a buyer's card ends here: the drafted text, editable, with Copy and Open the post. Prism never
posts or bids for the owner (subreddits ban plain ads; Freelancer.com is answered by a bid from the owner's own
account — docs/BUYER_RADAR_RESEARCH_2.md). The owner reads it, changes what they want, copies it and sends it.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

import i18n
import theme
from dialogs.base import PrismDialog
from prospector import buyers as B
from widgets import controls as C

WHERE = {B.PROJECTS: "Post it as your bid on Freelancer.com, from your own account.",
         B.ASKING: "Post it as a reply in the discussion, from your own account. One reply per post.",
         B.SWITCHERS: "Find the reviewer's business first; send it as a short e-mail or WhatsApp, never as a reply "
                      "under their review."}


class ReplyDialog(PrismDialog):
    openRequested = Signal(str)                  # the post's address

    def __init__(self, hit: B.Hit, text: str, parent=None):
        super().__init__(i18n.t("Your reply"),
                         i18n.t("Edit it, copy it and send it yourself. Prism never posts for you."),
                         icon="pencil", parent=parent)
        self.hit = hit
        self.body.addWidget(C.label(hit.title or hit.who, level="CARD_TITLE", wrap=True))
        self.body.addWidget(C.label(i18n.t(WHERE.get(hit.channel, "Send it as a short e-mail or message.")),
                                    level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True))
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(text)
        self.editor.setMinimumHeight(220)
        self.body.addWidget(self.editor, 1)
        self.note = C.label("", level="SUPPORT", colour=theme.NEUTRAL[600])
        self.body.addWidget(self.note)
        self.copy_btn = self.button(i18n.t("Copy"), "primary", on_click=self.copy)
        self.open_btn = self.button(i18n.t("Open the post"), on_click=lambda: self.openRequested.emit(self.hit.url))
        self.footer.add_secondary(self.button(i18n.t("Close"), on_click=self.reject))
        self.footer.add_secondary(self.open_btn)
        self.footer.set_primary(self.copy_btn)
        self.resize(620, 480)

    def text(self) -> str:
        return self.editor.toPlainText().strip()

    def copy(self) -> None:
        """Put the reply on the clipboard. Tests patch this."""
        QApplication.clipboard().setText(self.text())
        self.note.setText(i18n.t("Copied. Paste it into the post."))


class EmailDialog(PrismDialog):
    """The first e-mail to the organisation behind a card: To (the address its own website publishes, or empty),
    Subject and Body, all editable. Open in my mail hands it to the owner's mail app; Save to People keeps the
    organisation with the address and the draft. Prism never sends it."""
    saveRequested = Signal(object, object)           # the Hit, and {"company", "email", "domain", "subject", "body"}

    def __init__(self, hit: B.Hit, mail: dict, parent=None):
        super().__init__(i18n.t("Your e-mail"), i18n.t("Edit it, then send it from your own mail. Prism never sends it."),
                         icon="mail", parent=parent)
        self.hit, self.mail = hit, dict(mail or {})
        company = self.mail.get("company") or ""
        self.body.addWidget(C.label(company or hit.title, level="CARD_TITLE", wrap=True))
        if self.mail.get("email"):
            where = i18n.t("Address from their website: {u}").format(u=self.mail.get("found_on") or self.mail.get("domain"))
        elif self.mail.get("domain"):
            where = i18n.t("Their website ({d}) publishes no address. Add one, or use its contact form.").format(
                d=self.mail["domain"])
        elif company:
            where = i18n.t("Couldn't find {c}'s website. Add their address yourself.").format(c=company)
        else:
            where = i18n.t("The post doesn't name the company, so there is no address to find. Add one yourself.")
        self.where = C.label(where, level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True)
        self.body.addWidget(self.where)
        numbers = [str(n) for n in (self.mail.get("phones") or [])][:3]
        self.phones = C.label(i18n.t("Phone on their website: {p}").format(p=", ".join(numbers)) if numbers else "",
                              level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True)
        self.phones.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.phones.setVisible(bool(numbers))
        self.body.addWidget(self.phones)
        person = self.mail.get("person") or {}
        who = ", ".join(x for x in (person.get("name"), person.get("title")) if x)
        self.person = C.label(i18n.t("Who to contact: {p}").format(p=who) if who else "", level="SUPPORT",
                              colour=theme.NEUTRAL[700], wrap=True)
        self.person.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.person.setVisible(bool(who))
        self.body.addWidget(self.person)
        checked = person.get("email") or ""
        self.use_person = self.button(i18n.t("Use their address ({e})").format(e=checked), on_click=self.use_theirs)
        self.use_person.setVisible(bool(checked) and checked != self.mail.get("email"))
        self.body.addWidget(self.use_person)
        spent = int(person.get("charged") or 0)
        if checked and spent:
            self.body.addWidget(C.label(i18n.t("Their checked address cost {n} credits.").format(n=spent),
                                        level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
        self.to_edit = QLineEdit(self.mail.get("email") or checked)
        self.to_edit.setPlaceholderText(i18n.t("To"))
        self.body.addWidget(self.to_edit)
        self.subject_edit = QLineEdit(self.mail.get("subject") or "")
        self.subject_edit.setPlaceholderText(i18n.t("Subject"))
        self.body.addWidget(self.subject_edit)
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(self.mail.get("body") or "")
        self.editor.setMinimumHeight(220)
        self.body.addWidget(self.editor, 1)
        self.note = C.label("", level="SUPPORT", colour=theme.NEUTRAL[600])
        self.body.addWidget(self.note)
        self.copy_btn = self.button(i18n.t("Copy"), on_click=self.copy)
        self.mail_btn = self.button(i18n.t("Open in my mail"), on_click=self.open_mail)
        self.save_btn = self.button(i18n.t("Save to People"), "primary", on_click=self.save)
        self.footer.add_secondary(self.button(i18n.t("Close"), on_click=self.reject))
        self.footer.add_secondary(self.copy_btn)
        self.footer.add_secondary(self.mail_btn)
        self.footer.set_primary(self.save_btn)
        self.resize(660, 560)

    def use_theirs(self) -> None:
        self.to_edit.setText((self.mail.get("person") or {}).get("email") or "")

    def current(self) -> dict:
        return {**self.mail, "email": self.to_edit.text().strip(), "subject": self.subject_edit.text().strip(),
                "body": self.editor.toPlainText().strip()}

    def mailto(self) -> str:
        from urllib.parse import quote
        m = self.current()
        return f"mailto:{quote(m['email'])}?subject={quote(m['subject'])}&body={quote(m['body'])}"

    def open_mail(self) -> None:
        """Hand the e-mail to the owner's mail app. Tests patch this."""
        QDesktopServices.openUrl(QUrl(self.mailto()))
        self.note.setText(i18n.t("Opened in your mail app."))

    def copy(self) -> None:
        """Put subject and body on the clipboard. Tests patch this."""
        m = self.current()
        QApplication.clipboard().setText(f"{m['subject']}\n\n{m['body']}")
        self.note.setText(i18n.t("Copied."))

    def save(self) -> None:
        self.saveRequested.emit(self.hit, self.current())
        self.accept()
