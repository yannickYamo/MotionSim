"""A drive's battery: its cells, what they give and take, and what its BMS allows.

A pack is cells in series and parallel of one chemistry. Each cell's open-circuit voltage
follows its charge along the chemistry's curve, and behind it sits a resistance that grows as
the cells cool and as they empty. The terminal voltage under a drawn power P is the larger
root of

    v·(ocv − v) = P·R,    v = (ocv + √(ocv² − 4·P·R)) / 2,

and no power above ocv²/(4·R) can be drawn at all. The BMS cuts the pack off when a cell
falls below its cut-off voltage under load, when the current passes what it allows, and when
a charging current (a braking drive's returned energy) lifts a cell past its top voltage: so a
full pack takes only what its resistance holds under that voltage, and a freezing one none.

The figures a pack is not given are those common for its chemistry: the curve of each kind of
cell (a nickel-rich lithium-ion one, lithium iron phosphate, nickel manganese cobalt, nickel
cobalt aluminium, lithium titanate, sodium-ion), where it stops taking charge in the cold, and a
resistance that scales as one over the capacity (a cell of twice the ampere-hours has half the
resistance). Each is the textbook figure for its kind, not a product's.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from motionsim.guard import Check

# Charge, as a share of full, along which each curve is given.
SOC = (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0)


@dataclass(frozen=True)
class Chemistry:
    """What every cell of a kind shares."""

    said: str
    ocv: tuple[float, ...]  # V a cell, open circuit, at each charge of SOC
    v_nominal: float  # V a cell: what a pack's voltage is named by
    v_cut: float  # V a cell under load: where the BMS cuts the pack off
    v_over: float  # V a cell while charging: where the BMS cuts the pack off
    # Ω·Ah at 25 °C, a cell's DC resistance times its capacity, with the pack's connections.
    r_ah: float
    t_freeze: float = 0.0  # °C, below which the cells take no charge
    t_full_charge: float = 10.0  # °C, above which they take their full charging current
    cycles: float = 6000.0  # full cycles a cell of the kind is counted to last

    @property
    def v_full(self) -> float:
        return self.ocv[-1]


CHEMISTRIES = {
    "li-ion": Chemistry(
        "lithium-ion",
        (3.0, 3.3, 3.45, 3.55, 3.61, 3.66, 3.72, 3.80, 3.88, 3.97, 4.07, 4.13, 4.2),
        3.6,
        2.8,
        4.25,
        0.06,
        cycles=1500.0,
    ),
    "lfp": Chemistry(
        "lithium iron phosphate",
        (2.5, 3.0, 3.2, 3.25, 3.27, 3.28, 3.29, 3.30, 3.31, 3.32, 3.34, 3.36, 3.65),
        3.2,
        2.5,
        3.75,
        0.08,
    ),
    "nmc": Chemistry(
        "lithium nickel manganese cobalt",
        (3.0, 3.35, 3.45, 3.55, 3.61, 3.66, 3.72, 3.80, 3.89, 3.98, 4.08, 4.14, 4.2),
        3.7,
        2.8,
        4.25,
        0.05,
        cycles=2500.0,
    ),
    "nca": Chemistry(
        "lithium nickel cobalt aluminium",
        (2.7, 3.2, 3.38, 3.5, 3.57, 3.63, 3.69, 3.77, 3.86, 3.95, 4.05, 4.12, 4.2),
        3.6,
        2.5,
        4.25,
        0.07,
        cycles=1500.0,
    ),
    "lto": Chemistry(
        "lithium titanate",
        (1.7, 2.0, 2.1, 2.17, 2.21, 2.24, 2.27, 2.30, 2.34, 2.39, 2.46, 2.55, 2.7),
        2.3,
        1.5,
        2.85,
        0.03,
        t_freeze=-30.0,
        t_full_charge=-10.0,
        cycles=15000.0,
    ),
    "na-ion": Chemistry(
        "sodium-ion",
        (2.0, 2.45, 2.65, 2.85, 2.97, 3.05, 3.12, 3.20, 3.30, 3.42, 3.58, 3.72, 3.95),
        3.1,
        1.8,
        4.0,
        0.10,
        t_freeze=-20.0,
        t_full_charge=0.0,
        cycles=3000.0,
    ),
}

# K: how fast a cell's resistance rises as it cools, R ∝ exp(B·(1/T − 1/T25)): about twice at
# 0 °C, three times at −10 °C.
B_RESISTANCE = 2500.0
T25 = 298.15
LOW = 0.1  # the charge a pack is judged nearly empty at: the last tenth most products keep back


@dataclass(frozen=True)
class Pack:
    chemistry: Chemistry
    series: int
    capacity: float  # Ah, of the pack: every parallel string together
    temperature: float = 25.0  # °C, of the cells
    i_discharge: float | None = None  # A, the most the BMS lets the pack give
    i_charge: float | None = None  # A, the most it lets the pack take, warm and not near full
    resistance: float | None = None  # Ω at 25 °C, the whole pack's, where it is known
    # What takes braking energy the pack cannot: "resistor" (a braking resistor on the link),
    # "brakes" (the product's own brakes take the rest, as a car's do), or None (nothing).
    absorber: str | None = None

    @property
    def v_nominal(self) -> float:
        return self.series * self.chemistry.v_nominal

    @property
    def v_full(self) -> float:
        return self.series * self.chemistry.v_full

    @property
    def v_cut(self) -> float:
        return self.series * self.chemistry.v_cut

    @property
    def energy(self) -> float:
        """J the pack holds from full to the last tenth, at its open-circuit voltage."""
        grid = np.linspace(LOW, 1.0, 64)
        return float(np.mean([self.ocv(s) for s in grid]) * (1 - LOW) * self.capacity * 3600)

    def ocv(self, soc: float) -> float:
        return self.series * float(np.interp(soc, SOC, self.chemistry.ocv))

    def r(self, soc: float) -> float:
        """Ω, the pack's resistance at its temperature and this charge: higher nearly empty."""
        base = self.resistance if self.resistance is not None else self.chemistry.r_ah * self.series / self.capacity
        cold = math.exp(B_RESISTANCE * (1 / (self.temperature + 273.15) - 1 / T25))
        empty = 1 + 0.5 * max(0.0, 0.2 - soc) / 0.2
        return base * cold * empty

    def terminal(self, power: float, soc: float) -> float | None:
        """V at the terminals while the drive draws power (W; negative, returns it). None
        where no voltage gives that much power."""
        e, r = self.ocv(soc), self.r(soc)
        inside = e * e - 4 * power * r
        return None if inside < 0 else (e + math.sqrt(inside)) / 2

    def accepts(self, soc: float) -> float:
        """A, the charging current the cells take at this charge: what keeps them under their
        top voltage, within the BMS's limit, less as they cool and none freezing."""
        c = self.chemistry
        warm = min(1.0, max(0.0, (self.temperature - c.t_freeze) / (c.t_full_charge - c.t_freeze)))
        room = max(0.0, (self.series * c.v_over - self.ocv(soc)) / self.r(soc))
        if warm == 0:
            return 0.0
        return min(room, (math.inf if self.i_charge is None else self.i_charge) * warm)


@dataclass(frozen=True)
class Drawn:
    """What one motion asks of the pack."""

    peak_power: float  # W drawn at its most
    returned_power: float  # W given back at its most (positive), nought if it never brakes
    net_energy: float  # J drawn over the motion, what braking gave back taken off
    duration: float  # s
    v_low: float | None  # V at the terminals under the peak, nearly empty; None: it cannot give it
    i_low: float  # A at that instant; nought where it cannot be given
    i_full: float  # A returned at the most, into a full pack
    heat: float  # W lost in the cells, on average over the motion, half charged

    def runs(self, pack: Pack) -> float | None:
        """s on one charge, the motion repeated; None if it draws nothing on balance."""
        return None if self.net_energy <= 0 else pack.energy / self.net_energy * self.duration


def drawn(pack: Pack, powers: list[float], durations: list[float]) -> Drawn:
    """A motion's power at the link, step by step, as the pack sees it."""
    peak = max(powers)
    back = max(0.0, -min(powers))
    v_low = pack.terminal(peak, LOW) if peak > 0 else pack.ocv(LOW)
    half = 0.5
    heat = 0.0
    for p, dt in zip(powers, durations, strict=True):
        v = pack.terminal(p, half) or pack.ocv(half) / 2
        heat += (p / v) ** 2 * pack.r(half) * dt
    lasting = sum(durations)
    v_top = pack.terminal(-back, 1.0) or pack.v_full
    return Drawn(
        peak,
        back,
        sum(p * dt for p, dt in zip(powers, durations, strict=True)),
        lasting,
        v_low,
        0.0 if v_low is None else peak / v_low,
        back / v_top,
        heat / lasting if lasting else 0.0,
    )


def _peak_check(pack: Pack, d: Drawn, short_of: str | None) -> Check:
    """The pack held to the motion's peak, nearly empty: whether it gives it, inside its BMS's
    limits, and whether the motor still follows there."""
    from motionsim.guard import Check, Level
    from motionsim.text import scaled, written

    low = f"at {LOW:.0%} charge"
    if d.v_low is None:
        most = pack.ocv(LOW) ** 2 / (4 * pack.r(LOW))
        return Check(
            Level.fail,
            "battery",
            f"{low} the pack cannot give the {scaled(d.peak_power, 'W')} the motion peaks at: "
            f"{scaled(most, 'W')} is the most its resistance lets out",
        )
    if d.v_low < pack.v_cut:
        return Check(
            Level.fail,
            "battery",
            f"{low} the peak of {scaled(d.peak_power, 'W')} pulls the pack to {d.v_low:.1f} V, under the "
            f"{pack.v_cut:g} V its BMS cuts off at: more cells in parallel, or a lighter peak",
        )
    if pack.i_discharge is not None and d.i_low > pack.i_discharge:
        return Check(
            Level.fail,
            "battery",
            f"{low} the peak draws {written(d.i_low, 3)} A, past the {pack.i_discharge:g} A its BMS "
            "allows: it cuts the drive off",
        )
    if short_of is not None:
        return Check(
            Level.caution,
            "battery",
            f"{low} the pack sags to {d.v_low:.1f} V under the peak, and there the motor cannot follow "
            f"part of the motion: {short_of}",
        )
    drawn_at = "" if pack.i_discharge is None else f", {d.i_low / pack.i_discharge:.0%} of what its BMS allows"
    return Check(
        Level.ok,
        "battery",
        f"{low} the pack gives the peak of {scaled(d.peak_power, 'W')} at {d.v_low:.1f} V and "
        f"{written(d.i_low, 3)} A{drawn_at}, and the motor still follows the motion",
    )


def _braking_check(pack: Pack, d: Drawn) -> Check:
    """Braking into the pack full or cold: whether it takes all of it, and what takes the rest."""
    from motionsim.guard import Check, Level
    from motionsim.text import scaled, written

    came = f"braking returns up to {scaled(d.returned_power, 'W')}, {written(d.i_full, 3)} A"
    full = pack.accepts(1.0)
    frozen = pack.temperature <= pack.chemistry.t_freeze
    state = (
        f"at {pack.temperature:g} °C the cells take no charge"
        if frozen
        else (f"a full pack takes {written(full, 3)} A before a cell passes {pack.chemistry.v_over:g} V")
    )
    if d.i_full <= full:
        return Check(Level.ok, "battery", f"{came}; {state}, so it takes all of it")
    if pack.absorber == "resistor":
        return Check(
            Level.ok,
            "battery",
            f"{came}; {state}, and the braking resistor takes the rest, {scaled(d.returned_power, 'W')} at most",
        )
    if pack.absorber == "brakes":
        return Check(
            Level.ok,
            "battery",
            f"{came}; {state}, so the drive brakes into it only that far and the product's own brakes take the rest",
        )
    return Check(
        Level.caution,
        "battery",
        f"{came}; {state}, {'and its BMS cuts the pack off' if frozen else 'and more trips its BMS'}: "
        f"a braking resistor of "
        f"{scaled(d.returned_power, 'W')}, or braking held to what the pack takes",
    )


def _lasting_check(pack: Pack, d: Drawn, lasts: float) -> Check:
    """How long one charge runs the motion, and what the cells lose."""
    from motionsim.guard import Check, Level
    from motionsim.text import scaled

    heat = f"; the cells lose {scaled(d.heat, 'W')} on average" if d.heat > 0 else ""
    return Check(
        Level.ok,
        "battery",
        f"one charge, {scaled(pack.energy / 3600, 'Wh')} to {LOW:.0%}, runs the motion for {_hours(lasts)}{heat}",
    )


def checks(pack: Pack, d: Drawn, short_of: str | None = None) -> list:
    """The pack held to the motion: its peak nearly empty, the BMS's limits, braking into it
    full or cold, and how long it lasts. short_of: what the motor could not follow with the
    pack sagged under the peak, nearly empty, where it could not."""
    out = [_peak_check(pack, d, short_of)]
    if d.returned_power > 0:
        out.append(_braking_check(pack, d))
    lasts = d.runs(pack)
    if lasts is not None:
        out.append(_lasting_check(pack, d, lasts))
    return out


def _hours(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:.1f} h"
    if seconds >= 60:
        return f"{seconds / 60:.0f} min"
    return f"{seconds:.0f} s"


def from_figures(figures: dict, v_dc: float) -> Pack:
    """A pack from what the user gave: its chemistry and capacity at least, its cells in series
    from the supply voltage named as theirs."""
    chemistry = CHEMISTRIES[figures.get("chemistry") or "li-ion"]
    series = max(1, round(v_dc / chemistry.v_nominal))
    return Pack(
        chemistry,
        series,
        float(figures["capacity"]),
        float(figures.get("temperature", 25.0)),
        _maybe(figures.get("i_discharge")),
        _maybe(figures.get("i_charge")),
        _maybe(figures.get("resistance")),
        figures.get("absorber") or None,
    )


def _maybe(value: str | float | None) -> float | None:
    return None if value in (None, "") else float(value)
