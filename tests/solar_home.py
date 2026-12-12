"""A home's unit for the solar tests: about 10 kWh of iron-phosphate cells at 205 V behind a
boost that holds a 700 V bus, a 5 kVA inverter making 400 V, and a solar stage on the bus. The
parts are the made-up ones, mounted as the service mounts a unit's."""

from __future__ import annotations

from dataclasses import replace

from motionsim.pack import Chemistry
from motionsim.power import system
from motionsim.power.system.solar import Solar
from motionsim.service import unit
from motionsim.service.unit.model import _Duty, _part
from motionsim.service.workspace import Workspace
from motionsim.solar.array import Array
from motionsim.solar.modules import example

V_BUS = 700.0
HOME: dict = {
    "pack": {"chemistry": "lfp", "series": 64, "capacity": 50, "i_discharge": 60, "i_charge": 30, "absorber": "none"},
    "output": {"v_ll": 400, "f": 50, "rated_kva": 5},
    "inverter": {"device": "example-sic-1200", "f_sw": 20e3, "rth_sink": 1.0, "rth_case_sink": 0.3},
    "boost": {
        "device": "example-sic-1200", "v_bus": V_BUS, "phases": 2, "f_sw": 50e3, "rth_sink": 0.3,
        "rth_case_sink": 0.3, "parallel": 2,
    },
    "aux": None,
    "chargers": None,
}  # fmt: skip
# A cell whose voltage does not move with its charge and with next to no resistance, so that a
# charge and an energy are one figure times 3.3 V a cell: 64 in series stand at 211.2 V.
FLAT = Chemistry("a flat cell", (3.3,) * 13, 3.3, 2.5, 3.75, 1e-4)
V_FLAT = 64 * 3.3


def home(ws: Workspace) -> system.Unit:
    return unit.unit_of(HOME, ws)[0]


def flat(u: system.Unit) -> system.Unit:
    """The unit on flat cells."""
    return replace(u, pack=replace(u.pack, chemistry=FLAT))


def solar(ws: Workspace, series: int = 15, strings: int = 1, sink: float = 0.5, **given: float | str | None) -> Solar:
    """A roof of 400 W modules on a stage of two 20 A switches in parallel, on a heatsink of
    `sink` K/W to the air."""
    section = {"device": "example-sic-1200", "rth_sink": sink, "rth_case_sink": 0.3, "parallel": 2}
    part = _part(ws, section, "solar", _Duty(V_BUS, 50e3, 15.0))
    return Solar(Array(example("roof_400"), series, strings), part, **given)  # type: ignore[arg-type]
