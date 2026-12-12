"""The control of a stage made of two bridges across a transformer, through time: a dual active
bridge or a CLLC holding the voltage on one side (its side b) from the other (its side a).

The same two controllers make every such stage a unit has: the bus held from the pack, the
12 V side held from the bus, and a charger's pack charged from its link at a constant current
and then a constant voltage.

- An outer loop holds side b's voltage: it asks a current of the side whose current is
  measured (the pack's, where the pack's BMS limits it; the output's, where the stage itself
  is limited, as a charger's constant current is), with the power the load is about to draw
  fed forward, and that current held between what may be given and what may be taken.
- An inner loop makes the measured current follow by the phase shift between the bridges (a
  dual active bridge, one phase shift: the modulation chosen in steady state stays the
  engine's) or by the switching frequency (a CLLC). Each is an integrator: the stage's current
  follows its phase shift or its frequency at once on the averaged plant, and the sample's
  delay is what the loop crosses over against. The bridge's integrator is scheduled on the
  slope of its power, V·V'·φ(π − |φ|) / (2π² f L), at the voltages and the shift it reads, so
  it crosses over at the same frequency wherever it runs; the CLLC's is tuned on the steepest
  its current falls with its frequency (its first-harmonic gain, cllc.py), and is slower where
  the slope is less.

Each loop is tuned by rule. The inner moves by a quarter of its error a sample (INNER): the
fastest an integrator closes through a sample's delay without overshooting (a double root), a
crossover of a quarter of the sampling rate in rad/s, about a twenty-fifth of the sampling
frequency. The outer crosses over at a tenth of that with its zero a quarter of that, as the
boost's does (power_loops.py); on a pack (a charger), whose own resistance makes the voltage
from the current at once, it is an integrator crossing over at the same frequency.

The plant is averaged over a switching period. A bridge passes its power from the shift
alone, and what it loses is taken as an efficiency. A CLLC's side b is fed from a source of
its tank's first-harmonic gain at the load it carries times side a (seen through the turns),
in series with what the stage loses taken as a resistance: at resonance, where the gain holds
whatever the load, that resistance alone stands between the two sides. Each controller is written out plainly, a sample
at a time, in the order its C is written in (codegen/bridge_loops.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from motionsim.control import stand_in
from motionsim.control.power_loops import SETTLED, SUBSTEPS, VOLTAGE_LOOP, Draw, _held, _settled
from motionsim.errors import Refusal
from motionsim.power import cllc

PI = math.pi
# The inner loop's integrator moves by this share of its error a sample: a double root at a
# half, through the sample's delay.
INNER = 0.25
# A bridge's phase shift is held under this: its power peaks at a quarter period.
MOST_SHIFT = 0.45 * PI
# Side b under this share of its set point holds nothing: the run stops there.
COLLAPSED = 0.1
# The measured current is called settled within this share of where it ends.
CURRENT_SETTLED = 0.02
# The share of a frequency its gain's slope is taken across.
F_STEP = 1e-4


def _check(name: str, value: float, low: float = 0.0) -> float:
    if not (math.isfinite(value) and value > low):
        raise Refusal(f"the {name} is a figure above {low:g}, and {value!r} was given")
    return float(value)


@dataclass(frozen=True)
class DabLink:
    """A dual active bridge as its control sees it: each bridge's leakage seen from side a, H,
    the transformer's turns (side a's over side b's), the switching frequency, how many bridges
    alike share the load, and the share of the power that leaves one side that reaches the other."""

    henry: float
    turns: float
    f_sw: float
    bridges: int = 1
    efficiency: float = 1.0

    @property
    def g(self) -> float:
        """A per V per rad²: side a's mean current is g·v_b·φ(π − |φ|), side b's g·v_a·φ(π − |φ|)."""
        return self.bridges * self.turns / (2.0 * PI * PI * self.f_sw * self.henry)


@dataclass(frozen=True)
class CllcLink:
    """A CLLC as its control sees it: each bridge's tank seen from side a, the turns, the power
    the stages together are built for (W), what they lose as a resistance in series with side
    b (Ω), and how many alike share the load."""

    tank: cllc.Tank
    turns: float
    rated: float
    r_series: float
    bridges: int = 1

    def source(self, f: float, v: tuple[float, float], i_b: float) -> float:
        """V side b's source stands at, at f, from side a at v[0] into side b at v[1] carrying
        i_b, A (all the bridges'): the tank's first-harmonic gain at that load times side a, seen
        through the turns. The gain falls as the load grows (save at resonance, where it holds)."""
        power = max(v[1] * i_b / self.bridges, 1e-6)
        r = cllc.resistance(self.turns * v[1], power)
        return cllc._gain(self.tank, f, r) * v[0] / self.turns

    def current(self, f: float, v: tuple[float, float]) -> float:
        """A the tanks give side b at f, from side a at v[0] into side b at v[1]: where their source
        less the series resistance's drop stands at side b; nought where even unloaded it does not."""
        v_a, v_b = v

        def over(i: float) -> float:
            return self.source(f, v, i) - v_b - self.r_series * i

        if over(0.0) <= 0.0:
            return 0.0
        high = max(v_a, v_b) / self.r_series
        low = 0.0
        for _ in range(CURRENT_STEPS):
            mid = 0.5 * (low + high)
            low, high = (mid, high) if over(mid) > 0.0 else (low, mid)
        return 0.5 * (low + high)


# The halvings a CLLC's current is found to.
CURRENT_STEPS = 48


@dataclass(frozen=True)
class Ends:
    """What a stage stands between: side a's source (its open voltage, V, and resistance, Ω), the
    capacitance on side b, F, and on side b, where a charger's is, a pack (its open voltage and
    resistance)."""

    e_a: float
    r_a: float
    capacitance: float
    e_b: float | None = None
    r_b: float = 0.0


@dataclass(frozen=True)
class Limits:
    """The current the outer loop may ask, A, given and taken, on the side whose current is
    measured: "a" (the source's: a pack's BMS) or "b" (the output's: a charger's constant current)."""

    i_give: float
    i_take: float
    measured: str = "a"


@dataclass(frozen=True)
class DabGains:
    """A dual active bridge's controller, tuned for a stage: every figure its C carries."""

    ts: float  # s, the sample period
    v_ref: float  # V, side b held
    kp_v: float  # A measured per V of side b
    ki_v: float  # the same, per sample
    k_phi: float  # the share of the current's error the shift moves by in a sample, through the slope
    g: float  # A per V per rad² (DabLink.g)
    i_give: float  # A, the most the measured side is asked to give
    i_take: float  # A, the most it is asked to take
    most: float  # rad, the most phase shift either way

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


@dataclass(frozen=True)
class CllcGains:
    """A CLLC's controller, tuned for a stage: every figure its C carries."""

    ts: float
    v_ref: float
    kp_v: float
    ki_v: float
    ki_f: float  # Hz per A of the measured current's error, per sample (negative: the gain falls with f)
    f_low: float  # Hz, the lowest it switches at: where its gain stops rising at the power it is built for
    f_high: float  # Hz, the highest
    i_give: float
    i_take: float

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


def _outer(ends: Ends, v_ref: float, limits: Limits, ts: float) -> tuple[float, float, float]:
    """The outer loop's gains and the measured side's voltage they are tuned at. On a capacitor
    the loop crosses over at w_v with its zero a quarter of that; on a pack it is an integrator
    crossing over at w_v through the pack's resistance."""
    if limits.measured not in ("a", "b"):
        raise Refusal(f"the measured current is side a's or side b's, and {limits.measured!r} was given")
    for name, value in (("side a's voltage", ends.e_a), ("capacitance", ends.capacitance), ("held voltage", v_ref)):
        _check(name, value)
    for name, value in (("current given", limits.i_give), ("current taken", limits.i_take)):
        if not (math.isfinite(value) and value >= 0.0):
            raise Refusal(f"the {name} is a figure of nought or more, and {value!r} was given")
    v_m = ends.e_a if limits.measured == "a" else v_ref
    w_v = VOLTAGE_LOOP * INNER / ts
    if ends.e_b is None:
        kp_v = w_v * ends.capacitance * v_ref / v_m
        return kp_v, kp_v * (w_v / 4.0) * ts, v_m
    _check("pack's resistance", ends.r_b)
    return 0.0, w_v * ts * v_ref / (ends.r_b * v_m), v_m


def dab_tuned(link: DabLink, ends: Ends, v_ref: float, limits: Limits, f_s: float | None = None) -> DabGains:
    """The gains for a dual active bridge holding side b at v_ref by rule, sampled at f_s (left
    out: its switching frequency)."""
    for name, value in (("leakage", link.henry), ("turns ratio", link.turns), ("switching frequency", link.f_sw)):
        _check(name, value)
    if link.bridges < 1:
        raise Refusal(f"a stage has at least one bridge, and {link.bridges} was given")
    ts = 1.0 / _check("sampling frequency", f_s or link.f_sw)
    kp_v, ki_v, _ = _outer(ends, v_ref, limits, ts)
    return DabGains(ts, v_ref, kp_v, ki_v, INNER, link.g, limits.i_give, limits.i_take, MOST_SHIFT)


def cllc_point(link: CllcLink, ends: Ends, v_ref: float) -> tuple[float, float, float]:
    """The frequency a CLLC passes its rated power at, holding v_ref from side a's open voltage,
    and the lowest and highest it is switched at (cllc.reach at that power, and the top of
    cllc.SPAN). Refused where the tank cannot make v_ref there."""
    each = link.rated / link.bridges
    v_seen = link.turns * v_ref
    point = cllc.frequency(link.tank, (ends.e_a, v_seen), each)
    low, _, _, _ = cllc.reach(link.tank, ends.e_a, cllc.resistance(v_seen, each))
    return point.f, min(low, point.f), cllc.SPAN[1] * link.tank.f_res


# A CLLC's frequency loop is tuned on the steepest slope of its current over this many frequencies.
SLOPES = 64


def cllc_tuned(link: CllcLink, ends: Ends, v_ref: float, limits: Limits, f_s: float | None = None) -> CllcGains:
    """The gains for a CLLC holding side b at v_ref by rule, sampled at f_s (left out: its
    tank's resonance). Its frequency loop is tuned on the steepest its current falls with its
    frequency between its limits, from side a's open voltage into side b at v_ref: where it is
    less steep the loop is slower, and nowhere faster."""
    _check("rated power", link.rated)
    _check("turns ratio", link.turns)
    _check("series resistance", link.r_series)
    _, f_low, f_high = cllc_point(link, ends, v_ref)
    ts = 1.0 / _check("sampling frequency", f_s or link.tank.f_res)
    kp_v, ki_v, v_m = _outer(ends, v_ref, limits, ts)
    f = np.geomspace(f_low, f_high, SLOPES)
    amps = np.array([link.current(float(x), (ends.e_a, v_ref)) for x in f])
    # Side b's current per Hz; side a's carries it scaled by the voltages.
    slope = float(np.min(np.diff(amps) / np.diff(f))) * v_ref / v_m
    if not slope < 0.0:
        raise Refusal("the CLLC's current does not fall with its frequency between its limits: it cannot be held")
    return CllcGains(ts, v_ref, kp_v, ki_v, INNER / slope, f_low, f_high, limits.i_give, limits.i_take)


class _Outer:
    """The outer loop both controllers share."""

    def __init__(self, gains: DabGains | CllcGains) -> None:
        self.xv = 0.0  # the voltage loop's integrator, A
        self.i_ref = 0.0
        self.limited = False
        self._g = gains

    def asked(self, v_out: float, v_m: float, p_ff: float) -> float:
        g = self._g
        e = g.v_ref - v_out
        i_ref = g.kp_v * e + self.xv + p_ff / v_m
        i_sat = min(max(i_ref, -g.i_take), g.i_give)
        # The integrator stops where the current asked for is at its limit and it would push further.
        if i_ref == i_sat or (i_ref > i_sat) != (e > 0.0):
            self.xv = self.xv + g.ki_v * e
        self.limited = i_ref != i_sat
        self.i_ref = i_sat
        return i_sat


class DabController(_Outer):
    """The dual active bridge's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: DabGains) -> None:
        super().__init__(gains)
        self.g = gains
        self.phi = 0.0  # rad, the phase shift: the inner loop's integrator

    def step(self, v_out: float, i_m: float, v_m: float, v_other: float, p_ff: float) -> float:
        """The phase shift from side b's voltage, the measured current and its side's voltage,
        the other side's voltage and the power the load is about to draw (W)."""
        g = self.g
        i_sat = self.asked(v_out, v_m, p_ff)
        size = self.phi if self.phi >= 0.0 else -self.phi
        slope = g.g * v_other * (PI - 2.0 * size)
        phi = self.phi + g.k_phi * (i_sat - i_m) / slope
        self.phi = min(max(phi, -g.most), g.most)
        return self.phi


class CllcController(_Outer):
    """The CLLC's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: CllcGains) -> None:
        super().__init__(gains)
        self.g = gains
        self.f = gains.f_high  # Hz, the inner loop's integrator: at rest, where it gives least

    def step(self, v_out: float, i_m: float, v_m: float, p_ff: float) -> float:
        """The switching frequency from side b's voltage, the measured current and its side's
        voltage, and the power the load is about to draw (W)."""
        g = self.g
        i_sat = self.asked(v_out, v_m, p_ff)
        f = self.f + g.ki_f * (i_sat - i_m)
        self.f = min(max(f, g.f_low), g.f_high)
        return self.f


# ---------------------------------------------------------------------------------------------
# The averaged plants.


def _source(ends: Ends, power: float) -> float:
    """A out of side a's source where it gives `power` W at its terminals: the smaller root."""
    if ends.r_a <= 0.0:
        return power / ends.e_a
    inside = ends.e_a * ends.e_a - 4.0 * power * ends.r_a
    if inside < 0:
        return ends.e_a / (2.0 * ends.r_a)
    return (ends.e_a - math.sqrt(inside)) / (2.0 * ends.r_a)


class _Plant:
    """Side a's source and side b's capacitor (and a charger's pack beside it), a stage between
    that gives side b a current `i_src` less `g_src` times side b's voltage."""

    def __init__(self, ends: Ends, v_b: float) -> None:
        self.ends = ends
        self.v_b = v_b
        self.i_a = self.i_b = 0.0  # A out of side a; A out of the bridges into side b
        self.v_a = ends.e_a
        self.i_src = self.g_src = 0.0

    def found(self, u: float) -> None:
        """What the stage gives side b over the sample to come, set at u (a CLLC's frequency)."""

    def into_pack(self) -> float:
        """A into the pack on side b (nought where there is none)."""
        e = self.ends
        return 0.0 if e.e_b is None else (self.v_b - e.e_b) / e.r_b

    def reads(self, measured: str) -> tuple[float, float, float, float]:
        """What the controller reads: side b's voltage, the measured current, the measured side's
        voltage and the other side's."""
        if measured == "a":
            return self.v_b, self.i_a, self.v_a, self.v_b
        i_out = self.into_pack() if self.ends.e_b is not None else self.i_b
        return self.v_b, i_out, self.v_b, self.v_a

    def charge(self, load: float, h: float) -> None:
        """Side b over h s, exactly for its linear part: its capacitor, fed by the bridges' current
        and, with a pack, through the pack's resistance; the load's current held over the step."""
        e = self.ends
        g_b = 0.0 if e.e_b is None else 1.0 / e.r_b
        rise = self.i_src - load / self.v_b + (0.0 if e.e_b is None else e.e_b * g_b)
        fall = self.g_src + g_b
        if fall > 0.0:
            v_inf = rise / fall
            self.v_b = v_inf + (self.v_b - v_inf) * math.exp(-h * fall / e.capacitance)
        else:
            self.v_b = self.v_b + h * rise / e.capacitance
        self.i_b = self.i_src - self.g_src * self.v_b


class _DabPlant(_Plant):
    """A bridge passes the power its shift makes: its current on side a is g·v_b·φ(π − |φ|), and
    side b takes that power less what the stage loses."""

    def __init__(self, link: DabLink, ends: Ends, v_b: float) -> None:
        super().__init__(ends, v_b)
        self.link = link

    def advance(self, phi: float, load: float, h: float) -> None:
        self.i_a = self.link.g * self.v_b * phi * (PI - abs(phi))
        self.v_a = self.ends.e_a - self.ends.r_a * self.i_a
        p_a, eta = self.v_a * self.i_a, self.link.efficiency
        self.i_src = (p_a * eta if p_a >= 0.0 else p_a / eta) / self.v_b
        self.charge(load, h)


class _CllcPlant(_Plant):
    """The tanks give side b the current where their source less the series resistance's drop
    stands at side b (CllcLink.current), found at each sample and held through it as a source
    behind a resistance: the series resistance and the fall of the source with the load."""

    def __init__(self, link: CllcLink, ends: Ends, v_b: float) -> None:
        super().__init__(ends, v_b)
        self.link = link
        self.e = 0.0  # V, the source where the current was found

    def found(self, f: float) -> None:
        link, v = self.link, (self.v_a, self.v_b)
        i0 = link.current(f, v)
        if i0 <= 0.0:
            self.i_src = self.g_src = self.e = 0.0
            return
        step = 1e-3 * max(i0, 1.0)
        self.e = link.source(f, v, i0)
        z = max((self.e - link.source(f, v, i0 + step)) / step, 0.0)
        self.g_src = 1.0 / (link.r_series + z)
        self.i_src = (self.e + z * i0) * self.g_src

    def advance(self, f: float, load: float, h: float) -> None:
        self.charge(load, h)
        self.i_b = max(self.i_b, 0.0)
        # Side a gives what the source passes: what side b takes and what the series resistance loses.
        self.i_a = _source(self.ends, (self.v_b + self.link.r_series * self.i_b) * self.i_b)
        self.v_a = self.ends.e_a - self.ends.r_a * self.i_a


# ---------------------------------------------------------------------------------------------
# Through time.


@dataclass
class Held:
    """A stage holding side b through a run."""

    t: np.ndarray  # s
    v_out: np.ndarray  # V, side b
    i_m: np.ndarray  # A, the measured current
    i_a: np.ndarray  # A out of side a's source
    u: np.ndarray  # the phase shift, rad, or the frequency, Hz
    limited: np.ndarray  # where the current asked for was at a limit
    v_ref: float
    v_min: float
    v_max: float
    dip: float  # the deepest fall of side b, as a share of its set point
    settle: float | None  # s after the load's last change until side b stays within 1 %; None: it does not
    i_peak: float  # A, the measured current at its largest either way
    i_final: float  # A, the measured current where the run ends
    i_settle: float | None  # s after the last change until the measured current stays within 2 % of where it ends
    collapsed: bool  # side b fell under a tenth of its set point
    recorded: dict[str, list] = field(default_factory=dict)


@dataclass
class _Stepped:
    out: dict[str, np.ndarray]
    limited: np.ndarray
    keep: dict[str, list]
    collapsed: bool


class _Decide:
    """How a controller is stepped on what the plant reads, and where it starts."""

    def __init__(self, start: float, dab: bool) -> None:
        self.start, self.dab = start, dab

    def inputs(self, reads: tuple[float, float, float, float]) -> tuple[float, ...]:
        return reads if self.dab else reads[:3]

    def __call__(
        self, ctl: DabController | CllcController, reads: tuple[float, float, float, float], load: float
    ) -> float:
        return ctl.step(*self.inputs(reads), load)  # type: ignore[call-arg]


def _stepped(plant: _DabPlant | _CllcPlant, ctl: DabController | CllcController, decide: _Decide, load: np.ndarray,
             measured: str, record: int) -> _Stepped:  # fmt: skip
    """The plant and its controller stepped through the load, a sample at a time, from the
    state both are set in."""
    n, ts = load.size, ctl.g.ts
    out = {k: np.empty(n) for k in ("v", "im", "ia", "u")}
    limited = np.zeros(n, dtype=bool)
    keep: dict[str, list] = {"in": [], "out": [], "start": [ctl.xv, decide.start]}
    u, collapsed, h = decide.start, False, ts / SUBSTEPS
    for k in range(n):
        reads = plant.reads(measured)
        applied = u
        u = decide(ctl, reads, float(load[k]))
        if k < record:
            keep["in"].append((*decide.inputs(reads), float(load[k])))
            keep["out"].append((u, ctl.i_ref))
        plant.found(applied)
        for _ in range(SUBSTEPS):
            plant.advance(applied, float(load[k]), h)
        after = plant.reads(measured)
        out["v"][k], out["im"][k], out["ia"][k], out["u"][k] = plant.v_b, after[1], plant.i_a, applied
        limited[k] = ctl.limited
        if not math.isfinite(plant.v_b) or plant.v_b < COLLAPSED * ctl.g.v_ref:
            collapsed = True
            for key in out:
                out[key][k:] = out[key][k]
            limited[k:] = True
            break
    return _Stepped(out, limited, keep, collapsed)


def _figures(g: DabGains | CllcGains, draw: Draw, t: np.ndarray, run: _Stepped, record: int) -> Held:
    out = run.out
    changes = np.asarray(draw.time, dtype=float)[1:][np.diff(np.asarray(draw.power, dtype=float)) != 0]
    v_min = float(np.min(out["v"]))
    i_final = float(out["im"][-1])
    i_settle = _settled(t, out["im"], i_final, CURRENT_SETTLED, changes) if abs(i_final) > 1e-9 else None
    return Held(
        t=t, v_out=out["v"], i_m=out["im"], i_a=out["ia"], u=out["u"], limited=run.limited, v_ref=g.v_ref,
        v_min=v_min, v_max=float(np.max(out["v"])), dip=max(0.0, 1.0 - v_min / g.v_ref),
        settle=None if run.collapsed else _settled(t, out["v"], g.v_ref, SETTLED, changes),
        i_peak=float(np.max(np.abs(out["im"]))), i_final=i_final, i_settle=None if run.collapsed else i_settle,
        collapsed=run.collapsed, recorded=run.keep if record else {},
    )  # fmt: skip


def _samples(g: DabGains | CllcGains, draw: Draw) -> tuple[np.ndarray, np.ndarray]:
    _check("run's length", float(draw.time[-1]))
    n = math.ceil(float(draw.time[-1]) / g.ts) + 1
    t = np.arange(n) * g.ts
    return t, _held(draw, t)


def _settle(plant: _Plant, ctl: _Outer, measured: str, load: float) -> None:
    """The controller's voltage loop set where the plant stands under its first load."""
    reads = plant.reads(measured)
    ctl.xv = reads[1] - load / reads[2]


def dab_start(g: DabGains, link: DabLink, ends: Ends, first: float, measured: str = "a",
              plant: type[_DabPlant] = _DabPlant) -> tuple[DabController, _DabPlant]:  # fmt: skip
    """A dual active bridge's controller and plant where a run starts: settled under its first
    power (W) with side b at its set point; a charger's (a pack on side b) at rest, its pack at
    its open voltage. plant: the plant's class."""
    ctl = stand_in.made(DabController, g)
    if ends.e_b is not None:
        return ctl, plant(link, ends, ends.e_b)
    made = plant(link, ends, g.v_ref)
    p_a = first / link.efficiency if first >= 0 else first * link.efficiency
    k = _source(ends, p_a) / (link.g * g.v_ref)
    if abs(k) > PI * PI / 4.0:
        raise Refusal("the bridge cannot pass the run's first power: its leakage lets through less")
    ctl.phi = math.copysign((PI - math.sqrt(PI * PI - 4.0 * abs(k))) / 2.0, k)
    made.advance(ctl.phi, first, 0.0)
    _settle(made, ctl, measured, first)
    return ctl, made


def dab_through(g: DabGains, link: DabLink, ends: Ends, draw: Draw, *, measured: str = "a", record: int = 0) -> Held:
    """A dual active bridge through a run of what side b's load draws: settled under its first
    power with side b at its set point; a charger's (a pack on side b) from rest, its pack at
    its open voltage. record: how many of the controller's samples to keep for the C's replay."""
    t, load = _samples(g, draw)
    ctl, plant = dab_start(g, link, ends, float(load[0]), measured)
    run = _stepped(plant, ctl, _Decide(ctl.phi, True), load, measured, record)
    return _figures(g, draw, t, run, record)


def cllc_start(g: CllcGains, link: CllcLink, ends: Ends, first: float, measured: str = "a",
               plant: type[_CllcPlant] = _CllcPlant) -> tuple[CllcController, _CllcPlant]:  # fmt: skip
    """A CLLC's controller and plant where a run starts, as dab_start: settled under its first
    power at the frequency that holds side b there (from its highest down), or a charger's at
    rest at its highest frequency."""
    ctl = stand_in.made(CllcController, g)
    made = plant(link, ends, ends.e_b if ends.e_b is not None else g.v_ref)
    if ends.e_b is None:
        wanted = max(first, 0.0) / g.v_ref
        low, high = g.f_low, g.f_high
        for _ in range(60):  # the current falls as the frequency rises between the two
            mid = math.sqrt(low * high)
            low, high = (mid, high) if link.current(mid, (made.v_a, g.v_ref)) > wanted else (low, mid)
        ctl.f = math.sqrt(low * high)
        made.found(ctl.f)
        made.advance(ctl.f, first, 0.0)
        _settle(made, ctl, measured, first)
    return ctl, made


def cllc_through(g: CllcGains, link: CllcLink, ends: Ends, draw: Draw, *, measured: str = "a", record: int = 0) -> Held:
    """A CLLC through a run of what side b's load draws, as dab_through: settled under its first
    power at the frequency that holds side b there (from its highest down), or a charger's from
    rest at its highest frequency."""
    t, load = _samples(g, draw)
    ctl, plant = cllc_start(g, link, ends, float(load[0]), measured)
    run = _stepped(plant, ctl, _Decide(ctl.f, False), load, measured, record)
    return _figures(g, draw, t, run, record)
