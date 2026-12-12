"""Writing the page's state as the page does: a figure set as a box sets it, the user's own
from then on; the starting point that follows the part (`settle`, as in follow.ts); and an
application's load made the load of step 4."""

from __future__ import annotations

import copy
import math
from typing import Any

from motionsim.app.page.figures import FIELDS, NUM, POINT_KEYS, WHOLE, WORD, number
from motionsim.app.page.js import _js_number
from motionsim.errors import Refusal


def _at(state: dict, path: str) -> tuple[dict, str]:
    *head, last = path.split(".")
    node = state
    for key in head:
        node = node.setdefault(key, {})
    return node, last


def get_field(state: dict, path: str) -> Any:
    node: Any = state
    for key in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _checked(name: str, spec: dict, value: Any, setup: dict) -> Any:
    """A value for a figure, as the state holds it, or the refusal of one it cannot be."""
    label = spec["label"]
    unit = f" {spec['unit']}" if spec.get("unit") else ""
    if spec["is"] in (NUM, WHOLE):
        if isinstance(value, str):
            value = number(value)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise Refusal(f"{label} is a number{unit}", f"give {name} as a number", name)
        if spec["is"] == WHOLE and not float(value).is_integer():
            raise Refusal(f"{label} is a whole number", f"give {name} as a whole number", name)
        low, high = spec.get("low"), spec.get("high")
        if (low is not None and value < low) or (high is not None and value > high):
            raise Refusal(
                f"{label} of {value:g}{unit} is outside what the page takes ({low:g} to {high:g}{unit})",
                f"give {name} between {low:g} and {high:g}",
                name,
            )
        return int(value) if spec["is"] == WHOLE else value
    if spec["is"] == WORD:
        choices = spec.get("choices") or (list(setup["motors"]) if name == "kind" else [])
        if value not in choices:
            raise Refusal(
                f"{label} is one of {', '.join(repr(c) for c in choices)}",
                f"give {name} as one of them",
                name,
            )
        return value
    # TEXT: a figure kept as typed, empty for "not given".
    if value is None or value == "":
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise Refusal(f"{label} is a figure{unit}, or empty", f"give {name} as a number, or an empty string", name)
    if name == "pwm":
        offered = [p.get("id", p) if isinstance(p, dict) else p for p in setup.get("pwm", [])]
        if offered and value not in offered:
            raise Refusal(f"the modulation is one of {', '.join(map(str, offered))}", "give pwm as one of them", name)
        return value
    if isinstance(value, str) and number(value) is None:
        raise Refusal(f"{label} is a figure{unit}: {value!r} is not one", f"give {name} as a number", name)
    return _js_number(value) if isinstance(value, (int, float)) else value.strip()


def set_fields(state: dict, fields: dict, setup: dict) -> list[str]:
    """Set figures of the design as the page's boxes set them, each the user's own from then
    on. Returns the paths set. Raises a Refusal, naming the field, for one that cannot be."""
    if not isinstance(fields, dict) or not fields:
        raise Refusal("no figures were given", 'give fields as {"v_dc": 60, "rpm": 3000, ...}', "fields")
    staged = copy.deepcopy(state)
    set_paths: list[str] = []
    for name, value in fields.items():
        if name == "f_sw":  # in hertz, as the engine and the design file name it
            name, value = "f_khz", (value / 1000 if isinstance(value, (int, float)) else value)
        if name == "segments":
            staged["segments"] = _segments(value)
            staged["phases"] = None
            staged["mission"] = None
            set_paths.append("segments")
            continue
        if name.startswith("motor."):
            set_paths.append(_set_motor(staged, name.removeprefix("motor."), value, setup))
            continue
        spec = FIELDS.get(name)
        if spec is None:
            known = ", ".join(sorted(k for k in FIELDS if "." not in k))
            raise Refusal(
                f"the design has no figure called {name}",
                f"one of {known}; motor.<figure> for the motor (list_parts shows them); load.<figure>; "
                "sink.<figure>; start.<figure>; segments",
                name,
            )
        checked = _checked(name, spec, value, setup)
        node, last = _at(staged, spec["path"])
        node[last] = checked
        set_paths.append(spec["path"])
        _own(staged, name, spec["path"], checked)
    state.clear()
    state.update(staged)
    return set_paths


def _own(state: dict, name: str, path: str, value: Any) -> None:
    """A figure set is the user's own: the starting point that follows the part leaves it be."""
    key = path.split(".")[-1]
    if path.startswith("conditions.") and key in POINT_KEYS:
        state.setdefault("pointOf", {}).setdefault(state["kind"], {})[key] = value
    if name == "supply":
        state["supplyOwn"] = True
    if name == "kind":
        state["kindPicked"] = True
        point = state.get("pointOf", {}).get(value, {})
        state["conditions"].update(point)
    if path.startswith("load."):
        state["loadTouched"] = True
        if key == "inertia":
            state["inertiaOwn"] = True
    c = state["conditions"]
    if path.startswith("conditions.") and c.get("sized") == key:
        c["sized"], c["sizedFor"] = "", ""


def _set_motor(state: dict, key: str, value: Any, setup: dict) -> str:
    kind = state["kind"]
    spec = setup["motors"][kind]
    fields = {f["key"]: f for f in [*spec.get("fields", []), *(spec.get("optional") or [])]}
    if key not in fields:
        raise Refusal(
            f"a {spec.get('label', kind)} motor has no figure called {key}",
            f"one of {', '.join(fields)}",
            f"motor.{key}",
        )
    field = fields[key]
    if field.get("options"):
        if value not in field["options"]:
            raise Refusal(
                f"{field['label']} is one of {', '.join(field['options'])}",
                "give it as one of them",
                f"motor.{key}",
            )
    elif value == "" and not field.get("required"):
        value = ""
    else:
        value = number(value) if isinstance(value, str) else value
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            unit = f" {field['unit']}" if field.get("unit") else ""
            raise Refusal(f"{field['label']} is a number{unit}", f"give motor.{key} as a number", f"motor.{key}")
    state["motors"].setdefault(kind, {})[key] = value
    own = state.setdefault("motorOwn", {}).setdefault(kind, [])
    if key not in own:
        own.append(key)
    return f"motors.{kind}.{key}"


def _segments(value: Any) -> list[dict]:
    if not isinstance(value, list) or not value:
        raise Refusal(
            "the motion is a list of stretches",
            'give segments as [{"duration": s, "speed_start": rpm, "speed_end": rpm}, ...] at the load',
            "segments",
        )
    out = []
    for k, s in enumerate(value):
        if not isinstance(s, dict):
            raise Refusal(
                f"stretch {k + 1} of the motion is not an object", "give each with duration and speeds", "segments"
            )
        seg = {}
        for key in ("duration", "speed_start", "speed_end"):
            v = s.get(key)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise Refusal(
                    f"stretch {k + 1} of the motion needs {key} as a number", "give it", f"segments.{k}.{key}"
                )
            seg[key] = v
        if seg["duration"] <= 0:
            raise Refusal(
                f"stretch {k + 1} of the motion lasts no time",
                "give a duration above nought, in s",
                f"segments.{k}.duration",
            )
        out.append(seg)
    return out


def settle(state: dict, setup: dict, suggest: dict | None) -> list[dict]:
    """Every figure the user has not typed put where the device under test starts it (`settle`
    in follow.ts). Returns what moved."""
    changes: list[dict] = []
    if not state.get("kindPicked") and suggest:
        recommended = next(
            (k for k, m in suggest["motors"].items() if k in setup["motors"] and m["fit"] == "recommended"), None
        )
        if recommended and recommended != state["kind"]:
            changes.append({"path": "kind", "from": state["kind"], "to": recommended})
            state["kind"] = recommended
    supply = ((suggest or {}).get("application") or {}).get("supply")
    if supply and not state.get("supplyOwn") and state.get("supply") != supply:
        changes.append({"path": "supply", "from": state["supply"], "to": supply})
        state["supply"] = supply
    for kind, spec in setup["motors"].items():
        example = {**spec["values"], **(((suggest or {}).get("motors") or {}).get(kind, {}).get("values") or {})}
        own = set((state.get("motorOwn") or {}).get(kind, []))
        now = state["motors"].setdefault(kind, {})
        for key, value in example.items():
            if key == "type" or key in own or now.get(key) == value:
                continue
            if kind == state["kind"]:
                changes.append({"path": f"motors.{kind}.{key}", "from": now.get(key, ""), "to": value})
            now[key] = value
    kind = state["kind"]
    start = (((suggest or {}).get("motors") or {}).get(kind) or {}).get("start") or setup["motors"][kind]["start"]
    point = {
        "v_dc": start["v_dc"],
        "rpm": start["rpm"],
        "torque": start["torque"],
        "f_khz": start["f_sw"] / 1000,
        "pwm": "",
    }
    point |= (state.get("pointOf") or {}).get(kind, {})
    for key in POINT_KEYS:
        if state["conditions"].get(key) != point[key]:
            changes.append({"path": f"conditions.{key}", "from": state["conditions"].get(key), "to": point[key]})
            state["conditions"][key] = point[key]
    return changes


def apply_preset(state: dict, preset: dict) -> None:
    """Make an application's load the load of step 4 (`applyPreset` in engine/loads.ts, as a
    pick from the list makes it)."""
    l = preset["load"]
    gravity, vehicle = l.get("gravity") or {}, l.get("vehicle") or {}
    tumble, pulse, brk = l.get("tumble") or {}, l.get("pulsation") or {}, l.get("breakaway") or {}
    state["load"] = {
        "gear_ratio": l.get("gear_ratio", 1),
        "gear_efficiency": l.get("gear_efficiency", 1),
        "motor_inertia": l.get("motor_inertia", 0),
        "inertia": l.get("inertia", 0),
        "friction_coulomb": l.get("friction_coulomb", 0),
        "friction_viscous": l.get("friction_viscous", 0),
        "mass": gravity.get("mass", 0),
        "arm": gravity.get("arm", 0),
        "start_angle_deg": preset.get("start_angle_deg", 0),
        "constant_torque": l.get("constant_torque", 0),
        "fan_coefficient": l.get("fan_coefficient", 0),
        "v_mass": vehicle.get("mass", 0),
        "wheel_radius": vehicle.get("wheel_radius", 0),
        "rolling_resistance": vehicle.get("rolling_resistance", 0),
        "drag_area": vehicle.get("drag_area", 0),
        "slope_percent": vehicle.get("slope_percent", 0),
        "tumble_mass": tumble.get("mass", 0),
        "tumble_radius": tumble.get("radius", 0),
        "pulsation_torque": pulse.get("torque", 0),
        "breakaway_torque": brk.get("torque", 0),
        "breakaway_rpm": brk.get("rpm", 0),
    }
    phases = preset.get("phases") or None
    if phases:
        state["phases"] = copy.deepcopy(phases)
        state["segments"] = [dict(s) for p in phases for _ in range(p.get("repeat", 1)) for s in p["segments"]]
    else:
        state["phases"] = None
        state["segments"] = [dict(s) for s in preset.get("segments", [])]
    state["inertiaOwn"] = False
    state["loadKind"] = preset["id"]
    state["loadPicked"] = preset["id"]
    state["loadTouched"] = False
    state["mission"] = None
    if state["kind"] in ("pmsm", "bldc", "synrm") and preset.get("start"):
        state["start"]["method"] = preset["start"]
    state["loadSet"] = [x for x in state.get("loadSet", []) if x.get("id") != preset["id"]]
