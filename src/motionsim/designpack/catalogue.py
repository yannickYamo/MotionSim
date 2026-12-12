"""What a pack is made of: an application of the catalogue, a drive's design, or a unit.

The catalogue is the first screen's: each made-up part's application (a drive, opened on the
design such products usually have, `design.starting_setup`) and each battery power unit's
product (its usual unit, `service/unit/defaults.py`). A drive's design is a design file's
content, as `motionsim design run` and POST /api/report take it; a unit is a unit file's.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from motionsim.errors import Refusal
from motionsim.service.workspace import USES, Workspace

# The battery power units, by the application their usual unit is (the page's tiles).
UNITS = {
    "unit": "battery power unit",
    "home_battery": "home battery with solar",
    "string_inverter": "solar inverter with battery",
    "power_station": "portable power station",
}


@dataclass(frozen=True)
class Design:
    """A design a pack is made of: a drive's or a unit's, the application it was opened on (or
    None for one given as a file), and its inputs as a file holds them."""

    of: str  # "drive" or "unit"
    application: str | None
    inputs: dict


def catalogue() -> list[dict]:
    """Every application a pack can be taken for, in the first screen's order."""
    drives = [
        {"id": use.application, "label": use.said, "of": "drive", "part": key, "supply": use.supply}
        for key, use in USES.items()
    ]
    units = [{"id": key, "label": label, "of": "unit"} for key, label in UNITS.items()]
    return drives + units


def label_of(design: Design) -> str:
    """What the design is, in a few words: its application's, else a drive or a unit."""
    found = next((a["label"] for a in catalogue() if a["id"] == design.application), None)
    return found or ("battery power unit" if design.of == "unit" else "drive")


def _application(name: str, ws: Workspace) -> Design:
    from motionsim.design.setup_file import starting_setup
    from motionsim.service.unit.defaults import starting_unit

    if name in UNITS:
        return Design("unit", name, {"application": name} | starting_unit(name))
    part = next((key for key, use in USES.items() if use.application == name), None)
    if part is None:
        names = ", ".join(a["id"] for a in catalogue())
        raise Refusal(f"there is no application called {name}", f"one of {names}", "application")
    return Design("drive", name, starting_setup(part, ws))


def _unit(given: object) -> Design:
    if not isinstance(given, dict):
        raise Refusal("a unit is a set of sections", "give the unit's sections, or {} for the usual unit", "unit")
    application = given.get("application")
    return Design("unit", application if isinstance(application, str) else None, copy.deepcopy(given))


def design_of(data: object, ws: Workspace) -> Design:
    """The design a request names: {"application": id}, {"unit": {...}}, or a drive's design
    (motor, conditions, devices, and a load and its profile where it moves one)."""
    if not isinstance(data, dict):
        raise Refusal("the request is not a set of names and values", "give an application, a unit or a design", "")
    if "unit" in data:
        return _unit(data["unit"])
    if isinstance(data.get("application"), str) and "motor" not in data:
        return _application(data["application"], ws)
    for name in ("motor", "conditions"):
        if not isinstance(data.get(name), dict):
            raise Refusal(
                f"the request has no {name}", f"give an application (one of {', '.join(_ids())}), a unit or a design",
                name,
            )  # fmt: skip
    devices = data.get("devices")
    if not (isinstance(devices, list) and devices and all(isinstance(d, str) and d for d in devices)):
        raise Refusal("no device is named in the design", "name the design's part under devices", "devices")
    application = data.get("load_kind") if isinstance(data.get("load_kind"), str) else None
    return Design("drive", application, copy.deepcopy(data))


def _ids() -> list[str]:
    return [a["id"] for a in catalogue()]


def from_path(path: str, ws: Workspace) -> Design:
    """A design file or a unit file, read: a drive's holds a motor (its parts brought into the
    workspace as `motionsim design run` brings them), a unit's its sections."""
    from motionsim.files import read_yaml

    data = read_yaml(path, "design or unit")
    if not isinstance(data, dict):
        raise Refusal("the file is not a design file or a unit file", "give a design file or a unit file", "setup")
    if "motor" in data or "motors" in data:
        from motionsim import design

        return design_of(design.load_setup(path, ws), ws)
    return _unit(data)
