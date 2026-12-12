"""What each stage of a design asks of its board, for a drive or a battery power unit:
POST /api/board/requirements and POST /api/board/deliverables.

The request
-----------
A drive is asked as /api/path is (the motor, its conditions, the device, the supply and the
mains where it is on them):

    {"motor": {...}, "conditions": {...}, "device": "example-mosfet", "supply": "battery"}

A unit is asked under "unit", as /api/unit takes it ({} is the usual unit):

    {"unit": {"pack": {...}, "boost": {...}, ...}}

The answer (200)
----------------
    {
      "of": "drive" | "unit",
      "stages": [                          # one a stage, as board/requirements.py gives them
        {"id": "inverter", "name": ..., "kind": ..., "part": ..., "at": {"v_bus", "v_top", "i_off", "f_sw", ...},
         "power_loop": {"di_dt", "l_loop_nh", "l_loop_fail_nh", "board_nh"},
         "gate_loop": {"l_gate_nh", "l_cs_nh", "rg_on", "rg_off", "placement"},
         "decoupling": {"v_rating", "c_hf_uf", "esl_nh", "bulk_uf"},
         "copper": [{"net", "i_rms", "copper_oz", "width_mm", "busbar"}],
         "thermal": {...}, "insulation": [{"between", "kind", "v_working", "category", "why",
                                           "clearance_mm", "creepage_mm"}],
         "sensing": {...} | null, "pins": {...} | null}
      ],
      "standards": [...],                  # the tables and forms the figures are read from
      "said": "..."                        # what is left to the board, in a line
    }

Each figure is {"value", "unit", "bound", "source"} (and "assumed": true where common practice
stands in). /api/board/deliverables answers with the same and "bundle": {"name", "size",
"base64"}, a zip of the requirements as JSON and markdown, a KiCad sheet and its rules for each
stage, an atopile module and a prompt block for a board agent (board/deliverables.py).
"""

from __future__ import annotations

import math

from motionsim.board.requirements import Insulation, Net, Sensing, Stage, requirements
from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

SAFE_TOUCH = 60.0  # V DC
OVERCURRENT = 1.25  # of the current limit: where the firmware trips (fw_project.OVERCURRENT)
STANDARDS = [
    "IEC 60664-1 Table F.1 (rated impulse voltage), Table F.2 (clearances), the creepage table "
    "(F.4 in 2007, F.5 in 2020), 5.1.6 and 5.2.2.5 (reinforced insulation)",
    "IEC 61800-5-1 for a drive and IEC 62368-1 for equipment take these tables for their clearances and creepages; "
    "a drive on the mains is in overvoltage category III, an appliance on a socket in II, a PV input in II",
    "IPC-2221's closed form for a track's current (IPC-2152's charts give a board with planes more)",
]


def _control(v_top: float, category: int, where: str) -> Insulation:
    """Between the power stage and its control: none asked under 60 V, else the control's
    ports are touched and are kept apart from the power stage by reinforced insulation."""
    if v_top < SAFE_TOUCH:
        return Insulation(
            f"{where} and its control",
            "functional",
            v_top,
            category,
            "under 60 V DC: nothing asked past function",
            "control",
        )
    return Insulation(
        f"{where} and its control",
        "reinforced",
        v_top,
        category,
        "the control's ports are touched: kept apart from a circuit past 60 V DC by reinforced insulation "
        "(IEC 61800-5-1's decisive voltage classes)",
        "control",
    )


def _drive_point(data: dict, ws: Workspace):
    """The drive's device, its operating point with its gate drive, and the point solved."""
    from motionsim.drivers import at_speed_and_torque
    from motionsim.service.validate import _conditions, _motor, point
    from motionsim.service.verdict.common import _gate

    motor = _motor(data["motor"])
    op = _conditions(data["conditions"], motor, data.get("supply"))
    rpm, torque = point(data["conditions"])
    key = data.get("device") or (data.get("devices") or [None])[0]
    if not isinstance(key, str) or not key:
        raise Refusal("no device chosen", "pick a part for the inverter", "device")
    device = ws.device(key)
    op = _gate(device, op, motor, data["conditions"]).op
    return motor, device, op, at_speed_and_torque(device, motor, rpm, torque, op)


def _mains(data: dict) -> tuple[float, int] | None:
    """The mains' voltage line to neutral and its phases, where the drive is on them."""
    if data.get("supply") != "mains":
        return None
    from motionsim.service.front_end import mains

    line = mains(data)
    return (line.v_rms / math.sqrt(3) if line.phases == 3 else line.v_rms), line.phases


def drive_stages(data: dict, ws: Workspace) -> list[Stage]:
    """A drive's inverter as its board sees it: turning off the current its firmware trips at."""
    from motionsim import guard
    from motionsim.service.path import path

    motor, device, op, at = _drive_point(data, ws)
    limit = guard.current_limit(motor)
    limit_from = "the motor's limit" if limit else "1.5 × the design point's peak, no motor limit given"
    limit = limit or 1.5 * at.stage.i_peak
    i_off = OVERCURRENT * limit
    mains = _mains(data)
    category = 3 if mains else 1
    found = path(data, ws)
    link: dict = next((s for s in found["stages"] if s["id"] == "link"), {})
    i_dc = found["drawn"]["i_rms"] if mains is None else (at.result.p_out + at.result.p_inverter) / op.v_dc
    i_phase = at.stage.i_peak / math.sqrt(2)
    nets = (
        Net("DC_P", math.hypot(i_dc, at.capacitor_rms or 0.0), "the link's current and its capacitors' ripple"),
        Net("DC_N", math.hypot(i_dc, at.capacitor_rms or 0.0), "the link's return"),
        Net("SW", i_phase, "a phase at the design point"),
    )
    insulation = [
        Insulation("the power nets (DC_P, DC_N, SW)", "functional", op.v_top, category, "the link's own voltage"),
        _control(op.v_top, category, "the inverter"),
    ]
    stages = [
        Stage(
            "inverter", "Inverter", "inverter", device.part_number, device, op, op.v_dc, op.v_top, i_off,
            f"{OVERCURRENT:g} × {limit:.4g} A peak, {limit_from}: where the firmware trips", op.f_sw, op.parallel, 3,
            nets, (link["capacitance"], f"the link's bank: {link['bank']['said']}") if link.get("bank") else None,
            tuple(insulation),
            Sensing("the three phase currents, low-side shunts read at the PWM's centre", OVERCURRENT * OVERCURRENT
                    * limit, i_phase, op.f_sw, "1.25 × the trip, the firmware's span (fw_config.h FW_A_PER_COUNT)"),
            pins=True,
        )
    ]  # fmt: skip
    if mains is not None:
        stages.insert(0, _front_stage(mains, op.v_top, i_dc))
    return stages


def _front_stage(mains: tuple[float, int], v_link: float, i_dc: float) -> Stage:
    """The drive's mains input: its insulation from the mains' overvoltage category III."""
    v_line, phases = mains
    i_line = i_dc * v_link / (phases * v_line) / 0.65
    return Stage(
        "front_end", "Mains input", "front_end", "the front end's bridge", None, None, v_link, v_link, 0.0,
        "no switching at the line's frequency", None,
        nets=(Net("L", i_line, "the mains' current at a rectifier's 0.65 power factor"),),
        insulation=(
            Insulation("line to line and line to the link", "basic", v_line, 3, "on the mains: IEC 61800-5-1"),
            Insulation("the mains and the control", "reinforced", v_line, 3, "the control's ports are touched", "control"),
        ),
    )  # fmt: skip


def requirements_of(data: dict, ws: Workspace) -> dict:
    """POST /api/board/requirements: what each stage of the design asks of its board."""
    from motionsim.service.board_unit import unit_stages

    if not isinstance(data, dict):
        raise Refusal("the request is not a set of names and values", "send the design or a unit", "")
    if "unit" in data:
        given = data["unit"]
        if given is not None and not isinstance(given, dict):
            raise Refusal("a unit is a set of sections", "give the unit's sections, or {} for the usual unit", "unit")
        stages, of = unit_stages(given or {}, ws), "unit"
    else:
        for name in ("motor", "conditions"):
            if not isinstance(data.get(name), dict):
                raise Refusal(f"the request has no {name}", f"give the {name}, or a unit under unit", name)
        stages, of = drive_stages(data, ws), "drive"
    return {
        "of": of,
        "stages": requirements(stages),
        "standards": STANDARDS,
        "said": "every figure is what the stage asks; the layout is the board designer's, checked against these "
        "by POST /api/board with the stage's requirements",
    }


def deliverables_of(data: dict, ws: Workspace) -> dict:
    """POST /api/board/deliverables: the requirements and the files made from them, zipped."""
    import base64

    from motionsim.board.deliverables import bundle

    needs = requirements_of(data, ws)
    name, raw, files = bundle(needs)
    return needs | {
        "files": files,
        "bundle": {"name": name, "size": len(raw), "base64": base64.b64encode(raw).decode()},
    }
