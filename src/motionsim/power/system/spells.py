"""Heat over time: a load held for seconds to an hour, the heatsinks warming as it is held."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from motionsim import guard
from motionsim.device.schema import Device
from motionsim.engine.point import Result
from motionsim.power.system.edge import edge
from motionsim.power.system.model import (
    Case,
    Limit,
    Running,
    Unit,
)
from motionsim.power.system.searches import held
from motionsim.power.system.steady import (
    run,
)

# --- Heat over time --------------------------------------------------------------------------

# A forced-air heatsink reaches most of its rise in some minutes: its time constant, the rise
# to 63 % of what it settles at, where none is given. The junctions over it follow in seconds,
# and are taken as following at once, which errs hot.
SINK_TAU = 300.0
# How long a load is held for, s: a motor's start, a minute's surge, a working spell, an hour.
SPELLS = (10.0, 60.0, 600.0, 3600.0)
SPELL_STEPS = 8


def _hot_stages(unit: Unit, r: Running) -> Iterator[tuple[tuple, str, Device, Result]]:
    """Each stage's device and result at a run, under a key that knows it from one run to the
    next: the inverter (each kind of part of three-level legs), the boost, the 12 V supply."""
    if r.inverter is not None and r.inverter.levels is not None:
        for k, (device, _, result) in enumerate(r.inverter.levels.stages):
            yield ("inverter", k), "inverter", device, result
    elif r.inverter is not None:
        yield ("inverter", id(unit.inverter.device)), "inverter", unit.inverter.device, r.inverter.stage
    if r.boost is not None and unit.boost is not None:
        device = unit.boost.part.device
        for k, b in enumerate(r.boost.bridges if unit.boost.bridged else r.boost.bridges[:1]):
            yield ("boost", id(device), k), "boost", device, b.stage
    if r.aux is not None and unit.aux is not None:
        for b, part in zip(r.aux.bridges, (unit.aux.part, unit.aux.part_low), strict=True):
            yield ("12 V supply", id(part.device)), "12 V supply", part.device, b.stage


def _peak(result: Result) -> float:
    return max(result.tj_switch_peak, result.tj_diode_peak)


def _spell(unit: Unit, before: Running, r: Running, seconds: float, tau: float) -> Limit | None:
    """What a load held for a time meets first: a limit it meets at once (the pack, the bus, a
    voltage) or a junction over its rating as its heatsink warms from where the unit ran before."""
    instant = [x for x in r.limits if x.level is guard.Level.fail and x.topic != "temperature"]
    if instant:
        return instant[0]
    # A stage that ran away has no result to warm from: the run stops there, at once.
    unsolved = r.inverter is None or (unit.boost is not None and r.boost is None)
    unsolved = unsolved or (unit.aux is not None and r.aux is None)
    if unsolved and any(x.level is guard.Level.fail for x in r.limits):
        return r.first
    start = {key: res for key, _, _, res in _hot_stages(unit, before)}
    grown = 1.0 - math.exp(-seconds / tau)
    for key, name, device, res in _hot_stages(unit, r):
        was = start.get(key)
        if res.t_sink is None or was is None or was.t_sink is None:
            tj = _peak(res)
        else:
            sink = was.t_sink + (res.t_sink - was.t_sink) * grown
            tj = sink + _peak(res) - res.t_sink
        if not math.isfinite(tj) or tj > device.ratings.tj_max:
            return Limit(
                name, "temperature",
                f"its junction reaches {device.ratings.tj_max:g} °C, its rating, as its heatsink warms",
                guard.Level.fail,
            )  # fmt: skip
    return None


@dataclass
class Spell:
    seconds: float
    p: float  # W, the most held for that long
    limit: Limit | None  # what it meets just past it


def over_time(
    unit: Unit, case: Case, *, tau: float = SINK_TAU, spells: tuple[float, ...] = SPELLS,
    steady: tuple[float, Limit | None] | None = None,
) -> list[Spell]:  # fmt: skip
    """The most load held for each spell, from the unit running at its rating (or at the most it
    holds, if less) with its heatsinks settled there. `steady` is `held` at the same case, where
    it is already known."""
    most, steady_limit = steady or held(unit, case)
    rated = unit.rated_va * case.power_factor
    runs: dict[float, Running] = {}

    def at(p: float) -> Running:
        if p not in runs:
            runs[p] = run(unit, p, case)
        return runs[p]

    before = at(min(rated, most))
    high_bound = 3.0 * rated
    out: list[Spell] = []
    # The longer a load is held, the less it can be: each spell is sought under the one before.
    for seconds in sorted(spells):
        if seconds >= 10 * tau:  # its heatsinks have settled: what it holds for good
            out.append(Spell(seconds, most, steady_limit))
            continue
        # To within a 256th of the span, a fraction of a kilowatt, on a fixed grid (edge.py).

        def lasts(p: float, s: float = seconds) -> bool:
            return _spell(unit, before, at(p), s, tau) is None

        k, value = edge(high_bound, lasts, ("spell", seconds, case), bottom=most, steps=SPELL_STEPS)
        if k == 2**SPELL_STEPS:
            out.append(Spell(seconds, high_bound, None))
            continue
        low, high = value(k), value(k + 1)
        # A longer spell never holds more than a shorter one: the search's last step is not let say so.
        if out and low > out[-1].p:
            low = out[-1].p
        out.append(Spell(seconds, low, _spell(unit, before, at(high), seconds, tau)))
        high_bound = high
    return out
