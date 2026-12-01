"""The gate of the switch that is off, lifted by the other switch's edge: the estimate, by
hand, and the caution it raises."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
import yaml

from motionsim import guard
from motionsim.engine import OperatingPoint
from motionsim.fit.typed import TEMPLATE, from_figures
from motionsim.recommend.gate import HOT_THRESHOLD, induced_gate_voltage

# Threshold 3.0 V, plateau 4.6 V, Qgs 20 nC, Qgd 14 nC at its test voltage.
PART = from_figures(yaml.safe_load(TEMPLATE))
V_REF = PART.switch.charge.v_ref
POINT = OperatingPoint(
    v_dc=V_REF, i_rms=30, modulation_index=0.9, power_factor=0.85, f_sw=20e3, t_sink=60, v_drive=10, rg_on=5, rg_off=5
)


def by_hand(rg_off: float, v_off: float = 0.0) -> float:
    c_iss = (20e-9 * 3.0 / 4.6) / 3.0  # the charge to the threshold over the threshold
    edge = 5 * 14e-9 / (10 - 4.6)  # s, the turn-on edge: Qgd through 5 Ω from 10 V at a 4.6 V plateau
    slope = V_REF / edge
    return v_off + rg_off * (14e-9 / V_REF) * slope * (1 - math.exp(-edge / (rg_off * c_iss)))


@pytest.mark.parametrize("rg_off", [1.0, 5.0, 47.0, 1000.0])
def test_the_lift_is_the_resistors_drop_held_under_the_capacitive_divider(rg_off) -> None:
    lifted, threshold = induced_gate_voltage(PART, replace(POINT, rg_off=rg_off))
    assert threshold == pytest.approx(3.0, rel=1e-3)  # the charge at threshold is kept to four figures
    assert lifted == pytest.approx(by_hand(rg_off), rel=1e-3)
    assert lifted < 14e-9 / (20e-9 * 3.0 / 4.6 / 3.0)  # Qgd over C_iss: 3.22 V, whatever the resistor


def test_a_gate_lifted_past_a_hot_threshold_is_a_caution_and_a_level_below_nought_clears_it() -> None:
    assert by_hand(47.0) > HOT_THRESHOLD * 3.0 > by_hand(1.0)
    slow, fast = replace(POINT, rg_off=47.0), replace(POINT, rg_off=1.0)
    raised = guard.induced_checks(PART, slow)
    assert [(c.level, c.topic) for c in raised] == [(guard.Level.caution, "gate")]
    assert guard.induced_checks(PART, fast) == []
    assert guard.induced_checks(PART, replace(slow, v_drive_off=-3.0)) == []
    lifted, _ = induced_gate_voltage(PART, replace(slow, v_drive_off=-3.0))
    # A lower off level also pulls the gate down harder, so the edge is no slower for it.
    assert lifted == pytest.approx(by_hand(47.0, -3.0), rel=1e-3)


def test_a_miller_clamp_holds_the_gate_through_the_chips_own_resistance_alone() -> None:
    inside = PART.switch.rg_internal or 0.0
    assert inside > 0
    clamped = replace(POINT, rg_off=47.0, miller_clamp=True)
    lifted, _ = induced_gate_voltage(PART, clamped)
    assert lifted == pytest.approx(by_hand(inside), rel=1e-3)
    assert guard.induced_checks(PART, clamped) == []


def test_the_drive_the_tool_chooses_fits_a_clamp_where_its_turn_off_resistor_would_let_the_gate_lift() -> None:
    from motionsim.recommend.gate import choose_gate_drive

    # A slow loop's overshoot asks a large turn-off resistor of a part this close to its supply.
    tight = replace(POINT, v_drive=None, rg_on=None, rg_off=None, l_loop=100e-9)
    chosen = choose_gate_drive(PART, tight, 60.0)
    assert chosen.op.rg_off is not None and by_hand(chosen.op.rg_off) > HOT_THRESHOLD * 3.0
    assert chosen.op.miller_clamp
    assert any("Miller clamp" in str(line) for line in chosen.lines)
    assert guard.induced_checks(PART, chosen.op, 60.0) == []
    # A resistor the user typed is theirs: no clamp is put on it, and the caution stands.
    typed = choose_gate_drive(PART, replace(tight, v_drive=10.0, rg_on=5.0, rg_off=47.0), 60.0)
    assert not typed.op.miller_clamp and guard.induced_checks(PART, typed.op, 60.0)
