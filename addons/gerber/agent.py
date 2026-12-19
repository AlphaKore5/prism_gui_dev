"""Gerber on Prism Today: board files from a customer's mail are measured and
put in a sheet.

Measured on this computer from the files themselves. There is no board price
list yet, so the owner prices it and nothing is offered for sending.
"""
from __future__ import annotations

import os
import tempfile
import zipfile

import core_bridge as CB
import i18n
from agentkit import drafts as D
from widgets.today_drawings import DrawingAgent, Made, fresh_path, page_spec

# Endings that only a board file has. ".txt" drill files travel inside the zip.
BOARD = (".gbr", ".ger", ".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gbo", ".gko", ".gm1", ".drl", ".xln")
# A zip that unpacks to more than this is not a circuit board.
MOST_UNPACKED = 80 * 1024 * 1024
MOST_FILES = 60


def _board_members(path: str) -> list:
    """The files in a zip that could be a board's, or none if it is not one."""
    try:
        with zipfile.ZipFile(path) as z:
            members = [m for m in z.infolist() if not m.is_dir()]
    except (OSError, zipfile.BadZipFile):
        return []
    if not any(os.path.splitext(m.filename)[1].lower() in BOARD for m in members):
        return []
    return [m for m in members if os.path.splitext(m.filename)[1].lower() in BOARD + (".txt",)]


def unpack(path: str, into: str) -> list:
    """The board files in a zip, written flat into `into`: a name inside the zip
    never decides where on the disk something goes."""
    members = _board_members(path)
    if len(members) > MOST_FILES or sum(m.file_size for m in members) > MOST_UNPACKED:
        raise ValueError(i18n.t("That zip is too big to be a circuit board."))
    written = []
    with zipfile.ZipFile(path) as z:
        for n, member in enumerate(members):
            name = os.path.basename(member.filename.replace("\\", "/"))
            if not name:
                continue
            target = os.path.join(into, name)
            if os.path.exists(target):
                target = os.path.join(into, f"{n}-{name}")
            with z.open(member) as source, open(target, "wb") as out:
                out.write(source.read(MOST_UNPACKED))
            written.append(target)
    return written


class GerberAgent(DrawingAgent):
    addon = "gerber"
    reads = BOARD + (".zip",)
    pages = page_spec("gerber", "Circuit boards", "Boards", ("gerber", "pcb", "board", "boards"))

    def words(self):
        return (i18n.t("Circuit boards"),
                i18n.t("When a customer sends board files, I measure the board. You price it."),
                i18n.t("Board sheet"))

    def wants(self, path: str) -> bool:
        if path.lower().endswith(".zip"):
            return bool(_board_members(path))
        return super().wants(path)

    def measure(self, cfg, paths, name, out_dir, who) -> Made:
        gerber = CB.get_gerber()
        with tempfile.TemporaryDirectory() as temp:
            files = []
            for path in paths:
                files += unpack(path, temp) if path.lower().endswith(".zip") else [path]
            job = gerber.analyse(files)
            sheet = fresh_path(out_dir, name, ".csv")
            gerber.write_report_csv(job, sheet)
        board = job.get("board") or {}
        width, height = board.get("width_mm"), board.get("height_mm")
        layers = (job.get("answers") or {}).get("layers")
        said = []
        if width and height:
            said.append(f"{width:.1f} x {height:.1f} mm")
        if layers:
            said.append(i18n.t("{n} layers").replace("{n}", str(layers)))
        return Made(D.CHECK, ", ".join(said) or i18n.t("Measured"), sheet,
                    problems=(i18n.t("Measured. Check the figures, then add your price."),))


AGENT = GerberAgent()
