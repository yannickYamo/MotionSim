"""Where a design starts: the form the page draws, the example motor of each kind wound and
sized for the part at hand, and the loads each kind of motor usually drives."""

from __future__ import annotations

import math
from typing import Any

import yaml

from motionsim import guard
from motionsim.device.schema import Device
from motionsim.engine import Pwm
from motionsim.errors import Refusal
from motionsim.load import LOAD_TEMPLATE, PROFILE_TEMPLATE, Load, Profile
from motionsim.motor import TEMPLATES, Unreachable
from motionsim.motor.machines import ADAPTER
from motionsim.motor_class import APPLICATION_MOTORS, CLASSES, Start, class_motor, part_figures, starting_class
from motionsim.service.applications import APPLICATIONS, Point
from motionsim.service.catalogue import (
    FIELDS,
    LIMIT_AT,
    LOADS_FOR,
    LOADS_MAINS,
    MOTOR_NAMES,
    OPTIONAL,
    OPTIONAL_FOR,
    RESIZE,
    REWIND,
    STARTING,
    WORKED_AT,
)
from motionsim.service.practice import PRACTICE
from motionsim.service.requirements import asked_of, supply_scale
from motionsim.service.sowhat import said as so_what
from motionsim.service.validate import _motor, _number, point
from motionsim.service.workspace import USES, Use, Workspace
from motionsim.text import rounded, whole, written


def setup(workspace: Workspace) -> dict:
    motors = {}
    for kind, (family, label, about) in MOTOR_NAMES.items():
        values = yaml.safe_load(TEMPLATES[kind])
        motor = ADAPTER.validate_python(values)
        motors[kind] = {
            "family": family,
            "label": label,
            "about": about,
            "start": STARTING[kind],
            "values": {k: v for k, v in values.items() if k not in ("name",)},
            "fields": [
                # A figure the motor can be described without may be left empty on the page.
                {
                    "key": key,
                    "label": lab,
                    "unit": unit,
                    "help": text_,
                    "options": options,
                    "required": key not in type(motor).model_fields or type(motor).model_fields[key].is_required(),
                }
                for key, lab, unit, text_, options in FIELDS[kind]
            ],
            "fixed_scheme": motor.fixed_scheme,
            "default_pwm": motor.default_pwm.value,
            "optional": [
                {"key": key, "label": OPTIONAL[key][0], "unit": OPTIONAL[key][1], "help": OPTIONAL[key][2]}
                for key in OPTIONAL_FOR.get(kind, [])
            ],
        }
    return {
        "motors": motors,
        "pwm": [p.value for p in Pwm],
        "load": yaml.safe_load(LOAD_TEMPLATE),
        "profile": yaml.safe_load(PROFILE_TEMPLATE),
        "devices": workspace.listing(),
        # Each block's reason, by application, as a template the page fills from the design.
        "so_what": so_what(),
        # The kinds of cell and of module a power product's sources are chosen among.
        "unit_kinds": _kinds(),
        "typed": typed_form(),
        "can_read": _can_read(),
    }


def _kinds() -> dict:
    """The kinds a unit's sources are chosen among, their code fetched when the setup is asked."""
    from motionsim.service.unit.kinds import kinds

    return kinds()


def _can_read() -> bool:
    """Whether a language model is set up to read a datasheet with. Where the reader's own
    libraries are not there, as in the browser, there is none."""
    try:
        from motionsim.observe import provider
    except ImportError:
        return False
    return provider.available()


def _in_order(values: dict, example: dict) -> dict:
    """A class's motor figures in the order of its kind's example, its type the example's: the
    two axis inductances of buried magnets where the example has one inductance."""
    out: dict = {}
    for k in example:
        if k == "type":
            out[k] = example[k]
        elif k == "l" and "l" not in values:
            out |= {axis: values[axis] for axis in ("ld", "lq") if axis in values}
        elif k in values:
            out[k] = values[k]
    return out


def rewound(kind: str, values: dict, v_supply: float, v_from: float | None = None) -> dict:
    """The example motor of a kind, wound for another supply voltage. The same machine:
    same speed, torque and power, with the winding changed to suit the voltage. v_from: the
    supply the figures are for, where they are not the kind's own example's."""
    k = v_supply / (v_from or STARTING[kind]["v_dc"])
    out = {}
    for key, value in values.items():
        power = REWIND.get(key)
        out[key] = value if power is None or not isinstance(value, (int, float)) else rounded(value * k**power, 4)
    return out


def resized(values: dict, s: float) -> dict:
    """The same kind of motor, s times as large: for the same supply and speed it gives s
    times the torque on s times the current."""
    return {
        key: rounded(value * s ** RESIZE[key], 4)
        if key in RESIZE and isinstance(value, (int, float)) and not isinstance(value, bool)
        else value
        for key, value in values.items()
    }


def _sized_to(device: Device, kind: str, values: dict, start: dict) -> tuple[dict, dict]:
    """The example motor and its design point made the size that belongs with the part: its
    current limit just inside what the part is rated for, so the part can use all of the
    motor and the first verdict says something about the part. A motor that gives no limit
    is sized by its design point. One the size cannot be worked out for is left as it is."""
    try:
        motor = _motor({"type": kind, **values})
        i_peak = motor.stage(start["rpm"], start["torque"], start["v_dc"], motor.default_pwm).i_peak
    except (Refusal, Unreachable, ValueError):
        return values, start
    if not i_peak > 0:
        return values, start
    limit = guard.current_limit(motor)
    rated = device.ratings.i_nominal
    s = float(f"{(LIMIT_AT * rated / limit if limit else WORKED_AT * rated / i_peak):.2g}")
    if not 0.01 <= s <= 1000 or s == 1:
        return values, start
    return resized(values, s), {**start, "torque": rounded(start["torque"] * s, 3)}


def _example(kind: str, start: Start, base: dict, bus: float) -> tuple[dict, dict]:
    """A kind's motor for the part, wound for its supply: the typical motor of the part's
    class of drive where the kind has one there, the kind's own example where it has not."""
    if kind not in start.classes:
        return rewound(kind, base[kind]["values"], bus), {**STARTING[kind], "v_dc": bus}
    values, rated = class_motor(start.classes[kind])
    # In the order of the kind's own example, as a design file and the page set them out.
    example = base[kind]["values"]
    values = _in_order(values, example)
    return rewound(kind, values, bus, rated["v_dc"]), {**rated, "v_dc": bus, "f_sw": start.f_sw}


def suggest(data: dict, workspace: Workspace) -> dict:
    """For the device under test: the supply it suits, how each kind of motor fits it, and
    each kind's motor wound for that supply and sized to the part's current, so the first
    numbers the user sees belong with their device. The kind it starts on, and its motor,
    are those of the part's class of drive (motor_class), with the line that says why."""
    from motionsim.advise import motors_for

    device = workspace.device(data["device"])
    v_rated, positions, i_rated, technology = part_figures(device)
    bus: float
    bus, fits = motors_for(v_rated, positions, i_rated, technology)
    use = USES.get(data["device"])
    # A part of the user's own on an application they chose: the application's drive, as its
    # made-up part opens on it, on the supply such drives run from where this part stands it.
    chosen = data.get("application")
    chosen = chosen if use is None and isinstance(chosen, str) and chosen in USES else None
    fit: dict = {}
    if chosen:
        usual = suggest({"device": chosen, "requirements": data.get("requirements")}, workspace)["v_supply"]
        fit = _fit(device, bus, usual, USES[chosen].said)
        if fit["fits"]:
            # The class of drive is the application's part's, not that of a part rated far above it.
            v_rated, positions, _, technology = part_figures(workspace.device(chosen))
            bus, fits = motors_for(v_rated, positions, i_rated, technology)
        use = USES[chosen]
    asked = data.get("requirements") or None
    if use is not None and use.v_supply is not None and use.v_supply < bus:
        bus = use.v_supply
    # The cells asked of a product whose motor is the part's own: the part's supply follows them.
    if use is not None and APPLICATIONS[use.application].motor is None:
        bus = bus * supply_scale(use.application, asked_of(use.application, asked))
    start = starting_class(v_rated, bus, i_rated, technology, positions)
    base = setup(workspace)["motors"]
    motors = {}
    for kind, how in fits.items():
        values, point = _sized_to(device, kind, *_example(kind, start, base, bus))
        motors[kind] = {"fit": how.fit, "why": how.why, "values": values, "start": point}
    out: dict[str, Any] = {"v_supply": bus, "why": start.why, "motors": motors, "application": None}
    if use is None:
        return out
    out = _tried_on(use, device, start, base, out, asked)
    out["application"] = {**out["application"], **fit}
    return out


def _fit(device: Device, bus: float, usual: float, said: str) -> dict:
    """Whether a part stands the supply an application's drives run from. Where it does not,
    the drive is put on the supply the part does stand, and the user is told both."""
    if bus >= usual * 0.999:
        return {"fits": True, "misfit": None}
    v = device.ratings.v_max
    return {
        "fits": False,
        "misfit": f"{device.vendor} {device.part_number} is rated {written(v, 3)} V, which suits a supply up to {written(bus, 3)} V. "
        f"A drive for {_a(said)} runs from about {written(usual, 3)} V: the steps go on at "
        f"{written(bus, 3)} V, which is not that application's supply.",
    }


def _a(said: str) -> str:
    return f"{'an' if said[0] in 'aeiou' else 'a'} {said}"


def _starts_on(motors: dict, kind: str, values: dict, point: dict) -> None:
    """The kind a design starts on made `kind`, with these figures: the one recommended."""
    for other in motors.values():
        if other["fit"] == "recommended":
            other["fit"] = "suits"
    motors[kind] = {**motors[kind], "fit": "recommended", "values": values, "start": point}


def _tried_on(use: Use, device: Device, start: Start, base: dict, out: dict, asked: dict | None = None) -> dict:
    """A made-up part opened on its application: the motor such products have where they
    have one, on the supply they run from where that is below the part's own, or the class of
    motor the use names, sized to the part as any other is. `asked`: what the product must do
    (service/requirements.py), its load and the supply its motor is wound for following it."""
    motors, bus = out["motors"], out["v_supply"]
    ruled = next((k for k, m in motors.items() if m["fit"] == "recommended"), None)
    if use.motor is not None:
        c = CLASSES[use.motor]
        values, rated = class_motor(use.motor)
        example = base[c.kind]["values"]
        values = _in_order(values, example)
        values = rewound(c.kind, values, bus, rated["v_dc"])
        _starts_on(motors, c.kind, *_sized_to(device, c.kind, values, {**rated, "v_dc": bus, "f_sw": start.f_sw}))
    app = APPLICATIONS[use.application]
    if app.motor is not None:
        c = APPLICATION_MOTORS[app.motor]
        supply = min(c.v_dc, bus) * supply_scale(use.application, asked_of(use.application, asked))
        _, rated = class_motor(c)
        item = next(
            p
            for p in load_presets(c.kind, rated["rpm"], rated["torque"], supply, requirements=asked)
            if p["id"] == use.application
        )
        usual = item["motor"]
        point = {"v_dc": supply, **usual["point"], "f_sw": use.f_sw or start.f_sw}
        _starts_on(motors, c.kind, usual["values"], point)
        for kind, other in motors.items():
            if kind != c.kind and supply != bus:
                other["values"] = rewound(kind, other["values"], supply, bus)
            other["start"] = {**other["start"], "v_dc": supply}
        out["v_supply"] = supply
    started = next((k for k, m in motors.items() if m["fit"] == "recommended"), None)
    if started is not None and started != ruled:
        # The application's motor took the place of the one the part's class would start on:
        # the reason said is the application's, never the rule's for another kind of motor.
        why = f"this made-up part is opened on its application ({use.said}), whose drives use this kind of motor"
        motors[started] = {**motors[started], "why": why}
        out["why"] = why
    _said_for(use, motors, out)
    out["application"] = {
        "id": use.application,
        "label": app.label,
        "start": app.start,
        "supply": use.supply,
        "mains": use.mains,
        "pack": use.pack,
        # Whether its load swings within a turn (a compressor's): known before the load is sized.
        "swings": "pulsation_torque" in app.fields,
    }
    return out


def _said_for(use: Use, motors: dict, out: dict) -> None:
    """Why the motor recommended is the one: on an application, what its drives are built with,
    in the application's own words, never the rule for the part's class alone."""
    made = next((k for k, u in USES.items() if u is use), None)
    started = next((k for k, m in motors.items() if m["fit"] == "recommended"), None)
    if made not in PRACTICE or started is None:
        return
    line = PRACTICE[made].motor
    why = f"For {use.said}: {line.what}. {line.why[0].upper()}{line.why[1:]}"
    motors[started] = {**motors[started], "why": why}
    out["why"] = why


def _link(item: dict, n: float) -> str:
    """In words, how a load's speed comes from the motor's: the two must be seen to agree."""
    g = item["load"]["gear_ratio"]
    top = max(abs(sg.speed_end) for sg, _ in Profile.model_validate(item["profile"]).stretches())
    via = "directly on the motor shaft" if g == 1 else f"through a {g:g}:1 gear"

    def say(v: float) -> str:
        return whole(v) if abs(v) >= 100 else f"{written(v, 3)}"

    link = (
        f"Driven {via}: the load's top speed of {say(top)} rpm is {say(top * g)} rpm at the motor, "
        f"against your design speed of {say(n)} rpm."
    )
    vehicle = item["load"].get("vehicle")
    if vehicle:
        link += f" That is {written(top * math.pi / 30 * vehicle['wheel_radius'] * 3.6, 3)} km/h on the road."
    return link


def _usual_motor(key: str, load: dict, profile: dict, v_dc: float | None) -> dict:
    """The motor such products have, wound for the supply in use, and the point it is judged
    at: the top speed of the duty, with the torque the load asks there held steady."""
    c = APPLICATION_MOTORS[key]
    values, _ = class_motor(c)
    example = yaml.safe_load(TEMPLATES[c.kind])
    ordered = {"type": c.kind, **_in_order(values, example)}
    bus = v_dc or c.v_dc
    worked = Load.model_validate(load)
    top = max((sg.speed_end for sg, _ in Profile.model_validate(profile).stretches()), key=abs)
    _, torque = worked.at_motor(top * math.pi / 30, 0.0, math.pi)  # the turn's mean place
    return {
        "kind": c.kind,
        "v_dc": bus,
        "own_v_dc": c.v_dc,
        "values": rewound(c.kind, ordered, bus, c.v_dc),
        "point": {"rpm": rounded(top * worked.gear_ratio, 4), "torque": rounded(abs(torque), 3)},
    }


def _runs(given: dict, load: dict, profile: dict, v_dc: float) -> dict:
    """Whether the motor in the design can run this duty from this supply: at its heaviest,
    its fastest and its most powerful instants, within the motor's reach and its current
    limit. The words say what stops it."""
    from motionsim.load import sample

    try:
        motor = _motor(given)
    except Refusal:
        return {"ok": True, "why": ""}
    instants = sample(Load.model_validate(load), Profile.model_validate(profile), 6)
    hardest = {
        max(instants, key=lambda x: abs(x.motor_torque)),
        max(instants, key=lambda x: abs(x.motor_rpm)),
        max(instants, key=lambda x: abs(x.motor_rpm * x.motor_torque)),
    }
    limit = guard.current_limit(motor)
    for x in sorted(hardest, key=lambda x: x.time):
        torque = max((abs(t) for t in x.torques or ()), default=abs(x.motor_torque)) * (
            1 if x.motor_torque >= 0 else -1
        )
        at = f"{whole(x.motor_rpm)} rpm and {written(abs(torque), 3)} N·m"
        try:
            i_peak = motor.stage(x.motor_rpm, torque, v_dc, motor.default_pwm).i_peak
        except (Unreachable, ValueError):
            return {"ok": False, "why": f"this motor cannot reach {at} from {written(v_dc, 3)} V"}
        if limit is not None and i_peak > limit * 1.001:
            return {
                "ok": False,
                "why": f"{at} asks {written(i_peak, 3)} A of this motor, past its limit of {written(limit, 3)} A",
            }
    return {"ok": True, "why": ""}


def load_presets(
    kind: str,
    rpm: float,
    torque: float,
    v_dc: float | None = None,
    motor: dict | None = None,
    requirements: dict | None = None,
) -> list[dict]:
    """The applications a motor of this kind is usually in, each with its load and its duty.

    An application whose products have a size of their own comes with its own figures and
    the motor such products have; given the motor in the design, it says whether that one
    can run it. The rest are sized from the design point so that they ask the motor for
    about what the user said the motor can give: the speed is reached, and the torque
    stays within the design torque.

    `requirements`: what the product must do, as `{"<application>.<id>": value}`; each
    application takes its own, and one given none is built as it always was.
    """
    w = max(abs(rpm), 1.0) * math.pi / 30  # rad/s at the motor
    t = max(abs(torque), 1e-6)
    at = Point(rpm=rpm, w=w, t=t, n=max(abs(rpm), 1.0), rotor=rounded(0.05 * t * 0.1 / w))
    mains = v_dc is not None and v_dc >= 150
    order = (LOADS_MAINS if mains else {}).get(kind) or LOADS_FOR.get(kind, ["conveyor"])
    out = []
    for key in order:
        app = APPLICATIONS[key]
        asked = asked_of(key, requirements)
        load, motion = app.build(at, asked) if asked else app.build(at)
        profile = {"start_angle_deg": 0, **motion}
        item: dict[str, Any] = {
            "id": key,
            "label": app.label,
            "about": app.about,
            "load": load,
            "fields": list(app.fields),
            "segments": motion.get("segments", []),
            "phases": motion.get("phases"),
            "start_angle_deg": 0,
            "profile": profile,
            "start": app.start,
            "usage": {"per_year": app.usage.per_year, "unit": app.usage.unit, "said": app.usage.said},
            **({"c_link": app.c_link} if app.c_link is not None else {}),
            **({"trip_short": True} if app.trip_short else {}),
            "why": list(app.why),
            "duration": Profile.model_validate(profile).duration,
            "motor": None,
            "runs": None,
        }
        if app.motor is not None:
            item["motor"] = _usual_motor(app.motor, load, profile, v_dc)
            if motor is not None and v_dc is not None:
                item["runs"] = _runs({"type": kind, **motor}, load, profile, v_dc)
        item["link"] = _link({**item, "profile": profile}, at.n)
        out.append(item)
    return out


def loads(data: dict) -> dict:
    """The loads a kind of motor usually drives, sized to a design point."""
    kind = data.get("kind", "pmsm")
    if not isinstance(kind, str) or kind not in MOTOR_NAMES:
        raise Refusal("there is no kind of motor of that name", f"one of {', '.join(MOTOR_NAMES)}", "kind")
    rpm, torque = point(data)
    v_dc = data.get("v_dc")
    supply = None if v_dc in ("", None) else _number(v_dc, "supply voltage", low=1, high=2000, field="v_dc")
    motor = data.get("motor")
    given = {k: v for k, v in motor.items() if k != "type"} if isinstance(motor, dict) else None
    asked = data.get("requirements") or None
    return {"loads": load_presets(kind, rpm, torque, supply, given, asked)}


def typed_form() -> dict:
    """The forms for a part typed in from its datasheet, as the page draws them: a field-effect
    transistor's and an IGBT's. `main` marks the boxes shown with the required ones: those, and
    the optional ones a stated rule fills when they are left empty."""
    from motionsim.fit.taken import DEFAULTED
    from motionsim.fit.typed import _BOUNDS as FET_BOUNDS
    from motionsim.fit.typed import FIGURES, OUTLINES, TECHNOLOGIES
    from motionsim.fit.typed_igbt import _BOUNDS as IGBT_BOUNDS
    from motionsim.fit.typed_igbt import IGBT_FIGURES, MAIN, TECHNOLOGY, TOPOLOGIES

    def fields(table, main, bounds) -> list[dict]:
        # The range each figure is held to goes with it, so the page says every box outside
        # its range in one press, as the engine would one at a time.
        return [
            {
                "key": key,
                "label": label,
                "unit": unit,
                "required": required,
                "help": text_,
                "main": required or key in main,
                **({"low": bounds[key][0], "high": bounds[key][1]} if key in bounds else {}),
            }
            for key, label, unit, _, required, text_ in table
        ]

    return {
        "technologies": list(TECHNOLOGIES),
        "outlines": list(OUTLINES),
        "fields": fields(FIGURES, DEFAULTED, FET_BOUNDS),
        "igbt": {
            "technology": TECHNOLOGY,
            "topologies": list(TOPOLOGIES),
            "fields": fields(IGBT_FIGURES, MAIN, IGBT_BOUNDS),
        },
    }
