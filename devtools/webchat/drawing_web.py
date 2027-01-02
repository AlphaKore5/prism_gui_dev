"""A DXF drawing attached in the chat: measured, priced from the price list, shown as a card.

The measuring and pricing are the BOQ add-on's own (addons/boq/agent.py), so the figures match the app. Nothing here uses AI,
costs credits or sends anything. DXF only: DWG needs a converter this server does not have, and STEP and Gerber need libraries
it does not have either.
"""
from __future__ import annotations

import copy
import logging
import os
import secrets
from decimal import Decimal

from agentkit import drafts as D
from cards import _number
from widgets.today_drawings import fresh_path

_UNITS = (("mm", "millimeters"), ("cm", "centimeters"), ("m", "meters"), ("feet", "feet"), ("inches", "inches"))
_HOW = {"length": "Total length of the lines on layer {name}", "area": "Area on layer {name}", "count": "Count of the block {name}"}
_ATTACH = {"label": "Attach a drawing", "do": "upload", "args": {"kind": "drawing"}}


def _plain(text: str, *buttons) -> dict:
    return {"text": text, "buttons": list(buttons)}


def _figure(value: Decimal) -> str:
    """12.5 stays 12.5, 12.0000 is 12, anything longer keeps two places."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _how(source: str) -> str:
    _measured, _, rest = source.partition(":")
    kind, _, name = rest.partition(":")
    return _HOW.get(kind, "Measured: {name}").format(name=name or rest)


def wants_drawing(name: str) -> bool:
    return name.lower().endswith((".dxf", ".dwg"))


class Drawings:
    def drawing_help(self) -> dict:
        return _plain("Attach a DXF drawing and I will measure it and price it from your price list.", _ATTACH)

    def take_drawing(self, name: str, data: bytes) -> dict:
        if name.lower().endswith(".dwg"):
            return _plain(f"{name} is a DWG file, and I cannot open DWG here. In your CAD program, save it as DXF and attach that.",
                          _ATTACH)
        if not name.lower().endswith(".dxf"):
            return _plain("I can measure DXF drawings here. STEP and Gerber files are still only in the Prism app.", _ATTACH)
        path = os.path.join(self.uploads, name)
        with open(path, "wb") as f:
            f.write(data)
        self.drawn = {"path": path, "name": name, "unit": "", "rates": {}}
        return self._measure()

    def drawing_unit(self, name: str, unit: str) -> dict:
        drawn = getattr(self, "drawn", None)
        if not drawn or drawn["name"] != name or unit not in dict(_UNITS).values():
            return _plain("That drawing is no longer open. Attach it again.", _ATTACH)
        drawn["unit"] = unit
        return self._measure()

    def drawing_rates(self, row: str, rev: str, lines: list, payment: str = "", delivery: str = "") -> dict:
        """Take the rates typed on the card. All of them are checked before any is used; an empty box stays unpriced."""
        drawn = getattr(self, "drawn", None)
        if not drawn or drawn.get("name") != row or drawn.get("rev") != rev or len(lines) != len(drawn["shown"]):
            return _plain("That drawing is no longer open on screen. Attach it again.", _ATTACH)
        changed = {}
        for typed, (key, old, what) in zip(lines, drawn["shown"]):
            text = str(typed.get("rate", "")).strip()
            if not text:
                continue
            rate = _number(text)
            if rate is None:
                return _plain(f"Give a rate above zero for {what}. Nothing was changed.")
            if rate != old:
                changed[key] = str(rate)
        store = D.Drafts(self._drawing_cfg()["inquiry"]["folder"])
        for key, value in changed.items():
            store.tell(key, value)                      # asked once: the next drawing with the same line uses it
        drawn["rates"].update(changed)
        return self._measure()

    def _drawing_cfg(self) -> dict:
        cfg = copy.deepcopy(self.cfg())
        inquiry = cfg.setdefault("inquiry", {})
        inquiry["folder"] = inquiry.get("folder") or self.first_folder     # measuring needs no mailbox
        return cfg

    def _measure(self) -> dict:
        from addons.boq.agent import AGENT, rate_key, unit_key
        drawn = self.drawn
        name = drawn["name"]
        cfg = self._drawing_cfg()
        told = {unit_key(name): drawn["unit"]} if drawn["unit"] else {}
        stem = os.path.splitext(name)[0]
        try:
            made = AGENT.measure(cfg, [drawn["path"]], f"BOQ {stem}", os.path.join(self.data, "drawings"), "", told=told)
        except Exception as e:                                  # noqa: BLE001 — a drawing can be anything
            logging.getLogger("prism.webchat").warning("Could not measure %s", name, exc_info=True)
            return _plain(f"I could not read {name}: {str(e)[:200]}", _ATTACH)

        if any(key == unit_key(name) for key, _text, _hint in made.asks):
            return _plain(f"{name} does not say what unit it is drawn in. Without that every figure could be a thousand times "
                          "out. Which is it?",
                          *({"label": label, "do": "drawing_unit", "args": {"name": name, "unit": unit}} for label, unit in _UNITS))
        if not made.lines:
            return _plain(f"I found nothing to measure in {name}. I measure lines, filled areas and blocks.", _ATTACH)

        given = set(drawn["rates"]) | set(D.Drafts(cfg["inquiry"]["folder"]).told())
        lines, shown, missing = [], [], 0
        for item in made.lines:
            key = rate_key(item["item"], item["unit"])
            priced = item["rate"] > 0
            missing += not priced
            source = ("a price you gave" if key in given else "your price list") if priced else "no price yet"
            lines.append({"item": item["item"], "qty": _figure(item["qty"]), "unit": item["unit"],
                          "rate": str(item["rate"]) if priced else "", "amount": str(item["amount"]) if priced else "",
                          "note": f"{_how(item['source'])} · Price from: {source}", "editable": True})
            shown.append((key, item["rate"] if priced else None, item["item"]))
        totals = [[label, str(value)] for label, value in made.totals]
        if missing and totals:
            totals[-1][0] = "Total so far, with GST"

        drawn["rev"], drawn["shown"] = secrets.token_hex(4), shown
        download = os.path.basename(made.sheet)
        doc = f"sheet-{drawn['rev']}"
        self.docs[doc] = made.sheet
        card = {"title": "Measured drawing", "row": name, "rev": drawn["rev"], "edit": "rates", "save": "drawing_rates",
                "about": [f"Came in: {name}" + (f" · drawn in {made.unit}" if made.unit else ""),
                          "Prism did: measured it and priced what it could from your price list."],
                "lines": lines, "totals": totals, "download": download,
                "warnings": [*made.problems, "Check one length you know against these figures before you send them."]}
        text = "\n".join([f"Measured {name}: {len(lines)} lines.",
                          *(f"• {l['item']}: {l['qty']} {l['unit']}" + (f" × Rs. {l['rate']}" if l["rate"] else ", no price yet")
                            for l in lines), *card["warnings"]])
        fix = {"label": "Add rates" if missing else "Change a rate", "do": "edit", "args": {}, "primary": bool(missing)}
        return {"text": text, "buttons": [fix, {**_ATTACH, "label": "Another drawing"}], "doc": f"/doc/{doc}", "card": card}
