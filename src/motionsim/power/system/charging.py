"""Charging: from an AC point through the chargers, or straight from a DC fast charger."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from motionsim import front_end as fe
from motionsim.power import dcdc
from motionsim.power.passives import Built, Wound
from motionsim.power.system import capacitors
from motionsim.power.system.model import (
    Chargers,
    Limit,
    Unit,
)
from motionsim.power.system.steady import stage_checks, wound_checks


@dataclass
class Charging:
    source: str  # "ac" or "dc"
    p_drawn: float  # W from the point
    p_pack: float  # W into the pack
    hours: float | None
    held_by: str  # what sets the power
    pfc: fe.FrontEnd | None = None
    bridge: dcdc.DcDc | None = None
    limits: list[Limit] = field(default_factory=list)
    capacitors: list[Wound] = field(default_factory=list)  # one charger's link bank


def charge_ac(unit: Unit, t_cells: float, t_air: float) -> Charging | None:
    """Filling the pack from an AC point through the chargers, which share what it gives: each
    gives the pack its most, unless the point's share or what the pack takes is less."""
    c = unit.chargers
    if c is None:
        return None
    pack = replace(unit.pack, temperature=t_cells)
    v = pack.ocv(0.5)
    taken = pack.accepts(0.5) * v
    share = c.inlet / c.count  # what each may draw from the point
    each, held_by = c.each, "the chargers"
    if taken < each * c.count:
        each, held_by = taken / c.count, "the pack" if taken > 0 else "the pack's temperature"
    if each <= 0:
        return Charging("ac", 0.0, 0.0, None, held_by)
    link = fe.link_voltage(c.mains, "totem_pole")
    # Each charger is one build: its bridge's leakage and its front end's inductor sized for, and
    # its wound parts built for, the most it gives, whatever it gives now.
    built = Built(dcdc.BUILT_OVER * c.each, moving_air=True, t_now=t_air)
    chosen = fe.Chosen(v_dc=link, f_sw=c.pfc.f_sw)
    full = fe.sized(c.pfc.device, c.mains, "totem_pole", built.power, chosen)
    chosen = replace(chosen, inductance=full.henry, built=built)
    pfc = bridge = None
    for _ in range(3):
        side = dcdc.Side(c.bridge.device, c.bridge.at_air(t_air), c.bridge.parallel)
        bridge = dcdc.solve(
            dcdc.DcDcOp(
                c.kind, link, v, each, side, side, f_sw=c.f_bridge, turns=link / v,
                inductance=_bridge_henry(c, link, v) if c.kind == "dab" else None, built=built,
            )
        )  # fmt: skip
        pfc = fe.solve(c.pfc.device, c.mains, "totem_pole", bridge.p_in, c.pfc.at_air(t_air), chosen)
        if pfc.p_in <= share * (1 + 1e-6):
            break
        each, held_by = each * share / pfc.p_in, "the AC point"
    assert pfc is not None and bridge is not None
    limits: list[Limit] = []
    if pfc.stage is not None and pfc.op is not None:
        stage_checks("charger", c.pfc.device, pfc.op, pfc.stage, limits)
    for b in bridge.bridges:
        stage_checks("charger", c.bridge.device, b.op, b.stage, limits)
    wound_checks("charger", pfc.wound + bridge.wound, limits)
    banks = _link_bank(c, (pfc, bridge), full, t_air)
    capacitors.checks({"charger": banks}, limits)
    into = each * c.count
    drawn = (pfc.p_in + sum(b.loss for b in banks)) * c.count
    return Charging("ac", drawn, into, pack.energy / into / 3600.0, held_by, pfc, bridge, limits, banks)


def _link_bank(c: Chargers, now: tuple[fe.FrontEnd, dcdc.DcDc], full: fe.Sized, t_air: float) -> list[Wound]:
    """A charger's link bank, built for the most the charger gives: what the front end and the
    bridge leave on it at the switching frequency, and the mains' rhythm at twice its frequency."""
    pfc, bridge = now
    if pfc.cap_rms is None:
        return []

    def fast(total: float, slow: float, from_bridge: float) -> float:
        return math.hypot(math.sqrt(max(total**2 - slow**2, 0.0)), from_bridge)

    f_bridge = bridge.f_sw
    if bridge.topology == "cllc":
        # A tank's currents are sines whose size follows the power: what it leaves at the most it gives.
        at_full = bridge.cap_a * dcdc.BUILT_OVER * c.each / max(abs(bridge.power), 1e-9)
    else:
        at_full, _ = dcdc.bridge_capacitors(
            bridge.v_a, bridge.v_a, dcdc.BUILT_OVER * c.each, (f_bridge, bridge.magnetic.henry)
        )
    built = (fast(full.cap_rms, full.cap_slow, at_full), full.cap_slow)
    farad = pfc.capacitance or capacitors.link_capacitance(pfc.v_dc, built, (pfc.f_sw or c.mains.f, c.mains.f))
    return [
        capacitors.link(pfc.v_dc, farad, built, (fast(pfc.cap_rms, pfc.cap_slow, bridge.cap_a), pfc.cap_slow), t_air)
    ]


def _bridge_henry(c: Chargers, link: float, v: float) -> float:
    """A charger's leakage, sized once for the most it gives."""
    return dcdc.solve_leakage(link, v * (link / v), c.each, c.f_bridge or 100e3)


def charge_dc(unit: Unit, t_cells: float) -> Charging | None:
    """Filling the pack straight from a DC fast charger, as fast as the charger and the pack allow."""
    c = unit.chargers
    if c is None or not c.dc_fast:
        return None
    pack = replace(unit.pack, temperature=t_cells)
    taken = pack.accepts(0.5) * pack.ocv(0.5)
    into = min(c.dc_fast, taken)
    held_by = "the charger" if c.dc_fast <= taken else "the pack"
    if into <= 0:
        return Charging("dc", 0.0, 0.0, None, "the pack's temperature")
    return Charging("dc", into, into, pack.energy / into / 3600.0, held_by)
