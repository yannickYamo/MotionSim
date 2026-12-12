"""A battery power unit as a whole: a pack, a stage that holds the bus (or none), an inverter
making the AC its loads take, a 12 V supply for the unit's own needs, and the chargers that
fill the pack. What decides whether such a unit works is how the stages meet on the bus, so
each case is worked through all of them at once:

- running a load: what the pack gives for it, through every stage's loss, at a charge and a
  cell temperature, in an air temperature;
- the most load it holds in an air temperature, and the limit it meets first, in its stage;
- power coming back from the loads, against what the pack takes full or cold;
- charging, from an AC point through the chargers or straight from a DC fast charger, and
  running while charging;
- a solar input on the bus (solar.py), and the unit through a day of light and a home's load,
  through an outage, and its battery's cycles over a year (day.py).

Each stage is the engine's own (power.dcdc, power.ac_out, front_end): this module only joins
them on the bus.
"""

from __future__ import annotations

from motionsim.power.system import capacitors, day, solar
from motionsim.power.system.charging import Charging, charge_ac, charge_dc
from motionsim.power.system.day import (
    Backup,
    DayRun,
    Energy,
    Household,
    Life,
    Outage,
    Policy,
    Traces,
    a_day,
    backup,
    cycles_a_year,
    household,
    own_load,
    seasons,
)
from motionsim.power.system.model import AUX, MARGIN, TWELVE, Aux, Boost, Case, Chargers, Limit, Part, Running, Unit
from motionsim.power.system.searches import Back, Plugged, back, held, held_at_least, plugged
from motionsim.power.system.solar import Extremes, Harvest, Light, Solar, harvest
from motionsim.power.system.spells import SINK_TAU, SPELLS, Spell, over_time
from motionsim.power.system.steady import bus_stage_beside, hours, run, stage_checks
from motionsim.power.system.unbalanced import Unbalanced, unbalanced

from motionsim.power.system.beside_dcdc import chargers_beside  # isort: skip  # built on steady's checks

__all__ = [
    "AUX",
    "MARGIN",
    "SINK_TAU",
    "SPELLS",
    "TWELVE",
    "Aux",
    "Back",
    "Backup",
    "Boost",
    "Case",
    "Chargers",
    "Charging",
    "DayRun",
    "Energy",
    "Extremes",
    "Harvest",
    "Household",
    "Life",
    "Light",
    "Limit",
    "Outage",
    "Part",
    "Plugged",
    "Policy",
    "Running",
    "Solar",
    "Spell",
    "Traces",
    "Unbalanced",
    "Unit",
    "a_day",
    "back",
    "backup",
    "bus_stage_beside",
    "capacitors",
    "charge_ac",
    "charge_dc",
    "chargers_beside",
    "cycles_a_year",
    "day",
    "harvest",
    "held",
    "held_at_least",
    "hours",
    "household",
    "over_time",
    "own_load",
    "plugged",
    "run",
    "seasons",
    "solar",
    "stage_checks",
    "unbalanced",
]
