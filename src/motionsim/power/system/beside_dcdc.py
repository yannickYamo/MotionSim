"""A unit's DC-DC stages beside other ways of making them, each on its own parts.

The stage that holds the bus is a boost; an isolated stage between the same two voltages is a
dual active bridge or a CLLC. Each is tried on every part it is offered, mounted as the boost's
is, with its own transformer, series inductors and resonant capacitors built for the unit's
rated power from a nearly empty pack, and the part that passes with the least loss is the one
shown. A stage too large for one transformer of the usual cores is made as several bridges
alike that share the load, as such stages are: the fewest whose parts can be built and pass,
or more where those lose less in under half the room.

The chargers' isolated stage is shown the same way: as it is built, at half and at twice its
switching frequency, and as a CLLC.

What is taken: both bridges of a stage are of the one part; its transformer is wound for the
middle of the pack's voltages; a position has as many chips in parallel as keep each under
SHARE of its nominal current at the rated power; a bridge switches at the frequency usual for
its part.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from motionsim import guard
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.pack import LOW
from motionsim.power import cllc, dcdc
from motionsim.power.magnetics import transformers
from motionsim.power.passives import Built
from motionsim.power.solved import fingerprint, remembered
from motionsim.power.system.capacitors import T_BUILT
from motionsim.power.system.model import Boost, Limit, Part, Running, Unit
from motionsim.power.system.steady import BESIDE_F, ROOM, _beside_point, _boosted, stage_checks, wound_checks

if TYPE_CHECKING:
    from motionsim.power.system.charging import Charging

# How many bridges alike a stage may be made of.
COUNTS = (1, 2, 3, 4, 6, 8)
# Of the numbers whose transformer can be built, the first MOST_SOLVED are worked out, until
# TRIED of them pass; the larger is taken only where it loses less and its passives take under
# 1/ROOMIER of the room.
TRIED = 2
MOST_SOLVED = 4
ROOMIER = 2.0
# A chip carries at most this share of its nominal current at the rated power, and a position
# has at most MOST_CHIPS in parallel.
SHARE = 0.5
MOST_CHIPS = 8
NAMES = {"dab": "dual active bridge", "cllc": "CLLC"}
# A bridge stage's parts: eight switch positions, a transformer and a series inductor; a CLLC
# has a second series inductor and a bank of resonant capacitors on each side.
PARTS = {"dab": 10, "cllc": 13}
# A part stands a bus of at most this share of its rating.
STANDS = 0.8


@dataclass(frozen=True)
class _Stage:
    """What the bus stage is asked now, and what it is built for."""

    v_pack: float
    v_bus: float
    power: float  # W onto the bus now
    rated: float  # W it holds for good
    v_low: float  # V, the nearly empty pack it holds that from
    v_mid: float  # V, the middle of the pack's voltages: what the transformer is wound for
    t_air: float

    def amps(self, count: int) -> float:
        """About what the pack's side of one of `count` bridges carries at the rated power, A rms."""
        return dcdc.BUILT_OVER * self.rated / count / self.v_low


def _asked(stage: _Stage, topology: str, part: Part, count: int, f_sw: float | None = None) -> dcdc.DcDcOp:
    """One of `count` bridges alike on a part, as the engine takes it, at f_sw (left out: the
    usual for the part and the way)."""
    turns = stage.v_mid / stage.v_bus
    f = f_sw or dcdc.default_frequency(part.device, topology)
    built = Built(stage.rated / count, stage.v_low, ROOM, True, t_now=stage.t_air)
    each = SHARE * float(part.device.ratings.i_nominal)
    low, high = math.ceil(stage.amps(count) / each), math.ceil(turns * stage.amps(count) / each)
    op = part.at_air(stage.t_air)
    sides = dcdc.Side(part.device, op, low), dcdc.Side(part.device, op, high)
    henry = dcdc.solve_leakage(stage.v_low, turns * stage.v_bus, built.power, f) if topology == "dab" else None
    return dcdc.DcDcOp(
        topology, stage.v_pack, stage.v_bus, stage.power / count, *sides, f_sw=f, turns=turns, inductance=henry,
        built=built, modulation="best" if topology == "dab" else "sps",
    )  # fmt: skip


def _counts(stage: _Stage, topology: str, part: Part, f_sw: float | None = None) -> Iterator[int]:
    """How many bridges alike the stage may be made of on this part, the fewest first and at
    most MOST_SOLVED of them: the numbers whose transformer can be built on the usual cores
    (from the current the rated power makes on the pack's side, as a sine) with no more chips
    at a position than MOST_CHIPS. Each is looked at only as it is asked for."""
    turns = stage.v_mid / stage.v_bus
    f = f_sw or dcdc.default_frequency(part.device, topology)
    found = 0
    for count in COUNTS:
        amps = stage.amps(count)
        air = Built(stage.rated / count, moving_air=True).air
        feed = transformers.Feed(stage.v_low, turns, f, amps, turns * amps, None, air)
        chips = math.ceil(amps / (SHARE * float(part.device.ratings.i_nominal)))
        if chips <= MOST_CHIPS and transformers.proposed(feed).level != guard.Level.fail:
            yield count
            found += 1
            if found == MOST_SOLVED:
                return


def _passes(found: dcdc.DcDc) -> bool:
    """Nothing in the stage fails: each bridge's voltage and junction, each wound part and capacitor."""
    limits: list[Limit] = []
    for bridge in found.bridges:
        stage_checks("stage", bridge.device, bridge.op, bridge.stage, limits)
    wound_checks("stage", found.wound, limits)
    return all(x.level is not guard.Level.fail for x in limits)


def _on(
    stage: _Stage, topology: str, part: Part, f_sw: float | None = None
) -> tuple[dcdc.DcDcOp, dcdc.DcDc, int] | None:
    """The stage on a part (at f_sw; left out, the usual for the part), as the fewest bridges
    alike that pass, or as more where those lose less in under half the room; None where none
    tried passes."""
    if float(part.device.ratings.v_max) * STANDS < stage.v_bus:
        return None
    made = []
    for count in _counts(stage, topology, part, f_sw):
        asked = _asked(stage, topology, part, count, f_sw)
        try:
            found = dcdc.solve(asked)
        except (Refusal, ThermalRunaway):
            continue
        if _passes(found):
            made.append((asked, found, count))
        if len(made) == TRIED:
            break
    if not made:
        return None
    best = made[0]
    for more in made[1:]:
        if _lost(more) < _lost(best) and _room(more) < _room(best) / ROOMIER:
            best = more
    return best


def _room(made: tuple[dcdc.DcDcOp, dcdc.DcDc, int]) -> float:
    return made[2] * sum(w.volume for w in made[1].wound)


def _lost(made: tuple[dcdc.DcDcOp, dcdc.DcDc, int]) -> float:
    return made[2] * (made[1].p_switches + made[1].p_wound)


def _point(name: str, found: dcdc.DcDc, count: int, more: dict) -> dict:
    """A stage of `count` bridges alike as the chart takes it: what it loses in its switches,
    wound parts and resonant capacitors, and the room those passives take."""
    return {
        "name": name, "f_sw": found.f_sw, "loss": count * (found.p_switches + found.p_wound),
        "volume": count * sum(w.volume for w in found.wound), "taken": False,
        "parts": count * PARTS.get(found.topology, 10), "kind": found.topology, "bridges": count,
    } | more  # fmt: skip


def _lower(sentence: str) -> str:
    return sentence[:1].lower() + sentence[1:]


def _resonant_said(asked: dcdc.DcDcOp, found: dcdc.DcDc, v_a: tuple[float, float]) -> str:
    """How the bus stage's CLLC runs here, and the frequencies it moves between over the pack's
    voltages (its side a)."""
    assert found.tank is not None
    f_res = found.tank.f_res
    said = f"switched at {found.f_sw / 1e3:.3g} kHz on a tank resonant at {f_res / 1e3:.3g} kHz"
    try:
        low, high = dcdc.frequency_span(asked, v_a)
        said += f", and between {low / 1e3:.3g} and {high / 1e3:.3g} kHz over the pack's voltages"
    except Refusal:
        said += ", which does not hold this power over all of the pack's voltages"
    hard = "" if all(b.soft for b in found.bridges) else ", not every commutation soft"
    return f"{said}{hard}."


def _bus_said(made: tuple[dcdc.DcDcOp, dcdc.DcDc, int], ends: tuple[float, float]) -> str:
    asked, found, count = made
    words = {1: "One bridge", 2: "Two bridges alike", 3: "Three bridges alike", 4: "Four bridges alike"}
    lead = f"{words.get(count, f'{count} bridges alike')} on the {asked.a.device.part_number}"
    low, high = asked.a.parallel or 1, asked.side_b.parallel or 1
    if low > 1 or high > 1:
        lead += f", {low} in parallel on the pack's side and {high} on the bus's"
    if found.topology == "cllc":
        return f"{lead}, {_resonant_said(asked, found, ends)}"
    return f"{lead}, {_lower(found.taken)}"


def _usual_stage(unit: Unit, r: Running) -> _Stage:
    """The bus stage as a run asks it: the pack's voltage, the bus and the power onto it now."""
    assert unit.boost is not None and r.boost is not None and r.v_pack is not None
    low, full = unit.pack.ocv(LOW), unit.pack.v_full
    return _Stage(r.v_pack, r.boost.v_b, r.boost.power, unit.rated_va, low, math.sqrt(low * full), r.t_air)


def _best(
    stage: _Stage, topology: str, candidates: Sequence[Part], f_sw: float | None = None
) -> tuple[dcdc.DcDcOp, dcdc.DcDc, int] | None:
    made = [m for m in (_on(stage, topology, part, f_sw) for part in candidates) if m is not None]
    return min(made, key=_lost) if made else None


def bus_stages(
    unit: Unit,
    r: Running,
    candidates: Sequence[Part],
    topologies: Sequence[str] = tuple(NAMES),
    f_sw: float | None = None,
) -> list[dict]:
    """The unit's bus stage at the load it runs, made as a dual active bridge (run with the
    best of its modulations) and as a CLLC (or as those of `topologies`): each on the candidate
    part that passes with the least loss, with its own wound parts and capacitors built. Each a
    chart point: its name, its switching frequency, its loss, W, the room its passives take, m³,
    how many parts it has, the part it is on and one sentence on how it runs. A way no
    candidate passes on is left out."""
    if unit.boost is None or r.boost is None or r.v_pack is None:
        return []
    stage = _usual_stage(unit, r)
    ends = (unit.pack.ocv(LOW), unit.pack.v_full)
    points = []
    for topology in topologies:
        best = _best(stage, topology, candidates, f_sw)
        if best is None:
            continue
        more = {"part": best[0].a.device.part_number, "said": _bus_said(best, ends)}
        points.append(_point(NAMES[topology], best[1], best[2], more))
    return points


def taken(unit: Unit, r: Running, kind: str, candidates: Sequence[Part], f_sw: float | None = None) -> Boost | None:
    """The unit's bus stage made as `kind` ("dab" or "cllc") the way the beside search finds it
    (bus_stages): on the candidate part that passes with the least loss at the load `r` runs,
    as that many bridges alike, switching at f_sw (left out: the frequency usual for each part,
    as the search has it). None where no candidate passes."""
    if unit.boost is None or r.boost is None or r.v_pack is None:
        return None
    stage = _usual_stage(unit, r)
    made = [(m, part) for part in candidates if (m := _on(stage, kind, part, f_sw)) is not None]
    if not made:
        return None
    (asked, _, count), part = min(made, key=lambda m: _lost(m[0]))
    return replace(unit.boost, kind=kind, part=replace(part, f_sw=asked.f_sw), bridges=count)


def _unit_stage(unit: Unit, v_pack: float, power: float, t_air: float) -> _Stage:
    assert unit.boost is not None
    low, full = unit.pack.ocv(LOW), unit.pack.v_full
    return _Stage(v_pack, unit.boost.v_bus, power, unit.rated_va, low, math.sqrt(low * full), t_air)


def bridges_of(unit: Unit) -> int:
    """How many bridges alike the unit's bus stage is made of: as given, else as the beside
    search finds them on its part (bus_stages) at the rated power from the pack's middle
    voltage in the air a bank is built for; where none passes there, the fewest whose
    transformer can be built (refused where none can)."""
    b = unit.boost
    assert b is not None and b.bridged
    return b.bridges if b.bridges is not None else _searched(_Counted(unit))


@dataclass(frozen=True)
class _Counted:
    """A unit whose bus stage's number of bridges is looked for, as the store of solved stages
    knows it (power.solved): its part by its content."""

    unit: Unit

    def key(self) -> tuple:
        u, b = self.unit, self.unit.boost
        assert b is not None
        part = (fingerprint(b.part.device), b.part.op, b.part.f_sw, b.part.parallel)
        return (u.pack, u.rated_va, part, b.v_bus, b.kind)


@remembered
def _searched(asked: _Counted) -> int:
    unit = asked.unit
    b = unit.boost
    assert b is not None
    low, full = unit.pack.ocv(LOW), unit.pack.v_full
    stage = _unit_stage(unit, math.sqrt(low * full), unit.rated_va, T_BUILT)
    found = _on(stage, b.kind, b.part, b.part.f_sw)
    if found is not None:
        return found[2]
    first = next(_counts(stage, b.kind, b.part, b.part.f_sw), None)
    if first is None:
        raise Refusal(
            f"the bus stage cannot be made as {NAMES[b.kind]}s on the {b.part.device.part_number}: no number of them "
            "has a transformer the usual cores make, with few enough chips at a position",
            "another part, or the stage made as a boost",
        )
    return first


def bus_bridge(unit: Unit, v_pack: float, power: float, t_air: float) -> dcdc.DcDc:
    """The unit's bus stage made of bridges alike, passing `power` W onto the bus (negative:
    from it) with the pack at v_pack. Each bridge is solved as the beside search solves it:
    wound for the middle of the pack's voltages, its parts built for its share of the rated
    power from a nearly empty pack. The stage as a whole: its powers and capacitor currents
    are all the bridges'; its bridges and wound parts are one's (each alike), and its phases
    the number of bridges."""
    b = unit.boost
    assert b is not None
    count = bridges_of(unit)
    found = dcdc.solve(_asked(_unit_stage(unit, v_pack, power, t_air), b.kind, b.part, count, b.part.f_sw))
    return replace(
        found, power=count * found.power, p_in=count * found.p_in, cap_a=count * found.cap_a,
        cap_b=count * found.cap_b, phases=count,
    )  # fmt: skip


def bus_bridge_built(unit: Unit, t_air: float) -> tuple[float, float] | None:
    """A rms the bus stage made of bridges leaves on the battery side's capacitors and on the
    bus's at the rated power from a nearly empty pack: what those banks are built for. None
    where the stage cannot pass that there."""
    try:
        found = bus_bridge(unit, unit.pack.ocv(LOW), unit.rated_va, t_air)
    except (Refusal, ThermalRunaway):
        return None
    return found.cap_a, found.cap_b


def bridged_beside(unit: Unit, r: Running, candidates: Sequence[Part]) -> list[dict]:
    """The unit's bus stage made of bridges, as built, beside a boost (two phases at its usual
    frequency, on the candidate that passes with the least loss) and the other way of bridges
    (bus_stages). Each a chart point as bus_stages gives."""
    b = unit.boost
    if b is None or r.boost is None or r.v_pack is None or not b.bridged:
        return []
    stage, count = _usual_stage(unit, r), r.boost.phases
    # The stage as the run solved it: its bridges and wound parts are one's, its powers all of them's.
    made = (_asked(stage, b.kind, b.part, count, b.part.f_sw), r.boost, count)
    name = b.part.device.part_number
    said = f"As built: {_lower(_bus_said(made, (unit.pack.ocv(LOW), unit.pack.v_full)))}"
    points = [_point(NAMES[b.kind], made[1], count, {"part": name, "said": said}) | {"taken": True}]
    points += _boosts(unit, r, candidates)
    return points + bus_stages(unit, r, candidates, [k for k in NAMES if k != b.kind], b.part.f_sw)


def _boosts(unit: Unit, r: Running, candidates: Sequence[Part]) -> list[dict]:
    """The bus stage as a boost of two phases on the candidate that passes with the least loss."""
    assert unit.boost is not None and r.boost is not None and r.v_pack is not None
    made = []
    for part in candidates:
        f = dcdc.default_frequency(part.device, "buck_boost")
        other = replace(unit, boost=Boost(replace(part, f_sw=f), unit.boost.v_bus))
        try:
            found, _ = _boosted(other, r.v_pack, r.boost.v_b, r.boost.power, r.t_air)
        except (Refusal, ThermalRunaway):
            continue
        limits: list[Limit] = []
        stage_checks("stage", part.device, found.bridges[0].op, found.bridges[0].stage, limits)
        wound_checks("stage", found.wound, limits)
        if all(x.level is not guard.Level.fail for x in limits):
            made.append((found, part))
    if not made:
        return []
    found, part = min(made, key=lambda m: m[0].p_switches + m[0].p_wound)
    return [_beside_point(found, False, part.device.part_number) | {"said": f"A boost on the {part.device.part_number}, "
            f"{found.phases} phases at {found.f_sw / 1e3:.3g} kHz."}]  # fmt: skip


def chargers_beside(unit: Unit, charging: Charging | None, t_air: float) -> list[dict]:
    """One charger's isolated stage at the point it charges at, beside other ways of making it:
    a dual active bridge as built, the same at half and at twice its switching frequency (its
    leakage and its wound parts proposed again for each), and a CLLC resonant at the frequency
    it switches at; or, a charger made with a CLLC, that as built and a dual active bridge at
    its resonance, at half and at twice it. Each a chart point as the bus stage's. A way that
    cannot be made here is left out."""
    c = unit.chargers
    if c is None or charging is None or charging.bridge is None:
        return []
    b, name = charging.bridge, c.bridge.device.part_number
    side = dcdc.Side(c.bridge.device, c.bridge.at_air(t_air), c.bridge.parallel)
    built = Built(dcdc.BUILT_OVER * c.each, moving_air=True, t_now=t_air)
    pack = (unit.pack.ocv(LOW), unit.pack.v_full)
    turns = b.v_a / b.v_b
    if b.tank is not None:
        f = b.tank.f_res
        said = f"As built on the {name}: {_charger_span(_charger_asked(b, side, built), b, pack)}"
        points = [_point(NAMES["cllc"], b, 1, {"part": name, "said": said}) | {"taken": True}]
        times: tuple[float, ...] = (1.0, *BESIDE_F)
    else:
        f, times = b.f_sw, BESIDE_F
        as_built = f"As built on the {name}: one phase shift at {b.f_sw / 1e3:.3g} kHz."
        points = [_point(NAMES["dab"], b, 1, {"part": name, "said": as_built}) | {"taken": True}]
    for k in times:
        henry = dcdc.solve_leakage(b.v_a, b.v_a, c.each, k * f)
        asked = dcdc.DcDcOp("dab", b.v_a, b.v_b, b.power, side, side, k * f, turns=turns, inductance=henry, built=built)
        said = f"The same bridge on the {name} at {k * f / 1e3:.3g} kHz, its leakage and wound parts proposed again."
        if b.tank is not None:
            said = f"A dual active bridge on the {name} at {k * f / 1e3:.3g} kHz, its leakage and wound parts proposed."
        points += _tried(asked, NAMES["dab"], {"part": name, "said": said, "at": k * f})
    if b.tank is None:
        asked = dcdc.DcDcOp("cllc", b.v_a, b.v_b, b.power, side, side, b.f_sw, turns=turns, built=built)
        points += _tried(asked, NAMES["cllc"], {"part": name, "at": b.f_sw}, pack)
    return points


def _charger_asked(b: dcdc.DcDc, side: dcdc.Side, built: Built) -> dcdc.DcDcOp:
    """A charger's CLLC as it was asked, for its sentence."""
    assert b.tank is not None
    return dcdc.DcDcOp("cllc", b.v_a, b.v_b, b.power, side, side, b.tank.f_res, turns=b.magnetic.turns, built=built)


def _tried(asked: dcdc.DcDcOp, name: str, more: dict, pack: tuple[float, float] | None = None) -> list[dict]:
    """A charger's stage another way, as a point; none where it cannot be made. A CLLC's
    sentence gives the frequencies it moves between as the pack fills (`pack`: its voltages)."""
    try:
        found = dcdc.solve(asked)
    except (Refusal, ThermalRunaway):
        return []
    if pack is not None:
        # The charger's side a is its link: the pack is on side b, so the span is read the other way round.
        said = f"On the {more['part']}, {_charger_span(asked, found, pack)}"
        more = more | {"said": said}
    return [_point(name, found, 1, more)]


def _charger_span(asked: dcdc.DcDcOp, found: dcdc.DcDc, pack: tuple[float, float]) -> str:
    """How a charger's CLLC runs, and the frequencies it moves between over the pack's voltages
    (its side b), each end asked as its own point with the same tank."""
    assert found.tank is not None
    said = f"switched at {found.f_sw / 1e3:.3g} kHz on a tank resonant at {found.tank.f_res / 1e3:.3g} kHz"
    tank, turns = found.tank, found.magnetic.turns or 1.0
    try:
        at = [cllc.frequency(tank, (asked.v_a, turns * v), abs(asked.power)).f for v in pack]
        said += f", and between {min(at) / 1e3:.3g} and {max(at) / 1e3:.3g} kHz as the pack fills"
    except Refusal:
        said += ", which does not hold this power over all of the pack's voltages"
    hard = "" if all(b.soft for b in found.bridges) else ", not every commutation soft"
    return f"{said}{hard}."
