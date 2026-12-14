"""A unit as the engine takes it: the request's figures checked, each stage's part sized and given its conditions."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from motionsim import front_end as fe
from motionsim import pack as packs
from motionsim.errors import Refusal
from motionsim.power import ac_out, system
from motionsim.power import auxrail as rails
from motionsim.power.system.model import LEGS
from motionsim.recommend import choose_gate_drive
from motionsim.service.unit.defaults import _merged
from motionsim.service.validate import _number, conditions
from motionsim.service.workspace import Workspace


def _n(section: dict, key: str, name: str, low: float, high: float, where: str) -> float:
    return _number(section.get(key), name, low=low, high=high, field=f"{where}.{key}")


@dataclass(frozen=True)
class _Duty:
    """What a stage asks of its switch."""

    v: float  # V it stands
    f_sw: float  # Hz it switches at
    i_peak: float  # A, the most the position carries


def _part(ws: Workspace, section: dict, where: str, duty: _Duty, low: bool = False) -> system.Part:
    """A stage's part, mounted and driven as such stages are: its own heatsink in the unit's
    air, the gate drive chosen for it."""
    key = "device_low" if low else "device"
    device = ws.device(section[key])
    sink = _n(section, "rth_sink", "heatsink to air", 1e-4, 50, where)
    case = section.get("rth_case_sink_low" if low else "rth_case_sink")
    given = {"v_dc": duty.v, "f_sw": duty.f_sw, "cooling": "heatsink", "t_ambient": 40, "rth_sink": sink}
    op = conditions(given | ({"rth_case_sink": case} if case not in (None, "") else {}))
    parallel = int(section.get("parallel_low" if low else "parallel") or 1)
    op = choose_gate_drive(device, replace(op, parallel=parallel), max(duty.i_peak / parallel, 1e-3)).op
    return system.Part(device, op, duty.f_sw, parallel)


def _kind(section: dict, where: str, kinds: tuple[str, ...], key: str = "kind") -> str:
    """The way a stage is made, one of kinds; the first where none is given."""
    kind = section.get(key) or kinds[0]
    if kind not in kinds:
        raise Refusal(f"the {where} stage is made as one of {', '.join(kinds)}", field=f"{where}.{key}")
    return kind


def _boost_of(ws: Workspace, b: dict, v_bus: float, i_rated: float) -> system.Boost:
    """The stage that holds the bus, as its section asks: a boost, or bridges of a kind."""
    f = _n(b, "f_sw", "boost switching", 1e3, 1e6, "boost")
    phases = int(_n(b, "phases", "boost phases", 1, 4, "boost"))
    kind = _kind(b, "boost", ("boost", "dab", "cllc"))
    asked = b.get("bridges") not in (None, "") and kind != "boost"
    bridges = int(_n(b, "bridges", "bridges", 1, 8, "boost")) if asked else None
    part = _part(ws, b, "boost", _Duty(v_bus, f, i_rated / phases * 1.2))
    return system.Boost(part, v_bus, phases, kind=kind, bridges=bridges)


def _inverter_of(ws: Workspace, inv: dict, v_bus: float, i_rated: float) -> tuple[system.Part, str, system.Part | None]:
    """The inverter's part, its legs ("two", "t_type" or "npc") and a T-type's inner part where
    one is asked (`device_inner`; left out, the same part inside)."""
    f = _n(inv, "f_sw", "inverter switching", 1e3, 1e6, "inverter")
    legs = _kind(inv, "inverter", LEGS, key="legs")
    part = _part(ws, inv, "inverter", _Duty(v_bus, f, i_rated))
    inner = None
    if legs == "t_type" and inv.get("device_inner") not in (None, "", inv["device"]):
        inner = _part(ws, inv | {"device": inv["device_inner"]}, "inverter", _Duty(v_bus / 2, f, i_rated))
    return part, legs, inner


def unit_of(data: dict, ws: Workspace) -> tuple[system.Unit, dict]:
    """The unit a request describes, every figure checked, and the request as merged."""
    u = _merged(data)
    p = u["pack"]
    chemistry = p.get("chemistry") or "lfp"
    if chemistry not in packs.CHEMISTRIES:
        raise Refusal(f"the cells are one of {', '.join(packs.CHEMISTRIES)}", field="pack.chemistry")
    pack = packs.Pack(
        packs.CHEMISTRIES[chemistry],
        int(_n(p, "series", "cells in series", 2, 400, "pack")),
        _n(p, "capacity", "pack capacity", 1, 1e5, "pack"),
        i_discharge=_n(p, "i_discharge", "most the pack gives", 1, 1e5, "pack"),
        i_charge=_n(p, "i_charge", "most the pack takes", 0.1, 1e5, "pack"),
        absorber="resistor" if p.get("absorber") == "resistor" else None,
    )
    o = u["output"]
    output = ac_out.Output(
        _n(o, "v_ll", "output voltage", 50, 1000, "output"), _n(o, "f", "output frequency", 16, 400, "output")
    )
    rated = 1e3 * _n(o, "rated_kva", "rated power", 0.1, 1e4, "output")
    i_rated = math.sqrt(2) * rated / (math.sqrt(3) * output.v_ll)
    b = u["boost"]
    v_bus = _n(b, "v_bus", "bus voltage", 10, 1500, "boost") if b else pack.v_full
    inverter, legs, inner = _inverter_of(ws, u["inverter"], v_bus, i_rated)
    boost = _boost_of(ws, b, v_bus, rated / pack.ocv(packs.LOW)) if b else None
    a = u["aux"]
    aux = None
    if a:
        f = _n(a, "f_sw", "12 V supply switching", 1e3, 1e6, "aux")
        watts = _n(a, "watts", "the unit's own needs", 0, 1e5, "aux")
        aux = system.Aux(
            watts,
            _part(ws, a, "aux", _Duty(v_bus, f, 3 * watts / v_bus)),
            _part(ws, a, "aux", _Duty(system.TWELVE, f, watts / 10), low=True),
        )
    c = u["chargers"]
    chargers = None
    if c:
        mains = fe.Mains(
            _n(c, "mains_v", "AC point voltage", 100, 480, "chargers"),
            _n(c, "mains_f", "AC point frequency", 50, 60, "chargers"),
            1,
        )
        each = 1e3 * _n(c, "kw", "each charger's power", 0.1, 1e3, "chargers")
        link = fe.link_voltage(mains, "totem_pole")
        pfc = _part(ws, c | {"parallel": c.get("parallel_pfc")}, "chargers", _Duty(link, 65e3, 2 * each / mains.v_rms))
        bridge = _part(ws, c | {"parallel": c.get("parallel_bridge")}, "chargers", _Duty(link, 100e3, 2 * each / link))
        dc = c.get("dc_fast_kw")
        chargers = system.Chargers(
            int(_n(c, "count", "chargers", 1, 12, "chargers")), each, mains, pfc, bridge,
            1e3 * _n(c, "inlet_kw", "AC point's power", 0.1, 1e3, "chargers"),
            None if dc in (None, "", 0) else 1e3 * _number(dc, "DC fast charger's power", low=1, high=1e4, field="chargers.dc_fast_kw"),
            kind=_kind(c, "chargers", ("dab", "cllc")),
            f_sw=None if c.get("bridge_f_sw") in (None, "") else _n(c, "bridge_f_sw", "isolated stage's frequency", 1e3, 1e6, "chargers"),
        )  # fmt: skip
    own = tuple(rails.entered(data.get("supplies"), ws.device).items())
    inv = u["inverter"]
    bank = (
        _n(inv, "bus_bank", "bus capacitors, times the bank sized", 1, 10, "inverter") if inv.get("bus_bank") else 1.0
    )
    return system.Unit(pack, output, rated, inverter, boost, aux, chargers, own, legs, inner, bank), u
