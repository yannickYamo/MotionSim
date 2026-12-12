"""The other ways a unit's stages could be made, each on the made-up parts that stand their
place: the chart points beside the stage as built.

They are asked on their own once the answer is in: they carry no verdict, and the answer, a
part swapped and the answer asked again do not wait for them."""

from __future__ import annotations

import math

from motionsim import pack as packs
from motionsim.power import system
from motionsim.power.system.beside_inverter import CANNOT, inverter_beside
from motionsim.service.unit.model import _Duty, _part
from motionsim.service.workspace import MADE_UP, Workspace

# The made-up part every application's own example is: kept out, as it is a stand-in for the
# part a user adds, not a part of its own.
STAND_IN = "example"


def candidates(ws: Workspace, section: dict, where: str, duty: _Duty) -> list[system.Part]:
    """Every made-up part mounted and driven as the stage's own is: its section's heatsink,
    paralleling and conditions. A part that cannot be driven there is left out."""
    found = []
    for key in MADE_UP:
        if key == STAND_IN:
            continue
        try:
            found.append(_part(ws, section | {"device": key}, where, duty))
        except CANNOT:
            continue
    return found


def inverter_points(unit: system.Unit, r: system.Running, u: dict, ws: Workspace) -> list[dict]:
    """The unit's inverter as built beside its other frequencies and three-level legs."""
    section = u["inverter"]
    i_rated = math.sqrt(2) * unit.rated_va / (math.sqrt(3) * unit.output.v_ll)
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.v_full
    duty = _Duty(v_bus, float(section["f_sw"]), i_rated)
    keys = _keys(ws, section)
    points = inverter_beside(unit, r, candidates(ws, section, "inverter", duty))
    for p in points:
        if p["taken"] or p.get("outer") not in keys:
            continue
        inner = keys.get(p.get("inner") or "", "") if p["kind"] == "t_type" else ""
        made = {"legs": p["kind"], "device": keys[p["outer"]], "f_sw": p["f_sw"], "device_inner": inner}
        p["take"] = {"inverter": made}
    return points


def bus_points(unit: system.Unit, r: system.Running, u: dict, ws: Workspace) -> list[dict]:
    """The stage that holds the bus as built beside its other frequencies, a dual active bridge
    and a CLLC, the bridges on the made-up parts mounted as the boost's."""
    if unit.boost is None:
        return []
    section = u["boost"]
    i_phase = unit.rated_va / unit.pack.ocv(packs.LOW) / unit.boost.phases
    duty = _Duty(unit.boost.v_bus, float(section["f_sw"]), 1.2 * i_phase)
    keys = _keys(ws, section)
    points = system.bus_stage_beside(unit, r, candidates(ws, section, "boost", duty))
    for p in points:
        if p["taken"] or p.get("part") not in keys:
            continue
        made = {"kind": p["kind"], "device": keys[p["part"]]}
        if p["kind"] == "boost":
            made |= {"f_sw": p["f_sw"], "phases": p["phases"]}
        else:
            # A stage of bridges is asked at the stage's own frequency; a CLLC runs off it.
            made |= {"f_sw": float(section["f_sw"]), "bridges": p["bridges"]}
        p["take"] = {"boost": made}
    return points


def _keys(ws: Workspace, section: dict) -> dict[str, str]:
    """The key a chart point's part is asked by, from the name it is shown with."""
    keys = {}
    for key in (*MADE_UP, section["device"]):
        try:
            keys[ws.device(key).part_number] = key
        except Exception:
            continue
    return keys


def charger_points(unit: system.Unit, charging: system.Charging | None, t_air: float) -> list[dict]:
    """A charger's isolated stage as built beside its other frequencies and the other kind, each
    other point with what taking it sets."""
    points = system.chargers_beside(unit, charging, t_air)
    for p in points:
        if not p["taken"] and p.get("at"):
            p["take"] = {"chargers": {"kind": p["kind"], "bridge_f_sw": p["at"]}}
    return points


def beside(data: dict, ws: Workspace) -> dict:
    """Each stage's other ways at the case the answer's stage rows are given at (half charged,
    the rated air, the load asked) and the chargers' at charging from the AC point: the boost's,
    the inverter's and a charger's points, each list empty where the unit has no such stage."""
    from motionsim.service.unit.answer import worst_duty
    from motionsim.service.unit.model import unit_of

    unit, u = unit_of(data, ws)
    kw, pf, rated_air, _, _ = worst_duty(u)
    r = system.run(unit, kw, system.Case(pf, 0.5, 25.0, rated_air))
    return {
        "boost": bus_points(unit, r, u, ws),
        "inverter": inverter_points(unit, r, u, ws),
        "charger": charger_points(unit, system.charge_ac(unit, 25.0, rated_air), rated_air),
    }
