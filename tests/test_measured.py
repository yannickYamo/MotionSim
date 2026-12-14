"""A user's double-pulse measurement in a device model: how its source is marked, and what
points taken again at one condition become."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from motionsim.device import load_device
from motionsim.device.schema import ReviewStatus, SourceKind
from motionsim.measured import DoublePulse, apply_double_pulse

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = json.loads((ROOT / "examples/double_pulse_example.json").read_text(encoding="utf-8"))


def _measured(data: dict, device: str = "synthetic_igbt_600v_30a"):
    return apply_double_pulse(load_device(ROOT / f"examples/{device}.yaml"), DoublePulse.model_validate(data), "b.json")


def test_a_measurement_is_measured_and_not_marked_verified() -> None:
    switch = _measured(EXAMPLE).switch
    for table in (switch.e_on, switch.e_off):
        assert table.source.kind is SourceKind.measured and table.source.document == "b.json"
        assert table.source.status is ReviewStatus.unverified


def test_points_taken_again_at_one_condition_are_averaged_and_the_note_says_so() -> None:
    again = [{"tj": 25, "current": 40, "e_on": e_on, "e_off": 0.52} for e_on in (0.84, 0.86, 0.88)]
    data = {**EXAMPLE, "points": [EXAMPLE["points"][0], *again, *EXAMPLE["points"][2:]]}
    switch = _measured(data).switch
    cold = switch.e_on.curves[0]
    assert cold.current == [0.0, 20.0, 40.0]
    assert cold.value[2] == pytest.approx((0.84 + 0.86 + 0.88) / 3 * 1e-3, rel=1e-12)
    # 0.88 against 0.84 about a mean of 0.86 is 4.7 % apart.
    assert "; 3 repeated points averaged, at most 4.7 % apart" in switch.e_on.source.note
    # The same turn-off energy three times is averaged too, with nothing between them.
    assert switch.e_off.curves[0].value[2] == pytest.approx(0.52e-3, rel=1e-12)
    assert "; 3 repeated points averaged, at most 0 % apart" in switch.e_off.source.note


def test_a_file_with_no_point_taken_again_gives_the_figures_it_holds_exactly() -> None:
    switch = _measured(EXAMPLE).switch
    assert switch.e_off.curves[0].value == [0.0, 0.26 * 1e-3, 0.52 * 1e-3]
    assert switch.e_off.curves[1].value == [0.0, 0.40 * 1e-3, 0.74 * 1e-3]
    assert switch.e_off.source.note == (
        "double-pulse measurement (Rg on 4.7, Rg off 4.7, drive 15); made-up numbers to show the file format"
    )


def test_the_gate_conditions_of_a_measurement_are_held_in_the_tables_own_fields() -> None:
    data = {**EXAMPLE, "rg_on": 4.7, "rg_off": 10.0, "v_drive": 18}
    data["points"] = [{**p, "e_rr": 0.05} for p in EXAMPLE["points"]]
    device = _measured(data)
    assert (device.switch.e_on.rg, device.switch.e_off.rg, device.diode.e_rr.rg) == (4.7, 10.0, 4.7)
    assert device.switch.e_on.gate_voltage == device.switch.e_off.gate_voltage == device.diode.e_rr.gate_voltage == 18
    assert "(Rg on 4.7, Rg off 10, drive 18)" in device.switch.e_on.source.note
    bare = _measured({k: v for k, v in EXAMPLE.items() if k not in ("rg_on", "rg_off", "v_drive")}).switch.e_off
    assert bare.rg is None and bare.gate_voltage is None


def test_the_conditions_move_no_energy_and_are_called_the_measurements_own() -> None:
    from types import SimpleNamespace

    import numpy as np

    from motionsim.engine.losses import energy
    from motionsim.event.parts import Detail, build
    from motionsim.recommend.gate import _measured_gate

    device = _measured(EXAMPLE)
    currents = np.array([5.0, 20.0, 33.0, 40.0])
    for table in (device.switch.e_on, device.switch.e_off):
        without = table.model_copy(update={"rg": None, "gate_voltage": None})
        for rg in (None, 4.7, 22.0):  # no figure against the resistor: no resistor moves the energy
            assert np.array_equal(
                energy(table, currents, 100.0, 350.0, rg), energy(without, currents, 100.0, 350.0, rg)
            )
    gate = _measured_gate(device, SimpleNamespace(rg_on=None, rg_off=None))
    assert (gate.rg_on, gate.rg_off) == (4.7, 4.7)
    assert gate.lines[0] == (
        "the losses are the measurement's switching energy, taken with a gate resistor of 4.7 Ω: start with that"
    )
    # The event left to itself takes the resistor the energies were measured with, and the chip's own.
    built = build(device, v_dc=400.0, current=20.0, tj=125.0, given=Detail())
    own = built.used["rg_on"] - 4.7
    assert own > 0 and built.used["rg_off"] == built.used["rg_on"]
    said = next(a.text for a in built.assumed if a.field == "rg_on")
    assert "the measurement's gate resistor 4.7 Ω" in said and "datasheet" not in said
