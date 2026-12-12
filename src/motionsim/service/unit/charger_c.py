"""A charger's mains stage as C: the totem-pole front end's controller, tuned for the charger's
own inductor and link, run through the charger starting, and replayed against that run."""

from __future__ import annotations

import math

import numpy as np

from motionsim.control import front_end as control
from motionsim.control.codegen import front_end as codegen
from motionsim.front_end import stage as fe
from motionsim.power import dcdc, system
from motionsim.power.system import capacitors, charging
from motionsim.service.control import linking

FOLDER = "charger_pfc"
SAMPLES = 20000
CELLS = 25.0  # °C, the cells the charger starts into, as its run through time
# The charger at rest, then starting to its full power, then held while the link's loop settles.
START, END = 0.05, 0.4


def _built(unit: system.Unit) -> float | None:
    """The capacitance of the link bank the charger is built with, F, as its answer gives it."""
    found = charging.charge_ac(unit, CELLS, capacitors.T_BUILT)
    banks = found.capacitors if found is not None else []
    return float(sum(float(b.figures["farad"]) for b in banks)) or None


def _tuned(unit: system.Unit, c: system.Chargers) -> tuple[control.Gains, float, float]:
    """The charger's front end's gains, its link's voltage and the capacitance of its built bank."""
    v_dc = fe.link_voltage(c.mains, "totem_pole")
    f_sw = c.pfc.f_sw or fe.default_frequency(c.pfc.device, c.mains)
    sized = fe.sized(c.pfc.device, c.mains, "totem_pole", dcdc.BUILT_OVER * c.each, fe.Chosen(v_dc=v_dc, f_sw=f_sw))
    capacitance = _built(unit) or linking.sized_capacitance(c.mains, v_dc, c.each)
    stage = control.Stage(c.each, sized.henry, capacitance, False)
    return control.tuned(c.mains, stage, v_dc, min(f_sw, linking.MOST_RATE)), v_dc, capacitance


def charger_files(unit: system.Unit, lines: list[str]) -> dict[str, str]:
    """The charger's front end's C with its run's samples, under charger_pfc/; none without a
    charger."""
    c = unit.chargers
    if c is None:
        return {}
    gains, v_dc, capacitance = _tuned(unit, c)
    draw = control.Draw(np.array([0.0, START, END]), np.array([0.0, c.each, c.each]))
    through = control.link_through(c.mains, True, gains, control.DcLink(capacitance, v_dc), draw, record=SAMPLES)
    said = [
        f"a charger's totem-pole front end on {c.mains.v_rms:.6g} V, {c.mains.f:.6g} Hz, its link held at "
        f"{v_dc:.6g} V on {capacitance * 1e6:.6g} uF for {c.each / 1e3:.6g} kW",
        *lines,
    ]
    made = codegen.files(gains, math.sqrt(2.0) * c.mains.v_phase, through, v_dc, 0.0, said)
    return {f"{FOLDER}/{name.split('/', 1)[1]}": text for name, text in made.items()}


def replay(files: dict[str, str]) -> dict | None:
    """The charger's front end's replay, as the front end's own; None where it is not in the
    bundle."""
    mine = {f"front_end/{name.split('/', 1)[1]}": text for name, text in files.items() if name.startswith(f"{FOLDER}/")}
    return codegen.replay(mine) if mine else None
