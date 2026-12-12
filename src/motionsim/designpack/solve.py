"""A design solved for its pack: the answer the page gives it, its corners, and the figures and
levels `pack verify` holds a pack to when it solves the design again."""

from __future__ import annotations

from dataclasses import dataclass

from motionsim.designpack.catalogue import Design
from motionsim.designpack.corners import run_drive, run_unit
from motionsim.errors import Refusal
from motionsim.service.answers import finite
from motionsim.service.workspace import Workspace

# How far a figure solved again may stand from the pack's: a share of it, and a floor for figures
# near nought. The levels are held equal.
TOLERANCE = {"relative": 1e-3, "absolute": 1e-6}
DATE = "1980-01-01"  # a report's date, pinned as the zip's stamps are: the same design, the same bytes


@dataclass(frozen=True)
class Solved:
    design: Design
    answer: dict  # the design's answer: `design.run`'s for a drive, POST /api/unit's for a unit
    corners: dict  # corners.run_drive's or corners.run_unit's

    @property
    def outcome(self) -> str:
        return str(self.answer.get("outcome"))

    @property
    def headline(self) -> str:
        """The outcome in the page's own words: "Example: " where the parts are made up, and what
        the verdict rests on ("on an assumed drive", "on an assumed unit") where it is assumed."""
        if self.design.of == "drive":
            from motionsim.design.table import outcome_headline

            return outcome_headline(self.answer)
        from motionsim.service.unit.defaults import starting_unit

        app = self.design.application or "unit"
        given = {k: v for k, v in self.design.inputs.items() if k != "application"}
        usual = {k: v for k, v in starting_unit(app).items() if k != "application"}
        if given and given != usual:
            return self.outcome.capitalize()
        return f"Example: {self.outcome.capitalize()} · on an assumed unit"


def solve(design: Design, ws: Workspace) -> Solved:
    """The design solved: refused, by its first refusal, where the design cannot be."""
    if design.of == "unit":
        from motionsim.service.unit import answer

        found = finite(answer(design.inputs, ws))
        return Solved(design, found, finite(run_unit(design.inputs, ws)))
    from motionsim import design as designs

    found = finite(designs.run(design.inputs, ws, strict=False, date=DATE))
    if found["outcome"] == "refused":
        raise Refusal(found["refused"], found.get("fix", ""), found.get("field", ""))
    return Solved(design, found, finite(run_drive(found["setup"], found["followed"], ws)))


def _corner_figures(corners: dict) -> dict:
    out = {}
    for row in corners["figures"]:
        for end in ("min", "typ", "max"):
            out[f"corner.{row['figure']}.{end}"] = row[end]
    for row in corners.get("stages", []):
        for end in ("min", "max"):
            out[f"corner.{row['stage']}.{row['figure']}.{end}"] = row[end]
    return out


def _drive_key(a: dict) -> tuple[dict, dict]:
    chosen = next(c for c in a["verdict"]["candidates"] if c["id"] == a["followed"])
    r = chosen.get("result") or {}
    levels = {"outcome": a["outcome"], f"part.{chosen['id']}": chosen["level"]}
    figures = {k: r.get(k) for k in ("loss", "conduction", "switching", "efficiency", "tj_peak")}
    path, motion = a.get("path") or {}, a.get("motion") or {}
    if "level" in path:
        levels["path"] = path["level"]
        figures["path.efficiency"] = path.get("efficiency")
    if motion.get("summary"):
        levels["motion"] = max((c["level"] for c in motion.get("checks", [])), key=_rank, default="ok")
        figures |= {f"motion.{k}": motion["summary"].get(k) for k in ("peak", "mean_loss", "loss_energy")}
    return levels, figures


def _unit_key(a: dict) -> tuple[dict, dict]:
    levels = {"outcome": a["outcome"], **{f"stage.{s['id']}": s["level"] for s in a["stages"]}}
    levels |= {f"meets.{x['id']}": x["level"] for x in a["interactions"]}
    f = a["figures"]
    figures = {k: f.get(k) for k in ("kw", "hours", "efficiency", "held_kw", "charge_hours", "energy_kwh")}
    for s in a["stages"]:
        figures |= {f"stage.{s['id']}.{k}": s.get(k) for k in ("loss", "tj_peak")}
    return levels, figures


def key_figures(solved: Solved) -> dict:
    """The verdict's levels and the key figures, as `pack verify` checks them."""
    levels, figures = (_unit_key if solved.design.of == "unit" else _drive_key)(solved.answer)
    figures |= _corner_figures(solved.corners)
    return {"levels": levels, "figures": figures, "tolerance": TOLERANCE}


def _rank(level: str) -> int:
    return {"ok": 0, "caution": 1, "undecided": 2, "fail": 3}.get(level, 0)
