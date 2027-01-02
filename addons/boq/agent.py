"""BOQ on Prism Today: a CAD drawing from a customer's mail becomes a priced
BOQ sheet.

Quantities are measured from the drawing on this computer (core.boq) and priced
from the owner's rate list and the rates they have told Prism (core.boq_price).
No AI writes any of it. A line with no price stops the sheet being offered for
sending, and Prism asks for that rate once.
"""
from __future__ import annotations

import os
from datetime import date
from decimal import Decimal, InvalidOperation

import core_bridge as CB
import i18n
from addons.boq import converter_setup
from agentkit import drafts as D
from widgets.today_drawings import DrawingAgent, Made, folder_of, fresh_path, money, page_spec, send_job

SKIP = "skip"
UNITS = {"mm": "millimeters", "millimeters": "millimeters", "cm": "centimeters", "m": "meters", "meters": "meters",
         "metres": "meters", "ft": "feet", "feet": "feet", "in": "inches", "inch": "inches", "inches": "inches"}


def rate_key(name: str, unit: str) -> str:
    return f"boq:rate:{name}|{unit}"


def unit_key(filename: str) -> str:
    return f"boq:unit:{filename}"


def _rate_list(settings: dict) -> list:
    path = settings.get("rate_list", "")
    if not path or not os.path.exists(path):
        return []
    return CB.get_quoting().load_rates(path)


class BoqAgent(DrawingAgent):
    addon = "boq"
    reads = (".dxf", ".dwg")
    jobs = send_job("boq.send", "Send a BOQ")
    pages = page_spec("boq", "BOQ from drawings", "BOQ", ("boq", "drawing", "drawings"))

    def words(self):
        return (i18n.t("BOQ from drawings"),
                i18n.t("When a customer sends a drawing, I measure it and price it from your rate list."),
                "BOQ")

    def measure(self, cfg, paths, name, out_dir, who, told: dict | None = None) -> Made:
        boq, pricing = CB.get_boq(), CB.get_boq_price()
        told = {**D.Drafts(folder_of(cfg)).told(), **(told or {})}
        rates = _rate_list(self.settings(cfg))
        converter_setup.apply_saved(cfg)
        items, problems, asks = [], [], []
        unit_read = ""
        for path in paths:
            file = os.path.basename(path)
            drawing = boq.ensure_dxf(path)[0] if path.lower().endswith(".dwg") else path
            measured = boq.measure(drawing)
            if str(measured.get("unit") or "unspecified").startswith("unspecified"):
                unit = told.get(unit_key(file), "")
                if not unit:
                    # Without the unit every figure may be a thousand times out.
                    problems.append(i18n.t("{file} does not say what unit it is drawn in.").replace("{file}", file))
                    asks.append((unit_key(file), i18n.t("What unit is {file} drawn in?").replace("{file}", file),
                                 i18n.t("mm, cm, m, ft or in")))
                    continue
                measured = boq.apply_known_unit(measured, unit)
            unit_read = str(measured.get("unit") or "")
            for alike in (measured.get("site") or {}).get("lookalikes") or []:
                problems.append(i18n.t("These layers may be the same thing drawn twice: {layers}")
                                .replace("{layers}", ", ".join(alike.get("layers") or [])))
            for item in pricing.boq_from_measured(measured, rate_items=rates).items:
                answer = told.get(rate_key(item.description, item.unit))
                if answer == SKIP:
                    continue
                if answer:
                    item.rate = Decimal(answer)
                if len(paths) > 1:
                    item.section = file
                items.append(item)

        if not items:
            return Made(D.CHECK, i18n.t("Nothing measured yet"),
                        problems=tuple(problems) or (i18n.t("I found nothing to measure in it."),),
                        asks=tuple(asks))

        terms = self.settings(cfg).get("terms") or {}
        sheet = pricing.Boq(items=items, client=who, date=date.today().strftime("%d-%m-%Y"),
                            gst_pct=terms.get("gst_percent", 18))
        unpriced = sheet.unpriced()
        for item in unpriced:
            asked = (i18n.t("What do you charge for one {name}?") if item.unit == "nos"
                     else i18n.t("What do you charge per {unit} of {name}?"))
            asks.append((rate_key(item.description, item.unit),
                         asked.replace("{unit}", item.unit).replace("{name}", item.description),
                         i18n.t("A rate, or “skip” to leave it out of every BOQ.")))
        if unpriced:
            problems.insert(0, i18n.t("One line has no price.") if len(unpriced) == 1
                            else i18n.t("{n} lines have no price.").replace("{n}", str(len(unpriced))))
        written = pricing.write_boq_xlsx(sheet, fresh_path(out_dir, name, ".xlsx"))
        shown = dict(unit=unit_read,
                     lines=tuple({"item": i.description, "unit": i.unit, "qty": i.quantity, "rate": i.rate, "amount": i.amount,
                                  "source": i.source} for i in items),
                     totals=(("Subtotal", sheet.subtotal()), (f"GST {sheet.gst_pct}%", sheet.gst_amount()),
                             ("Total with GST", sheet.grand_total())))
        lines = (i18n.t("1 line measured") if len(items) == 1
                 else i18n.t("{n} lines measured").replace("{n}", str(len(items))))
        if problems:
            return Made(D.CHECK, lines, written, problems=tuple(problems), asks=tuple(asks), **shown)
        total = sheet.grand_total()
        return Made(D.READY, f"{lines}, {money(total)}", written, str(total), **shown)

    def answer_for(self, key: str, value: str) -> str:
        typed = value.strip().lower().rstrip(".")
        if key.startswith("boq:unit:"):
            if typed not in UNITS:
                raise ValueError(i18n.t("Type mm, cm, m, ft or in."))
            return UNITS[typed]
        if typed == SKIP:
            return SKIP
        for sign in ("₹", "rs.", "rs", ","):
            typed = typed.replace(sign, "")
        try:
            rate = Decimal(typed.strip())
        except InvalidOperation:
            raise ValueError(i18n.t("Type a rate, like 450, or “skip”.")) from None
        if not rate.is_finite() or rate <= 0:
            raise ValueError(i18n.t("Type a rate, like 450, or “skip”."))
        return str(rate)

    def told_line(self, key: str, value: str) -> str:
        if key.startswith("boq:unit:"):
            return (i18n.t("{file} is drawn in {unit}")
                    .replace("{file}", key[len("boq:unit:"):]).replace("{unit}", value))
        if not key.startswith("boq:rate:"):
            return ""
        name, unit = key[len("boq:rate:"):].rsplit("|", 1)
        if value == SKIP:
            return i18n.t("Leave {name} out of a BOQ").replace("{name}", name)
        said = i18n.t("{name}: Rs. {rate} each") if unit == "nos" else i18n.t("{name}: Rs. {rate} per {unit}")
        return said.replace("{name}", name).replace("{rate}", value).replace("{unit}", unit)


AGENT = BoqAgent()
