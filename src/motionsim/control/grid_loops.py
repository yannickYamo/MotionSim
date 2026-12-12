"""The control of an inverter on the grid, with the array, the battery and the link behind it.

Five things, each through time:

- A phase-locked loop finds the grid's angle: on three phases in the frame turning with the
  voltage, on one phase from the voltage and a copy of it a quarter period behind, made by a
  second-order generalised integrator.
- The inverter follows the grid: it makes its filter's current the one that gives the active
  and the reactive power asked, held to its current limit. On three phases the current is
  controlled in the turning frame, each axis freed of the other and the grid's voltage fed
  forward. On one phase a proportional-resonant controller acts on the current itself: turning
  one current into a frame needs a second, a quarter period late, and that delay would sit in
  the loop; the resonant term gives the same gain at the grid's frequency without it.
- One loop holds the DC link by the power sent to the grid, with the array's and the battery's
  power fed forward. Where the grid's share is at a limit the battery takes the difference, and
  past what the battery takes the array is held under its maximum.
- A maximum power point tracker (solar/mppt.py) steps the voltage a boost holds its array at.
- When the grid is lost the inverter stops following and makes its own AC for the backup loads
  (power_loops' forming controller).

Each controller is written out plainly, a sample at a time, in the order its C is written in
(codegen/grid_loops.py): the two are run side by side on the same samples. Each stage is
averaged over a switching period; the ripple at the switching frequency is worked out from the
duty cycles and the filter, not stepped through. The grid is stiff: it has no impedance of its
own, so the inverter's current does not move its voltage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from motionsim.control.power_loops import (
    SETTLED,
    SQRT3,
    SUBSTEPS,
    TWO_PI,
    Connected,
    LinearLoad,
    _check,
    _dq,
    _duties,
    _settled,
    forming_filter,
    forming_through,
    forming_tuned,
)
from motionsim.errors import Refusal
from motionsim.solar import mppt
from motionsim.solar.array import Array
from motionsim.solar.module import current_at
from motionsim.solar.sky import Day

# A phase-locked loop on the grid is usually given a bandwidth of 20 to 30 Hz and a damping of
# 0.707: faster, and the grid's harmonics and dips show in the angle; slower, and it is late.
PLL_BANDWIDTH = 25.0
PLL_DAMPING = 0.707
# The amplitude a loop reports is low-passed at this many times its bandwidth.
AMPLITUDE_FILTER = 4.0
# A loop is called locked within this of the grid's angle, rad.
LOCKED = math.radians(1.0)
# What a loop's figures are taken on: a jump of the phase, a step of the frequency (Hz), a fifth
# harmonic and a dip, as shares of the voltage.
JUMP = math.radians(30.0)
F_STEP = 1.0
FIFTH = 0.05
DIP = 0.2
# The current loop crosses over at this share of the sampling frequency.
CURRENT_LOOP = 1.0 / 15.0
# The current limit over the rated current's peak.
CURRENT_HEADROOM = 1.2
# A filter with a capacitor is taken as its two inductors in series where its resonance stands at
# least this many times over the current loop's crossover (and under half the switching frequency).
RESONANCE_CLEAR = 2.0
# The current is called settled within this share of the rated peak of the one asked.
FOLLOWED = 0.02
# A grid as distorted as is often met, an assumption: a fifth of 3 % and a seventh of 2 %.
DISTORTED = ((5, 0.03), (7, 0.02))
# The link's loop crosses over here, Hz: under twice the grid's frequency, which a one-phase
# inverter puts on its link.
LINK_LOOP = 20.0
# A limit passed for no longer than this, s, while a current loop moves to its new set point, is
# not counted as broken.
GRACE = 0.005
# The grid is called lost once its voltage or its frequency, as the phase-locked loop reports
# them, has stood outside these shares of the rated for DETECT_HOLD s. The windows are usual
# protection settings and an assumption; the time is the stated detection time, added to
# what the loop's own filters take to show the change.
WINDOW_V = (0.85, 1.10)
WINDOW_F = (0.95, 1.03)
DETECT_HOLD = 0.004
# A power relay opens in about this long, s.
RELAY_TIME = 0.010
# What the backup loads are taken to ride through, an assumption drawn as a curve of two points:
# a voltage under 70 % of the rated for no longer than 20 ms, and under 90 % for no longer
# than half a second.
RIDE_DEEP = (0.70, 0.020)
RIDE_SHALLOW = (0.90, 0.5)


@dataclass(frozen=True)
class Limits:
    """The limits a grid current's harmonics are set beside, as shares of the rated current: 5 %
    in all, 4 % for each odd harmonic under the 11th, 2 % under the 17th, 1.5 % under the
    23rd, 0.6 % under the 35th and 0.3 % from there, and a quarter of those for the even ones.

    These are the figures commonly cited from grid codes. They are limits to hold a run against,
    not a certification: a grid code names its own measurement, its own grid impedance and its own
    table, and none of that is modelled here.
    """

    total: float = 0.05
    odd: tuple[tuple[int, float], ...] = ((11, 0.04), (17, 0.02), (23, 0.015), (35, 0.006), (10**6, 0.003))
    even: float = 0.25

    def at(self, order: int) -> float:
        """The most the harmonic of this order is given, as a share of the rated current."""
        most = next(share for below, share in self.odd if order < below)
        return most if order % 2 else self.even * most


LIMITS = Limits()


def _wrapped(angle: float) -> float:
    """An angle brought within half a turn of nought."""
    return (angle + math.pi) % TWO_PI - math.pi


# ---------------------------------------------------------------------------------------------
# The grid, and the loops that find its angle.


@dataclass(frozen=True)
class Grid:
    """A grid of one or three phases: its voltage (V rms, line to line on three phases), its
    frequency (Hz) and its harmonics, each an order and a share of the fundamental."""

    phases: int
    v: float
    f: float
    harmonics: tuple[tuple[int, float], ...] = ()

    @property
    def peak(self) -> float:
        """V, the crest of a phase's voltage (to the neutral on three phases)."""
        return self.v * math.sqrt(2.0 / 3.0) if self.phases == 3 else self.v * math.sqrt(2.0)


@dataclass(frozen=True)
class Event:
    """What happens to the grid at `at` s and stays: its phase jumps (rad), its frequency
    steps (Hz), or its voltage dips by a share on every phase alike."""

    at: float
    jump: float = 0.0
    f_step: float = 0.0
    dip: float = 0.0


class _Wave:
    """The grid's voltages through time: its angle is advanced a step at a time."""

    def __init__(self, grid: Grid, events: tuple[Event, ...]) -> None:
        if grid.phases not in (1, 3):
            raise Refusal(f"a grid has one phase or three, and {grid.phases} was given")
        self.grid, self.events = grid, events
        self.theta = 0.0
        self.shifts = (0.0, -TWO_PI / 3.0, TWO_PI / 3.0) if grid.phases == 3 else (0.0,)

    def at(self, time: float) -> tuple[float, ...]:
        """Each phase's voltage now, V."""
        size = self.grid.peak * (1.0 - sum(e.dip for e in self.events if time >= e.at))
        out = []
        for shift in self.shifts:
            angle = self.theta + shift
            wave = math.cos(angle) + sum(share * math.cos(order * angle) for order, share in self.grid.harmonics)
            out.append(size * wave)
        return tuple(out)

    def advance(self, time: float, h: float) -> None:
        f = self.grid.f + sum(e.f_step for e in self.events if time >= e.at)
        self.theta += TWO_PI * f * h
        self.theta += sum(e.jump for e in self.events if time < e.at <= time + h)


@dataclass(frozen=True)
class PllGains:
    """A phase-locked loop, tuned for a grid: every figure its C carries."""

    ts: float  # s, the sample period
    w0: float  # rad/s, the grid's rated frequency
    v_nom: float  # V, the crest of a phase's rated voltage
    kp: float  # rad/s for a voltage across the frame of the whole rated crest
    ki: float  # the same, per sample
    k: float  # the quadrature generator's gain (one phase only)
    a_v: float  # the reported amplitude's low pass: its share a sample

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


def pll_tuned(grid: Grid, f_s: float, bandwidth: float = PLL_BANDWIDTH) -> PllGains:
    """The gains for a phase-locked loop by rule: its natural frequency at `bandwidth` Hz with
    a damping of 0.707, and on one phase a quadrature generator of gain √2, the usual one. The
    voltage is divided by the rated crest, so a dip lowers the loop's gain by its share."""
    _check("sampling frequency", f_s)
    _check("loop's bandwidth", bandwidth)
    if f_s < 40.0 * grid.f:
        raise Refusal(f"the grid is sampled at least forty times a period, and {f_s:g} Hz was given")
    ts = 1.0 / f_s
    wn = TWO_PI * bandwidth
    return PllGains(
        ts=ts,
        w0=TWO_PI * grid.f,
        v_nom=grid.peak,
        kp=2.0 * PLL_DAMPING * wn,
        ki=wn * wn * ts,
        k=math.sqrt(2.0),
        a_v=1.0 - math.exp(-AMPLITUDE_FILTER * wn * ts),
    )


class SrfPll:
    """The three-phase loop as its C runs it: `step` every sample. The voltages are turned into
    the frame at the angle held; what is left across the frame is the error a PI drives to
    nought by the frame's speed."""

    def __init__(self, gains: PllGains) -> None:
        self.g = gains
        self.theta = 0.0  # rad, the angle held, from nought to a turn
        self.x = 0.0  # the integrator, rad/s
        self.w = gains.w0  # rad/s, the frequency reported
        self.v = gains.v_nom  # V, the amplitude reported

    def step(self, va: float, vb: float, vc: float) -> float:
        """The grid's angle at this sample (rad) from the three voltages to the neutral."""
        g = self.g
        c, s = math.cos(self.theta), math.sin(self.theta)
        vd, vq = _dq(va, vb, vc, c, s)
        e = vq / g.v_nom
        w = g.w0 + g.kp * e + self.x
        now = self.theta
        self.x = self.x + g.ki * e
        self.w = g.w0 + self.x
        self.v = self.v + g.a_v * (vd - self.v)
        self.theta = self.theta + w * g.ts
        if self.theta >= TWO_PI:
            self.theta = self.theta - TWO_PI
        elif self.theta < 0.0:
            self.theta = self.theta + TWO_PI
        return now


class SogiPll:
    """The one-phase loop as its C runs it: `step` every sample. A second-order generalised
    integrator, tuned to the frequency the loop holds, gives the voltage's fundamental (va) and
    a copy a quarter period behind it (vb); the pair is turned into the frame as two of three
    phases' would be. The integrator is stepped by the trapezoid rule, so its two outputs stand
    a quarter period apart at the frequency it is tuned to, whatever the sample period."""

    def __init__(self, gains: PllGains) -> None:
        self.g = gains
        # It starts as a rated grid at nought of its angle left it one sample before.
        back = gains.w0 * gains.ts
        self.va = gains.v_nom * math.cos(back)  # V, the fundamental
        self.vb = -gains.v_nom * math.sin(back)  # V, a quarter period behind it
        self.last = self.va  # V, the last sample
        self.theta = 0.0
        self.x = 0.0
        self.w = gains.w0
        self.v = gains.v_nom

    def step(self, v: float) -> float:
        """The grid's angle at this sample (rad) from its voltage."""
        g = self.g
        a = 0.5 * g.ts * self.w
        r1 = (1.0 - g.k * a) * self.va - a * self.vb + g.k * a * (v + self.last)
        r2 = a * self.va + self.vb
        det = 1.0 + g.k * a + a * a
        self.va = (r1 - a * r2) / det
        self.vb = (a * r1 + (1.0 + g.k * a) * r2) / det
        self.last = v
        c, s = math.cos(self.theta), math.sin(self.theta)
        vd = c * self.va + s * self.vb
        vq = -s * self.va + c * self.vb
        e = vq / g.v_nom
        w = g.w0 + g.kp * e + self.x
        now = self.theta
        self.x = self.x + g.ki * e
        self.w = g.w0 + self.x
        self.v = self.v + g.a_v * (vd - self.v)
        self.theta = self.theta + w * g.ts
        if self.theta >= TWO_PI:
            self.theta = self.theta - TWO_PI
        elif self.theta < 0.0:
            self.theta = self.theta + TWO_PI
        return now


def pll_for(gains: PllGains, phases: int) -> SrfPll | SogiPll:
    return SrfPll(gains) if phases == 3 else SogiPll(gains)


@dataclass
class Locked:
    """A phase-locked loop through a run."""

    t: np.ndarray  # s
    error: np.ndarray  # rad, the angle held less the grid's
    f: np.ndarray  # Hz, the frequency reported
    v: np.ndarray  # V, the amplitude reported
    recorded: dict[str, list] = field(default_factory=dict)


def pll_through(g: PllGains, grid: Grid, events: tuple[Event, ...], seconds: float, *, record: int = 0) -> Locked:
    """The loop through `seconds` of the grid and what happens to it, from locked. record: how
    many of its samples to keep for the C's replay."""
    _check("run's length", seconds)
    n = math.ceil(seconds / g.ts) + 1
    t = np.arange(n) * g.ts
    wave, pll = _Wave(grid, events), pll_for(g, grid.phases)
    error, f, v = np.empty(n), np.empty(n), np.empty(n)
    keep: dict[str, list] = {"in": [], "out": []}
    for k in range(n):
        volts = wave.at(t[k])
        theta = pll.step(*volts)
        if k < record:
            keep["in"].append(volts)
            keep["out"].append((theta, pll.w, pll.v))
        error[k], f[k], v[k] = _wrapped(theta - wave.theta), pll.w / TWO_PI, pll.v
        wave.advance(t[k], g.ts)
    return Locked(t, error, f, v, keep if record else {})


@dataclass(frozen=True)
class PllFigures:
    """What a phase-locked loop does with what a grid does to it."""

    lock: float | None  # s after a jump of 30° until the angle stays within 1°; None: it does not
    steady: float  # rad, the angle's error on a clean grid, at its largest over the last period
    f_error: float  # Hz, the frequency's error a tenth of a second after it stepped by 1 Hz
    f_peak: float  # rad, the angle's error at its largest after that step
    fifth: float  # rad, what a fifth harmonic of 5 % leaves in the angle, at its largest
    dip: float  # rad, the angle's error at its largest after a dip of 20 %


def pll_figures(grid: Grid, f_s: float, bandwidth: float = PLL_BANDWIDTH) -> PllFigures:
    """The loop's figures from five short runs: a clean grid, a jump of its phase, a step of its
    frequency, a fifth harmonic and a dip on every phase alike."""
    g = pll_tuned(grid, f_s, bandwidth)
    clean = Grid(grid.phases, grid.v, grid.f)
    period = round(f_s / grid.f)
    at = 0.02
    still = pll_through(g, clean, (), 0.06)
    jumped = pll_through(g, clean, (Event(at, jump=JUMP),), at + 0.15)
    stepped = pll_through(g, clean, (Event(at, f_step=F_STEP),), at + 0.1)
    bent = pll_through(g, Grid(grid.phases, grid.v, grid.f, ((5, FIFTH),)), (), 0.12)
    dipped = pll_through(g, clean, (Event(at, dip=DIP),), at + 0.1)
    away = np.flatnonzero((np.abs(jumped.error) > LOCKED) & (jumped.t > at))
    lock: float | None = 0.0
    if away.size:
        lock = None if away[-1] == jumped.t.size - 1 else float(jumped.t[away[-1] + 1] - at)
    return PllFigures(
        lock=lock,
        steady=float(np.max(np.abs(still.error[-period:]))),
        f_error=float(abs(stepped.f[-1] - (grid.f + F_STEP))),
        f_peak=float(np.max(np.abs(stepped.error))),
        fifth=float(np.max(np.abs(bent.error[-period:]))),
        dip=float(np.max(np.abs(dipped.error))),
    )


# ---------------------------------------------------------------------------------------------
# The inverter following the grid.


@dataclass(frozen=True)
class Filter:
    """What stands between the bridge and the grid on each phase: an inductor alone, or an
    inductor, a capacitor to the neutral and a second inductor on the grid's side."""

    l_inv: float  # H, on the bridge's side
    l_grid: float = 0.0  # H, on the grid's side
    c: float = 0.0  # F
    r: float = 0.0  # Ω in series, the inductors' own

    @property
    def series(self) -> float:
        """H the current loop sees under the resonance: the two inductors in series."""
        return self.l_inv + self.l_grid

    @property
    def resonance(self) -> float | None:
        """Hz the capacitor rings at with the two inductors; None for an inductor alone."""
        if self.c <= 0.0 or self.l_grid <= 0.0:
            return None
        return math.sqrt(self.series / (self.l_inv * self.l_grid * self.c)) / TWO_PI

    def passed(self, f: float) -> float:
        """The share of a ripple of f Hz in the bridge's inductor that reaches the grid: the
        capacitor takes the rest."""
        if self.resonance is None:
            return 1.0
        return 1.0 / abs(1.0 - (TWO_PI * f) ** 2 * self.l_grid * self.c)


def following_filter(kva: float, grid: Grid) -> Filter:
    """A usual filter for an inverter of kva on this grid: 6 % of the base impedance in the
    bridge's inductor, 2 % in the grid's, and 3 % of the rated power in the capacitor's
    reactive power."""
    _check("inverter's rating", kva)
    z = grid.v * grid.v / (kva * 1e3)
    w = TWO_PI * grid.f
    return Filter(l_inv=0.06 * z / w, l_grid=0.02 * z / w, c=0.03 / (z * w))


@dataclass(frozen=True)
class Inverter:
    """An inverter on a grid: its rating, its bus, its switching frequency (which it is sampled
    at) and its filter."""

    grid: Grid
    kva: float
    v_bus: float  # V
    f_sw: float  # Hz
    filt: Filter

    @property
    def i_rated(self) -> float:
        """A, the crest of a phase's current at the rating."""
        rms = self.kva * 1e3 / (SQRT3 * self.grid.v) if self.grid.phases == 3 else self.kva * 1e3 / self.grid.v
        return math.sqrt(2.0) * rms

    @property
    def per_amp(self) -> float:
        """W for each ampere (crest) along a voltage of one volt (crest): 3/2 on three phases,
        1/2 on one."""
        return 1.5 if self.grid.phases == 3 else 0.5


def inverter_for(kva: float, grid: Grid, f_sw: float = 16e3) -> Inverter:
    """An inverter of kva on this grid with usual figures: the filter of `following_filter` and
    a bus 30 % over the crest of the line voltage on three phases, 25 % over the phase's on
    one."""
    v_bus = 1.3 * math.sqrt(2.0) * grid.v if grid.phases == 3 else 1.25 * math.sqrt(2.0) * grid.v
    return Inverter(grid, kva, v_bus, f_sw, following_filter(kva, grid))


@dataclass(frozen=True)
class FollowingGains:
    """A grid-following current controller, tuned for a filter: every figure its C carries.
    Voltages and currents are crests of a phase."""

    ts: float
    w: float  # rad/s, the grid's rated frequency
    l: float  # H, the filter as the loop sees it
    v_nom: float  # V
    per_amp: float  # W for each ampere along a volt
    kp: float  # V per A
    ki: float  # V per A per sample: the integrators' on three phases, the resonant term's on one
    i_limit: float  # A

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


def following_tuned(inv: Inverter, i_limit: float | None = None) -> FollowingGains:
    """The gains for an inverter following its grid by rule: the current loop at a fifteenth of
    the sampling frequency, its zero (or its resonant term, on one phase) a tenth of that.
    i_limit: the most current, A crest; 1.2 times the rated where none is given."""
    for name, value in (("filter inductance", inv.filt.series), ("switching frequency", inv.f_sw), ("bus", inv.v_bus)):
        _check(name, value)
    ts = 1.0 / inv.f_sw
    w_i = TWO_PI * CURRENT_LOOP * inv.f_sw
    kp = w_i * inv.filt.series
    return FollowingGains(
        ts=ts,
        w=TWO_PI * inv.grid.f,
        l=inv.filt.series,
        v_nom=inv.grid.peak,
        per_amp=inv.per_amp,
        kp=kp,
        ki=kp * (w_i / 10.0) * ts,
        i_limit=CURRENT_HEADROOM * inv.i_rated if i_limit is None else _check("current limit", i_limit),
    )


def resonance_said(inv: Inverter) -> tuple[bool, str]:
    """Whether the filter may be taken as its inductors in series, and why, in a sentence."""
    f_res, cross = inv.filt.resonance, CURRENT_LOOP * inv.f_sw
    if f_res is None:
        return True, "the filter is an inductor alone: it has no resonance"
    clear = RESONANCE_CLEAR * cross <= f_res <= 0.5 * inv.f_sw
    where = f"the filter rings at {f_res:.0f} Hz, the current loop crosses over at {cross:.0f} Hz"
    if clear:
        return True, f"{where}: under the resonance the filter is its two inductors in series, as the loop takes it"
    return False, f"{where} and the bridge switches at {inv.f_sw:.0f} Hz: the resonance is too near one of the two"


def reactive_for(p: float, power_factor: float, *, absorbed: bool = False) -> float:
    """var to ask beside p W for this power factor: given to the grid, or taken from it."""
    if not 0.0 < power_factor <= 1.0:
        raise Refusal(f"a power factor is above nought and at most 1, and {power_factor!r} was given")
    q = abs(p) * math.tan(math.acos(power_factor))
    return -q if absorbed else q


def current_asked(g: FollowingGains, p: float, q: float, v: float) -> tuple[float, float, bool]:
    """The current (along the voltage, across it; A crest) that gives p W and q var into a grid
    whose voltage's crest is v, and whether it met the limit. Past the limit its size is held and
    its direction kept: the power factor stays, both powers fall. The voltage is taken as no
    less than half the rated, so a deep dip does not ask for a current without end."""
    held = max(v, 0.5 * g.v_nom)
    i_d = p / (g.per_amp * held)
    i_q = -q / (g.per_amp * held)
    size = math.sqrt(i_d * i_d + i_q * i_q)
    limited = size > g.i_limit
    if limited:
        i_d = i_d * g.i_limit / size
        i_q = i_q * g.i_limit / size
    return i_d, i_q, limited


class FollowingController:
    """The three-phase current controller as its C runs it: `step` every sample."""

    def __init__(self, gains: FollowingGains) -> None:
        self.g = gains
        self.xd = self.xq = 0.0  # the integrators, V
        self.full = False  # the last sample asked for more voltage than the bus gives

    def step(self, v: tuple[float, ...], i: tuple[float, ...], theta: float,
             i_d: float, i_q: float, v_bus: float) -> tuple[float, float, float]:  # fmt: skip
        """Each leg's duty cycle from the grid's voltages (to neutral), the filter's currents
        (out of the bridge), the grid's angle, the current asked along and across the voltage,
        and the bus voltage."""
        g = self.g
        c, s = math.cos(theta), math.sin(theta)
        vd, vq = _dq(v[0], v[1], v[2], c, s)
        idd, iq = _dq(i[0], i[1], i[2], c, s)
        ed = i_d - idd
        eq = i_q - iq
        wl = g.w * g.l
        # The grid's voltage fed forward, and each axis freed of what the other's current drops.
        ud = vd - wl * iq + g.kp * ed + self.xd
        uq = vq + wl * idd + g.kp * eq + self.xq
        most = v_bus / SQRT3
        big = math.sqrt(ud * ud + uq * uq)
        self.full = big > most
        if self.full:
            ud = ud * most / big
            uq = uq * most / big
        else:
            self.xd = self.xd + g.ki * ed
            self.xq = self.xq + g.ki * eq
        return _duties(ud, uq, c, s, v_bus)


class ResonantController:
    """The one-phase current controller as its C runs it: `step` every sample. Its resonant
    term is a pair of integrators turning at the grid's rated frequency (y, and z a quarter period
    behind), stepped by the trapezoid rule; it is not moved with the grid's frequency."""

    def __init__(self, gains: FollowingGains) -> None:
        self.g = gains
        self.y = self.z = 0.0  # the resonant term, V
        self.full = False

    def step(self, v: float, i: float, theta: float, i_d: float, i_q: float, v_bus: float) -> float:
        """The bridge's voltage as a share of its bus (−1 to 1) from the grid's voltage, the
        filter's current (out of the bridge), the grid's angle, the current asked along and
        across the voltage, and the bus voltage."""
        g = self.g
        c, s = math.cos(theta), math.sin(theta)
        e = i_d * c - i_q * s - i
        u = v + g.kp * e + self.y
        m = u / v_bus
        m_sat = min(max(m, -1.0), 1.0)
        self.full = m != m_sat
        if not self.full:
            a = 0.5 * g.w * g.ts
            r1 = self.y - a * self.z + g.ki * e
            r2 = a * self.y + self.z
            self.y = (r1 - a * r2) / (1.0 + a * a)
            self.z = (a * r1 + r2) / (1.0 + a * a)
        return m_sat


def ripple_ms(duties: tuple[float, ...], v_bus: float, l: float, f_sw: float) -> float:
    """A², the mean square over one switching period of the ripple in the first leg's inductor,
    from the legs' duty cycles (three legs on three phases; two on one phase, the inductor
    between them). Each leg is high for its duty cycle, centred in the period: the inductor's
    voltage less its mean is a staircase, its current straight lines between the legs' turns,
    and the square of a straight line has a closed integral. No switching instant is stepped."""
    weights = (2.0 / 3.0, -1.0 / 3.0, -1.0 / 3.0) if len(duties) == 3 else (1.0, -1.0)
    half = 0.5 / f_sw
    mean = sum(w * d for w, d in zip(weights, duties, strict=True))
    turns = sorted((1.0 - d, w) for w, d in zip(weights, duties, strict=True))
    level = i = last = total = 0.0
    for share, weight in [*turns, (1.0, 0.0)]:
        dt = (share - last) * half
        after = i + (level - mean) * v_bus / l * dt
        total += dt * (i * i + i * after + after * after) / 3.0
        i, last, level = after, share, level + weight
    return total / half


@dataclass(frozen=True)
class Asked:
    """What is asked of the inverter through a run: the active and the reactive power into the
    grid at each instant, held until the next."""

    time: np.ndarray  # s
    p: np.ndarray  # W
    q: np.ndarray  # var, given to the grid (negative: taken from it)


@dataclass(frozen=True)
class Island:
    """The grid lost at `at` s, the inverter left on a load of `ohms` on each phase."""

    at: float
    ohms: float


def _at(time: np.ndarray, values: np.ndarray, t: np.ndarray) -> np.ndarray:
    """A series held between its instants, at each of the controller's samples."""
    idx = np.searchsorted(time, t, side="right") - 1
    return np.asarray(values, dtype=float)[np.clip(idx, 0, len(values) - 1)]


class _Stepped:
    """An inverter following its grid, stepped a sample of its controller at a time: the loop
    that finds the angle, the current controller, and the filter's current on each phase."""

    def __init__(self, inv: Inverter, events: tuple[Event, ...], island: Island | None) -> None:
        self.inv, self.island = inv, island
        self.three = inv.grid.phases == 3
        self.g = following_tuned(inv)
        self.wave = _Wave(inv.grid, events)
        self.pll = pll_for(pll_tuned(inv.grid, inv.f_sw), inv.grid.phases)
        self.three_ctl, self.one_ctl = FollowingController(self.g), ResonantController(self.g)
        self.i = [0.0] * inv.grid.phases
        self.out: tuple[float, ...] = (0.5, 0.5, 0.5) if self.three else (0.0,)
        self.keep: dict[str, list] = {"in": [], "out": []}

    def volts(self, time: float) -> tuple[float, ...]:
        if self.island is not None and time >= self.island.at:
            return tuple(self.island.ohms * i for i in self.i)
        return self.wave.at(time)

    def made(self, out: tuple[float, ...]) -> tuple[float, ...]:
        """The voltage each phase's inductor is given by the bridge, V."""
        if not self.three:
            return (out[0] * self.inv.v_bus,)
        mean = (out[0] + out[1] + out[2]) / 3.0
        return tuple((x - mean) * self.inv.v_bus for x in out)

    def legs(self, out: tuple[float, ...]) -> tuple[float, ...]:
        """The legs' duty cycles: on one phase, the two of a bridge switched one leg against
        the other."""
        return out if self.three else (0.5 + 0.5 * out[0], 0.5 - 0.5 * out[0])

    def sample(self, time: float, p: float, q: float, record: bool) -> tuple[float, float, float, bool]:
        """One sample of the controller and the filter through it: the angle held, the current
        asked along and across the voltage, and whether it met the limit."""
        inv, v, i = self.inv, self.volts(time), tuple(self.i)
        theta = self.pll.step(*v)
        i_d, i_q, limited = current_asked(self.g, p, q, self.pll.v)
        applied = self.out
        if self.three:
            self.out = self.three_ctl.step(v, i, theta, i_d, i_q, inv.v_bus)
        else:
            self.out = (self.one_ctl.step(v[0], i[0], theta, i_d, i_q, inv.v_bus),)
        if record:
            self.keep["in"].append((*v, *i, theta, p, q, self.pll.v, inv.v_bus))
            self.keep["out"].append((*self.out, i_d, i_q))
        u, h = self.made(applied), self.g.ts / SUBSTEPS
        for sub in range(SUBSTEPS):
            now = self.volts(time + sub * h)
            across = [a - b for a, b in zip(u, now, strict=True)]
            # Three wires carry no current in common: what the three voltages share drives none.
            shared = sum(across) / 3.0 if self.three else 0.0
            for x, drop in enumerate(across):
                self.i[x] += h * (drop - shared - inv.filt.r * self.i[x]) / inv.filt.series
            self.wave.advance(time + sub * h, h)
        return theta, i_d, i_q, limited


@dataclass
class Following:
    """An inverter following its grid through a run. The currents are the first phase's."""

    t: np.ndarray  # s
    i: np.ndarray  # A, the filter's current, averaged over a switching period
    i_ref: np.ndarray  # A, the one asked
    i_asked: np.ndarray  # A, the crest of the one asked
    v: np.ndarray  # V, the grid's voltage at the inverter
    power: np.ndarray  # W into the grid, all phases
    limited: np.ndarray  # where the current asked for was at its limit
    ripple: np.ndarray  # A², the mean square of the switching ripple in the bridge's inductor
    v_seen: np.ndarray  # V, the amplitude the phase-locked loop reports
    f_seen: np.ndarray  # Hz, the frequency it reports
    settle: float | None  # s from the last change of what is asked until the current stays within 2 %
    recorded: dict[str, list] = field(default_factory=dict)


def following_through(
    inv: Inverter, asked: Asked, events: tuple[Event, ...] = (), *, island: Island | None = None, record: int = 0
) -> Following:
    """The inverter through a run of what is asked of it, on its grid and what happens to it.
    island: the grid lost, and the load the inverter is left on. record: how many of the
    controller's samples to keep for the C's replay."""
    ts = 1.0 / inv.f_sw
    n = math.ceil(float(asked.time[-1]) / ts) + 1
    t = np.arange(n) * ts
    p, q = _at(asked.time, asked.p, t), _at(asked.time, asked.q, t)
    run = _Stepped(inv, events, island)
    names = ("i", "i_ref", "i_asked", "v", "power", "ripple", "v_seen", "f_seen")
    out = {name: np.empty(n) for name in names}
    limited = np.zeros(n, dtype=bool)
    for k in range(n):
        volts = run.volts(t[k])
        out["v"][k], out["i"][k] = volts[0], run.i[0]
        out["power"][k] = sum(a * b for a, b in zip(volts, run.i, strict=True))
        out["ripple"][k] = ripple_ms(run.legs(run.out), inv.v_bus, inv.filt.l_inv, inv.f_sw)
        theta, i_d, i_q, limited[k] = run.sample(t[k], float(p[k]), float(q[k]), k < record)
        out["i_ref"][k], out["i_asked"][k] = i_d * math.cos(theta) - i_q * math.sin(theta), math.hypot(i_d, i_q)
        out["v_seen"][k], out["f_seen"][k] = run.pll.v, run.pll.w / TWO_PI
    moved = (np.diff(np.asarray(asked.p, dtype=float)) != 0) | (np.diff(np.asarray(asked.q, dtype=float)) != 0)
    changes = np.asarray(asked.time, dtype=float)[1:][moved]
    off = out["i"] - out["i_ref"]
    settle = _settled(t, off + inv.i_rated, inv.i_rated, FOLLOWED, changes)
    return Following(t=t, limited=limited, settle=settle, recorded=run.keep if record else {}, **out)


@dataclass(frozen=True)
class Distortion:
    """The grid current's distortion over a run's last period, set beside `LIMITS`."""

    p: float  # W into the grid
    q: float  # var given to the grid
    thd: float  # the harmonics up to the 40th, as a share of the fundamental
    tdd: float  # the same, as a share of the rated current
    harmonics: tuple[float, ...]  # each from the 2nd to the 40th, as a share of the rated current
    ripple: float  # the switching ripple that reaches the grid, rms, as a share of the rated current
    total: float  # the harmonics and the ripple together, as a share of the rated current
    over: tuple[int, ...]  # the orders past their limit
    within: bool  # the total and every harmonic within the limits: limits, not certified


def distortion(inv: Inverter, run: Following, limits: Limits = LIMITS) -> Distortion:
    """The distortion of a run's last period. The harmonics are those of the current averaged
    over a switching period, which is what the grid's own distortion and the loop leave; the
    switching ripple is added from the duty cycles and the bridge's inductor, less what the
    filter's capacitor takes, at the switching frequency on three phases and twice it on one."""
    points = 400
    period = 1.0 / inv.grid.f
    if run.t[-1] < period:
        raise Refusal("the distortion is taken over the run's last period of the grid: the run is shorter")
    at = run.t[-1] - period + np.arange(points) * period / points
    i_parts = np.fft.rfft(np.interp(at, run.t, run.i)) * 2.0 / points
    v_parts = np.fft.rfft(np.interp(at, run.t, run.v)) * 2.0 / points
    apparent = inv.per_amp * v_parts[1] * np.conj(i_parts[1])
    shares = np.abs(i_parts[2:41]) / inv.i_rated
    first = float(abs(i_parts[1]))
    tdd = float(np.sqrt(np.sum(shares**2)))
    f_ripple = inv.f_sw if inv.grid.phases == 3 else 2.0 * inv.f_sw
    last = run.t >= run.t[-1] - period
    ripple = math.sqrt(float(np.mean(run.ripple[last]))) * inv.filt.passed(f_ripple) / (inv.i_rated / math.sqrt(2.0))
    total = math.hypot(tdd, ripple)
    over = tuple(order for order, share in enumerate(shares, 2) if share > limits.at(order))
    return Distortion(
        p=float(apparent.real),
        q=float(apparent.imag),
        thd=tdd * inv.i_rated / first if first > 0.0 else 0.0,
        tdd=tdd,
        harmonics=tuple(float(x) for x in shares),
        ripple=ripple,
        total=total,
        over=over,
        within=not over and total <= limits.total,
    )


@dataclass(frozen=True)
class FollowingFigures:
    """What an inverter following its grid does: a step of its power on a clean grid, and its
    current's distortion on a distorted one (`DISTORTED`) at the rated power and at a fifth."""

    settle: float | None  # s for a step from a fifth of the rated power to the whole
    error: float  # the power's error at the end, as a share of the rated
    rated: Distortion
    fifth: Distortion
    clear: bool  # the filter may be taken as its inductors in series
    said: str  # why


def following_figures(inv: Inverter) -> FollowingFigures:
    """The inverter's figures from three short runs at a power factor of one."""
    rated = inv.kva * 1e3
    periods = 1.0 / inv.grid.f
    nought = np.zeros(3)
    step = Asked(np.array([0.0, 2.0 * periods, 4.0 * periods]), np.array([0.2, 1.0, 1.0]) * rated, nought)
    clean = Inverter(Grid(inv.grid.phases, inv.grid.v, inv.grid.f), inv.kva, inv.v_bus, inv.f_sw, inv.filt)
    stepped = following_through(clean, step)
    bent = Inverter(Grid(inv.grid.phases, inv.grid.v, inv.grid.f, DISTORTED), inv.kva, inv.v_bus, inv.f_sw, inv.filt)
    found = []
    for share in (1.0, 0.2):
        hold = Asked(np.array([0.0, 4.0 * periods]), np.array([share, share]) * rated, np.zeros(2))
        found.append(distortion(bent, following_through(bent, hold)))
    clear, said = resonance_said(inv)
    return FollowingFigures(
        settle=stepped.settle,
        error=abs(distortion(clean, stepped).p - rated) / rated,
        rated=found[0],
        fifth=found[1],
        clear=clear,
        said=said,
    )


# ---------------------------------------------------------------------------------------------
# The DC link between the array, the battery and the grid.


@dataclass(frozen=True)
class LinkGains:
    """The link's controller, tuned for a link: every figure its C carries."""

    ts: float
    v_ref: float  # V, the link held
    v_nom: float  # V, the crest of the grid's rated voltage
    kp: float  # W per V
    ki: float  # W per V per sample
    per_amp: float  # W for each ampere (crest) along a volt (crest) of the grid
    i_limit: float  # A crest, the most the inverter carries
    p_charge: float  # W, the most the battery takes
    p_discharge: float  # W, the most it gives

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


@dataclass(frozen=True)
class Store:
    """What the battery takes and gives at the most, W, as its converter and its BMS leave it."""

    p_charge: float
    p_discharge: float


def usual_link(inv: Inverter) -> float:
    """F, a usual link for the inverter, an assumption: on one phase, what holds the ripple at
    twice the grid's frequency to 5 % of the bus, crest to crest, at the rated power; on three,
    which have none, 50 µF for each kW."""
    if inv.grid.phases == 3:
        return 50e-6 * inv.kva
    return inv.kva * 1e3 / (TWO_PI * inv.grid.f * inv.v_bus * inv.v_bus * 0.05)


def link_tuned(inv: Inverter, capacitance: float, store: Store) -> LinkGains:
    """The gains for the link's loop by rule: its crossover at 20 Hz, its zero a quarter of
    that. The inverter's current limit is the one its current controller holds."""
    _check("link's capacitance", capacitance)
    for name, value in (("battery's charging power", store.p_charge), ("its discharging power", store.p_discharge)):
        if not (math.isfinite(value) and value >= 0.0):
            raise Refusal(f"the {name} is nought or more, and {value!r} was given")
    ts = 1.0 / inv.f_sw
    w_v = TWO_PI * LINK_LOOP
    kp = w_v * capacitance * inv.v_bus
    return LinkGains(
        ts=ts,
        v_ref=inv.v_bus,
        v_nom=inv.grid.peak,
        kp=kp,
        ki=kp * (w_v / 4.0) * ts,
        per_amp=inv.per_amp,
        i_limit=CURRENT_HEADROOM * inv.i_rated,
        p_charge=store.p_charge,
        p_discharge=store.p_discharge,
    )


class LinkController:
    """The link's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: LinkGains) -> None:
        self.g = gains
        self.x = 0.0  # the integrator, W
        self.limited = False  # the grid's share is at a limit
        self.short = False  # the grid and the battery together give less than the link is losing

    def step(self, v_link: float, v_grid: float, p_pv: float, p_batt: float, most: float) -> tuple[float, float, float]:
        """From the link's voltage, the grid's (crest), the array's power into the link (W), the
        power the battery is set to give (W; negative: to take) and the most the inverter may
        send out (W: the export limit and what the loads behind the meter draw): the active
        current asked of the inverter (A crest), the power asked of the battery, and the most
        the array is let give."""
        g = self.g
        e = g.v_ref - v_link
        u = g.kp * e + self.x
        # What the array and the battery put in goes out, less what the link needs to come back.
        out = p_pv + p_batt - u
        room = g.per_amp * v_grid * g.i_limit
        top = min(most, room)
        p_grid = min(max(out, -room), top)
        # The battery takes what the grid's share cannot.
        b = p_batt - (out - p_grid)
        b_sat = min(max(b, -g.p_charge), g.p_discharge)
        self.limited = out != p_grid
        self.short = b > b_sat
        # The integrator stops where neither can give what the link is short of.
        if not (self.short and e > 0.0):
            self.x = self.x + g.ki * e
        # Past what both take, the array is held to it: its tracker leaves the maximum.
        return p_grid / (g.per_amp * v_grid), b_sat, top + g.p_charge + u


@dataclass(frozen=True)
class Site:
    """What a site does through a run, each held until the next instant."""

    time: np.ndarray  # s
    p_pv: np.ndarray  # W the array gives at its maximum power point
    p_load: np.ndarray  # W the loads behind the meter draw
    export: np.ndarray  # W, the most the site may send to the grid
    p_batt: np.ndarray  # W the battery is set to give (negative: to take)


@dataclass(frozen=True)
class Lags:
    """How far each stage's power stands behind what is asked of it, as a first-order lag, s:
    each stage's own current loop is taken as closed and at its crossover, an assumption."""

    grid: float = 1.0 / (TWO_PI * CURRENT_LOOP * 16e3)
    battery: float = 0.5e-3
    array: float = 2e-3


@dataclass
class Link:
    """The link and the powers around it through a run."""

    t: np.ndarray
    v: np.ndarray  # V
    p_grid: np.ndarray  # W the inverter sends out
    p_export: np.ndarray  # W past the meter: the inverter's less the loads'
    p_batt: np.ndarray  # W the battery gives
    p_pv: np.ndarray  # W the array gives
    v_ref: float
    deviation: float  # the link's furthest from its set point, as a share of it
    settle: float | None  # s from the site's last change until the link stays within 1 %
    curtailed: float  # J the array was held from giving
    broken: tuple[str, ...]  # the limits passed for longer than the grace: none, where it is empty
    recorded: dict[str, list] = field(default_factory=dict)


def _longest(mask: np.ndarray) -> int:
    """The longest run of samples at which the mask holds."""
    best = run = 0
    for held in mask.tolist():
        run = run + 1 if held else 0
        best = max(best, run)
    return best


def link_through(g: LinkGains, capacitance: float, site: Site, *, lags: Lags | None = None, record: int = 0) -> Link:
    """The link through a run of what the site does, from settled under its first instant. The
    link is a capacitor on the balance of three powers: the array's and the battery's in, the
    inverter's out, each behind what is asked of it by its stage's lag; losses are left out, and so
    is the ripple a one-phase inverter puts on its link at twice the grid's frequency. The array
    falls with its light at once and climbs back at its tracker's pace. The grid's voltage stays
    at the rated. record: how many of the controller's samples to keep for the C's replay."""
    lags = lags or Lags()
    n = math.ceil(float(site.time[-1]) / g.ts) + 1
    t = np.arange(n) * g.ts
    series = {k: _at(site.time, getattr(site, k), t) for k in ("p_pv", "p_load", "export", "p_batt")}
    v_grid, ctl = g.v_nom, LinkController(g)
    # Settled under the first instant: the array at its maximum, or at what it is let give.
    first = (float(series["p_batt"][0]), float(series["export"][0] + series["p_load"][0]))
    p_v = min(float(series["p_pv"][0]), LinkController(g).step(g.v_ref, v_grid, 0.0, *first)[2])
    i_d, p_b, _ = LinkController(g).step(g.v_ref, v_grid, p_v, *first)
    p_g, v = i_d * g.per_amp * v_grid, g.v_ref
    out = {k: np.empty(n) for k in ("v", "p_grid", "p_batt", "p_pv")}
    keep: dict[str, list] = {"in": [], "out": []}
    h = g.ts / SUBSTEPS
    for k in range(n):
        light, most = float(series["p_pv"][k]), float(series["export"][k] + series["p_load"][k])
        p_v = min(p_v, light)
        given = (v, v_grid, p_v, float(series["p_batt"][k]), most)
        asked = ctl.step(*given)
        if k < record:
            keep["in"].append(given)
            keep["out"].append(asked)
        for _ in range(SUBSTEPS):
            p_g += h * (asked[0] * g.per_amp * v_grid - p_g) / lags.grid
            p_b += h * (asked[1] - p_b) / lags.battery
            p_v += h * (min(light, asked[2]) - p_v) / lags.array
            v += h * (p_v + p_b - p_g) / (capacitance * v)
        out["v"][k], out["p_grid"][k], out["p_batt"][k], out["p_pv"][k] = v, p_g, p_b, p_v
    return _link_figures(g, site, (t, series, out), keep if record else {})


def _link_figures(g: LinkGains, site: Site, run: tuple[np.ndarray, dict, dict], recorded: dict[str, list]) -> Link:
    """The run with its figures: how far the link went, when it was back, what the array was held
    from giving, and each limit passed for longer than the grace."""
    t, series, out = run
    export = out["p_grid"] - series["p_load"]
    room = g.per_amp * g.v_nom * g.i_limit
    slack = 0.01 * room
    most = round(GRACE / g.ts)
    passed = {
        "the export limit": export > series["export"] + slack,
        "the inverter's current": np.abs(out["p_grid"]) > room + slack,
        "the battery's charging power": out["p_batt"] < -g.p_charge - slack,
        "the battery's discharging power": out["p_batt"] > g.p_discharge + slack,
    }
    changes = np.asarray(site.time, dtype=float)[1:]
    return Link(
        t=t,
        v=out["v"],
        p_grid=out["p_grid"],
        p_export=export,
        p_batt=out["p_batt"],
        p_pv=out["p_pv"],
        v_ref=g.v_ref,
        deviation=float(np.max(np.abs(out["v"] - g.v_ref)) / g.v_ref),
        settle=_settled(t, out["v"], g.v_ref, SETTLED, changes),
        curtailed=float(np.sum(series["p_pv"] - out["p_pv"]) * g.ts),
        broken=tuple(name for name, mask in passed.items() if _longest(mask) > most),
        recorded=recorded,
    )


# ---------------------------------------------------------------------------------------------
# A maximum power point tracker in its loop.


@dataclass(frozen=True)
class PvStage:
    """The boost between an array and the link, averaged over a switching period: the capacitor
    across the array, a voltage loop that holds it at what the tracker asks by the inductor's
    current, and that current behind what is asked by a lag (its own loop taken as closed)."""

    capacitance: float  # F across the array
    ts: float = 1e-4  # s, the voltage loop's sample period
    every: int = 50  # the tracker steps once in this many samples
    loop: float = 200.0  # Hz, the voltage loop's crossover
    lag: float = 0.3e-3  # s, the inductor's current behind the one asked


@dataclass(frozen=True)
class Light:
    """The light on an array through a run, straight lines between its instants."""

    time: np.ndarray  # s
    irradiance: np.ndarray  # W/m²
    t_cell: float = 25.0  # °C


@dataclass
class Tracked:
    """A tracker in its loop through a run."""

    t: np.ndarray
    v: np.ndarray  # V across the array
    p: np.ndarray  # W it gives
    available: np.ndarray  # W it could give
    static: float  # the energy harvested of what there was, over the settled end of the run
    dynamic: float  # the same from the light's first change until that end; not a number where it never changed
    ripple: float  # V, crest to crest, across the array over the settled end
    on_the_curve: float  # the whole run's harvest with the array put at the voltage asked at once
    recorded: dict[str, list] = field(default_factory=dict)


def mppt_through(tracker: mppt.Tracker, array: Array, light: Light, stage: PvStage, *, record: int = 0) -> Tracked:
    """The tracker stepping the voltage a boost holds its array at, through a run of light, from
    80 % of the open-circuit voltage. The tracker reads the array's voltage and current once
    in `stage.every` samples, as they stand then. record: how many of its steps to keep for the
    C's replay."""
    ts = stage.ts
    n = math.ceil(float(light.time[-1]) / ts) + 1
    t = np.arange(n) * ts
    sun = np.interp(t, light.time, light.irradiance)
    p = array.module.at(sun, np.full(n, light.t_cell))
    rows = list(zip(p.i_ph.tolist(), p.i_0.tolist(), p.a.tolist(), p.g_sh.tolist(), strict=True))
    w_v = TWO_PI * stage.loop
    kp, ki = w_v * stage.capacitance, w_v * stage.capacitance * (w_v / 4.0) * ts
    v = mppt.START_SHARE * array.v_oc(float(sun[0]), light.t_cell)
    state, x = mppt.State(v), 0.0
    i_l = array.strings * current_at((rows[0][0], rows[0][1], rows[0][2], p.r_s, rows[0][3]), v / array.series)
    volts, power = np.empty(n), np.empty(n)
    keep: dict[str, list] = {"in": [], "out": [], "start": [v]}
    h = ts / SUBSTEPS
    for k, (i_ph, i_0, a, g_sh) in enumerate(rows):
        i = array.strings * current_at((i_ph, i_0, a, p.r_s, g_sh), v / array.series)
        if k % stage.every == 0:
            state = tracker.rule(state, v, i, tracker.step)
            if len(keep["in"]) < record:
                keep["in"].append((v, i))
                keep["out"].append((state.v_ref,))
        # The inductor is asked for the array's current, and more where the voltage stands high.
        i_ref = max(i + kp * (v - state.v_ref) + x, 0.0)
        x = x + ki * (v - state.v_ref)
        volts[k], power[k] = v, v * i
        for _ in range(SUBSTEPS):
            i = array.strings * current_at((i_ph, i_0, a, p.r_s, g_sh), v / array.series)
            i_l += h * (i_ref - i_l) / stage.lag
            v += h * (i - i_l) / stage.capacitance
    return _tracked(tracker, array, light, (t, sun, volts, power, stage.every * ts), keep if record else {})


def _tracked(tracker: mppt.Tracker, array: Array, light: Light, run: tuple, recorded: dict[str, list]) -> Tracked:
    """The run with its figures. The harvest is counted as solar/mppt.py counts it, against the
    most the array could give; `on_the_curve` is that module's own figure for the same light and
    the same tracker, with no converter between."""
    t, sun, volts, power, period = run
    available = array.power_available(sun, np.full(t.size, light.t_cell))
    moving = np.flatnonzero(np.diff(sun) != 0.0)
    end = int(moving[-1]) + 1 if moving.size else 0
    settled = slice(end + (t.size - end) // 2, None)
    dynamic = math.nan
    if moving.size:
        # From the light's first change until the settled end: a step's recovery counts with it.
        while_moving = slice(int(moving[0]), settled.start)
        dynamic = float(power[while_moving].sum() / available[while_moving].sum())
    cell = np.full(light.time.size, light.t_cell)
    day = Day(np.asarray(light.time, dtype=float), np.asarray(light.irradiance, dtype=float), cell, cell)
    return Tracked(
        t=t,
        v=volts,
        p=power,
        available=available,
        static=float(power[settled].sum() / available[settled].sum()),
        dynamic=dynamic,
        ripple=float(np.ptp(volts[settled])),
        on_the_curve=mppt.tracking_efficiency(tracker, array, day, period),
        recorded=recorded,
    )


# ---------------------------------------------------------------------------------------------
# The grid lost: from following it to making the backup loads' AC.


@dataclass
class Backup:
    """The backup loads' voltage through the loss of the grid."""

    t: np.ndarray  # s from the loss
    v: np.ndarray  # the voltage at the loads, as a share of the rated
    detected: bool  # the loss showed in the voltage or the frequency
    detect: float | None  # s from the loss until it is called
    switch_over: float | None  # s from the loss until the inverter makes the loads' AC: detection and the relay
    dip: float  # the deepest fall of the voltage, as a share of the rated
    under_deep: float  # s the voltage stood under 70 %
    under_shallow: float  # s it stood under 90 %
    rides: bool | None  # the loads ride through, against the two-point curve; None where the loss did not show
    formed: bool  # the run after the relay is the forming controller's (three phases); else taken as rated at once


def _called(run: Following, grid: Grid, at: float) -> float | None:
    """s from the loss until the voltage or the frequency the phase-locked loop reports has
    stood outside its window for the detection time; None where it never does."""
    v, f = run.v_seen / grid.peak, run.f_seen / grid.f
    outside = (v < WINDOW_V[0]) | (v > WINDOW_V[1]) | (f < WINDOW_F[0]) | (f > WINDOW_F[1])
    hold = max(round(DETECT_HOLD / (run.t[1] - run.t[0])), 1)
    count = 0
    for k in np.flatnonzero(run.t >= at).tolist():
        count = count + 1 if outside[k] else 0
        if count >= hold:
            return float(run.t[k] - at)
    return None


def _formed(inv: Inverter, load_kw: float, seconds: float) -> np.ndarray:
    """The voltage (a share of the rated) as the forming controller picks the loads up, on its
    own usual filter, its capacitors at the rated voltage as the relay closes on the loads."""
    l_f, c_f = forming_filter(inv.kva, inv.grid.v, inv.grid.f)
    gains = forming_tuned(inv.grid.v, inv.grid.f, l_f, c_f, inv.f_sw, CURRENT_HEADROOM * inv.i_rated)
    run = forming_through(gains, inv.v_bus, seconds, Connected(loads=(LinearLoad(load_kw),)))
    return run.v_rms / run.v_rated


def backup_through(inv: Inverter, p_before: float, load_kw: float, *, relay: float = RELAY_TIME) -> Backup:
    """The loss of the grid with the inverter sending p_before W into it and backup loads of
    load_kw (resistive) behind it. Until the loss is called the inverter still follows, now into
    the loads alone, and their voltage is what its current makes across them: where its power
    is near theirs the voltage stays in its window and the loss does not show (finding it then
    takes a method that disturbs the grid on purpose, which is left out). Once called, the bridge
    stops, the relay opens (`relay` s, the loads without voltage), and the forming controller of
    power_loops picks the loads up. That controller is three-phase: on one phase the voltage is
    taken as back at the rated once the relay has opened."""
    _check("backup loads' power", load_kw)
    grid, ts, at = inv.grid, 1.0 / inv.f_sw, 0.04
    ohms = grid.v * grid.v / (load_kw * 1e3)
    hold = Asked(np.array([0.0, at + 0.1]), np.array([p_before, p_before]), np.zeros(2))
    run = following_through(inv, hold, island=Island(at, ohms))
    detect = _called(run, grid, at)
    since = run.t >= at
    # The loads' voltage while the inverter still follows: what the current asked makes across them.
    islanded = np.minimum(ohms * run.i_asked[since] / grid.peak, inv.v_bus / grid.peak)
    if detect is None:
        t = run.t[since] - at
        return _backup_figures(t, islanded, None, None, formed=False)
    n_island, n_relay = round(detect / ts) + 1, round(relay / ts)
    formed = grid.phases == 3
    v_f = _formed(inv, load_kw, 0.06) if formed else np.ones(round(0.06 / ts))
    v = np.concatenate([islanded[:n_island], np.zeros(n_relay), v_f])
    return _backup_figures(np.arange(v.size) * ts, v, detect, detect + relay, formed=formed)


def _backup_figures(t: np.ndarray, v: np.ndarray, detect: float | None, over: float | None, *, formed: bool) -> Backup:
    ts = float(t[1] - t[0])
    deep = float(np.count_nonzero(v < RIDE_DEEP[0]) * ts)
    shallow = float(np.count_nonzero(v < RIDE_SHALLOW[0]) * ts)
    return Backup(
        t=t,
        v=v,
        detected=detect is not None,
        detect=detect,
        switch_over=over,
        dip=float(max(0.0, 1.0 - float(np.min(v)))),
        under_deep=deep,
        under_shallow=shallow,
        rides=None if detect is None else deep <= RIDE_DEEP[1] and shallow <= RIDE_SHALLOW[1],
        formed=formed,
    )
