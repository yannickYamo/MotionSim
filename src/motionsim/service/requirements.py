"""What each application must do, in the product's own words: three to five requirements an
application, each proposed for its class with its unit, its bounds and one line of why.

A drive's requirements move the figures its load's builder has always had
(service/applications.py) and, for the supply it runs from (cells, mains), the supply its usual
motor is wound for. A unit's are fields of its unit file, read from it and written into it.
A requirement left out is the figure as it was: nothing moves for a design asked nothing.

Requests carry them flat, as `{"<application>.<requirement>": value}`, so that a page holding
several applications' requirements sends them all and each builder takes its own.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable
from dataclasses import dataclass

from motionsim.errors import Refusal
from motionsim.pack import CHEMISTRIES
from motionsim.service.applications import (
    APPLICATIONS,
    Asked,
    Point,
    drone_weight,
    joint_proposed,
    point_of,
    tool_proposed,
    vacuum_power,
    vehicle_proposed,
)
from motionsim.text import written


@dataclass(frozen=True)
class Need:
    """One requirement: its id within its application, its words, its unit and bounds, and why
    it is proposed as it is."""

    id: str
    label: str
    unit: str
    low: float
    high: float
    why: str
    # The supply the drive runs from follows it: V, the proposal's supply times value over proposal.
    supply: bool = False
    # A unit's: the file's section and field it is, and the file's figure for one of its unit
    # (kWh of a pack per Ah, kWp of a roof per module), where it is not the field itself.
    section: str = ""
    key: str = ""
    per: Callable[[dict], float] | None = None
    whole: bool = False  # the field is a count: written whole


MAINS = Need("mains", "Mains", "V", 100, 240, "the mains it plugs into: its rectified crest is the drive's link", True)


def _cells(n: int, v: float, why: str) -> Need:
    return Need("cells", "Cells in series", "cells", 2, 16, f"{why}, {written(v, 2)} V a cell", True)


DRIVES: dict[str, tuple[Need, ...]] = {
    "drum": (
        Need("load", "Drum load", "kg dry", 3, 13, "a family machine's drum holds 7 to 9 kg of dry laundry"),
        Need("spin", "Spin speed", "rpm", 800, 1800, "what a direct-drive washer's label gives as its top spin"),
        Need("wash", "Wash speed", "rpm", 30, 55, "a tumble below the 60 rpm at which the laundry is held to the wall"),
        MAINS,
    ),
    "vacuum": (
        Need("power", "Suction power", "W", 50, 800, "what a cordless stick's fan takes at its usual speed"),
        Need("speed", "Fan speed", "rpm", 30_000, 150_000, "a small two-pole motor's fan, boosted to a quarter more"),
        Need("minutes", "Run time", "min", 5, 90, "a charge's run, ended sooner once the junction is steady"),
        _cells(7, 3.6, "seven high-drain cells"),
    ),
    "drone": (
        Need(
            "weight",
            "Take-off weight",
            "kg",
            0.5,
            30,
            "four units giving twice it at full throttle; a propeller that carries more at the same speeds "
            "asks power as its thrust to the power 1.5 (momentum theory)",
        ),
        _cells(12, 3.7, "a 12-cell pack, as such propulsion units run on"),
        Need("minutes", "Flight time", "min", 2, 60, "the cruise, ended sooner once the junction is steady"),
    ),
    "compressor": (
        Need(
            "cooling",
            "Cooling capacity",
            "kW",
            1,
            10,
            "a room unit of about 3.5 kW; its compressor's torques grow with its cooling at the same speeds",
        ),
        Need("fast", "Pull-down speed", "rpm", 2400, 7200, "run fast to bring the room down"),
        Need("hold", "Holding speed", "rpm", 1500, 6000, "run slower to hold it, above the 1200 rpm its oil needs"),
        MAINS,
    ),
    "joint": (
        Need("torque", "Torque held", "N·m", 0.1, 5000, "the weight on the arm held level, at the joint"),
        Need("speed", "Joint speed", "rpm", 0.1, 600, "a pick-and-place move of about a second, at the joint"),
        Need("hold", "Hold", "s", 0, 60, "held against gravity between the lift and the lowering"),
    ),
    "tool": (
        Need("speed", "Speed in the work", "rpm", 100, 60_000, "the speed it cuts at"),
        Need("stall", "Torque at a stall", "N·m", 0.01, 500, "what a bit or a blade biting deeper asks at standstill"),
        Need("rest", "Rest between cuts", "s", 0, 60, "the pause between one cut and the next"),
        _cells(5, 3.6, "the most common cordless pack, five cells"),
    ),
    "vehicle": (
        Need("mass", "Weight laden", "kg", 20, 5000, "the class its motor's power suits, with rider or passengers"),
        Need("speed", "Top speed", "km/h", 5, 250, "the class's top speed: it sets the gear to the wheel"),
        Need("hill", "Steepest hill", "%", 0, 30, "climbed for 90 s and come down braking"),
    ),
}

# The supply each drive's proposal runs from, V: what its cells or its mains are scaled from.
SUPPLY_PROPOSED = {"drum": 230.0, "compressor": 230.0, "vacuum": 7.0, "drone": 12.0, "tool": 5.0}


def _kwh(unit: dict) -> float:
    """kWh of the unit's pack for one Ah of its capacity."""
    pack = unit["pack"]
    return pack["series"] * CHEMISTRIES[pack.get("chemistry", "lfp")].v_nominal / 1e3


MODULE_W = {"roof_400": 400, "field_550": 550, "portable_100": 100}


def _kwp(unit: dict) -> float:
    """kWp of the unit's roof for one module in series."""
    s = unit["solar"]
    return s["strings"] * MODULE_W[s["module"]] / 1e3


def _sun(roof: str) -> tuple[Need, ...]:
    """The needs a home's unit on the sun has: what the home uses, the roof, the backup."""
    return (
        Need("daily", "Daily use", "kWh a day", 0.5, 200, "what the home takes in a day", section="home", key="kwh"),
        Need(
            "solar",
            "Solar",
            "kWp",
            0.5,
            40,
            f"{roof} in series on its tracker",
            section="solar",
            key="series",
            per=_kwp,
            whole=True,
        ),
        Need("battery", "Battery", "kWh", 1, 200, "iron-phosphate cells", section="pack", key="capacity", per=_kwh),
        Need("backup", "Backup power", "kW", 0.2, 50, "kept on without the grid", section="grid", key="backup_kw"),
        Need("hours", "Backup hours", "h", 0.5, 24, "an evening's outage", section="grid", key="outage_hours"),
    )


UNITS: dict[str, tuple[Need, ...]] = {
    "unit": (
        Need("power", "Power it gives", "kW", 1, 1000, "the loads it runs at once", section="load", key="kw"),
        Need("rating", "Rating", "kVA", 1, 1000, "the inverter's three-phase rating", section="output", key="rated_kva"),
        Need("energy", "Energy stored", "kWh", 10, 5000, "iron-phosphate cells", section="pack", key="capacity", per=_kwh),
        Need("fast", "Fast charge", "kW", 10, 1000, "the DC inlet straight onto the pack", section="chargers", key="dc_fast_kw"),
    ),
    "home_battery": _sun("a roof's 400 W modules"),
    "string_inverter": _sun("two strings of 550 W modules, each"),
    "power_station": (
        Need("outlet", "Outlet power", "kVA", 0.1, 10, "what its outlets give at once", section="output", key="rated_kva"),
        Need("runs", "What it runs", "kW", 0.05, 10, "the loads plugged in", section="load", key="kw"),
        Need("battery", "Battery", "kWh", 0.2, 20, "iron-phosphate cells", section="pack", key="capacity", per=_kwh),
        Need(
            "solar",
            "Solar panels",
            "kWp",
            0.05,
            2,
            "folding panels in series on its input",
            section="solar",
            key="series",
            per=_kwp,
            whole=True,
        ),
        Need("daily", "Daily use", "kWh a day", 0.1, 20, "what it gives in a day", section="home", key="kwh"),
    ),
}  # fmt: skip

NEEDS = DRIVES | UNITS
UNIT_LABELS = {
    "unit": "Battery power unit",
    "home_battery": "Home battery with solar",
    "string_inverter": "Solar inverter with battery",
    "power_station": "Portable power station",
}
SIZED = {"joint", "tool", "vehicle"}  # their proposals follow the design point


def proposed(app: str, at: Point | None) -> dict[str, float]:
    """A drive's proposals, by requirement id: its class's, or sized from the design point."""
    fixed: dict[str, dict[str, float]] = {
        "drum": {"load": 8.0, "spin": 1400, "wash": 45},
        "vacuum": {"power": vacuum_power(), "speed": 80_000, "minutes": 30},
        "drone": {"weight": drone_weight(), "minutes": 10},
        "compressor": {"cooling": 3.5, "fast": 4200, "hold": 2400},
    }
    if app in SIZED:
        if at is None:
            raise Refusal(
                f"the {app}'s requirements are sized from the design point", "give its speed and torque", "rpm"
            )
        out = {"joint": joint_proposed, "tool": tool_proposed, "vehicle": vehicle_proposed}[app](at)
        out |= {"joint": {"hold": 2.0}, "tool": {"rest": 1.0}}.get(app, {})
    else:
        out = fixed[app]
    supply = {"drum": "mains", "compressor": "mains"}.get(app, "cells")
    return out | ({supply: SUPPLY_PROPOSED[app]} if app in SUPPLY_PROPOSED else {})


def asked_of(app: str, requirements: object) -> dict[str, float]:
    """The requirements given for one application, by its own ids, each checked against its
    bounds; those of other applications are left for theirs. Refused: a requirement no
    application has, or a figure out of its bounds."""
    if requirements in (None, {}):
        return {}
    if not isinstance(requirements, dict):
        raise Refusal("the requirements are given as figures by name", field="requirements")
    out: dict[str, float] = {}
    for key, value in requirements.items():
        owner, _, rid = str(key).partition(".")
        need = next((n for n in NEEDS.get(owner, ()) if n.id == rid), None)
        if need is None:
            raise Refusal(f"there is no requirement called {key}", field=f"requirements.{key}")
        if owner == app:
            out[rid] = _within(need, value, f"requirements.{key}")
    return out


def _within(need: Need, value: object, field: str) -> float:
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise Refusal(
            f"{need.label.lower()} is not a number", f"enter a value for {need.label.lower()}", field
        ) from None
    if isinstance(value, bool) or not x == x:
        raise Refusal(f"{need.label.lower()} is not a number", f"enter a value for {need.label.lower()}", field)
    if x < need.low or x > need.high:
        said = f"{written(need.low, 6)} to {written(need.high, 6)} {need.unit}"
        raise Refusal(f"{need.label.lower()} is {said}", f"give {need.label.lower()} within {said}", field)
    return x


def supply_scale(app: str, asked: Asked) -> float:
    """What the drive's supply is multiplied by for the cells or the mains asked: exactly 1
    where none is."""
    need = next((n for n in DRIVES.get(app, ()) if n.supply and n.id in asked), None)
    return 1.0 if need is None else asked[need.id] / SUPPLY_PROPOSED[app]


# A unit's requirements: read from its file, and written into it -----------------------------


def _reading(need: Need, unit: dict) -> float:
    """What the unit's file says of a requirement. A file without the figure, or with one that
    is not a number, is refused by the field's name."""
    try:
        figure = float(unit[need.section][need.key])
        out = figure * need.per(unit) if need.per else figure
    except (KeyError, TypeError, ValueError, AttributeError):
        out = math.nan
    if not math.isfinite(out) or out <= 0:
        where = f"unit.{need.section}.{need.key}"
        raise Refusal(f"the unit's {need.label.lower()} cannot be read from its file", f"give {where}", where)
    return out


def unit_with(app: str, unit: dict, requirements: object) -> dict:
    """The unit's file with the requirements asked written into the fields they are: a field
    moved as its requirement moved from what the file reads, so that one asked at the file's
    own reading leaves the field as it was. A section the unit has not got is left out."""
    asked = asked_of(app, requirements)
    if not asked:
        return unit
    out = copy.deepcopy(unit)
    for need in UNITS.get(app, ()):
        if need.id not in asked or not isinstance(out.get(need.section), dict):
            continue
        was = out[need.section][need.key]
        now = was * asked[need.id] / _reading(need, unit) if need.per else asked[need.id]
        out[need.section][need.key] = max(1, round(now)) if need.whole else now
    return out


def _row(app: str, need: Need, proposal: float, value: float, entered: bool) -> dict:
    return {
        "id": need.id,
        "key": f"{app}.{need.id}",
        "label": need.label,
        "unit": need.unit,
        "proposed": proposal,
        "value": value,
        "entered": entered,
        "low": need.low,
        "high": need.high,
        "why": need.why,
        # What it moves: a unit's field, or the supply a drive's motor is wound for.
        "moves": f"{need.section}.{need.key}" if need.section else ("supply" if need.supply else "load"),
    }


def needs_of(app: str, data: dict) -> list[dict]:
    """An application's requirements: each proposed, and its value now, entered or proposed."""
    from motionsim.service.unit.defaults import starting_unit

    if app in UNITS:
        usual = starting_unit(app)
        mine = unit_with(app, _given(app, data), data.get("requirements"))
        asked = asked_of(app, data.get("requirements"))
        return [
            _row(app, n, _round(_reading(n, usual)), _round(_reading(n, mine)), n.id in asked)
            for n in UNITS[app]
            if isinstance(usual.get(n.section), dict) and isinstance(mine.get(n.section), dict)
        ]
    from motionsim.service.validate import point

    at = point_of(*point(data)) if app in SIZED else None
    asked = asked_of(app, data.get("requirements"))
    offered = proposed(app, at)
    return [_row(app, n, offered[n.id], asked.get(n.id, offered[n.id]), n.id in asked) for n in DRIVES[app]]


def _round(x: float) -> float:
    """A reading of a file, to four figures: what is shown, and what is sent back."""
    return float(written(x, 4))


def requirements(data: dict, _ws: object = None) -> dict:
    """POST /api/requirements: what an application must do, each requirement proposed for its
    class with its unit, bounds and why, and its value now. A unit's also comes back as its
    file with the requirements asked written in."""
    app = str(data.get("application") or "")
    if app in APPLICATIONS and app not in NEEDS:
        # A load sized wholly from the design point (a pump, a conveyor, an axis, a ceiling
        # fan): nothing of it is asked in the product's words, and nothing is refused.
        return {"application": app, "label": APPLICATIONS[app].label, "requirements": []}
    if app not in NEEDS:
        raise Refusal(f"there is no application called {app or 'that'}", f"one of {', '.join(NEEDS)}", "application")
    label = APPLICATIONS[app].label if app in APPLICATIONS else UNIT_LABELS[app]
    out: dict = {"application": app, "label": label, "requirements": needs_of(app, data)}
    if app in UNITS:
        out["unit"] = unit_with(app, _given(app, data), data.get("requirements"))
    return out


def _given(app: str, data: dict) -> dict:
    """The unit asked about: its file as given over the application's usual one, every figure
    left out the usual one's, as any unit request takes it."""
    from motionsim.service.unit.defaults import _merged

    unit = data.get("unit")
    return _merged({**(unit if isinstance(unit, dict) else {}), "application": app})
