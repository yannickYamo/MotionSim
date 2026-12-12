"""The unit a battery power unit opens with: the application's common practice, each figure the user knows replacing one of ours."""

from __future__ import annotations

import copy

from motionsim.errors import Refusal
from motionsim.service.workspace import Workspace

# The unit a battery power unit opens with, in round common figures: about 400 kWh of
# iron-phosphate cells behind a boost that holds the bus whatever the charge, an inverter of
# 100 kVA making 400 V three-phase, two on-board chargers sharing an AC point, a DC fast inlet
# straight onto the pack, and a 12 V supply from the bus for the unit's own fans and controller.
# A resistor on the bus takes power coming back that the cells cannot (cold, or full).
USUAL: dict = {
    "pack": {
        "chemistry": "lfp", "series": 128, "capacity": 1000, "i_discharge": 400, "i_charge": 200, "absorber": "resistor",
    },
    "output": {"v_ll": 400, "f": 50, "rated_kva": 100},
    "load": {"kw": 80, "pf": 0.8, "motor_kw": 15, "back_kw": 20, "unbalance": 100},
    "air": {"rated": 40, "hot": 50, "sink_minutes": 5},
    "cells_cold": 0,
    "inverter": {"device": "example-sic-module", "f_sw": 16e3, "rth_sink": 0.03, "rth_case_sink": 0.02},
    "boost": {
        "device": "example-sic-module", "v_bus": 800, "phases": 2, "f_sw": 50e3, "rth_sink": 0.05,
        "rth_case_sink": 0.02,
    },
    "aux": {
        "watts": 1500, "device": "example-sic-1200", "device_low": "example-mosfet-40v", "parallel_low": 8,
        "f_sw": 100e3, "rth_sink": 0.5, "rth_case_sink": 0.02, "rth_case_sink_low": 0.3,
        "sleep_w": 1.5, "battery_ah": 100,
    },
    "chargers": {
        "count": 2, "kw": 7.4, "mains_v": 230, "mains_f": 50, "inlet_kw": 14.8, "dc_fast_kw": 150,
        "device": "example-sic", "parallel_pfc": 3, "parallel_bridge": 2, "rth_sink": 0.15, "rth_case_sink": 0.3,
    },
}  # fmt: skip
# A home battery with solar, in round common figures: about 10 kWh of iron-phosphate cells
# behind a boost that holds a 700 V bus, a 5 kVA three-phase inverter on the grid, and a roof of
# fifteen 400 W modules in one string on a tracking stage of its own. The home takes 12 kWh a
# day, most of it in the evening; 2 kW of loads are kept on through an evening without the grid.
HOME: dict = {
    "application": "home_battery",
    "pack": {"chemistry": "lfp", "series": 64, "capacity": 50, "i_discharge": 60, "i_charge": 30, "absorber": "none"},
    "output": {"v_ll": 400, "f": 50, "rated_kva": 5},
    "load": {"kw": 4, "pf": 0.95, "unbalance": 0},
    "air": {"rated": 25, "hot": 40, "sink_minutes": 5},
    "cells_cold": 0,
    "inverter": {"device": "example-sic-1200", "f_sw": 16e3, "rth_sink": 1.0, "rth_case_sink": 0.3},
    "boost": {
        "device": "example-sic-1200", "v_bus": 700, "phases": 2, "f_sw": 50e3, "rth_sink": 0.3,
        "rth_case_sink": 0.3, "parallel": 2,
    },
    "aux": None,
    "chargers": None,
    "solar": {
        "module": "roof_400", "series": 15, "strings": 1, "device": "example-sic-1200", "f_sw": 50e3, "parallel": 2,
        "rth_sink": 0.3, "rth_case_sink": 0.3, "latitude": 50, "tilt": 35, "day": 172, "air": 25, "cold": -10,
        "hot": 40,
    },
    "home": {"kwh": 12, "shape": "evening"},
    "grid": {"export_kw": 5, "backup_kw": 2, "outage_from": 18, "outage_hours": 4, "reserve": 10},
}  # fmt: skip
# A solar string inverter with a battery: 10 kVA, two strings of twelve 550 W modules, about
# 15 kWh of cells, a home and a workshop taking 25 kWh a day.
STRING: dict = HOME | {
    "application": "string_inverter",
    "pack": {"chemistry": "lfp", "series": 96, "capacity": 50, "i_discharge": 80, "i_charge": 40, "absorber": "none"},
    "output": {"v_ll": 400, "f": 50, "rated_kva": 10},
    "load": {"kw": 8, "pf": 0.95, "unbalance": 0},
    "inverter": {"device": "example-sic-1200", "f_sw": 16e3, "rth_sink": 0.5, "rth_case_sink": 0.3, "parallel": 2},
    "boost": {
        "device": "example-sic-1200", "v_bus": 750, "phases": 2, "f_sw": 50e3, "rth_sink": 0.2,
        "rth_case_sink": 0.3, "parallel": 3,
    },
    "solar": HOME["solar"] | {"module": "field_550", "series": 12, "strings": 2, "parallel": 4, "rth_sink": 0.1},
    "home": {"kwh": 25, "shape": "evening"},
    "grid": {"export_kw": 10, "backup_kw": 3, "outage_from": 18, "outage_hours": 4, "reserve": 10},
}  # fmt: skip
# A portable power station: about 2 kWh of cells at 51 V, a 1.5 kVA outlet at 230 V, four 100 W
# panels in series on its solar input, and no grid: what the sun does not give comes from the pack.
PORTABLE: dict = HOME | {
    "application": "power_station",
    "pack": {"chemistry": "lfp", "series": 16, "capacity": 40, "i_discharge": 40, "i_charge": 20, "absorber": "none"},
    "output": {"v_ll": 230, "f": 50, "rated_kva": 1.5},
    "load": {"kw": 1.2, "pf": 1.0, "unbalance": 0},
    "inverter": {"device": "example-sic", "f_sw": 16e3, "rth_sink": 2.0, "rth_case_sink": 0.5},
    "boost": {
        "device": "example-sic", "v_bus": 380, "phases": 3, "f_sw": 50e3, "rth_sink": 0.5, "rth_case_sink": 0.5,
        "parallel": 4,
    },
    "solar": HOME["solar"] | {
        "module": "portable_100", "series": 4, "strings": 1, "device": "example-sic", "parallel": 1, "rth_sink": 4.0,
        "rth_case_sink": 0.5, "tilt": 30,
    },
    "home": {"kwh": 1.5, "shape": "flat"},
    "grid": None,
}  # fmt: skip
APPLICATIONS = {"unit": USUAL, "home_battery": HOME, "string_inverter": STRING, "power_station": PORTABLE}
# What a unit's file may hold: the battery power unit's sections, and what the sun adds.
SECTIONS = (*USUAL, "solar", "home", "grid")


def starting_unit(application: str = "unit") -> dict:
    """The application's unit, as a file is written: a copy, for the user to change."""
    if application not in APPLICATIONS:
        raise Refusal(f"a unit's application is one of {', '.join(APPLICATIONS)}", field="application")
    return copy.deepcopy(APPLICATIONS[application])


def _merged(data: dict) -> dict:
    """The request over the usual unit: each section given replaces the usual one's figures it
    names; a section given as null is left out of the unit (no boost, no chargers)."""
    application = str(data.get("application") or "unit")
    out = starting_unit(application)
    for key, value in data.items():
        if key not in SECTIONS:
            continue
        if value is None:
            out[key] = None
        elif isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = out[key] | {k: v for k, v in value.items() if v not in ("", None)}
        else:
            out[key] = value
    if data.get("requirements"):
        # What the product must do, written into the fields it is: none given, none moved.
        from motionsim.service.requirements import unit_with

        out = unit_with(application, out, data["requirements"])
    return out


def usual(_data: dict, _ws: Workspace) -> dict:
    """POST /api/unit/usual: the unit a battery power unit opens with."""
    return {"unit": starting_unit(str((_data or {}).get("application") or "unit"))}
