"""A small flyback from a high bus, built, held to figures worked out by hand."""

from __future__ import annotations

import math

import pytest

from motionsim import guard
from motionsim.power import auxrail as aux
from motionsim.power import flybackbuilt as fb

# From a rectified mains (263 to 358 V): 15 V at 52 mA and 5 V at 340 mA, a switch of the 450 V
# input class (rated 720 V), in 40 °C air.
ASK = fb.Ask((263.0, 358.0), ((15.0, 0.052), (5.0, 0.34)), 450.0, 40.0)


def test_the_reflected_voltage_is_what_the_switch_s_rating_leaves() -> None:
    b = fb.built(ASK)
    # Nine tenths of 720 V is 648 V; under it the input's 358 V and one and a half times the
    # reflected voltage: (648 − 358) / 1.5 = 193.3 V, under the lowest input.
    assert b.reflected == pytest.approx(193.33, abs=0.01)
    (switch,) = [c for c in b.checks if c.topic == "switch"]
    assert switch.level == guard.Level.ok and "648 V" in switch.message
    # A low input holds it to the input itself: the switch is on at most as long as the secondaries give.
    low = fb.built(fb.Ask((70.0, 120.0), ASK.outputs, 450.0, 40.0))
    assert low.reflected == 70.0


def test_the_primary_stores_the_outputs_their_rectifiers_and_the_leakage_s_share() -> None:
    b = fb.built(ASK)
    # 15.5 V × 52 mA + 5.5 V × 340 mA = 2.676 W to the secondaries; the leakage keeps 2 % × 3
    # of what is stored: 2.676 / 0.94 = 2.847 W. Conducting half the period at 263 V:
    # 2 × 2.847 × (1/263 + 1/193.33) / 0.5 = 0.1022 A; 2 × 2.847 / (0.1022² × 65 kHz) = 8.39 mH.
    lo, hi = b.at
    assert lo.i_peak == pytest.approx(0.1022, rel=1e-3) and hi.i_peak == pytest.approx(lo.i_peak)
    assert b.henry == pytest.approx(8.386e-3, rel=1e-3)
    # The clamp burns 3 × 2 % of the 5.694 W the primary handles: 0.171 W. The rectifiers 0.196 W.
    assert lo.clamp == pytest.approx(0.1708, rel=1e-3)
    assert lo.rectifiers == pytest.approx(0.196)


def test_the_switch_loses_its_conduction_and_what_its_node_holds_in_the_valley() -> None:
    lo, hi = fb.built(ASK).at
    # At 263 V it is on 8.386 mH × 0.1022 A × 65 kHz / 263 V = 0.2118 of the period:
    # 6 Ω × 0.1022² × 0.2118 / 3 = 4.4 mW. Its node, 30 pF, is at 263 − 96.7 = 166.3 V in the
    # valley: ½ × 30 pF × 166.3² × 65 kHz = 27.0 mW.
    assert lo.duty == pytest.approx(0.2118, rel=1e-3)
    assert lo.switch == pytest.approx(0.004425 + 0.02697, rel=2e-3)
    # At 358 V the valley is at 261.3 V: 66.6 mW, and it is on for less.
    assert hi.switch == pytest.approx(
        6 * 0.1022**2 * (0.2118 * 263 / 358) / 3 + 0.5 * 30e-12 * 261.33**2 * 65e3, rel=2e-3
    )


def test_the_transformer_is_wound_and_its_loss_counted() -> None:
    b = fb.built(ASK)
    core = b.transformer
    assert core.level == guard.Level.ok and core.family.id == "supply_e"
    # The turns hold the flux at 1.2 times the peak current: N ≥ L × 1.2 × I / (B × Ae).
    least = b.henry * 1.2 * b.at[0].i_peak / (core.material.b_max * core.core.ae)
    assert core.turns >= math.ceil(least)
    assert 0 < b.at[0].transformer <= max(0.04 * 2.676, 0.1)
    assert b.loss == pytest.approx(max(x.switch + x.clamp + x.rectifiers + x.transformer + 0.03 for x in b.at))


def test_the_outputs_capacitors_hold_the_ripple_the_step_and_the_loop() -> None:
    b = fb.built(ASK)
    # The secondaries give for 8.386 mH × 0.1022 A × 65 kHz / 193.33 V = 0.2881 of the period.
    # On 5 V: its peak is 2 × 0.34 / 0.2881 = 2.36 A, 23.6 mV across 10 mΩ; the 26.4 mV left ask
    # 0.34 A × 0.7119 / (65 kHz × 26.4 mV) = 141 µF: 150 µF, which gives 24.8 + 23.6 mV = 0.97 %.
    assert b.farads[1] == pytest.approx(150e-6)
    assert b.ripple == pytest.approx(0.0097, abs=2e-4)
    # The loop on the first output, closed at 6.5 kHz: 63° with the optocoupler's pole at 20 kHz.
    f_load = 2 * 0.052 / (2 * math.pi * 15 * b.farads[0])
    by_hand = (
        90 + math.degrees(math.atan(5)) - math.degrees(math.atan(6500 / f_load)) - math.degrees(math.atan(6500 / 20e3))
    )
    assert b.margin == pytest.approx(by_hand) and b.margin > 45
    assert all(c.level == guard.Level.ok for c in b.checks)


def test_a_switch_that_cannot_stand_the_input_fails() -> None:
    # 700 V in on the 450 V class: the reflected voltage cannot be less than nothing.
    b = fb.built(fb.Ask((600.0, 700.0), ASK.outputs, 450.0, 40.0))
    (switch,) = [c for c in b.checks if c.topic == "switch"]
    assert switch.level == guard.Level.fail


def test_a_flyback_rail_carries_its_parts_and_heats_its_package_with_the_switch_alone() -> None:
    rail = aux.flyback((263.0, 358.0), list(ASK.outputs), 40.0, [], aux.How("clamped"))
    b = fb.built(ASK)
    assert [p.id for p in rail.parts] == ["transformer", "clamp", "rectifiers", "capacitors"]
    assert rail.loss == pytest.approx(b.loss)
    assert rail.tj == pytest.approx(40 + max(x.switch + 0.03 for x in b.at) * 50)
    assert 0.78 < rail.efficiency < 0.86


def test_an_active_clamp_gives_the_leakage_s_energy_back_and_empties_the_node() -> None:
    b = fb.built(ASK)
    for was, now in zip(b.at, fb.active(b), strict=True):
        # A tenth of the clamp's loss is left; the node's ½ C V² in the valley is gone; 20 mW drives it.
        valley = max(was.v - 0.5 * b.reflected, 0.0)
        assert now.clamp == pytest.approx(0.1 * was.clamp)
        assert now.switch == pytest.approx(was.switch - 0.5 * 30e-12 * valley**2 * was.f + 0.02)
        assert (now.rectifiers, now.transformer) == (was.rectifiers, was.transformer)
