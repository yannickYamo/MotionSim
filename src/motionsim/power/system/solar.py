"""A unit's solar input: an array of modules, and the stage that holds it at its maximum power
point and passes what it gives to the unit's DC bus.

The stage is a boost: one leg and an inductor a phase, the array on its low side and the bus on
its high side. That assumes the array's voltage stays under the bus in every light and at every
cell temperature, with at least the stage's least duty between them; an array that can stand
above the bus feeds it through the stage's freewheeling path with nothing to hold it back, and
is refused here. A stage that also steps down (a buck-boost of four switches) is not worked out.

The stage is the engine's own (power.dcdc, its buck-boost passing power from side a, the array,
to side b, the bus): what its switches and its inductors lose, and what they reach, come from
there. Its inductors are sized once, for the array in full light at 25 °C, and built for a tenth
over that.

What the array gives is the single-diode model's (solar.array), every module alike and equally
lit. The tracker's part is one figure, the share of the maximum power it harvests: given, or
worked out over a day by stepping the tracker along the array's curve (solar.mppt).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from motionsim import guard
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.power import dcdc
from motionsim.power.passives import Built, Wound
from motionsim.power.system.model import Limit, Part
from motionsim.power.system.steady import stage_checks, wound_checks
from motionsim.solar import mppt
from motionsim.solar.array import Array
from motionsim.solar.module import G_STC, max_power
from motionsim.solar.sky import Day, cell_temperature

# The solar input, as its limits name it.
SOLAR = "solar"
# The stage's switches stand the bus, and the string's open-circuit voltage is held to the same
# share of their rating as the bus is (system.steady.stage_checks).
VOLTAGE_SHARE = 0.8
# A boost is seldom asked to step up more than this many times: past it the switch conducts
# nearly the whole period and the loss climbs.
MOST_STEP = 6.0
# Light under which the array gives too little for its voltage to matter, W/m².
LIT = 50.0
# What a tracker stepping around the maximum harvests of it over a clear day, where no figure is
# given and no day to work one out over.
USUAL_TRACKING = 0.99
TRACKERS: dict[str, mppt.Rule] = {
    "perturb_observe": mppt.perturb_observe,
    "incremental_conductance": mppt.incremental_conductance,
}
# A tracker's step, as a share of the array's open-circuit voltage, where none is given.
STEP_SHARE = 0.005


@dataclass(frozen=True)
class Solar:
    """A unit's solar input: the array, the tracking stage's switch, its phases and inductance
    (left out: sized for the array in full light), and its tracker: the rule, its step in volts
    (left out: half a percent of the open-circuit voltage) and the share of the maximum power
    it harvests (left out: worked out over the day by solar.mppt)."""

    array: Array
    part: Part
    phases: int = 1
    inductance: float | None = None
    tracker: str = "perturb_observe"
    step: float | None = None
    tracking: float | None = None


@dataclass(frozen=True)
class Light:
    """One moment's light on the array's plane, W/m², in an air temperature, °C. The cells'
    temperature is given or follows from the two by the module's NOCT; the tracker's share is
    given, else the solar input's own figure, else the usual one."""

    irradiance: float
    t_air: float
    t_cell: float | None = None
    tracking: float | None = None


@dataclass(frozen=True)
class Extremes:
    """The cells at their coldest (a clear winter morning, before the light warms them) and the
    air on the hottest day, °C. The cells are then at their hottest in full light, over the air
    by the module's NOCT."""

    t_cell_least: float = -10.0
    t_air_most: float = 40.0


# The extremes an array is judged at where none are given.
USUAL = Extremes()


@dataclass
class Harvest:
    """The solar input at one light: the array's maximum power point, what the tracker draws of
    it and what the stage passes to the bus."""

    irradiance: float
    t_cell: float
    v_mpp: float  # V across the array at its maximum power point
    i_mpp: float  # A
    p_mpp: float  # W, the most the array gives
    tracking: float  # of it, what the tracker draws
    p_bus: float = 0.0  # W passed to the bus, after the stage's loss
    stage: dcdc.DcDc | None = None  # the boost at this point; None in the dark or where it passes nothing
    limits: list[Limit] = field(default_factory=list)

    @property
    def p_array(self) -> float:
        """W drawn from the array."""
        return self.p_mpp * self.tracking

    @property
    def p_loss(self) -> float:
        """W lost in the stage, its switches and its inductors together."""
        return self.p_array - self.p_bus if self.stage is not None else 0.0

    @property
    def bridge(self) -> dcdc.Bridge | None:
        """The stage's switches: their loss and junction temperatures."""
        return self.stage.bridges[0] if self.stage is not None else None

    @property
    def wound(self) -> list[Wound]:
        """The stage's inductors at this point."""
        return self.stage.wound if self.stage is not None else []

    @property
    def first(self) -> Limit | None:
        fails = [x for x in self.limits if x.level is guard.Level.fail]
        return fails[0] if fails else None


def tracking(solar: Solar, day: Day | None = None, period: float = 1.0) -> float:
    """The share of the array's maximum power the tracker harvests: the figure given, else the
    tracker stepped every `period` seconds through the day's light (solar.mppt), else, with no
    day or a dark one, the usual figure."""
    if solar.tracking is not None:
        return solar.tracking
    if day is None:
        return USUAL_TRACKING
    step = solar.step or STEP_SHARE * solar.array.v_oc()
    share = mppt.tracking_efficiency(mppt.Tracker(TRACKERS[solar.tracker], step), solar.array, day, period)
    return USUAL_TRACKING if math.isnan(share) else share


def _f(solar: Solar) -> float:
    return solar.part.f_sw or dcdc.default_frequency(solar.part.device, "buck_boost")


def _henry(v_bus: float, solar: Solar) -> float:
    """Each phase's inductance: given, else sized as the unit's boost is, for the ripple at the
    array's maximum power point in full light at 25 °C."""
    if solar.inductance is not None:
        return solar.inductance
    v, i, _ = solar.array.mpp()
    share = max(1 - v / v_bus, 1 - dcdc.MOST_RATIO)
    return v * share / (_f(solar) * dcdc.RIPPLE * i / solar.phases)


def _stage(v_bus: float, solar: Solar, v_mpp: float, p_array: float, t_air: float) -> dcdc.DcDc:
    """The boost passing what the array gives. The engine is asked for a power at its output,
    so the output is found whose input is the array's: three passes settle it, the loss moving
    little with the power."""
    v_full, _, p_full = solar.array.mpp()
    side = dcdc.Side(solar.part.device, solar.part.at_air(t_air))
    built = Built(dcdc.BUILT_OVER * p_full, v_full, moving_air=True, t_now=t_air)
    henry = _henry(v_bus, solar)
    p_out = p_array
    for _ in range(3):
        res = dcdc.solve(
            dcdc.DcDcOp(
                "buck_boost", v_mpp, v_bus, p_out, side, f_sw=solar.part.f_sw, phases=solar.phases,
                inductance=henry, built=built,
            )
        )  # fmt: skip
        p_out = max(p_array - (res.p_in - res.power), 0.0)
    return res


def _above(v_bus: float, v_mpp: float, t_cell: float) -> Limit:
    top = dcdc.MOST_RATIO * v_bus
    return Limit(
        SOLAR, "bus",
        f"the array's maximum power point stands at {v_mpp:.0f} V with its cells at {t_cell:.0f} °C, and a boost "
        f"passes power only from under {top:.0f} V, {dcdc.MOST_RATIO:.0%} of the {v_bus:g} V bus: nothing is "
        "harvested there. Fewer modules in series in a string",
        guard.Level.fail,
    )  # fmt: skip


def harvest(v_bus: float, solar: Solar, light: Light) -> Harvest:
    """The solar input at one light, on a bus held at `v_bus`: the array's maximum power point
    at that light and cell temperature, the tracker's share of it, and what the boost passes to
    the bus after its own loss, with its junctions and its inductors as the engine gives them.
    A stage that cannot pass it says why as a failed limit, and passes nothing."""
    module = solar.array.module
    t_cell = light.t_cell
    if t_cell is None:
        t_cell = float(cell_temperature(light.t_air, light.irradiance, module.sheet.noct))
    share = light.tracking if light.tracking is not None else tracking(solar)
    if light.irradiance <= 0.0:
        return Harvest(light.irradiance, t_cell, 0.0, 0.0, 0.0, share)
    v, i, p = solar.array.mpp(light.irradiance, t_cell)
    out = Harvest(light.irradiance, t_cell, v, i, p, share)
    if not v < dcdc.MOST_RATIO * v_bus:
        out.limits.append(_above(v_bus, v, t_cell))
        return out
    try:
        out.stage = _stage(v_bus, solar, v, out.p_array, light.t_air)
    except Refusal as exc:
        out.limits.append(Limit(SOLAR, "bus", str(exc), guard.Level.fail))
        return out
    except ThermalRunaway:
        out.limits.append(
            Limit(SOLAR, "temperature", "the solar stage's switches run away thermally", guard.Level.fail)
        )
        return out
    out.p_bus = out.stage.power
    bridge = out.stage.bridges[0]
    stage_checks(SOLAR, solar.part.device, bridge.op, bridge.stage, out.limits)
    wound_checks(SOLAR, out.stage.wound, out.limits)
    return out


def _fewest(count: int, limit: float, each: float) -> str:
    """What to change where `count` alike come to more than `limit`: the most that stay under it."""
    most = int(limit // each)
    return f"{most} at most" if most >= 1 else f"none fits: one alone is {each:.0f}"


def string_voltage(v_bus: float, solar: Solar, t_cell_least: float) -> list[Limit]:
    """A string's open-circuit voltage with its cells at their coldest, in full light: against
    the stage's switches' voltage rating, and against the bus."""
    array, v_max = solar.array, solar.part.device.ratings.v_max
    v_oc = array.v_oc_coldest(t_cell_least)
    each = v_oc / array.series
    reads = f"a string of {array.series} stands at {v_oc:.0f} V open circuit with its cells at {t_cell_least:g} °C"
    if v_oc > v_max:
        fewer = _fewest(array.series, v_max, each)
        rating = Limit(
            SOLAR, "voltage", f"{reads}, above the switches' {v_max:g} V rating: fewer modules in series, {fewer}",
            guard.Level.fail,
        )  # fmt: skip
    elif v_oc > VOLTAGE_SHARE * v_max:
        fewer = _fewest(array.series, VOLTAGE_SHARE * v_max, each)
        rating = Limit(
            SOLAR, "voltage",
            f"{reads}, {v_oc / v_max:.0%} of the switches' {v_max:g} V rating; {VOLTAGE_SHARE:.0%} or less leaves "
            f"room for switching overshoot: fewer modules in series, {fewer}",
            guard.Level.caution,
        )  # fmt: skip
    else:
        rating = Limit(
            SOLAR, "voltage", f"{reads}, {v_oc / v_max:.0%} of the switches' {v_max:g} V rating", guard.Level.ok
        )
    if v_oc >= v_bus:
        fewer = _fewest(array.series, v_bus, each)
        bus = Limit(
            SOLAR, "bus",
            f"{reads}, above the {v_bus:g} V bus: a boost cannot hold an array that stands above its bus, which "
            f"then feeds the bus through the stage with nothing to hold it back. Fewer modules in series, {fewer}",
            guard.Level.fail,
        )  # fmt: skip
    else:
        bus = Limit(SOLAR, "bus", f"{reads}, under the {v_bus:g} V bus the boost steps up to", guard.Level.ok)
    return [rating, bus]


def string_current(solar: Solar, t_cell_most: float) -> Limit:
    """The array's short-circuit current with its cells at their hottest, in full light, against
    what the stage's switches carry for good: their rated current, every one in parallel and
    every phase together."""
    array, part = solar.array, solar.part
    carried = solar.phases * part.parallel * part.device.ratings.i_nominal
    i_sc = array.i_sc_hottest(t_cell_most)
    strings = f"{array.strings} strings in parallel give" if array.strings > 1 else "the one string gives"
    reads = f"{strings} {i_sc:.1f} A short-circuited with the cells at {t_cell_most:.0f} °C"
    if i_sc > carried:
        most = int(carried // (i_sc / array.strings))
        return Limit(
            SOLAR, "current",
            f"{reads}, over the {carried:g} A the stage's switches are rated to carry: fewer strings in parallel "
            f"({most} at most), or more phases",
            guard.Level.fail,
        )  # fmt: skip
    return Limit(SOLAR, "current", f"{reads}, within the {carried:g} A the stage's switches carry", guard.Level.ok)


def window(v_bus: float, solar: Solar, day: Day) -> Limit:
    """The array's maximum-power voltage through a day's light and cell temperatures, against
    what the boost steps up from: at most the bus less its least duty, and at least the bus
    over the most it is asked to step."""
    lit = day.irradiance >= LIT
    low_edge, top = v_bus / MOST_STEP, dcdc.MOST_RATIO * v_bus
    steps = f"the boost steps up to the {v_bus:g} V bus from {low_edge:.0f} to {top:.0f} V"
    if not lit.any():
        return Limit(SOLAR, "window", f"the day has no light to judge the array's voltage in; {steps}", guard.Level.ok)
    v_module, _ = max_power(solar.array.module.at(day.irradiance[lit], day.t_cell[lit]))
    low, high = solar.array.series * float(np.min(v_module)), solar.array.series * float(np.max(v_module))
    reads = f"through the day the array's maximum power point runs from {low:.0f} to {high:.0f} V"
    least = f"a duty of {1 - dcdc.MOST_RATIO:.0%} at the least"
    if high >= top:
        return Limit(
            SOLAR, "window",
            f"{reads}; {steps} ({least}), and over that it harvests nothing: fewer modules in series",
            guard.Level.fail,
        )  # fmt: skip
    if low < low_edge:
        return Limit(
            SOLAR, "window",
            f"{reads}; {steps}, and under that it steps more than {MOST_STEP:g} times: more modules in series, "
            "in fewer strings",
            guard.Level.caution,
        )  # fmt: skip
    return Limit(SOLAR, "window", f"{reads}; {steps} ({least})", guard.Level.ok)


def checks(v_bus: float, solar: Solar, extremes: Extremes = USUAL, day: Day | None = None) -> list[Limit]:
    """What the array is judged on against the stage and the bus, whatever the load: the
    string's voltage on the coldest morning, its current on the hottest day, the maximum-power
    voltage through a day (where one is given), and the stage's junction and inductors in full
    light on the hottest day."""
    hottest = float(cell_temperature(extremes.t_air_most, G_STC, solar.array.module.sheet.noct))
    out = string_voltage(v_bus, solar, extremes.t_cell_least)
    out.append(string_current(solar, hottest))
    if day is not None:
        out.append(window(v_bus, solar, day))
    if all(x.level is not guard.Level.fail for x in out):
        out += harvest(v_bus, solar, Light(G_STC, extremes.t_air_most, tracking=1.0)).limits
    order = {guard.Level.fail: 0, guard.Level.undecided: 1, guard.Level.caution: 2, guard.Level.ok: 3}
    return sorted(out, key=lambda x: order[x.level])
