"""A battery power unit's stages as their boards see them: the bus stage, the inverter, the 12 V
supply's two sides and the chargers' two stages, each on its own part, at the voltages the
unit's firmware trips at (control/codegen/unit_firmware.py)."""

from __future__ import annotations

import math

from motionsim.board.requirements import Insulation, Net, Sensing, Stage
from motionsim.power import system
from motionsim.power.system.capacitors import bus_capacitance
from motionsim.power.system.model import TWELVE
from motionsim.service.board_needs import OVERCURRENT, _control
from motionsim.service.workspace import Workspace


def _part(part: system.Part) -> dict:
    """What a stage takes from its part: the device, its conditions, its frequency, how many."""
    return {
        "device": part.device,
        "op": part.op,
        "part": part.device.part_number,
        "f_sw": part.f_sw,
        "parallel": part.parallel,
    }


def _bus(v_top: float, where: str) -> Insulation:
    return Insulation(f"the {where}'s power nets", "functional", v_top, 1, "the bus behind the pack: no mains on it")


def _barrier(v: float, category: int, where: str) -> Insulation:
    return Insulation(
        f"the {where}'s two sides, across its transformer",
        "reinforced",
        v,
        category,
        "the isolation barrier: a person touches the low side",
        "barrier",
    )


def _bus_stage(unit: system.Unit, v_top: float) -> Stage | None:
    """The stage that holds the bus: a boost of phases, or bridges across transformers."""
    b = unit.boost
    if b is None:
        return None
    from motionsim import pack as packs

    i_pack = unit.rated_va / unit.pack.ocv(packs.LOW)
    each = i_pack / b.phases
    insulation = [_bus(v_top, "bus stage"), _control(v_top, 1, "the bus stage")]
    if b.bridged:
        insulation.append(_barrier(v_top, 1, "bus stage"))
    return Stage(
        id="boost", name="Bus stage", kind=b.kind, v_bus=b.v_bus, v_top=v_top, i_off=OVERCURRENT * 1.2 * each,
        i_off_from=f"{OVERCURRENT:g} × a phase's peak, 1.2 × the rated pack current over {b.phases} phases",
        legs=b.phases,
        nets=(Net("PACK_P", each, "a phase's inductor at the rated power from the pack at its low"),
              Net("DC_P", unit.rated_va / b.v_bus, "the bus's current at the rated power"),
              Net("DC_N", i_pack, "the return of the pack's current")),
        bulk=(bus_capacitance(unit), "the bus's bank (power/system/capacitors.py)"),
        insulation=tuple(insulation),
        sensing=Sensing("each phase's inductor current", OVERCURRENT * 1.2 * each * OVERCURRENT, each,
                        b.part.f_sw or 5e4, "1.25 × the trip"),
        **_part(b.part),
    )  # fmt: skip


def _inverter_stage(unit: system.Unit, v_top: float, i_off: float, grid: bool) -> Stage:
    """The inverter making the AC: its output in category III on the grid, II on the site's own loads."""
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.v_nominal
    i_phase = unit.rated_va / (math.sqrt(3) * unit.output.v_ll)
    category = 3 if grid else 2
    out = Insulation(
        "the output's phases, to each other and to earth", "basic", unit.output.v_ll / math.sqrt(3), category,
        "on the grid (IEC 62109-1)" if grid else "the output feeds the site's own loads, as an appliance's socket",
        "earth",
    )  # fmt: skip
    return Stage(
        id="inverter", name="Inverter", kind="inverter", v_bus=v_bus, v_top=v_top, i_off=i_off,
        i_off_from="the output's trip (FW_U_OUTPUT_OVER, unit_firmware.py)", legs=3,
        nets=(Net("DC_P", unit.rated_va / v_bus, "the bus's current at the rated power"),
              Net("DC_N", unit.rated_va / v_bus, "its return"),
              Net("SW", i_phase, "a phase at the rated power")),
        bulk=(bus_capacitance(unit), "the bus's bank, shared with the bus stage (power/system/capacitors.py)"),
        insulation=(_bus(v_top, "inverter"), out, _control(v_top, category, "the inverter")),
        sensing=Sensing("the three output currents", OVERCURRENT * i_off, i_phase,
                        unit.inverter.f_sw or 1.6e4, "1.25 × the trip"),
        **_part(unit.inverter),
    )  # fmt: skip


def _aux_stages(unit: system.Unit, v_top: float) -> list[Stage]:
    """The 12 V supply: its bridge on the bus and its bridge on the 12 V side, across a barrier."""
    a = unit.aux
    if a is None:
        return []
    v_bus = unit.boost.v_bus if unit.boost else unit.pack.v_nominal
    high = Stage(
        id="aux", name="12 V supply, bus side", kind="dab", v_bus=v_bus, v_top=v_top,
        i_off=3 * a.watts / v_bus, i_off_from="three times the supply's mean current from the bus",
        nets=(Net("DC_P", a.watts / v_bus, "the supply's mean current from the bus"),),
        insulation=(_bus(v_top, "12 V supply"), _barrier(v_top, 1, "12 V supply")),
        **_part(a.part),
    )  # fmt: skip
    low = Stage(
        id="aux_low", name="12 V supply, 12 V side", kind="dab", v_bus=TWELVE,
        v_top=TWELVE * 1.25, i_off=a.watts / 10, i_off_from="the supply's current at 10 V",
        nets=(Net("DC_P", a.watts / TWELVE, "the 12 V side's current"),),
        insulation=(Insulation("the 12 V side's nets", "functional", TWELVE, 1, "under 60 V"),),
        **_part(a.part_low),
    )  # fmt: skip
    return [high, low]


def _charger_stages(unit: system.Unit) -> list[Stage]:
    """A charger's totem-pole PFC on the mains (category II, a socket) and its isolated bridge."""
    from motionsim import front_end as fe

    c = unit.chargers
    if c is None:
        return []
    link = fe.link_voltage(c.mains, "totem_pole")
    i_line = c.each / c.mains.v_rms
    on_mains = Insulation("the mains' line and neutral", "basic", c.mains.v_rms, 2, "on a socket's mains")
    pfc = Stage(
        id="charger_pfc", name="Charger, PFC", kind="pfc", v_bus=link, v_top=link * 1.1,
        i_off=OVERCURRENT * math.sqrt(2) * i_line, i_off_from="1.25 × the line current's peak at full power",
        nets=(Net("L", i_line, "the line current at full power"), Net("DC_P", c.each / link, "the link's")),
        insulation=(on_mains, Insulation("the mains and the control", "reinforced", c.mains.v_rms, 2,
                                         "the control's ports are touched", "control")),
        sensing=Sensing("the line current", OVERCURRENT * 1.25 * math.sqrt(2) * i_line, i_line,
                        c.pfc.f_sw or 6.5e4, "1.25 × the trip"),
        **_part(c.pfc),
    )  # fmt: skip
    bridge = Stage(
        id="charger_bridge", name="Charger, isolated stage", kind=c.kind, v_bus=link, v_top=link * 1.1,
        i_off=2 * c.each / link, i_off_from="twice the link's current at full power",
        nets=(Net("DC_P", c.each / link, "the link's current"),
              Net("PACK_P", c.each / unit.pack.v_nominal, "the pack's charging current")),
        insulation=(_barrier(max(link, unit.pack.v_full), 2, "charger"),),
        **_part(c.bridge),
    )  # fmt: skip
    return [pfc, bridge]


def unit_stages(data: dict, ws: Workspace) -> list[Stage]:
    """The unit's stages as their boards see them."""
    from motionsim.control.codegen import unit_firmware
    from motionsim.service.unit.model import unit_of

    unit, merged = unit_of(data, ws)
    trips = {x.name: x.value for x in unit_firmware.levels(unit)}
    v_top = trips["FW_U_BUS_OVER"]
    stages = [s for s in (_bus_stage(unit, v_top),) if s is not None]
    stages.append(_inverter_stage(unit, v_top, trips["FW_U_OUTPUT_OVER"], merged.get("grid") is not None))
    return stages + _aux_stages(unit, v_top) + _charger_stages(unit)
