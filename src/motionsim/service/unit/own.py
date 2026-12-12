"""A unit stage's controller of the user's own, in C, run closed loop beside ours.

`route` answers POST /api/unit/own: the unit's request (as /api/unit/control takes it), with
`stage` (the bus stage "bus", the inverter "inverter", the 12 V side "aux" or a charger
"charger"), `files` (the user's C by name, keeping that stage's interface as /api/unit/export_c
writes it: its header is added where the files leave it out) and `run`: "stage", the stage's
own run through its hardest moment (the default), or "together", every stage at once on the
one bus (shared_bus.run_together). Both runs are the same run, with ours or the user's C
stepping the stage; the answer sets their figures and traces side by side and names the first
sample where what the controller was given or gave back parts (control/codegen/own_stage.py),
in the shape /api/control/own answers in.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

from motionsim.control import shared_bus
from motionsim.control.codegen.own_loop import AGREE, Broke, Link, checked, program
from motionsim.control.codegen.own_stage import Face, Rows, face, first_difference, hooks, recording, standing
from motionsim.control.stand_in import STAGES, standing_in
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.service.control.own import _local
from motionsim.service.unit import timeline
from motionsim.service.unit.model import unit_of
from motionsim.service.unit.together import SECONDS
from motionsim.service.workspace import Workspace

RUNS = ("stage", "together")
SAID = {"bus": "the bus stage", "inverter": "the inverter", "aux": "the 12 V side", "charger": "the charger"}


def folder(stage: object, unit: system.Unit) -> str:
    """The stage's C as the unit's export names it, or a refusal where the unit has no such stage."""
    if stage not in STAGES:
        raise Refusal(
            f"{stage!r} is not one of the unit's stages", f"give stage as one of {', '.join(STAGES)}", "stage"
        )
    if stage == "bus":
        if unit.boost is None:
            raise Refusal("this unit has no bus stage: its pack is its bus", "choose another stage", "stage")
        return f"bus_{unit.boost.kind}" if unit.boost.bridged else "bus_boost"
    if stage == "inverter":
        return "forming" if unit.legs == "two" else "forming3"
    if stage == "aux":
        if unit.aux is None:
            raise Refusal("this unit has no 12 V side", "choose another stage", "stage")
        return "aux_dab"
    if unit.chargers is None:
        raise Refusal("this unit has no charger", "choose another stage", "stage")
    return f"charger_{unit.chargers.kind}"


def runner(stage: str, run: object, unit: system.Unit, u: dict) -> Callable[[], dict]:
    """The run the stage's controller steps in, as the unit's control answer gives it."""
    if run not in RUNS:
        raise Refusal(f"{run!r} is not a run", f"give run as one of {', '.join(RUNS)}", "run")
    if run == "together":
        return lambda: timeline.together_part(shared_bus.run_together(unit, u, SECONDS, shared_bus.events_of(unit, u)))
    parts: dict[str, Callable[[], dict]] = {
        "bus": lambda: timeline.bus_part(unit, u),
        "inverter": lambda: timeline.inverter_part(unit, u),
        "aux": lambda: timeline.aux_part(unit),
        "charger": lambda: timeline.charger_part(unit),
    }
    return parts[stage]


def _theirs(stage: str, f: Face, given: dict[str, str], run: Callable[[], dict]) -> tuple[dict, Rows]:
    """The run with the user's C stepping the stage: its part, or its refusal where the run
    could not go on under it, with what the C was given and gave as far as it got."""
    rows = Rows(f)
    with tempfile.TemporaryDirectory(prefix="motionsim-own-") as where:
        built = program(given, hooks(f), Path(where), f.header)
        link = Link(built, len(f.inputs), len(f.outputs) + len(f.reads), f.warm)
        try:
            with standing_in(stage, lambda kind, gains: standing(kind, gains, link, rows)):
                part = run()
        except Broke:
            raise
        except (Refusal, ThermalRunaway) as refused:
            part = {"refused": {"refused": str(refused), "fix": getattr(refused, "fix", ""), "field": "files"}}
        finally:
            link.close()
    return part, rows


def _differ(ours: dict, theirs: dict) -> list[str]:
    """The figures that are not the same in both runs, to the agreement held."""
    out = []
    for k, a in ours.get("figures", {}).items():
        b = theirs.get("figures", {}).get(k)
        same = a == b or (
            isinstance(a, float) and isinstance(b, float) and abs(a - b) <= AGREE * max(abs(a), abs(b), 1.0)
        )
        if not same:
            out.append(k)
    return out


def _said(stage: str, first: dict | None, theirs: dict, differ: list[str]) -> str:
    where = SAID[stage]
    if "refused" in theirs:
        return f"Your C's run of {where} was refused: {theirs['refused']['refused']}."
    figures = "its figures are the same" if not differ else f"its figures differ in {', '.join(differ)}"
    if first is None:
        return f"Your C steps {where} as ours does throughout, within {AGREE:g} of full scale; {figures}."
    if first["figure"] is None:
        return f"Your C's run of {where} ended at {first['t']:.6g} s, before ours; {figures}."
    return (
        f"The runs of {where} first part at t = {first['t']:.6g} s (sample {first['sample']}) on {first['figure']}: "
        f"{first['ours']:.6g} in ours, {first['theirs']:.6g} in yours, {first['share']:.3g} of its full scale; "
        f"{figures}."
    )


def route(data: dict, ws: Workspace) -> dict:
    """POST /api/unit/own: the stage's run with our controller and with the user's C, judged
    alike, and their first difference."""
    _local()
    stage, way = data.get("stage"), data.get("run", "stage")
    request = {k: v for k, v in data.items() if k not in ("stage", "files", "run")}
    unit, u = unit_of(request, ws)
    named = folder(stage, unit)
    assert isinstance(stage, str)
    f = face(named)
    given = checked(data.get("files"), f.header, f.text)
    run = runner(stage, way, unit, u)
    mine = Rows(f)
    with standing_in(stage, lambda kind, gains: recording(kind, gains, mine)):
        ours = run()
    theirs, rows = _theirs(stage, f, given, run)
    first = first_difference(mine, rows)
    differ = [] if "refused" in theirs else _differ(ours, theirs)
    return {
        "stage": stage,
        "run": way,
        "c": named,
        "header": f.header,
        "ours": ours,
        "theirs": theirs,
        "first_difference": first,
        "agree": AGREE,
        "compared": mine.compared(),
        "differ": differ,
        "said": _said(stage, first, theirs, differ),
    }
