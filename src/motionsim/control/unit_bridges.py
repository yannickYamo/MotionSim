"""A unit's stages made of bridges, with their control through time (bridge_loops.py): its bus
stage taken as a dual active bridge or a CLLC, a charger's isolated stage, and the 12 V supply.

Each is tuned on the stage as the unit builds it (power.system): its leakage or its tank, its
turns, its frequency, its number of bridges, and the capacitance it holds; and each is run
through its hardest moments:
- the bus stage: a step to the full load from a nearly empty pack, cold (as the boost's is);
- a charger: a charge started from a nearly empty pack (its constant current), and a charge
  started where its pack is near full (the change from the constant current to the constant
  voltage);
- the 12 V supply: a step of its load from a quarter to the whole of it.

What is taken: a stage's efficiency is its own at the point it is built for, where it can be
worked out there (else none is lost); the converter gives at most half again the rated
current, as the boost's controller is let give; a charger's constant current is what gives
its most at the pack's full voltage, within what the pack takes; its output capacitor holds
its ripple to a hundredth of the pack's voltage.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from motionsim.control import bridge_loops as bl
from motionsim.control.power_loops import Draw
from motionsim.control.stand_in import making
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.pack import LOW, Pack
from motionsim.power import cllc, dcdc
from motionsim.power.system import beside_dcdc, capacitors, charging, steady
from motionsim.power.system.model import TWELVE, Unit

# The converter gives at most this many times the rated power's current.
OVER = 1.5
# The 12 V supply's load steps from this share of its own to the whole.
AUX_FROM = 0.25
Gains = bl.DabGains | bl.CllcGains


def _bus_link(unit: Unit) -> bl.DabLink | bl.CllcLink:
    """The unit's bus stage of bridges as its control sees it: each bridge as the beside search
    builds it (beside_dcdc), at the rated power from a nearly empty pack."""
    b = unit.boost
    assert b is not None and b.bridged
    count = beside_dcdc.bridges_of(unit)
    low = unit.pack.ocv(LOW)
    asked = beside_dcdc._asked(
        beside_dcdc._unit_stage(unit, low, unit.rated_va, capacitors.T_BUILT), b.kind, b.part, count, b.part.f_sw
    )
    assert asked.turns is not None and asked.f_sw is not None and asked.built is not None
    try:
        eta = beside_dcdc.bus_bridge(unit, low, unit.rated_va, capacitors.T_BUILT).efficiency
    except (Refusal, ThermalRunaway):
        eta = 1.0
    if b.kind == "dab":
        assert asked.inductance is not None
        return bl.DabLink(asked.inductance, asked.turns, asked.f_sw, count, eta)
    tank = cllc.proposed(asked.turns * b.v_bus, asked.built.power, asked.f_sw)
    return bl.CllcLink(tank, asked.turns, unit.rated_va, _series(eta, b.v_bus, unit.rated_va), count)


# Where a stage's efficiency is not known, it is taken to lose this share.
LOST = 0.01


def _series(efficiency: float, v: float, power: float) -> float:
    """Ω on side b at v that loses what the stage loses passing `power` W."""
    lost = 1.0 - efficiency if efficiency < 1.0 else LOST
    return lost * v * v / power


def bus_stage(unit: Unit, t_cold: float = 0.0) -> tuple[Gains, bl.DabLink | bl.CllcLink, bl.Ends]:
    """The unit's bus stage made of bridges (Boost.kind "dab" or "cllc") as its control is tuned
    for a nearly empty pack at t_cold °C: its gains, its link and what it stands between."""
    b = unit.boost
    if b is None or not b.bridged:
        raise Refusal("the unit's bus stage is a boost: its run is the boost's (power_loops.bus_through)")
    pack = replace(unit.pack, temperature=t_cold)
    v_low = pack.ocv(LOW)
    i_converter = OVER * unit.rated_va / v_low
    gives = i_converter if pack.i_discharge is None else min(i_converter, pack.i_discharge)
    limits = bl.Limits(gives, min(i_converter, pack.accepts(LOW)), "a")
    ends = bl.Ends(v_low, pack.r(LOW), capacitors.bus_capacitance(unit))
    link = _bus_link(unit)
    if isinstance(link, bl.DabLink):
        return bl.dab_tuned(link, ends, b.v_bus, limits), link, ends
    return bl.cllc_tuned(link, ends, b.v_bus, limits), link, ends


def bus_run(unit: Unit, full: float, t_cold: float = 0.0, record: int = 0) -> tuple[Gains, bl.Held]:
    """The unit's bus stage made of bridges (Boost.kind "dab" or "cllc") holding its bus through
    a step to `full` W from a nearly empty pack at t_cold °C: its gains and the run. record: how
    many of the controller's samples to keep for the C's replay."""
    g, link, ends = bus_stage(unit, t_cold)
    draw = Draw(np.array([0.0, 0.01, 0.06]), np.array([0.0, full, full]))
    with making("bus"):
        if isinstance(link, bl.DabLink):
            assert isinstance(g, bl.DabGains)
            return g, bl.dab_through(g, link, ends, draw, measured="a", record=record)
        assert isinstance(g, bl.CllcGains)
        return g, bl.cllc_through(g, link, ends, draw, measured="a", record=record)


def _near_full(pack: Pack, v_cv: float, i_cc: float) -> float:
    """The charge at which the pack's open voltage stands half its resistance's drop at the
    constant current under the constant voltage: where a charge changes from one to the other."""
    low, high = LOW, 1.0
    for _ in range(50):
        mid = 0.5 * (low + high)
        low, high = (mid, high) if pack.ocv(mid) + 0.5 * pack.r(mid) * i_cc < v_cv else (low, mid)
    return low


def charger_stage(
    unit: Unit, near_full: bool = False, t_cells: float = 25.0
) -> tuple[Gains, bl.DabLink | bl.CllcLink, bl.Ends]:
    """One charger's isolated stage (Chargers.kind) as its control is tuned to charge the pack
    from its link, as charging builds it, from a nearly empty pack or (near_full) from where the
    constant current gives way to the constant voltage: its gains, its link and its ends."""
    c = unit.chargers
    found = charging.charge_ac(unit, t_cells, capacitors.T_BUILT) if c is not None else None
    if c is None or found is None or found.bridge is None:
        raise Refusal("the unit has no chargers that charge its pack here")
    b, pack = found.bridge, replace(unit.pack, temperature=t_cells)
    v_cv = pack.v_full
    i_cc = c.each / v_cv
    soc = _near_full(pack, v_cv, i_cc) if near_full else LOW
    i_cc = min(i_cc, pack.accepts(soc))
    if i_cc <= 0:
        raise Refusal("the pack takes no charge at this temperature")
    turns = b.magnetic.turns or b.v_a / b.v_b
    f = b.tank.f_res if b.tank is not None else b.f_sw
    ends = bl.Ends(b.v_a, 0.0, capacitors._for_ripple(b.cap_b, 2.0 * f, b.v_b), pack.ocv(soc), pack.r(soc))
    limits = bl.Limits(i_cc, 0.0, "b")
    if b.tank is not None:
        link = bl.CllcLink(b.tank, turns, c.each, _series(b.efficiency, b.v_b, c.each))
        return bl.cllc_tuned(link, ends, v_cv, limits), link, ends
    dab = bl.DabLink(b.magnetic.henry, turns, f, 1, b.efficiency)
    return bl.dab_tuned(dab, ends, v_cv, limits), dab, ends


def charger_run(unit: Unit, near_full: bool = False, t_cells: float = 25.0, record: int = 0) -> tuple[Gains, bl.Held]:
    """One charger's isolated stage (Chargers.kind) charging the pack from its link, as charging
    builds it: a charge started from a nearly empty pack, or (near_full) one started where the
    constant current gives way to the constant voltage. Its gains and the run over 30 ms."""
    g, link, ends = charger_stage(unit, near_full, t_cells)
    draw = Draw(np.array([0.0, 0.03]), np.array([0.0, 0.0]))
    with making("charger"):
        if isinstance(link, bl.CllcLink):
            assert isinstance(g, bl.CllcGains)
            return g, bl.cllc_through(g, link, ends, draw, measured="b", record=record)
        assert isinstance(g, bl.DabGains)
        return g, bl.dab_through(g, link, ends, draw, measured="b", record=record)


def aux_stage(unit: Unit) -> tuple[bl.DabGains, bl.DabLink, bl.Ends]:
    """The unit's 12 V supply as its control is tuned to hold its 12 V side from the bus: its
    gains, its link and its ends (side a at the bus as the 12 V supply is sized for)."""
    a = unit.aux
    if a is None:
        raise Refusal("the unit has no 12 V supply")
    sized = steady._aux_sized(unit)
    f = a.part.f_sw or dcdc.default_frequency(a.part.device, "dab")
    henry = a.inductance or dcdc.solve_leakage(sized, sized, a.watts, f)
    built = steady._twelve_built(unit) or a.watts / TWELVE
    try:
        eta = steady._aux(a, sized, 40.0, sized, steady._bus_most(unit)).efficiency
    except (Refusal, ThermalRunaway):
        eta = 1.0
    # The 12 V bank as the unit builds it: the fewest cans that hold its ripple and carry its current.
    farad = capacitors._up(capacitors._for_ripple(built, 2.0 * f, TWELVE))
    bank = capacitors._built(round(TWELVE, 1), farad, (capacitors._up(built), 0.0), False)
    ends = bl.Ends(sized, 0.0, bank.c)
    limits = bl.Limits(OVER * a.watts / TWELVE, 0.0, "b")
    link = bl.DabLink(henry, sized / TWELVE, f, 1, eta)
    return bl.dab_tuned(link, ends, TWELVE, limits), link, ends


def aux_draw(unit: Unit) -> Draw:
    """What the 12 V side draws through its run: a step from a quarter to the whole of its load."""
    assert unit.aux is not None
    w = unit.aux.watts
    return Draw(np.array([0.0, 0.005, 0.03]), np.array([AUX_FROM * w, w, w]))


def aux_run(unit: Unit, record: int = 0) -> tuple[bl.DabGains, bl.Held]:
    """The unit's 12 V supply holding its 12 V side from the bus through a step of its load from
    a quarter to the whole of it: its gains and the run."""
    g, link, ends = aux_stage(unit)
    with making("aux"):
        return g, bl.dab_through(g, link, ends, aux_draw(unit), measured="b", record=record)


def figures(run: bl.Held) -> dict[str, float | bool | None]:
    """A run's figures as the page takes them."""
    return {
        "v_ref": run.v_ref, "v_min": run.v_min, "v_max": run.v_max, "dip": run.dip, "settle": run.settle,
        "i_peak": run.i_peak, "i_final": run.i_final, "i_settle": run.i_settle, "collapsed": run.collapsed,
        "limited": bool(run.limited.any()),
    }  # fmt: skip
