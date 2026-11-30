"""BOQ's own background workers.

A PDF-takeoff extraction (addons/boq/industries.py's `extract`) reads and
OCRs a real tender PDF -- seconds on a small sheet, real time on a large,
multi-page one -- so it runs off the GUI thread the same way every other
blocking call in this app does (see workers.py's own docstring: "every
worker's job is ONLY to call into [its target] and turn the result into a
Qt signal; no decision-making lives here").
"""
from __future__ import annotations

import base64

from PySide6.QtCore import Signal

import core_bridge as CB
from addons.boq import industries
from addons.boq import openrouter_writer
from workers import _Worker

# item 2 (5 Nov 2026): HVAC's own AI VAV-tag re-check -- the model chosen
# after testing several candidates live against a real drawing's actual
# tiles (not picked on price or name alone): Qwen's vision line read
# noticeably more real VAV tags than RapidOCR at the same 2400px tiling,
# for a small fraction of a rupee per drawing. Named here, once, so a
# future swap is "change this one string", not a hunt through workers.py.
HVAC_VISION_MODEL = "qwen/qwen3-vl-30b-a3b-instruct"
# Capped and reasoning-off for both reasons found live testing this exact
# model on this exact kind of tile: with no cap, a run produced 18k+
# characters of repeated lines before stopping itself (one tile took 10
# minutes instead of ~20 seconds); some vision models on OpenRouter default
# to a "thinking" mode that can spend the whole token budget on its own
# reasoning and return a null final answer -- off avoids that outright.
_HVAC_VISION_PROMPT = (
    "This is a cropped section of a dense HVAC engineering drawing. "
    "List EVERY distinct text label/tag you can read in this image, one per "
    "line, exactly as written, including any VAV tags (format VAV-#-##), "
    "diffuser sizes, CFM numbers, disc valve labels, duct size labels. Do "
    "not summarize or skip any. If you see no legible text, say NONE. List "
    "each distinct tag only ONCE -- do not repeat the same line more than "
    "once, even if it appears on the drawing multiple times.")


# item 63 (7 Nov 2026): ELV/CCTV's own AI drawing reading -- same model as
# HVAC's (HVAC_VISION_MODEL above), on purpose, not a fresh pick: it was
# chosen for being a strong, cheap general-purpose vision-OCR model, not
# for anything HVAC-specific, so there is no reason to re-test a second
# one here until a real ELV drawing says otherwise.
ELV_VISION_MODEL = HVAC_VISION_MODEL
# No VAV-style regex to ask for (elv_takeoff.py's own docstring says why:
# no real drawing yet to calibrate one against) -- this prompt asks for
# everything legible, in plain language, and addons/boq's write-up stage
# (DeepSeek) does the interpretation from the raw text, not this call.
_ELV_VISION_PROMPT = (
    "This is a section of an ELV/CCTV/low-voltage engineering drawing. "
    "List EVERY distinct text label you can read in this image, one per "
    "line, exactly as written -- device tags (cameras, access points, "
    "readers, panels), cable/conduit types and counts, schedule or "
    "legend text, equipment notes, counts written beside a symbol. Do "
    "not summarize, group or skip any. If you see no legible text, say "
    "NONE. List each distinct label only ONCE -- do not repeat the same "
    "line more than once, even if it appears on the drawing multiple "
    "times.")


class ElvReadWorker(_Worker):
    """Runs an ELV-industry drawing reading (item 63, generalized into the
    shared reader at item 64) off the GUI thread -- industries.
    has_ai_read_modes()'s own worker, a sibling of HvacTakeoffWorker, not
    an extension of it: the two industries dispatch through different
    entry points in industries.py (extract_ai_read() vs extract()) because
    ELV has no layer_map/pt_per_ft geometry shape to pass. No `mode`
    parameter any more -- drawing_reader.py decides DXF-entities-first vs
    AI-tiled from the file itself, never a user choice; `api_key` is only
    ever actually used if the file needs the AI-tiled fallback."""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, industry: str, path: str, *, api_key: str = ""):
        super().__init__()
        self.industry = industry
        self.path = path
        self.api_key = api_key

    def _tag_reader(self, png_bytes: bytes) -> str:
        b64 = base64.b64encode(png_bytes).decode()
        return CB.openrouter.openrouter_chat(
            self.api_key, ELV_VISION_MODEL, _ELV_VISION_PROMPT,
            attachments=[{"kind": "image", "mime": "image/png", "b64": b64}],
            temperature=0.1, max_tokens=900,
            extra={"frequency_penalty": 0.4, "reasoning": {"enabled": False}},
            role="boq.tag_vision", addon="boq", feature="elv_tags")

    def run(self):
        try:
            result = industries.extract_ai_read(
                self.industry, self.path, self._tag_reader)
            self.done.emit(result)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e))


class HvacTakeoffWorker(_Worker):
    """Runs one industry's PDF-takeoff extraction (today, only HVAC has
    one) off the GUI thread. `industry` is threaded through rather than
    hardcoded so a second industry's own extractor plugs into this same
    worker later, not a copy of it.

    `api_key`/`use_ai_tags`: HVAC's own optional AI VAV-tag re-check (item
    2) -- off unless both an OpenRouter key AND the checkbox are present,
    same two-gate shape _run_prism_agent() already uses for the BOQ
    write-up path. This worker is the one place that builds the actual
    `tag_reader` callback hvac_takeoff.vision_vav_recount() calls -- the
    engine function itself never imports core_bridge or sees a key (its
    own docstring explains why)."""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, industry: str, pdf_path: str, layer_map: dict,
                 pt_per_ft: float, use_ocr: bool = True, *,
                 api_key: str = "", use_ai_tags: bool = False):
        super().__init__()
        self.industry = industry
        self.pdf_path = pdf_path
        self.layer_map = layer_map
        self.pt_per_ft = pt_per_ft
        self.use_ocr = use_ocr
        self.api_key = api_key
        self.use_ai_tags = use_ai_tags

    def _tag_reader(self, png_bytes: bytes) -> str:
        b64 = base64.b64encode(png_bytes).decode()
        return CB.openrouter.openrouter_chat(
            self.api_key, HVAC_VISION_MODEL, _HVAC_VISION_PROMPT,
            attachments=[{"kind": "image", "mime": "image/png", "b64": b64}],
            # item 80: 0, not 0.1 -- the same drawing read 42, 38 and 34
            # VAV tags on three runs with this code unchanged; a read that
            # is meant to be repeatable should not be sampled.
            temperature=0, max_tokens=900,
            extra={"frequency_penalty": 0.4, "reasoning": {"enabled": False}},
            role="boq.tag_vision", addon="boq", feature="hvac_tags")

    def run(self):
        try:
            reader = self._tag_reader if (self.use_ai_tags and self.api_key) else None
            result = industries.extract(
                self.industry, self.pdf_path, self.layer_map, self.pt_per_ft,
                use_ocr=self.use_ocr, vision_tag_reader=reader)
            self.done.emit(result)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e))


class OpenRouterWriteWorker(_Worker):
    """BOQ-CHANGES-TODO.md item 30b/30c: one "Prism Agent" completion off
    the GUI thread -- a plain OpenRouter API call, not a browser tab, so
    this never touches AutomationWorker/BoqRunDialog's fallback-chain
    machinery at all; see addons/boq/dialog.py's _run_prism_agent()."""

    done = Signal(str)
    failed = Signal(str)

    def __init__(self, agent: str, prompt: str, api_key: str, *, followup: bool = False,
                 attachments: list[dict] | None = None, general: bool = False):
        super().__init__()
        self.general = general
        self.agent = agent
        self.prompt = prompt
        self.api_key = api_key
        self.followup = followup
        self.attachments = attachments
        # item 70: filled in place by write() before `done` fires -- read
        # by dialog.py's _on_prism_agent_done() straight off this worker
        # instance (still the same object `self._worker` points at when
        # the signal is handled), not threaded through the signal itself,
        # since `done` already has callers matching on a one-`str` shape.
        self.usage: dict = {}

    def run(self):
        try:
            text = openrouter_writer.write(
                self.agent, self.prompt, self.api_key, followup=self.followup,
                attachments=self.attachments, usage_out=self.usage,
                general=self.general)
            self.done.emit(text)
        except Exception as e:                           # noqa: BLE001
            self.failed.emit(str(e))


class CreditEstimateWorker(_Worker):
    """Ask Prism's server what the AI steps of this job would typically cost
    (never charges). `wanted` is {key: (role, approx_in_chars, images)}; the
    answer is {key: typical_mc}. A step the server cannot price is left out, so
    the screen says nothing about it instead of inventing a number."""

    done = Signal(dict)

    def __init__(self, wanted: dict):
        super().__init__()
        self.wanted = dict(wanted)

    def run(self):
        out = {}
        for key, (role, chars, images) in self.wanted.items():
            try:
                got = CB.ai_client.estimate(role, approx_in_chars=int(chars), images=int(images),
                                            addon="boq", feature="estimate")
                mc = int((got or {}).get("typical_mc") or 0)
                if mc > 0:
                    out[key] = mc
            except Exception:                            # noqa: BLE001
                continue
        self.done.emit(out)


class CadPeekWorker(_Worker):
    """Step 1, before counting: what is IN a DXF/DWG (drawing unit from the header, layers
    with object counts, a small picture). Read-only: it never measures and does not
    change how measuring works. Uses ezdxf and cad_render, which BOQ already uses."""

    done = Signal(str, dict)          # path, info

    def __init__(self, path: str, out_dir: str):
        super().__init__()
        self.path, self.out_dir = path, out_dir

    def run(self):
        import os
        info = {}
        try:
            from collections import Counter
            from addons.boq import cad_render
            import ezdxf
            if self.path.lower().endswith(".dwg"):
                doc = cad_render.dwg_to_drawing(self.path)
            else:
                doc = ezdxf.readfile(self.path)
            info["unit_code"] = int(doc.header.get("$INSUNITS", 0) or 0)
            counts = Counter(e.dxf.layer for e in doc.modelspace())
            info["layer_total"] = len(counts)
            info["layers"] = counts.most_common(8)
            try:
                os.makedirs(self.out_dir, exist_ok=True)
                info["png"] = cad_render.render_dxf_to_png(
                    doc, os.path.join(self.out_dir, "peek.png"), dpi=50)
            except Exception:                                    # noqa: BLE001
                info["png"] = ""
        except Exception as e:                                   # noqa: BLE001
            info = {"error": str(e)[:200]}
        self.done.emit(self.path, info)


class PageScanWorker(_Worker):
    """For the scale view: how many drawn objects each page of a PDF has (so the
    page with the most lines is offered first) and the line ends and corners of one page
    (so clicks can snap to them). Read-only; pdfplumber is the library the HVAC tool uses."""

    done = Signal(dict)

    def __init__(self, pdf_path: str, only_page=None, max_points: int = 60000):
        super().__init__()
        self.pdf_path, self.only_page, self.max_points = pdf_path, only_page, max_points

    def run(self):
        out = {"pages": [], "points": []}
        try:
            import pdfplumber
            with pdfplumber.open(self.pdf_path) as pdf:
                for i, page in enumerate(pdf.pages):
                    want = self.only_page is None or i == self.only_page
                    if self.only_page is not None and not want:
                        continue
                    n = len(page.lines) + len(page.rects) + len(page.curves)
                    out["pages"].append({"index": i, "objects": n})
                    if self.only_page is None:
                        continue
                    out["points"] = self._points(page)
                if self.only_page is None and out["pages"]:
                    best = max(out["pages"], key=lambda p: p["objects"])["index"]
                    out["points"] = self._points(pdf.pages[best])
                    out["best"] = best
        except Exception:                                        # noqa: BLE001
            pass
        self.done.emit(out)

    def _points(self, page) -> list:
        k = 100.0 / 72.0
        pts = []
        for r in page.rects:
            for x in (r["x0"], r["x1"]):
                for y in (r["top"], r["bottom"]):
                    pts.append((x * k, y * k))
        for ln in list(page.lines) + list(page.curves):
            for x, y in (ln.get("pts") or [(ln["x0"], ln["top"]), (ln["x1"], ln["bottom"])]):
                pts.append((x * k, y * k))
        return pts[: self.max_points]
