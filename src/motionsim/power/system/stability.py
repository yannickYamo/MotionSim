"""Whether the bus a unit's stages share holds still: the stage that holds it, seen from the bus
as an impedance, against what the stages on it draw for each volt it moves.

The boost holds the bus by its two loops: an inner current loop through its inductors, sampled
and so a sample and a half late, and an outer bus loop setting the current asked. Seen from the
bus it is an impedance Zo(s) = 1 / (sC + (k − I/V·(r + L·s))·Kv(s)·Gi(s) + P/V²): the bus's
capacitance; the current the loops answer a volt with, k = v_pack / v_bus carrying the pack's
current onto the bus less what a moving duty holds back for a moment (the boost's zero in the
right half plane, from its inductors' current I and the pack's resistance r); and the boost's
own output, which at a held inductor current gives less current to a higher bus. A stage that holds its own output (the inverter, the 12 V supply) draws a constant power
within its loop's reach, so a volt more on the bus is less current: an admittance of −P/V² up to
that loop's crossover. A solar stage feeds a power in, +P/V² up to its own.

The bus holds still where 1 + Zo·Y has no zero in the right half plane, worked out exactly on
the rational forms (the delay by its third Padé form), and how far it is from moving is the
least distance of Zo·Y from −1 over frequency: its vector margin, with the gain and phase
margins beside it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from motionsim import guard
from motionsim import pack as packs
from motionsim.control import power_loops as loops
from motionsim.power.system import capacitors
from motionsim.power.system.model import Unit

TWO_PI = 2.0 * math.pi
# A sampled loop acts a sample and a half late: half a sample's hold and a sample of computing.
DELAY_SAMPLES = 1.5
# A DC-DC stage holding its own output is taken to close its outer loop at this share of its
# switching frequency (a current loop at a fifteenth, a voltage loop at a tenth of that).
OUTER_SHARE = loops.CURRENT_LOOP * loops.VOLTAGE_LOOP
# The vector margin a bus is held to: 0.5 is about 6 dB of gain and 30° of phase, the usual floor.
ENOUGH = 0.5
POINTS = 600


@dataclass(frozen=True)
class Draw:
    """A stage on the bus: the power it takes (negative where it feeds the bus) and the angular
    frequency up to which it holds that power whatever the bus does, rad/s."""

    name: str
    power: float
    reach: float


@dataclass(frozen=True)
class Margin:
    stable: bool
    vector: float  # least |1 + Zo·Y| over frequency
    at: float  # Hz, where it is least
    phase: float | None  # degrees, where |Zo·Y| = 1; None where it never reaches 1
    gain_db: float | None  # where Zo·Y crosses the negative real axis; None where it does not
    draws: tuple[Draw, ...]

    @property
    def level(self) -> guard.Level:
        if not self.stable:
            return guard.Level.fail
        return guard.Level.ok if self.vector >= ENOUGH else guard.Level.caution


def _rational_mul(a: tuple, b: tuple) -> tuple:
    return np.polymul(a[0], b[0]), np.polymul(a[1], b[1])


def _rational_add(a: tuple, b: tuple) -> tuple:
    return np.polyadd(np.polymul(a[0], b[1]), np.polymul(b[0], a[1])), np.polymul(a[1], b[1])


def _pi(kp: float, ki_per_sample: float, ts: float) -> tuple:
    """A PI controller's rational form: kp + ki/(ts·s)."""
    return np.array([kp, ki_per_sample / ts]), np.array([1.0, 0.0])


@dataclass(frozen=True)
class Holding:
    """The boost's loops as the bus sees them: what its admittance is made of."""

    g: loops.BoostGains
    stage: loops.BoostStage
    v_pack: float
    v_bus: float
    power: float  # W the boost carries
    r_pack: float = 0.0  # Ω

    @property
    def k(self) -> float:
        return self.v_pack / self.v_bus

    def _delivered(self) -> np.ndarray:
        """k − I/V·(r + L·s): the bus current a change of the inductors' current makes."""
        i, leq = self.power / self.v_pack, self.stage.inductance / self.stage.phases
        return np.array([-i / self.v_bus * leq, self.k - i / self.v_bus * self.r_pack])

    def rational(self) -> tuple:
        """sC + k·Kv·Gi as (numerator, denominator), the delay by its third Padé form."""
        td = DELAY_SAMPLES * self.g.ts
        return self._with((_pade(td, -1), _pade(td, 1)))

    def at(self, s: np.ndarray) -> np.ndarray:
        """sC + k·Kv·Gi at s, the delay exact."""
        g, stage = self.g, self.stage
        delay = np.exp(-s * DELAY_SAMPLES * g.ts)
        open_i = (g.kp_i + g.ki_i / (g.ts * s)) * delay * stage.phases / (stage.inductance * s)
        kv = g.kp_v + g.ki_v / (g.ts * s)
        own = self.power / self.v_bus**2
        return s * stage.capacitance + np.polyval(self._delivered(), s) * kv * open_i / (1 + open_i) + own

    def _with(self, delay: tuple) -> tuple:
        g, stage = self.g, self.stage
        plant = np.array([float(stage.phases)]), np.array([stage.inductance, 0.0])
        open_i = _rational_mul(_rational_mul(_pi(g.kp_i, g.ki_i, g.ts), delay), plant)
        closed_i = open_i[0], np.polyadd(open_i[1], open_i[0])
        loop = _rational_mul(_rational_mul(_pi(g.kp_v, g.ki_v, g.ts), closed_i), (self._delivered(), np.array([1.0])))
        bus = np.array([stage.capacitance, self.power / self.v_bus**2]), np.array([1.0])
        return _rational_add(bus, loop)


# The third Padé form of a delay's exponential: 1 ± x/2 + x²/10 ± x³/120, x = s·td.
_PADE = (1 / 120, 1 / 10, 1 / 2, 1.0)


def _pade(td: float, sign: int) -> np.ndarray:
    """The numerator (sign −1) or the denominator (sign +1) of e^(−s·td)'s third Padé form."""
    return np.array([c * (sign if k % 2 == 0 else 1) * td ** (3 - k) for k, c in enumerate(_PADE)])


def drawn(draws: tuple[Draw, ...], v_bus: float) -> tuple:
    """What the stages take for each volt more on the bus, as (numerator, denominator)."""
    total: tuple = (np.array([0.0]), np.array([1.0]))
    for d in draws:
        one = np.array([-d.power / v_bus**2 * d.reach]), np.array([1.0, d.reach])
        total = _rational_add(total, one)
    return total


def margin(holding: Holding, load: tuple, f_high: float, draws: tuple[Draw, ...] = ()) -> Margin:
    """The bus's stability from the holding stage and the stages' draw: the closed loop's poles
    (the delay by its Padé form), and Zo·Y over frequency up to f_high with the delay exact."""
    source = holding.rational()
    poles = np.roots(np.polyadd(np.polymul(source[0], load[1]), np.polymul(load[0], source[1])))
    f = np.logspace(0, math.log10(f_high), POINTS)
    s = 1j * TWO_PI * f
    t = (np.polyval(load[0], s) / np.polyval(load[1], s)) / holding.at(s)
    distance = np.abs(1 + t)
    worst = int(np.argmin(distance))
    stable = bool(np.all(poles.real < 0))
    return Margin(stable, float(distance[worst]), float(f[worst]), _phase(t), _gain(t), draws)


def _phase(t: np.ndarray) -> float | None:
    """Degrees from −180 where |T| comes down through 1."""
    over = np.nonzero(np.abs(t) >= 1)[0]
    if not over.size:
        return None
    angle = math.degrees(float(np.angle(t[over[-1]])))
    return 180.0 - abs(angle)


def _gain(t: np.ndarray) -> float | None:
    """dB under 1 where T crosses the negative real axis."""
    crossing = np.nonzero((np.sign(t.imag[:-1]) != np.sign(t.imag[1:])) & (t.real[:-1] < 0))[0]
    if not crossing.size:
        return None
    return float(-20 * math.log10(max(abs(t[crossing[0]].real), 1e-12)))


def _draws(unit: Unit, p_load: float, p_solar: float) -> tuple[Draw, ...]:
    f_inv = unit.inverter.f_sw or 20e3
    reach_inv = loops.FORMING_VOLTAGE_LOOP * TWO_PI * loops.FORMING_CURRENT_LOOP * f_inv
    found = [Draw("inverter", p_load, reach_inv)]
    if unit.aux is not None:
        f_aux = unit.aux.part.f_sw or 100e3
        found.append(Draw("12 V supply", unit.aux.watts, OUTER_SHARE * TWO_PI * f_aux))
    if p_solar > 0:
        found.append(Draw("solar stage", -p_solar, OUTER_SHARE * TWO_PI * 50e3))
    return tuple(found)


def bus_margin(unit: Unit, p_load: float, p_solar: float = 0.0) -> Margin | None:
    """The bus at p_load W drawn by the inverter, nearly empty (the boost's loop at its least
    gain), with p_solar W fed in by a solar stage: None where no boost holds the bus (the pack
    itself, or bridges, whose impedance is not modelled here)."""
    if unit.boost is None or unit.boost.bridged:
        return None
    pack = unit.pack
    v_pack, v_bus = pack.ocv(packs.LOW), unit.boost.v_bus
    f = unit.boost.part.f_sw or 50e3
    henry = loops.boost_inductance(v_pack, v_bus, unit.rated_va, f, unit.boost.phases)
    stage = loops.BoostStage(henry, unit.boost.phases, capacitors.bus_capacitance(unit))
    g = loops.boost_tuned(
        stage, loops.Battery(pack, packs.LOW), f, v_bus, i_converter=1.5 * unit.rated_va / v_pack
    )  # fmt: skip
    draws = _draws(unit, p_load, p_solar)
    carried = sum(d.power for d in draws)
    holding = Holding(g, stage, v_pack, v_bus, carried, pack.r(packs.LOW))
    return margin(holding, drawn(draws, v_bus), f / 2, draws)
