"""A unit with a solar input through a day: a home's load, the array's light, and where each
watt goes at every step. Energy only: no tariff and no money.

The unit is the one `run` works: a pack, the stage that holds the bus (or none), and the
inverter, with the solar stage (system.solar) on the same bus. The grid meets the home at the
inverter's outlets, so what the grid gives the home passes through no stage of the unit.

At each step the sun serves the home first, then fills the pack within what its cells accept
and the charge it is kept under, then goes out to the grid up to an export limit; what is left
is curtailed (the tracker leaves the maximum power point). A deficit comes from the pack down
to its reserve, then from the grid. A home asking more than the inverter gives takes the rest
from the grid. Nothing charges the pack from the grid.

The stages' losses come from a small table and not from a full solve at each step: `run` at
nine loads from nought to the rated power and at six loads coming back, `harvest` at eight
lights up to the day's brightest, the points closer together at the low end (as the square of
their number), where a home spends most of its day. Between its points a table is read along
a monotone cubic (PCHIP), which follows a loss that grows with the square of the power
without overshooting. The tests hold what a table passes within 0.1 % of the full solve and
the loss it gives within 1 %, between its points; at the one low power where a stage's loss
has a kink the table rounds it, and there the loss is off by up to about 2 % (what is passed,
by 0.2 %). The tables are
solved with the pack half charged and in the day's mean air: the loss's drift with the pack's
voltage and with the hour's air is left out.

The pack's charge is counted in ampere-hours at its terminal voltage (pack.Pack.terminal), so
what its resistance loses shows as charge that does not come back. With no grid, a pack at its
reserve and no sun, the unit sleeps and draws nothing.

Every power is W, every energy J, every time s from midnight.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.interpolate import PchipInterpolator

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.pack import LOW, Pack
from motionsim.power.solved import fingerprint, remembered
from motionsim.power.system.model import Case, Limit, Part, Unit
from motionsim.power.system.solar import Light, Solar, harvest, tracking
from motionsim.power.system.steady import run
from motionsim.solar import sky

Floats = NDArray[np.float64]

# Full cycles an iron-phosphate cell is usually sold for, to 80 % of its capacity at 25 °C. The
# cell's own datasheet replaces it.
LFP_CYCLES = 6000.0
# How the unit's tables are laid: loads out to the rated power, loads coming back, lights.
LOADS, BACK, LIGHTS = 8, 6, 8
# What stops a unit carrying a load with no grid.
RESERVE, CURRENT, RATING = "reserve", "current", "rating"
# A home's load through a day, hour by hour from midnight, as shares of its mean.
SHAPES: dict[str, tuple[float, ...]] = {
    # Low at night, a morning rise, a quiet day and a peak from six to ten in the evening.
    "evening": (
        0.45, 0.4, 0.4, 0.4, 0.4, 0.5, 0.9, 1.2, 1.0, 0.8, 0.7, 0.7,
        0.9, 0.8, 0.7, 0.7, 0.8, 1.2, 2.0, 2.4, 2.3, 1.8, 1.1, 0.65,
    ),
    "flat": (1.0,) * 24,
}  # fmt: skip


@dataclass(frozen=True)
class Household:
    """A home's load through a day: W from each time on, until the next."""

    time: Floats
    power: Floats

    @property
    def energy(self) -> float:
        """J over the day, each power held until the next time and the last until midnight."""
        return float(np.sum(self.power * np.diff(self.time, append=sky.DAY)))

    def at(self, time: Floats) -> Floats:
        """W at these times: the last power given at or before each."""
        return self.power[np.clip(np.searchsorted(self.time, time, side="right") - 1, 0, self.power.size - 1)]


def household(shape: str, kwh: float) -> Household:
    """One of the named days (SHAPES), scaled to `kwh` over the day."""
    if shape not in SHAPES:
        raise Refusal(f"a home's day is one of {', '.join(SHAPES)}, and {shape} was given")
    shares = np.asarray(SHAPES[shape], dtype=float)
    return Household(np.arange(24.0) * sky.HOUR, shares / shares.mean() * kwh * 1e3 / 24.0)


def own_load(time: ArrayLike, power: ArrayLike) -> Household:
    """The engineer's own day: W from each time (s from midnight, rising) until the next."""
    return Household(np.asarray(time, dtype=float), np.asarray(power, dtype=float))


@dataclass(frozen=True)
class Policy:
    """How a day is run: the charge the pack starts at, the charge it is filled to and the
    reserve it is emptied to (shares of full), whether there is a grid and the most it takes, W,
    the step, s, the load's power factor and the cells' temperature, °C."""

    soc_start: float = 0.5
    soc_most: float = 1.0
    reserve: float = LOW
    grid: bool = True
    export_most: float = math.inf
    step: float = 300.0
    power_factor: float = 1.0
    t_cells: float = 25.0
    # °C, the air the unit's losses are tabled in (left out: each day's mean). Given, a year's
    # days share one table: a stage's loss moves little with the air.
    t_air: float | None = None


# The policy a day is run on where none is given.
USUAL = Policy()


@dataclass(frozen=True)
class Curve:
    """A stage's two sides at the powers it was solved at, both rising, read between them along
    a monotone cubic. Past its last point it is held there. Under its first it runs straight to
    nought where that point is over nought on both sides (a stage passing nothing is not
    switched and loses nothing), and is held at it otherwise."""

    x: Floats
    y: Floats

    @cached_property
    def _up(self) -> PchipInterpolator:
        return PchipInterpolator(self.x, self.y)

    @cached_property
    def _down(self) -> PchipInterpolator:
        return PchipInterpolator(self.y, self.x)

    def y_at(self, x: float) -> float:
        if x < self.x[0]:
            return float(self.y[0] * max(x, 0.0) / self.x[0]) if self.y[0] > 0.0 else float(self.y[0])
        return float(self._up(min(x, self.x[-1])))

    def x_at(self, y: float) -> float:
        if y < self.y[0]:
            return float(self.x[0] * max(y, 0.0) / self.y[0]) if self.x[0] > 0.0 else float(self.x[0])
        return float(self._down(min(y, self.y[-1])))


def _curve(x: Sequence[float] | Floats, y: Sequence[float] | Floats) -> Curve:
    """A curve through the points that rise on both sides: one that does not rise over the last
    kept is dropped."""
    kept = [(float(x[0]), float(y[0]))]
    for a, b in zip(x[1:], y[1:], strict=True):
        if a > kept[-1][0] and b > kept[-1][1]:
            kept.append((a, b))
    return Curve(np.array([a for a, _ in kept], dtype=float), np.array([b for _, b in kept], dtype=float))


# A stage that passes nothing: read at any power, it gives next to none.
NOTHING = _curve((1e-9, 2e-9), (1e-9, 2e-9))


@dataclass(frozen=True)
class Tables:
    """A unit's stages over power, from `run` at a few loads."""

    need: Curve  # W at the outlets -> W the bus gives for it: the inverter's loss and the unit's own needs
    inverter: Floats  # W the inverter loses, at each of need's points
    out: Curve  # W the battery stage gives the bus -> W the pack gives at its terminals
    back: Curve  # W the battery stage takes from the bus -> W the pack takes
    held_by: str  # what holds the most the outlets give

    @property
    def ac_most(self) -> float:
        """W, the most the outlets give."""
        return float(self.need.x[-1])


def _loads(unit: Unit, case: Case) -> tuple[list[tuple[float, float, float, float]], str]:
    """`run` at loads from nought to the rated power, up to the first it does not hold: each
    load, what the pack gives for it, the battery stage's loss and the inverter's; and what
    holds the most."""
    rated = unit.rated_va * case.power_factor
    rows: list[tuple[float, float, float, float]] = []
    for k in range(LOADS + 1):
        r = run(unit, rated * (k / LOADS) ** 2, case)
        if r.first is not None or r.inverter is None:
            return rows, f"the {r.first.stage}: {r.first.words}" if r.first else "the inverter"
        stage = r.boost.p_in - r.boost.power if r.boost is not None else 0.0
        rows.append((r.p_load, r.p_pack, stage, r.inverter.p_loss))
    return rows, "the inverter's rating"


def _back(unit: Unit, case: Case) -> Curve:
    """The battery stage filling the pack, from `run` at loads coming back. With no such stage
    the bus is the pack: what it takes from the bus, the pack takes."""
    rated = unit.rated_va * case.power_factor
    if unit.boost is None:
        return _curve((rated, 10.0 * rated), (rated, 10.0 * rated))
    x: list[float] = []
    y: list[float] = []
    for k in range(1, BACK + 1):
        r = run(unit, -rated * (k / BACK) ** 2, case)
        if r.boost is None or any(m.stage == "boost" and m.level is guard.Level.fail for m in r.limits):
            break
        x.append(r.boost.p_in)
        y.append(-r.boost.power)
    return _curve(x, y) if len(x) > 1 else NOTHING


def _keyed(part: Part | None) -> tuple | None:
    return None if part is None else (fingerprint(part.device), part.op, part.f_sw, part.parallel)


@dataclass(frozen=True)
class _Asked:
    """A unit in a case, as the store of solved stages knows it (power.solved): each part by its
    content. The chargers are left out: no table runs them."""

    unit: Unit
    case: Case

    def key(self) -> tuple:
        u = self.unit
        boost = u.boost and (
            _keyed(u.boost.part),
            u.boost.v_bus,
            u.boost.phases,
            u.boost.inductance,
            u.boost.kind,
            u.boost.bridges,
        )
        aux = u.aux and (u.aux.watts, _keyed(u.aux.part), _keyed(u.aux.part_low), u.aux.inductance)
        legs = (u.legs, _keyed(u.inner))
        return (u.pack, u.output, u.rated_va, _keyed(u.inverter), boost, aux, u.supplies, legs, self.case)


def tables(unit: Unit, case: Case) -> Tables:
    """The unit's stages over power in a case. What the unit draws for itself at the pack (its
    capacitors, its control supplies) is counted on the bus with the 12 V supply's. Asked again
    for the same unit and case, the tables are the ones solved before."""
    return _tabled(_Asked(unit, case))


@remembered
def _tabled(asked: _Asked) -> Tables:
    unit, case = asked.unit, asked.case
    rows, held_by = _loads(unit, case)
    if len(rows) < 2:
        raise Refusal(f"the unit does not run a load at all, so a day cannot be worked: {held_by}")
    load, pack, stage, inverter = (np.asarray(c, dtype=float) for c in zip(*rows, strict=True))
    need = pack - stage
    return Tables(Curve(load, need), inverter, _curve(need, pack), _back(unit, case), held_by)


def sun_table(v_bus: float, solar: Solar, day: sky.Day, share: float) -> tuple[Curve | None, list[Limit]]:
    """The solar stage over power, from `harvest` at lights up to the day's brightest in the lit
    hours' mean air: W drawn from the array against W passed to the bus, and what the stage
    fails on, if anything. No table where the day is dark, or where the stage cannot pass the
    array's power at one of those lights: the array is then taken as giving nothing all day."""
    lit = day.irradiance > 0.0
    if not lit.any():
        return None, []
    air, brightest = float(day.t_ambient[lit].mean()), float(np.max(day.irradiance))
    x: list[float] = []
    y: list[float] = []
    limits: list[Limit] = []
    for k in range(1, LIGHTS + 1):
        h = harvest(v_bus, solar, Light(brightest * (k / LIGHTS) ** 2, air, tracking=share))
        limits = [m for m in h.limits if m.level is not guard.Level.ok]
        if h.stage is None:
            return None, limits
        x.append(h.p_array)
        y.append(h.p_bus)
    return _curve(x, y), limits


@dataclass(frozen=True)
class _Kit:
    """What a walk through a day reads: the unit's tables, the solar stage's, the pack at its
    cells' temperature and the policy."""

    tables: Tables
    sun: Curve
    pack: Pack
    rules: Policy


@dataclass(frozen=True)
class _Series:
    time: Floats
    pv: Floats  # W the tracker draws from the array where nothing is curtailed
    load: Floats


@dataclass
class _Flow:
    """One step's powers. The battery's is at its terminals, positive given; the grid's
    positive taken from it."""

    solar: float = 0.0  # W lost in the solar stage
    stage: float = 0.0  # in the battery stage
    inverter: float = 0.0
    own: float = 0.0  # the unit's own needs
    battery: float = 0.0
    grid: float = 0.0
    curtailed: float = 0.0
    unserved: float = 0.0
    short: str | None = None  # what held the unit short of the load


def _most_out(kit: _Kit, soc: float) -> tuple[float, str]:
    """W the pack gives at its terminals for a step, and what holds it: the charge left over
    its reserve, or its BMS (its current, its cut-off voltage)."""
    pack, e, r = kit.pack, kit.pack.ocv(soc), kit.pack.r(soc)
    left = max(soc - kit.rules.reserve, 0.0) * pack.capacity * sky.HOUR / kit.rules.step
    bms = min(math.inf if pack.i_discharge is None else pack.i_discharge, max(e - pack.v_cut, 0.0) / r)
    i, why = (left, RESERVE) if left <= bms else (bms, CURRENT)
    return i * (e - i * r), why


def _most_in(kit: _Kit, soc: float) -> float:
    """W the pack takes at its terminals for a step: what its cells accept, and no more charge
    than fills it to where it is kept."""
    pack = kit.pack
    room = max(kit.rules.soc_most - soc, 0.0) * pack.capacity * sky.HOUR / kit.rules.step
    i = min(pack.accepts(soc), room)
    return i * (pack.ocv(soc) + i * pack.r(soc))


def _split(kit: _Kit, f: _Flow, into: float, ac: float) -> None:
    """What the bus gives the inverter's side and what leaves the outlets: the difference is
    the inverter's loss, as its table has it, and the unit's own needs, the rest."""
    t = kit.tables
    lost = max(into - ac, 0.0)
    f.inverter = min(float(np.interp(ac, t.need.x, t.inverter)), lost) if ac > 0.0 else 0.0
    f.own = lost - f.inverter


def _surplus(kit: _Kit, f: _Flow, pv: tuple[float, float], load: tuple[float, float], soc: float) -> None:
    """The sun covers the home: the rest fills the pack, then goes to the grid, then is
    curtailed. `pv` is the array's power and the bus's of it; `load` the home's and the part
    of it the inverter carries."""
    t, rules = kit.tables, kit.rules
    (array, bus), (asked, ac) = pv, load
    need = t.need.y_at(ac)
    spare = bus - need
    charge = min(spare, t.back.x_at(_most_in(kit, soc)))
    taken = t.back.y_at(charge)
    f.battery, f.stage = -taken, charge - taken
    spare -= charge
    into = need
    if rules.grid and spare > 0.0:
        free = t.need.x_at(need + spare)
        out = min(free, t.ac_most, ac + rules.export_most)
        into = need + spare if out == free else min(max(t.need.y_at(out), need), need + spare)
        f.grid, ac, spare = -(out - ac), out, need + spare - into
    if spare > 0.0:
        used = bus - spare
        drawn = min(kit.sun.x_at(used), array) if used > 0.0 else 0.0
        f.curtailed, f.solar = array - drawn, drawn - used
    _split(kit, f, into, ac)
    if rules.grid:
        f.grid += asked - load[1]
    elif asked > load[1]:
        f.unserved, f.short = asked - load[1], RATING


def _deficit(kit: _Kit, f: _Flow, bus: float, load: tuple[float, float], soc: float) -> None:
    """The sun does not cover the home: the pack gives the rest down to its reserve, then the
    grid. With no grid the outlets give what the sun and the pack make, and the rest is unserved."""
    t, rules = kit.tables, kit.rules
    asked, ac = load
    lack = t.need.y_at(ac) - bus
    most, why = _most_out(kit, soc)
    given, drawn = lack, t.out.y_at(lack)
    if drawn > most:
        given, drawn = min(t.out.x_at(most), lack), most
        f.short = why
    f.battery, f.stage = drawn, drawn - given
    into = bus + given
    if given < lack:
        idle = t.need.y_at(0.0)
        ac = min(t.need.x_at(into), ac) if into >= idle else 0.0
        if into < idle and rules.grid:  # the grid carries the unit's own needs
            f.grid, into = idle - into, idle
    _split(kit, f, into, ac)
    if rules.grid:
        f.grid += asked - ac
    elif asked > ac:
        f.unserved, f.short = asked - ac, f.short or RATING


def _flows(kit: _Kit, array: float, asked: float, soc: float) -> _Flow:
    """One step: where the array's power and the home's load go, with the pack at a charge."""
    bus = kit.sun.y_at(array) if array > 0.0 else 0.0
    f = _Flow(solar=array - bus)
    ac = min(asked, kit.tables.ac_most)
    if bus >= kit.tables.need.y_at(ac):
        _surplus(kit, f, (array, bus), (asked, ac), soc)
    else:
        _deficit(kit, f, bus, (asked, ac), soc)
    return f


@dataclass
class Traces:
    """A day step by step. Each power is held from its time until the next."""

    step: float
    time: Floats
    pv: Floats  # W the tracker would draw from the array, nothing curtailed
    load: Floats  # W the home asks
    battery: Floats  # W at the pack's terminals: positive given, negative taken
    soc: Floats  # the pack's charge at the start of each step
    grid: Floats  # W: positive taken from the grid, negative given to it
    curtailed: Floats  # W of the array's left unharvested
    unserved: Floats  # W of the load not carried (with no grid)
    losses: dict[str, Floats]  # W lost, by stage
    cells: Floats  # W at the cells' open-circuit voltage: the battery's, before its resistance
    short: list[str | None]  # what held the unit short of the load at each step
    soc_end: float = 0.0

    @property
    def lost(self) -> Floats:
        """W lost in the unit, every stage together."""
        return np.sum(list(self.losses.values()), axis=0)


def _walk(kit: _Kit, series: _Series, soc: float) -> Traces:
    """The steps one after the other from a charge, the pack's charge counted in ampere-hours
    at its terminal voltage."""
    dt, pack = kit.rules.step, kit.pack
    flows, socs, cells = [], [], []
    for array, asked in zip(series.pv.tolist(), series.load.tolist(), strict=True):
        f = _flows(kit, array, asked, soc)
        v = pack.terminal(f.battery, soc) or pack.ocv(soc)
        socs.append(soc)
        cells.append(pack.ocv(soc) * f.battery / v)
        soc -= f.battery / v * dt / (pack.capacity * sky.HOUR)
        flows.append(f)

    def col(name: str) -> Floats:
        return np.array([getattr(f, name) for f in flows], dtype=float)

    losses = {"solar": col("solar"), "battery stage": col("stage"), "inverter": col("inverter"), "own": col("own")}
    return Traces(
        dt, series.time, series.pv, series.load, col("battery"), np.array(socs), col("grid"), col("curtailed"),
        col("unserved"), losses, np.array(cells), [f.short for f in flows], soc,
    )  # fmt: skip


@dataclass(frozen=True)
class Energy:
    """A day's figures. Energies are J; shares are of one."""

    sun: float  # what the array gave, less what was curtailed
    load: float  # what the home took
    imported: float
    exported: float
    curtailed: float
    lost: float  # in the unit's stages and its own needs
    self_consumption: float | None  # of the sun's energy, the share not exported
    self_sufficiency: float | None  # of the home's energy, the share not imported
    # Of the energy the battery stage took from the bus, the share it gives back to it: the way
    # in (bus to cells) times the way out (cells to bus). None where the pack was not both
    # filled and emptied.
    round_trip: float | None
    cycles: float  # equivalent full cycles: the ampere-hours in and out, over twice the capacity


def _energy(kit: _Kit, tr: Traces) -> Energy:
    dt = tr.step
    given, taken = np.maximum(tr.battery, 0.0), np.maximum(-tr.battery, 0.0)
    stage = tr.losses["battery stage"]
    bus_in = float(np.sum((taken + stage)[taken > 0.0])) * dt
    bus_out = float(np.sum((given - stage)[given > 0.0])) * dt
    cells_in, cells_out = float(np.sum(np.maximum(-tr.cells, 0.0))) * dt, float(np.sum(np.maximum(tr.cells, 0.0))) * dt
    sun = float(np.sum(tr.pv - tr.curtailed)) * dt
    load = float(np.sum(tr.load - tr.unserved)) * dt
    imported, exported = float(np.sum(np.maximum(tr.grid, 0.0))) * dt, float(np.sum(np.maximum(-tr.grid, 0.0))) * dt
    amp_hours = float(np.sum(np.abs(np.diff(np.append(tr.soc, tr.soc_end))))) * kit.pack.capacity
    return Energy(
        sun, load, imported, exported, float(np.sum(tr.curtailed)) * dt, float(np.sum(tr.lost)) * dt,
        (sun - exported) / sun if sun > 0.0 else None,
        (load - imported) / load if load > 0.0 else None,
        (cells_in / bus_in) * (bus_out / cells_out) if bus_in > 0.0 and cells_out > 0.0 else None,
        amp_hours / (2.0 * kit.pack.capacity),
    )  # fmt: skip


@dataclass
class DayRun:
    """A day worked: its traces, its figures, and what the solar stage fails on, if anything."""

    traces: Traces
    energy: Energy
    limits: list[Limit] = field(default_factory=list)


def _bus(unit: Unit) -> float:
    """The bus the solar stage steps up to: the held one, else the pack's, half charged."""
    return unit.boost.v_bus if unit.boost else unit.pack.ocv(0.5)


def _ready(unit: Unit, solar: Solar | None, day: sky.Day, policy: Policy) -> tuple[_Kit, Floats, list[Limit]]:
    """The tables a day is walked on, the array's power at each step, and the solar stage's limits."""
    time = np.arange(0.0, sky.DAY, policy.step)
    air = float(day.t_ambient.mean()) if policy.t_air is None else policy.t_air
    case = Case(policy.power_factor, 0.5, policy.t_cells, air)
    pack = replace(unit.pack, temperature=policy.t_cells)
    pv, sun = np.zeros(time.size), None
    limits: list[Limit] = []
    if solar is not None:
        share = tracking(solar, day)
        sun, limits = sun_table(_bus(unit), solar, day, share)
        light, t_cell = np.interp(time, day.time, day.irradiance), np.interp(time, day.time, day.t_cell)
        if sun is not None:
            pv = share * solar.array.power_available(light, t_cell)
    return _Kit(tables(unit, case), sun or NOTHING, pack, policy), pv, limits


def a_day(unit: Unit, solar: Solar | None, day: sky.Day, load: Household, policy: Policy = USUAL) -> DayRun:
    """The unit through a day's light and a home's load, step by step (see the module's words
    for the order each watt goes in). At every step what comes in is what goes out: the array's
    power, the grid's and the pack's against the load, the export, the charge, what is curtailed
    and every stage's loss."""
    kit, pv, limits = _ready(unit, solar, day, policy)
    return _worked(kit, pv, load, limits)


def _worked(kit: _Kit, pv: Floats, load: Household, limits: list[Limit]) -> DayRun:
    time = np.arange(0.0, sky.DAY, kit.rules.step)
    traces = _walk(kit, _Series(time, pv, load.at(time)), kit.rules.soc_start)
    return DayRun(traces, _energy(kit, traces), limits)


@dataclass(frozen=True)
class Outage:
    """The grid gone from an hour of the day, for so many hours (to midnight at the latest),
    and the loads kept on through it (left out: the whole home)."""

    from_hour: float
    hours: float
    loads: Household | None = None


@dataclass
class Backup:
    """An outage worked: whether the loads were carried through, and if not what stopped the
    unit first and at what hour. The traces are the outage's, walked to its end: after a stop
    they show what the sun and the pack would still give."""

    carried: bool
    stopped_by: str | None
    stopped_at: float | None  # hour of the day
    soc_start: float  # the pack's charge as the grid goes, from the day's run to that hour
    soc_end: float  # at the stop, or at the outage's end
    served: float  # J the loads took
    asked: float  # J they asked
    traces: Traces


def backup(
    unit: Unit, solar: Solar | None, day: sky.Day, load: Household, outage: Outage, policy: Policy = USUAL
) -> Backup:
    """The grid gone for part of a day. The day is run with its grid up to the outage's hour,
    and from the charge the pack then has the unit carries the loads alone: from the sun, then
    the pack down to its reserve. It stops at the first step it falls short: the pack empty at
    its reserve (the hour is placed within the step by the share of it that was carried), the
    most the outlets give, or the pack's current."""
    kit, pv, _ = _ready(unit, solar, day, policy)
    time = np.arange(0.0, sky.DAY, policy.step)
    before = _walk(kit, _Series(time, pv, load.at(time)), policy.soc_start)
    gone = (time >= outage.from_hour * sky.HOUR) & (time < (outage.from_hour + outage.hours) * sky.HOUR)
    if not gone.any():
        raise Refusal("the outage lies within the day: from an hour of it, for a time longer than a step")
    start = float(before.soc[gone][0])
    loads = (outage.loads or load).at(time[gone])
    tr = _walk(replace(kit, rules=replace(policy, grid=False)), _Series(time[gone], pv[gone], loads), start)
    asked = float(np.sum(loads)) * tr.step
    short = np.flatnonzero(tr.unserved > 1e-6)
    if short.size == 0:
        return Backup(True, None, None, start, tr.soc_end, asked, asked, tr)
    k = int(short[0])
    why = tr.short[k] or RATING
    carried = 1.0 - tr.unserved[k] / loads[k] if why == RESERVE else 0.0
    said = {
        RESERVE: f"the pack is empty at its reserve, {policy.reserve:.0%}",
        CURRENT: "the pack's current: its BMS lets no more out",
        RATING: f"the most the outlets give, {kit.tables.ac_most / 1e3:.3g} kW, held by {kit.tables.held_by}",
    }[why]
    served = float(np.sum(loads[:k])) * tr.step + carried * loads[k] * tr.step
    end = float(tr.soc[k + 1]) if why == RESERVE and k + 1 < tr.soc.size else float(tr.soc[k])
    return Backup(False, said, float(tr.time[k] + carried * tr.step) / sky.HOUR, start, end, served, asked, tr)


def seasons(
    site: sky.Site, airs: tuple[float, float, float, float] = (10.0, 22.0, 12.0, 2.0), cloud: float = 1.0
) -> tuple[tuple[sky.Day, float], ...]:
    """Four clear days that stand for a year at a site, each for a quarter of it: the March
    equinox, the June solstice, the September equinox and the December solstice, each in its own
    air, °C. `cloud` is the share of the clear sky's light that gets through, the same all year:
    a clear sky every day overstates a year's sun."""
    return tuple(
        (sky.clear_day(site, n, t_ambient=air, cloud=cloud, step=300.0), 0.25)
        for n, air in zip((80, 172, 266, 355), airs, strict=True)
    )


@dataclass(frozen=True)
class Life:
    """The battery's equivalent full cycles over a year, and the years its cells' cycle life
    then lasts. Cycles alone: the cells' ageing with time and temperature is not counted."""

    cycles: float  # a year
    cycle_life: float  # full cycles the cells are sold for
    years: float | None  # None where the pack is never cycled
    days: tuple[float, ...]  # each representative day's cycles


def cycles_a_year(
    unit: Unit,
    solar: Solar | None,
    days: Sequence[tuple[sky.Day, float]],
    load: Household,
    policy: Policy = USUAL,
    cycle_life: float = LFP_CYCLES,
) -> Life:
    """The battery's cycles over a year from a few days that stand for it (see `seasons`), each
    with the share of the year it stands for. Each day is run twice, the second from the charge
    the first ended at, so that it starts where the day before left the pack. The cycle life is
    the caller's figure: no model of the cells' wear is behind it."""
    each = []
    for day, _ in days:
        kit, pv, limits = _ready(unit, solar, day, policy)
        first = _worked(kit, pv, load, limits)
        again = replace(kit, rules=replace(policy, soc_start=first.traces.soc_end))
        each.append(_worked(again, pv, load, limits).energy.cycles)
    whole = sum(w for _, w in days)
    a_year = sky.DAYS * sum(c * w for c, (_, w) in zip(each, days, strict=True)) / whole
    return Life(a_year, cycle_life, cycle_life / a_year if a_year > 0.0 else None, tuple(each))
