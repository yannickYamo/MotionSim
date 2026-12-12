"""A small buck's inductor, output capacitors and loop, held to figures worked out by hand."""

from __future__ import annotations

import math

import pytest

from motionsim import guard
from motionsim.power import auxrail as aux
from motionsim.power import buckfilter
from motionsim.power.magnetics import inductors
from motionsim.power.magnetics.cores import MOULDED

# A 48 V pack (36 to 54.6 V) bucked to 12 V at 0.5 A, switched at 500 kHz, in 40 °C air.
ASK = buckfilter.Ask((36.0, 54.6), 12.0, 0.5, 500e3, 40.0)


def test_the_inductor_is_sized_for_three_tenths_of_the_load_at_the_highest_input() -> None:
    f = buckfilter.proposed(ASK)
    # 12 V × (1 − 12/54.6) / (0.3 × 0.5 A × 500 kHz) = 124.8 µH; the next E6 value is 150 µH,
    # whose ripple is 12 × 0.7802 / (150 µH × 500 kHz) = 0.1248 A.
    assert f.henry == pytest.approx(150e-6)
    # A rail lighter than 0.2 A is sized as for 0.2 A: 312 µH, 330 µH taken.
    light = buckfilter.proposed(buckfilter.Ask((36.0, 54.6), 12.0, 0.05, 500e3, 40.0))
    assert light.henry == pytest.approx(330e-6)


def test_the_capacitors_hold_the_ripple_and_a_step_of_half_the_load() -> None:
    f = buckfilter.proposed(ASK)
    # For the step: 0.25 A / (2π × 50 kHz × 0.36 V) = 2.21 µF held, 3.68 µF marked at six tenths:
    # the next E6 value is 4.7 µF, rated 25 V for twice the rail. It holds 2.82 µF.
    assert f.farad == pytest.approx(4.7e-6) and f.v_rated == 25.0
    # Ripple: 0.1248 A / (8 × 500 kHz × 2.82 µF) + 0.1248 A × 5 mΩ = 11.07 + 0.62 mV.
    assert f.ripple == pytest.approx(11.69e-3, rel=2e-3)
    # Step: 0.25 A / (2π × 50 kHz × 2.82 µF) = 282 mV, under 3 % of 12 V.
    assert f.step == pytest.approx(0.2822, rel=1e-3)
    assert all(c.level == guard.Level.ok for c in f.checks)


def test_the_loop_s_margin_is_the_least_over_the_input_s_range() -> None:
    f = buckfilter.proposed(ASK)
    # The ramp: at the longest duty, 1/3, half the falling slope already holds Q under 1.
    assert f.ramp == 0.5
    # At 54.6 V: Q = 1 / (π (0.7802 + 0.5 × 0.2198 − 0.5)) = 0.816; at a fifth of half the
    # switching frequency the resonance lags atan(0.2 / 0.816 / 0.96) = 14.3°. The load's pole
    # is at 0.5 / (2π × 12 × 2.82 µF) = 2.35 kHz: 87.3° at 50 kHz. With the zero's 78.7° and the
    # pole at 250 kHz's 11.3°: 90 + 78.7 − 87.3 − 11.3 − 14.3 = 55.8°. At 36 V it is 57.8°.
    assert f.margin == pytest.approx(55.75, abs=0.1)
    assert buckfilter.margin(ASK, 36.0, 2.82e-6, 0.5) == pytest.approx(57.76, abs=0.1)
    assert f.crossover == 50e3


def test_the_ramp_grows_with_the_longest_duty_to_hold_the_resonance() -> None:
    # At a duty of 0.9: (1/π − 0.5 + 0.9) / 0.9 = 0.798 of the falling slope, for Q = 1.
    ramp = buckfilter.ramp_for(0.9)
    assert ramp == pytest.approx(0.798, abs=1e-3)
    assert 1 / (math.pi * ((1 - 0.9) + ramp * 0.9 - 0.5)) == pytest.approx(buckfilter.Q_MOST)
    assert buckfilter.ramp_for(0.2) == 0.5


def test_the_inductor_taken_is_the_smallest_that_passes_within_its_share_of_the_loss() -> None:
    f = buckfilter.proposed(ASK)
    most = 0.04 * 12.0 * 0.5
    built = inductors.Duty(
        150e-6, 1.5 * 0.5 + 0.12484 / 2, math.hypot(0.5, 0.12484 / math.sqrt(12)), 0.12484, 500e3, 40.0, 12 / 54.6
    )
    taken = inductors.small(built, most)
    assert taken.core.name == f.inductor.core.name and taken.level == guard.Level.ok and taken.loss <= most
    smaller = [c for c in MOULDED.cores if c.box < taken.core.box]
    assert smaller, "the smallest was taken: nothing shows the choice"
    for core in smaller:
        tried = [
            inductors.wound(core, n, built, MOULDED.materials[0], MOULDED)
            for n in inductors._turns(core, built, MOULDED.materials[0])
        ]
        assert all(d.level != guard.Level.ok or d.loss > most for d in tried), core.name


def test_a_moulded_inductor_stands_where_its_class_is_rated() -> None:
    # A part of 8 × 8 × 4 mm and 100 µH is rated about 1 A for a rise of 40 K with about 0.35 Ω.
    # This one errs careful: more resistance and a higher rise, within a factor of two.
    core = next(c for c in MOULDED.cores if c.name == "moulded 8 × 8 × 4")
    duty = inductors.Duty(100e-6, 1.0, 1.0, 0.01, 500e3, 25.0)
    d = min(
        (
            inductors.wound(core, n, duty, MOULDED.materials[0], MOULDED)
            for n in inductors._turns(core, duty, MOULDED.materials[0])
        ),
        key=lambda x: x.loss,
    )
    assert 0.35 <= d.winding.r_dc <= 0.70
    assert 40 <= d.rise <= 80


def test_a_buck_rail_carries_its_parts_their_loss_and_their_room() -> None:
    rail = aux.buck("x", "x", (36.0, 54.6), aux.Output(12.0, 0.5, []), 40.0, aux.How("buck"))
    f = buckfilter.proposed(ASK)
    assert [p.id for p in rail.parts] == ["inductor", "capacitors"]
    assert rail.parts[0].loss == pytest.approx(max(f.loss)) and rail.volume == pytest.approx(f.volume)
    assert {"ripple", "load step", "loop"} <= {c.topic for c in rail.checks}
    assert rail.figures["margin"] == pytest.approx(f.margin)


def test_a_power_stage_is_not_offered_a_moulded_inductor() -> None:
    from motionsim.power.magnetics.cores import FAMILIES

    assert MOULDED not in FAMILIES
