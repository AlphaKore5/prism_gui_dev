"""Turning the page into something to keep: a CSV for one service, a report for all of them. Qt-free and free of paths: text in, text out."""
from __future__ import annotations

import csv
import html
import io

import i18n
from addons.analytics import words


def section_csv(section: dict, days: int) -> str:
    """One service as a CSV: its headline figures, then each table under its own title, with a blank line between."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([section.get("title", "")])
    if section.get("kpis"):
        w.writerow([i18n.t("Figure"), i18n.t("Value"), i18n.t("Detail"), i18n.t("Change")])
        for k in section["kpis"]:
            w.writerow([k["label"], k["value"], k["detail"], words.delta_words(k, days)[0]])
        w.writerow([])
    ch = section.get("chart")
    if ch:
        names = ch.get("names") or []
        w.writerow([ch.get("title", ""), *(names if names else [i18n.t("Total")])])
        for i, label in enumerate(ch["labels"]):
            w.writerow([label, ch["bars"][i]] + ([ch["over"][i]] if ch.get("over") else []))
        w.writerow([])
    for t in section.get("tables") or []:
        w.writerow([t.get("title", "")])
        w.writerow(t["headers"])
        for row in t["rows"]:
            w.writerow(row)
        w.writerow([])
    for n in section.get("notes") or []:
        w.writerow([n])
    return out.getvalue()


_CSS = (
    "body{font-family:Segoe UI,Arial,sans-serif;color:#1c1b19;margin:32px;max-width:980px}"
    "h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 10px;border-bottom:1px solid #e6e5e1;padding-bottom:6px}"
    "h3{font-size:13px;margin:18px 0 6px;text-transform:uppercase;letter-spacing:.04em;color:#6b6a66}"
    ".sub{color:#6b6a66;margin:0 0 6px}.kpis{display:flex;flex-wrap:wrap;gap:10px}"
    ".kpi{border:1px solid #e6e5e1;border-radius:10px;padding:10px 14px;min-width:170px}"
    ".kpi b{display:block;font-size:22px}.kpi span{font-size:12px;color:#6b6a66;display:block}"
    ".good{color:#15803d!important}.bad{color:#b91c1c!important}table{border-collapse:collapse;width:100%;font-size:13px}"
    "th{text-align:left;color:#6b6a66;font-weight:600;padding:6px 8px;border-bottom:1px solid #e6e5e1}"
    "td{padding:6px 8px;border-bottom:1px solid #f0efeb}ul{padding-left:18px}.msg{color:#6b6a66}"
)


def _chart_svg(ch: dict) -> str:
    bars, over = ch["bars"], ch.get("over") or []
    top = max([float(b) for b in bars] + [1.0])
    width, height, gap = 900, 120, 2
    slot = width / len(bars)
    parts = ['<svg viewBox="0 0 %d %d" width="100%%" height="%d" role="img">' % (width, height + 16, height + 16)]
    for i, b in enumerate(bars):
        h = height * float(b) / top
        x = slot * i + gap
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#d4d3cf"/>' % (x, height - h, max(1.0, slot - 2 * gap), h))
        if i < len(over):
            ho = min(h, height * float(over[i]) / top)
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#2563eb"/>' % (x, height - ho, max(1.0, slot - 2 * gap), ho))
    every = max(1, round(len(bars) / 8))
    for i, label in enumerate(ch["labels"]):
        if i % every == 0:
            parts.append('<text x="%.1f" y="%d" font-size="10" fill="#6b6a66">%s</text>' % (slot * i, height + 12, html.escape(str(label))))
    parts.append("</svg>")
    return "".join(parts)


def report_html(sections: list, heading: str, range_name: str, days: int, generated: str) -> str:
    """One self-contained page for every service handed over (title, section). Opens in any browser, prints to PDF, and e-mails as a file."""
    e = html.escape
    body = ['<h1>%s</h1><p class="sub">%s · %s</p>' % (e(heading), e(range_name), e(i18n.t("made {when}").format(when=generated)))]
    for title, s in sections:
        body.append("<h2>%s</h2>" % e(title))
        if s.get("status") != "ok":
            body.append('<p class="msg">%s</p>' % e(s.get("message") or ""))
            continue
        body.append('<div class="kpis">')
        for k in s.get("kpis") or []:
            text, tone = words.delta_words(k, days)
            body.append('<div class="kpi"><span>%s</span><b>%s</b><span class="%s">%s</span><span>%s</span></div>'
                        % (e(k["label"]), e(k["value"]), "good" if tone == "good" else "bad" if tone == "bad" else "", e(text), e(k["detail"])))
        body.append("</div>")
        if s.get("chart"):
            body.append("<h3>%s</h3>%s" % (e(s["chart"]["title"]), _chart_svg(s["chart"])))
        for t in s.get("tables") or []:
            body.append("<h3>%s</h3>" % e(t["title"]))
            if not t["rows"]:
                body.append('<p class="msg">%s</p>' % e(t.get("empty") or ""))
                continue
            head = "".join("<th>%s</th>" % e(h) for h in t["headers"])
            rows = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(c) for c in r) for r in t["rows"])
            body.append("<table><tr>%s</tr>%s</table>" % (head, rows))
        if s.get("notes"):
            body.append("<h3>%s</h3><ul>%s</ul>" % (e(i18n.t("What stands out")), "".join("<li>%s</li>" % e(n) for n in s["notes"])))
    return '<!doctype html><html><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>%s</body></html>' % (e(heading), _CSS, "".join(body))
