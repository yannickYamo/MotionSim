"""What is read from the page's state: the request the page sends the engine (`request`,
`motion_request`, as in state.ts), the design file `motionsim design run` takes (`design_of`)
and the design the control lab simulates (`lab_body`), with its key."""

from __future__ import annotations

from typing import Any

from motionsim.app.page.figures import number
from motionsim.app.page.js import js_stringify
from motionsim.app.page.state import LINK_PARTS, lead_of


def link_request(state: dict) -> dict:
    """The DC link's parts as the engine takes them (`linkRequest` in state.ts): each part the
    user set on or off, and each figure given."""
    link = state.get("link") or {}
    out: dict[str, Any] = {k: link[k] == "on" for k in LINK_PARTS if link.get(k) in ("on", "off")}
    for key in ("precharge_time", "contactor_a", "fuse_a"):
        value = number(link.get(key))
        if value is not None:
            out[key] = value
    return out


def request(state: dict) -> dict:
    """The request the engine expects, in SI units (`request` in state.ts)."""
    c = state["conditions"]
    motor = {k: v for k, v in state["motors"][state["kind"]].items() if v != ""}
    return {
        "motor": {"type": state["kind"], **motor, "t_motor": number(c.get("t_motor"))},
        "conditions": {
            "v_dc": c["v_dc"],
            "rpm": c["rpm"],
            "torque": c["torque"],
            "f_sw": c["f_khz"] * 1000,
            "t_sink": c["t_sink"],
            "pwm": c.get("pwm") or None,
            "v_drive": number(c.get("v_drive")),
            "rg_on": number(c.get("rg_on")),
            "rg_off": number(c.get("rg_off")),
            "v_drive_off": number(c.get("v_drive_off")),
            "t_dead": number(c.get("t_dead_ns"), 1e-9),
            "l_loop": number(c.get("l_loop_nh"), 1e-9),
            "t_min_pulse": number(c.get("t_min_ns"), 1e-9) or 0,
            "parallel": number(c.get("parallel")) or 1,
            "edge_limit": c.get("edge_limit", "cable"),
            "cooling": c.get("cooling", "held"),
            "t_ambient": c.get("t_ambient", 40),
            "rth_sink": number(c.get("rth_sink")),
            "rth_ja": number(c.get("rth_ja")),
            "board_area": number(c.get("board_area")),
            "copper": number(c.get("copper")),
            "copper_ref": number(c.get("copper_ref")),
            "interface": c.get("interface") or None,
            "rth_case_sink": number(c.get("rth_case_sink")),
            "sized": c.get("sized") or None,
            "sized_earlier": None,
        },
        "supply": state.get("supply", "one-way"),
    }


def _turning(l: dict) -> dict:
    out: dict = {}
    if _f(l.get("tumble_mass")) and _f(l.get("tumble_radius")):
        out["tumble"] = {"mass": l["tumble_mass"], "radius": l["tumble_radius"]}
    if _f(l.get("pulsation_torque")):
        out["pulsation"] = {"torque": l["pulsation_torque"], "per_turn": 1}
    if _f(l.get("breakaway_torque")) and _f(l.get("breakaway_rpm")):
        out["breakaway"] = {"torque": l["breakaway_torque"], "rpm": l["breakaway_rpm"]}
    return out


def _f(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def motion_request(state: dict) -> dict:
    """The load and its motion (`motionRequest` in state.ts)."""
    l = state["load"]
    load = {
        k: l.get(k, 0)
        for k in (
            "gear_ratio",
            "gear_efficiency",
            "motor_inertia",
            "inertia",
            "friction_coulomb",
            "friction_viscous",
            "constant_torque",
            "fan_coefficient",
        )
    }
    if _f(l.get("mass")) and _f(l.get("arm")):
        load["gravity"] = {"mass": l["mass"], "arm": l["arm"]}
    if _f(l.get("v_mass")) and _f(l.get("wheel_radius")):
        load["vehicle"] = {k: l.get(k, 0) for k in ("rolling_resistance", "drag_area", "slope_percent")} | {
            "mass": l["v_mass"],
            "wheel_radius": l["wheel_radius"],
        }
    load |= _turning(l)
    angle = l.get("start_angle_deg", 0)
    phases = state.get("phases")
    profile = (
        {"start_angle_deg": angle, "phases": phases}
        if phases
        else {"start_angle_deg": angle, "segments": state.get("segments") or []}
    )
    sink = state.get("sink") or {}
    mission = state.get("mission")
    return {
        "load": load,
        "profile": profile,
        "mission": {k: mission[k] for k in ("time", "rpm", "torque")} if mission else None,
        "heatsink": {
            "rth": number(sink.get("rth")),
            "capacity": number(sink.get("capacity")),
            "t_ambient": number(sink.get("t_ambient"))
            if number(sink.get("t_ambient")) is not None
            else state["conditions"]["t_sink"],
        },
        "c_link": number(sink.get("c_link_uf"), 1e-6),
        "precharge": number(sink.get("precharge")),
        "start": dict(state.get("start") or {}),
        "repeats": sink.get("repeats", 1),
    }


def _given(record: dict) -> dict:
    return {k: v for k, v in record.items() if v is not None and v != ""}


def design_of(state: dict) -> dict:
    """The design file for the page as it stands (`designFile` in designfile.ts), as the dict
    `motionsim.design.run` takes: the device the design starts from named first."""
    req, motion = request(state), motion_request(state)
    lead = lead_of(state)
    devices = list(dict.fromkeys([*([lead] if lead else []), *state.get("devices", [])]))
    design: dict[str, Any] = {
        "devices": devices,
        "motor": _given(req["motor"]),
        "conditions": _given(req["conditions"]),
        "supply": req["supply"],
        "load": motion["load"],
        "profile": motion["profile"],
        "start": _given(motion["start"]),
        "repeats": motion["repeats"],
    }
    heatsink = _given(motion["heatsink"])
    if heatsink.get("rth") is not None:
        design["heatsink"] = heatsink
    if motion["c_link"] is not None:
        design["c_link"] = motion["c_link"]
    link = link_request(state)
    if link:
        design["link"] = link
    if state.get("focus") in devices:
        design["follow"] = state["focus"]
    assumed = assumed_names(state)
    if assumed:
        design["assumed"] = assumed
    return design


def assumed_names(state: dict) -> list[str]:
    """What of the drive is still the page's own (`assumedNames` in drive.ts): the motor until
    its kind is chosen or a figure of it typed, the load until it is touched, used or a mission
    is brought."""
    motor = bool(state.get("kindPicked")) or any(state.get("motorOwn", {}).values())
    load = bool(state.get("loadTouched")) or bool(state.get("mission"))
    return [name for name, own in (("motor", motor), ("load", load)) if not own]


def lab_body(state: dict) -> dict:
    """The design as the lab simulates it (`designOfPage` in control/entry.ts)."""
    devices = state.get("devices") or []
    focus = state.get("focus") if state.get("focus") in devices else None
    body = {
        **request(state),
        "device": focus or lead_of(state),
        "load": motion_request(state)["load"],
    }
    if state.get("loadPicked"):
        body["application"] = state["loadPicked"]
    return body


def lab_key(state: dict) -> str:
    return js_stringify(lab_body(state))
