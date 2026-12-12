"""An unbalanced load: one leg of the inverter carrying more than the others."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from motionsim import guard
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power.system.model import (
    Limit,
    Unit,
)
from motionsim.power.system.spells import (
    _peak,
)
from motionsim.power.system.steady import (
    _invert,
)

# --- An unbalanced load ----------------------------------------------------------------------


@dataclass
class Unbalanced:
    share: float  # how far the heaviest phase is above the average, 1.0 = twice it
    tj: float | None  # °C, the hottest junction, in the heaviest phase's leg
    tj_max: float
    t_sink: float | None  # °C, the heatsink under all three legs
    limit: Limit | None


def unbalanced(unit: Unit, p_load: float, power_factor: float, share: float, t_air: float) -> Unbalanced:
    """The inverter with its heaviest phase `share` above the average and the other two under
    it by half as much, so the three still carry the load. The heatsink takes the three legs'
    losses; the heaviest phase's leg is worked over that heatsink with its own current."""
    tj_max = unit.inverter.device.ratings.tj_max
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.terminal(p_load, 0.5) or unit.pack.ocv(0.5)
    op = unit.inverter.at_air(t_air)
    heavy, light = p_load * (1.0 + share), p_load * max(0.0, 1.0 - share / 2.0)

    def runaway(words: str) -> Unbalanced:
        return Unbalanced(share, None, tj_max, None, Limit("inverter", "temperature", words, guard.Level.fail))

    try:
        even = _invert(unit, op, p_load, power_factor, v_bus)
        if op.rth_sink is None or even.stage.t_sink is None:
            leg = _invert(unit, op, heavy, power_factor, v_bus)
            sink = even.stage.t_sink
        else:
            # The heatsink's rise follows the loss it takes: its resistance as the even load shows it.
            per_watt = (even.stage.t_sink - t_air) / even.stage.p_inverter
            sink = even.stage.t_sink
            for _ in range(20):
                held = replace(op, rth_sink=None, t_sink=sink)
                leg = _invert(unit, held, heavy, power_factor, v_bus)
                others = _invert(unit, held, light, power_factor, v_bus).stage.p_inverter if light > 0 else 0.0
                lost = (leg.stage.p_inverter + 2.0 * others) / 3.0
                new = t_air + per_watt * lost
                if abs(new - sink) < 0.05:
                    sink = new
                    break
                if new > tj_max + 200.0:
                    return runaway("the heaviest phase's leg runs away thermally with the heatsink under it")
                sink = new
    except Refusal as exc:
        return Unbalanced(share, None, tj_max, None, Limit("inverter", "bus", str(exc), guard.Level.fail))
    except ThermalRunaway:
        return runaway("the heaviest phase's leg runs away thermally")
    tj = _peak(leg.stage)
    limit = None
    if not math.isfinite(tj) or tj > tj_max:
        limit = Limit(
            "inverter",
            "temperature",
            f"the heaviest phase's leg peaks at {tj:.0f} °C, over its {tj_max:g} °C rating",
            guard.Level.fail,
        )
    return Unbalanced(share, tj, tj_max, sink, limit)
