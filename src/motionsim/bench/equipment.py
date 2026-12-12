"""The bench's equipment in the twin: proposed from the design, editable by name and value.

Each item is a kind (a bench supply, a battery emulator, mains through an isolation transformer,
a dyno, an electronic load, a grid simulator, a voltage probe, a current probe, a scope) with
its figures in SI. The proposal sizes each to the design's steady point in round ratings, as a
bench is usually stocked; the procedure (procedure.py) then holds every test against them, so a
transient the steady sizing misses is found here, not on the bench.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any

from motionsim.errors import Refusal

# Each kind's figures: name -> (what it is, SI unit, unit shown, factor to SI).
FIGURES: dict[str, dict[str, tuple[str, str, str, float]]] = {
    "supply": {
        "v_max": ("most voltage", "V", "V", 1.0),
        "i_limit": ("current limit", "A", "A", 1.0),
        "r_out": ("output resistance, leads in", "Ω", "mΩ", 1e-3),
        "l_out": ("lead inductance", "H", "µH", 1e-6),
        "t_limit": ("current limit's response time", "s", "ms", 1e-3),
    },
    "battery": {
        "v_max": ("most voltage", "V", "V", 1.0),
        "i_max": ("most current, either way", "A", "A", 1.0),
        "r_out": ("internal resistance set", "Ω", "mΩ", 1e-3),
        "bw": ("voltage loop's bandwidth", "Hz", "kHz", 1e3),
    },
    "mains": {
        "va": ("rating", "VA", "kVA", 1e3),
        "v": ("its voltage", "V", "V", 1.0),
        "leakage": ("its leakage impedance", "", "%", 1e-2),
    },
    "dyno": {
        "inertia": ("inertia", "kg·m²", "kg·cm²", 1e-4),
        "torque": ("torque rating", "N·m", "N·m", 1.0),
        "rpm": ("most speed", "rpm", "rpm", 1.0),
        "speed_bw": ("speed loop's bandwidth", "Hz", "Hz", 1.0),
        "torque_rise": ("torque step time", "s", "ms", 1e-3),
    },
    "eload": {
        "i_max": ("most current", "A", "A", 1.0),
        "w_max": ("most power", "W", "kW", 1e3),
        "slew": ("slew rate", "A/s", "A/µs", 1e6),
    },
    "grid": {
        "va": ("rating", "VA", "kVA", 1e3),
        "v_ll": ("line voltage", "V", "V", 1.0),
        "bw": ("output bandwidth", "Hz", "kHz", 1e3),
    },
    "vprobe": {
        "range": ("range", "V", "V", 1.0),
        "bw": ("bandwidth", "Hz", "MHz", 1e6),
    },
    "iprobe": {
        "range": ("range", "A", "A", 1.0),
        "bw": ("bandwidth", "Hz", "MHz", 1e6),
        "delay": ("delay to the voltage probe (deskew)", "s", "ns", 1e-9),
    },
    "scope": {
        "bw": ("bandwidth", "Hz", "MHz", 1e6),
        "rate": ("sample rate", "Sa/s", "GSa/s", 1e9),
        "record": ("record length", "points", "Mpts", 1e6),
        "bits": ("vertical resolution", "bits", "bits", 1.0),
    },
}

KIND_SAID = {
    "supply": "bench supply",
    "battery": "battery emulator",
    "mains": "isolation transformer",
    "dyno": "dyno",
    "eload": "electronic load",
    "grid": "grid simulator",
    "vprobe": "voltage probe",
    "iprobe": "current probe",
    "scope": "scope",
}

# Round ratings a bench is stocked in: the first at or above what is asked.
MANTISSAS = (1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0)
# What the proposal leaves above the design's steady figure.
HEADROOM = 1.25
# A dyno's own: the speed loop a common one runs, and the time its torque takes to step.
DYNO_BW = 20.0  # Hz
DYNO_RISE = 2e-3  # s
DYNO_INERTIA = 1.5  # times the motor's: a dyno rated for the motor's torque is a machine like it


def usual(x: float) -> float:
    """The round rating at or above x."""
    if x <= 0 or not math.isfinite(x):
        return 1.0
    decade = 10.0 ** math.floor(math.log10(x))
    return next(m * decade for m in MANTISSAS if m * decade >= x * (1 - 1e-9))


@dataclass
class Item:
    id: str
    kind: str
    use: str  # what it is used for, in words
    figures: dict[str, float]
    given: set[str] = field(default_factory=set)

    def __getitem__(self, name: str) -> float:
        return self.figures[name]


def item_out(item: Item) -> dict[str, Any]:
    """One item as the page and the command line read it: its figures in SI, each with the unit
    and factor it is shown in, and whether it is the user's own."""
    figures = []
    for name, value in item.figures.items():
        said, unit, shown, factor = FIGURES[item.kind][name]
        figures.append(
            {"name": name, "label": said, "value": value, "unit": unit, "shown": shown, "factor": factor,
             "given": name in item.given}
        )  # fmt: skip
    return {"id": item.id, "kind": item.kind, "name": KIND_SAID[item.kind], "use": item.use, "figures": figures}


def measurement(v_most: float, i_most: float) -> list[Item]:
    """The probes and the scope for a stage whose switch sees up to v_most and carries i_most."""
    return [
        Item("vprobe", "vprobe", "the switch's voltage, at its pins", {"range": usual(HEADROOM * v_most), "bw": 200e6}),
        Item(
            "iprobe",
            "iprobe",
            "the switch's current",
            {"range": usual(HEADROOM * i_most), "bw": 100e6, "delay": 18e-9},
        ),
        Item("scope", "scope", "every trace", {"bw": 200e6, "rate": 1e9, "record": 10e6, "bits": 8.0}),
    ]


def supply(v: float, i: float, use: str) -> Item:
    return Item(
        "supply", "supply", use,
        {"v_max": usual(HEADROOM * v), "i_limit": usual(HEADROOM * i), "r_out": 20e-3, "l_out": 1e-6, "t_limit": 1e-3},
    )  # fmt: skip


def dyno(inertia: float, torque: float, rpm: float) -> Item:
    return Item(
        "dyno", "dyno", "holds the speed, or steps the load",
        {"inertia": DYNO_INERTIA * inertia, "torque": usual(HEADROOM * torque), "rpm": usual(1.2 * rpm),
         "speed_bw": DYNO_BW, "torque_rise": DYNO_RISE},
    )  # fmt: skip


def _number(value: Any, where: str) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise Refusal(f"{where} is not a number", "give it in SI units", f"equipment.{where}") from None
    if not math.isfinite(x) or x <= 0:
        raise Refusal(f"{where} must be above nought", "give it in SI units", f"equipment.{where}")
    return x


def _pairs(given: Any) -> list[tuple[str, str, Any]]:
    """The edits as (item, figure, value): {"supply": {"i_limit": 60}} or {"supply.i_limit": 60}."""
    if given in (None, ""):
        return []
    if not isinstance(given, dict):
        raise Refusal("the equipment is not a set of names and values", "give {item: {figure: value}}", "equipment")
    out = []
    for key, value in given.items():
        if isinstance(value, dict):
            out += [(str(key), str(name), v) for name, v in value.items()]
        elif "." in str(key):
            a, b = str(key).split(".", 1)
            out.append((a, b, value))
        else:
            raise Refusal(f"the equipment's {key} is not a set of figures", "give {item: {figure: value}}", "equipment")
    return out


def edited(items: list[Item], given: Any) -> list[Item]:
    """The items with the user's figures in place of the proposal's, each checked."""
    out = copy.deepcopy(items)
    by_id = {it.id: it for it in out}
    for item_id, name, value in _pairs(given):
        it = by_id.get(item_id)
        if it is None:
            raise Refusal(f"the bench has no {item_id}", f"one of {', '.join(by_id)}", "equipment")
        if name not in it.figures:
            raise Refusal(
                f"the {KIND_SAID[it.kind]} has no figure called {name}", f"one of {', '.join(it.figures)}",
                f"equipment.{item_id}",
            )  # fmt: skip
        it.figures[name] = _number(value, f"{item_id}.{name}")
        it.given.add(name)
    return out
