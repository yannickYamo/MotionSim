"""The control of the two stages a battery power unit adds to a drive, through time.

A two-way buck-boost holds a DC bus above its battery: an inner loop makes the inductors'
current follow what an outer loop asks to hold the bus, with the power the load is about to
draw fed forward, and the current limited both ways by the converter and by the pack's BMS:
what the pack gives at most, and what it takes (`Pack.accepts`, none at or below freezing).
Power coming back past what the pack takes lifts the bus to a clamp (a braking chopper, or the
load curtailed), which takes the rest.

An inverter making its own AC holds the voltage across its filter capacitors: an outer loop
asks the inductors for a current, an inner loop makes them carry it, both in the frame turning
with the voltage it makes. The current asked for is held to a limit, and that limit is the
fold-back: a load that asks more (a motor started across the line) gets the limit and the
voltage sags, by as much as the load's impedance makes it. Whether the motor still starts is
then a matter of the torque the sagged voltage gives it, and the run shows it.

Each controller is written out plainly, a sample at a time, in the order its C is written in
(codegen/power_loops.py): the two are run side by side on the same samples. Each stage itself
is averaged over a switching period.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from motionsim.control.stand_in import made
from motionsim.errors import Refusal
from motionsim.pack import Pack

SQRT3 = math.sqrt(3.0)
TWO_PI = 2.0 * math.pi
# The current loop crosses over at this share of the sampling frequency, and the voltage loop
# at this share of the current loop's crossover.
CURRENT_LOOP = 1.0 / 15.0
VOLTAGE_LOOP = 1.0 / 10.0
# The most duty cycle the boost's low switch is given.
MOST_DUTY = 0.95
# The bus is called settled within this share of its set point; the AC voltage within RECOVERED.
SETTLED = 0.01
RECOVERED = 0.05
# An inverter making its own AC has only its filter capacitors to carry a load's first instants:
# its loops are faster, the current's at a tenth of the sampling frequency and the voltage's at a
# quarter of that, with the load's current fed forward.
FORMING_CURRENT_LOOP = 1.0 / 10.0
FORMING_VOLTAGE_LOOP = 1.0 / 4.0
# The plant is stepped this many times within each of the controller's samples.
SUBSTEPS = 8
# A motor is started once it reaches this share of its synchronous speed.
STARTED = 0.95


def _check(name: str, value: float, low: float = 0.0) -> float:
    if not (math.isfinite(value) and value > low):
        raise Refusal(f"the {name} is a figure above {low:g}, and {value!r} was given")
    return float(value)


# ---------------------------------------------------------------------------------------------
# The two-way buck-boost between a battery and a DC bus.


@dataclass(frozen=True)
class BoostGains:
    """A bus boost's controller, tuned for a stage: every figure its C carries."""

    ts: float  # s, the sample period
    v_ref: float  # V, the bus held
    kp_v: float  # A of the pack per V of the bus
    ki_v: float  # the same, per sample
    kp_i: float  # V per A
    ki_i: float  # V per A per sample
    i_discharge: float  # A, the most the pack is asked to give
    i_charge: float  # A, the most it is asked to take; nought where it takes none

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


@dataclass(frozen=True)
class BoostStage:
    """A bus boost's power stage: its inductors and the capacitor on its bus."""

    inductance: float  # H, each phase's
    phases: int
    capacitance: float  # F, the bus's


@dataclass(frozen=True)
class Battery:
    """The pack a boost stands on, at the charge it is found at (0 to 1)."""

    pack: Pack
    soc: float


def boost_tuned(stage: BoostStage, battery: Battery, f_sw: float, v_bus: float, *, i_converter: float) -> BoostGains:
    """The gains for a bus boost by rule: the current loop at a fifteenth of the switching
    frequency with its zero a tenth of that, the bus loop at a tenth of the current loop with
    its zero a quarter of that. i_converter is the most the converter carries, A (all phases
    together). The limits are the converter's within the pack's: what its BMS lets it give,
    and what the cells take at this charge."""
    inductance, phases, capacitance = stage.inductance, stage.phases, stage.capacitance
    pack, soc = battery.pack, battery.soc
    if phases not in (1, 2, 3, 4):
        raise Refusal(f"a bus boost has one to four phases, and {phases} was given")
    for name, value in (
        ("inductance", inductance),
        ("bus capacitance", capacitance),
        ("switching frequency", f_sw),
        ("bus voltage", v_bus),
        ("converter's current", i_converter),
    ):
        _check(name, value)
    v_pack = pack.ocv(soc)
    if v_bus <= v_pack:
        raise Refusal(
            f"a boost holds its bus above its pack: the pack stands at {v_pack:.0f} V at this charge, "
            f"and a bus of {v_bus:g} V was asked"
        )
    ts = 1.0 / f_sw
    w_i = TWO_PI * CURRENT_LOOP * f_sw
    kp_i = w_i * inductance / phases
    w_v = VOLTAGE_LOOP * w_i
    # The bus sees the pack's current scaled by v_pack / v_bus.
    kp_v = w_v * capacitance * v_bus / v_pack
    gives = i_converter if pack.i_discharge is None else min(i_converter, pack.i_discharge)
    return BoostGains(
        ts=ts,
        v_ref=v_bus,
        kp_v=kp_v,
        ki_v=kp_v * (w_v / 4.0) * ts,
        kp_i=kp_i,
        ki_i=kp_i * (w_i / 10.0) * ts,
        i_discharge=gives,
        i_charge=min(i_converter, pack.accepts(soc)),
    )


class BoostController:
    """The bus boost's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: BoostGains) -> None:
        self.g = gains
        self.xv = 0.0  # the bus loop's integrator, A
        self.xi = 0.0  # the current loop's integrator, V
        self.i_ref = 0.0
        self.limited = False

    def step(self, v_bus: float, i_l: float, v_pack: float, p_ff: float) -> float:
        """The low switch's duty cycle from the bus voltage, the inductors' current (A, out of
        the pack), the pack's terminal voltage and the power the load is about to draw (W)."""
        g = self.g
        e = g.v_ref - v_bus
        i_ref = g.kp_v * e + self.xv + p_ff / v_pack
        i_sat = min(max(i_ref, -g.i_charge), g.i_discharge)
        # The integrator stops where the current asked for is at its limit and it would push further.
        if i_ref == i_sat or (i_ref > i_sat) != (e > 0.0):
            self.xv = self.xv + g.ki_v * e
        self.limited = i_ref != i_sat
        self.i_ref = i_sat
        err = i_sat - i_l
        u = g.kp_i * err + self.xi
        d = 1.0 - (v_pack - u) / v_bus
        d_sat = min(max(d, 0.0), MOST_DUTY)
        if d == d_sat:
            self.xi = self.xi + g.ki_i * err
        return d_sat


@dataclass
class Bus:
    """The bus and the pack through a run."""

    t: np.ndarray  # s
    v_bus: np.ndarray  # V
    i_pack: np.ndarray  # A out of the pack (negative: into it)
    v_pack: np.ndarray  # V at its terminals
    duty: np.ndarray
    limited: np.ndarray  # where the current asked for was at a limit
    v_ref: float
    v_min: float
    v_max: float
    settle: float | None  # s after the load's last change until the bus stays within 1 %; None: it does not
    i_peak: float  # A, the pack's current at its largest either way
    v_pack_min: float  # V, the pack's terminals at their lowest
    bms_cut: bool  # a cell fell under its cut-off voltage: the BMS opens the pack
    returned_over: bool  # power came back past what the pack takes
    dumped: float  # J the clamp took
    clamp_peak: float  # W the clamp took at its most
    collapsed: bool  # the bus fell to the pack: the boost holds nothing there
    recorded: dict[str, list] = field(default_factory=dict)


def _steady_current(pack: Pack, soc: float, power: float) -> float:
    """A out of the pack where it gives `power` W at its terminals: the smaller root."""
    e, r = pack.ocv(soc), pack.r(soc)
    inside = e * e - 4.0 * power * r
    if inside < 0:
        return e / (2.0 * r)
    return (e - math.sqrt(inside)) / (2.0 * r)


def _settled(t: np.ndarray, x: np.ndarray, ref: float, band: float, changes: np.ndarray) -> float | None:
    """s from the last change before x last left the band until it stays within it; None where
    it ends outside. Nought where it never left."""
    out = np.flatnonzero(np.abs(x - ref) > band * abs(ref))
    if out.size == 0:
        return 0.0
    if out[-1] == x.size - 1:
        return None
    last = float(t[out[-1] + 1])
    before = changes[changes <= last]
    start = float(before[-1]) if before.size else float(t[0])
    return last - start


@dataclass(frozen=True)
class Draw:
    """What the load draws from the bus through a run: its power at each instant, held until
    the next."""

    time: np.ndarray  # s
    power: np.ndarray  # W, negative where the load gives power back


@dataclass
class _BusRun:
    """The bus as its run steps it, a sample of the controller at a time."""

    out: dict[str, np.ndarray]  # the bus voltage v, the pack's current i and voltage vp, the duty cycle d
    limited: np.ndarray  # where the current asked for was at a limit
    keep: dict[str, list]  # the controller's first samples, for the C's replay
    dumped: float  # J the clamp took
    clamp_peak: float  # W the clamp took at its most
    collapsed: bool  # the bus fell to the pack


def _held(draw: Draw, t: np.ndarray) -> np.ndarray:
    """W the load draws at each of the controller's samples."""
    idx = np.searchsorted(draw.time, t, side="right") - 1
    return np.asarray(draw.power, dtype=float)[np.clip(idx, 0, len(draw.power) - 1)]


def _bus_stepped(
    g: BoostGains, stage: BoostStage, battery: Battery, load: np.ndarray, v_clamp: float, record: int
) -> _BusRun:
    """The boost and its controller stepped through the load, from the state they are settled
    in under its first power, until its end or until the bus falls to the pack."""
    pack, soc, capacitance = battery.pack, battery.soc, stage.capacitance
    ts, n = g.ts, load.size
    e, r = pack.ocv(soc), pack.r(soc)
    l_eq = stage.inductance / stage.phases
    ctl = made(BoostController, g, "bus")
    i_l = _steady_current(pack, soc, float(load[0]))
    v_bus = g.v_ref
    duty = 1.0 - (e - r * i_l) / v_bus
    ctl.xv = i_l - float(load[0]) / (e - r * i_l)
    out = {k: np.empty(n) for k in ("v", "i", "vp", "d")}
    limited = np.zeros(n, dtype=bool)
    # The bus loop's integrator the run starts from: the C's replay starts there too.
    keep: dict[str, list] = {"in": [], "out": [], "xv0": [ctl.xv]}
    dumped, clamp_peak, collapsed = 0.0, 0.0, False
    h = ts / SUBSTEPS
    for k in range(n):
        v_pack = e - r * i_l
        applied = duty
        duty = ctl.step(v_bus, i_l, v_pack, float(load[k]))
        if k < record:
            keep["in"].append((v_bus, i_l, v_pack, float(load[k])))
            keep["out"].append((duty, ctl.i_ref))
        took = 0.0
        for _ in range(SUBSTEPS):
            v_pack = e - r * i_l
            i_l = i_l + h * (v_pack - (1.0 - applied) * v_bus) / l_eq
            v_bus = v_bus + h * ((1.0 - applied) * i_l - load[k] / v_bus) / capacitance
            if v_bus > v_clamp:
                took += 0.5 * capacitance * (v_bus * v_bus - v_clamp * v_clamp)
                v_bus = v_clamp
        dumped += took
        clamp_peak = max(clamp_peak, took / ts)
        out["v"][k], out["i"][k], out["vp"][k], out["d"][k] = v_bus, i_l, e - r * i_l, applied
        limited[k] = ctl.limited
        if v_bus <= e - r * i_l or not math.isfinite(v_bus):
            # Under the pack the boost holds nothing: the bus is the pack's, through the high switches' diodes.
            collapsed = True
            for key in out:
                out[key][k:] = out[key][k]
            limited[k:] = True
            break
    return _BusRun(out, limited, keep, dumped, clamp_peak, collapsed)


def bus_through(
    g: BoostGains, stage: BoostStage, battery: Battery, draw: Draw, *, v_clamp: float, record: int = 0
) -> Bus:
    """The bus through a run of what the load draws. v_clamp: where the clamp (a braking
    chopper, or the load curtailed) holds the bus at the most. record: how many of the
    controller's samples to keep for the C's replay."""
    if v_clamp <= g.v_ref:
        raise Refusal(f"the bus's clamp stands above its set point of {g.v_ref:g} V, and {v_clamp:g} V was given")
    n = math.ceil(float(draw.time[-1]) / g.ts) + 1
    t = np.arange(n) * g.ts
    load = _held(draw, t)
    run = _bus_stepped(g, stage, battery, load, v_clamp, record)
    out, limited, dumped, collapsed = run.out, run.limited, run.dumped, run.collapsed
    changes = np.asarray(draw.time, dtype=float)[1:][np.diff(np.asarray(draw.power, dtype=float)) != 0]
    returned = load < 0
    over = bool(np.any(returned & limited & (out["i"] < 0))) or dumped > 0.0
    return Bus(
        t=t,
        v_bus=out["v"],
        i_pack=out["i"],
        v_pack=out["vp"],
        duty=out["d"],
        limited=limited,
        v_ref=g.v_ref,
        v_min=float(np.min(out["v"])),
        v_max=float(np.max(out["v"])),
        settle=None if collapsed else _settled(t, out["v"], g.v_ref, SETTLED, changes),
        i_peak=float(np.max(np.abs(out["i"]))),
        v_pack_min=float(np.min(out["vp"])),
        bms_cut=bool(np.min(out["vp"]) < battery.pack.v_cut),
        returned_over=over,
        dumped=dumped,
        clamp_peak=run.clamp_peak,
        collapsed=collapsed,
        recorded=run.keep if record else {},
    )


def boost_inductance(v_pack: float, v_bus: float, power: float, f_sw: float, phases: int, ripple: float = 0.3) -> float:
    """H each phase holds its ripple, peak to peak, to `ripple` of its share of the current."""
    d = 1.0 - v_pack / v_bus
    i_phase = power / v_pack / phases
    return v_pack * d / (f_sw * ripple * i_phase)


# ---------------------------------------------------------------------------------------------
# The three-phase inverter making its own AC.


@dataclass(frozen=True)
class FormingGains:
    """A grid-forming inverter's controller, tuned for a stage: every figure its C carries.
    Voltages and currents are peaks of a phase (to the neutral)."""

    ts: float
    w: float  # rad/s, the AC it makes
    v_ref: float  # V peak, a phase's
    l_f: float  # H, each phase's filter inductor
    c_f: float  # F, each phase's filter capacitor
    kp_v: float  # A per V
    ki_v: float
    kp_i: float  # V per A
    ki_i: float
    i_limit: float  # A peak: the most current the inductors are asked for

    def figures(self) -> dict[str, float]:
        return {k: float(v) for k, v in vars(self).items()}


def forming_filter(kva: float, v_ll: float, f: float) -> tuple[float, float]:
    """A usual LC filter for an inverter of kva at v_ll and f: each inductor five percent of the
    base impedance, each capacitor five percent of the rated power in its reactive power."""
    z = v_ll * v_ll / (kva * 1e3)
    w = TWO_PI * f
    return 0.05 * z / w, 0.05 / (z * w)


def forming_tuned(v_ll: float, f: float, l_f: float, c_f: float, f_s: float, i_limit: float) -> FormingGains:
    """The gains for a grid-forming inverter by rule: the current loop at a tenth of the
    sampling frequency, its zero a tenth of that; the voltage loop at a quarter of the current
    loop, its zero a quarter of that. i_limit is the most current, A peak."""
    for name, value in (
        ("line voltage", v_ll),
        ("output frequency", f),
        ("filter inductance", l_f),
        ("filter capacitance", c_f),
        ("sampling frequency", f_s),
        ("current limit", i_limit),
    ):
        _check(name, value)
    if f_s < 40.0 * f:
        raise Refusal(f"the inverter is sampled at least forty times a period of its AC, and {f_s:g} Hz was given")
    ts = 1.0 / f_s
    w_i = TWO_PI * FORMING_CURRENT_LOOP * f_s
    kp_i = w_i * l_f
    w_v = FORMING_VOLTAGE_LOOP * w_i
    kp_v = w_v * c_f
    return FormingGains(
        ts=ts,
        w=TWO_PI * f,
        v_ref=math.sqrt(2.0 / 3.0) * v_ll,
        l_f=l_f,
        c_f=c_f,
        kp_v=kp_v,
        ki_v=kp_v * (w_v / 4.0) * ts,
        kp_i=kp_i,
        ki_i=kp_i * (w_i / 10.0) * ts,
        i_limit=i_limit,
    )


def _dq(a: float, b: float, c: float, cos_t: float, sin_t: float) -> tuple[float, float]:
    al = (2.0 * a - b - c) / 3.0
    be = (b - c) / SQRT3
    return cos_t * al + sin_t * be, -sin_t * al + cos_t * be


def _duties(ud: float, uq: float, c: float, s: float, v_bus: float) -> tuple[float, float, float]:
    """Each leg's duty cycle for a voltage in the frame, centred between the rails: the room
    of space-vector modulation."""
    va = c * ud - s * uq
    vbe = s * ud + c * uq
    vb = -0.5 * va + 0.5 * SQRT3 * vbe
    vc = -0.5 * va - 0.5 * SQRT3 * vbe
    mid = -0.5 * (max(va, vb, vc) + min(va, vb, vc))
    da = min(max(0.5 + (va + mid) / v_bus, 0.0), 1.0)
    db = min(max(0.5 + (vb + mid) / v_bus, 0.0), 1.0)
    dc = min(max(0.5 + (vc + mid) / v_bus, 0.0), 1.0)
    return da, db, dc


TURN = 2**32
RAD_PER_STEP = TWO_PI / TURN


class FormingController:
    """The grid-forming inverter's controller as its C runs it: `step` every sample."""

    def __init__(self, gains: FormingGains) -> None:
        self.g = gains
        # The angle is a phase accumulator, a whole number of 2⁻³² turns: each sample adds the
        # same whole number, so the angle never drifts, in single precision or double, and
        # the C turns through exactly the same angles.
        self.phase = 0
        self.turn = round(gains.w * gains.ts / TWO_PI * TURN) % TURN
        self.xvd = self.xvq = 0.0  # the voltage loop's integrators, A
        self.xid = self.xiq = 0.0  # the current loop's integrators, V
        self.limited = False
        self.full = False  # the last sample asked for more voltage than the bus gives

    def step(self, v_c: tuple[float, float, float], i_l: tuple[float, float, float],
             i_o: tuple[float, float, float], v_bus: float) -> tuple[float, float, float]:  # fmt: skip
        """Each leg's duty cycle from the capacitor voltages (to neutral), the inductor and load
        currents, and the bus voltage."""
        c, s = math.cos(self.theta), math.sin(self.theta)
        ud, uq = self.asked(v_c, i_l, i_o, v_bus, c, s)
        da, db, dc = _duties(ud, uq, c, s, v_bus)
        self.phase = (self.phase + self.turn) % TURN
        return da, db, dc

    def asked(self, v_c: tuple[float, float, float], i_l: tuple[float, float, float],
              i_o: tuple[float, float, float], v_bus: float, c: float, s: float) -> tuple[float, float]:  # fmt: skip
        """The voltage the legs are asked for, in the frame (d, q), V peak: both loops run, the
        current held to its limit and the voltage to what the bus gives (v_bus/√3), each loop's
        integrator held where its limit is met; the voltage loop's also while the legs were out
        of voltage at the last sample, so that it does not wind up while the bus sags (D339).
        c and s: the cosine and sine of the angle now."""
        g = self.g
        vd, vq = _dq(v_c[0], v_c[1], v_c[2], c, s)
        idd, iq = _dq(i_l[0], i_l[1], i_l[2], c, s)
        od, oq = _dq(i_o[0], i_o[1], i_o[2], c, s)
        ed = g.v_ref - vd
        eq = -vq
        wc = g.w * g.c_f
        rd = g.kp_v * ed + self.xvd + od - wc * vq
        rq = g.kp_v * eq + self.xvq + oq + wc * vd
        size = math.sqrt(rd * rd + rq * rq)
        # The current asked for is held to the limit, its direction kept: the voltage gives way.
        self.limited = size > g.i_limit
        if self.limited:
            rd = rd * g.i_limit / size
            rq = rq * g.i_limit / size
        elif not self.full:
            self.xvd = self.xvd + g.ki_v * ed
            self.xvq = self.xvq + g.ki_v * eq
        wl = g.w * g.l_f
        erd = rd - idd
        erq = rq - iq
        ud = vd - wl * iq + g.kp_i * erd + self.xid
        uq = vq + wl * idd + g.kp_i * erq + self.xiq
        most = v_bus / SQRT3
        big = math.sqrt(ud * ud + uq * uq)
        self.full = big > most
        if self.full:
            ud = ud * most / big
            uq = uq * most / big
        else:
            self.xid = self.xid + g.ki_i * erd
            self.xiq = self.xiq + g.ki_i * erq
        return ud, uq

    @property
    def theta(self) -> float:
        """The angle of the voltage made, rad."""
        return self.phase * RAD_PER_STEP


@dataclass(frozen=True)
class LinearLoad:
    """A balanced load of kw at a power factor at the rated voltage, as a resistor and an
    inductor in parallel on each phase, switched on at `at` s (and off at `off`)."""

    kw: float
    pf: float = 1.0
    at: float = 0.0
    off: float | None = None


@dataclass(frozen=True)
class Motor:
    """A three-phase induction motor in its usual equivalent circuit, started across the line
    at `at` s, turning a load whose torque is a tenth of the rated at rest and grows as the
    square of the speed to the rated (a fan, a pump, a compressor unloaded)."""

    kw: float
    poles: int
    f: float  # Hz, of the line it is made for
    rs: float  # Ω
    rr: float  # Ω, referred to the stator
    lls: float  # H, stator leakage
    llr: float  # H, rotor leakage
    lm: float  # H
    j: float  # kg m², the motor and its load
    t_rated: float  # N m
    at: float = 0.0


def motor_for(kw: float, poles: int, v_ll: float, f: float, *, at: float = 0.0, inertia: float = 0.3) -> Motor:
    """A motor of kw on a line of v_ll and f with usual figures: a rated power factor of 0.85
    and efficiency of 0.92, leakages of 0.08 per unit each (a locked-rotor current about six
    times the rated), a magnetising reactance of 3, resistances of 0.015 and 0.02 per unit (a
    slip of about 2 %), and an inertia constant of `inertia` s with its load."""
    _check("motor's power", kw)
    if poles not in (2, 4, 6, 8):
        raise Refusal(f"a motor has 2, 4, 6 or 8 poles, and {poles} was given")
    s_base = kw * 1e3 / (0.85 * 0.92)
    z = v_ll * v_ll / s_base
    w = TWO_PI * f
    w_mech = w / (poles / 2) * 0.98
    j = 2.0 * inertia * s_base / (w / (poles / 2)) ** 2
    return Motor(
        kw=kw, poles=poles, f=f, rs=0.015 * z, rr=0.02 * z, lls=0.08 * z / w, llr=0.08 * z / w, lm=3.0 * z / w,
        j=j, t_rated=kw * 1e3 / w_mech, at=at,
    )  # fmt: skip


@dataclass(frozen=True)
class Returned:
    """Power a load gives back (kw), from `at` s: a current in phase with the voltage, out of it."""

    kw: float
    at: float = 0.0
    off: float | None = None


@dataclass
class Forming:
    """The AC through a run."""

    t: np.ndarray
    v_rms: np.ndarray  # V line to line
    i_peak_now: np.ndarray  # A peak, the inductors' current
    limited: np.ndarray
    speed: np.ndarray | None  # share of synchronous speed, the first motor's; None without one
    p_bus: np.ndarray  # W drawn from the bus (negative: given to it)
    v_rated: float  # V line to line
    dip: float  # the deepest fall of the voltage, as a share of the rated
    recover: float | None  # s from when it left 5 % of the rated until it stays within; None: it does not
    started: bool | None  # the first motor reached 95 % of its synchronous speed; None without one
    start_time: float | None  # s from its contactor to that speed
    i_peak: float  # A peak, at its largest
    i_limit: float
    p_back: float  # W given to the bus at the most
    e_back: float  # J given to the bus over the run
    recorded: dict[str, list] = field(default_factory=dict)


def _on(at: float, off: float | None, t: float) -> bool:
    return t >= at and (off is None or t < off)


def _abc(d: float, q: float, c: float, s: float) -> tuple[float, float, float]:
    al = c * d - s * q
    be = s * d + c * q
    return al, -0.5 * al + 0.5 * SQRT3 * be, -0.5 * al - 0.5 * SQRT3 * be


class _Machine:
    """An induction motor's stator and rotor fluxes (d, q) and its speed (rad/s, mechanical),
    in the frame of the voltage made."""

    def __init__(self, motor: Motor, w: float) -> None:
        self.m, self.w = motor, w
        ls, lr = motor.lls + motor.lm, motor.llr + motor.lm
        self.ls, self.lr, self.sigma = ls, lr, ls * lr - motor.lm * motor.lm
        self.psd = self.psq = self.prd = self.prq = 0.0
        self.speed = 0.0

    def current(self) -> tuple[float, float]:
        m = self.m
        return (self.lr * self.psd - m.lm * self.prd) / self.sigma, (self.lr * self.psq - m.lm * self.prq) / self.sigma

    def step(self, vd: float, vq: float, h: float) -> None:
        m, w = self.m, self.w
        isd, isq = self.current()
        ird = (self.ls * self.prd - m.lm * self.psd) / self.sigma
        irq = (self.ls * self.prq - m.lm * self.psq) / self.sigma
        pp = m.poles / 2
        wr = self.speed * pp
        torque = 1.5 * pp * (self.psd * isq - self.psq * isd)
        share = self.speed / (w / pp)
        held = m.t_rated * (0.1 + 0.9 * share * share)
        # At rest, a torque under the load's breakaway turns nothing.
        pull = 0.0 if self.speed <= 0.0 and torque < held else torque - held
        self.psd, self.psq = (
            self.psd + h * (vd - m.rs * isd + w * self.psq),
            self.psq + h * (vq - m.rs * isq - w * self.psd),
        )
        self.prd, self.prq = (
            self.prd + h * (-m.rr * ird + (w - wr) * self.prq),
            self.prq + h * (-m.rr * irq - (w - wr) * self.prd),
        )
        self.speed = max(self.speed + h * pull / m.j, 0.0)


class _Ac:
    """The filter and what hangs on it, in the frame of the voltage made, averaged over a
    switching period; started unloaded at the rated voltage."""

    def __init__(self, g: FormingGains, loads, motors, returned) -> None:
        self.g, self.loads, self.returned = g, loads, returned
        self.v_rated = g.v_ref * math.sqrt(1.5)
        self.vd, self.vq = g.v_ref, 0.0
        # Unloaded, the inductors carry the capacitors' current.
        self.id, self.iq = 0.0, g.w * g.c_f * g.v_ref
        self.branch = [[0.0, 0.0] for _ in loads]  # each linear load's inductor current
        self.machines = [_Machine(m, g.w) for m in motors]

    def load(self, time: float) -> tuple[float, float]:
        """The current the loads draw (d, q), A peak."""
        vd, vq = self.vd, self.vq
        od = oq = 0.0
        for load, (ld, lq) in zip(self.loads, self.branch, strict=True):
            if _on(load.at, load.off, time):
                r = self.v_rated * self.v_rated / (load.kw * 1e3)
                od += vd / r + ld
                oq += vq / r + lq
        for machine in self.machines:
            if time >= machine.m.at:
                sd, sq = machine.current()
                od, oq = od + sd, oq + sq
        # Power coming back: a current along the voltage, out of it; held finite as the voltage falls.
        size = max(vd * vd + vq * vq, (0.2 * self.g.v_ref) ** 2)
        for back in self.returned:
            if _on(back.at, back.off, time):
                k = 2.0 * back.kw * 1e3 / (3.0 * size)
                od, oq = od - k * vd, oq - k * vq
        return od, oq

    def step(self, ud: float, uq: float, time: float, h: float) -> None:
        g, w = self.g, self.g.w
        od, oq = self.load(time)
        self.id = self.id + h * (ud - self.vd + w * g.l_f * self.iq) / g.l_f
        self.iq = self.iq + h * (uq - self.vq - w * g.l_f * self.id) / g.l_f
        self.vd = self.vd + h * (self.id - od + w * g.c_f * self.vq) / g.c_f
        self.vq = self.vq + h * (self.iq - oq - w * g.c_f * self.vd) / g.c_f
        for load, state in zip(self.loads, self.branch, strict=True):
            if not _on(load.at, load.off, time) or load.pf >= 1.0:
                state[0] = state[1] = 0.0
                continue
            ll = self.v_rated * self.v_rated / (load.kw * 1e3 * math.tan(math.acos(load.pf))) / w
            state[0] += h * (self.vd + w * ll * state[1]) / ll
            state[1] += h * (self.vq - w * ll * state[0]) / ll
        for machine in self.machines:
            if time >= machine.m.at:
                machine.step(self.vd, self.vq, h)


@dataclass(frozen=True)
class Connected:
    """What hangs on the AC an inverter makes, each switched at its own instant."""

    loads: tuple[LinearLoad, ...] = ()
    motors: tuple[Motor, ...] = ()
    returned: tuple[Returned, ...] = ()


@dataclass(frozen=True)
class _AcRun:
    """The AC as its run steps it, a sample of the controller at a time."""

    t: np.ndarray  # s
    v_out: np.ndarray  # V line to line
    i_out: np.ndarray  # A peak, the inductors' current
    lim: np.ndarray  # where the current asked for was at its limit
    speed: np.ndarray | None  # share of synchronous speed, the first motor's; None without one
    p_bus: np.ndarray  # W drawn from the bus


def forming_through(g: FormingGains, v_bus: float, seconds: float, connected: Connected, *, record: int = 0) -> Forming:
    """The AC through a run of `seconds` with what is connected to it (loads, motors and power
    coming back), on a bus of v_bus. record: how many of the controller's samples to keep for
    the C's replay."""
    loads, motors, returned = connected.loads, connected.motors, connected.returned
    _check("bus voltage", v_bus)
    _check("run's length", seconds)
    ts = g.ts
    n = math.ceil(seconds / ts) + 1
    t = np.arange(n) * ts
    ctl = made(FormingController, g, "inverter")
    ac = _Ac(g, loads, motors, returned)
    duty = _duties(ac.vd - g.w * g.l_f * ac.iq, 0.0, 1.0, 0.0, v_bus)
    v_out, i_out, lim, p_bus = np.empty(n), np.empty(n), np.zeros(n, dtype=bool), np.empty(n)
    speed = np.empty(n) if motors else None
    keep: dict[str, list] = {"in": [], "out": []}
    h = ts / SUBSTEPS
    for k in range(n):
        c, s = math.cos(ctl.theta), math.sin(ctl.theta)
        od, oq = ac.load(t[k])
        measured = (_abc(ac.vd, ac.vq, c, s), _abc(ac.id, ac.iq, c, s), _abc(od, oq, c, s))
        applied = duty
        duty = ctl.step(*measured, v_bus)
        if k < record:
            keep["in"].append((*measured[0], *measured[1], *measured[2], v_bus))
            keep["out"].append(duty)
        # What the legs make, in the frame: the mean taken off is what the neutral does not see.
        mean = (applied[0] + applied[1] + applied[2]) / 3.0
        ua, ub, uc = ((x - mean) * v_bus for x in applied)
        ud, uq = _dq(ua, ub, uc, c, s)
        p_bus[k] = 1.5 * (ud * ac.id + uq * ac.iq)
        for sub in range(SUBSTEPS):
            ac.step(ud, uq, t[k] + sub * h, h)
        v_out[k] = math.hypot(ac.vd, ac.vq) * math.sqrt(1.5)
        i_out[k] = math.hypot(ac.id, ac.iq)
        lim[k] = ctl.limited
        if speed is not None:
            first = ac.machines[0]
            speed[k] = first.speed / (g.w / (first.m.poles / 2))
    return _forming_figures(g, _AcRun(t, v_out, i_out, lim, speed, p_bus), motors, keep if record else {})


def _forming_figures(g: FormingGains, run: _AcRun, motors: tuple[Motor, ...], recorded: dict[str, list]) -> Forming:
    """The run with its figures: how deep the voltage fell and when it was back, whether the
    first motor started, and what went back to the bus."""
    t, v_out, i_out, lim, speed, p_bus = run.t, run.v_out, run.i_out, run.lim, run.speed, run.p_bus
    v_rated = g.v_ref * math.sqrt(1.5)
    away = np.flatnonzero(np.abs(v_out - v_rated) > RECOVERED * v_rated)
    recover: float | None = 0.0
    if away.size and away[-1] == t.size - 1:
        recover = None
    elif away.size:
        recover = float(t[away[-1] + 1] - t[away[0]])
    started: bool | None = None
    start_time: float | None = None
    if speed is not None:
        up = np.flatnonzero(speed >= STARTED)
        started = bool(up.size)
        start_time = float(t[up[0]] - motors[0].at) if up.size else None
    return Forming(
        t=t,
        v_rms=v_out,
        i_peak_now=i_out,
        limited=lim,
        speed=speed,
        p_bus=p_bus,
        v_rated=v_rated,
        dip=float(max(0.0, 1.0 - float(np.min(v_out)) / v_rated)),
        recover=recover,
        started=started,
        start_time=start_time,
        i_peak=float(np.max(i_out)),
        i_limit=float(g.i_limit),
        p_back=float(max(0.0, -float(np.min(p_bus)))),
        e_back=float(-np.sum(np.minimum(p_bus, 0.0)) * g.ts),
        recorded=recorded,
    )
