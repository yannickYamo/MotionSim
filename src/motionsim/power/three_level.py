"""A three-phase stage on three levels: each leg puts its phase on the bus's top, its middle
or its bottom, so every commutation is across half the bus.

Two legs are worked out. A T-type leg has two outer switches between the phase and the bus's
ends, which stand the whole bus, and two inner switches back to back between the phase and the
bus's middle, which stand half of it. An NPC leg has four switches in series, clamped to the
middle through two diodes, every part standing half the bus.

Each kind of position is a role (what it carries, for how long, what it switches) over one
period of the output, solved by the same engine as a two-level leg's at half the bus, so its
loss and its junction temperature come from the part's own tables. Beside them: the current
the legs put into the bus's middle and the ripple it leaves on the two halves, and the output
filter, whose inductor carries half a two-level leg's ripple.

What is taken, and said in the result:
- a part switches against its own reverse path, at half the bus: where the two kinds of part
  of a T-type leg differ, a switch's turn-on does not count the other part's recovery, and
  the output charge of the leg's other parts moved at the same edge is not added;
- an NPC leg's clamp is the part's own reverse path: an IGBT's diode, or a field-effect part
  with its gate on (an active clamp's conduction);
- the parts share one heatsink; a T-type's outer switch is held to its rating on the whole
  bus with the overshoot of its edge on top, though that edge ends at half the bus;
- the two halves of the bus are taken as balanced on average: what holds them there is the
  control's.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass, field, replace

import numpy as np

from motionsim.device.schema import ChipKind, Device
from motionsim.engine.modulation import PhaseWaveform, Pwm, Role, waveform
from motionsim.engine.point import OperatingPoint, Result, Solving, Span
from motionsim.engine.solver import solve_roles
from motionsim.errors import Refusal
from motionsim.power import ac_out
from motionsim.power.passives import Built, Wound
from motionsim.power.solved import fingerprint

KINDS = {"t_type": "T-type", "npc": "NPC"}
OUTER, INNER, CLAMP = "outer switch", "inner switch", "clamp diode"
# The neutral current is worked out over a period in this many samples: a multiple of three,
# so the other two phases are the first a third of a period on.
NEUTRAL_STEPS = 3072
# The shared heatsink's temperature is settled to this, K.
SINK_SETTLED = 0.02


def _known(kind: str) -> None:
    if kind not in KINDS:
        raise Refusal(f"a three-level leg is one of {', '.join(KINDS)}, and {kind!r} was given")


def leg_roles(kind: str, w: PhaseWaveform, legs: int = 3) -> list[Role]:
    """What each kind of position of a three-level leg does over the output period. The
    reference is the two-level duty's, from -1 (the bottom) to 1 (the top): above nought the leg
    goes between the top and the middle, below it between the middle and the bottom. Each
    role is seen from the upper half of the leg; the lower half does the same half a period on."""
    _known(kind)
    ref = 2 * w.duty - 1
    out, into = w.current > 0, w.current < 0
    above, below = ref > 0, ref < 0
    chops = (np.abs(ref) > 0) & (np.abs(ref) < 1)
    top, middle = np.clip(ref, 0.0, 1.0), 1 - np.abs(ref)
    amps, nothing = np.abs(w.current), np.zeros_like(ref)

    def events(where: np.ndarray) -> np.ndarray:
        return (where & chops).astype(float)

    # The outer switch carries the current out for the time at the top, and back in reverse.
    outer = Role(OUTER, 2 * legs, amps, top * out, top * into, events(above & out), events(above & into))
    if kind == "t_type":
        # The inner pair carries the middle's current, one forwards and one in reverse; a switch
        # of it commutates the current that leaves while the leg works under the middle.
        inner = Role(INNER, 2 * legs, amps, middle * out, middle * into, events(below & out), events(below & into))
        return [outer, inner]
    # An NPC's inner switch carries the current out at the top and at the middle, and back in
    # reverse at the top; its clamp diode carries the middle's current out. The inner switch
    # stays on as the leg leaves the top, so its reverse path has nothing to block or recover:
    # the outer one's does.
    stays = 1 - np.clip(-ref, 0.0, 1.0)
    inner = Role(INNER, 2 * legs, amps, stays * out, top * into, events(below & out), nothing)
    clamp = Role(CLAMP, 2 * legs, amps, nothing, middle * out, nothing, events(above & out))
    return [outer, inner, clamp]


def position_currents(kind: str, i_rms: float, modulation_index: float, power_factor: float) -> dict:
    """The mean and the root mean square of the current in each path of one position, A, in
    closed form for a sine reference (no common shift of the three references) of modulation
    index up to 1: `{name: (mean, rms)}` for the outer and inner switches forwards and in
    reverse, and an NPC's clamp diode. With φ the current's lag and Î its peak, the outer switch
    carries M·Î·((π−φ)·cos φ + sin φ)/4π on average and M·Î²·(1+cos φ)²/6π mean square."""
    _known(kind)
    peak, m = math.sqrt(2) * i_rms, modulation_index
    phi = math.acos(min(max(power_factor, -1.0), 1.0))
    c, s = math.cos(phi), math.sin(phi)
    forward = (m * peak / (4 * math.pi) * ((math.pi - phi) * c + s), m * peak**2 / (6 * math.pi) * (1 + c) ** 2)
    reverse = (m * peak / (4 * math.pi) * (s - phi * c), m * peak**2 / (6 * math.pi) * (1 - c) ** 2)
    # Half a period of the current: what a path carries that is on for all of it.
    half = (peak / math.pi, peak**2 / 4)
    middle = (half[0] - forward[0] - reverse[0], half[1] - forward[1] - reverse[1])
    stays = (half[0] - reverse[0], half[1] - reverse[1])

    def carried(of: tuple[float, float]) -> tuple[float, float]:
        return max(of[0], 0.0), math.sqrt(max(of[1], 0.0))

    found = {OUTER: carried(forward), f"{OUTER}, reverse": carried(reverse)}
    if kind == "t_type":
        return found | {INNER: carried(middle), f"{INNER}, reverse": carried(middle)}
    return found | {INNER: carried(stays), f"{INNER}, reverse": carried(reverse), CLAMP: carried(middle)}


def neutral_current(i_rms: float, modulation_index: float, power_factor: float, pwm: Pwm = Pwm.sine) -> np.ndarray:
    """The current the three legs put into the bus's middle over one output period, A, averaged
    over the switching period: each phase's current for the time its leg is at the middle."""
    w = waveform(i_rms, modulation_index, power_factor, NEUTRAL_STEPS, pwm)
    one = (1 - np.abs(2 * w.duty - 1)) * w.current
    third = NEUTRAL_STEPS // 3
    return one + np.roll(one, third) + np.roll(one, 2 * third)


def neutral_third(i_rms: float, modulation_index: float, power_factor: float) -> float:
    """The peak of the neutral current's part at three times the output frequency, A, in closed
    form for a sine reference: (4·√2/5π)·M·I·√(4 + 5·sin²φ). It is the largest part by far, and
    is nought only where the legs make no voltage."""
    sin2 = 1 - min(power_factor**2, 1.0)
    return 4 * math.sqrt(2) / (5 * math.pi) * modulation_index * i_rms * math.sqrt(4 + 5 * sin2)


def neutral_ripple(current: np.ndarray, f_out: float, c_bus: float) -> float:
    """What a neutral current over one output period leaves on each half of the bus, V peak to
    peak. c_bus is the capacitance across the whole bus, two halves of twice that in series:
    the middle sees the two halves side by side, four times c_bus."""
    charge = np.cumsum(current) / (current.size * f_out)
    return float(np.ptp(charge)) / (4 * c_bus)


@dataclass(frozen=True)
class Leg:
    """The parts of a three-level leg. A T-type's outer part stands the whole bus and its inner
    part half of it; an NPC's are one part, `outer`, throughout. `drive_inner` holds the inner
    part's own gate drive and how many sit in parallel; left out, the outer part's."""

    kind: str
    outer: Device
    inner: Device | None = None
    drive_inner: OperatingPoint | None = None

    @property
    def middle(self) -> Device:
        return self.outer if self.inner is None or self.kind == "npc" else self.inner


@dataclass(frozen=True)
class Position:
    """One kind of position: how many, its part, what all of them lose, the hottest junction."""

    name: str
    count: int
    part: str
    conduction: float  # W, all of them
    switching: float  # W, all of them
    tj_peak: float

    @property
    def loss(self) -> float:
        return self.conduction + self.switching


@dataclass(frozen=True)
class Neutral:
    i_rms: float  # A into the bus's middle
    i_third: float  # A peak, of that at three times the output frequency
    v_ripple: float | None  # V peak to peak on each half of the bus; None with no capacitance given


@dataclass(frozen=True)
class ThreeLevel:
    kind: str
    op: OperatingPoint  # as asked: its voltage is the whole bus
    # Each part with the conditions it was solved in (its voltage half the bus) and what came back.
    stages: list[tuple[Device, OperatingPoint, Result]]
    positions: list[Position]
    neutral: Neutral
    notes: list[str] = field(default_factory=list)

    @property
    def p_switches(self) -> float:
        return sum(result.p_inverter for _, _, result in self.stages)

    @property
    def p_conduction(self) -> float:
        return sum(p.conduction for p in self.positions)

    @property
    def p_switching(self) -> float:
        return sum(p.switching for p in self.positions)

    @property
    def tj_peak(self) -> float:
        return max(p.tj_peak for p in self.positions)


def stands(leg: Leg, v_bus: float) -> None:
    """Each part against what its position stands: refused where its rating is under it."""
    _known(leg.kind)
    name = KINDS[leg.kind]
    asked = [(leg.middle, v_bus / 2, "inner switch" if leg.kind == "t_type" else "part", "half the bus")]
    if leg.kind == "t_type":
        asked.insert(0, (leg.outer, v_bus, "outer switch", "the whole bus"))
    for device, volts, what, said in asked:
        rated = float(device.ratings.v_max)
        if rated < volts:
            raise Refusal(
                f"a {name} leg's {what} stands {said}, {volts:.0f} V, and this part is rated {rated:g} V",
                "a part rated over what its position stands, or a lower bus",
                "device",
            )


def _groups(leg: Leg, roles: list[Role], op: OperatingPoint) -> list[tuple[Device, list[Role], OperatingPoint]]:
    """The roles under the part that plays them, each with its conditions: half the bus to
    commutate, and what the position stands as the most it sees."""
    half = replace(op, v_dc=op.v_dc / 2, v_dc_peak=op.v_top / 2)
    whole = replace(half, v_dc_peak=op.v_top)
    if leg.kind == "npc":
        return [(leg.outer, roles, half)]
    drive = leg.drive_inner
    same = drive is None and fingerprint(leg.middle) == fingerprint(leg.outer)
    if same:
        return [(leg.outer, roles, whole)]
    if drive is not None:
        half = replace(
            half, v_drive=drive.v_drive, v_drive_off=drive.v_drive_off, rg_on=drive.rg_on, rg_off=drive.rg_off,
            miller_clamp=drive.miller_clamp, parallel=drive.parallel,
        )  # fmt: skip
    return [(leg.outer, roles[:1], whole), (leg.middle, roles[1:], half)]


def _settled(groups: list[tuple[Device, list[Role], OperatingPoint]], op: OperatingPoint, span: Span) -> list[Result]:
    """Each part's roles solved. Two kinds of part on one heatsink in air heat each other
    through it: the heatsink's temperature is found from what both lose, and each is solved on
    a heatsink held there."""
    if len(groups) == 1 or op.rth_sink is None:
        return [solve_roles(device, roles, at, span) for device, roles, at in groups]
    held = op.t_sink
    for _ in range(12):
        once = Solving(spread=False)
        lost = sum(
            solve_roles(device, roles, replace(at, rth_sink=None, t_sink=held), span, how=once).p_inverter
            for device, roles, at in groups
        )
        again = op.t_sink + op.rth_sink * lost
        done, held = abs(again - held) < SINK_SETTLED, again
        if done:
            break
    return [solve_roles(device, roles, replace(at, rth_sink=None, t_sink=held), span) for device, roles, at in groups]


def _positions(groups: list, results: list[Result]) -> list[Position]:
    """Each kind of position's share of what its part's roles lose together. A role's figures
    are one device's; the stage's loss counts every device in parallel, and is shared out by them."""
    out = []
    for (device, _, _), result in zip(groups, results, strict=True):
        each = [
            (
                r,
                r.count * (r.switch.conduction + r.switch.dead_time + r.diode.conduction),
                r.count * (r.switch.turn_on + r.switch.turn_off + r.switch.recovery + r.diode.recovery),
            )
            for r in result.roles
        ]
        scale = result.p_inverter / max(sum(c + s for _, c, s in each), 1e-12)
        out += [
            Position(r.name, r.count, device.part_number, scale * c, scale * s, max(r.tj_switch_peak, r.tj_diode_peak))
            for r, c, s in each
        ]
    return out


def _neutral(op: OperatingPoint, c_bus: float | None) -> Neutral:
    current = neutral_current(op.i_rms, op.modulation_index, op.power_factor, op.pwm)
    harmonics = np.abs(np.fft.rfft(current)) * 2 / current.size
    ripple = None if not c_bus or not op.f_out else neutral_ripple(current, abs(op.f_out), c_bus)
    return Neutral(float(np.sqrt((current**2).mean())), float(harmonics[3]), ripple)


def _notes(leg: Leg, groups: list) -> list[str]:
    notes = [
        "Every commutation is across half the bus, each part switching against its own reverse path there.",
        "The two halves of the bus are taken as balanced on average: what holds them there is the control's.",
    ]
    if leg.kind == "npc":
        clamp = (
            "the part with its gate on, in reverse (an active clamp's conduction)"
            if leg.outer.switch.kind is ChipKind.mosfet
            else "the part's own diode"
        )
        notes.append(f"The clamp to the bus's middle is taken as {clamp}.")
    elif len(groups) > 1:
        notes.append(
            "The outer and the inner parts differ: a switch's turn-on does not count the other part's recovery."
        )
    return notes


def solve(leg: Leg, op: OperatingPoint, c_bus: float | None = None) -> ThreeLevel:
    """A three-level stage of three legs at one operating point. op is a two-level inverter's:
    its voltage the whole bus, its modulation index the phase's peak over half the bus. c_bus is
    the capacitance across the whole bus, for the ripple the neutral current leaves on its halves."""
    stands(leg, op.v_top)
    if not op.f_out:
        raise Refusal("a three-level stage is worked out over a period of its output, and none was given")
    wave = waveform(op.i_rms, op.modulation_index, op.power_factor, op.n_steps, op.pwm)
    v_phase = op.modulation_index * op.v_dc / (2 * math.sqrt(2))
    span = Span(1.0 / abs(op.f_out), float(3 * v_phase * op.i_rms * op.power_factor))
    groups = _groups(leg, leg_roles(leg.kind, wave), op)
    results = _settled(groups, op, span)
    stages = [(device, at, result) for (device, _, at), result in zip(groups, results, strict=True)]
    return ThreeLevel(leg.kind, op, stages, _positions(groups, results), _neutral(op, c_bus), _notes(leg, groups))


def sized_filter(output: ac_out.Output, rated_va: float, v_bus: float, f_sw: float) -> ac_out.Filter:
    """The LC filter of a three-level output: a two-level one's sizing on half the bus, which
    is the step a three-level leg makes. The same ripple from half the inductance, and the
    capacitor that keeps the resonance where it was. Taken at the leg's worst, as two levels' is."""
    return ac_out.sized_filter(output, rated_va, v_bus / 2, f_sw)


@dataclass(frozen=True)
class OutOp:
    """What a three-level AC output is asked: p_load W at a power factor from a bus of v_bus,
    its parts in conditions op (the outer part's gate drive, the cooling). The rest as
    `ac_out.AcOutOp`: built.v_a is the bus the inductors are built for."""

    leg: Leg
    output: ac_out.Output
    p_load: float
    op: OperatingPoint
    v_bus: float
    power_factor: float = 1.0
    rated_va: float | None = None
    f_sw: float | None = None
    filt: ac_out.Filter | None = None
    built: Built | None = None
    c_bus: float | None = None


@dataclass(frozen=True)
class Out:
    output: ac_out.Output
    p_load: float
    v_bus: float
    filter: ac_out.Filter
    i_rms: float  # A, each leg
    power_factor: float  # at the legs, behind the filter
    modulation_index: float
    f_sw: float
    stage: ThreeLevel
    wound: list[Wound] = field(default_factory=list)  # the filter's inductors, at this load

    @property
    def p_wound(self) -> float:
        return sum(w.loss for w in self.wound)

    @property
    def p_loss(self) -> float:
        return self.stage.p_switches + self.p_wound

    @property
    def p_in(self) -> float:
        return self.p_load + self.p_loss


def solve_out(at: OutOp) -> Out:
    """The unit's AC output made by three-level legs: its filter, what the legs make behind it,
    and each position's loss and temperature. The loads are balanced and the filter's inductors
    carry their largest ripple all through the line's period, as `ac_out.solve` takes them."""
    output, v_bus = at.output, at.v_bus
    if not math.isfinite(at.p_load):
        raise Refusal("the AC output is worked out for a power its loads take, and that is not one")
    if not 0.05 <= at.power_factor <= 1.0:
        raise Refusal(f"a load's power factor lies between 0.05 and 1, and {at.power_factor:g} was given")
    q_load = abs(at.p_load) * math.tan(math.acos(at.power_factor))
    rated_va = math.hypot(at.p_load, q_load) if at.rated_va is None else at.rated_va
    f_sw = ac_out.default_frequency(at.leg.outer) if at.f_sw is None else at.f_sw
    flt = at.filt or sized_filter(output, max(rated_va, 1.0), v_bus, f_sw)
    least = ac_out.least_bus(output, at.p_load, q_load, flt)
    if v_bus < least * (1 - 1e-9):
        raise Refusal(
            f"a bus of {v_bus:.0f} V makes at most {output.v_ll * v_bus / least:.0f} V line to line at this load, "
            f"and {output.v_ll:g} V needs {least:.0f} V",
            "a higher bus, or a lower output voltage",
            "v_bus",
        )
    u, i = ac_out.behind_filter(output, at.p_load, q_load, flt)
    i_rms = abs(i) / math.sqrt(2)
    pf = math.cos(cmath.phase(u) - cmath.phase(i))
    m = 2 * abs(u) / v_bus
    where = replace(
        at.op, v_dc=v_bus, i_rms=max(i_rms, 1e-6), modulation_index=m, power_factor=pf, f_sw=f_sw, f_out=output.f,
        pwm=ac_out.PWM,
    )  # fmt: skip
    stage = solve(at.leg, where, at.c_bus)
    built = at.built or Built(ac_out.BUILT_OVER * max(rated_va, 1.0))
    # The inductors see half the bus at each edge: built and judged on that.
    built = replace(built, v_a=None if built.v_a is None else built.v_a / 2)
    coils = ac_out.filter_inductors(built, output, flt, (v_bus / 2, f_sw, i_rms))
    return Out(output, at.p_load, v_bus, flt, i_rms, pf, m, f_sw, stage, [coils])
