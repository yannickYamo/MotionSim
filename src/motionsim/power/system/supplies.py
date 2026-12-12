"""A power unit's own control supplies: the rails its gate drivers and its logic live on, from
the pack, for every switched stage it has.

One tree feeds them all (see power/auxrail): the gates of every stage from one rail, the logic and
sensing from 5 V and 3.3 V, and each stage's high sides from a bootstrap or an isolated bias of
their own. What it loses is drawn from the pack whatever the load; the chargers' gates are
left out of it, as they rest while the unit runs from its pack. The switches of each stage
are counted by its circuit: two a leg for the inverter (three legs) and for each phase of the
boost, four for each bridge of the 12 V supply and of a charger's isolated stage, and four for
a charger's front end.
"""

from __future__ import annotations

from motionsim.device.schema import Device
from motionsim.power import ac_out, dcdc
from motionsim.power import auxrail as aux
from motionsim.power.system.model import Part, Unit

DUTY_MOST = 0.95  # the longest a high side is on in a period


def _drive(name: str, part: Part, f_sw: float, switches: int, v: tuple[float, float], t_air: float) -> aux.Drive:
    device: Device = part.device
    kind = aux.kind_of(device)
    v_on = part.op.v_drive or (15.0 if kind in ("igbt", "sic") else 12.0)
    v_off = part.op.v_drive_off if part.op.v_drive_off is not None else (-4.0 if kind == "sic" else 0.0)
    q_g, _ = aux.gate_charge(device, v_on, v_off)
    module = (device.ratings.i_nominal or 0.0) if device.package.topology.positions > 1 else 0.0
    count = switches * part.parallel
    return aux.Drive(kind, module, q_g, v_on, v_off, f_sw, count, max(count // 2, 1), DUTY_MOST, 0.0, v[0], v[1],
                     t_air, name=name)  # fmt: skip


def drives(unit: Unit, t_air: float, charging: bool = False) -> list[aux.Drive]:
    """Each switched stage as its supplies see it, the inverter first. Every stage's supplies
    are fed from the pack, between its cut-off and its full charge. The chargers' gates are
    driven only while they charge."""
    v = (unit.pack.v_cut, unit.pack.v_full)
    found = [
        _drive(
            "inverter", unit.inverter, unit.inverter.f_sw or ac_out.default_frequency(unit.inverter.device), 6, v, t_air
        )
    ]
    if unit.boost is not None and unit.boost.bridged:
        from motionsim.power.system.beside_dcdc import bridges_of  # built on the stages' own checks

        f = unit.boost.part.f_sw or dcdc.default_frequency(unit.boost.part.device, unit.boost.kind)
        found.append(_drive("boost", unit.boost.part, f, 8 * bridges_of(unit), v, t_air))
    elif unit.boost is not None:
        f = unit.boost.part.f_sw or dcdc.default_frequency(unit.boost.part.device, "buck_boost")
        found.append(_drive("boost", unit.boost.part, f, 2 * unit.boost.phases, v, t_air))
    if unit.aux is not None:
        f = unit.aux.part.f_sw or dcdc.default_frequency(unit.aux.part.device, "dab")
        found.append(_drive("12 V supply", unit.aux.part, f, 4, v, t_air))
        found.append(_drive("12 V supply's low side", unit.aux.part_low, f, 4, v, t_air))
    if unit.chargers is not None and charging:
        c = unit.chargers
        found.append(_drive("chargers' front end", c.pfc, c.pfc.f_sw or 65e3, 4 * c.count, v, t_air))
        f = c.f_bridge or dcdc.default_frequency(c.bridge.device, c.kind)
        found.append(_drive("chargers' bridges", c.bridge, f, 8 * c.count, v, t_air))
    return found


def tree(unit: Unit, t_air: float) -> aux.Tree:
    """The unit's control supplies, proposed and judged."""
    first, *more = drives(unit, t_air)
    return aux.tree(first, more=tuple(more), entered=dict(unit.supplies))
