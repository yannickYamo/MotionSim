"""The bench in the twin, for the page, the command line and the agent: `POST /api/bench/plan`
and `POST /api/bench/script`.

A request is a design (its motor, conditions, device, supply and load, as `/api/lab-plan`
takes them, at the top or under "design") or a unit (under "unit", as `/api/unit` takes it),
with the bench's equipment where the user has their own: {"supply": {"i_limit": 60}} or
{"supply.i_limit": 60}, in SI.
"""

from __future__ import annotations

from typing import Any

from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

DESIGN = ("motor", "conditions", "device", "supply", "load", "application")


def _asker(workspace: Workspace):
    """The service's own answer to a request, its refusal raised. Run inside this answer's own
    turn: a route that waits for answers to finish (routes.BESIDE) would wait for this one."""
    from motionsim.service.routes import run

    def ask(route: str, data: dict) -> dict:
        return run(route, data, workspace)

    return ask


def _design(data: dict) -> dict:
    inner = data.get("design")
    given: dict = inner if isinstance(inner, dict) else data
    base = {k: given[k] for k in DESIGN if k in given}
    if "motor" not in base or "conditions" not in base or "device" not in base:
        raise Refusal("the bench plan needs a design or a unit", "give the design's motor, conditions and device, "
                      "or a unit", "design")  # fmt: skip
    return base


def _drive_facts(base: dict, ask) -> Any:
    from motionsim.bench.drive import Facts
    from motionsim.bench.switching import Switched

    design = ask("/api/control/presets", base)
    point = ask("/api/point", base)
    try:
        event = ask("/api/event", base)
    except Refusal:
        event = None  # a switch that does not switch at its hardest instant: no double pulse to trace
    c, d, result = design["design"], point["device"], point["result"]
    v_dc = c["v_dc"]
    switched = Switched(
        "drive", "the drive", v_dc, point["stage"]["i_peak"], d["v_max"], c["f_sw"], point["gate"]["t_dead"], event
    )
    cond = base["conditions"]
    held = cond.get("cooling") == "held"
    load = base.get("load") or {}
    return Facts(
        base=base, switched=switched, rpm=c["rpm"], torque=c["torque"], i_limit=c["i_limit"],
        i_link=(point["stage"]["p_electrical"] + result["loss"]) / v_dc, tj_max=d["tj_max"],
        j_motor=float(load.get("motor_inertia") or c["inertia"]), t_case=result.get("t_case"),
        t_start=float(cond.get("t_sink") if held else cond.get("t_ambient") or 25.0),
        tj_peak=result.get("tj_peak"), held_cooling=held, scheme=design.get("chosen"),
        rs=float(base["motor"].get("rs") or 0.0), efficiency=float(result.get("efficiency") or 1.0),
    )  # fmt: skip


def _drive(data: dict, workspace: Workspace) -> tuple[list, list[dict]]:
    from motionsim.bench import drive, edited

    ask = _asker(workspace)
    facts = _drive_facts(_design(data), ask)
    items = edited(drive.proposed(facts), data.get("equipment"))
    return items, drive.procedure(facts, items, ask)


def _unit(data: dict, workspace: Workspace) -> tuple[list, list[dict]]:
    from motionsim.bench import edited, unit
    from motionsim.service.unit import unit_of

    asked = data["unit"] if isinstance(data["unit"], dict) else {}
    made, _ = unit_of(asked, workspace)
    ran = _asker(workspace)("/api/unit/control", asked)
    facts = unit.facts(made, ran)
    items = edited(unit.proposed(facts), data.get("equipment"))
    return items, unit.procedure(facts, items)


def _planned(data: dict, workspace: Workspace) -> tuple[list, list[dict]]:
    return _unit(data, workspace) if data.get("unit") is not None else _drive(data, workspace)


def plan(data: dict, workspace: Workspace) -> dict:
    """The bench's equipment, the procedure in order with each test's trace, band, stops,
    firmware mode and envelope, and every test the twin fails on this bench."""
    from motionsim.bench import answer

    return answer(*_planned(data, workspace))


def script(data: dict, workspace: Workspace) -> dict:
    """The bench run as one Python script over SCPI, its stops checked between steps."""
    from motionsim.bench import answer
    from motionsim.bench.scpi import script as written

    found = answer(*_planned(data, workspace))
    return {"name": "bench_run.py", "text": written(found), "fails": found["fails"]}
