"""Every figure of the page's design: the name an agent sets it by, where it lives in the state,
its label and unit as the page's box says them, and how a box that may be left empty is read."""

from __future__ import annotations

import math
from typing import Any

POINT_KEYS = ("v_dc", "rpm", "torque", "f_khz", "pwm")
SUPPLY_WORDS = {"one-way": "Power supply", "battery": "Battery"}

# Every figure an agent may set on the design, by the name it is set by: where it lives in the
# state, its label and unit as the page's box says them, and what it is (a number the state
# holds as a number; a figure the state holds as typed text, empty for "not given"; one word of
# a few; a whole number).
NUM, TEXT, WORD, WHOLE = "number", "text", "word", "whole"
FIELDS: dict[str, dict[str, Any]] = {
    "v_dc": {"path": "conditions.v_dc", "label": "Supply voltage", "unit": "V", "is": NUM, "low": 1, "high": 2000},
    "rpm": {"path": "conditions.rpm", "label": "Speed", "unit": "rpm", "is": NUM, "low": 0, "high": 200000},
    "torque": {"path": "conditions.torque", "label": "Torque", "unit": "N·m", "is": NUM, "low": 0, "high": 100000},
    "f_khz": {
        "path": "conditions.f_khz",
        "label": "Switching frequency",
        "unit": "kHz",
        "is": NUM,
        "low": 0.1,
        "high": 2000,
    },
    "pwm": {"path": "conditions.pwm", "label": "Modulation", "unit": "", "is": TEXT},
    "t_sink": {
        "path": "conditions.t_sink",
        "label": "Heatsink temperature",
        "unit": "°C",
        "is": NUM,
        "low": -60,
        "high": 200,
    },
    "t_ambient": {
        "path": "conditions.t_ambient",
        "label": "Air temperature",
        "unit": "°C",
        "is": NUM,
        "low": -60,
        "high": 150,
    },
    "parallel": {
        "path": "conditions.parallel",
        "label": "Devices in parallel",
        "unit": "",
        "is": WHOLE,
        "low": 1,
        "high": 64,
    },
    "cooling": {
        "path": "conditions.cooling",
        "label": "Cooling",
        "unit": "",
        "is": WORD,
        "choices": ["held", "heatsink", "none", "board"],
    },
    "edge_limit": {
        "path": "conditions.edge_limit",
        "label": "Edge limit",
        "unit": "",
        "is": WORD,
        "choices": ["cable", "close", "none"],
    },
    "interface": {"path": "conditions.interface", "label": "Interface", "unit": "", "is": WORD, "choices": ["", "pad"]},
    "v_drive": {"path": "conditions.v_drive", "label": "Gate drive voltage", "unit": "V", "is": TEXT},
    "rg_on": {"path": "conditions.rg_on", "label": "Gate resistor, on", "unit": "Ω", "is": TEXT},
    "rg_off": {"path": "conditions.rg_off", "label": "Gate resistor, off", "unit": "Ω", "is": TEXT},
    "v_drive_off": {"path": "conditions.v_drive_off", "label": "Gate level when off", "unit": "V", "is": TEXT},
    "t_dead_ns": {"path": "conditions.t_dead_ns", "label": "Dead time", "unit": "ns", "is": TEXT},
    "l_loop_nh": {"path": "conditions.l_loop_nh", "label": "Loop inductance", "unit": "nH", "is": TEXT},
    "t_motor": {"path": "conditions.t_motor", "label": "Motor temperature", "unit": "°C", "is": TEXT},
    "t_min_ns": {"path": "conditions.t_min_ns", "label": "Shortest pulse", "unit": "ns", "is": TEXT},
    "rth_sink": {"path": "conditions.rth_sink", "label": "Heatsink to air", "unit": "K/W", "is": TEXT},
    "rth_ja": {"path": "conditions.rth_ja", "label": "Junction to air", "unit": "K/W", "is": TEXT},
    "board_area": {"path": "conditions.board_area", "label": "Board area", "unit": "cm²", "is": TEXT},
    "copper": {"path": "conditions.copper", "label": "Copper", "unit": "oz", "is": TEXT},
    "copper_ref": {
        "path": "conditions.copper_ref",
        "label": "Copper of the datasheet's board",
        "unit": "oz",
        "is": TEXT,
    },
    "rth_case_sink": {"path": "conditions.rth_case_sink", "label": "Case to heatsink", "unit": "K/W", "is": TEXT},
    "supply": {"path": "supply", "label": "Supply", "unit": "", "is": WORD, "choices": ["one-way", "battery", "mains"]},
    "kind": {"path": "kind", "label": "Kind of motor", "unit": "", "is": WORD},
    "sink.rth": {"path": "sink.rth", "label": "Heatsink thermal resistance (motion)", "unit": "K/W", "is": TEXT},
    "sink.capacity": {"path": "sink.capacity", "label": "Heatsink heat capacity", "unit": "J/K", "is": TEXT},
    "sink.t_ambient": {"path": "sink.t_ambient", "label": "Air around the heatsink", "unit": "°C", "is": TEXT},
    "sink.c_link_uf": {"path": "sink.c_link_uf", "label": "Link capacitance", "unit": "µF", "is": TEXT},
    "sink.precharge": {"path": "sink.precharge", "label": "Precharge resistor", "unit": "Ω", "is": TEXT},
    "sink.repeats": {
        "path": "sink.repeats",
        "label": "Repeats of the motion",
        "unit": "",
        "is": WHOLE,
        "low": 1,
        "high": 1000,
    },
    "start.method": {
        "path": "start.method",
        "label": "Starting method",
        "unit": "",
        "is": WORD,
        "choices": ["sensor", "injection", "open_loop"],
    },
    "start.current": {"path": "start.current", "label": "Starting current", "unit": "A rms", "is": TEXT},
    "start.align_time": {"path": "start.align_time", "label": "Alignment time", "unit": "s", "is": TEXT},
    "start.handover_rpm": {"path": "start.handover_rpm", "label": "Handover speed", "unit": "rpm", "is": TEXT},
    "start.flux_time": {"path": "start.flux_time", "label": "Flux build-up time", "unit": "s", "is": TEXT},
}
LOAD_LABELS = {
    "gear_ratio": ("Gear ratio", ""),
    "gear_efficiency": ("Gear efficiency", ""),
    "motor_inertia": ("Motor inertia", "kg·m²"),
    "inertia": ("Load inertia", "kg·m²"),
    "friction_coulomb": ("Coulomb friction", "N·m"),
    "friction_viscous": ("Viscous friction", "N·m·s/rad"),
    "mass": ("Mass on the arm", "kg"),
    "arm": ("Arm length", "m"),
    "start_angle_deg": ("Starting angle", "°"),
    "constant_torque": ("Constant torque", "N·m"),
    "fan_coefficient": ("Fan coefficient", "N·m/(rad/s)²"),
    "v_mass": ("Vehicle mass", "kg"),
    "wheel_radius": ("Wheel radius", "m"),
    "rolling_resistance": ("Rolling resistance", ""),
    "drag_area": ("Drag area", "m²"),
    "slope_percent": ("Slope", "%"),
    "tumble_mass": ("Tumbling mass", "kg"),
    "tumble_radius": ("Tumbling radius", "m"),
    "pulsation_torque": ("Torque pulse", "N·m"),
    "breakaway_torque": ("Break-away torque", "N·m"),
    "breakaway_rpm": ("Break-away speed", "rpm"),
}
for _key, (_label, _unit) in LOAD_LABELS.items():
    FIELDS[f"load.{_key}"] = {"path": f"load.{_key}", "label": _label, "unit": _unit, "is": NUM}


# Figures of the design set on the page itself rather than by a field the agent names.
OTHER_LABELS = {
    "event.l_cs_nh": ("Common-source inductance", "nH"),
    "event.l_g_nh": ("Gate-loop inductance", "nH"),
    "event.v_off": ("Driver's low level", "V"),
    "event.layout": ("Board layout file", ""),
    "event.layout_name": ("Board layout file's name", ""),
    "map.rpm_max": ("Map's highest speed", "rpm"),
    "map.torque_max": ("Map's highest torque", "N·m"),
    "sweep.key": ("Setting swept", ""),
    "sweep.values": ("Values swept", ""),
    "loadKind": ("Kind of load", ""),
    "loadPicked": ("Load picked", ""),
    "loadUsual": ("Application's usual load", ""),
    "loadSet": ("Loads compared", ""),
    "motorSet": ("Motors compared", ""),
    "mission": ("Mission profile", ""),
    "phases": ("Duty in phases", ""),
    "typed": ("Part being typed in", ""),
    "link.precharge": ("DC link's precharge, in or out", ""),
    "link.contactor": ("DC link's contactor or relay, in or out", ""),
    "link.fuse": ("DC link's fuse, in or out", ""),
    "link.sensing": ("DC link's current sensing, in or out", ""),
    "link.precharge_time": ("Precharge time", "s"),
    "link.contactor_a": ("Contactor rating", "A"),
    "link.fuse_a": ("Fuse rating", "A"),
    "unit": ("Battery power unit", ""),
    "conditions.fe_device": ("Front end's part", ""),
    "stageOwn": ("Parts brought for a stage", ""),
}
# The battery power unit's figures as its steps set them (web/src/unit/fields.ts), and each stage's
# part as the Parts step sets it (web/src/stageparts.ts); anything else of its file (how each
# stage is cooled) is said as the unit's.
UNIT_LABELS = {
    "load.kw": ("Unit's load", "kW"),
    "load.pf": ("Unit's load power factor", ""),
    "load.motor_kw": ("Unit's motor to start", "kW"),
    "load.back_kw": ("Unit's power coming back", "kW"),
    "load.unbalance": ("Unit's phase unbalance", "%"),
    "output.v_ll": ("Unit's output, line to line", "V"),
    "output.f": ("Unit's output frequency", "Hz"),
    "output.rated_kva": ("Unit's rating", "kVA"),
    "pack.chemistry": ("Unit's cells", ""),
    "pack.series": ("Unit's cells in series", ""),
    "pack.capacity": ("Unit's capacity", "Ah"),
    "pack.i_discharge": ("Most the unit's battery gives", "A"),
    "pack.i_charge": ("Most the unit's battery takes", "A"),
    "pack.absorber": ("Unit's bus resistor", ""),
    "air.rated": ("Air the unit is rated in", "°C"),
    "air.hot": ("Hottest air for the unit", "°C"),
    "air.sink_minutes": ("Unit's heatsinks warm in", "min"),
    "cells_cold": ("Unit's coldest cells", "°C"),
    "boost": ("Unit's boost", ""),
    "boost.v_bus": ("Unit's bus", "V"),
    "chargers.inlet_kw": ("Unit's AC point", "kW"),
    "chargers.count": ("Unit's chargers", ""),
    "chargers.kw": ("Each of the unit's chargers", "kW"),
    "chargers.dc_fast_kw": ("Unit's DC fast charger", "kW"),
    "aux.watts": ("Unit's own needs", "W"),
    "aux.sleep_w": ("Unit drawn asleep", "W"),
    "aux.battery_ah": ("Unit's 12 V battery", "Ah"),
    "inverter.device": ("Unit's AC inverter part", ""),
    "boost.device": ("Unit's boost part", ""),
    "aux.device": ("Unit's 12 V supply part, bus side", ""),
    "aux.device_low": ("Unit's 12 V supply part, 12 V side", ""),
    "chargers.device": ("Unit's chargers' part", ""),
}
# The page's bookkeeping of whose a figure is and what it followed: each path, and all within it.
KEPT = {
    "pointOf": "Figures typed for each kind of motor",
    "motorOwn": "Motor figures typed",
    "motorEntry": "How the motor's figures are entered",
    "typedOf": "Typed parts' figures",
    "supplyOwn": "Supply chosen",
    "kindPicked": "Kind of motor chosen",
    "inertiaOwn": "Load inertia typed",
    "loadTouched": "Load edited",
    "loadTouchedBefore": "Load edited before the mission",
    "conditions.sized": "Cooling figure sized",
    "conditions.sizedFor": "What the cooling was sized for",
    "unitOwn": "Unit's figures typed",
}


def labels_of(state: dict | None, setup: dict) -> dict[str, dict]:
    """Every figure of the design by its path in the session (`design.<path>`), with its label
    and unit: what the activity log says of a change."""
    out = {f"design.{f['path']}": {"label": f["label"], "unit": f["unit"]} for f in FIELDS.values()}
    for kind, spec in setup["motors"].items():
        for field in [*spec.get("fields", []), *(spec.get("optional") or [])]:
            out[f"design.motors.{kind}.{field['key']}"] = {
                "label": f"{field.get('label') or field['key']} ({spec.get('label', kind)})",
                "unit": field.get("unit") or "",
            }
    for kind in setup["motors"]:
        out[f"design.motors.{kind}.type"] = {
            "label": f"Type of motor ({setup['motors'][kind].get('label', kind)})",
            "unit": "",
        }
    out.update({f"design.{path}": {"label": label, "unit": unit} for path, (label, unit) in OTHER_LABELS.items()})
    out["design.unit"]["within"] = True
    out["design.stageOwn"]["within"] = True
    out.update({f"design.unit.{path}": {"label": label, "unit": unit} for path, (label, unit) in UNIT_LABELS.items()})
    # The page's own bookkeeping, figure by figure kept for Undo but never said as a change.
    out.update(
        {f"design.{path}": {"label": label, "unit": "", "kept": True, "within": True} for path, label in KEPT.items()}
    )
    out["design.devices"] = {"label": "Parts compared", "unit": ""}
    out["design.lead"] = {"label": "Part the design starts from", "unit": ""}
    out["design.added"] = {"label": "Parts on the page", "unit": ""}
    out["design.step"] = {"label": "Step open", "unit": ""}
    out["design.segments"] = {"label": "Motion", "unit": ""}
    return out


def number(text: Any, scale: float = 1.0) -> float | None:
    """A box that may be left empty: its figure in the engine's unit, or None."""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return text * scale if scale != 1 else text
    if isinstance(text, str) and text.strip():
        try:
            value = float(text.strip().replace(",", "."))
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        return value * scale if scale != 1 else (int(value) if value.is_integer() and "." not in text else value)
    return None
