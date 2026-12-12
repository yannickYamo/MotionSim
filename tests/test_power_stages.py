"""The stages of a battery power unit, each against figures worked out apart from the engine:
the two-way buck-boost, the dual active bridge and the inverter that makes its own AC."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np
import pytest

from motionsim import page
from motionsim.errors import Refusal
from motionsim.power import ac_out, dcdc, solved
from motionsim.recommend import choose_gate_drive
from motionsim.service.validate import conditions


@pytest.fixture(scope="module")
def parts():
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    sic, low = ws.device("example-sic-module"), ws.device("example-mosfet-40v")
    hot = {"cooling": "heatsink", "t_ambient": 40, "rth_sink": 0.05, "rth_case_sink": 0.02}
    op = choose_gate_drive(sic, conditions({"v_dc": 800, "f_sw": 50e3} | hot), 300).op
    op_low = choose_gate_drive(low, conditions({"v_dc": 14, "f_sw": 100e3} | hot | {"rth_case_sink": 0.3}), 80).op
    return sic, op, low, op_low


def test_a_buck_boost_holds_its_ripple_and_its_capacitors_carry_what_its_currents_leave(parts) -> None:
    sic, op, *_ = parts
    s = dcdc.solve(dcdc.DcDcOp("buck_boost", 400, 800, 40e3, dcdc.Side(sic, op), phases=1))
    duty = 1 - 400 / 800
    # Sized for a ripple of 0.3 of the mean the power asked draws: L = V·D / (f·0.3·P/V).
    assert s.magnetic.henry == pytest.approx(400 * duty / (50e3 * 0.3 * 40e3 / 400), rel=1e-9)
    swing = 0.3 * 40e3 / 400
    i = s.p_in / 400  # what the battery gives, the loss counted
    # The bus's capacitor carries the diode's current less its mean: (1 − D)(I² + ΔI²/12) − ((1 − D)I)².
    expected = math.sqrt((1 - duty) * (i**2 + swing**2 / 12) - ((1 - duty) * i) ** 2)
    assert s.cap_b == pytest.approx(expected, rel=2e-3)
    # The battery's carries the ripple alone: ΔI / √12.
    assert s.cap_a == pytest.approx(swing / math.sqrt(12), rel=2e-3)
    # Two phases half a period apart at half duty: their ripples cancel on the battery's side.
    two = dcdc.solve(dcdc.DcDcOp("buck_boost", 400, 800, 40e3, dcdc.Side(sic, op), phases=2))
    assert two.cap_a < 0.01 * s.cap_a
    assert 0.98 < s.efficiency < 1.0


def test_a_buck_boost_charges_the_battery_back_and_refuses_a_low_side_above_its_high_one(parts) -> None:
    sic, op, *_ = parts
    back = dcdc.solve(dcdc.DcDcOp("buck_boost", 400, 800, -20e3, dcdc.Side(sic, op), phases=2))
    assert back.p_out == 20e3 and back.p_in > 20e3
    assert "Bucking" in " ".join(back.notes)
    with pytest.raises(Refusal, match="high side above its low"):
        dcdc.solve(dcdc.DcDcOp("buck_boost", 790, 800, 1e3, dcdc.Side(sic, op)))


def test_a_dual_active_bridge_passes_the_power_its_phase_shift_says(parts) -> None:
    """The closed form P = V₁·V₂'·φ(π − φ)/(2π²fL) against the power the bridge's square wave
    and the transformer's current, integrated, really pass."""
    for shift in (0.2, 0.6, 1.2):
        theta, current = dcdc._current(400, 380, shift, 100e3, 20e-6)
        square = np.where(theta < np.pi, 400.0, -400.0)
        assert float((square * current).mean()) == pytest.approx(dcdc._passed(400, 380, shift, 100e3, 20e-6), rel=1e-4)


def test_a_matched_bridge_turns_on_soft_and_a_badly_matched_one_at_light_load_does_not(parts) -> None:
    sic, op, low, op_low = parts
    high, eight = dcdc.Side(sic, op), dcdc.Side(low, op_low, 8)
    rated = dcdc.solve(dcdc.DcDcOp("dab", 800, 14, 2000, high, eight, f_sw=100e3))
    assert all(b.soft for b in rated.bridges)
    assert math.degrees(rated.shift) == pytest.approx(30, abs=3)  # sized at 30°, a little more for the loss
    # The turns ratio a fifth off, at a tenth of the power: the low side's current at turn-on
    # flows the wrong way, and it turns on hard.
    off = dcdc.solve(
        dcdc.DcDcOp("dab", 800, 14, 200, high, eight, f_sw=100e3, inductance=rated.magnetic.henry, turns=0.8 * 800 / 14)
    )
    assert not all(b.soft for b in off.bridges)
    assert "turn" in off.notes[-1] and "hard" in off.notes[-1]
    with pytest.raises(Refusal, match="passes at most"):
        dcdc.solve(dcdc.DcDcOp("dab", 800, 14, 20e3, high, dcdc.Side(low, op_low), inductance=rated.magnetic.henry))


def test_the_ac_output_needs_the_bus_space_vector_modulation_gives_it(parts) -> None:
    sic, op, *_ = parts
    out = ac_out.Output(400, 50)
    small = ac_out.Filter(1e-9, 1e-12, False)
    # With next to no filter, 400 V line to line takes a bus of √2 · 400 V = 566 V.
    assert ac_out.least_bus(out, 50e3, 0.0, small) == pytest.approx(math.sqrt(2) * 400, rel=1e-6)
    s = ac_out.solve(ac_out.AcOutOp(sic, out, 80e3, op, power_factor=0.8, v_bus=800, rated_va=100e3))
    assert s.i_rms == pytest.approx(100e3 / (math.sqrt(3) * 400), rel=0.1)  # the filter's capacitor adds a little
    # The switches and the filter's three inductors: each loses under a hundredth.
    assert 0.98 < s.efficiency < 0.99
    assert s.p_in == pytest.approx(80e3 + s.stage.p_inverter + s.p_wound)
    (coils,) = s.wound
    assert coils.count == 3 and coils.level.name == "ok" and 0 < coils.loss < 0.01 * 80e3
    with pytest.raises(Refusal, match="boost stage") as refused:
        ac_out.solve(ac_out.AcOutOp(sic, out, 80e3, op, power_factor=0.8, v_bus=500, rated_va=100e3))
    assert refused.value.field == "v_bus"


def test_power_coming_back_through_the_ac_output_is_power_the_bus_takes(parts) -> None:
    sic, op, *_ = parts
    s = ac_out.solve(ac_out.AcOutOp(sic, ac_out.Output(400, 50), -20e3, op, v_bus=800, rated_va=100e3))
    assert s.power_factor < -0.95
    assert -20e3 < s.p_in < -19e3  # less what the switches lose


@pytest.mark.parametrize("topology", ["buck_boost", "dab"])
def test_a_stage_passed_through_on_the_typical_assumptions_ends_where_the_full_range_would(
    parts, topology, monkeypatch
) -> None:
    """The passes that settle a stage's loss are worked out on the typical assumptions and only the
    last on the full range: what it gives is, to the bit, what every pass on the full range gave."""
    sic, op, low, op_low = parts
    if topology == "buck_boost":
        asked = dcdc.DcDcOp("buck_boost", 400.0, 800.0, 30e3, dcdc.Side(sic, op), f_sw=50e3, phases=2)
    else:
        asked = dcdc.DcDcOp("dab", 800.0, 14.0, 1.5e3, dcdc.Side(sic, op), dcdc.Side(low, op_low, 8))
    now = dcdc.solve(asked)
    real = dcdc.solve_roles
    monkeypatch.setattr(dcdc, "solve_roles", lambda *a, **k: real(*a, **{**k, "how": dcdc.Solving(spread=True)}))
    solved.clear()  # else the stage asked again is the one remembered, and nothing is compared
    again = dcdc.solve(asked)
    assert solved.counts["found"] == 0
    assert repr(now) == repr(again)
    assert all(b.stage.tj_peak_range is not None for b in now.bridges)


def test_a_bridge_s_turn_off_is_eased_and_its_soft_range_is_said(parts) -> None:
    sic, op, low, op_low = parts
    high, eight = dcdc.Side(sic, op), dcdc.Side(low, op_low, 8)
    s = dcdc.solve(dcdc.DcDcOp("dab", 800, 14, 2000, high, eight, f_sw=100e3))
    # The low side is modelled by its charges: its turn-off is under the hard figure at the current it
    # turns off. The high side's energy is tabulated, and stays as tabulated.
    from motionsim.engine.mosfet import charge_energies

    a, b = s.bridges
    assert a.device.switch.e_off is not None and b.device.switch.charge is not None
    amps = np.array([s.magnetic.i_peak * s.magnetic.turns / 8])
    hard = float(charge_energies(b.device.switch, amps, b.op)[1][0]) * b.op.f_sw
    assert 0 < b.stage.switch.turn_off < 0.9 * hard
    assert a.stage.switch.turn_off > 0
    # Matched, it is soft from a light load up to what it is built for, and says so.
    assert s.soft_from is not None and s.soft_from < 0.5 * 2000
    assert "Every turn-on is soft from" in s.notes[-1]
    # A fifth off its ratio, it turns on hard at the power it is built for: no soft range.
    off = dcdc.solve(
        dcdc.DcDcOp("dab", 800, 14, 200, high, eight, f_sw=100e3, inductance=s.magnetic.henry, turns=0.8 * 800 / 14)
    )
    assert off.soft_from is None and "no range of soft turn-ons" in " ".join(off.notes)
