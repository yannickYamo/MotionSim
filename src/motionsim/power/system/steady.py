"""One load worked through every stage at once, from the outlets back to the cells."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from types import ModuleType

from motionsim import guard
from motionsim.device.schema import Device
from motionsim.engine.point import OperatingPoint, Result, ThermalRunaway
from motionsim.errors import Refusal
from motionsim.pack import LOW, Pack
from motionsim.power import ac_out, dcdc, three_level
from motionsim.power.passives import Built, Wound
from motionsim.power.system import capacitors, supplies
from motionsim.power.system.model import (
    AUX,
    MARGIN,
    TWELVE,
    Aux,
    Case,
    Limit,
    Part,
    Running,
    Unit,
)


def stage_checks(name: str, device: Device, op: OperatingPoint, result: Result, out: list[Limit]) -> None:
    for check in guard.voltage_checks(device, op, result, 0.8):
        out.append(Limit(name, "voltage", str(check.message).replace("supply", "the bus", 1), check.level))
    t = guard.temperature_check(device, op, result, MARGIN)
    out.append(Limit(name, "temperature", str(t.message), t.level))


def _bus_short(name: str, exc: Refusal, out: list[Limit]) -> None:
    out.append(Limit(name, "bus", str(exc), guard.Level.fail))


def _boosted(unit: Unit, v_pack: float, v_bus: float, p_bus: float, t_air: float) -> tuple:
    """The boost between the pack and the bus, and what the pack gives (or takes). Power coming
    back enters on the bus side: what reaches the cells is that less the boost's loss, so it is
    solved for the battery side's power that the bus's power makes."""
    assert unit.boost is not None
    part, phases = unit.boost.part, unit.boost.phases

    def solved(power: float) -> dcdc.DcDc:
        if unit.boost is not None and unit.boost.bridged:
            from motionsim.power.system import beside_dcdc  # it is built on this module's own checks

            return beside_dcdc.bus_bridge(unit, v_pack, power, t_air)
        side = dcdc.Side(part.device, part.at_air(t_air))
        return dcdc.solve(
            dcdc.DcDcOp(
                "buck_boost", v_pack, v_bus, power, side, f_sw=part.f_sw, phases=phases,
                inductance=_boost_henry(unit), built=boost_built(unit, t_air),
            )
        )  # fmt: skip

    if p_bus >= 0:
        res = solved(p_bus)
        return res, res.p_in
    p_bat = -p_bus
    for _ in range(6):
        res = solved(-p_bat)
        p_bat = max(-p_bus - (res.p_in - abs(res.power)), 0.0)
    return res, -p_bat


# Beside the frequency the bus stage switches at, these multiples of it are worked out too.
BESIDE_F = (0.5, 2.0)


def _beside_point(found: dcdc.DcDc, taken: bool, part: str) -> dict:
    """The boost as a point beside the other ways of making the bus stage."""
    kilo = f"{found.phases} phases at {found.f_sw / 1e3:.3g} kHz"
    said = f"As built on the {part}: {kilo}." if taken else f"The same boost, {kilo}, its inductors proposed again."
    return {"name": "boost", "f_sw": found.f_sw, "loss": found.p_switches + found.p_wound,
            "volume": sum(w.volume for w in found.wound), "taken": taken, "parts": 3 * found.phases, "part": part,
            "said": said, "kind": "boost", "phases": found.phases}  # fmt: skip


def bus_stage_beside(unit: Unit, r: Running, candidates: Sequence[Part] | None = None) -> list[dict]:
    """The stage that holds the bus, at the load it runs, beside other ways of making it: the
    same boost at half and at twice its switching frequency (its inductors proposed again for
    each), and a dual active bridge and a CLLC between the same two voltages, each on the part
    of `candidates` that passes with the least loss (left out: the boost's own part) and with
    its own wound parts built (beside_dcdc). Each with what it loses in its switches and wound
    parts, the room those wound parts take, how many parts it has (a boost's two switch
    positions and inductor a phase; a bridge's eight positions, transformer and series parts),
    the part it is on and a sentence on how it runs. A way that cannot be made here is left out."""
    from motionsim.power.system import beside_dcdc  # it is built on this module's own checks

    if unit.boost is None or r.boost is None or r.v_pack is None:
        return []
    b, part = r.boost, unit.boost.part
    if unit.boost.bridged:
        return beside_dcdc.bridged_beside(unit, r, candidates or (part,))
    found = [_beside_point(b, True, part.device.part_number)]
    for times in BESIDE_F:
        other = replace(unit, boost=replace(unit.boost, part=replace(part, f_sw=times * b.f_sw), inductance=None))
        try:
            res, _ = _boosted(other, r.v_pack, b.v_b, b.power, r.t_air)
        except (Refusal, ThermalRunaway):
            continue
        found.append(_beside_point(res, False, part.device.part_number))
    # The bridges at the stage's own frequency: the way it is taken, as the chart shows it.
    return found + beside_dcdc.bus_stages(unit, r, candidates or (part,), f_sw=part.f_sw)


def run(unit: Unit, p_load: float, case: Case) -> Running:
    """Every stage at one load, in a case, from the outlets back to the cells. A stage that
    cannot make its part is said as the first limit, and the stages behind it are not worked out."""
    power_factor, soc, t_cells, t_air = case.power_factor, case.soc, case.t_cells, case.t_air
    pack = replace(unit.pack, temperature=t_cells)
    r = Running(p_load, power_factor, soc, t_cells, t_air)
    v_pack = pack.ocv(soc)
    for _ in range(4):  # the bus of a unit with no boost is the pack's, which sags with what it gives
        v_bus = unit.boost.v_bus if unit.boost else v_pack
        try:
            r.inverter = _invert(unit, unit.inverter.at_air(t_air), p_load, power_factor, v_bus)
        except Refusal as exc:
            _bus_short("battery" if unit.boost is None else "inverter", exc, r.limits)
            return r
        except ThermalRunaway:
            r.limits = [
                Limit("inverter", "temperature", "the inverter's switches run away thermally", guard.Level.fail)
            ]
            return r
        p_bus = r.inverter.p_in
        try:
            if unit.aux is not None:
                r.aux = _aux(unit.aux, v_bus, t_air, _aux_sized(unit), _bus_most(unit))
                p_bus += r.aux.p_in
            if unit.boost is not None:
                r.boost, r.p_pack = _boosted(unit, v_pack, v_bus, p_bus, t_air)
        except Refusal as exc:
            _bus_short("boost" if r.aux is not None or unit.aux is None else AUX, exc, r.limits)
            return r
        except ThermalRunaway:
            where = "boost" if r.aux is not None or unit.aux is None else AUX
            r.boost = None  # what an earlier pass found is not this run's: nothing behind it is worked out
            r.limits = [Limit(where, "temperature", f"the {where}'s switches run away thermally", guard.Level.fail)]
            return r
        if unit.boost is None:
            r.p_pack = p_bus
        r.capacitors = capacitors.of(unit, r, _twelve_built(unit), _bridge_built(unit, t_air))
        r.p_pack += capacitors.drawn(r, r.capacitors)
        r.supplies = supplies.tree(unit, t_air)
        r.p_pack += r.supplies.drawn
        sagged = pack.terminal(r.p_pack, soc)
        if sagged is None or abs(sagged - v_pack) < 0.05:
            break
        v_pack = sagged
    r.v_pack = pack.terminal(r.p_pack, soc)
    r.limits = _limits(unit, pack, r)
    return r


def _invert(unit: Unit, op: OperatingPoint, p_load: float, power_factor: float, v_bus: float) -> ac_out.AcOut:
    """The inverter alone, at a load, in given conditions: on its two-level legs, or on its
    three-level ones (`_invert_levels`)."""
    if unit.legs != "two":
        return _invert_levels(unit, op, p_load, power_factor, v_bus)
    return ac_out.solve(ac_out.AcOutOp(
        unit.inverter.device, unit.output, p_load, op, power_factor=power_factor, v_bus=v_bus,
        rated_va=unit.rated_va, f_sw=unit.inverter.f_sw,
        filt=ac_out.sized_filter(unit.output, unit.rated_va, _bus_sized(unit), _f(unit.inverter, ac_out)),
        built=Built(unit.rated_va, _bus_sized(unit), ROOM, True, t_now=op.t_sink if op.rth_sink is not None else None),
    ))  # fmt: skip


def _bridge_built(unit: Unit, t_air: float) -> tuple[float, float] | None:
    """What a bus stage made of bridges leaves on its capacitors at the rated power (None: a boost's)."""
    if unit.boost is None or not unit.boost.bridged:
        return None
    from motionsim.power.system import beside_dcdc  # it is built on this module's own checks

    return beside_dcdc.bus_bridge_built(unit, t_air)


def _invert_levels(unit: Unit, op: OperatingPoint, p_load: float, power_factor: float, v_bus: float) -> ac_out.AcOut:
    """The inverter on three-level legs (three_level.solve_out), as the two-level output is
    said: behind the filter sized for three levels on the same bus, its inductors built as the
    two-level ones are, the neutral current's ripple worked on the bus's capacitance. The stage
    in `levels`; `stage` all of it in one (`_joined`)."""
    inner = None if unit.inner == unit.inverter else unit.inner
    leg = three_level.Leg(
        unit.legs, unit.inverter.device, None if inner is None else inner.device,
        None if inner is None else inner.at_air(op.t_sink),
    )  # fmt: skip
    f, sized = _f(unit.inverter, ac_out), _bus_sized(unit)
    out = three_level.solve_out(
        three_level.OutOp(
            leg, unit.output, p_load, op, v_bus, power_factor, unit.rated_va, f,
            three_level.sized_filter(unit.output, unit.rated_va, sized, f),
            Built(unit.rated_va, sized, ROOM, True, t_now=op.t_sink if op.rth_sink is not None else None),
            capacitors.bus_capacitance(unit),
        )
    )  # fmt: skip
    q_load = abs(p_load) * math.tan(math.acos(power_factor))
    least = ac_out.least_bus(unit.output, p_load, q_load, out.filter)
    return ac_out.AcOut(
        unit.output, p_load, q_load, v_bus, least, out.filter, out.i_rms, out.power_factor, out.modulation_index,
        _joined(out.stage), out.stage.op, list(out.stage.notes), out.wound, out.stage,
    )  # fmt: skip


def _joined(stage: three_level.ThreeLevel) -> Result:
    """A three-level stage as one result: its loss every part's, its temperatures and the rest
    the hottest part's, its roles every part's."""
    results = [result for _, _, result in stage.stages]
    hottest = max(results, key=lambda x: max(x.tj_switch_peak, x.tj_diode_peak))
    return replace(hottest, p_inverter=stage.p_switches, roles=[role for x in results for role in x.roles])


def level_checks(stage: three_level.ThreeLevel, out: list[Limit]) -> None:
    """The checks of an inverter on three-level legs, as the unit's: each part's voltage and
    temperature where it stands, and what the neutral current swings each half of the bus by."""
    for device, at, result in stage.stages:
        for check in guard.voltage_checks(device, at, result, 0.8):
            words = str(check.message)
            words = words.replace("supply", "half the bus" if at.v_top < stage.op.v_top - 1e-6 else "the bus", 1)
            out.append(Limit("inverter", "voltage", f"{device.part_number}: {words}", check.level))
        t = guard.temperature_check(device, at, result, MARGIN)
        out.append(Limit("inverter", "temperature", f"{device.part_number}: {t.message}", t.level))
    swing, half = stage.neutral.v_ripple, stage.op.v_dc / 2
    if swing is None:
        return
    share = swing / half
    # The bus is built to hold it within NEUTRAL_SWING at the rated power (capacitors.bus_capacitance).
    level = guard.Level.caution if share > capacitors.NEUTRAL_SWING * (1 + 1e-9) else guard.Level.ok
    more = " a larger bus capacitance holds it closer" if level is guard.Level.caution else ""
    out.append(
        Limit(
            "inverter", "neutral point",
            f"the neutral current swings each half of the bus by {swing:.3g} V peak to peak, {share:.0%} of the "
            f"{half:.0f} V it stands; the control holds its mean{';' + more if more else ''}", level,
        )
    )  # fmt: skip


def _f(part: Part, module: ModuleType) -> float:
    return part.f_sw or module.default_frequency(part.device)


def _bus_sized(unit: Unit) -> float:
    """The bus the inverter's filter is sized on: the held one, else the pack's full charge."""
    return unit.boost.v_bus if unit.boost else unit.pack.v_full


# A unit's wound parts keep this many times the rated power's peak current free: an overload
# of seconds does not saturate them. They sit in the cabinet's air stream.
ROOM = 2.0


def boost_built(unit: Unit, t_air: float) -> Built:
    """What the boost's inductors are built for: the unit's rated power from a nearly empty pack."""
    return Built(unit.rated_va, unit.pack.ocv(LOW), ROOM, True, t_now=t_air)


def wound_checks(name: str, wound: list[Wound], out: list[Limit]) -> None:
    """A stage's wound parts' checks as the unit's: a rise is a temperature, met over minutes."""
    for w in wound:
        for c in w.checks:
            topic = "temperature" if c.topic == "rise" else c.topic
            out.append(Limit(name, topic, f"the {w.name}: {c.message}", c.level))


def _boost_henry(unit: Unit) -> float | None:
    """The boost's inductors, sized once for the unit's rated power from a nearly empty pack."""
    assert unit.boost is not None
    if unit.boost.inductance is not None:
        return unit.boost.inductance
    v = unit.pack.ocv(LOW)
    i = unit.rated_va / (unit.boost.phases * v)
    f = unit.boost.part.f_sw or dcdc.default_frequency(unit.boost.part.device, "buck_boost")
    return v * (1 - v / unit.boost.v_bus) / (f * dcdc.RIPPLE * i)


def _aux(aux: Aux, v_bus: float, t_air: float, v_sized: float, v_most: float | None = None) -> dcdc.DcDc:
    """The 12 V supply on the bus as it is now. Its transformer's turns and its leakage are the
    sized bus's, and its wound parts are built for the highest the bus stands (left out: the
    sized one): one part, whatever the bus does."""
    f = aux.part.f_sw or dcdc.default_frequency(aux.part.device, "dab")
    henry = aux.inductance or dcdc.solve_leakage(v_sized, v_sized, aux.watts, f)
    high = dcdc.Side(aux.part.device, aux.part.at_air(t_air))
    low = dcdc.Side(aux.part_low.device, aux.part_low.at_air(t_air), aux.part_low.parallel)
    return dcdc.solve(
        dcdc.DcDcOp(
            "dab",
            v_bus,
            TWELVE,
            aux.watts,
            high,
            low,
            f_sw=f,
            inductance=henry,
            turns=v_sized / TWELVE,
            built=Built(dcdc.BUILT_OVER * aux.watts, v_most or v_sized, moving_air=True, t_now=t_air),
        )
    )


def _twelve_built(unit: Unit) -> float | None:
    """A rms the 12 V side's capacitors are built to carry: what the supply leaves on them giving
    a tenth over its power, at the worse of the bus's two ends (a pack's own bus, full and
    nearly empty, is off the turns it was wound for). From the bridge's current alone."""
    if unit.aux is None:
        return None
    aux, sized = unit.aux, _aux_sized(unit)
    f = aux.part.f_sw or dcdc.default_frequency(aux.part.device, "dab")
    henry = aux.inductance or dcdc.solve_leakage(sized, sized, aux.watts, f)
    ends = (unit.boost.v_bus,) if unit.boost else (_bus_most(unit), unit.pack.v_cut)
    turns = sized / TWELVE
    return max(turns * dcdc.bridge_capacitors(v, sized, dcdc.BUILT_OVER * aux.watts, (f, henry))[1] for v in ends)


# A bus that is the pack's own rises this far over the full pack's while power comes back.
OVER_FULL = 1.05


def _bus_most(unit: Unit) -> float:
    """The highest the bus stands: the held one, else the pack's while it is charged full."""
    return unit.boost.v_bus if unit.boost else OVER_FULL * unit.pack.v_full


def _aux_sized(unit: Unit) -> float:
    """The bus the 12 V supply's transformer is wound for: the held one, else the pack's nominal."""
    return unit.boost.v_bus if unit.boost else unit.pack.v_nominal


def _limits(unit: Unit, pack: Pack, r: Running) -> list[Limit]:
    out: list[Limit] = []
    capacitors.checks(r.capacitors, out)
    if r.inverter is not None and r.inverter.levels is not None:
        level_checks(r.inverter.levels, out)
        wound_checks("inverter", r.inverter.wound, out)
    elif r.inverter is not None:
        stage_checks("inverter", unit.inverter.device, r.inverter.op, r.inverter.stage, out)
        wound_checks("inverter", r.inverter.wound, out)
    if r.boost is not None and unit.boost is not None:
        for b in r.boost.bridges if unit.boost.bridged else r.boost.bridges[:1]:
            stage_checks("boost", unit.boost.part.device, b.op, b.stage, out)
        wound_checks("boost", r.boost.wound, out)
    if r.aux is not None and unit.aux is not None:
        for b, part in zip(r.aux.bridges, (unit.aux.part, unit.aux.part_low), strict=True):
            stage_checks(AUX, part.device, b.op, b.stage, out)
        wound_checks(AUX, r.aux.wound, out)
    if r.supplies is not None:
        out += [
            Limit("control supplies", c.topic, f"{rail.name}: {c.message}", c.level)
            for rail in r.supplies.rails
            for c in rail.checks
            if c.level != guard.Level.ok
        ]
    if r.v_pack is None or r.v_pack < pack.v_cut:
        held = "cannot give it at all" if r.v_pack is None else f"sags to {r.v_pack:.0f} V"
        out.append(
            Limit(
                "battery", "voltage",
                f"at {r.soc:.0%} charge and {r.t_cells:g} °C the pack {held} giving {r.p_pack / 1e3:.3g} kW, under the "
                f"{pack.v_cut:.0f} V its BMS cuts off at", guard.Level.fail,
            )
        )  # fmt: skip
    elif pack.i_discharge is not None and r.i_pack is not None and r.i_pack > pack.i_discharge:
        out.append(
            Limit(
                "battery", "current",
                f"the pack gives {r.i_pack:.0f} A, over the {pack.i_discharge:g} A its BMS allows", guard.Level.fail,
            )
        )  # fmt: skip
    if unit.boost is None and r.inverter is not None and r.v_pack is not None and r.v_pack < r.inverter.v_bus_least:
        out.append(
            Limit(
                "battery", "bus",
                f"the pack sags to {r.v_pack:.0f} V, under the {r.inverter.v_bus_least:.0f} V the output needs",
                guard.Level.fail,
            )
        )  # fmt: skip
    # The worst first: a fail before a caution, the battery before the stages it feeds.
    order = {guard.Level.fail: 0, guard.Level.caution: 1, guard.Level.ok: 2}
    return sorted(out, key=lambda x: order.get(x.level, 3))


def hours(unit: Unit, r: Running, charging: float = 0.0) -> float | None:
    """How long one charge runs the load, h, from full to the last tenth: None where the pack
    is filled faster than the load empties it."""
    net = r.p_pack - charging
    if net <= 0:
        return None
    return unit.pack.energy / net / 3600.0
