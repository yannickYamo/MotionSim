"""A CLLC resonant tank between two bridges: an inductor and a capacitor in series on each side
of the transformer, alike seen from one side, so that power passes either way the same.

The driving bridge switches at a frequency near the tank's resonance; the other rectifies. At
resonance the series parts cancel and the stage gives the turns' ratio whatever the load;
under it the tank lifts the voltage, over it the voltage falls. The stage holds its output by
moving its frequency, so what it can hold is what the tank gives between the frequency where
its gain peaks (or its input turns capacitive, and soft turn-ons are lost) and the highest it
is switched at.

What is taken:
- the first harmonic alone: each bridge's square voltage as its fundamental, every current a
  sine, the rectifying bridge and its load a resistance of 8/π² times the output's (the usual
  approximation, closest at resonance and less close far under it);
- the transformer is gapped to the magnetising inductance the tank asks, which stands between
  the two sides' series parts; what the gap does to its copper is left out;
- the series inductors are parts of their own: the transformer's leakage is not counted on;
- the resonant capacitors are polypropylene film of the kind made for resonant duty, by the
  usual figures of that class (assumed, not a product's).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from motionsim import guard
from motionsim.dclink import CAPACITOR_CLASSES
from motionsim.errors import Refusal
from motionsim.power import capacitor
from motionsim.power.passives import Wound

# The tank's characteristic impedance over the load's resistance at the power it is built
# for: lower lifts more under resonance and carries more current doing it.
QUALITY = 0.35
# The magnetising inductance over a side's series inductance: lower lifts more and
# magnetises with more current, which is also what turns the driving bridge on soft.
RATIO = 5.0
# The frequencies the stage may be switched at, over the tank's resonance.
SPAN = (0.4, 2.0)
POINTS = 321
# A film capacitor on an alternating voltage: its DC class over the voltage's peak.
AC_CLASS = 2.0
LIFE = 20000.0  # h the capacitors are asked to last
# Polypropylene film for resonant duty, a can of about a third of a microfarad at 1000 V:
# its loss angle holds across the switching frequencies, so its resistance is that angle
# over its reactance there.
RESONANT = capacitor.Kind(
    "film_resonant", "polypropylene film, resonant duty", 0.15, 15.0, 15.0, 100e3, 1e-3, 1.0, 105.0, 100000.0, 7e3
)


@dataclass(frozen=True)
class Tank:
    """The resonant parts, seen from side a: each side's series inductance and capacitance,
    and the transformer's magnetising inductance."""

    henry: float
    farad: float
    magnetising: float

    @property
    def f_res(self) -> float:
        return 1 / (2 * math.pi * math.sqrt(self.henry * self.farad))


def proposed(v_out: float, power: float, f_res: float) -> Tank:
    """The tank for a power at an output voltage (seen from side a), resonant at f_res: its
    impedance QUALITY times the load's first-harmonic resistance, its magnetising inductance
    RATIO times the series one."""
    z = QUALITY * 8 * v_out**2 / (math.pi**2 * max(power, 1e-9))
    w = 2 * math.pi * f_res
    return Tank(z / w, 1 / (w * z), RATIO * z / w)


def sized(f_res: float, henry: float, magnetising: float | None = None) -> Tank:
    """The tank of a given series inductance, resonant at f_res."""
    return Tank(henry, 1 / ((2 * math.pi * f_res) ** 2 * henry), magnetising or RATIO * henry)


def resistance(v_out: float, power: float) -> float:
    """The rectifying bridge and its load as the tank's first harmonic sees them, Ω."""
    return 8 * v_out**2 / (math.pi**2 * max(power, 1e-9))


@dataclass(frozen=True)
class Point:
    """The tank at one frequency: the output over the input (both seen from side a), and the
    two currents as phasors, A peak, against the driving bridge's fundamental."""

    f: float
    gain: float
    i_in: complex  # out of the driving bridge
    i_out: complex  # into the rectifying bridge

    @property
    def lagging(self) -> bool:
        """The driving bridge's current lags its voltage: its turn-ons can be soft."""
        return self.i_in.imag < 0


def at(tank: Tank, f: float, v_in: float, r: float) -> Point:
    """The first harmonic through the tank at a frequency, into a resistance."""
    gain, i_in, i_out = _through(tank, np.array([f]), v_in, r)
    return Point(f, float(gain[0]), complex(i_in[0]), complex(i_out[0]))


def _through(tank: Tank, f: np.ndarray, v_in: float, r: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    w = 2 * np.pi * f
    series = 1j * (w * tank.henry - 1 / (w * tank.farad))
    across = 1j * w * tank.magnetising
    behind = series + r
    i_in = (4 * v_in / math.pi) / (series + across * behind / (across + behind))
    i_out = i_in * across / (across + behind)
    return np.abs(i_out) * r / (4 * v_in / math.pi), i_in, i_out


def _gain(tank: Tank, f: float, r: float) -> float:
    """The tank's gain at one frequency into a resistance: `_through`'s, in plain complex numbers."""
    w = 2 * math.pi * f
    series = 1j * (w * tank.henry - 1 / (w * tank.farad))
    across = 1j * w * tank.magnetising
    behind = series + r
    i_in = 1 / (series + across * behind / (across + behind))
    return abs(i_in * across / (across + behind)) * r


def _reach(tank: Tank, v_in: float, r: float) -> tuple[np.ndarray, np.ndarray, int, int]:
    """The frequencies tried, the gain at each, and the first and the last of those the stage
    may be switched at (see `reach`)."""
    f = tank.f_res * np.geomspace(SPAN[0], SPAN[1], POINTS)
    gain, i_in, _ = _through(tank, f, v_in, r)
    low = high = int(np.argmin(np.abs(f - tank.f_res)))
    while low > 0 and gain[low - 1] > gain[low] and i_in[low - 1].imag < 0:
        low -= 1
    while high < POINTS - 1 and gain[high + 1] < gain[high]:
        high += 1
    return f, gain, low, high


def reach(tank: Tank, v_in: float, r: float) -> tuple[float, float, float, float]:
    """What the tank gives into a resistance over the frequencies it may be switched at: the
    lowest and the highest of them, and its gain at each (the most, then the least). From
    resonance down, as far as the gain still rises and the input still lags; from resonance
    up, as far as the gain still falls."""
    f, gain, low, high = _reach(tank, v_in, r)
    return float(f[low]), float(f[high]), float(gain[low]), float(gain[high])


def frequency(tank: Tank, v: tuple[float, float], power: float) -> Point:
    """The frequency at which the tank makes the output asked from the input, passing a power,
    and the tank there. `v` is the input and the output, both seen from side a. Refused where
    the tank cannot give that gain at this load."""
    v_in, v_out = v
    r = resistance(v_out, power)
    asked = v_out / v_in
    f, gain, low, high = _reach(tank, v_in, r)
    if not gain[high] <= asked <= gain[low]:
        raise Refusal(
            f"the resonant tank makes between {gain[high] * v_in:.0f} V and {gain[low] * v_in:.0f} V from {v_in:.0f} V "
            f"passing {power / 1e3:.3g} kW (both seen from side a), and {v_out:.0f} V was asked",
            "a turns ratio nearer the two voltages' own, or a tank with less magnetising inductance",
        )
    # The gain falls as the frequency rises between the two: the grid's step that holds the
    # gain asked, then halved down to a part in about a trillion.
    k = low + int(np.count_nonzero(gain[low : high + 1] > asked)) - 1
    f_low, f_high = float(f[max(k, low)]), float(f[min(k + 1, high)])
    for _ in range(40):
        mid = math.sqrt(f_low * f_high)
        if _gain(tank, mid, r) > asked:
            f_low = mid
        else:
            f_high = mid
    return at(tank, math.sqrt(f_low * f_high), v_in, r)


def sine(phasor: complex, samples: int) -> tuple[np.ndarray, np.ndarray]:
    """The angles of one period and a phasor's current at each, A."""
    theta = 2 * np.pi * (np.arange(samples) + 0.5) / samples
    return theta, abs(phasor) * np.sin(theta + math.atan2(phasor.imag, phasor.real))


@dataclass(frozen=True)
class Swing:
    """What a resonant capacitor carries: its current, A rms, at a frequency, Hz, in an air
    temperature, °C."""

    i_rms: float
    f: float
    t_air: float


def _bank(farad: float, series: int, v_class: float, on: Swing) -> capacitor.Bank:
    """`series` strings' worth of film cans of a class that make a capacitance, judged."""
    stored = farad * series**2 * v_class**2 / 2  # J, all of them at their rated voltage
    parallel = max(math.ceil(stored / (series * RESONANT.energy) - 1e-9), 1)
    each = farad * series / parallel
    share = each * v_class**2 / 2 / RESONANT.energy
    kind = replace(RESONANT, energy=share * RESONANT.energy, i_rated=share * RESONANT.i_rated, f_ref=on.f)
    v_peak = math.sqrt(2) * on.i_rms / (2 * math.pi * on.f * farad)
    where = ("at this swing a film can is taken at", "the tank has")
    duty = capacitor.Duty(AC_CLASS * v_peak, farad, on.i_rms, 0.0, on.t_air, LIFE, where)
    return capacitor.judged(capacitor.Can(kind, v_class, each), series, parallel, duty)


def capacitors(farad: float, built: Swing, now: Swing, role: tuple[str, str]) -> Wound:
    """A side's resonant capacitors: the smallest bank of film cans that makes the tank's
    capacitance and passes on what it is built for (its swing, its current, its hot spot),
    judged on what it carries now. A can of a higher class, or more in series, is a larger
    one for the same capacitance and carries more."""
    tried: list[tuple[float, int, float]] = []
    for series in (1, 2, 3, 4):
        tried += [(farad * series**2 * v**2, series, float(v)) for v in CAPACITOR_CLASSES if v >= 100]
    made = None
    for _, series, v_class in sorted(tried):
        made = _bank(farad, series, v_class, built)
        if made.level == guard.Level.ok:
            break
    assert made is not None
    judged = _bank(farad, made.series, made.can.v_rated, now)
    figures: dict[str, float | str] = {
        "core": f"{judged.cans} × {capacitor.farads(judged.can.c)} {judged.can.v_rated:g} V",
        "material": RESONANT.name, "farad": judged.c, "t_hot": judged.t_hot, "rise": judged.t_hot - now.t_air,
        "life": judged.life, "i_can": judged.i_can,
    }  # fmt: skip
    checks = tuple(replace(c, field="capacitor") for c in judged.checks)
    return Wound(role[0], role[1], judged.cans, judged.loss, judged.volume, judged.said, figures, checks)
