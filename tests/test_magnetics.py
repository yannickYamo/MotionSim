"""An inductor's design, held to figures worked out by hand: its flux, gap, core and copper loss,
and the core chosen for a duty."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim import guard
from motionsim.power import magnetics as mag
from motionsim.power.magnetics import coreloss, winding

E42 = next(c for c in mag.CORES if c.name == "E42/21/15")
DUTY = mag.Duty(1e-3, 5.0, 3.0, 1.0, 50e3)


def test_a_wound_core_s_flux_and_gap() -> None:
    # 1 mH, 5 A peak, 3 A rms, 1 A ripple at 50 kHz, 100 turns on an E42/21/15 (178 mm², 97 mm,
    # 17,300 mm³, a 180 mm² window, 88 mm a turn).
    d = mag.wound(E42, 100, DUTY)
    # Peak flux 1 mH × 5 A / (100 × 178 mm²) = 0.2809 T; the swing 1 mH × 1 A / (100 × 178 mm²) = 56.2 mT.
    assert d.b_peak == pytest.approx(0.28090, rel=1e-4)
    assert d.b_swing == pytest.approx(0.056180, rel=1e-4)
    # Gap: µ0 × 100² × 178 mm² / 1 mH − 97 mm / 2000 = 2.2368 − 0.0485 = 2.188 mm.
    assert d.gap == pytest.approx(2.188e-3, rel=1e-3)
    assert d.level == guard.Level.ok


def test_a_wound_core_s_copper_loss_part_by_part() -> None:
    d = mag.wound(E42, 100, DUTY)
    # Copper a turn: 0.35 × 180 mm² / 100 = 0.63 mm², so 80 strands of 0.1 mm (0.00785 mm² each).
    assert d.winding is not None and d.winding.strands == 80
    # DC: 2.3e-8 × 100² × 0.088 / (0.35 × 180 mm²) = 0.3213 Ω.
    assert d.winding.r_dc == pytest.approx(0.3213, rel=1e-3)
    # The ripple's square is 1²/12 = 0.0833 A²; the rest of 3² = 9 A² is steady: 8.9167 A² × 0.3213 Ω = 2.865 W.
    # The ripple's first part, 4/(π² √2) = 0.2866 A rms at 50 kHz, meets 1.385 times the DC resistance
    # (litz: 1 + (π × 2π 50 kHz × µ0 × 100 × 80)² × (0.1 mm)⁶ / (768 × (2.3e-8)² × (25.1 mm)²), the bobbin's
    # window 25.1 mm broad): 0.0821 × 1.385 × 0.3213 = 0.0365 W. The third, a ninth of it at 150 kHz, meets
    # 4.46 times: 0.0015 W. With the parts past them: 0.040 W.
    assert d.winding.fr(50e3) == pytest.approx(1.385, rel=2e-3)
    assert d.p_copper == pytest.approx(2.865 + 0.040, rel=2e-3)


def test_a_wound_core_s_loss_in_the_core_factor_by_factor() -> None:
    d = mag.wound(E42, 100, DUTY)
    # A sine of the same swing would lose 2 × (50 kHz)^1.4 × (28.09 mT)^2.5 × 17,300 mm³ = 0.01734 W.
    as_sine = 2.0 * 50e3**1.4 * 0.02809**2.5 * 17300e-9
    assert as_sine == pytest.approx(0.01734, rel=2e-3)
    # A triangle of equal halves loses less than the sine by the equation's own ratio.
    shape = coreloss.triangle(mag.FERRITE, 50e3, 0.05618) / coreloss.sine(mag.FERRITE, 50e3, 0.02809)
    assert 0.8 < shape < 1.0
    # The steady flux under the swing, 280.9 − 28.1 = 252.8 mT of the 390 mT it saturates at: 1 + 4 × 0.648² = 2.68.
    steady = 1 + 4 * ((0.28090 - 0.02809) / 0.39) ** 2
    assert steady == pytest.approx(2.681, rel=1e-3)
    # Its temperature: the rise over 40 °C leaves it short of the 100 °C where it loses least.
    warm = 1 + 1e-4 * (40 + d.rise - 100) ** 2
    assert d.p_core == pytest.approx(as_sine * shape * steady * warm, rel=1e-3)


def test_the_rise_is_the_usual_fit_on_the_surface() -> None:
    d = mag.wound(E42, 100, DUTY)
    # Area product 1.78 cm² × 1.80 cm² = 3.204 cm⁴; surface 33.8 √3.204 = 60.5 cm².
    assert E42.surface * 1e4 == pytest.approx(60.50, rel=1e-3)
    assert d.rise == pytest.approx(450 * (d.loss / 60.50) ** 0.826, rel=1e-3)
    # In a cabinet's air stream: the loss over 40 W/m²K of that surface.
    moving = mag.wound(E42, 100, mag.Duty(1e-3, 5.0, 3.0, 1.0, 50e3, moving_air=True))
    assert moving.rise == pytest.approx(moving.loss / (40 * 60.50e-4), rel=1e-3)


def test_too_few_turns_saturate_the_ferrite() -> None:
    # 50 turns: 0.562 T against 0.30 T.
    assert mag.wound(E42, 50, DUTY).checks[0].level == guard.Level.fail


def test_a_gap_past_a_tenth_of_the_path_is_refused() -> None:
    # 10 mH at 20 A on an E42/21/15: 400 turns hold the flux, and need µ0 × 400² × 178 mm² / 10 mH = 3.6 mm
    # of gap, which the 97 mm path allows; 5 mH at 40 A on 400 turns needs 7.1 mm less 0.05, which it allows
    # too; 1 mH at 200 A on 400 turns needs 35.7 mm, which it does not.
    assert mag.wound(E42, 400, mag.Duty(5e-3, 40.0, 1.0, 0.1, 50e3)).checks[1].level == guard.Level.ok
    far = mag.wound(E42, 400, mag.Duty(1e-3, 200.0, 1.0, 0.1, 50e3)).checks[1]
    assert far.level == guard.Level.fail and "over a tenth" in far.message


def test_each_way_proposes_its_smallest_core_that_carries_the_duty() -> None:
    ways = {d.family.id: d for d in mag.designs(DUTY)}
    assert set(ways) == {"e", "planar", "toroid", "c"}
    d = ways["e"]
    assert d.level == guard.Level.ok
    smaller = [c for c in mag.FAMILIES[0].cores if c.box < d.core.box]
    for core in smaller:
        for material in mag.FAMILIES[0].materials:
            least = max(math.ceil(1e-3 * 5.0 / (material.b_max * core.ae)), 1)
            assert all(
                mag.wound(core, max(round(least * k), least), DUTY, material).level != guard.Level.ok
                for k in mag.TURNS_TRIED
            )


def test_the_way_that_takes_least_room_is_proposed() -> None:
    ways = mag.designs(DUTY)
    passing = [d for d in ways if d.level == guard.Level.ok]
    assert mag.proposed(DUTY) is ways[0] and ways[0].volume == min(d.volume for d in passing)
    assert mag.inductor(1e-3, 5.0, 3.0, 1.0, 50e3) is ways[0]


def test_a_powder_s_turns_still_make_the_inductance_at_the_peak() -> None:
    (d,) = [d for d in mag.designs(DUTY) if d.family.id == "toroid"]
    core, n = d.core, d.turns
    h = n * 5.0 / core.le
    mu = 60 / (1 + (h / 7560) ** 1.5)
    assert 4e-7 * math.pi * mu * n**2 * core.ae / core.le >= 1e-3
    # One turn fewer would not.
    h = (n - 1) * 5.0 / core.le
    assert 4e-7 * math.pi * 60 / (1 + (h / 7560) ** 1.5) * (n - 1) ** 2 * core.ae / core.le < 1e-3
    # Its flux at the peak is its permeability under each field up to that one, added up: more than the
    # permeability left at the peak times the field, which is the slope there and not the ratio.
    h = n * 5.0 / core.le
    steps = [(k + 0.5) / 20000 * h for k in range(20000)]
    flux = 4e-7 * math.pi * 60 * sum(1 / (1 + (x / 7560) ** 1.5) for x in steps) * h / 20000
    assert d.b_peak == pytest.approx(flux, rel=1e-4)
    assert d.b_peak > 4e-7 * math.pi * mu * h
    # With next to no field it is µ0·µr·H.
    assert mag.POWDER.flux(1.0) == pytest.approx(4e-7 * math.pi * 60, rel=1e-4)


def test_a_powder_ring_driven_far_past_its_knee_fails_its_flux() -> None:
    # 150 A through 52 turns on a large ring: 2.5 times the field that halves its permeability.
    core = next(c for c in mag.TOROIDS if c.name == "T165/102/32")
    h = 52 * 150 / core.le
    assert h > 2 * 7560
    assert mag.POWDER.flux(h) > 0.6  # where the slope times the field would say under 0.3 T
    assert mag.POWDER.flux(4 * 7560) > mag.POWDER.b_max


def test_a_ring_sheds_heat_from_the_surface_a_powder_ring_has() -> None:
    core = next(c for c in mag.TOROIDS if c.name == "T40/24/15")
    # Area product: Ae = 15 × 8 mm², window π·12² mm²; 32.5 cm² for each √cm⁴.
    ap = (15e-3 * 8e-3) * (math.pi * 12e-3**2) * 1e8
    assert core.surface * 1e4 == pytest.approx(32.5 * math.sqrt(ap), rel=1e-9)


def test_a_part_over_what_its_winding_stands_fails_however_small_its_rise() -> None:
    from motionsim.power.magnetics.thermal import Air, rise_check

    assert rise_check(50, Air(85, True)).level == guard.Level.fail  # 135 °C
    assert rise_check(50, Air(40, True)).level == guard.Level.ok
    assert rise_check(80, Air(40, True)).level == guard.Level.caution  # 120 °C, over the 60 K it is built to


def test_a_duty_past_every_core_says_so() -> None:
    d = mag.inductor(50e-3, 40.0, 30.0, 5.0, 20e3)
    assert d.level == guard.Level.fail


def test_a_design_on_another_duty_keeps_its_core_turns_and_gap() -> None:
    d = mag.proposed(DUTY)
    lighter = mag.at(d, mag.Duty(1e-3, 2.0, 1.0, 1.0, 50e3))
    assert (lighter.core, lighter.turns, lighter.gap) == (d.core, d.turns, d.gap)
    assert lighter.p_copper < d.p_copper and lighter.b_peak < d.b_peak


def test_a_ripple_that_rides_a_slow_cycle_is_the_mean_of_its_instants() -> None:
    # Half the cycle at the full ripple and half at none loses half the core loss of the full ripple
    # throughout, before the temperature and the steady flux are counted.
    full = mag.wound(E42, 100, mag.Duty(1e-3, 5.0, 3.0, 1.0, 50e3, profile=((1.0, 0.5),)))
    half = mag.wound(E42, 100, mag.Duty(1e-3, 5.0, 3.0, 1.0, 50e3, profile=((1.0, 0.5), (0.0, 0.5))))
    assert half.p_core / half.material.warmth(40 + half.rise) == pytest.approx(
        0.5 * full.p_core / full.material.warmth(40 + full.rise), rel=1e-9
    )
    assert full.p_core == pytest.approx(mag.wound(E42, 100, DUTY).p_core, rel=1e-12)


def test_a_current_given_by_its_samples_is_read_as_it_is() -> None:
    # A triangle of 1 A on a steady 2.9861 A (so 3 A rms), by its samples: the copper loses what the triangle
    # said by its ripple loses, and the core what that triangle loses on the steady flux of 2.9861 A.
    n = 720
    tri = np.array([math.sqrt(9 - 1 / 12) + (abs(2 * (k + 0.5) / n - 1) - 0.5) for k in range(n)])
    by_wave = mag.wound(E42, 100, mag.Duty(1e-3, 5.0, 3.0, 1.0, 50e3, wave=tuple(tri)))
    by_ripple = mag.wound(E42, 100, DUTY)
    assert by_wave.p_copper == pytest.approx(by_ripple.p_copper, rel=2e-3)
    per_amp = 1e-3 / (100 * E42.ae)
    in_core = coreloss.wave(mag.FERRITE, 50e3, per_amp * tri)
    assert in_core == pytest.approx(coreloss.triangle(mag.FERRITE, 50e3, per_amp * 1.0), rel=1e-2)
    assert winding.sampled(tri, 50e3)[0] == pytest.approx(9 - 1 / 12, rel=1e-6)
    steady = 1 + 4 * (per_amp * math.sqrt(9 - 1 / 12) / 0.39) ** 2
    warm = 1 + 1e-4 * (40 + by_wave.rise - 100) ** 2
    assert by_wave.p_core == pytest.approx(in_core * E42.ve * steady * warm, rel=1e-3)
