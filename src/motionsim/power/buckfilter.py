"""A small buck's own passives and loop: its inductor, its output capacitors and how it is
compensated, proposed for the rail and judged at both ends of its input.

The inductor is a moulded one, sized for a ripple of three tenths of the load at the highest
input and kept from saturating up to the regulator's current limit. The output capacitors are
ceramic, enough for the ripple and for a step of half the load, counted at what they hold
under the rail's voltage. The loop is peak-current control with a ramp added to the sensed
current, closed at a tenth of the switching frequency by an integrator with a zero.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from motionsim import guard
from motionsim.power.magnetics import inductors

RIPPLE_SHARE = 0.3  # of the load, the inductor's ripple peak to peak at the highest input
I_LEAST = 0.2  # A: a lighter rail's inductor is sized as for this, and runs discontinuous
LIMIT_ROOM = 1.5  # times the load, the current limit the inductor must not saturate under
LOSS_SHARE = 0.04  # of the rail's power, what its inductor may lose before a larger one is taken
LOSS_FLOOR = 0.05  # W, under which a larger inductor is not worth its room
V_RIPPLE = 0.01  # of the rail, its ripple peak to peak
V_STEP = 0.03  # of the rail, what a load step may move it
STEP_SHARE = 0.5  # of the load, the step it is sized for
CROSSOVER = 0.1  # of the switching frequency, where the loop is closed
ZERO = 0.2  # of the crossover, the compensator's zero
MARGIN_LEAST = 45.0  # degrees of phase margin
Q_MOST = 1.0  # of the current loop's resonance at half the switching frequency, held by the ramp
CERAMIC_HOLDS = 0.6  # of its marked capacitance, a ceramic at half its rated voltage
CERAMIC_ESR = 5e-3  # Ω
CERAMIC_CLASSES = (6.3, 10.0, 16.0, 25.0, 50.0, 100.0)  # V
CERAMIC_ROOM = 6.0e-7  # m³ for each farad and volt squared: 22 µF at 25 V in 3.2 × 1.6 × 1.6 mm
E6 = (1.0, 1.5, 2.2, 3.3, 4.7, 6.8)


@dataclass(frozen=True)
class Ask:
    """What a buck's passives are proposed for."""

    v_in: tuple[float, float]  # V, its input's range
    v_out: float
    i_out: float
    f_sw: float
    t_air: float
    henry: float | None = None  # H, an inductor entered: taken as given, and judged
    farad: float | None = None  # F as marked, output capacitors entered


@dataclass
class Filter:
    """A buck's inductor, output capacitors and loop, with what they lose and take."""

    inductor: inductors.Design
    henry: float
    farad: float  # F as marked
    v_rated: float  # V the capacitors are rated for
    ripple: float  # V peak to peak at the worst input
    step: float  # V a step of half the load moves the rail
    crossover: float  # Hz
    margin: float  # degrees, the least over the input's range
    ramp: float  # the ramp added, of the inductor's falling slope
    loss: tuple[float, float]  # W in the inductor at the lowest and the highest input
    volume: float  # m³, inductor and capacitors
    checks: list[guard.Check] = field(default_factory=list)


def e6(x: float) -> float:
    """The E6 value at or above x."""
    decade = 10 ** math.floor(math.log10(x))
    return next((m * decade for m in E6 if m * decade >= x * (1 - 1e-9)), 10 * decade)


def _duty(a: Ask, v: float, henry: float, peak_room: float = 1.0) -> inductors.Duty:
    d = min(a.v_out / v, 1.0)
    ripple = a.v_out * (1 - d) / (henry * a.f_sw)
    # A rail lighter than its ripple runs discontinuous: its current is then all ripple.
    rms = math.hypot(a.i_out, ripple / math.sqrt(12))
    return inductors.Duty(henry, peak_room * a.i_out + ripple / 2, rms, ripple, a.f_sw, a.t_air, d)


def ramp_for(d_max: float) -> float:
    """The ramp, of the falling slope, that holds the current loop's resonance to Q_MOST at the
    longest duty: Q = 1 / (π ((1 - D) + ramp D - 1/2))."""
    return max(0.5, (1 / (math.pi * Q_MOST) - 0.5 + d_max) / max(d_max, 1e-9))


def margin(a: Ask, v: float, c_held: float, ramp: float) -> float:
    """Degrees of phase margin at the crossover, at one input: the integrator and its zero, the
    load's pole, a pole at half the switching frequency and the current loop's resonance there."""
    fc, fn = CROSSOVER * a.f_sw, a.f_sw / 2
    d = min(a.v_out / v, 0.95)
    q = 1 / (math.pi * ((1 - d) + ramp * d - 0.5))
    f_load = a.i_out / (2 * math.pi * a.v_out * c_held)
    x = fc / fn
    lag = math.degrees(math.atan2(x / q, 1 - x * x))
    return (90 + math.degrees(math.atan(1 / ZERO)) - math.degrees(math.atan(fc / max(f_load, 1e-9)))
            - math.degrees(math.atan(x)) - lag)  # fmt: skip


def _capacitors(a: Ask, ripple_i: float) -> tuple[float, float]:
    """The capacitance as marked, F, and the class it is rated for, V."""
    fc = CROSSOVER * a.f_sw
    for_ripple = ripple_i / (8 * a.f_sw * max(V_RIPPLE * a.v_out - ripple_i * CERAMIC_ESR, 1e-6))
    for_step = STEP_SHARE * a.i_out / (2 * math.pi * fc * V_STEP * a.v_out)
    rated = next((c for c in CERAMIC_CLASSES if c >= 2 * a.v_out), CERAMIC_CLASSES[-1])
    return e6(max(for_ripple, for_step, 1e-6) / CERAMIC_HOLDS), rated


def _checks(a: Ask, f: Filter) -> list[guard.Check]:
    ok, fail = guard.Level.ok, guard.Level.fail
    return [
        *(c for c in f.inductor.checks if c.level != ok),
        guard.Check(ok if f.ripple <= V_RIPPLE * a.v_out * (1 + 1e-9) else fail, "ripple",
                    f"{1e3 * f.ripple:.0f} mV of ripple on {a.v_out:g} V, against {100 * V_RIPPLE:g} % of it",
                    "aux.filter"),
        guard.Check(ok if f.step <= V_STEP * a.v_out * (1 + 1e-9) else fail, "load step",
                    f"a step of {1e3 * STEP_SHARE * a.i_out:.0f} mA moves the rail {1e3 * f.step:.0f} mV, against "
                    f"{100 * V_STEP:g} % of it", "aux.filter"),
        guard.Check(ok if f.margin >= MARGIN_LEAST else fail, "loop",
                    f"{f.margin:.0f}° of phase margin at {1e-3 * f.crossover:.0f} kHz, against {MARGIN_LEAST:g}°",
                    "aux.filter"),
    ]  # fmt: skip


def proposed(a: Ask) -> Filter:
    """The passives and the loop proposed for a buck."""
    lo, hi = a.v_in
    sized = max(a.i_out, I_LEAST)
    henry = a.henry or e6(a.v_out * (1 - min(a.v_out / hi, 0.95)) / (RIPPLE_SHARE * sized * a.f_sw))
    built = _duty(a, hi, henry, LIMIT_ROOM)
    coil = inductors.small(built, max(LOSS_SHARE * a.v_out * a.i_out, LOSS_FLOOR))
    at_lo, at_hi = (inductors.at(coil, _duty(a, v, henry)) for v in (lo, hi))
    farad, rated = _capacitors(a, built.ripple)
    farad = a.farad or farad
    held = CERAMIC_HOLDS * farad
    fc = CROSSOVER * a.f_sw
    ramp = ramp_for(min(a.v_out / lo, 0.95))
    f = Filter(
        inductor=at_hi, henry=henry, farad=farad, v_rated=rated,
        ripple=built.ripple / (8 * a.f_sw * held) + built.ripple * CERAMIC_ESR,
        step=STEP_SHARE * a.i_out / (2 * math.pi * fc * held), crossover=fc,
        margin=min(margin(a, v, held, ramp) for v in (lo, hi)), ramp=ramp, loss=(at_lo.loss, at_hi.loss),
        volume=coil.volume + CERAMIC_ROOM * farad * rated**2,
    )  # fmt: skip
    f.checks = _checks(a, f)
    return f
