"""POST /api/unit/sources: what a unit's power comes from, judged at once and apart from its
answer. The battery as its cells make it (its voltages, its energy, what it gives nearly empty and
cold, what it takes back cold) and the array as its strings make it (its power, its voltage on the
coldest morning, its current on the hottest day), each with its checks; and beside each, every
kind of cell and every module the engine knows, judged in its place with the same counts, so a
kind is chosen knowing what it would do here.

The checks are the pack's and the strings' own. What the stages after them come to (their loss,
their junctions, the bus they share) is the answer's."""

from __future__ import annotations

from dataclasses import replace

from motionsim import guard
from motionsim import pack as packs
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.power.system import solar as pv
from motionsim.service.unit.kinds import CELLS, MODULES
from motionsim.service.unit.model import _n, unit_of
from motionsim.service.unit.sun import _site_day, solar_of
from motionsim.service.workspace import Workspace
from motionsim.solar.array import Array
from motionsim.solar.modules import NAMED_W, example

_ORDER = {guard.Level.fail: 0, guard.Level.undecided: 1, guard.Level.caution: 2, guard.Level.ok: 3}


def _judged(limits: list[system.Limit]) -> dict:
    """Checks as the page takes them, the worst first, and their level together."""
    found = sorted(limits, key=lambda x: _ORDER[x.level])
    return {
        "level": found[0].level.name if found else "ok",
        "checks": [{"level": x.level.name, "topic": x.topic, "message": x.words} for x in found],
    }


def _giving(pack: packs.Pack, load: float) -> system.Limit:
    """The loads' power drawn from the pack nearly empty, its cells at their coldest."""
    at = f"nearly empty at {pack.temperature:g} °C"
    v = pack.terminal(load, packs.LOW)
    if v is None or v < pack.v_cut:
        return system.Limit(
            "battery", "voltage",
            f"{at} the pack cannot give the loads' {load / 1e3:.3g} kW above the {pack.v_cut:.0f} V its BMS cuts "
            "off at: more capacity, more cells in series, or a lighter load",
            guard.Level.fail,
        )  # fmt: skip
    i = load / v
    if pack.i_discharge is not None and i > pack.i_discharge:
        return system.Limit(
            "battery", "current",
            f"{at} the loads' {load / 1e3:.3g} kW draws {i:.0f} A at {v:.0f} V, over the {pack.i_discharge:g} A "
            "its BMS allows: more cells in series, or a higher limit",
            guard.Level.fail,
        )  # fmt: skip
    share = "" if pack.i_discharge is None else f", {i / pack.i_discharge:.0%} of what its BMS allows"
    return system.Limit(
        "battery", "current",
        f"{at} it gives the loads' {load / 1e3:.3g} kW at {v:.0f} V and {i:.0f} A{share}", guard.Level.ok,
    )  # fmt: skip


def _under_bus(pack: packs.Pack, v_bus: float) -> system.Limit:
    """A boost steps up only: the pack, full, must stand under the bus it holds."""
    full = f"full, the pack stands at {pack.v_full:.0f} V"
    if pack.v_full >= v_bus:
        most = int(v_bus // pack.chemistry.v_full)
        return system.Limit(
            "battery", "bus",
            f"{full}, above the {v_bus:g} V bus its boost holds: a boost cannot hold a bus under its source. "
            f"Fewer cells in series, {most} at most",
            guard.Level.fail,
        )  # fmt: skip
    return system.Limit(
        "battery", "bus",
        f"{full}, under the {v_bus:g} V bus; at its cut-off the boost steps up {v_bus / pack.v_cut:.3g} times",
        guard.Level.ok,
    )  # fmt: skip


def _taking(pack: packs.Pack) -> system.Limit:
    """What the cells take back at their coldest, half full."""
    takes = pack.accepts(0.5)
    at = f"at {pack.temperature:g} °C"
    words = (
        f"{at} the cells take no charge: power coming back, the sun's or a charger's, waits until they warm"
        if takes <= 0
        else f"{at} the cells take {takes:.3g} A"
    )
    return system.Limit("battery", "charging", words, guard.Level.ok)


def _pack_limits(pack: packs.Pack, unit: system.Unit, load: float) -> list[system.Limit]:
    out = [_giving(pack, load), _taking(pack)]
    if unit.boost is not None and unit.boost.kind == "boost":
        out.append(_under_bus(pack, unit.boost.v_bus))
    return out


def _battery(unit: system.Unit, u: dict) -> dict:
    """The pack as it stands, and each kind of cell in its place."""
    cold = _n(u, "cells_cold", "cold cells", -40, 40, "cells_cold")
    load = 1e3 * _n(u["load"], "kw", "load", 0, 1e5, "load")
    mine = replace(unit.pack, temperature=cold)
    options = []
    for key in CELLS:
        other = replace(mine, chemistry=packs.CHEMISTRIES[key])
        found = _judged(_pack_limits(other, unit, load))
        first = found["checks"][0]
        options.append({
            "id": key, "v": other.v_nominal, "kwh": other.energy / 3.6e6,
            "level": found["level"], "why": first["message"] if first["level"] != "ok" else "",
        })  # fmt: skip
    c = mine.chemistry
    return {
        "figures": {
            "v_nominal": mine.v_nominal, "v_full": mine.v_full, "v_cut": mine.v_cut, "kwh": mine.energy / 3.6e6,
            "milliohm": 1e3 * replace(mine, temperature=25.0).r(0.5), "cycles": c.cycles, "t_freeze": c.t_freeze,
        },
        **_judged(_pack_limits(mine, unit, load)),
        "options": options,
    }  # fmt: skip


def _string_limits(v_bus: float, solar: pv.Solar, extremes: pv.Extremes) -> list[system.Limit]:
    hottest = float(pv.cell_temperature(extremes.t_air_most, pv.G_STC, solar.array.module.sheet.noct))
    return [*pv.string_voltage(v_bus, solar, extremes.t_cell_least), pv.string_current(solar, hottest)]


def _array(unit: system.Unit, u: dict, ws: Workspace) -> dict | None:
    """The array as it stands, and each module in its place with the same strings."""
    s = u.get("solar")
    if not s:
        return None
    try:
        solar = solar_of(u, ws, unit)
    except Refusal as refused:
        return {"refused": str(refused), "level": "fail", "checks": [], "options": []}
    assert solar is not None and unit.boost is not None
    v_bus, a = unit.boost.v_bus, solar.array
    extremes = pv.Extremes(_n(s, "cold", "coldest morning's cells", -50, 25, "solar"),
                           _n(s, "hot", "hottest day's air", 0, 60, "solar"))  # fmt: skip
    options = []
    for key in MODULES:
        other = replace(solar, array=Array(example(key), a.series, a.strings))
        found = _judged(_string_limits(v_bus, other, extremes))
        first = found["checks"][0]
        options.append({
            "id": key, "v_oc_cold": other.array.v_oc_coldest(extremes.t_cell_least),
            "kw": a.series * a.strings * NAMED_W[key] / 1e3, "level": found["level"],
            "why": first["message"] if first["level"] != "ok" else "",
        })  # fmt: skip
    v_mp, i_mp, p_mp = a.mpp()
    _, day = _site_day(s)
    return {
        "figures": {
            "modules": a.series * a.strings, "kw": p_mp / 1e3, "v_mp": v_mp, "i_mp": i_mp, "v_oc": a.v_oc(),
            "v_oc_cold": a.v_oc_coldest(extremes.t_cell_least), "t_cold": extremes.t_cell_least,
        },
        **_judged([*_string_limits(v_bus, solar, extremes), pv.window(v_bus, solar, day)]),
        "options": options,
    }  # fmt: skip


def sources(data: dict, ws: Workspace) -> dict:
    unit, u = unit_of(data, ws)
    return {"pack": _battery(unit, u), "solar": _array(unit, u, ws)}
