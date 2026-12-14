"""A switching rail's power stage built from parts of one's own choosing, in place of the
integrated converter of the class: a controller with an external MOSFET and a diode, or with a
second MOSFET as its synchronous rectifier.

What is modelled, with the engine's own loss functions on the device model the main switch has:
- A buck's high-side MOSFET: conduction on the triangle its inductor's ripple gives it (the
  inductor is the rail's own, see buckfilter), turn-on and turn-off at the input from the
  part's tabulated energies or, for a part given by its charges, the gate-charge edge model,
  with the diode's or the low side's recovery charge in its turn-on.
- A buck's diode (its drop on its mean current) or its low-side MOSFET (conduction in reverse
  and its body diode over two dead times a period). With a diode a light rail runs
  discontinuous; with a second MOSFET the current is continuous, through nought where light.
- A flyback's primary MOSFET: conduction on the primary's triangle, turn-on in the valley
  flybackbuilt works out with no current (the part's own output charge at that voltage), and
  turn-off at the peak current against the input, the reflected voltage and the clamp's spike.
- A flyback's rectifier on each output: a diode's drop on the output's current, or a MOSFET
  carrying the secondary's triangle, its body diode over the dead times.
- What driving each gate takes (its total gate charge at the drive voltage, every period).
- Each part's junction from its own junction-to-case resistance and a surface-mount case's path
  to the air (CASE_AIR), settled with its loss at that temperature.
- Each part's voltage rating against the most it blocks (a flyback's with the reflected voltage
  and the clamp's spike allowance, CLAMP times the reflected voltage), its current rating (a
  MOSFET's against its peak, a diode's its mean), its temperature, and its gate against the drive.

What is not: the controller is still the class's (its frequency, its own draw, its shortest
on-time, its input class); the gate is driven at V_DRIVE through RG_ON and RG_OFF whatever the
controller; a diode is a drop and a recovery charge, with no resistance and no capacitance; a
flyback's transformer and clamp stay as sized for the class (the switch is checked against them);
ringing, layout inductance, the sense resistor and a synchronous rectifier's own controller are
left out; a three-level buck, a divider ahead and an active clamp are integrated parts only.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np

from motionsim import guard
from motionsim.device.schema import ChipKind, Device
from motionsim.engine.modulation import Role
from motionsim.engine.mosfet import mosfet_losses
from motionsim.engine.point import OperatingPoint
from motionsim.errors import Refusal
from motionsim.power import buckfilter, flybackbuilt
from motionsim.power.buckfilter import E6

BUILDS = {
    "integrated": "integrated converter",
    "diode": "controller, MOSFET and diode",
    "sync": "controller and two MOSFETs",
}
V_CLASSES = (30.0, 40.0, 60.0, 80.0, 100.0, 150.0, 200.0, 250.0, 400.0, 600.0, 650.0, 800.0, 950.0, 1200.0, 1700.0,
             2500.0, 3300.0)  # fmt: skip
KEPT = 0.8  # of its rating, where a part's voltage may come on a rail with no spike of its own
V_DRIVE = 10.0  # V the controller drives a gate to
RG_ON = 10.0  # Ω in the gate's way at turn-on, the controller's own with it
RG_OFF = 5.0  # Ω at turn-off
T_DEAD = 20e-9  # s between the two MOSFETs of a synchronous stage
CASE_AIR = 40.0  # K/W from a surface-mount power package's case to the air, on a square inch of copper
MARGIN = 25.0  # °C under its rating, from which a part's temperature is a caution
SETTLES = 8  # passes of loss at temperature, temperature from loss
# A made-up part, proposed by rule: its on-resistance loses at most CONDUCTS of the rail's power
# conducting; its gate charge follows its voltage class squared over its resistance.
CONDUCTS = 0.01
CHARGE = 2e-5  # nC·Ω/V²: 1.3 nC for 100 V and 150 mΩ, 2.7 nC for 800 V and 4.7 Ω
CHARGE_LEAST = 0.5  # nC
P_PACKAGE = 2.0  # W a small package is rated to lose: its current rating follows
RTH_JC = 5.0  # K/W
SIC_FROM = 950.0  # V: a class over it is silicon carbide
SCHOTTKY_MOST = 200.0  # V: a diode of a class over it is an ultrafast one, with a recovery charge
FIELD = "aux.stage"


@dataclass(frozen=True)
class Diode:
    """A rectifier diode by a few of its datasheet's figures."""

    name: str
    v_max: float  # V it blocks
    i_nominal: float  # A, its mean forward current's rating
    v_f: float  # V across it, conducting
    rth: float  # K/W, junction to case
    q_rr: float = 0.0  # C, its recovery charge; none for a Schottky diode
    tj_max: float = 150.0


@dataclass(frozen=True)
class Stage:
    """How a rail's power stage is built where it is not the integrated converter: a diode or
    a synchronous MOSFET beside its switch, and each part, or none for the one proposed."""

    build: str  # "diode" or "sync"
    switch: Device | None = None
    rectifier: Device | Diode | None = None


@dataclass(frozen=True)
class Lost:
    """What one part loses and how hot it settles, at one input."""

    conduction: float
    switching: float
    gate: float  # W driving its gate, lost in the controller
    tj: float

    @property
    def inside(self) -> float:
        return self.conduction + self.switching


@dataclass
class Made:
    """A rail's power stage, judged: what its parts lose at the lowest and the highest input,
    what driving their gates takes of the controller, and each part as it is said."""

    loss: tuple[float, float]  # W in the parts and their gates' drive
    drive: float  # W the controller loses driving the gates, at the worst
    r_on: float  # Ω the switch drops the input through, for what the rail needs of its input
    tj: float  # °C, the hottest part
    checks: list[guard.Check] = field(default_factory=list)
    parts: list[dict] = field(default_factory=list)


def _e6_under(x: float) -> float:
    """The E6 value at or under x."""
    decade = 10 ** math.floor(math.log10(x))
    return max(m * decade for m in E6 if m * decade <= x * (1 + 1e-9))


def _class(v: float, kept: float) -> float:
    """The voltage class whose kept share stands v."""
    return next((c for c in V_CLASSES if kept * c >= v), V_CLASSES[-1])


def _ohm(r: float) -> str:
    return f"{1e3 * r:.3g} mΩ" if r < 1 else f"{r:.3g} Ω"


@lru_cache(maxsize=128)
def made_up_switch(v_class: float, ohm: float) -> Device:
    """A made-up MOSFET of a voltage class and an on-resistance, built as a typed part is."""
    from motionsim.fit.typed import from_figures

    q_g = max(CHARGE * v_class**2 / ohm, CHARGE_LEAST)
    return from_figures({
        "part_number": f"made-up {v_class:g} V MOSFET, {_ohm(ohm)}",
        "technology": "SiC MOSFET" if v_class > SIC_FROM else "Si MOSFET",
        "v_rated": v_class, "i_rated": math.sqrt(P_PACKAGE / ohm), "rth_jc": RTH_JC, "rds_on": 1e3 * ohm,
        "v_th": 3.0, "q_gd": 0.3 * q_g, "q_gs": 0.3 * q_g, "q_g": q_g, "q_oss": 2 * q_g, "oss_v": v_class / 2,
    })  # fmt: skip


def proposed_switch(v_most: float, kept: float, i_rms: float, p_out: float, r_class: float) -> Device:
    """The made-up MOSFET proposed for a rail: the class that stands its voltage derated, and
    the on-resistance that conducts its current for CONDUCTS of the rail's power."""
    ohm = _e6_under(min(r_class, CONDUCTS * p_out / max(i_rms, 1e-3) ** 2))
    return made_up_switch(_class(v_most, kept), ohm)


def proposed_diode(v_most: float, i_mean: float) -> Diode:
    """The made-up diode proposed for a rail: a Schottky diode of the class that stands its
    voltage derated, an ultrafast one over SCHOTTKY_MOST, rated for twice its mean current."""
    v = _class(v_most, KEPT)
    amps = max(buckfilter.e6(2 * i_mean), 1.0)
    if v <= SCHOTTKY_MOST:
        return Diode(f"made-up {v:g} V {amps:g} A Schottky diode", v, amps, flybackbuilt.V_RECT, 2 * RTH_JC)
    return Diode(f"made-up {v:g} V {amps:g} A ultrafast diode", v, amps, 1.2, 2 * RTH_JC, 20e-9 * amps)


@dataclass(frozen=True)
class Seen:
    """What a part carries at one input: the triangle of its current over the share of the
    period it conducts, and the voltages it turns on and off against."""

    share: float
    bottom: float  # A, through nought where negative
    top: float
    f: float
    v_off: float = 0.0  # V it turns off against
    v_on: float = 0.0  # V across it as it turns on

    @property
    def mean(self) -> float:
        return self.share * (self.bottom + self.top) / 2


def _op(v: float, f: float, t_air: float, t_dead: float = 0.0) -> OperatingPoint:
    return OperatingPoint(max(v, 1e-3), 0.0, 0.0, 1.0, f, t_air, t_dead=t_dead, v_drive=V_DRIVE, rg_on=RG_ON,
                          rg_off=RG_OFF)  # fmt: skip


def _role(s: Seen, switching: bool) -> Role:
    """The part's work as the engine reads a switch position: forwards and switching, or in
    reverse through its dead times."""
    one, none = np.ones(1), np.zeros(1)
    mid = (s.bottom + s.top) / 2
    rms = math.sqrt(mid**2 + (s.top - s.bottom) ** 2 / 12)
    on, back = (s.share * one, none) if switching else (none, s.share * one)
    return Role("part", 1, rms * one, on, back, one * switching, one * (not switching),
                current_on=max(s.bottom, 0.0) * one, current_off=s.top * one, current_mid=mid * one)  # fmt: skip


def _against(device: Device, q_rr: float) -> Device:
    """The switch as it turns on against the rectifier beside it: that part's recovery charge
    has the say, not its own. A part with measured energies keeps them (its own test's)."""
    charge = device.switch.charge
    if charge is None:
        return device
    said = charge.model_copy(update={"q_rr": q_rr, "q_rr_current": None})
    return device.model_copy(update={"switch": device.switch.model_copy(update={"charge": said})})


def gate_power(device: Device, f: float) -> float:
    """W driving the part's gate takes: its total gate charge at the drive, every period."""
    from motionsim.power.auxrail import gate_charge

    return gate_charge(device, V_DRIVE, 0.0)[0] * V_DRIVE * f


def _settled(device: Device, t_air: float, at: Callable[[float], tuple[float, float]]) -> tuple[float, float, float]:
    """A part's conduction and switching loss with the junction they settle at: its loss at
    its temperature, its temperature from its loss, until neither moves."""
    rth = sum(device.switch.thermal.r) + CASE_AIR
    tj, conduction, switching = t_air, 0.0, 0.0
    for _ in range(SETTLES):
        conduction, switching = at(min(tj, device.ratings.tj_max))
        tj = t_air + (conduction + switching) * rth
    return conduction, switching, tj


def switch_lost(device: Device, s: Seen, t_air: float, q_rr: float = 0.0) -> Lost:
    """What a MOSFET loses switching the triangle `s`: conduction, turn-off against s.v_off at
    its top, turn-on against s.v_on at its bottom with the rectifier's recovery charge."""
    part = _against(device, q_rr)
    role = _role(s, True)

    def at(tj: float) -> tuple[float, float]:
        off = mosfet_losses(part.switch, role, _op(s.v_off, s.f, t_air), tj, part.technology)[0]
        on = mosfet_losses(part.switch, role, _op(s.v_on, s.f, t_air), tj, part.technology)[0] if s.v_on > 0 else None
        return off.conduction, off.turn_off + (on.turn_on if on else 0.0)

    conduction, switching, tj = _settled(device, t_air, at)
    return Lost(conduction, switching, gate_power(device, s.f), tj)


def rectifier_lost(part: Device | Diode, s: Seen, t_air: float) -> Lost:
    """What a rectifier loses carrying the triangle `s`: a diode's drop on its mean current, or
    a MOSFET's channel in reverse with its body diode over two dead times a period."""
    if isinstance(part, Diode):
        loss = part.v_f * s.mean
        return Lost(loss, 0.0, 0.0, t_air + loss * (part.rth + CASE_AIR))
    role = _role(s, False)

    def at(tj: float) -> tuple[float, float]:
        lost = mosfet_losses(part.switch, role, _op(s.v_off, s.f, t_air, T_DEAD), tj, part.technology)[0]
        return lost.conduction + lost.dead_time, lost.recovery

    conduction, switching, tj = _settled(part, t_air, at)
    return Lost(conduction, switching, gate_power(part, s.f), tj)


def _name(part: Device | Diode) -> str:
    return part.name if isinstance(part, Diode) else part.part_number


def _rated(part: Device | Diode) -> tuple[float, float, float]:
    """A part's voltage, current and temperature ratings."""
    if isinstance(part, Diode):
        return part.v_max, part.i_nominal, part.tj_max
    return part.ratings.v_max, part.ratings.i_nominal, part.ratings.tj_max


@dataclass(frozen=True)
class Stress:
    """What a part is held against: the most it blocks with the share of its rating kept for
    it and how that voltage comes about, its peak current, and its hottest junction."""

    role: str  # "switch" or "rectifier"
    v: float
    kept: float
    how: str
    i_peak: float
    tj: float
    t_air: float
    i_mean: float = 0.0  # A, what a diode's rating is held against


def _checks(part: Device | Diode, x: Stress) -> list[guard.Check]:
    """A part against what it meets: what is wrong, by how much, and what puts it right."""
    ok, caution, fail = guard.Level.ok, guard.Level.caution, guard.Level.fail
    v_max, i_max, tj_max = _rated(part)
    what = "switch" if x.role == "switch" else "diode" if isinstance(part, Diode) else "synchronous MOSFET"
    its = f"its {what} ({_name(part)})"
    over = x.v - x.kept * v_max
    sees = f"{its} sees {x.v:.3g} V{x.how}, against {100 * x.kept:g} % of the {v_max:g} V it is rated for"
    if over > 1e-9 * v_max:
        sees += f": {over:.3g} V over; take a part rated {_class(x.v, x.kept):g} V or more"
    amps, where = (x.i_mean, "on average") if isinstance(part, Diode) else (x.i_peak, "at its peak")
    carries = f"{its} carries {amps:.3g} A {where}, against the {i_max:.3g} A it is rated for"
    if amps > i_max:
        carries += f": {amps - i_max:.2g} A over; take a part rated {buckfilter.e6(amps):g} A or more"
    hot = f"{its} settles at {x.tj:.0f} °C in {x.t_air:g} °C air, against the {tj_max:g} °C it is rated for"
    cooler = "a part of lower on-resistance or less charge, or more copper under it, cools it"
    level = ok if x.tj <= tj_max - MARGIN else caution if x.tj <= tj_max else fail
    if level is caution:
        hot += f": within {MARGIN:g} °C of it; {cooler}"
    elif level is fail:
        hot += f": {x.tj - tj_max:.0f} °C over; {cooler}"
    return [
        guard.Check(fail if over > 1e-9 * v_max else ok, f"{x.role} voltage", sees, FIELD),
        guard.Check(fail if amps > i_max else ok, f"{x.role} current", carries, FIELD),
        guard.Check(level, f"{x.role} temperature", hot, FIELD),
    ]


def _said(role: str, part: Device | Diode, lost: Lost, proposed: bool) -> dict:
    """A part as the page reads it: its name, whose it is, what it loses and how hot it runs."""
    v_max, i_max, tj_max = _rated(part)
    return {"role": role, "name": _name(part), "proposed": proposed, "diode": isinstance(part, Diode),
            "conduction": lost.conduction, "switching": lost.switching, "gate": lost.gate, "tj": lost.tj,
            "tj_max": tj_max, "v_max": v_max, "i_max": i_max}  # fmt: skip


def _drivable(parts: list[Device | Diode]) -> None:
    """Each MOSFET is one, and switches fully at the controller's drive: refused in words where not."""
    for part in parts:
        if isinstance(part, Diode):
            continue
        charge = part.switch.charge
        if part.switch.kind is not ChipKind.mosfet:
            raise Refusal(f"a small supply's switch is a MOSFET, and the {_name(part)} is not one",
                          "take a MOSFET for it: an IGBT's tail costs more than it saves at these frequencies", FIELD)  # fmt: skip
        if charge is not None and charge.v_plateau >= V_DRIVE:
            raise Refusal(f"the controller drives a gate to {V_DRIVE:g} V, and the {_name(part)}'s plateau lies at "
                          f"{charge.v_plateau:g} V: it would never switch on fully",
                          f"take a part whose plateau lies under {V_DRIVE:g} V", FIELD)  # fmt: skip


def _worst(a: Lost, b: Lost) -> Lost:
    return a if a.inside + a.gate >= b.inside + b.gate else b


@dataclass(frozen=True)
class BuckAsk:
    """A buck rail as its power stage sees it."""

    v_in: tuple[float, float]
    v_out: float
    i_out: float
    henry: float
    f_sw: float
    t_air: float
    r_class: float  # Ω, the class's own switches: the most a proposed part's has


def _buck_seen(a: BuckAsk, v: float, forced: bool) -> tuple[Seen, Seen]:
    """The switch's and the rectifier's currents at one input: the load with the inductor's
    ripple on it; lighter than half its ripple, through nought with two MOSFETs, and
    discontinuous from nought with a diode."""
    d = min(a.v_out / v, 1.0)
    ripple = a.v_out * (1 - d) / (a.henry * a.f_sw)
    bottom, top, on, off = a.i_out - ripple / 2, a.i_out + ripple / 2, d, 1 - d
    if bottom < 0 and not forced:
        top = math.sqrt(2 * a.i_out * ripple)
        bottom, on, off = 0.0, top * d / ripple, top * (1 - d) / ripple
    return Seen(on, bottom, top, a.f_sw, v, v), Seen(off, bottom, top, a.f_sw, v)


def buck(stage: Stage, a: BuckAsk) -> Made:
    """A buck's power stage of a MOSFET with a diode or a second MOSFET, each the part entered
    or the one proposed for the rail, judged at both ends of its input."""
    hi = a.v_in[1]
    forced = stage.build == "sync"
    peak = max(_buck_seen(a, v, forced)[0].top for v in a.v_in)
    ours = proposed_switch(hi, KEPT, peak, a.v_out * a.i_out, a.r_class)
    switch = stage.switch or ours
    rectifier = stage.rectifier or (ours if forced else proposed_diode(hi, a.i_out))
    _drivable([switch, rectifier])
    q_rr = rectifier.q_rr if isinstance(rectifier, Diode) else getattr(rectifier.switch.charge, "q_rr", 0.0)
    each = []
    for v in a.v_in:
        s, r = _buck_seen(a, v, forced)
        each.append((switch_lost(switch, s, a.t_air, q_rr), rectifier_lost(rectifier, r, a.t_air)))
    loss = tuple(sum(x.inside + x.gate for x in pair) for pair in each)
    top, low = _worst(each[0][0], each[1][0]), _worst(each[0][1], each[1][1])
    made = Made((loss[0], loss[1]), top.gate + low.gate, _hot_ohm(switch), max(top.tj, low.tj))
    made.checks = [*_checks(switch, Stress("switch", hi, KEPT, "", peak, top.tj, a.t_air)),
                   *_checks(rectifier, Stress("rectifier", hi, KEPT, "", peak, low.tj, a.t_air, a.i_out))]  # fmt: skip
    made.parts = [_said("switch", switch, top, stage.switch is None),
                  _said("rectifier", rectifier, low, stage.rectifier is None)]  # fmt: skip
    return made


def _hot_ohm(device: Device) -> float:
    """Ω of the switch at its rated current, hot: what it drops the input through at the worst."""
    curve = max(device.switch.conduction.curves, key=lambda c: c.tj)
    return curve.value[-1] / curve.current[-1] if curve.current[-1] > 0 else 0.0


def flyback(
    stage: Stage, a: flybackbuilt.Ask, b: flybackbuilt.Built
) -> tuple[Made, tuple[flybackbuilt.At, flybackbuilt.At]]:
    """A flyback's power stage of a primary MOSFET with a diode or a MOSFET on each output,
    each the part entered or the one proposed, judged at both ends of its input on the
    transformer and the clamp the class's flyback has. With it, the flyback at each input as
    these parts make it: the switch's and the rectifiers' loss theirs."""
    hi = a.v_in[1]
    spike = flybackbuilt.CLAMP * b.reflected
    v_sw = hi + spike
    p_out = sum(v * i for v, i in a.outputs)
    peak = max(x.i_peak for x in b.at)
    rms = max(x.i_peak * math.sqrt(x.duty / 3) for x in b.at)
    switch = stage.switch or proposed_switch(v_sw, flybackbuilt.SWITCH_KEPT, rms, p_out, flybackbuilt.R_ON)
    # Each output's rectifier blocks its own voltage and the input through the turns; the one
    # part is held against the most of them, and the largest secondary current.
    v_out, i_out = max(a.outputs, key=lambda o: o[0])[0], max(i for _, i in a.outputs)
    v_rect = v_out * (1 + hi / b.reflected)
    gives = [b.henry * x.i_peak * x.f / b.reflected for x in b.at]
    i_sec = 2 * i_out / min(gives)
    forced = stage.build == "sync"
    sec_rms = i_sec * math.sqrt(min(gives) / 3)
    ours = proposed_switch(v_rect, KEPT, sec_rms, v_out * i_out, flybackbuilt.V_RECT / max(i_sec, 1e-3))
    rectifier = stage.rectifier or (ours if forced else proposed_diode(v_rect, i_out))
    _drivable([switch, rectifier])
    each, at, drive = [], [], 0.0
    for x, share in zip(b.at, gives, strict=True):
        valley = max(x.v - flybackbuilt.VALLEY * b.reflected, 0.0)
        top = switch_lost(switch, Seen(x.duty, 0.0, x.i_peak, x.f, x.v + spike, valley), a.t_air)
        outs = [rectifier_lost(rectifier, Seen(share, 0.0, 2 * i / share, x.f, v_rect), a.t_air) for _, i in a.outputs]
        # The rectifiers together, at the hottest's temperature.
        each.append((top, Lost(sum(o.conduction for o in outs), sum(o.switching for o in outs),
                               sum(o.gate for o in outs), max(o.tj for o in outs))))  # fmt: skip
        gates = top.gate + each[-1][1].gate
        drive = max(drive, gates)
        at.append(replace(x, switch=top.inside + gates, rectifiers=sum(o.inside for o in outs)))
    top, low = _worst(each[0][0], each[1][0]), _worst(each[0][1], each[1][1])
    made = Made((at[0].loss, at[1].loss), drive, _hot_ohm(switch), max(top.tj, low.tj))
    how = f" (the {hi:.3g} V input, {b.reflected:.0f} V reflected and the clamp's spike at {flybackbuilt.CLAMP:g} times it)"
    turns = f" (its {v_out:g} V output and the {hi:.3g} V input through the turns)"
    made.checks = [
        *_checks(switch, Stress("switch", v_sw, flybackbuilt.SWITCH_KEPT, how, peak, top.tj, a.t_air)),
        *_checks(rectifier, Stress("rectifier", v_rect, KEPT, turns, i_sec, low.tj, a.t_air, i_out)),
    ]
    made.parts = [_said("switch", switch, top, stage.switch is None),
                  _said("rectifier", rectifier, low, stage.rectifier is None) | {"each": len(a.outputs)}]  # fmt: skip
    return made, (at[0], at[1])
