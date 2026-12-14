"""A stage between two DC voltages that passes power either way: a buck-boost between a
battery and a higher bus, or two bridges across a transformer (a charger's isolated stage, a
12 V supply from a high-voltage bus): a dual active bridge, whose leakage passes the power by
the shift between the bridges, or a CLLC, whose resonant tank passes it by the frequency.

Each is worked out at one power, steady, over one switching period: what every switch
position carries and switches (as roles, so the loss and the junction temperatures come from
the same engine as an inverter's), the inductor or the transformer's currents, and what the
capacitor on each side carries.

What is taken, and said in the result:
- the inductors and the transformer are built for what the stage holds for good (`Built`, or
  a tenth over the point asked), on the usual cores and materials by their class figures; what
  their cores and copper lose is the stage's loss too, and their flux and rise are judged at
  the point asked;
- a bridge's leakage is a series inductor's: the transformer's own is not counted on;
- the voltages on both sides are steady over the period (their capacitors hold them);
- a dual active bridge is run with one phase shift between its bridges (the usual control)
  unless another modulation is asked (shifts.py), its turns ratio and its leakage as given or
  sized for the point;
- a CLLC is worked out on its first harmonic (cllc.py): its currents are sines;
- a switch whose turn-on finds its current already flowing backwards through it turns on at
  nought volts and loses nothing then (a soft turn-on); one that does not, turns on hard.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace

import numpy as np

from motionsim.device.schema import Device
from motionsim.engine.modulation import Pwm, Role
from motionsim.engine.mosfet import output_charge
from motionsim.engine.point import OperatingPoint, Result
from motionsim.engine.solver import Solving, Span, solve_roles
from motionsim.errors import Refusal
from motionsim.package.materials import family
from motionsim.power import cllc, passives, shifts
from motionsim.power.magnetics import inductors, transformers
from motionsim.power.magnetics.thermal import Air
from motionsim.power.passives import Built, Wound
from motionsim.power.solved import fingerprint, remembered

# The inductor's ripple, peak to peak, as a share of its mean current at the point it is
# sized for.
RIPPLE = 0.3
# A dual active bridge sized for a point passes it at this phase shift: room for more power,
# and a current that stays mostly in phase with the voltages.
SHIFT = math.pi / 6
# The low side of a buck-boost stands at most this share of the high side: over it the
# switch's on-time is too short to control.
MOST_RATIO = 0.95
SAMPLES = 720
# Left out of the asking, a stage's wound parts are built for this much over the point asked.
BUILT_OVER = 1.1


@dataclass(frozen=True)
class Topology:
    id: str
    name: str
    isolated: bool
    about: str


TOPOLOGIES = {
    t.id: t
    for t in (
        Topology(
            "buck_boost",
            "Two-way buck-boost",
            False,
            "One leg and an inductor per phase: boosts a battery up to a bus, and bucks the bus back down "
            "to charge it. Phases interleaved share the current and cancel the ripple.",
        ),
        Topology(
            "dab",
            "Dual active bridge",
            True,
            "Two full bridges across a transformer, the power set by the phase shift between them: "
            "isolated, either way, and with soft turn-ons over a wide range.",
        ),
        Topology(
            "cllc",
            "CLLC resonant",
            True,
            "Two full bridges across a transformer with an inductor and a capacitor in series on each side, "
            "the voltage held by the switching frequency: isolated, either way, with soft turn-ons and "
            "currents close to sines.",
        ),
    )
}


def default_frequency(device: Device, topology: str) -> float:
    """What such a stage is usually switched at, Hz: an IGBT slower than a field-effect
    transistor; a bridge with soft turn-ons faster than a hard-switched leg."""
    slow = family(device.technology) == "igbt"
    if topology in ("dab", "cllc"):
        return 20e3 if slow else 100e3
    return 16e3 if slow else 50e3


@dataclass(frozen=True)
class Magnetic:
    """The buck-boost's inductors (one a phase), or the bridge's transformer with its leakage."""

    kind: str  # "inductor" or "transformer"
    henry: float  # each inductor's inductance, or the leakage seen from side a
    count: int
    i_peak: float  # A, side a
    i_rms: float  # A, side a
    ripple: float | None = None  # A peak to peak, an inductor's
    turns: float | None = None  # side a's turns over side b's
    i_rms_b: float | None = None  # A, the transformer's side b


@dataclass(frozen=True)
class Bridge:
    """One side's switches: their loss and temperatures, and the conditions they were worked at."""

    name: str
    device: Device
    stage: Result
    op: OperatingPoint
    soft: bool | None  # every turn-on soft (a bridge), None for a hard-switched leg


@dataclass(frozen=True)
class DcDc:
    topology: str
    v_a: float  # V, side a: the battery's side of a buck-boost
    v_b: float  # V, side b: the bus
    power: float  # W given at the output: positive from a to b, negative from b to a
    p_in: float  # W drawn at the input
    f_sw: float
    phases: int
    bridges: list[Bridge]
    magnetic: Magnetic
    cap_a: float  # A rms the capacitor on side a carries
    cap_b: float
    shift: float | None  # rad, a dual active bridge's phase shift between its bridges
    notes: list[str] = field(default_factory=list)
    wound: list[Wound] = field(default_factory=list)  # its inductors and transformer, at this point
    # A bridge: the least power from which every turn-on is soft, up to the power it is built
    # for, W. None where it is not soft there; nought where it is soft all the way down.
    soft_from: float | None = None
    # A dual active bridge: the modulation it is run with ("sps", "eps", "dps" or "tps"), the
    # angle each bridge stands at nought volts for (side a's, side b's, rad), and why, in a sentence.
    modulation: str | None = None
    inner: tuple[float, float] = (0.0, 0.0)
    taken: str = ""
    tank: cllc.Tank | None = None  # a CLLC's resonant parts; its f_sw is then what it switches at

    @property
    def p_out(self) -> float:
        return abs(self.power)

    @property
    def p_switches(self) -> float:
        return sum(b.stage.p_inverter for b in self.bridges)

    @property
    def p_wound(self) -> float:
        return sum(w.loss for w in self.wound)

    @property
    def efficiency(self) -> float:
        return self.p_out / self.p_in if self.p_in > 0 else 1.0


@dataclass(frozen=True)
class Side:
    """One side's switches: the part, its conditions (gate drive, dead time, cooling), and how
    many sit in parallel at a position (None: as its conditions say)."""

    device: Device
    op: OperatingPoint
    parallel: int | None = None

    def key(self) -> tuple:
        return (fingerprint(self.device), self.op, self.parallel)


@dataclass(frozen=True)
class DcDcOp:
    """What a DC-DC stage is asked: its kind, its two voltages, the power it passes at its output
    (positive from side a to side b, negative back) and its sides. A buck-boost's side a is its
    low side (the battery); a bridge's side b may have its own part, conditions and number in
    parallel (left out: side a's part and conditions). Left out, the switching frequency is the
    part's usual one, the inductor (or the leakage) is sized for this point and a bridge's turns
    ratio matches the two voltages; its wound parts are built for a tenth over this point, in
    still air. A dual active bridge is run with one phase shift ("sps") unless `modulation` asks
    an extended, a dual or a triple one ("eps", "dps", "tps": the best of that kind), or "best":
    the one of them all that turns the most legs on soft, and then carries the least current.
    A CLLC's `f_sw` is its tank's resonance and its `inductance` each side's series inductance
    seen from side a; `magnetising` is its transformer's (left out: cllc.RATIO times that).
    The cache knows it by `key()`, each part by its content."""

    topology: str
    v_a: float
    v_b: float
    power: float
    a: Side
    b: Side | None = None
    f_sw: float | None = None
    phases: int = 1
    inductance: float | None = None
    turns: float | None = None
    built: Built | None = None
    modulation: str = "sps"
    magnetising: float | None = None

    @property
    def side_b(self) -> Side:
        return self.b or Side(self.a.device, self.a.op)

    @property
    def built_for(self) -> Built:
        return self.built or Built(BUILT_OVER * abs(self.power))

    def key(self) -> tuple:
        b = self.b.key() if self.b else None
        return (
            self.topology,
            self.v_a,
            self.v_b,
            self.power,
            self.a.key(),
            b,
            self.f_sw,
            self.phases,
            self.inductance,
            self.turns,
            self.built,
            self.modulation,
            self.magnetising,
        )


def _known(topology: str) -> Topology:
    kind = TOPOLOGIES.get(topology)
    if kind is None:
        raise Refusal(f"a DC-DC stage is one of {', '.join(TOPOLOGIES)}, and {topology!r} was given")
    return kind


def _conditions(op: OperatingPoint, v: float, i_rms: float, f_sw: float, parallel: int | None) -> OperatingPoint:
    """The conditions a side's switches are worked at: its voltage, current and frequency, with
    the same gate drive, dead time and cooling as op."""
    return replace(
        op, v_dc=v, i_rms=i_rms, modulation_index=0.0, power_factor=1.0, f_sw=f_sw, f_out=f_sw,
        pwm=Pwm.sine, parallel=op.parallel if parallel is None else parallel,
    )  # fmt: skip


def _std(x: np.ndarray) -> float:
    """What a capacitor carries of a current: its part that is not its mean, rms."""
    return float(np.sqrt(max(float((x**2).mean()) - float(x.mean()) ** 2, 0.0)))


# --- The buck-boost -----------------------------------------------------------------------


# A stage's loss is drawn through it too: it is passed through this many times to settle.
PASSES = 5


def _buck_boost_roles(i_mean: float, swing: float, duty_low: float, phases: int, boosting: bool) -> list[Role]:
    """The two positions of each leg. Boosting, the low switch chops and the high one carries
    the current back to the bus through its reverse path; bucking, the high switch chops and
    the low one freewheels."""
    n = 64
    one, nought = np.ones(n), np.zeros(n)
    rms = np.full(n, math.sqrt(i_mean**2 + swing**2 / 12))
    bottom, top = np.full(n, max(i_mean - swing / 2, 0.0)), np.full(n, i_mean + swing / 2)
    chopping, freewheeling = (duty_low, 1 - duty_low) if boosting else (1 - duty_low, duty_low)
    mid = np.full(n, i_mean)
    chopper = Role("chopping position", phases, rms, chopping * one, nought, one, nought, None, bottom, top,
                   current_mid=mid)  # fmt: skip
    other = Role("freewheeling position", phases, rms, nought, freewheeling * one, nought, one, None, bottom, top,
                 current_mid=mid)  # fmt: skip
    return [chopper, other]


def capacitor_currents(i_mean: float, swing: float, duty_low: float, phases: int) -> tuple[float, float]:
    """What the capacitors on the low side and the high side carry, A rms, from the phases'
    currents over one switching period, each phase a period's share behind the last."""
    tau = (np.arange(SAMPLES) + 0.5) / SAMPLES
    to_low = np.zeros(SAMPLES)
    to_high = np.zeros(SAMPLES)
    for k in range(phases):
        t = (tau - k / phases) % 1.0
        on = t < duty_low  # the low switch on: the inductor charges
        rising = i_mean - swing / 2 + swing * t / max(duty_low, 1e-12)
        falling = i_mean + swing / 2 - swing * (t - duty_low) / max(1 - duty_low, 1e-12)
        current = np.where(on, rising, falling)
        to_low += current
        to_high += np.where(on, 0.0, current)
    return _std(to_low), _std(to_high)


def _inductors(at: DcDcOp, f_sw: float, henry: float, now: tuple[float, float]) -> Wound:
    """The legs' inductors, built for what the stage holds for good and judged on the mean
    current and the ripple each carries now."""
    built = at.built_for
    v_a = built.v_a or at.v_a
    share = 1 - v_a / at.v_b
    mean = built.power / (at.phases * v_a)
    ripple = v_a * share / (f_sw * henry)
    made_for = inductors.Duty(
        henry, built.room * mean + ripple / 2, math.sqrt(mean**2 + ripple**2 / 12), ripple, f_sw, built.t_air,
        share, moving_air=built.moving_air,
    )  # fmt: skip
    i_mean, swing = now
    carried = inductors.Duty(
        henry, i_mean + swing / 2, math.sqrt(i_mean**2 + swing**2 / 12), swing, f_sw, built.air_now.t,
        1 - at.v_a / at.v_b, moving_air=built.moving_air,
    )  # fmt: skip
    return passives.an_inductor(
        made_for, carried, at.phases, ("inductor", "inductors" if at.phases > 1 else "inductor")
    )


def _buck_boost(at: DcDcOp, f_sw: float) -> DcDc:
    device, v_a, v_b, power, phases, henry = at.a.device, at.v_a, at.v_b, at.power, at.phases, at.inductance
    if not v_a < MOST_RATIO * v_b:
        raise Refusal(
            f"a buck-boost stage holds its high side above its low one: {v_a:g} V and {v_b:g} V were given, "
            f"and the low side may be at most {MOST_RATIO:.0%} of the high side"
        )
    boosting = power >= 0
    duty_low = 1 - v_a / v_b  # of the low switch, boosting; the high switch's on-time is the rest
    p_in, solved, roles, where, coils = abs(power), None, [], None, None
    i_mean = swing = 0.0
    for k in range(PASSES):  # what the stage loses is drawn at its input too
        through_a = p_in if boosting else abs(power)  # the battery side's power
        i_mean = through_a / (phases * v_a)
        if henry is None:
            henry = v_a * duty_low / (f_sw * RIPPLE * max(i_mean, 1e-9))
        swing = v_a * duty_low / (f_sw * henry)
        roles = _buck_boost_roles(i_mean, swing, duty_low, phases, boosting)
        where = _conditions(at.a.op, v_b, math.sqrt(i_mean**2 + swing**2 / 12), f_sw, at.a.parallel)
        # Only the last pass's junction range is kept: the earlier ones find the loss, which the
        # range does not move, and are worked out on the typical assumptions alone.
        solved = solve_roles(device, roles, where, Span(1.0, abs(power)), how=Solving(spread=k == PASSES - 1))
        coils = _inductors(at, f_sw, henry, (i_mean, swing))
        p_in = abs(power) + solved.p_inverter + coils.loss
    assert solved is not None and henry is not None and where is not None and coils is not None
    cap_a, cap_b = capacitor_currents(i_mean, swing, duty_low, phases)
    inductor = Magnetic(
        "inductor", henry, phases, i_mean + swing / 2, math.sqrt(i_mean**2 + swing**2 / 12), swing
    )  # fmt: skip
    notes = [
        _built_note(at),
        "The freewheeling position conducts through its own channel where it is a field-effect transistor "
        "(synchronous rectification), else through its diode.",
    ]
    if boosting:
        notes.append(f"Boosting the battery's {v_a:g} V to the bus's {v_b:g} V.")
    else:
        notes.append(f"Bucking the bus's {v_b:g} V down to the battery's {v_a:g} V: charging it.")
    bridge = Bridge("legs", device, solved, where, None)
    return DcDc(
        "buck_boost", v_a, v_b, power, p_in, f_sw, phases, [bridge], inductor, cap_a, cap_b, None, notes, [coils]
    )  # fmt: skip


def _built_note(at: DcDcOp) -> str:
    built = at.built_for
    air = "a cabinet's moving air" if built.moving_air else "still air"
    room = f", with {built.room:g} times its peak current kept free" if built.room != 1.0 else ""
    if at.built is None:
        return f"The wound parts are built for a tenth over this point, in {air}, by the usual figures of their class."
    return (
        f"The wound parts are built for {built.power / 1e3:.3g} kW held for good{room}, in {air}, by the usual "
        "figures of their class."
    )


# --- The dual active bridge -----------------------------------------------------------------


def _current(v_a: float, v_b_seen: float, shift: float, f_sw: float, henry: float) -> tuple[np.ndarray, np.ndarray]:
    """The transformer's current seen from side a over one switching period, A, at each angle:
    the leakage's voltage is the difference of the two bridges' square waves, side b's behind
    side a's by the shift; in steady state the current has no mean."""
    theta = 2 * np.pi * (np.arange(SAMPLES) + 0.5) / SAMPLES
    current = (v_a * _ramp(theta) - v_b_seen * (_ramp(theta - shift) - _ramp(np.array(-shift)))) / (
        2 * np.pi * f_sw * henry
    )
    return theta, current - current.mean()


def _ramp(x: np.ndarray) -> np.ndarray:
    """The integral of a unit square wave (+1 over the first half period, −1 over the second)
    from nought to x: a triangle, exact at every angle."""
    x = np.mod(x, 2 * np.pi)
    return np.where(x < np.pi, x, 2 * np.pi - x)


def _passed(v_a: float, v_b_seen: float, shift: float, f_sw: float, henry: float) -> float:
    """The power from side a to side b at a phase shift, W: V·V'·φ(π − |φ|) / (2π² f L)."""
    return v_a * v_b_seen * shift * (math.pi - abs(shift)) / (2 * math.pi**2 * f_sw * henry)


def solve_leakage(v_a: float, v_b_seen: float, power: float, f_sw: float) -> float:
    """The leakage, H, that passes a power at the phase shift a bridge is sized for (SHIFT)."""
    return _passed(v_a, v_b_seen, SHIFT, f_sw, 1.0) / max(abs(power), 1e-9)


def bridge_capacitors(v_a: float, v_b_seen: float, power: float, at: tuple[float, float]) -> tuple[float, float]:
    """A rms a bridge leaves on side a's capacitor and, seen from side a, on side b's, passing
    a power; `at` is the switching frequency and the leakage. No switch is solved."""
    f_sw, henry = at
    most = 0.999 * _passed(v_a, v_b_seen, math.pi / 2, f_sw, henry)
    shift = _shift_for(min(power, most), v_a, v_b_seen, f_sw, henry)
    theta, current = _current(v_a, v_b_seen, shift, f_sw, henry)
    square_b = np.where(((theta - shift) % (2 * np.pi)) < np.pi, 1.0, -1.0)
    return _std(current * np.where(theta < np.pi, 1.0, -1.0)), _std(current * square_b)


def _shift_for(power: float, v_a: float, v_b_seen: float, f_sw: float, henry: float) -> float:
    """The phase shift that passes a power, rad; refused past what the leakage lets through
    (at a quarter period)."""
    most = _passed(v_a, v_b_seen, math.pi / 2, f_sw, henry)
    if abs(power) > most:
        raise Refusal(
            f"the bridge passes at most {most / 1e3:.3g} kW through {henry * 1e6:.3g} µH of leakage at "
            f"{f_sw / 1e3:g} kHz, and {abs(power) / 1e3:.3g} kW was asked",
            "less leakage, a lower switching frequency, or the power shared over more bridges",
        )
    # φ(π − φ) = k: the smaller root.
    k = abs(power) * 2 * math.pi**2 * f_sw * henry / (v_a * v_b_seen)
    shift = (math.pi - math.sqrt(max(math.pi**2 - 4 * k, 0.0))) / 2
    return math.copysign(shift, power)


def _swing(device: Device, v: float, henry: float, parallel: int) -> float:
    """The least current at turn-on that turns a bridge's two legs over through the leakage
    before the switches turn on, A. Each leg gives its supply the charge of one switch at the
    bus's voltage as one of its switches is charged and the other emptied, and with one phase
    shift both legs of a bridge turn over together: ½·L·i² ≥ 2·Qoss·V. Nought where the part
    gives no output charge. What the other bridge's voltage adds or takes meanwhile is left out."""
    charge = device.switch.charge
    if charge is None:
        return 0.0
    return math.sqrt(max(4 * parallel * output_charge(charge, v) * v / henry, 0.0))


def _bridge_role(name: str, theta: np.ndarray, current: np.ndarray, start: float, sense: float, least: float) -> Role:
    """The four positions of one bridge, alike: each on for half the period from `start`,
    carrying the current forwards where it flows the way `sense` says. A turn-on is soft where
    the current then flows backwards by `least` or more. The switching period is the whole
    period here, so the role is the period's mean, held: its root-mean-square current, the
    shares of it carried each way, and one turn-on and one turn-off at their own currents."""
    since = (theta - start) % (2 * np.pi)
    on = since < np.pi
    forward = sense * current
    first = int(np.argmin(since))  # the first sample it is on
    last_on = int(np.argmax(np.where(on, since, -1.0)))
    held = np.ones(4)
    # While it is on, the current's square has its mean over the period: |i| is the same in each half.
    rms_on = float(np.sqrt((current**2).mean()))
    turning_on = float(forward[first])
    return Role(
        name, 4, rms_on * held,
        float((on & (forward > 0)).mean()) * held, float((on & (forward <= 0)).mean()) * held,
        held, 0 * held, None, None, None,
        soft_on=(1.0 if turning_on < -least else 0.0) * held,
        i_turn_on=abs(turning_on) * held,
        # Backwards at turn-off, its reverse path takes the current, unswitched.
        i_turn_off=max(float(forward[last_on]), 0.0) * held,
        # With the transformer's current still flowing, the leg's own capacitance takes it.
        eased_off=held,
    )  # fmt: skip


SOFT_STEPS = 40  # powers the soft range is looked for at, evenly up to what the stage is built for
# Set while a search tries a stage at many loads (a limit, a spell): the range over which its
# bridges turn on soft is said in a note only, never read by a search, and is not looked for.
SEARCHING: ContextVar[bool] = ContextVar("searching", default=False)


@contextmanager
def searching() -> Iterator[None]:
    """A search's trials: what only a note says is not worked out (SEARCHING)."""
    token = SEARCHING.set(True)
    try:
        yield
    finally:
        SEARCHING.reset(token)


def _soft_from(at: DcDcOp, link: _Link, top: float) -> float | None:
    """The least power from which both bridges turn on soft, all the way up to `top`: each
    switch's current at its turn-on, from the transformer's current at that power, against
    what empties its leg (`_swing`). Looked for at SOFT_STEPS powers."""
    a, b = at.a, at.side_b
    assert b is not None
    least_a = _swing(a.device, link.v_a, link.henry, a.parallel or a.op.parallel)
    least_b = _swing(b.device, link.v_b_seen / link.turns, link.henry / link.turns**2, b.parallel or b.op.parallel)
    most = 0.999 * _passed(link.v_a, link.v_b_seen, math.pi / 2, link.f_sw, link.henry)
    found: float | None = None
    for k in range(SOFT_STEPS, 0, -1):
        power = min(top * k / SOFT_STEPS, most)
        shift = _shift_for(power, link.v_a, link.v_b_seen, link.f_sw, link.henry)
        theta, current = _current(link.v_a, link.v_b_seen, shift, link.f_sw, link.henry)
        on_a = float(current[int(np.argmin(theta % (2 * np.pi)))])
        on_b = -link.turns * float(current[int(np.argmin((theta - shift) % (2 * np.pi)))])
        if not (on_a < -least_a and on_b < -least_b):
            return found
        found = power if k > 1 else 0.0
    return found


@dataclass(frozen=True)
class _Link:
    """A bridge's transformer and leakage as its current sees them."""

    v_a: float
    v_b_seen: float
    turns: float
    f_sw: float
    henry: float


def _bridge_wound(at: DcDcOp, link: _Link, now: np.ndarray) -> list[Wound]:
    """The bridge's transformer and its series inductor, built for what the stage holds for good
    and judged on the current they carry now (side a's, over one period)."""
    built = at.built_for
    v_a = built.v_a or link.v_a
    shift = _shift_for(min(built.power, 0.999 * _passed(v_a, link.v_b_seen, math.pi / 2, link.f_sw, link.henry)),
                       v_a, link.v_b_seen, link.f_sw, link.henry)  # fmt: skip
    _, made_for = _current(v_a, link.v_b_seen, shift, link.f_sw, link.henry)

    def feed(current: np.ndarray, v: float, air: Air) -> transformers.Feed:
        rms = float(np.sqrt((current**2).mean()))
        return transformers.Feed(v, link.turns, link.f_sw, rms, link.turns * rms, tuple(current.tolist()), air)

    def duty(current: np.ndarray, room: float, air: Air) -> inductors.Duty:
        peak = float(np.abs(current).max())
        return inductors.Duty(
            link.henry, room * peak, float(np.sqrt((current**2).mean())), 2 * peak, link.f_sw, air.t,
            wave=tuple(current.tolist()), moving_air=air.moving,
        )  # fmt: skip

    series = passives.an_inductor(
        duty(made_for, built.room, built.air), duty(now, 1.0, built.air_now), 1, ("series_inductor", "series inductor")
    )
    return [passives.a_transformer(feed(made_for, v_a, built.air), feed(now, link.v_a, built.air_now)), series]


def _dab(at: DcDcOp, f_sw: float) -> DcDc:
    v_a, v_b, power, henry, a, b = at.v_a, at.v_b, at.power, at.inductance, at.a, at.side_b
    turns = v_a / v_b if at.turns is None else at.turns
    v_b_seen = turns * v_b
    if henry is None:
        henry = solve_leakage(v_a, v_b_seen, power, f_sw)
    through, shift = abs(power), 0.0
    link = _Link(v_a, v_b_seen, turns, f_sw, henry)
    bridges: list[Bridge] = []
    wound: list[Wound] = []
    theta = current = np.zeros(1)
    for k in range(PASSES):  # the bridges' loss is passed through too
        shift = _shift_for(math.copysign(through, power), v_a, v_b_seen, f_sw, henry)
        theta, current = _current(v_a, v_b_seen, shift, f_sw, henry)
        rms = float(np.sqrt((current**2).mean()))
        bridges = []
        for name, side, v, amps, start, sense in (
            ("side a bridge", a, v_a, current, 0.0, 1.0),
            ("side b bridge", b, v_b, turns * current, shift, -1.0),
        ):
            part, base, many = side.device, side.op, side.parallel
            seen = henry if amps is current else henry / turns**2  # the leakage from this side
            role = _bridge_role(name, theta, amps, start, sense, _swing(part, v, seen, many or base.parallel))
            where = _conditions(base, v, rms * (1 if amps is current else turns), f_sw, many)
            solved = solve_roles(part, [role], where, Span(1.0 / f_sw, abs(power)), how=Solving(spread=k == PASSES - 1))
            soft = bool(role.soft_on is not None and role.soft_on.max() > 0)
            bridges.append(Bridge(name, part, solved, where, soft))
        wound = _bridge_wound(at, link, current)
        lost_b = bridges[1].stage.p_inverter if power >= 0 else bridges[0].stage.p_inverter
        # What the wound parts lose is passed by the first bridge too.
        through = abs(power) + lost_b + sum(w.loss for w in wound)
    p_in = abs(power) + sum(b.stage.p_inverter for b in bridges) + sum(w.loss for w in wound)
    square_a = np.where(theta < np.pi, 1.0, -1.0)
    square_b = np.where(((theta - shift) % (2 * np.pi)) < np.pi, 1.0, -1.0)
    rms = float(np.sqrt((current**2).mean()))
    transformer = Magnetic(
        "transformer", henry, 1, float(np.abs(current).max()), rms, None, turns, turns * rms
    )  # fmt: skip
    notes = [
        _built_note(at),
        "The leakage is a series inductor's: the transformer's own is not counted on.",
        f"Run with one phase shift between the bridges, {math.degrees(shift):.0f}° at this point.",
        "At turn-off a leg's output capacitance takes the current while the channel closes, for a part "
        "modelled by its charges; a part with a tabulated turn-off energy is counted at that energy.",
    ]
    soft_from = _soft_from(at, link, max(at.built_for.power, abs(power)))
    notes.append(_soft_note(soft_from, max(at.built_for.power, abs(power))))
    hard = [b.name for b in bridges if not b.soft]
    if hard:
        notes.append(
            f"The {' and the '.join(hard)} turn{'s' if len(hard) == 1 else ''} on hard at this point: the current "
            "at turn-on has not emptied the switches' output capacitance."
        )
    return DcDc(
        "dab", v_a, v_b, power, p_in, f_sw, 1, bridges, transformer,
        _std(current * square_a), _std(turns * current * square_b), shift, notes, wound, soft_from, "sps",
    )  # fmt: skip


def _soft_note(soft_from: float | None, top: float) -> str:
    if soft_from is None:
        return f"At the {top / 1e3:.3g} kW it is built for, a turn-on is hard: there is no range of soft turn-ons under it."
    if soft_from == 0.0:
        return (f"Every turn-on is soft from under {top / SOFT_STEPS / 1e3:.2g} kW to the {top / 1e3:.3g} kW it is "
                "built for.")  # fmt: skip
    return f"Every turn-on is soft from {soft_from / 1e3:.3g} kW to the {top / 1e3:.3g} kW it is built for."


# --- The dual active bridge with shifts inside its bridges ----------------------------------


def _least(at: DcDcOp, link: _Link) -> tuple[float, float]:
    """The current that empties a leg of side a and of side b at its turn-on, A, both seen from
    side a."""
    a, b = at.a, at.side_b
    least_a = _swing(a.device, link.v_a, link.henry, a.parallel or a.op.parallel)
    least_b = _swing(b.device, link.v_b_seen / link.turns, link.henry / link.turns**2, b.parallel or b.op.parallel)
    return least_a, least_b / link.turns


def _shifted_bridges(at: DcDcOp, link: _Link, s: shifts.Shifts, spread: bool) -> tuple[list[Bridge], np.ndarray]:
    """Both bridges with their legs shifted, and the leakage's current seen from side a. A
    bridge's two legs turn over at their own instants, each at its own current: the leading
    leg's two positions are one role, the lagging leg's two another."""
    theta, current = shifts.current((link.v_a, link.v_b_seen), s, 2 * math.pi * link.f_sw * link.henry)
    rms = float(np.sqrt((current**2).mean()))
    least = _least(at, link)
    found = []
    for name, side, k, centre, inner, sense in (
        ("side a bridge", at.a, 1.0, 0.0, s.inner_a, 1.0),
        ("side b bridge", at.side_b, link.turns, s.outer, s.inner_b, -1.0),
    ):
        need = least[0] if sense > 0 else link.turns * least[1]
        roles = [
            replace(_bridge_role(f"{name}, {leg} leg", theta, k * current, start, sense, need), count=2)
            for leg, start in (("leading", centre - inner / 2), ("lagging", centre + inner / 2))
        ]
        v = link.v_a if sense > 0 else link.v_b_seen / link.turns
        where = _conditions(side.op, v, k * rms, link.f_sw, side.parallel)
        solved = solve_roles(
            side.device, roles, where, Span(1.0 / link.f_sw, abs(at.power)), how=Solving(spread=spread)
        )
        soft = all(r.soft_on is not None and r.soft_on.max() > 0 for r in roles)
        found.append(Bridge(name, side.device, solved, where, soft))
    return found, current


def _soft_from_chosen(at: DcDcOp, link: _Link, top: float) -> float | None:
    """The least power from which every leg turns on soft, all the way up to `top`, the
    modulation chosen anew at each power as it is at the point asked."""
    v, x = (link.v_a, link.v_b_seen), 2 * math.pi * link.f_sw * link.henry
    most = 0.999 * _passed(link.v_a, link.v_b_seen, math.pi / 2, link.f_sw, link.henry)
    least = _least(at, link)
    found: float | None = None
    for k in range(SOFT_STEPS, 0, -1):
        power = math.copysign(min(top * k / SOFT_STEPS, most), at.power)
        if shifts.best(power, v, x, least, at.modulation).soft < 4:
            return found
        found = abs(power) if k > 1 else 0.0
    return found


def _dab_shifted(at: DcDcOp, f_sw: float) -> DcDc:
    """A dual active bridge run with the modulation asked. The shifts are chosen once, for the
    power asked, and the inner ones held while the bridges' loss is passed through. The wound
    parts are built for the current one phase shift carries at the power they hold for good,
    which is no less than another modulation's; the transformer's flux is taken as a full
    square voltage's, though a bridge that stands at nought volts for a while swings it less."""
    turns = at.v_a / at.v_b if at.turns is None else at.turns
    v = (at.v_a, turns * at.v_b)
    henry = solve_leakage(*v, at.power, f_sw) if at.inductance is None else at.inductance
    link, x = _Link(at.v_a, v[1], turns, f_sw, henry), 2 * math.pi * f_sw * henry
    _shift_for(at.power, *v, f_sw, henry)  # refused past what the leakage lets through
    choice = shifts.best(at.power, v, x, _least(at, link), at.modulation)
    top = max(at.built_for.power, abs(at.power))
    soft_from = None if SEARCHING.get() else _soft_from_chosen(at, link, top)
    if choice.shifts.kind == "sps":
        single = _dab(at, f_sw)
        notes = [n for n in single.notes if n != _soft_note(single.soft_from, top)]
        return replace(
            single, soft_from=soft_from, taken=choice.said, notes=[*notes, choice.said, _soft_note(soft_from, top)]
        )
    inner, through = (choice.shifts.inner_a, choice.shifts.inner_b), abs(at.power)
    for k in range(PASSES):  # the bridges' loss is passed through too
        outer = shifts.outer_for(math.copysign(through, at.power), v, inner, x)
        if outer is None:
            raise Refusal(
                f"with its bridges at nought volts for {math.degrees(inner[0]):.0f}° and {math.degrees(inner[1]):.0f}° "
                f"the bridge does not pass the {through / 1e3:.3g} kW that {abs(at.power) / 1e3:.3g} kW and its own "
                "loss come to",
                "one phase shift, or less leakage",
            )
        s = shifts.Shifts(outer, *inner)
        bridges, current = _shifted_bridges(at, link, s, k == PASSES - 1)
        wound = _bridge_wound(at, link, current)
        lost = bridges[1 if at.power >= 0 else 0].stage.p_inverter
        through = abs(at.power) + lost + sum(w.loss for w in wound)
    return _shifted_result(at, link, (s, bridges, wound, current), (choice.said, soft_from))


def _shifted_result(at: DcDcOp, link: _Link, found: tuple, said: tuple[str, float | None]) -> DcDc:
    s, bridges, wound, current = found
    theta = 2 * np.pi * (np.arange(SAMPLES) + 0.5) / SAMPLES
    rms, turns = float(np.sqrt((current**2).mean())), link.turns
    top = max(at.built_for.power, abs(at.power))
    notes = [
        _built_note(at),
        "The leakage is a series inductor's: the transformer's own is not counted on.",
        said[0],
        f"The bridges stand {math.degrees(s.outer):.0f}° apart; side a's is at nought volts for "
        f"{math.degrees(s.inner_a):.0f}° of each half period and side b's for {math.degrees(s.inner_b):.0f}°.",
        "At turn-off a leg's output capacitance takes the current while the channel closes, for a part "
        "modelled by its charges; a part with a tabulated turn-off energy is counted at that energy.",
        _soft_note(said[1], top),
    ]
    hard = [b.name for b in bridges if not b.soft]
    if hard:
        notes.append(f"A leg of the {' and of the '.join(hard)} turns on hard at this point.")
    p_in = abs(at.power) + sum(b.stage.p_inverter for b in bridges) + sum(w.loss for w in wound)
    transformer = Magnetic(
        "transformer", link.henry, 1, float(np.abs(current).max()), rms, None, turns, turns * rms
    )  # fmt: skip
    return DcDc(
        "dab", at.v_a, at.v_b, at.power, p_in, link.f_sw, 1, bridges, transformer,
        _std(current * shifts.wave(theta, 0.0, s.inner_a)),
        _std(turns * current * shifts.wave(theta, s.outer, s.inner_b)),
        s.outer, notes, wound, said[1], s.kind, (s.inner_a, s.inner_b), said[0],
    )  # fmt: skip


# --- The CLLC -------------------------------------------------------------------------------

# Where no dead time is given, a bridge's is taken as this share of its switching period.
DEAD_SHARE = 0.02
# The rectifying bridge's current comes to nought by itself up to this far over resonance.
AT_RESONANCE = 1e-3


def _tank(at: DcDcOp, f_res: float, v_b_seen: float) -> cllc.Tank:
    """The tank as given, or proposed for the power the stage is built for."""
    if at.inductance is not None:
        return cllc.sized(f_res, at.inductance, at.magnetising)
    tank = cllc.proposed(v_b_seen, at.built_for.power, f_res)
    return tank if at.magnetising is None else replace(tank, magnetising=at.magnetising)


def _emptied(side: Side, v: float, f: float) -> float:
    """The least current at turn-on that turns a leg of a resonant bridge over within its dead
    time, A: the current, close to steady meanwhile, moves the charge of the leg's two
    switches, one charged and one emptied: i·t ≥ 2·Qoss. Nought where the part gives no
    output charge."""
    charge = side.device.switch.charge
    if charge is None:
        return 0.0
    dead = side.op.t_dead if side.op.t_dead > 0 else DEAD_SHARE / f
    return 2 * (side.parallel or side.op.parallel) * output_charge(charge, v) / dead


def _rectifying(name: str, theta: np.ndarray, amps: np.ndarray, start: float) -> Role:
    """The four positions of the bridge that rectifies: each carries the current backwards
    from the instant it turns that way, through its reverse path first and then its channel,
    so it turns on at nought volts; it turns off as the current comes back to nought."""
    held = np.ones(4)
    return replace(
        _bridge_role(name, theta, amps, start, -1.0, 0.0), soft_on=held, i_turn_on=0 * held, i_turn_off=0 * held
    )


def _cllc_bridges(at: DcDcOp, link: _Link, point: cllc.Point, spread: bool) -> list[Bridge]:
    """Both bridges at the tank's point: the one the power comes from drives, the other
    rectifies in step with its own current."""
    forward = at.power >= 0
    theta, driving = cllc.sine(point.i_in, SAMPLES)
    _, rectified = cllc.sine(point.i_out, SAMPLES)
    start = -math.atan2(point.i_out.imag, point.i_out.real)
    found = []
    for name, side, v, k, drives in (
        ("side a bridge", at.a, link.v_a, 1.0, forward),
        ("side b bridge", at.side_b, link.v_b_seen / link.turns, link.turns, not forward),
    ):
        if drives:
            role = _bridge_role(name, theta, k * driving, 0.0, 1.0, _emptied(side, v, point.f))
            soft = bool(role.soft_on is not None and role.soft_on.max() > 0)
        else:
            role = _rectifying(name, theta, k * rectified, start)
            soft = point.f <= link.f_sw * (1 + AT_RESONANCE)
        rms = k * abs(point.i_in if drives else point.i_out) / math.sqrt(2)
        where = _conditions(side.op, v, rms, point.f, side.parallel)
        solved = solve_roles(side.device, [role], where, Span(1.0 / point.f, abs(at.power)), how=Solving(spread=spread))
        found.append(Bridge(name, side.device, solved, where, soft))
    return found


def _sine_duty(henry: float, peak: float, f: float, air: Air, room: float = 1.0) -> inductors.Duty:
    """What a series inductor carrying a sine is wound for."""
    theta = 2 * np.pi * (np.arange(SAMPLES) + 0.5) / SAMPLES
    return inductors.Duty(
        henry, room * peak, peak / math.sqrt(2), 2 * peak, f, air.t,
        wave=tuple((peak * np.sin(theta)).tolist()), moving_air=air.moving,
    )  # fmt: skip


def _cllc_made(tank: cllc.Tank, v: tuple[float, float], power: float) -> tuple[float, float, float]:
    """What a CLLC's wound parts are built for, passing a power either way between two voltages
    (side a's and side b's seen from side a): the lower of the two frequencies it switches at,
    and the most each side carries, A peak, seen from side a. The side that drives carries the
    magnetising current too, so each side is built for the way it carries more. A way the tank
    cannot hold is left out; the way from side a to side b is always held."""
    made = cllc.frequency(tank, v, power)
    f, a, b = made.f, abs(made.i_in), abs(made.i_out)
    try:
        back = cllc.frequency(tank, (v[1], v[0]), power)
    except Refusal:
        return f, a, b
    return min(f, back.f), max(a, abs(back.i_out)), max(b, abs(back.i_in))


def _cllc_wound(at: DcDcOp, link: _Link, tank: cllc.Tank, now: cllc.Point) -> list[Wound]:
    """The CLLC's transformer, each side's series inductor and each side's resonant capacitors,
    built for what the stage holds for good, either way (_cllc_made), and judged on what they
    carry now. The transformer's flux is that of the rectifying side's square voltage."""
    built = at.built_for
    f_made, a_made, b_made = _cllc_made(tank, (built.v_a or link.v_a, link.v_b_seen), built.power)
    forward, turns = at.power >= 0, link.turns
    a_now, b_now = (abs(now.i_in), abs(now.i_out)) if forward else (abs(now.i_out), abs(now.i_in))
    half = math.sqrt(2)
    out = [
        passives.a_transformer(
            transformers.Feed(link.v_b_seen, turns, f_made, a_made / half, turns * b_made / half, None, built.air),
            transformers.Feed(
                link.v_b_seen if forward else link.v_a, turns, now.f, a_now / half, turns * b_now / half, None,
                built.air_now,
            ),
        )
    ]  # fmt: skip
    for side, k, was, is_ in (("a", 1.0, a_made, a_now), ("b", turns, b_made, b_now)):
        suffix = "" if side == "a" else "_b"
        out.append(
            passives.an_inductor(
                _sine_duty(tank.henry / k**2, k * was, f_made, built.air, built.room),
                _sine_duty(tank.henry / k**2, k * is_, now.f, built.air_now),
                1, (f"series_inductor{suffix}", f"side {side} resonant inductor"),
            )
        )  # fmt: skip
        out.append(
            cllc.capacitors(
                tank.farad * k**2,
                cllc.Swing(k * was / half, f_made, built.air.t), cllc.Swing(k * is_ / half, now.f, built.air_now.t),
                (f"resonant_capacitor{suffix}", f"side {side} resonant capacitors"),
            )
        )  # fmt: skip
    return out


def _soft_from_cllc(at: DcDcOp, link: _Link, tank: cllc.Tank, top: float) -> float | None:
    """The least power from which the driving bridge turns on soft, all the way up to `top`."""
    forward = at.power >= 0
    v = (link.v_a, link.v_b_seen) if forward else (link.v_b_seen, link.v_a)
    side, v_side, k = (at.a, link.v_a, 1.0) if forward else (at.side_b, link.v_b_seen / link.turns, link.turns)
    found: float | None = None
    for step in range(SOFT_STEPS, 0, -1):
        power = top * step / SOFT_STEPS
        try:
            point = cllc.frequency(tank, v, power)
        except Refusal:
            return found
        if not k * point.i_in.imag < -_emptied(side, v_side, point.f):
            return found
        found = power if step > 1 else 0.0
    return found


def _cllc(at: DcDcOp, f_res: float) -> DcDc:
    """A CLLC at the frequency that makes the output asked. What the rectifying bridge and the
    wound parts lose is passed by the tank too."""
    turns = at.v_a / at.v_b if at.turns is None else at.turns
    v_b_seen, forward = turns * at.v_b, at.power >= 0
    tank = _tank(at, f_res, v_b_seen)
    link = _Link(at.v_a, v_b_seen, turns, f_res, tank.henry)
    v = (at.v_a, v_b_seen) if forward else (v_b_seen, at.v_a)
    through = abs(at.power)
    point, bridges, wound = cllc.frequency(tank, v, through), [], []
    for k in range(PASSES):
        point = cllc.frequency(tank, v, through)
        bridges = _cllc_bridges(at, link, point, k == PASSES - 1)
        wound = _cllc_wound(at, link, tank, point)
        through = abs(at.power) + bridges[1 if forward else 0].stage.p_inverter + sum(w.loss for w in wound)
    return _cllc_result(at, link, tank, (point, bridges, wound))


def _cllc_result(at: DcDcOp, link: _Link, tank: cllc.Tank, found: tuple) -> DcDc:
    point, bridges, wound = found
    forward, turns = at.power >= 0, link.turns
    a, b = (point.i_in, point.i_out) if forward else (point.i_out, point.i_in)
    top = max(at.built_for.power, abs(at.power))
    soft_from = _soft_from_cllc(at, link, tank, top)
    where = "at" if abs(point.f / link.f_sw - 1) <= AT_RESONANCE else "under" if point.f < link.f_sw else "over"
    notes = [
        _built_note(at),
        f"Switched at {point.f / 1e3:.3g} kHz, {where} the tank's resonance of {link.f_sw / 1e3:.3g} kHz, where it "
        f"gives {point.gain:.3g} times the turns' ratio.",
        f"The tank is {tank.henry * 1e6:.3g} µH and {tank.farad * 1e6:.3g} µF in series on each side (seen from "
        f"side a) around a transformer magnetised by {tank.magnetising * 1e6:.3g} µH.",
        "Worked out on the first harmonic: the currents are sines, and the bridge that rectifies turns over as "
        "its own current comes to nought.",
        _soft_note(soft_from, top).replace("Every turn-on is", "The driving bridge's turn-ons are"),
    ]
    if not bridges[1 if forward else 0].soft:
        notes.append(
            "Over resonance the rectifying bridge's current is cut off before it has come to nought, which the "
            "first harmonic does not show: what that commutation loses is left out."
        )
    if not bridges[0 if forward else 1].soft:
        notes.append("The driving bridge turns on hard at this point: its current has not emptied its legs in time.")
    theta = 2 * np.pi * (np.arange(SAMPLES) + 0.5) / SAMPLES
    ripples = [  # each side's current as its DC side sees it, through its own bridge's square wave
        _std(cllc.sine(i, SAMPLES)[1] * np.sign(np.sin(theta + math.atan2(i.imag, i.real) * (not drives))))
        for i, drives in ((a, forward), (b, not forward))
    ]
    p_in = abs(at.power) + sum(x.stage.p_inverter for x in bridges) + sum(w.loss for w in wound)
    transformer = Magnetic(
        "transformer", tank.henry, 1, abs(a), abs(a) / math.sqrt(2), None, turns, turns * abs(b) / math.sqrt(2)
    )  # fmt: skip
    return DcDc(
        "cllc", at.v_a, at.v_b, at.power, p_in, point.f, 1, bridges, transformer, ripples[0], turns * ripples[1],
        None, notes, wound, soft_from, tank=tank,
    )  # fmt: skip


def frequency_span(at: DcDcOp, v_a: tuple[float, float]) -> tuple[float, float]:
    """The lowest and the highest frequency a CLLC switches at, Hz, as side a's voltage moves
    between two values while it passes the power asked: refused where its tank cannot hold
    side b at one of them. From the tank alone: no switch is solved and no loss passed through."""
    turns = at.v_a / at.v_b if at.turns is None else at.turns
    f_res = default_frequency(at.a.device, "cllc") if at.f_sw is None else at.f_sw
    tank = _tank(at, f_res, turns * at.v_b)
    found = [
        cllc.frequency(tank, (v, turns * at.v_b) if at.power >= 0 else (turns * at.v_b, v), abs(at.power)).f
        for v in v_a
    ]
    return min(found), max(found)


@remembered
def solve(at: DcDcOp) -> DcDc:
    """The stage as asked (DcDcOp): what each side's switches lose and reach, its magnetics and
    what each side's capacitor carries."""
    kind = _known(at.topology)
    for name, value in (("side a", at.v_a), ("side b", at.v_b)):
        if not (math.isfinite(value) and 1.0 <= value <= 2000.0):
            raise Refusal(f"the DC-DC stage's {name} voltage lies between 1 and 2000 V, and {value:g} V was given")
    if not math.isfinite(at.power):
        raise Refusal("the DC-DC stage is worked out for a power it passes, and that is not one")
    if not 1 <= at.phases <= 6:
        raise Refusal(f"a buck-boost stage has one to six phases interleaved, and {at.phases} was given")
    if at.modulation not in shifts.MODULATIONS:
        raise Refusal(
            f"a dual active bridge's modulation is one of {', '.join(shifts.MODULATIONS)}, and "
            f"{at.modulation!r} was given"
        )
    f_sw = default_frequency(at.a.device, kind.id) if at.f_sw is None else at.f_sw
    if kind.id == "buck_boost":
        return _buck_boost(at, f_sw)
    if kind.id == "cllc":
        return _cllc(at, f_sw)
    return _dab(at, f_sw) if at.modulation == "sps" else _dab_shifted(at, f_sw)
