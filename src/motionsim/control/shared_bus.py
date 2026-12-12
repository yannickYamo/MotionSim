"""The whole unit on one shared bus at once: every stage with its own loops, run together through
time on the one bus capacitor, so what one does shows on the others (a motor started on the
output pulling the bus the battery stage holds, while the 12 V supply draws from it and a
charger feeds the pack).

Each stage keeps its own controller and its own averaged plant (power_loops, three_level_loops,
bridge_loops): nothing of their maths is written again here. What is new is only what joins them:

- The time grid. Every controller is stepped at its own sample rate on one fine grid, whose step
  is the fastest controller's sample over SUBSTEPS (the sub-step each stage's own run takes): a
  controller samples at the first step of the grid at or after each of its instants, exactly
  where its period is a whole number of steps (the usual unit's: 10, 20 and 62.5 µs on 1.25 µs),
  within a step where it is not. Each plant is advanced on its own run's sub-step (its sample
  over SUBSTEPS, rounded to a whole number of grid steps), and the bus on every step.
- The bus. One capacitor, the unit's bank (system.capacitors.bus_capacitance; on three-level
  legs its two halves in series, the middle floating as forming3's does): its voltage moves by
  what the stage holding it gives less what the others draw, over its capacitance. What holds it
  is given as a source behind a conductance, and the bus is stepped exactly for that linear part
  (a stiff pack behind a small bank needs no smaller step): a boost gives (1 − d)·i_L, bridges
  what their averaged plant gives (a CLLC its source behind its resistance), and with no stage
  between, the pack itself through its resistance.
- The inverter's draw. Its averaged legs take from the bus the power they put into the filter,
  ½·3·(u_d·i_d + u_q·i_q), the same as the duty cycles times the phase currents summed (the
  phase currents sum to nought): its plant (_Ac) carries no loss, so none is added. The voltage
  the legs make is the duty cycles times the bus as it stands at each of the plant's sub-steps,
  and its controller is given the bus as it stands at its sample: a sagging bus shows on the
  output where the controller runs out of room.
- The 12 V supply draws its bridge's side-a current, its side a standing at the bus as its
  controller samples. A charger feeds the pack's terminals from its own link: the pack (its open
  voltage behind its resistance) is where it joins the bus stage, and with no stage between, the
  bus itself.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field, replace

import numpy as np

from motionsim import pack as packs
from motionsim.control import bridge_loops as bl
from motionsim.control import power_loops as loops
from motionsim.control import three_level_loops as tl
from motionsim.control import unit_bridges
from motionsim.control.power_loops import SETTLED, SUBSTEPS, Connected, Draw
from motionsim.control.stand_in import made, making
from motionsim.errors import Refusal
from motionsim.power import ac_out, three_level
from motionsim.power.system import capacitors
from motionsim.power.system.model import Unit

# A stage is within its limits where its current stays within this share over the most it is let carry.
OVER_LIMIT = 0.05
# The bus held by a boost is clamped this far over its set point (a braking chopper), as its own run's is.
CLAMP = 1.1


# ---------------------------------------------------------------------------------------------
# The stages as the unit tunes them: the boost and the inverter as the unit's own runs tune them.


def boost_stage(unit: Unit, t_cold: float = 0.0) -> tuple[loops.BoostGains, loops.BoostStage, loops.Battery]:
    """The unit's boost tuned for a nearly empty pack at t_cold °C: its gains, its stage and its
    battery."""
    assert unit.boost is not None
    pack = replace(unit.pack, temperature=t_cold)
    phases = unit.boost.phases
    f = unit.boost.part.f_sw or 50e3
    henry = loops.boost_inductance(pack.ocv(packs.LOW), unit.boost.v_bus, unit.rated_va, f, phases)
    stage = loops.BoostStage(henry, phases, capacitors.bus_capacitance(unit))
    battery = loops.Battery(pack, packs.LOW)
    i_converter = 1.5 * unit.rated_va / pack.ocv(packs.LOW)
    return loops.boost_tuned(stage, battery, f, unit.boost.v_bus, i_converter=i_converter), stage, battery


def bus_voltage(unit: Unit) -> float:
    """V the bus is held at: the boost's set point, or the pack's own nearly empty."""
    return unit.boost.v_bus if unit.boost else unit.pack.ocv(packs.LOW)


def _i_limit(unit: Unit) -> float:
    return 2.0 * math.sqrt(2) * unit.rated_va / (math.sqrt(3) * unit.output.v_ll)


def forming_stage(unit: Unit) -> loops.FormingGains:
    """The two-level output's gains, on its filter as the unit sizes it."""
    v_bus, f = bus_voltage(unit), unit.inverter.f_sw or 20e3
    flt = ac_out.sized_filter(unit.output, unit.rated_va, v_bus, f)
    return loops.forming_tuned(unit.output.v_ll, unit.output.f, flt.henry, flt.farad, f, _i_limit(unit))


def forming3_stage(unit: Unit) -> tuple[tl.Forming3Gains, float]:
    """The three-level output's gains, and each half of the bus's capacitance (F)."""
    v_bus, f = bus_voltage(unit), unit.inverter.f_sw or 20e3
    flt = three_level.sized_filter(unit.output, unit.rated_va, v_bus, f)
    base = loops.forming_tuned(unit.output.v_ll, unit.output.f, flt.henry, flt.farad, f, _i_limit(unit))
    c_half = 2.0 * capacitors.bus_capacitance(unit)
    return tl.forming3_tuned(base, c_half, v_bus), c_half


# ---------------------------------------------------------------------------------------------
# What happens through a run.


@dataclass(frozen=True)
class Events:
    """What happens through a run together: what hangs on the output (each at its own instant),
    what the 12 V side draws (None: its own run's step, unit_bridges.aux_draw), whether a
    charger charges the pack from the start, and the cells' temperature (None: the unit's cold
    cells, as the bus stage's own run takes them)."""

    connected: Connected = field(default_factory=Connected)
    aux: Draw | None = None
    charging: bool = False
    t_cells: float | None = None


def events_of(unit: Unit, u: dict, charging: bool = True) -> Events:
    """The unit's own runs at once: half the load switched on the output at 20 ms and the motor
    started across it at 100 ms (as the inverter's own run), the 12 V side's step at 5 ms, and a
    charger charging from the start."""
    load = u["load"]
    loads = (loops.LinearLoad(0.5 * float(load["kw"]), float(load["pf"]), at=0.02),)
    motors = (
        (loops.motor_for(float(load["motor_kw"]), 4, unit.output.v_ll, unit.output.f, at=0.1),)
        if load.get("motor_kw")
        else ()
    )
    return Events(Connected(loads, motors), charging=charging)


def _changes(unit: Unit, events: Events) -> np.ndarray:
    """s, each instant something changes through the run."""
    c = events.connected
    at = [x.at for x in c.loads] + [x.at for x in c.motors] + [x.at for x in c.returned]
    at += [x.off for x in c.loads if x.off is not None] + [x.off for x in c.returned if x.off is not None]
    draw = _aux_draw(unit, events)
    if draw is not None:
        p = np.asarray(draw.power, dtype=float)
        at += [float(x) for x in np.asarray(draw.time, dtype=float)[1:][np.diff(p) != 0]]
    return np.array(sorted({float(x) for x in at if x > 0.0}))


def _aux_draw(unit: Unit, events: Events) -> Draw | None:
    if unit.aux is None:
        return None
    return events.aux if events.aux is not None else unit_bridges.aux_draw(unit)


def _held_at(draw: Draw, t: float) -> float:
    """W the draw stands at, at t."""
    i = bisect.bisect_right(draw.time.tolist(), t) - 1
    return float(draw.power[min(max(i, 0), len(draw.power) - 1)])


# ---------------------------------------------------------------------------------------------
# The pack's terminals, and the bus.


class _Terminals:
    """The pack's terminals: its open voltage behind its resistance, and a charger's current
    into them."""

    def __init__(self, pack, soc: float) -> None:
        self.pack = pack
        self.e, self.r = pack.ocv(soc), pack.r(soc)
        self.i_ch = 0.0  # A a charger gives them

    def v(self, i_out: float) -> float:
        """V at the terminals where the bus stage takes i_out (A)."""
        return self.e - self.r * (i_out - self.i_ch)


class _Bus:
    """The one capacitor every stage shares."""

    def __init__(self, v: float, c: float, clamp: float | None) -> None:
        self.v, self.c, self.clamp = v, c, clamp
        self.dumped = 0.0  # J the clamp took

    def step(self, i_src: float, g_src: float, i_drawn: float, h: float) -> float:
        """The bus over h s, exactly for its linear part: fed i_src − g_src·v, drawn i_drawn.
        Returns its mean voltage over the step."""
        rise, v0 = i_src - i_drawn, self.v
        if g_src > 0.0:
            v_inf = rise / g_src
            x = h * g_src / self.c
            fall = math.exp(-x)
            self.v = v_inf + (v0 - v_inf) * fall
            mean = v_inf + (v0 - v_inf) * (1.0 - fall) / x
        else:
            self.v = v0 + h * rise / self.c
            mean = 0.5 * (v0 + self.v)
        if self.clamp is not None and self.v > self.clamp:
            self.dumped += 0.5 * self.c * (self.v * self.v - self.clamp * self.clamp)
            self.v = self.clamp
        return mean


# ---------------------------------------------------------------------------------------------
# What holds the bus: a boost, bridges, or the pack itself.


class _Stage:
    """What every stage on the bus has: its controller's sample period (None: it has none) and
    the most current it is let carry, given and taken (A)."""

    name = ""
    ts: float | None = None
    most: tuple[float, float] = (math.inf, math.inf)

    def __init__(self, record: int) -> None:
        self.record = record
        self.samples = 0
        self.least = math.inf  # V, the least bus it saw at its samples
        self.high = self.low = 0.0  # A, its measured current at its most each way
        self.keep: dict[str, list] = {"in": [], "out": []}

    def _seen(self, v_bus: float, i: float) -> None:
        self.least = min(self.least, v_bus)
        self.high, self.low = max(self.high, i), min(self.low, i)

    def _kept(self, inputs: tuple, outputs: tuple) -> None:
        if self.samples < self.record:
            self.keep["in"].append(inputs)
            self.keep["out"].append(outputs)
        self.samples += 1


class _BoostHold(_Stage):
    """The boost holding the bus, its controller as its own run steps it."""

    name = "bus stage"

    def __init__(self, tuned: tuple, pack: _Terminals, p0: float, record: int) -> None:
        super().__init__(record)
        g, stage, battery = tuned
        self.g, self.ts, self.pack = g, g.ts, pack
        self.most = (g.i_discharge, g.i_charge)
        self.l_eq = stage.inductance / stage.phases
        self.ctl = made(loops.BoostController, g, "bus")
        self.i_l = loops._steady_current(battery.pack, battery.soc, p0)
        v_pack = pack.v(self.i_l)
        self.duty = self.applied = 1.0 - v_pack / g.v_ref
        self.ctl.xv = self.i_l - p0 / v_pack
        self.i_src, self.g_src = (1.0 - self.applied) * self.i_l, 0.0
        self.collapsed = False

    def sample(self, v_bus: float, p_ff: float) -> None:
        v_pack = self.pack.v(self.i_l)
        self._seen(v_bus, self.i_l)
        self.applied = self.duty
        self.duty = self.ctl.step(v_bus, self.i_l, v_pack, p_ff)
        self._kept((v_bus, self.i_l, v_pack, p_ff), (self.duty, self.ctl.i_ref))

    def advance(self, v_bus: float, h: float) -> None:
        v_pack = self.pack.v(self.i_l)
        self.i_l = self.i_l + h * (v_pack - (1.0 - self.applied) * v_bus) / self.l_eq
        self.i_src = (1.0 - self.applied) * self.i_l
        # Under the pack the boost holds nothing: the bus is the pack's, through the high switches' diodes.
        self.collapsed = self.collapsed or v_bus <= self.pack.v(self.i_l)

    @property
    def i_out(self) -> float:
        """A out of the pack's terminals."""
        return self.i_l

    def stored(self) -> float:
        return 0.5 * self.l_eq * self.i_l * self.i_l


class _OnBusDab(bl._DabPlant):
    """A dual active bridge whose side b is the shared bus: what it gives it is found as its own,
    and the shared bus is moved by it with the others'."""

    def charge(self, load: float, h: float) -> None:
        self.i_b = self.i_src - self.g_src * self.v_b


class _OnBusCllc(bl._CllcPlant):
    """A CLLC whose side b is the shared bus, as _OnBusDab."""

    def charge(self, load: float, h: float) -> None:
        self.i_b = self.i_src - self.g_src * self.v_b


Controller = bl.DabController | bl.CllcController
Plant = bl._DabPlant | bl._CllcPlant


def _started(tuned: tuple, first: float, measured: str, on_bus: bool) -> tuple[Controller, Plant, float]:
    """A bridge's controller and plant where its run starts (bridge_loops' dab_start, cllc_start),
    and its phase shift or frequency there. on_bus: its side b is the shared bus."""
    g, link, ends = tuned
    if isinstance(link, bl.DabLink):
        ctl, plant = bl.dab_start(g, link, ends, first, measured, _OnBusDab if on_bus else bl._DabPlant)
        return ctl, plant, ctl.phi
    made, tank = bl.cllc_start(g, link, ends, first, measured, _OnBusCllc if on_bus else bl._CllcPlant)
    return made, tank, made.f


class _BridgeHold(_Stage):
    """Bridges (dual active bridges or CLLCs) holding the bus from the pack, their controller as
    their own run steps it."""

    name = "bus stage"

    def __init__(self, tuned: tuple, pack: _Terminals, p0: float, record: int) -> None:
        super().__init__(record)
        g, link, ends = tuned
        self.g, self.ts, self.pack, self.ends = g, g.ts, pack, replace(ends, e_a=pack.e, r_a=pack.r)
        self.most = (g.i_give, g.i_take)
        self.dab = isinstance(link, bl.DabLink)
        with making("bus"):
            self.ctl, self.plant, self.u = _started((g, link, self.ends), p0, "a", True)
        self.decide = bl._Decide(self.u, self.dab)
        self.applied = self.u
        self.collapsed = False

    def sample(self, v_bus: float, p_ff: float) -> None:
        plant = self.plant
        plant.ends = replace(self.ends, e_a=self.pack.e + self.pack.r * self.pack.i_ch)
        plant.v_b = v_bus
        reads = plant.reads("a")
        self._seen(v_bus, reads[1])
        self.applied = self.u
        self.u = self.decide(self.ctl, reads, p_ff)
        self._kept((*self.decide.inputs(reads), p_ff), (self.u, self.ctl.i_ref))
        plant.found(self.applied)

    def advance(self, v_bus: float, h: float) -> None:
        self.plant.v_b = v_bus
        self.plant.advance(self.applied, 0.0, h)
        self.collapsed = self.collapsed or v_bus < bl.COLLAPSED * self.g.v_ref

    @property
    def i_src(self) -> float:
        return self.plant.i_src

    @property
    def g_src(self) -> float:
        return self.plant.g_src

    @property
    def i_out(self) -> float:
        return self.plant.i_a

    def stored(self) -> float:
        return 0.0


class _PackHold(_Stage):
    """No stage between: the pack holds the bus itself, through its resistance."""

    name = "pack"

    def __init__(self, pack: _Terminals) -> None:
        super().__init__(0)
        self.pack = pack
        limit = pack.pack.i_discharge
        self.most = (math.inf if limit is None else limit, math.inf)
        self.i_out = 0.0
        self.collapsed = False

    def sample(self, v_bus: float, p_ff: float) -> None:
        """It has no controller."""

    def advance(self, v_bus: float, h: float) -> None:
        self.i_out = (self.pack.e - v_bus) / self.pack.r
        self._seen(v_bus, self.i_out)

    @property
    def i_src(self) -> float:
        return self.pack.e / self.pack.r + self.pack.i_ch

    @property
    def g_src(self) -> float:
        return 1.0 / self.pack.r

    def stored(self) -> float:
        return 0.0


# ---------------------------------------------------------------------------------------------
# What draws from the bus: the output (two levels or three), and the 12 V supply; and a charger.


class _Output(_Stage):
    """The output on two-level legs, its controller and its AC as forming_through steps them,
    its legs made from the bus as it stands."""

    name = "inverter"

    def __init__(self, g: loops.FormingGains, connected: Connected, v_bus: float, record: int) -> None:
        super().__init__(record)
        self.g, self.ts, self.motors = g, g.ts, connected.motors
        self.most = (g.i_limit, g.i_limit)
        self.ctl = made(loops.FormingController, g, "inverter")
        self.ac = loops._Ac(g, connected.loads, connected.motors, connected.returned)
        self.duty = loops._duties(self.ac.vd - g.w * g.l_f * self.ac.iq, 0.0, 1.0, 0.0, v_bus)
        self.cs = (1.0, 0.0)
        self.per_volt = (0.0, 0.0)  # what the legs make in the frame, per volt of the bus
        self.i_bus = 0.0
        self.rows: dict[str, list] = {k: [] for k in ("t", "v", "i", "lim", "speed", "p", "bus")}

    def sample(self, t: float, v_bus: float) -> None:
        ac = self.ac
        c, s = math.cos(self.ctl.theta), math.sin(self.ctl.theta)
        od, oq = ac.load(t)
        measured = (loops._abc(ac.vd, ac.vq, c, s), loops._abc(ac.id, ac.iq, c, s), loops._abc(od, oq, c, s))
        applied = self.duty
        self.duty = self.ctl.step(*measured, v_bus)
        self._kept((*measured[0], *measured[1], *measured[2], v_bus), self.duty)
        mean = (applied[0] + applied[1] + applied[2]) / 3.0
        self.cs = (c, s)
        self.per_volt = loops._dq(applied[0] - mean, applied[1] - mean, applied[2] - mean, c, s)
        self._row(t, v_bus, 1.5 * v_bus * (self.per_volt[0] * ac.id + self.per_volt[1] * ac.iq))
        self._seen(v_bus, math.hypot(ac.id, ac.iq))

    def _row(self, t: float, v_bus: float, p: float) -> None:
        ac, rows = self.ac, self.rows
        rows["t"].append(t)
        rows["v"].append(math.hypot(ac.vd, ac.vq) * math.sqrt(1.5))
        rows["i"].append(math.hypot(ac.id, ac.iq))
        rows["lim"].append(self.ctl.limited)
        rows["p"].append(p)
        rows["bus"].append(v_bus)
        if ac.machines:
            first = ac.machines[0]
            rows["speed"].append(first.speed / (self.g.w / (first.m.poles / 2)))

    def advance(self, v_bus: float, h: float, t: float) -> None:
        ud, uq = self.per_volt[0] * v_bus, self.per_volt[1] * v_bus
        self.i_bus = 1.5 * (ud * self.ac.id + uq * self.ac.iq) / v_bus
        self.ac.step(ud, uq, t, h)

    def ran(self) -> loops.Forming:
        """The output's run, with its figures as its own run's."""
        rows = self.rows
        t = np.array(rows["t"])
        speed = np.array(rows["speed"]) if self.motors else None
        run = loops._AcRun(t, np.array(rows["v"]), np.array(rows["i"]), np.array(rows["lim"]), speed,
                           np.array(rows["p"]))  # fmt: skip
        return loops._forming_figures(self.g, run, self.motors, self.keep if self.record else {})

    def neutral(self) -> tl.Neutral | None:
        return None


class _Output3(_Output):
    """The output on three-level legs, its controller, its AC and the bus's two halves as
    forming3_through steps them; the halves together are the shared bus."""

    def __init__(self, tuned: tuple, connected: Connected, v_bus: float, record: int) -> None:
        g, c_half = tuned
        super().__init__(g, connected, v_bus, record)
        self.ctl = made(tl.Forming3Controller, g, "inverter")
        self.split = tl._Split(tl.Halves(v_bus, c_half))
        self.refs = tuple(2.0 * d - 1.0 for d in self.duty)
        self.applied = self.refs
        self.halves: dict[str, list] = {"up": [], "low": [], "n": []}

    def sample(self, t: float, v_bus: float) -> None:
        ac, split = self.ac, self.split
        assert isinstance(self.ctl, tl.Forming3Controller)
        c, s = math.cos(self.ctl.theta), math.sin(self.ctl.theta)
        od, oq = ac.load(t)
        measured = (loops._abc(ac.vd, ac.vq, c, s), loops._abc(ac.id, ac.iq, c, s), loops._abc(od, oq, c, s))
        self.applied = self.refs
        self.refs = self.ctl.step3(*measured, (split.up, split.low))
        self._kept((*measured[0], *measured[1], *measured[2], split.up, split.low), self.refs)
        self.cs = (c, s)
        ud, uq = loops._dq(*tl._made(self.applied, split.up, split.low), c, s)  # type: ignore[arg-type]
        self._row(t, v_bus, 1.5 * (ud * ac.id + uq * ac.iq))
        for key, x in (("up", split.up), ("low", split.low), ("n", split.i_n)):
            self.halves[key].append(x)
        self._seen(v_bus, math.hypot(ac.id, ac.iq))

    def advance(self, v_bus: float, h: float, t: float) -> None:
        ac, split, (c, s) = self.ac, self.split, self.cs
        # The halves together stand at the shared bus; the middle floats as forming3's does.
        apart = split.up - split.low
        split.up, split.low = 0.5 * (v_bus + apart), 0.5 * (v_bus - apart)
        ud, uq = loops._dq(*tl._made(self.applied, split.up, split.low), c, s)  # type: ignore[arg-type]
        self.i_bus = 1.5 * (ud * ac.id + uq * ac.iq) / v_bus
        split.step(self.applied, loops._abc(ac.id, ac.iq, c, s), h)  # type: ignore[arg-type]
        ac.step(ud, uq, t, h)

    def neutral(self) -> tl.Neutral | None:
        t = np.array(self.rows["t"])
        halves = np.array([self.halves["up"], self.halves["low"]])
        return tl._neutral(t, halves, np.array(self.halves["n"]), loops.TWO_PI / self.g.w, self.split.bus.v_bus)


class _Aux(_Stage):
    """The 12 V supply: its bridge's controller and plant as dab_through steps them, its side a
    the bus as it stands when its controller samples."""

    name = "12 V supply"

    def __init__(self, tuned: tuple, draw: Draw, v_bus: float, record: int) -> None:
        super().__init__(record)
        g, link, ends = tuned
        self.g, self.ts, self.draw, self.ends = g, g.ts, draw, replace(ends, e_a=v_bus)
        self.most = (g.i_give, g.i_take)
        with making("aux"):
            self.ctl, self.plant = bl.dab_start(g, link, self.ends, _held_at(draw, 0.0), "b")
        self.u = self.applied = self.ctl.phi
        self.i_bus = self.plant.i_a
        self.side_b: list[float] = []

    def sample(self, t: float, v_bus: float) -> None:
        plant = self.plant
        plant.ends = replace(self.ends, e_a=v_bus)
        reads = plant.reads("b")
        self._seen(v_bus, reads[1])
        load = _held_at(self.draw, t)
        self.applied = self.u
        self.u = self.ctl.step(*reads, load)
        self._kept((*reads, load), (self.u, self.ctl.i_ref))
        self.side_b.append(plant.v_b)

    def advance(self, v_bus: float, h: float, t: float) -> None:
        self.plant.advance(self.applied, _held_at(self.draw, t), h)
        self.i_bus = self.plant.i_a

    def measured(self) -> float:
        return self.plant.i_b


class _Charger(_Stage):
    """A charger's isolated stage feeding the pack's terminals from its own link, its controller
    and plant as its own run steps them; the pack it charges is the terminals as they stand,
    less its own current's drop, when its controller samples."""

    name = "charger"

    def __init__(self, tuned: tuple, pack: _Terminals, record: int) -> None:
        super().__init__(record)
        g, link, ends = tuned
        self.g, self.ts, self.pack, self.ends = g, g.ts, pack, ends
        self.most = (g.i_give, g.i_take)
        self.dab = isinstance(link, bl.DabLink)
        with making("charger"):
            self.ctl, self.plant, self.u = _started((g, link, replace(ends, e_b=pack.e)), 0.0, "b", False)
        self.applied = self.u
        self.decide = bl._Decide(self.u, self.dab)

    def sample(self, t: float, v_node: float) -> None:
        plant = self.plant
        plant.ends = replace(self.ends, e_b=v_node - self.ends.r_b * self.pack.i_ch)
        reads = plant.reads("b")
        self._seen(v_node, reads[1])
        self.applied = self.u
        self.u = self.decide(self.ctl, reads, 0.0)
        self._kept((*self.decide.inputs(reads), 0.0), (self.u, self.ctl.i_ref))
        plant.found(self.applied)

    def advance(self, v_bus: float, h: float, t: float) -> None:
        self.plant.advance(self.applied, 0.0, h)
        self.pack.i_ch = self.plant.into_pack()


# ---------------------------------------------------------------------------------------------
# The unit put together, and stepped.


Hold = _BoostHold | _BridgeHold | _PackHold


def _lost(hold: Hold) -> float:
    """W the bus stage loses now (its pack's resistance is the pack's): a boost and the pack
    none, a dual active bridge what its efficiency takes, a CLLC its series resistance's."""
    if not isinstance(hold, _BridgeHold):
        return 0.0
    p = hold.plant
    if hold.dab:
        return p.v_a * p.i_a - p.i_src * p.v_b
    assert isinstance(p.link, bl.CllcLink)
    return p.link.r_series * p.i_b * p.i_b


@dataclass
class _Parts:
    """The stages on the bus, the pack's terminals and the bus."""

    hold: Hold
    output: _Output
    aux: _Aux | None
    charger: _Charger | None
    pack: _Terminals
    bus: _Bus
    notes: list[str] = field(default_factory=list)

    def drawn(self) -> list[_Output | _Aux]:
        return [self.output] if self.aux is None else [self.output, self.aux]

    def sampled(self) -> list:
        """Every stage with a controller, with the plant beside it."""
        out: list = [self.output, *([self.aux] if self.aux else []), *([self.charger] if self.charger else [])]
        return out if isinstance(self.hold, _PackHold) else [self.hold, *out]


def _charger_of(unit: Unit, events: Events, pack: _Terminals, record: int) -> tuple[_Charger | None, list[str]]:
    if not events.charging:
        return None, []
    if unit.chargers is None:
        return None, ["the unit has no charger: none charges through the run"]
    try:
        tuned = unit_bridges.charger_stage(unit, False, float(pack.pack.temperature))
    except Refusal as e:
        return None, [f"no charger charges through the run: {e}"]
    return _Charger(tuned, pack, record), []


def _parts(unit: Unit, u: dict, events: Events, bank: float, record: int) -> _Parts:
    """Every stage tuned as its own run tunes it, set where the run starts: the output unloaded,
    the 12 V side at its first load, the bus held at its set point under what they draw."""
    cold = float(u.get("cells_cold") or 0) if events.t_cells is None else float(events.t_cells)
    pack = _Terminals(replace(unit.pack, temperature=cold), packs.LOW)
    v0 = bus_voltage(unit)
    if unit.legs == "two":
        output: _Output = _Output(forming_stage(unit), events.connected, v0, record)
    else:
        output = _Output3(forming3_stage(unit), events.connected, v0, record)
    draw = _aux_draw(unit, events)
    aux = None if draw is None else _Aux(unit_bridges.aux_stage(unit), draw, v0, record)
    p0 = 0.0 if aux is None else aux.plant.v_a * aux.plant.i_a
    charger, notes = _charger_of(unit, events, pack, record)
    c = bank * capacitors.bus_capacitance(unit)
    hold: Hold
    if unit.boost is None:
        hold = _PackHold(pack)
        i0 = loops._steady_current(pack.pack, packs.LOW, p0)
        return _Parts(hold, output, aux, charger, pack, _Bus(pack.v(i0), c, None), notes)
    if unit.boost.bridged:
        hold = _BridgeHold(unit_bridges.bus_stage(unit, cold), pack, p0, record)
        return _Parts(hold, output, aux, charger, pack, _Bus(unit.boost.v_bus, c, None), notes)
    tuned = boost_stage(unit, cold)
    hold = _BoostHold(tuned, pack, p0, record)
    return _Parts(hold, output, aux, charger, pack, _Bus(unit.boost.v_bus, c, CLAMP * unit.boost.v_bus), notes)


@dataclass
class _Clock:
    """The fine grid, and each stage's place on it: its next sample (a step of the grid), how
    many samples it has taken, and how many steps its plant takes at once."""

    h: float
    n: int
    next: list[int]
    taken: list[int]
    every: list[int]


def _clock(parts: _Parts, seconds: float) -> _Clock:
    stages = parts.sampled()
    h = min(s.ts for s in stages) / SUBSTEPS
    n = math.ceil(seconds / h) + 1
    every = [max(1, round(s.ts / SUBSTEPS / h)) for s in stages]
    return _Clock(h, n, [0] * len(stages), [0] * len(stages), every)


@dataclass
class _Ledger:
    """J through the run: out of the cells, lost in the pack and in the bus stage, given the pack
    by a charger, drawn by the output and the 12 V supply; and what the bus and the bus stage
    hold where it starts."""

    cells: float = 0.0
    pack_lost: float = 0.0
    stage_lost: float = 0.0
    charged: float = 0.0
    drawn: float = 0.0
    held0: float = 0.0

    def add(self, parts: _Parts, mean: float, i_drawn: float, h: float) -> None:
        pack, hold = parts.pack, parts.hold
        i_cell = (pack.e - mean) / pack.r if isinstance(hold, _PackHold) else hold.i_out - pack.i_ch
        node = mean if isinstance(hold, _PackHold) else pack.v(hold.i_out)
        self.cells += h * pack.e * i_cell
        self.pack_lost += h * pack.r * i_cell * i_cell
        self.stage_lost += h * _lost(hold)
        self.charged += h * node * pack.i_ch
        self.drawn += h * mean * i_drawn


# What the run keeps: the time, the bus and the pack's terminals (V); the current into the bus from its stage,
# out of it to the inverter and the 12 V supply, and into the pack from a charger (A); the current out of the
# pack's terminals into the bus stage (A); and the 12 V side (V).
TRACES = ("t", "bus", "pack", "bus stage", "inverter", "12 V supply", "charger", "pack current", "12 V side")


@dataclass
class _Traces:
    """What the run keeps at each of the fastest controller's samples."""

    every: int
    rows: dict[str, list[float]] = field(default_factory=lambda: {k: [] for k in TRACES})

    def keep(self, parts: _Parts, t: float) -> None:
        rows, hold, v = self.rows, parts.hold, parts.bus.v
        rows["t"].append(t)
        rows["bus"].append(v)
        rows["pack"].append(v if isinstance(hold, _PackHold) else parts.pack.v(hold.i_out))
        rows["bus stage"].append(hold.i_src - hold.g_src * v)
        rows["inverter"].append(parts.output.i_bus)
        rows["12 V supply"].append(parts.aux.i_bus if parts.aux else 0.0)
        rows["charger"].append(parts.pack.i_ch)
        rows["pack current"].append(hold.i_out)
        rows["12 V side"].append(parts.aux.plant.v_b if parts.aux else 0.0)


def _sample(parts: _Parts, clock: _Clock, k: int, p_drawn: float) -> None:
    """Each controller whose instant has come takes its sample."""
    t, v = k * clock.h, parts.bus.v
    for i, stage in enumerate(parts.sampled()):
        if k < clock.next[i]:
            continue
        if stage is parts.hold:
            stage.sample(v, p_drawn)
        elif isinstance(stage, _Charger):
            stage.sample(t, v if isinstance(parts.hold, _PackHold) else parts.pack.v(parts.hold.i_out))
        else:
            stage.sample(t, v)
        clock.taken[i] += 1
        clock.next[i] = round(clock.taken[i] * stage.ts / clock.h)


def _advance(parts: _Parts, clock: _Clock, k: int) -> None:
    """Each plant whose sub-step has come is moved over it, on the bus as it stands."""
    t, v, h = k * clock.h, parts.bus.v, clock.h
    for i, stage in enumerate(parts.sampled()):
        if k % clock.every[i] == 0:
            if stage is parts.hold:
                stage.advance(v, clock.every[i] * h)
            else:
                stage.advance(v, clock.every[i] * h, t)
    if isinstance(parts.hold, _PackHold):
        parts.hold.advance(v, h)


def _stepped(parts: _Parts, clock: _Clock) -> tuple[_Traces, _Ledger]:
    """The stages and the bus stepped together over the fine grid, until the run's end or until
    the bus falls to where what holds it holds nothing."""
    traces = _Traces(round(min(s.ts for s in parts.sampled()) / clock.h))
    ledger = _Ledger(held0=0.5 * parts.bus.c * parts.bus.v**2 + parts.hold.stored())
    p_drawn = sum(s.i_bus for s in parts.drawn()) * parts.bus.v
    hold, bus, h = parts.hold, parts.bus, clock.h
    for k in range(clock.n):
        _sample(parts, clock, k, p_drawn)
        _advance(parts, clock, k)
        i_drawn = sum(s.i_bus for s in parts.drawn())
        mean = bus.step(hold.i_src, hold.g_src, i_drawn, h)
        ledger.add(parts, mean, i_drawn, h)
        p_drawn = i_drawn * bus.v
        if k % traces.every == 0:
            traces.keep(parts, k * h)
        if hold.collapsed or not math.isfinite(bus.v):
            parts.notes.append(f"the bus fell to where its stage holds nothing at {k * h * 1e3:.1f} ms: the run stops")
            break
    return traces, ledger


# ---------------------------------------------------------------------------------------------
# The run together, and its figures.


@dataclass
class Together:
    """The unit through a run on its one bus."""

    t: np.ndarray  # s, at each of the fastest controller's samples
    v_bus: np.ndarray  # V
    v_pack: np.ndarray  # V at the pack's terminals
    # A: the bus stage's into the bus, the inverter's and the 12 V supply's out of it, a charger's into the pack,
    # and the pack's out of its terminals into the bus stage.
    currents: dict[str, np.ndarray]
    v_twelve: np.ndarray | None  # V, the 12 V side; None without a 12 V supply
    output: loops.Forming  # the output through the run, at its own samples, with its figures
    neutral: tl.Neutral | None  # three-level legs' halves; None on two levels
    held_by: str  # "boost", "dab", "cllc" or "pack"
    v_ref: float  # V the bus is held at (with the pack holding it, where it starts)
    v_min: float
    v_max: float
    dip: float  # the bus's deepest fall, as a share of v_ref
    overshoot: float  # its highest rise, as a share of v_ref
    # s after the last change until the bus stays within 1 % (of v_ref; with the pack holding it, of where it
    # ends); None: it does not.
    settle: float | None
    least: dict[str, float]  # V, the least bus each stage saw at its samples (a charger: the pack's terminals)
    within: dict[str, bool]  # each stage within its limits
    collapsed: bool  # the bus fell to where its stage holds nothing, and the run stopped
    energy: dict[str, float]  # J through the run
    notes: list[str] = field(default_factory=list)
    recorded: dict[str, dict] = field(default_factory=dict)

    @property
    def output_dip(self) -> float:
        """The output's deepest fall, as a share of its rated line voltage."""
        return self.output.dip

    @property
    def ok(self) -> bool:
        """Every stage within its limits, the bus never lost."""
        return all(self.within.values()) and not self.collapsed

    def traces(self) -> dict[str, np.ndarray]:
        """The bus, the pack's terminals, the output's line voltage (rms, its envelope) and each
        stage's current, on one time base."""
        v_out = np.interp(self.t, self.output.t, self.output.v_rms)
        return {"t": self.t, "bus": self.v_bus, "pack": self.v_pack, "output": v_out, **self.currents}


def _within(stage: _Stage) -> bool:
    """Its measured current within the most it is let carry each way, give or take OVER_LIMIT."""
    give, take = stage.most
    tol = OVER_LIMIT * max(m for m in (give, take, 1.0) if math.isfinite(m))
    return stage.high <= give + tol and -stage.low <= take + tol


def _limits(parts: _Parts, ran: loops.Forming, v_min_pack: float) -> dict[str, bool]:
    hold, out = parts.hold, parts.output
    found = {hold.name: _within(hold) and not hold.collapsed and v_min_pack >= parts.pack.pack.v_cut}
    # The output within its current, on a bus high enough to make its rated line voltage.
    found[out.name] = ran.i_peak <= (1.0 + OVER_LIMIT) * ran.i_limit and out.least >= math.sqrt(2.0) * ran.v_rated
    for stage in (parts.aux, parts.charger):
        if stage is not None:
            found[stage.name] = _within(stage)
    return found


def _energy(parts: _Parts, ledger: _Ledger) -> dict[str, float]:
    bus = parts.bus
    stored = 0.5 * bus.c * bus.v**2 + parts.hold.stored() - ledger.held0
    out = {
        "cells": ledger.cells, "charged": ledger.charged, "pack_lost": ledger.pack_lost,
        "stage_lost": ledger.stage_lost, "clamped": bus.dumped, "drawn": ledger.drawn, "stored": stored,
    }  # fmt: skip
    spent = sum(out[k] for k in ("pack_lost", "stage_lost", "clamped", "drawn", "stored"))
    out["residual"] = ledger.cells + ledger.charged - spent
    return out


def run_together(unit: Unit, u: dict, seconds: float, events: Events, record: int = 0, bank: float = 1.0) -> Together:
    """The unit's stages run together through `seconds` of `events` on one bus: the bus stage
    (a boost, bridges, or the pack itself) holding it, the output and the 12 V supply drawing
    from it, a charger feeding the pack, each with its own loops at its own rate. u: the unit's
    entries (its cold cells and its load, as unit_of gives them); bank: the share of its bus
    bank fitted (its loops tuned on the whole); record: how many of each controller's samples
    to keep for its C's replay."""
    loops._check("run's length", seconds)
    loops._check("share of the bus bank", bank)
    parts = _parts(unit, u, events, bank, record)
    traces, ledger = _stepped(parts, _clock(parts, seconds))
    rows = {k: np.array(v) for k, v in traces.rows.items()}
    t, v = rows["t"], rows["bus"]
    ran = parts.output.ran()
    pack_held = isinstance(parts.hold, _PackHold)
    v_ref = float(v[0]) if pack_held else float(parts.hold.g.v_ref)  # type: ignore[union-attr]
    collapsed = parts.hold.collapsed
    changes = _changes(unit, events)
    settle = None if collapsed else loops._settled(t, v, float(v[-1]) if pack_held else v_ref, SETTLED, changes)
    v_min, v_max = float(v.min()), float(v.max())
    return Together(
        t=t, v_bus=v, v_pack=rows["pack"], currents={k: rows[k] for k in TRACES[3:8]},
        v_twelve=rows["12 V side"] if unit.aux is not None else None, output=ran,
        neutral=parts.output.neutral(), held_by="pack" if unit.boost is None else unit.boost.kind, v_ref=v_ref,
        v_min=v_min, v_max=v_max, dip=max(0.0, 1.0 - v_min / v_ref), overshoot=max(0.0, v_max / v_ref - 1.0),
        settle=settle, least={s.name: s.least for s in (parts.hold, *parts.sampled()) if math.isfinite(s.least)},
        within=_limits(parts, ran, float(rows["pack"].min())), collapsed=collapsed, energy=_energy(parts, ledger),
        notes=parts.notes, recorded={s.name: s.keep for s in parts.sampled()} if record else {},
    )  # fmt: skip
