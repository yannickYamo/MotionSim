"""A small flyback from a high bus, built: its switch, its transformer, its clamp, its
rectifiers and output capacitors, and its loop.

It is run with its current discontinuous at one frequency and switched on in a valley of its
ringing, as offline supplies of a few watts are: at the lowest input and the full load its
windings carry current for half the period. The voltage reflected from the secondaries is
taken as high as the switch's rating leaves under the highest input, and no higher than the
lowest input. What its leakage stores each period is burnt in a clamp.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from motionsim import guard
from motionsim.power.buckfilter import e6
from motionsim.power.magnetics import inductors

F_SW = 65e3  # Hz
CONDUCTS = 0.5  # of the period, the windings' current at the lowest input and the full load
VALLEY = 0.5  # of the reflected voltage, how far under the input a later valley still dips
SAMPLES = 64  # of the windings' current over a period
SWITCH_OVER = 1.6  # times the input class, the switch's own rating
SWITCH_KEPT = 0.9  # of that rating, where its voltage may come
CLAMP = 1.5  # times the reflected voltage, where the clamp holds the leakage's spike
LEAKAGE = 0.02  # of the primary's inductance
R_ON = 6.0  # Ω, the switch's, hot
C_NODE = 30e-12  # F at the switch's node: its own output and the transformer's
V_RECT = 0.5  # V across a Schottky rectifier
P_CONTROL = 0.03  # W the controller takes
# An active clamp: a second switch gives the leakage's energy back and empties the node before
# the main switch turns on. What it still loses of that energy, and what driving it takes.
CLAMP_KEPT = 0.1
P_CLAMP_DRIVE = 0.02  # W
LOSS_SHARE = 0.04  # of the power, what the transformer may lose before a larger one is taken
LOSS_FLOOR = 0.1  # W
LIMIT_ROOM = 1.2  # times the peak current, where the transformer must not saturate
V_RIPPLE = 0.01
V_STEP = 0.03
STEP_SHARE = 0.5
CROSSOVER = 0.1  # of the lowest frequency
ZERO = 0.2
F_COUPLER = 20e3  # Hz, the optocoupler's pole
MARGIN_LEAST = 45.0
POLYMER_ESR = 0.01  # Ω of an output's capacitors: polymer, with ceramic beside it
POLYMER_ROOM = 7.3e-6  # m³ for each farad and volt squared: 100 µF at 16 V in a can of 6.3 × 6 mm
POLYMER_CLASSES = (6.3, 10.0, 16.0, 25.0, 35.0, 50.0)


@dataclass(frozen=True)
class Ask:
    v_in: tuple[float, float]
    outputs: tuple[tuple[float, float], ...]  # V and A of each
    rated: float  # V, the input class
    t_air: float


@dataclass(frozen=True)
class At:
    """The flyback at one input: its frequency, its peak current and what each part loses."""

    v: float
    f: float
    i_peak: float
    duty: float
    switch: float  # W, conduction and the valley's turn-on
    clamp: float
    rectifiers: float
    transformer: float

    @property
    def loss(self) -> float:
        return self.switch + self.clamp + self.rectifiers + self.transformer + P_CONTROL

    @property
    def inside(self) -> float:
        """W in the controller's package, which holds the switch."""
        return self.switch + P_CONTROL


@dataclass
class Built:
    reflected: float  # V
    henry: float  # H, the primary's
    transformer: inductors.Design
    farads: tuple[float, ...]  # F of each output's capacitor
    ripple: float  # the worst output's ripple, of its voltage
    step: float  # the worst output's move on a step of half its load, of its voltage
    crossover: float
    margin: float
    at: tuple[At, At]  # at the lowest and the highest input
    volume: float
    checks: list[guard.Check] = field(default_factory=list)

    @property
    def loss(self) -> float:
        return max(x.loss for x in self.at)


def _power(a: Ask) -> float:
    """W the secondaries take from the transformer: the outputs and their rectifiers."""
    return sum((v + V_RECT) * i for v, i in a.outputs)


def _stored(a: Ask) -> float:
    """W the primary stores: what the secondaries take and what the leakage keeps from them."""
    return _power(a) / (1 - LEAKAGE * CLAMP / (CLAMP - 1))


def _wound(a: Ask, v: float, reflected: float, henry: float, room: float = 1.0) -> inductors.Duty:
    """The windings' current at one input, as the core and one side's copper see it: up while
    the switch is on, down through the secondaries, then none."""
    i_peak = math.sqrt(2 * _stored(a) / (henry * F_SW))
    on, off = henry * i_peak * F_SW / v, henry * i_peak * F_SW / reflected
    t = (np.arange(SAMPLES) + 0.5) / SAMPLES
    wave = np.where(t < on, t / on, np.where(t < on + off, (on + off - t) / off, 0.0)) * i_peak
    rms = i_peak * math.sqrt((on + off) / 3)
    return inductors.Duty(henry, room * i_peak, rms, i_peak, F_SW, a.t_air, on, wave=tuple(float(x) for x in wave))


def _at(a: Ask, v: float, b: tuple[float, float, inductors.Design]) -> At:
    reflected, henry, core = b
    duty = _wound(a, v, reflected, henry)
    i_peak, f, d = duty.i_peak, duty.f_sw, duty.duty
    valley = max(v - VALLEY * reflected, 0.0)
    switch = R_ON * i_peak**2 * d / 3 + _turn_on(valley, f)
    clamp = 0.5 * LEAKAGE * henry * i_peak**2 * f * CLAMP / (CLAMP - 1)
    rect = sum(V_RECT * i for _, i in a.outputs)
    return At(v, f, i_peak, d, switch, clamp, rect, inductors.at(core, duty).loss)


def _turn_on(valley: float, f: float) -> float:
    """W the node's charge costs, turned on in a valley."""
    return 0.5 * C_NODE * valley**2 * f


def active(b: Built) -> tuple[At, At]:
    """The same flyback with an active clamp, at both inputs: the leakage's energy is given back
    but for CLAMP_KEPT of it, the switch turns on with its node empty, and the clamp's switch is
    driven."""
    lo, hi = (
        replace(x, switch=x.switch - _turn_on(max(x.v - VALLEY * b.reflected, 0.0), x.f) + P_CLAMP_DRIVE,
                clamp=CLAMP_KEPT * x.clamp)
        for x in b.at
    )  # fmt: skip
    return lo, hi


def _capacitor(v: float, i: float, d_lo: float, i_sec_peak: float) -> tuple[float, float, float]:
    """An output's capacitor, F, with its ripple and its step, each of the output's voltage."""
    fc = CROSSOVER * F_SW
    for_ripple = i * d_lo / (F_SW * max(V_RIPPLE * v - i_sec_peak * POLYMER_ESR, 0.1 * V_RIPPLE * v))
    for_step = STEP_SHARE * i / (2 * math.pi * fc * V_STEP * v)
    farad = e6(max(for_ripple, for_step, 1e-6))
    ripple = (i * d_lo / (F_SW * farad) + i_sec_peak * POLYMER_ESR) / v
    return farad, ripple, STEP_SHARE * i / (2 * math.pi * fc * farad) / v


def margin(a: Ask, farad: float) -> float:
    """Degrees of phase margin at the crossover, on the first output: the integrator and its
    zero, the load's pole (twice as fast as a buck's: the energy sent each period is set) and
    the optocoupler's."""
    fc = CROSSOVER * F_SW
    v, i = a.outputs[0]
    f_load = 2 * i / (2 * math.pi * v * farad)
    return (90 + math.degrees(math.atan(1 / ZERO)) - math.degrees(math.atan(fc / f_load))
            - math.degrees(math.atan(fc / F_COUPLER)))  # fmt: skip


def _checks(a: Ask, b: Built) -> list[guard.Check]:
    ok, fail = guard.Level.ok, guard.Level.fail
    v_sw = a.v_in[1] + CLAMP * b.reflected
    return [
        *(c for c in b.transformer.checks if c.level != ok),
        guard.Check(ok if v_sw <= SWITCH_KEPT * SWITCH_OVER * a.rated * (1 + 1e-9) else fail, "switch",
                    f"its switch sees {v_sw:.0f} V with the clamp's spike, against {100 * SWITCH_KEPT:g} % of the "
                    f"{SWITCH_OVER * a.rated:.0f} V it is rated for", "aux.input"),
        guard.Check(ok if b.ripple <= V_RIPPLE * (1 + 1e-9) else fail, "ripple",
                    f"{100 * b.ripple:.2g} % of ripple on its worst output, against {100 * V_RIPPLE:g} %", "aux.filter"),
        guard.Check(ok if b.step <= V_STEP * (1 + 1e-9) else fail, "load step",
                    f"a step of half an output's load moves it {100 * b.step:.2g} %, against {100 * V_STEP:g} %",
                    "aux.filter"),
        guard.Check(ok if b.margin >= MARGIN_LEAST else fail, "loop",
                    f"{b.margin:.0f}° of phase margin at {1e-3 * b.crossover:.1f} kHz, against {MARGIN_LEAST:g}°",
                    "aux.filter"),
    ]  # fmt: skip


def built(a: Ask) -> Built:
    """The flyback proposed for these outputs from this input."""
    lo, hi = a.v_in
    reflected = max(min((SWITCH_KEPT * SWITCH_OVER * a.rated - hi) / CLAMP, lo), 1.0)
    i_peak = 2 * _stored(a) * (1 / lo + 1 / reflected) / CONDUCTS
    henry = 2 * _stored(a) / (i_peak**2 * F_SW)
    core = inductors.coupled(_wound(a, lo, reflected, henry, LIMIT_ROOM), max(LOSS_SHARE * _power(a), LOSS_FLOOR))
    at = (_at(a, lo, (reflected, henry, core)), _at(a, hi, (reflected, henry, core)))
    # The secondaries carry their current for `gives` of the period, in a triangle from its peak.
    gives = henry * i_peak * F_SW / reflected
    cans = [_capacitor(v, i, 1 - gives, 2 * i / gives) for v, i in a.outputs]
    rated = [next((c for c in POLYMER_CLASSES if c >= 1.25 * v), POLYMER_CLASSES[-1]) for v, _ in a.outputs]
    b = Built(
        reflected, henry, inductors.at(core, _wound(a, lo, reflected, henry)), tuple(c[0] for c in cans),
        max(c[1] for c in cans), max(c[2] for c in cans), CROSSOVER * F_SW, margin(a, cans[0][0]), at,
        core.volume + sum(POLYMER_ROOM * c[0] * r**2 for c, r in zip(cans, rated, strict=True)),
    )  # fmt: skip
    b.checks = _checks(a, b)
    return b
