"""Drawing a section: the headline figures, the chart, the tables and the notes. Everything here only draws what it is handed."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

import i18n
import theme
from addons.analytics import words
from addons.analytics.charts import BarChart
from widgets import controls as C

MAX_COLUMNS = 3


def columns_for(n: int) -> int:
    """Figures per row: three across, except that four sit in one row rather than leaving a lone card on the second."""
    return 4 if n == 4 else max(1, min(MAX_COLUMNS, n))


def discard(widget) -> None:
    if widget is not None:
        widget.hide()                                    # a queued show of a detached widget would open it as a window of its own
        widget.setParent(None)
        widget.deleteLater()


def clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            discard(item.widget())
        elif item.layout() is not None:
            clear(item.layout())


def tone_colour(tone: str) -> str:
    return {"good": theme.OK_INK, "bad": theme.ERR_INK}.get(tone, theme.NEUTRAL[600])


def card(title: str = "", sub: str = "") -> tuple:
    c = C.Card()
    col = c.body((theme.SPACE_5,) * 4, theme.SPACE_3)
    if title:
        col.addWidget(C.label(title, level="CARD_TITLE"))
    if sub:
        col.addWidget(C.label(sub, level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True))
    return c, col


def message_card(text: str, tone: str = "") -> QWidget:
    c, col = card()
    col.addWidget(C.label(text, level="SUPPORT", colour=tone_colour(tone) if tone else theme.NEUTRAL[700], wrap=True))
    return c


class Table(QWidget):
    """A small read-only table: a header line, then a row per line."""

    def __init__(self, headers: list, rows: list, empty: str = "", parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(theme.SPACE_4)
        grid.setVerticalSpacing(0)
        aligns = [Qt.AlignLeft] + [Qt.AlignRight] * (len(headers) - 1)
        for c, h in enumerate(headers):
            lab = C.label(h.upper(), level="LABEL", colour=theme.NEUTRAL[500])
            lab.setAlignment(aligns[c] | Qt.AlignVCenter)
            grid.addWidget(lab, 0, c)
        for r, row in enumerate(rows, start=1):
            for c, v in enumerate(row):
                lab = C.label(str(v), level="SUPPORT", weight=700 if c == 0 else 400, colour=theme.TEXT if c == 0 else theme.NEUTRAL[700])
                lab.setAlignment(aligns[c] | Qt.AlignVCenter)
                lab.setMinimumHeight(30)
                grid.addWidget(lab, r, c)
        if not rows and empty:
            grid.addWidget(C.label(empty, level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True), 1, 0, 1, max(1, len(headers)))
        grid.setColumnStretch(0, 1)


def figure_card(k: dict, days: int) -> C.MetricCard:
    text, tone = words.delta_words(k, days)
    detail = " · ".join(x for x in (text, k.get("detail", "")) if x)
    m = C.MetricCard(k["label"], k["value"], detail, icon=k.get("icon") or "")
    m.detail.setWordWrap(True)
    m.detail.setStyleSheet("color: %s;" % tone_colour(tone))
    return m


def figures(kpis: list, days: int) -> QWidget:
    host = QWidget()
    grid = QGridLayout(host)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(theme.SPACE_3)
    cols = columns_for(len(kpis))
    for i, k in enumerate(kpis):
        grid.addWidget(figure_card(k, days), i // cols, i % cols)
    for c in range(cols):
        grid.setColumnStretch(c, 1)
    return host


def notes_card(notes: list, title: str = "") -> QWidget:
    c, col = card(title or i18n.t("What stands out"))
    for n in notes:
        col.addWidget(C.label("•  " + n, level="SUPPORT", colour=theme.NEUTRAL[700], wrap=True))
    return c


def section_widgets(section: dict, days: int) -> list:
    """Everything one service's page holds, top to bottom. A service with nothing to show says why instead of drawing zeros."""
    if section.get("status") != "ok":
        return [message_card(section.get("message") or i18n.t("Nothing to show yet."))]
    out = []
    if section.get("kpis"):
        out.append(figures(section["kpis"], days))
    if section.get("notes"):
        out.append(notes_card(section["notes"]))
    ch = section.get("chart")
    if ch:
        c, col = card(ch["title"], ch.get("sub", ""))
        chart = BarChart()
        chart.set_data(ch["labels"], ch["bars"], ch.get("over"), tuple(ch.get("names") or ()))
        col.addWidget(chart)
        out.append(c)
    for t in section.get("tables") or []:
        c, col = card(t["title"], t.get("sub", ""))
        col.addWidget(Table(t["headers"], t["rows"], t.get("empty", "")))
        out.append(c)
    return out


def overview_widgets(items: list, days: int, open_tab) -> list:
    """One card per service with its first figures, then everything that stands out. `items` is [(key, title, section or None, note)] where
    `note` says what is going on when there is no section yet (loading, or a reason it failed)."""
    cards, stand_out = [], []
    for key, title, section, note in items:
        c = C.Card()
        col = c.body((theme.SPACE_5,) * 4, theme.SPACE_3)
        head = QHBoxLayout()
        head.addWidget(C.label(title, level="CARD_TITLE"), stretch=1)
        head.addWidget(C.button(i18n.t("Open"), "tertiary", on_click=lambda _=False, k=key: open_tab(k)))
        col.addLayout(head)
        if section is None or section.get("status") != "ok":
            text = note or (section or {}).get("message") or i18n.t("Nothing to show yet.")
            col.addWidget(C.label(text, level="SUPPORT", colour=theme.NEUTRAL[600], wrap=True))
        else:
            for k in section["kpis"][:4]:
                row = QHBoxLayout()
                row.setSpacing(theme.SPACE_3)
                left = QVBoxLayout()
                left.setSpacing(0)
                left.addWidget(C.label(k["label"], level="SUPPORT", colour=theme.NEUTRAL[700]))
                text, tone = words.delta_words(k, days)
                if text:
                    left.addWidget(C.label(text, level="META", colour=tone_colour(tone), wrap=True))
                row.addLayout(left, stretch=1)
                row.addWidget(C.label(k["value"], level="CARD_TITLE", colour=theme.TEXT), alignment=Qt.AlignRight | Qt.AlignTop)
                col.addLayout(row)
            stand_out += ["%s: %s" % (title, n) for n in section.get("notes") or []]
        col.addStretch(1)
        cards.append(c)
    out = []
    if stand_out:
        out.append(notes_card(stand_out))
    if cards:
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(theme.SPACE_3)
        cols = max(1, min(MAX_COLUMNS, len(cards)))
        for i, c in enumerate(cards):
            grid.addWidget(c, i // cols, i % cols)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        out.append(host)
    return out
