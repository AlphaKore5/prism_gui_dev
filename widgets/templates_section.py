"""Settings → Templates: the customer's own PowerPoint and Word templates.

Add once, and every deck or document Prism makes is built on it
(prism_terminal/core/templates.py). Nothing here sends anything anywhere: the
file is read and stored on this computer.
"""
from __future__ import annotations

from PySide6.QtWidgets import QFileDialog, QMessageBox

import core_bridge as CB
import i18n
import paths
from widgets import controls as C

PATTERN = "*.pptx *.potx *.docx *.dotx *.pdf"


def _what(entry: dict) -> str:
    if entry.get("mode") == "reference":
        return i18n.t("Style example (best effort): Prism copies its fonts and colours. "
                      "Name it in your request to use it.")
    if entry.get("kind") == "pptx":
        return i18n.t("PowerPoint template. Layouts: {names}").format(
            names=", ".join(entry.get("layouts", [])[:8]) or "—")
    return i18n.t("Word template: its header, footer, styles and page setup are kept.")


def build(panel, col) -> None:
    """Fill the Settings column. `panel` is the SettingsPanel (for toasts and refresh)."""
    add = C.button(i18n.t("Add a template…"), "primary", on_click=lambda: pick(panel))
    add.setObjectName("addTemplate")
    col.addWidget(panel._note(i18n.t(
        "Add your company's PowerPoint or Word file once. Prism builds new decks and "
        "documents on it. The AI is told only its layout names, colours, fonts and "
        "header or footer text; the file itself and the text inside it stay on this "
        "computer. Say “without template” in a request to skip it.")))
    col.addWidget(panel._buttons([add]))
    rows = CB.templates.list_templates()
    if not rows:
        col.addWidget(C.label(i18n.t("No templates yet."), level="META"))
        return
    for e in rows:
        card = C.Card()
        body = card.body()
        title = e["name"] + (" · " + i18n.t("default") if e.get("default") else "")
        head = C.label(title, wrap=True)
        head.setObjectName("templateName")
        body.addWidget(head)
        body.addWidget(C.label(_what(e), level="META", wrap=True))
        buttons = []
        if not e.get("default") and e.get("mode") == "template":
            b = C.button(i18n.t("Use by default"), "secondary", small=True,
                         on_click=lambda _=False, i=e["id"]: make_default(panel, i))
            b.setObjectName("defaultTemplate")
            buttons.append(b)
        r = C.button(i18n.t("Remove"), "secondary", small=True,
                     on_click=lambda _=False, i=e["id"], n=e["name"]: remove(panel, i, n))
        r.setObjectName("removeTemplate")
        buttons.append(r)
        body.addWidget(panel._buttons(buttons))
        col.addWidget(card)


def pick(panel) -> None:
    path, _ = QFileDialog.getOpenFileName(
        panel, i18n.t("Choose a template"), paths.picker_start_dir(),
        i18n.t("Templates") + f" ({PATTERN})")
    if path:
        add_path(panel, path)


def add_path(panel, path: str) -> None:
    try:
        entry = CB.templates.register(path)
    except (CB.TemplateError, OSError) as error:
        QMessageBox.warning(panel, i18n.t("Could not add the template"), str(error))
        return
    panel.refresh()
    panel.show_toast(i18n.t("{name} added.").format(name=entry["name"]))


def make_default(panel, key: str) -> None:
    CB.templates.set_default(key)
    panel.refresh()


def remove(panel, key: str, name: str) -> None:
    if QMessageBox.question(
            panel, i18n.t("Remove template"),
            i18n.t("Remove “{name}” from Prism? Your original file is not touched.").format(name=name),
            QMessageBox.Yes | QMessageBox.Cancel) != QMessageBox.Yes:
        return
    CB.templates.remove(key)
    panel.refresh()
