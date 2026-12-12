"""The searches over steady cases: the most load held, power coming back, running while charging.
Each edge is found on a fixed grid, the same for a design whatever was asked before (edge.py)."""

from __future__ import annotations

from dataclasses import dataclass, replace

from motionsim import guard
from motionsim.power.system.charging import (
    charge_ac,
)
from motionsim.power.system.edge import N, edge, grid
from motionsim.power.system.model import (
    Case,
    Limit,
    Unit,
)
from motionsim.power.system.steady import (
    run,
)


def held(unit: Unit, case: Case) -> tuple[float, Limit | None]:
    """The most load the unit holds, W, at a power factor and a case, and the limit it meets
    just past it (None where it holds three times its rating)."""
    top = 3.0 * unit.rated_va * case.power_factor

    def passes(p: float) -> bool:
        return run(unit, p, case).first is None

    k, value = edge(top, passes, ("held", case))
    if k == N:
        return top, None
    return value(k), run(unit, value(k + 1), case).first


def held_at_least(unit: Unit, case: Case, p: float) -> tuple[float, Limit | None]:
    """Whether the unit holds p W at a case, as `held` finds it, by one run: the first point of
    held's grid at or above p (held only ever says a point of its grid). Gives that point and
    no limit where it holds there, else the point below it and the limit met; a figure on the
    right side of p, not the most held. For judging a way, where only the side matters."""
    top = 3.0 * unit.rated_va * case.power_factor
    if p > top:
        return held(unit, case)
    value, lo, hi = grid(top), 0, N
    while hi - lo > 1:  # the first point at or above p: arithmetic on the grid, no run
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if value(mid) < p else (lo, mid)
    k = hi if value(lo) < p else lo
    first = run(unit, value(k), case).first
    return (value(k), None) if first is None else (value(max(k - 1, 0)), first)


@dataclass
class Back:
    p_back: float  # W the loads give
    p_pack: float  # W that reaches the pack
    taken: float  # W the pack takes, full and at the cells' temperature
    limit: Limit | None


def back(unit: Unit, p_back: float, t_cells: float, t_air: float) -> Back:
    """Power coming back from the loads, through the inverter and the boost, into a full pack."""
    r = run(unit, -abs(p_back), Case(1.0, 1.0, t_cells, t_air))
    pack = replace(unit.pack, temperature=t_cells)
    reaching = -r.p_pack
    taken = pack.accepts(1.0) * pack.ocv(1.0)
    limit = r.first
    if limit is None and reaching > taken:
        cold = t_cells <= pack.chemistry.t_freeze
        why = f"at {t_cells:g} °C it takes none" if cold else f"full it takes {taken / 1e3:.3g} kW"
        limit = Limit(
            "battery", "power back",
            f"the loads give back {abs(p_back) / 1e3:.3g} kW and {reaching / 1e3:.3g} kW of it reaches the pack: {why}, "
            "and the unit stops to protect it, unless a resistor on the bus takes the rest",
            guard.Level.fail if pack.absorber is None else guard.Level.ok,
        )  # fmt: skip
    return Back(abs(p_back), reaching, taken, limit)


# --- Running while charging ------------------------------------------------------------------


@dataclass
class Plugged:
    """The unit running a load while its chargers fill the pack from the AC point."""

    p_into: float  # W the chargers give the pack
    p_pack: float  # W the load takes from it
    hours: float | None  # how long one charge then runs the load; None where the chargers keep up
    endless: float  # W, the most load the chargers keep up with


def plugged(unit: Unit, p_load: float, power_factor: float, t_cells: float, t_air: float) -> Plugged | None:
    """Running while charging: what the chargers give the pack is taken off what the load draws
    from it, so one charge lasts longer, or for ever below the load they keep up with."""
    ac = charge_ac(unit, t_cells, t_air)
    if ac is None or ac.p_pack <= 0:
        return None
    case = Case(power_factor, 0.5, t_cells, t_air)
    r = run(unit, p_load, case)
    net = r.p_pack - ac.p_pack
    top = p_load if net > 0 else 3.0 * unit.rated_va * power_factor

    def below(p: float) -> bool:
        # A load the unit cannot run is never one the chargers keep up with.
        ran = run(unit, p, case)
        return ran.first is None and ran.p_pack <= ac.p_pack

    k, value = edge(top, below, ("plugged", power_factor, t_cells, t_air, net > 0))
    low = value(k)
    return Plugged(ac.p_pack, r.p_pack, unit.pack.energy / net / 3600.0 if net > 0 else None, low)
