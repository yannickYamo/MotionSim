"""The page's state itself (`State` in web/src/state.ts): the state of a first visit, what of it
the session shares, which of its figures move as one, and the design said in a few lines."""

from __future__ import annotations

# The panels of the page, in walk order (web/src/steps.ts), and the walk they are numbered in.
APPLICATION, PATH, DEVICE, MOTOR, SUPPLY, LOAD, RESULTS = range(7)
WALK = 2
STEP_NAMES = ("Application", "Power path", "Parts", "Motor", "Supply and point", "Load", "Results")

LINK_PARTS = ("precharge", "contactor", "fuse", "sensing")

# -- the state as the page makes it ------------------------------------------------------------


# Where the user is on the page, and how they look at it: each tab's own, never in the shared
# session, so that neither the agent nor another tab moves the user's view (web/src/session/sync.ts).
VIEW = ("walk", "step", "reached", "visited", "tab", "metric", "mapAt", "pwmPeriods", "compare", "focus", "focusPicked")


def content(state: dict) -> dict:
    """The design without the page's view of it: what the session shares."""
    return {k: v for k, v in state.items() if k not in VIEW}


# Figures of the design that only make sense together: each set moves as one in every merge,
# the page's (web/src/session/units.ts, the same list) and the session's rebase of a stale
# write (session.py). Never the parts on the page from one version and the parts ticked from
# another: that leaves a part on the page that is not ticked, and nothing to go on with.
UNITS: tuple[tuple[str, ...], ...] = (
    ("devices", "added", "lead"),
    ("typed", "typedOf"),
    ("kind", "kindPicked", "motors", "motorOwn"),
    ("supply", "supplyOwn"),
    (
        "load",
        "loadKind",
        "loadPicked",
        "loadUsual",
        "loadTouched",
        "loadTouchedBefore",
        "inertiaOwn",
        "segments",
        "phases",
        "mission",
    ),
    ("conditions.cooling", "conditions.rth_sink", "conditions.board_area", "conditions.sized", "conditions.sizedFor"),
    ("unit", "unitOwn"),
)


def parts_held(state: dict) -> bool:
    """A part on the page is always under test (`partsHeld` in state.ts): with parts on the page
    and none ticked, the one the design started from is ticked, else the first brought. Mends
    the state where it was so; returns whether it did."""
    added = state.get("added") or []
    if state.get("devices") or not added:
        return False
    pick = state["lead"] if state.get("lead") in added else added[0]
    state["devices"], state["lead"] = [pick], pick
    return True


def _first_conditions(start: dict) -> dict:
    """The supply, the design point and the cooling of a first visit: the motor's own starting
    point, and every optional box empty."""
    return {
        "v_dc": start["v_dc"],
        "rpm": start["rpm"],
        "torque": start["torque"],
        "f_khz": start["f_sw"] / 1000,
        "t_sink": 60,
        "pwm": "",
        **dict.fromkeys(
            ("v_drive", "rg_on", "rg_off", "v_drive_off", "t_dead_ns", "l_loop_nh", "t_motor", "t_min_ns"),
            "",
        ),
        "parallel": 1,
        "cooling": "held",
        "t_ambient": 40,
        **dict.fromkeys(("rth_sink", "rth_ja", "board_area", "copper", "copper_ref", "interface"), ""),
        "rth_case_sink": "",
        "sized": "",
        "sizedFor": "",
        "edge_limit": "cable",
    }


def _first_load(setup: dict) -> dict:
    """The load of a first visit: the setup's own, and nothing of a fan, a vehicle or a drum."""
    load = setup["load"]
    gravity = load.get("gravity") or {}
    zero_keys = (
        "constant_torque",
        "fan_coefficient",
        "v_mass",
        "wheel_radius",
        "rolling_resistance",
        "drag_area",
        "slope_percent",
        "tumble_mass",
        "tumble_radius",
        "pulsation_torque",
        "breakaway_torque",
        "breakaway_rpm",
    )
    return {
        "gear_ratio": load.get("gear_ratio", 1),
        "gear_efficiency": load.get("gear_efficiency", 1),
        "motor_inertia": load.get("motor_inertia", 0),
        "inertia": load.get("inertia", 0),
        "friction_coulomb": load.get("friction_coulomb", 0),
        "friction_viscous": load.get("friction_viscous", 0),
        "mass": gravity.get("mass", 0),
        "arm": gravity.get("arm", 0),
        "start_angle_deg": setup["profile"].get("start_angle_deg", 0),
        **dict.fromkeys(zero_keys, 0),
    }


def initial(setup: dict) -> dict:
    """The state of a first visit (`initial` in state.ts)."""
    kind = "pmsm"
    start = setup["motors"][kind]["start"]
    return {
        "walk": WALK,
        "step": APPLICATION,
        "reached": APPLICATION,
        "visited": [APPLICATION],
        "kind": kind,
        "motors": {k: dict(m["values"]) for k, m in setup["motors"].items()},
        "motorEntry": {},
        "conditions": _first_conditions(start),
        "typed": {},
        "typedOf": {},
        "mission": None,
        "supply": "one-way",
        "load": _first_load(setup),
        "loadKind": "",
        "compare": "devices",
        "motorSet": [],
        "sweep": {"key": "f_khz", "values": ""},
        "loadSet": [],
        "pwmPeriods": 5,
        "mapAt": "",
        "loadTouched": False,
        "inertiaOwn": False,
        "loadTouchedBefore": False,
        "segments": [dict(s) for s in setup["profile"]["segments"]],
        "phases": None,
        "sink": {"rth": "", "capacity": "", "t_ambient": "", "c_link_uf": "", "precharge": "", "repeats": 1},
        "start": {"method": "sensor", "current": "", "align_time": "", "handover_rpm": "", "flux_time": ""},
        "devices": [],
        "lead": "",
        "added": [],
        "kindPicked": False,
        "supplyOwn": False,
        "motorOwn": {},
        "pointOf": {},
        "loadPicked": "",
        "focus": None,
        "focusPicked": False,
        "tab": "proposal",
        "metric": "loss",
        "map": {"rpm_max": "", "torque_max": ""},
        "event": {"l_cs_nh": "", "l_g_nh": "", "v_off": "", "layout": "", "layout_name": ""},
        "link": {**dict.fromkeys(LINK_PARTS, ""), "precharge_time": "", "contactor_a": "", "fuse_a": ""},
        # The parts brought for a stage other than the drive's inverter, by stage (web/src/stageparts.ts).
        "stageOwn": {},
        # The battery power unit, where it is the application: its file (service/unit.py), else none.
        "unit": None,
        "unitOwn": False,
    }


def lead_of(state: dict) -> str:
    """The device the design starts from (`underTest` in store.ts)."""
    devices = state.get("devices") or []
    if state.get("lead") and state["lead"] in devices:
        return state["lead"]
    return devices[0] if devices else ""


def summary(state: dict | None, setup: dict) -> dict:
    """The design in a few lines, with units: what get_session says of it."""
    if not state:
        return {"state": "empty", "said": "Nothing is set up yet: choose a part (list_parts, then choose_part)."}
    if isinstance(state.get("unit"), dict):
        return _unit_summary(state)
    c = state["conditions"]
    kind = state["kind"]
    motor = {k: v for k, v in state["motors"].get(kind, {}).items() if k != "type" and v != ""}
    names = {d["id"]: d["name"] for d in setup.get("devices", [])}
    lead = lead_of(state)
    return {
        "parts": [{"id": d, "name": names.get(d, d), "leads": d == lead} for d in state.get("devices", [])],
        "motor": {"kind": kind, "label": setup["motors"][kind].get("label", kind), **motor},
        "supply": state.get("supply"),
        "point": {
            "v_dc_V": c["v_dc"],
            "rpm": c["rpm"],
            "torque_Nm": c["torque"],
            "f_sw_kHz": c["f_khz"],
            "pwm": c.get("pwm") or "the motor's usual",
        },
        "cooling": {
            "kind": c.get("cooling"),
            "t_sink_C": c.get("t_sink"),
            "t_ambient_C": c.get("t_ambient"),
            **{k: c[k] for k in ("rth_sink", "rth_ja", "board_area") if c.get(k) not in ("", None)},
        },
        "parallel": c.get("parallel", 1),
        "load": state.get("loadPicked") or state.get("loadKind") or "the page's own",
        "motion": f"{len(state.get('segments') or [])} stretches"
        if not state.get("phases")
        else f"{len(state['phases'])} phases",
    }


def _unit_summary(state: dict) -> dict:
    """The battery power unit where it is the application: its headline figures and its stages,
    as the page draws them. Its answer is the page's answer step, or `motionsim unit run`."""
    u = state["unit"]
    p, o, ld = u.get("pack") or {}, u.get("output") or {}, u.get("load") or {}
    boost, aux, ch = u.get("boost"), u.get("aux"), u.get("chargers")
    stages = ["battery", *(["boost"] if boost else []), "AC inverter", "AC loads"]
    taps = [*(["chargers"] if ch else []), *(["12 V supply"] if aux else [])]
    taps += ["bus resistor"] if p.get("absorber") == "resistor" else []
    return {
        "application": "battery power unit",
        "example": not state.get("unitOwn"),
        "load": {"kW": ld.get("kw"), "power_factor": ld.get("pf")},
        "output": {"V_line_to_line": o.get("v_ll"), "Hz": o.get("f"), "kVA": o.get("rated_kva")},
        "pack": {"cells": p.get("chemistry"), "in_series": p.get("series"), "Ah": p.get("capacity")},
        "bus_V": boost.get("v_bus") if isinstance(boost, dict) else "the pack's own (no boost)",
        "air_C": {"rated": (u.get("air") or {}).get("rated"), "hottest": (u.get("air") or {}).get("hot")},
        "stages": stages,
        "taps": taps,
        "said": "The answer is worked out on the page's answer step, or with motionsim unit run.",
    }
