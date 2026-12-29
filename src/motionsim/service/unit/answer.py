"""The answer for the whole unit: its cases, each stage's own verdict, and the worst case it is judged on."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass

from motionsim import pack as packs
from motionsim.device.schema import Device
from motionsim.engine.point import Result
from motionsim.power import system
from motionsim.power.passives import Wound
from motionsim.power.system import stability
from motionsim.service.unit.defaults import USUAL
from motionsim.service.unit.levels import _level, _limit, _rank
from motionsim.service.unit.meetings import (
    _interactions,
    _start,
)
from motionsim.service.unit.model import _n, unit_of
from motionsim.service.unit.sun import sunlit
from motionsim.service.unit.together import begun
from motionsim.service.validate import _number
from motionsim.service.workspace import Workspace

# --- The answer ------------------------------------------------------------------------------


def _henry(h: float) -> str:
    """An inductance in the unit a reader expects: mH from a millihenry up, else µH."""
    return f"{h * 1e3:.3g} mH" if h >= 1e-3 else f"{h * 1e6:.3g} µH"


def _case(unit: system.Unit, r: system.Running, name: str) -> dict:
    return {
        "name": name,
        "soc": r.soc,
        "t_cells": r.t_cells,
        "t_air": r.t_air,
        "p_pack": r.p_pack,
        "v_pack": r.v_pack,
        "i_pack": r.i_pack,
        "efficiency": r.efficiency,
        "hours": system.hours(unit, r) if r.first is None else None,
        "first": _limit(r.first),
        "level": _level(*(x.level for x in r.limits)),
    }


@dataclass(frozen=True)
class _Stage:
    """A stage as the answer names it."""

    id: str
    name: str  # as its checks name it
    part: str  # the part or parts its switches are


@dataclass(frozen=True)
class _Worked:
    """What a stage came to at the case."""

    results: list[Result]  # each of its bridges', for the hottest junction among them
    loss: float  # W in its switches
    efficiency: float | None


def _worked(results: list[Result], loss: float, p_out: float, banks: list[Wound]) -> _Worked:
    """A stage's loss with its capacitors', and the efficiency that makes: what it gives over
    what it gives and loses."""
    loss += sum(b.loss for b in banks)
    return _Worked(results, loss, p_out / (p_out + loss) if p_out > 0 else None)


def _battery(pack: packs.Pack, r: system.Running, found: list[dict]) -> dict:
    """The battery as the first of the stages: its cells, what they lose at the case, the energy
    they hold, and its checks."""
    return {
        "id": "pack", "name": "battery", "part": f"{pack.series} cells in series ({pack.chemistry.said}), "
        f"{pack.capacity:g} Ah", "loss": (r.i_pack or 0) ** 2 * pack.r(r.soc), "efficiency": None,
        "tj_peak": None, "said": f"{pack.energy / 3.6e9:.3g} MWh to the last tenth" if pack.energy > 3.6e9
        else f"{pack.energy / 3.6e6:.3g} kWh to the last tenth",
        "checks": found, "level": max((x["level"] for x in found), key=_rank, default="ok"),
    }  # fmt: skip


def _supplies(r: system.Running, found: list[dict]) -> dict:
    """The unit's own control supplies as one of its stages: what they draw from the pack, and
    each rail."""
    from motionsim.service.path import supplies_of

    assert r.supplies is not None
    return {
        "id": "supplies", "name": "control supplies", "part": "parts by class", "loss": r.supplies.drawn,
        "efficiency": None, "tj_peak": None, "said": r.supplies.why, "checks": found,
        "level": max((x["level"] for x in found), key=_rank, default="ok"), "rails": supplies_of(r.supplies)["rails"], "sequence": r.supplies.sequence,
    }  # fmt: skip


def _own(r: system.Running) -> list[dict]:
    """The control supplies' row, where the unit's point was worked out as far as them."""
    if r.supplies is None:
        return []
    found = [
        {"level": x.level.name, "topic": x.topic, "message": x.words} for x in r.limits if x.stage == "control supplies"
    ]
    return [_supplies(r, found)]


def _passives(wound: list[Wound], times: int = 1) -> dict:
    """A stage's inductors, transformer and capacitors for the answer: each one's design, loss,
    room and checks. `times` is how many of the stage there are (the chargers)."""
    return {
        "passives": [
            {
                "id": w.id, "name": w.name, "count": w.count * times, "loss": w.loss * times,
                "volume": w.volume * times, "said": w.said, "level": w.level.name,
                # The figures are one stage's; what all of the stages lose is `loss`.
                **{k: v for k, v in w.figures.items() if k not in ("p_core", "p_copper")},
                "checks": [{"level": c.level.name, "topic": c.topic, "message": c.message} for c in w.checks],
            }
            for w in wound
        ]
    }  # fmt: skip


def _bus_row(unit: system.Unit, b, caps: list, passed: float) -> tuple:
    """The bus stage's row: a boost's phases, or bridges alike, of which the run gives one
    bridge's switches and wound parts (`phases` is how many), counted for all of them."""
    assert unit.boost is not None
    if not unit.boost.bridged:
        said = f"{b.phases} phases of {b.magnetic.henry * 1e6:.3g} µH holding the bus at {b.v_b:.0f} V"
        return _worked([b.bridges[0].stage], b.p_switches + b.p_wound + passed, b.p_out, caps), said, \
            _passives(b.wound + caps)  # fmt: skip
    n = b.phases
    name = {"dab": "dual active bridge", "cllc": "CLLC"}[unit.boost.kind]
    said = f"{n} × {name}, each through {b.magnetic.henry * 1e6:.3g} µH, holding the bus at {b.v_b:.0f} V"
    worked = _worked([b.bridges[0].stage], n * (b.p_switches + b.p_wound) + passed, b.p_out, caps)
    passives = {"passives": _passives(b.wound, n)["passives"] + _passives(caps)["passives"]}
    return worked, said, passives


def _stages(unit: system.Unit, r: system.Running, charging: system.Charging | None) -> list[dict]:
    """Each stage at the usual case: its part, what it loses, its hottest junction, its checks."""
    out = []

    def checks(name: str) -> list[dict]:
        found = [x for x in r.limits if x.stage == name]
        if name == "charger" and charging is not None:
            found = charging.limits
        return [{"level": x.level.name, "topic": x.topic, "message": x.words} for x in found]

    def one(stage: _Stage, worked: _Worked, said: str, extra: dict | None = None, *, rated: Device) -> None:
        hot = max((s.tj_switch_peak for s in worked.results), default=None)
        # The junction's rating beside its peak: how far the stage has come towards it.
        found = checks(stage.name)
        out.append(
            {
                "id": stage.id, "name": stage.name, "part": stage.part, "loss": worked.loss,
                "efficiency": worked.efficiency, "tj_peak": hot, "tj_max": float(rated.ratings.tj_max), "said": said,
                "checks": found, "level": max((x["level"] for x in found), key=_rank, default="ok"),
            } | (extra or {})
        )  # fmt: skip

    caps, passed = r.capacitors, system.capacitors.passed(r, r.capacitors)
    out.append(_battery(unit.pack, r, checks("battery")))
    if r.boost is not None and unit.boost is not None:
        worked, said, passives = _bus_row(unit, r.boost, caps.get("boost", []), passed)
        one(_Stage("boost", "boost", unit.boost.part.device.part_number), worked, said, passives,
            rated=unit.boost.part.device)  # fmt: skip
    if r.inverter is not None:
        i = r.inverter
        one(
            _Stage("inverter", "inverter", unit.inverter.device.part_number),
            _worked([i.stage], i.p_loss, abs(i.p_load), caps.get("inverter", [])),
            f"{unit.output.v_ll:g} V at {unit.output.f:g} Hz through {_henry(i.filter.henry)} and "
            f"{i.filter.farad * 1e6:.3g} µF a phase",
            _passives(i.wound + caps.get("inverter", [])) | {"v_bus_least": float(i.v_bus_least)},
            rated=unit.inverter.device,
        )  # fmt: skip
    if r.aux is not None and unit.aux is not None:
        a = r.aux
        one(
            _Stage("aux", "12 V supply", f"{unit.aux.part.device.part_number}, {unit.aux.part_low.parallel} × "
                   f"{unit.aux.part_low.device.part_number}"),
            _worked([x.stage for x in a.bridges], a.p_switches + a.p_wound, a.p_out, caps.get(system.AUX, [])),
            f"a dual active bridge giving {a.p_out:.0f} W at {system.TWELVE:g} V",
            _passives(a.wound + caps.get(system.AUX, [])),
            rated=unit.aux.part.device,
        )  # fmt: skip
    if charging is not None and charging.bridge is not None and charging.pfc is not None and unit.chargers:
        c = unit.chargers
        stages = [s for s in (charging.pfc.stage, *[x.stage for x in charging.bridge.bridges]) if s is not None]
        banks = sum(x.loss for x in charging.capacitors)
        loss = (charging.pfc.p_loss + charging.bridge.p_switches + charging.bridge.p_wound + banks) * c.count
        one(
            _Stage("charger", "charger", c.pfc.device.part_number),
            _Worked(stages, loss, charging.p_pack / charging.p_drawn),
            f"{c.count} × a totem-pole PFC and a dual active bridge, {c.each / 1e3:g} kW each",
            _passives(charging.pfc.wound + charging.bridge.wound + charging.capacitors, c.count),
            rated=c.pfc.device,
        )  # fmt: skip
    return out


def _said(
    unit: system.Unit, kw: float, hours: float | None, ac: system.Charging | None, dc: system.Charging | None,
    efficiency: float | None,
) -> str:  # fmt: skip
    """What the unit delivers, in a line: how long it runs, how soon it is full again, how much
    of what the cells give reaches the outlets."""
    said = (
        f"{kw / 1e3:g} kW at {unit.output.v_ll:g} V for {hours:.3g} h on one charge" if hours
        else f"{kw / 1e3:g} kW at {unit.output.v_ll:g} V is not held"
    )  # fmt: skip
    if ac is not None and ac.hours:
        said += (
            f"; full again in {ac.hours:.3g} h from a {unit.chargers.inlet / 1e3:g} kW AC point"
            if unit.chargers
            else ""
        )
        if dc is not None and dc.hours:
            said += f", {dc.hours:.2g} h on DC fast"
    if efficiency:
        said += f"; {100 * efficiency:.1f} % from the cells to the outlets"
    return said


def _assumed(data: dict, unit: system.Unit, tau: float) -> list[str]:
    """What the answer takes as given that the unit's file does not say."""
    told_air = data.get("air")
    told: dict = told_air if isinstance(told_air, dict) else {}
    assumed = [
        "inductors and transformers on the usual cores and materials by their class figures, built for the rated "
        "power and judged at each load; a winding's own warming over a spell is not followed",
        "junctions without thermal capacity of their own: a step reaches them at once",
    ]
    if told.get("sink_minutes", USUAL["air"]["sink_minutes"]) == USUAL["air"]["sink_minutes"]:
        assumed.append(f"heatsinks that warm in {tau / 60:g} minutes, the usual figure where yours is not measured")
    if unit.chargers or unit.aux:
        assumed.append(
            "the dual active bridges' turn-off eased by the legs' own output capacitance, and their soft turn-on "
            "judged by the charge that capacitance holds"
        )
    return assumed


def _first(first: system.Limit | None, held_hot: tuple[float, system.Limit | None]) -> dict | None:
    """The first limit the unit meets at its load; where it meets none, the one just past the
    most it holds in hot air, said as not reached."""
    if first is not None:
        return _limit(first)
    p, past = held_hot
    if past is None:
        return None
    return {"stage": past.stage, "topic": past.topic, "words": past.words, "level": "ok", "past": p}


def _figures(unit: system.Unit, early: dict, held_hot: tuple, found_in: dict) -> dict:
    """The answer's figures: the key figures given first, then the rest, in the answer's order."""
    ac, dc, plug, spells = found_in["ac"], found_in["dc"], found_in["plugged"], found_in["spells"]
    return {
        "kw": early["kw"],
        "v_ll": early["v_ll"],
        "hours": early["hours"],
        "efficiency": early["efficiency"],
        "held_kw": held_hot[0] / 1e3,
        "rated_kw": early["rated_kw"],
        "charge_hours": ac.hours if ac else None,
        "fast_hours": dc.hours if dc else None,
        "energy_kwh": unit.pack.energy / 3.6e6,
        "plugged_hours": plug.hours if plug else None,
        "endless_kw": plug.endless / 1e3 if plug else None,
        "spells": [{"seconds": x.seconds, "kw": x.p / 1e3, "limit": _limit(x.limit)} for x in spells],
    }


def worst_duty(u: dict) -> tuple[float, float, float, float, float]:
    """The load (W), its power factor, the rated and the hot air (°C) and the cold cells (°C)
    a merged unit is judged at: one reading, shared by the answer and the parts' ranking."""
    load, air = u["load"], u["air"]
    kw = 1e3 * _n(load, "kw", "load", 0, 1e5, "load")
    pf = _n(load, "pf", "load's power factor", 0.05, 1, "load")
    rated_air = _n(air, "rated", "air temperature", -40, 70, "air")
    hot_air = _n(air, "hot", "hot air temperature", -40, 70, "air")
    cold = _number(u.get("cells_cold"), "cold cells", low=-40, high=40, field="cells_cold")
    return kw, pf, rated_air, hot_air, cold


def answer(data: dict, ws: Workspace) -> dict:
    """The whole unit: the answer, the places its stages meet, each stage's verdict."""
    steps = answer_steps(data, ws)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def _with_the_sun(sun: dict | None, stages: list[dict], interactions: list[dict]) -> dict:
    """A unit with an array: its tracking stage among the stages, what its day finds among the
    findings, and the day, the year and what held it short as the answer's own block."""
    if sun is None:
        return {}
    stages.append(sun["stage"])
    interactions += sun["findings"]
    return {"sun": {k: sun[k] for k in ("day", "life", "limits")}}


def _spells(unit: system.Unit, hot: system.Case, held: tuple, tau: float, judging: bool) -> list:
    """What the unit holds for each spell. Heat over time is judged on the longest; where that
    is long enough for the heatsinks to settle, it is what is held for good, and a judging
    answer leaves out the shorter spells, which set no level."""
    if judging and max(system.SPELLS) >= 10 * tau:
        return system.over_time(unit, hot, tau=tau, steady=held, spells=(max(system.SPELLS),))
    return system.over_time(unit, hot, tau=tau, steady=held)


def answer_steps(data: dict, ws: Workspace, judging: bool = False) -> Generator[dict, None, dict]:
    """The same answer, worked out in steps: the key figures as each is found, with no level and
    no verdict word (D270), then the whole answer, the only one that judges. `judging`: only its
    levels are wanted (a charted way judged, judged.py): the searches whose figures do not set a
    level are not made, and each level is the answer's own."""
    unit, u = unit_of(data, ws)
    ran = begun(unit, u)  # every stage at once on the bus, on a worker while the rest is worked out
    load, air, (kw, pf, rated_air, hot_air, cold) = u["load"], u["air"], worst_duty(u)
    hot = system.Case(pf, packs.LOW, cold, hot_air)  # an empty pack, cold cells and hot air
    usual = system.run(unit, kw, system.Case(pf, 0.5, 25.0, rated_air))
    worst = system.run(unit, kw, hot)
    cases: dict[str, dict] = {
        "usual": _case(unit, usual, f"half charged, {rated_air:g} °C air") | {"_r": usual},
        "worst": _case(unit, worst, f"nearly empty, cells at {cold:g} °C, {hot_air:g} °C air") | {"_r": worst},
    }
    early = {
        "kw": kw / 1e3, "v_ll": unit.output.v_ll, "hours": cases["usual"]["hours"], "efficiency": usual.efficiency,
        "rated_kw": unit.rated_va * pf / 1e3,
    }  # fmt: skip
    yield {"figures": early}
    rated = unit.rated_va * pf
    held_hot = system.held_at_least(unit, hot, rated) if judging else system.held(unit, hot)
    yield {"figures": early | {"held_kw": held_hot[0] / 1e3}}
    back_kw = 1e3 * _n(load, "back_kw", "power coming back", 0, 1e5, "load") if load.get("back_kw") else 0.0
    back_full = system.back(unit, back_kw, 25.0, rated_air)
    back_cold = system.back(unit, back_kw, cold, rated_air)
    ac = system.charge_ac(unit, 25.0, rated_air)
    dc = system.charge_dc(unit, 25.0)
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.ocv(packs.LOW)
    short = any(r.first and r.first.topic == "bus" for r in (usual, worst))
    tau = 60.0 * _n(air, "sink_minutes", "heatsinks' time constant", 0.1, 120, "air")
    share = _n(load, "unbalance", "heaviest phase above the average", 0, 200, "load") / 100.0
    spells = [] if short else _spells(unit, hot, held_hot, tau, judging)
    plug = None if short or judging else system.plugged(unit, kw, pf, 25.0, rated_air)
    found_in = {
        "back_full": back_full, "back_cold": back_cold, "ac": ac, "dc": dc, "kw": kw,
        "start": None if short else _start(unit, u, v_bus), "spells": spells, "plugged": plug,
        "unbalanced": None if short or share == 0 else system.unbalanced(unit, kw, pf, share, rated_air),
        "still": None if short else stability.bus_margin(unit, kw),
        "together": None if short else ran(),
    }  # fmt: skip
    interactions = _interactions(unit, u, cases, found_in)
    stages = _stages(unit, usual, ac) + _own(usual)
    sun = _with_the_sun(sunlit(unit, u, ws), stages, interactions)
    levels = [x["level"] for x in interactions] + [s["level"] for s in stages] + [cases["worst"]["level"]]
    level = max(levels, key=_rank)
    said = _said(unit, kw, cases["usual"]["hours"], ac, dc, usual.efficiency)
    return {
        "assumed": _assumed(data, unit, tau),
        "outcome": {
            "ok": "passes",
            "caution": "passes with a caution",
            "fail": "does not pass",
            "undecided": "undecided",
        }[level],
        "level": level,
        "said": said + ".",
        "first": _first(worst.first or usual.first, held_hot),
        "figures": _figures(unit, early, held_hot, found_in),
        "interactions": interactions,
        "stages": stages,
        "cases": [{k: v for k, v in c.items() if not k.startswith("_")} for c in cases.values()],
        "unit": u,
        "start": found_in["start"],
    } | sun
