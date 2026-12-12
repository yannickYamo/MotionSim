"""The control of three-level legs through time: a battery power unit's output made on them,
and a drive's T-type active front end.

Each leg puts its phase on the bus's top, its middle or its bottom, so each step it makes is
half the bus. The loops are the two-level ones (`power_loops`' forming controller, the front
end's current and link loops): what changes is the modulation and the bus's middle.

- The modulation: the voltage each leg is asked for is centred between the rails as two
  levels' is (the room of space-vector modulation), then given as a share of the half it lies
  in, from -1 (the bottom) through nought (the middle) to 1 (the top): over nought the leg goes
  between the top and the middle for that share of the period, under it between the middle and
  the bottom. The share is of half the whole bus as measured: a leg that took each half as it
  stands would use a half that stands high less, draw more from the middle and push the halves
  further apart, against the balance.
- The neutral point: the legs draw a current from the bus's middle for the time each is there,
  and it moves the two halves apart. A common offset added to all three references moves that
  current: the offset is the measured difference of the halves times a gain, over the legs'
  current summed by the sign of each leg's reference (what an offset does to the middle's
  current, and which way), scaled down where that current is small, and held to a limit. Both
  are read through a filter whose corner is at the AC's frequency. The current at three times the output
  frequency that every three-level leg draws is left to the capacitors: what the balance holds is
  the halves' mean, against a mismatch, a start out of balance or a load that comes and goes.

Each controller is written out plainly, a sample at a time, in the order its C is written in
(codegen/three_level_loops.py): the two are run side by side on the same samples. Each stage is
averaged over a switching period, its two half-bus capacitors carrying the neutral current.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from motionsim.control import front_end as fe_control
from motionsim.control.power_loops import (
    SQRT3,
    SUBSTEPS,
    TURN,
    TWO_PI,
    Connected,
    Forming,
    FormingController,
    FormingGains,
    _abc,
    _Ac,
    _AcRun,
    _check,
    _dq,
    _duties,
    _forming_figures,
)
from motionsim.control.stand_in import made
from motionsim.errors import Refusal
from motionsim.front_end import Mains

# The balance crosses over at this many times the AC's frequency whatever the legs carry (over
# NP_KNEE of their limit; under it, slower with the square of what they carry). It reads the
# halves' difference through a filter whose corner is at the AC's frequency: the ripple the
# neutral current leaves at three times it is not answered, which would only spread it over its
# neighbours.
NP_LOOP = 1.0
# The most common offset the balance adds, as a share of half the bus.
NP_ROOM = 0.3
# What an offset does to the middle's current is in proportion to the legs' current: the offset
# is divided by that current, down to this share of the current limit, where its direction is
# unsure and the offset is scaled down with it instead.
NP_KNEE = 0.05
# Held: each half's mean over a period of the AC within this share of its own half of the bus,
# either way, through a load's steps and a motor's start at the current limit.
NP_BAND = 0.075


@dataclass(frozen=True)
class Halves:
    """The bus in two halves through a run: its voltage across both (held by what feeds it on
    the unit's output; the front end's own set point there), each half's capacitance, the upper
    half over the lower as the run begins, and a current drawn from the upper half alone into
    the middle (a mismatch of the halves' bleed resistors or of what each feeds), A."""

    v_bus: float  # V
    c_half: float  # F
    offset: float = 0.0  # V
    bleed: float = 0.0  # A


def _balance(w: float, ts: float, v_bus: float, c_half: float, i_scale: float) -> tuple[float, ...]:
    """The neutral point's gains: the offset per volt between the halves (and per ampere of the
    legs' current, which it is divided by) that has the balance cross over at NP_LOOP times w;
    the current under which the offset is scaled down (NP_KNEE of i_scale, A peak); the most
    offset, V; the filter's share a sample (its corner at w)."""
    _check("bus voltage", v_bus)
    _check("half-bus capacitance", c_half)
    _check("current limit", i_scale)
    # The halves' difference moves by the middle's current over a half's capacitance; an offset
    # moves that current by the legs' current, summed by the sign of each leg's reference, for
    # each half bus of offset, the other way.
    kp = NP_LOOP * w * c_half * v_bus / 2.0
    return kp, NP_KNEE * i_scale, NP_ROOM * v_bus / 2.0, w * ts


def _sgn(x: float) -> float:
    return 1.0 if x > 0.0 else (-1.0 if x < 0.0 else 0.0)


def _level(x: float, half: float) -> tuple[float, bool]:
    """A leg's voltage to the middle as a share of half the bus, held to [-1, 1], and whether it
    was within them."""
    r = x / half
    held = min(max(r, -1.0), 1.0)
    return held, held == r


def levels(v: tuple[float, float, float], i_out: tuple[float, float, float], halves: tuple[float, float],
           read: list[float], g) -> tuple:  # fmt: skip
    """Each leg's three-level reference from the voltage it is asked for (to the neutral of the
    three, V), the currents out of the legs (A), the two halves (V, upper and lower), what the
    balance reads (the upper half over the lower, V, and the legs' current summed by the sign of
    each leg's reference, A, each through its filter: updated here) and the balance's gains
    (kp_np, s_knee, np_limit, a_np): ((ra, rb, rc), whether no leg met its limit)."""
    up, low = halves
    mid = -0.5 * (max(v[0], v[1], v[2]) + min(v[0], v[1], v[2]))
    xa = v[0] + mid
    xb = v[1] + mid
    xc = v[2] + mid
    flow = _sgn(xa) * i_out[0] + _sgn(xb) * i_out[1] + _sgn(xc) * i_out[2]
    read[0] = read[0] + g.a_np * (up - low - read[0])
    read[1] = read[1] + g.a_np * (flow - read[1])
    k = read[1] / max(read[1] * read[1], g.s_knee * g.s_knee)
    off = min(max(g.kp_np * read[0] * k, -g.np_limit), g.np_limit)
    half = 0.5 * (up + low)
    ra, fa = _level(xa + off, half)
    rb, fb = _level(xb + off, half)
    rc, fc = _level(xc + off, half)
    return (ra, rb, rc), fa and fb and fc


def _made(refs: tuple[float, float, float], up: float, low: float) -> tuple[float, float, float]:
    """What the legs make to the bus's middle, averaged over a switching period, V."""
    return (
        max(refs[0], 0.0) * up + min(refs[0], 0.0) * low,
        max(refs[1], 0.0) * up + min(refs[1], 0.0) * low,
        max(refs[2], 0.0) * up + min(refs[2], 0.0) * low,
    )


def _middle(refs: tuple[float, float, float], i: tuple[float, float, float]) -> float:
    """The current the legs take out of the bus's middle, A: each leg's for the time it is there."""
    return (1.0 - abs(refs[0])) * i[0] + (1.0 - abs(refs[1])) * i[1] + (1.0 - abs(refs[2])) * i[2]


# ---------------------------------------------------------------------------------------------
# The unit's output on three-level legs.


@dataclass(frozen=True)
class Forming3Gains(FormingGains):
    """A grid-forming inverter's controller on three-level legs: the two-level one's figures and
    the neutral point's. Its C carries every one."""

    kp_np: float  # V of offset per V between the halves, times the legs' current, A
    s_knee: float  # A: under it the offset is scaled down
    np_limit: float  # V, the most offset
    a_np: float  # the filter on the halves' difference: its share a sample


def forming3_tuned(base: FormingGains, c_half: float, v_bus: float) -> Forming3Gains:
    """The three-level output's gains: the two-level loops as they are tuned (`forming_tuned`),
    the balance crossing over at the AC's frequency."""
    kp, knee, room, a = _balance(base.w, base.ts, v_bus, c_half, base.i_limit)
    return Forming3Gains(**vars(base), kp_np=kp, s_knee=knee, np_limit=room, a_np=a)


class Forming3Controller(FormingController):
    """The three-level output's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: Forming3Gains) -> None:
        super().__init__(gains)
        self.g3 = gains
        self.free = True  # no leg met its limit at the last sample
        self.read = [0.0, 0.0]  # what the balance reads, filtered: the halves' difference, V, and the flow, A

    def step3(self, v_c: tuple[float, float, float], i_l: tuple[float, float, float],
              i_o: tuple[float, float, float], halves: tuple[float, float]) -> tuple[float, float, float]:  # fmt: skip
        """Each leg's three-level reference from the capacitor voltages (to neutral), the
        inductor and load currents, and the two halves of the bus (V, upper and lower)."""
        up, low = halves
        c, s = math.cos(self.theta), math.sin(self.theta)
        ud, uq = self.asked(v_c, i_l, i_o, up + low, c, s)
        va = c * ud - s * uq
        vbe = s * ud + c * uq
        vb = -0.5 * va + 0.5 * SQRT3 * vbe
        vc = -0.5 * va - 0.5 * SQRT3 * vbe
        refs, self.free = levels((va, vb, vc), i_l, halves, self.read, self.g3)
        self.phase = (self.phase + self.turn) % TURN
        return refs


@dataclass
class Neutral:
    """The bus's two halves through a run, and how well they were held."""

    t: np.ndarray  # s
    v_up: np.ndarray  # V, the upper half
    v_low: np.ndarray  # V, the lower half
    i_neutral: np.ndarray  # A out of the bus's middle, averaged over a switching period
    swing: float  # V peak to peak each half moves by over the last period of the AC
    peak: float  # V, the furthest a half stood off its share, (upper - lower)/2, at any instant
    most: float  # V, the furthest the halves' mean over a period of the AC stood off its share
    band: float  # V, the mean held within: NP_BAND of half the bus
    back: float | None  # s until the mean stays within the band; nought: it never left; None: it does not


@dataclass
class Forming3:
    """The three-level output through a run: the AC as two levels' (its dip, its recovery, the
    motor's start) and the bus's halves."""

    ac: Forming
    neutral: Neutral

    @property
    def balanced(self) -> bool:
        """Whether the halves end within the band and stay there."""
        return self.neutral.back is not None


def _neutral(t: np.ndarray, halves: np.ndarray, i_n: np.ndarray, period: float, v_bus: float) -> Neutral:
    """The halves' figures over a run: what they swing by over its last period, how far a half
    stood off its share at any instant and on its mean over a period (the ripple at three times
    the AC's frequency is the capacitors', the mean the balance's), and when that mean was back
    within the band to stay."""
    up, low = halves
    off = 0.5 * (up - low)
    band = NP_BAND * v_bus / 2.0
    per = max(1, min(t.size, round(period / float(t[1] - t[0]))))
    mean = np.abs(np.convolve(off, np.ones(per) / per, mode="valid"))
    away = np.flatnonzero(mean > band)
    back: float | None = 0.0
    if away.size and away[-1] == mean.size - 1:
        back = None
    elif away.size:
        back = float(t[away[-1] + per] - t[0])
    last = t >= t[-1] - period
    swing = float(max(np.ptp(up[last]), np.ptp(low[last])))
    return Neutral(t, up, low, i_n, swing, float(np.abs(off).max()), float(mean.max()), band, back)


class _Split:
    """The bus's two halves on the unit's output: what feeds the bus holds the two together,
    and the middle floats with the current the legs take out of it."""

    def __init__(self, bus: Halves) -> None:
        self.bus = bus
        self.up = 0.5 * (bus.v_bus + bus.offset)
        self.low = 0.5 * (bus.v_bus - bus.offset)
        self.i_n = 0.0

    def step(self, refs: tuple[float, float, float], i: tuple[float, float, float], h: float) -> None:
        self.i_n = _middle(refs, i)
        # Out of the middle, the lower half takes it from the upper: their difference moves by
        # the current over one half's capacitance (the two halves side by side).
        apart = self.up - self.low + h * (self.i_n - self.bus.bleed) / self.bus.c_half
        self.up = 0.5 * (self.bus.v_bus + apart)
        self.low = 0.5 * (self.bus.v_bus - apart)


@dataclass
class _Kept:
    """What a run keeps at each of the controller's samples."""

    n: int
    record: int
    rows: dict[str, np.ndarray] = field(default_factory=dict)
    keep: dict[str, list] = field(default_factory=lambda: {"in": [], "out": []})

    def __post_init__(self) -> None:
        self.rows = {k: np.empty(self.n) for k in ("v", "i", "p", "up", "low", "n", "speed")}
        self.rows["lim"] = np.zeros(self.n, dtype=bool)


def forming3_through(g: Forming3Gains, bus: Halves, seconds: float, connected: Connected, *, record: int = 0):
    """The three-level output through a run of `seconds` with what is connected to it (loads,
    motors and power coming back), on a bus held at bus.v_bus in two halves. record: how many of
    the controller's samples to keep for the C's replay. Returns a Forming3."""
    _check("bus voltage", bus.v_bus)
    _check("half-bus capacitance", bus.c_half)
    _check("run's length", seconds)
    n = math.ceil(seconds / g.ts) + 1
    t = np.arange(n) * g.ts
    ctl, ac, split = (
        made(Forming3Controller, g, "inverter"),
        _Ac(g, connected.loads, connected.motors, connected.returned),
        _Split(bus),
    )
    duty = _duties(ac.vd - g.w * g.l_f * ac.iq, 0.0, 1.0, 0.0, bus.v_bus)
    refs = (2.0 * duty[0] - 1.0, 2.0 * duty[1] - 1.0, 2.0 * duty[2] - 1.0)
    kept = _Kept(n, record)
    h = g.ts / SUBSTEPS
    for k in range(n):
        c, s = math.cos(ctl.theta), math.sin(ctl.theta)
        od, oq = ac.load(t[k])
        measured = (_abc(ac.vd, ac.vq, c, s), _abc(ac.id, ac.iq, c, s), _abc(od, oq, c, s))
        applied = refs
        refs = ctl.step3(*measured, (split.up, split.low))
        if k < record:
            kept.keep["in"].append((*measured[0], *measured[1], *measured[2], split.up, split.low))
            kept.keep["out"].append(refs)
        ud, uq = _dq(*_made(applied, split.up, split.low), c, s)
        kept.rows["p"][k] = 1.5 * (ud * ac.id + uq * ac.iq)
        for sub in range(SUBSTEPS):
            split.step(applied, _abc(ac.id, ac.iq, c, s), h)
            ac.step(ud, uq, t[k] + sub * h, h)
        _keep_ac(kept, k, (ac, ctl, split))
    rows = kept.rows
    speed = rows["speed"] if connected.motors else None
    run = _AcRun(t, rows["v"], rows["i"], rows["lim"], speed, rows["p"])
    ran = _forming_figures(g, run, connected.motors, kept.keep if record else {})
    period = TWO_PI / g.w
    return Forming3(ran, _neutral(t, np.array([rows["up"], rows["low"]]), rows["n"], period, bus.v_bus))


def _keep_ac(kept: _Kept, k: int, now: tuple) -> None:
    ac, ctl, split = now
    rows = kept.rows
    rows["v"][k] = math.hypot(ac.vd, ac.vq) * math.sqrt(1.5)
    rows["i"][k] = math.hypot(ac.id, ac.iq)
    rows["lim"][k] = ctl.limited
    rows["up"][k], rows["low"][k], rows["n"][k] = split.up, split.low, split.i_n
    if ac.machines:
        first = ac.machines[0]
        rows["speed"][k] = first.speed / (ac.g.w / (first.m.poles / 2))


# ---------------------------------------------------------------------------------------------
# A drive's active front end on T-type legs.


@dataclass(frozen=True)
class TGains(fe_control.Gains):
    """A T-type active front end's controller: the two-level front end's figures and the
    neutral point's. Its C carries every one."""

    kp_np: float  # V of offset per V between the halves, times the legs' current, A
    s_knee: float  # A
    np_limit: float  # V
    a_np: float


def t_type_tuned(base: fe_control.Gains, c_half: float) -> TGains:
    """The T-type front end's gains: the front end's loops as they are tuned (`front_end.tuned`
    on three phases), the balance crossing over at the mains' frequency. c_half: each half of the
    link's capacitance, F (twice the whole link's)."""
    if base.phases != 3:
        raise Refusal("a T-type front end is fed from three phases, and these gains are for one")
    kp, knee, room, a = _balance(base.w0, base.ts, base.v_ref, c_half, base.i_max)
    return TGains(**vars(base), kp_np=kp, s_knee=knee, np_limit=room, a_np=a)


class TController(fe_control.Controller):
    """The T-type front end's controller as its C runs it: `slow` once every `gains.slow`
    samples, then `fast3l` every sample."""

    def __init__(self, gains: TGains, v_peak: float) -> None:
        super().__init__(gains, v_peak)
        self.gt = gains
        self.read = [0.0, 0.0]  # what the balance reads, filtered: the halves' difference, V, and the flow, A

    def fast3l(self, e_abc: tuple[float, float, float], i_abc: tuple[float, float, float],
               halves: tuple[float, float]) -> tuple[float, float, float]:  # fmt: skip
        """Each leg's three-level reference from the mains voltages (to neutral), the line
        currents (into the stage) and the link's two halves (V, upper and lower)."""
        va, vb, vc, err_d, err_q = self.asked3(e_abc, i_abc)
        refs, free = levels((va, vb, vc), (-i_abc[0], -i_abc[1], -i_abc[2]), halves, self.read, self.gt)
        self.turned(free, err_d, err_q)
        return refs


class _TStage:
    """Three T-type legs on a balanced mains and a link in two halves, averaged over a
    switching period. The line currents flow into the stage."""

    def __init__(self, g: TGains, peak: float, bus: Halves) -> None:
        self.g, self.peak, self.bus = g, peak, bus
        self.i = (0.0, 0.0, 0.0)
        self.refs = (0.0, 0.0, 0.0)
        self.up = 0.5 * (bus.v_bus + bus.offset)
        self.low = 0.5 * (bus.v_bus - bus.offset)
        self.i_n = 0.0

    def step(self, ctl: TController, angle: float, load: float, keep: dict | None) -> tuple[float, float]:
        """One sample with the inverter drawing `load` W from the link: the power drawn from the
        mains, W, and line a's current, A."""
        g, peak, up, low = self.g, self.peak, self.up, self.low
        e = (peak * math.sin(angle), peak * math.sin(angle - TWO_PI / 3.0), peak * math.sin(angle + TWO_PI / 3.0))
        applied = self.refs
        self.refs = ctl.fast3l(e, self.i, (up, low))
        if keep is not None:
            keep["in"].append((*e, *self.i))
            keep["out"].append(self.refs)
        u = _made(applied, up, low)
        mean = (u[0] + u[1] + u[2]) / 3.0
        ia, ib, ic = (i + g.ts * (volts - (x - mean)) / g.inductance for i, volts, x in zip(self.i, e, u, strict=True))
        self.i = (ia, ib, ic)
        top = sum(max(r, 0.0) * x for r, x in zip(applied, self.i, strict=True))
        bottom = sum(max(-r, 0.0) * x for r, x in zip(applied, self.i, strict=True))
        self.i_n = -_middle(applied, self.i)
        drawn = load / (up + low)
        self.up = up + g.ts * (top - drawn - self.bus.bleed) / self.bus.c_half
        self.low = low + g.ts * (-bottom - drawn) / self.bus.c_half
        return e[0] * ia + e[1] * ib + e[2] * ic, ia


@dataclass
class TLinked:
    """The link and the mains side through a run of a T-type front end: the link as any front
    end's, and its two halves (their times the settling periods before nought)."""

    link: fe_control.Linked
    neutral: Neutral

    @property
    def balanced(self) -> bool:
        return self.neutral.back is not None


def t_type_through(mains: Mains, g: TGains, bus: Halves, draw: fe_control.Draw, *, record: int = 0) -> TLinked:
    """The link through a run of what the inverter draws (draw), fed by a T-type front end
    from its settled state at the run's first power, after SETTLING periods of the mains.
    bus.v_bus is ignored: the link starts at the controller's set point. record: how many of
    the controller's samples to keep for the C's replay."""
    _check("half-bus capacitance", bus.c_half)
    ts, time, power = g.ts, np.asarray(draw.time, float), np.asarray(draw.power, float)
    before = fe_control.SETTLING / mains.f
    n = math.ceil((before + float(time[-1])) / ts) + 1
    t = np.arange(n) * ts - before
    load = np.interp(t, time, power, left=float(power[0]))
    peak = math.sqrt(2.0) * mains.v_phase
    ctl = TController(g, peak)
    ctl.settle(g.v_ref, float(power[0]))
    stage = _TStage(g, peak, replace(bus, v_bus=g.v_ref))
    rows = {k: np.zeros(n) for k in ("v", "p", "i", "up", "low", "n")}
    keep: dict[str, list] = {"slow": [], "up": [], "low": [], "p_ff": [], "p": [], "in": [], "out": []}
    floor, ceiling, collapsed = 0.5 * peak, 4.0 * g.v_ref, False
    for k in range(n):
        v_dc = stage.up + stage.low
        if k % g.slow == 0:
            ctl.slow(v_dc, load[k])
        kept = keep if k < record else None
        if kept is not None:
            kept["slow"].append(1 if k % g.slow == 0 else 0)
            kept["up"].append(stage.up)
            kept["low"].append(stage.low)
            kept["p_ff"].append(float(load[k]))
            kept["p"].append(ctl.p)
        rows["p"][k], rows["i"][k] = stage.step(ctl, g.w0 * t[k], float(load[k]), kept)
        v_dc = stage.up + stage.low
        if not (floor < v_dc < ceiling):
            collapsed = True  # as a two-level front end's: the rest of the run says nothing
            rows["v"][k:] = min(max(v_dc, floor), ceiling)
            rows["up"][k:], rows["low"][k:] = rows["v"][k] / 2.0, rows["v"][k] / 2.0
            break
        rows["v"][k], rows["up"][k], rows["low"][k], rows["n"][k] = v_dc, stage.up, stage.low, stage.i_n
    return _t_linked(mains, (t, rows), time, g, (keep if record else {}, collapsed))


def _t_linked(mains: Mains, waves: tuple, time: np.ndarray, g: TGains, ending: tuple[dict, bool]) -> TLinked:
    t, rows = waves
    recorded, collapsed = ending
    per = round(1.0 / (mains.f * g.ts))
    thd = fe_control._distortion(rows["i"][-per:]) if t.size > per and not collapsed else None
    found = fe_control._summed(mains, fe_control._Waves(t, rows["v"], rows["p"], rows["i"]), time, g.v_ref, thd)
    link = replace(found, recorded=recorded, collapsed=collapsed)
    run = t >= 0.0
    halves = np.array([rows["up"][run], rows["low"][run]])
    return TLinked(link, _neutral(t[run], halves, rows["n"][run], 1.0 / mains.f, g.v_ref))
