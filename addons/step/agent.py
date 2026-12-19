"""STEP on Prism Today: a 3D model from a customer's mail is measured and put
in a sheet.

Measured on this computer; the model is never shown to an AI. There is no price
list for parts yet, so the owner prices it and nothing is offered for sending.
"""
from __future__ import annotations

import os

import core_bridge as CB
import i18n
from agentkit import drafts as D
from widgets.today_drawings import DrawingAgent, Made, fresh_path, page_spec


class StepAgent(DrawingAgent):
    addon = "step"
    reads = (".step", ".stp")
    pages = page_spec("step", "3D parts", "3D parts", ("3d", "step", "part", "parts"))

    def words(self):
        return (i18n.t("3D parts"),
                i18n.t("When a customer sends a 3D model, I measure every part. You price it."),
                i18n.t("Parts sheet"))

    def measure(self, cfg, paths, name, out_dir, who) -> Made:
        stepfile = CB.get_stepfile()
        ok, why = stepfile.available()
        if not ok:
            return Made(D.FAILED, i18n.t("I could not read the drawing."), problems=(why,))
        sheets, parts = [], 0
        for path in paths:
            report = stepfile.analyse(path)
            parts += len(report.get("parts") or [])
            label = name if len(paths) == 1 else f"{name} {os.path.splitext(os.path.basename(path))[0]}"
            sheets.append(stepfile.write_xlsx(report, fresh_path(out_dir, label, ".xlsx")))
        summary = (i18n.t("1 part measured") if parts == 1
                   else i18n.t("{n} parts measured").replace("{n}", str(parts)))
        return Made(D.CHECK, summary, sheets[0],
                    problems=(i18n.t("Measured. The price is yours to add. Weights assume metal."),))


AGENT = StepAgent()
