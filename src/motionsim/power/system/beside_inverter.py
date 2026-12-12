"""The unit's inverter at the load it runs, beside other ways of making its output: the same
legs at half and at twice their switching frequency, and the other kinds of legs (two-level,
T-type, NPC) at the same frequency behind their own filter."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from motionsim import guard
from motionsim.device.schema import ChipKind
from motionsim.engine.mosfet import MissingGateDrive
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power import ac_out, three_level
from motionsim.power.passives import Built
from motionsim.power.system import capacitors
from motionsim.power.system.model import Limit, Part, Running, Unit
from motionsim.power.system.steady import (
    BESIDE_F,
    ROOM,
    _bus_sized,
    _invert,
    level_checks,
    stage_checks,
    wound_checks,
)
from motionsim.text import written

# A way that cannot be made with a part: the search goes on to the next.
CANNOT = (Refusal, ThermalRunaway, MissingGateDrive)
# Pairs of outer and inner parts tried for a T-type leg, at most: the likeliest first.
MOST_PAIRS = 12


@dataclass(frozen=True)
class _Found:
    """One way of making the output, solved: what it loses, the filter it stands behind, its
    parts and whether every check on them passes."""

    f_sw: float
    p_switches: float
    p_wound: float
    volume: float  # m³, the filter's inductors and capacitors
    henry: float
    part: str
    switches: int
    diodes: int
    passes: bool
    v_neutral: float | None = None  # V peak to peak on each half of the bus as built, on three levels
    kind: str = "two"  # the legs: "two", "t_type" or "npc"
    outer: str = ""  # the outer part's name, and the inner one's (a T-type's may differ)
    inner: str = ""

    @property
    def loss(self) -> float:
        return self.p_switches + self.p_wound


def _filter_volume(unit: Unit, r: Running, inv: ac_out.AcOut) -> float:
    """The room the filter's inductors and its three capacitors take, m³."""
    return sum(w.volume for w in inv.wound) + capacitors._filter(unit, replace(r, inverter=inv)).volume


def _two_level(unit: Unit, r: Running, inv: ac_out.AcOut) -> _Found:
    part = unit.inverter
    limits: list[Limit] = []
    stage_checks("inverter", part.device, inv.op, inv.stage, limits)
    wound_checks("inverter", inv.wound, limits)
    return _Found(
        inv.op.f_sw, inv.stage.p_inverter, inv.p_wound, _filter_volume(unit, r, inv), inv.filter.henry,
        part.device.part_number, 6 * part.parallel, 0, all(x.level != guard.Level.fail for x in limits),
        outer=part.device.part_number,
    )  # fmt: skip


def _three_level(unit: Unit, r: Running, kind: str, parts: tuple[Part, Part]) -> _Found:
    """The output on three-level legs with these outer and inner parts (an NPC's are one), on
    the outer part's heatsink, behind the filter sized for three levels."""
    two = r.inverter
    assert two is not None
    outer, inner = parts
    op = outer.at_air(r.t_air)
    leg = three_level.Leg(kind, outer.device, inner.device, None if inner is outer else inner.at_air(r.t_air))
    f_sw, v_sized = two.op.f_sw, _bus_sized(unit)
    out = three_level.solve_out(
        three_level.OutOp(
            leg, unit.output, r.p_load, op, two.v_bus, r.power_factor, unit.rated_va, f_sw,
            three_level.sized_filter(unit.output, unit.rated_va, v_sized, f_sw),
            Built(unit.rated_va, v_sized, ROOM, True, t_now=op.t_sink if op.rth_sink is not None else None),
            capacitors.bus_capacitance(unit),
        )
    )  # fmt: skip
    limits: list[Limit] = []
    for device, at, result in out.stage.stages:
        stage_checks("inverter", device, at, result, limits)
    wound_checks("inverter", out.wound, limits)
    # The filter's capacitors carry the ripple of half the bus through this inductance: the
    # same as a two-level filter of twice the inductance leaves them, which is how they are asked.
    stand_in = replace(two, filter=ac_out.Filter(2 * out.filter.henry, out.filter.farad, True), levels=None)
    volume = sum(w.volume for w in out.wound) + capacitors._filter(unit, replace(r, inverter=stand_in)).volume
    switches, diodes = _counted(kind, outer, inner)
    names = dict.fromkeys(d.part_number for d, _, _ in out.stage.stages)
    return _Found(
        f_sw, out.stage.p_switches, out.p_wound, volume, out.filter.henry, " and ".join(names), switches, diodes,
        all(x.level != guard.Level.fail for x in limits), out.stage.neutral.v_ripple,
        kind, outer.device.part_number, inner.device.part_number,
    )  # fmt: skip


def _counted(kind: str, outer: Part, inner: Part) -> tuple[int, int]:
    """The switches and the diodes of three-level legs, devices in parallel each counted: an
    NPC of field-effect parts has six more switches for its clamps, of IGBTs six diodes."""
    clamps = kind == "npc"
    fets = outer.device.switch.kind is ChipKind.mosfet
    switches = 6 * outer.parallel + 6 * inner.parallel + (6 * outer.parallel if clamps and fets else 0)
    return switches, 6 * outer.parallel if clamps and not fets else 0


def _as_built(unit: Unit, r: Running) -> _Found:
    """The unit's own three-level legs as the run found them."""
    inv = r.inverter
    assert inv is not None and inv.levels is not None
    limits: list[Limit] = []
    level_checks(inv.levels, limits)
    wound_checks("inverter", inv.wound, limits)
    names = dict.fromkeys(d.part_number for d, _, _ in inv.levels.stages)
    switches, diodes = _counted(unit.legs, unit.inverter, unit.inner or unit.inverter)
    return _Found(
        inv.op.f_sw, inv.levels.p_switches, inv.p_wound, _filter_volume(unit, r, inv), inv.filter.henry,
        " and ".join(names), switches, diodes, all(x.level != guard.Level.fail for x in limits),
        inv.levels.neutral.v_ripple, unit.legs, unit.inverter.device.part_number,
        (unit.inner or unit.inverter).device.part_number,
    )  # fmt: skip


def _tried(unit: Unit, r: Running, kind: str, parts: tuple[Part, Part]) -> _Found | None:
    try:
        return _three_level(unit, r, kind, parts)
    except CANNOT:
        return None


def _best(unit: Unit, r: Running, kind: str, candidates: list[Part]) -> _Found | None:
    """The three-level legs on the candidate parts that pass with the least loss. An NPC's
    parts are one candidate throughout. A T-type's outer parts are ranked first, each with
    itself inside; then every inner part is tried with the best outer one, and with the next
    where none passes: the two kinds of position lose nearly apart, joined only by the heatsink."""
    assert r.inverter is not None
    v_bus = r.inverter.op.v_top
    if kind == "npc":
        pairs = [(p, p) for p in candidates]
    else:
        outers = [p for p in candidates if float(p.device.ratings.v_max) >= v_bus]
        alone = [(_tried(unit, r, kind, (p, p)), p) for p in outers]
        ranked = sorted(((f.p_switches, k, p) for k, (f, p) in enumerate(alone) if f is not None), key=lambda x: x[:2])
        pairs = [(p, q) for _, _, p in ranked for q in candidates][:MOST_PAIRS]
    passing: list[_Found] = []
    for k, pair in enumerate(pairs):
        if kind == "t_type" and passing and pair[0] is not pairs[k - 1][0]:
            break  # the best outer part passed with an inner one: the next outer part is not tried
        found = _tried(unit, r, kind, pair)
        if found is not None and found.passes:
            passing.append(found)
    return min(passing, key=lambda f: f.loss, default=None)


def _khz(f: float) -> str:
    return f"{written(f / 1e3, 3)} kHz"


def _point(name: str, found: _Found, said: str, taken: bool = False) -> dict:
    # The filter's three inductors and three capacitors are every way's.
    return {
        "name": name, "f_sw": found.f_sw, "loss": found.loss, "volume": found.volume, "taken": taken,
        "parts": found.switches + found.diodes + 6, "part": found.part, "said": said,
        "kind": found.kind, "outer": found.outer, "inner": found.inner,
    }  # fmt: skip


def _said_levels(name: str, found: _Found, taken: _Found, taken_name: str = "two levels") -> str:
    """A three-level way in a sentence: what its switches lose against the legs taken, and what
    its neutral current does to the halves of the bus as built, whose room is not counted."""
    swing = "" if found.v_neutral is None else (
        f"; its neutral current swings each half of the bus as built by {written(found.v_neutral, 2)} V"
    )  # fmt: skip
    return (
        f"{name} legs at {_khz(found.f_sw)} on the {found.part}, each edge half the bus: "
        f"{written(found.p_switches, 3)} W in the switches against {written(taken.p_switches, 3)} W on {taken_name}, "
        f"behind {written(found.henry * 1e6, 3)} µH a phase against {written(taken.henry * 1e6, 3)} µH{swing}."
    )


def inverter_beside(unit: Unit, r: Running, candidates: list[Part]) -> list[dict]:
    """The unit's inverter at the load it runs, beside other ways of making the same output:
    the two-level legs as built, the same at half and at twice their switching frequency (the
    filter proposed again for each), and T-type and NPC legs at the same frequency behind
    their smaller filter, each on the candidate parts that pass their checks with the least
    loss. Each with what it loses in its switches and its filter's inductors, the room the
    filter's inductors and capacitors take, how many switches, diodes, inductors and capacitors
    it has (devices in parallel each counted), its part and a sentence. A way that cannot be
    made here, or that no candidate passes on, is left out."""
    inv = r.inverter
    if inv is None:
        return []
    if inv.levels is not None:
        return _levels_beside(unit, r, candidates)
    taken = _two_level(unit, r, inv)
    points = [
        _point(
            "two-level", taken,
            f"The inverter as built: two levels at {_khz(taken.f_sw)} behind "
            f"{written(taken.henry * 1e6, 3)} µH a phase.", True,
        )
    ]  # fmt: skip
    for times in BESIDE_F:
        other = replace(unit, inverter=replace(unit.inverter, f_sw=times * taken.f_sw))
        try:
            found = _two_level(
                other, r, _invert(other, other.inverter.at_air(r.t_air), r.p_load, r.power_factor, inv.v_bus)
            )
        except CANNOT:
            continue
        way = "half" if times < 1 else "twice" if math.isclose(times, 2.0) else f"{times:g} times"
        said = (
            f"The same legs at {way} the frequency, {_khz(found.f_sw)}: {written(found.p_switches, 3)} W in the "
            f"switches, behind a filter proposed again at {written(found.henry * 1e6, 3)} µH a phase."
        )
        points.append(_point("two-level", found, said))
    for kind, name in three_level.KINDS.items():
        best = _best(unit, r, kind, candidates)
        if best is not None:
            points.append(_point(name, best, _said_levels(name, best, taken)))
    return points


def _levels_beside(unit: Unit, r: Running, candidates: list[Part]) -> list[dict]:
    """`inverter_beside` for a unit whose own legs are three-level: those as built, the same at
    half and at twice their frequency, two-level legs on the unit's part at the same frequency
    behind their own filter, and the other kind of three-level legs on the candidates."""
    inv = r.inverter
    assert inv is not None
    name, taken = three_level.KINDS[unit.legs], _as_built(unit, r)
    swing = (
        ""
        if taken.v_neutral is None
        else f"; its neutral current swings each half of the bus by {written(taken.v_neutral, 2)} V"
    )
    points = [_point(name, taken, f"The inverter as built: {name} legs at {_khz(taken.f_sw)} on the {taken.part} "
                                  f"behind {written(taken.henry * 1e6, 3)} µH a phase{swing}.", True)]  # fmt: skip
    for times in BESIDE_F:
        other = replace(unit, inverter=replace(unit.inverter, f_sw=times * taken.f_sw))
        try:
            ran = _invert(other, other.inverter.at_air(r.t_air), r.p_load, r.power_factor, inv.v_bus)
            found = _as_built(other, replace(r, inverter=ran))
        except CANNOT:
            continue
        way = "half" if times < 1 else "twice" if math.isclose(times, 2.0) else f"{times:g} times"
        said = (
            f"The same legs at {way} the frequency, {_khz(found.f_sw)}: {written(found.p_switches, 3)} W in the "
            f"switches, behind a filter proposed again at {written(found.henry * 1e6, 3)} µH a phase."
        )
        points.append(_point(name, found, said))
    two = replace(unit, legs="two", inner=None)
    found_two: _Found | None
    try:
        found_two = _two_level(two, r, _invert(two, two.inverter.at_air(r.t_air), r.p_load, r.power_factor, inv.v_bus))
    except CANNOT:
        found_two = None
    if found_two is not None and found_two.passes:
        said = (
            f"Two-level legs at {_khz(found_two.f_sw)} on the {found_two.part}, each edge the whole bus: "
            f"{written(found_two.p_switches, 3)} W in the switches against {written(taken.p_switches, 3)} W on {name} "
            f"legs, behind {written(found_two.henry * 1e6, 3)} µH a phase against {written(taken.henry * 1e6, 3)} µH."
        )
        points.append(_point("two-level", found_two, said))
    for kind, other_name in three_level.KINDS.items():
        best = None if kind == unit.legs else _best(unit, r, kind, candidates)
        if best is not None:
            points.append(_point(other_name, best, _said_levels(other_name, best, taken, f"{name} legs")))
    return points
