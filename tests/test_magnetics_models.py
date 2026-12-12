"""The loss models under a magnetic part, each held to a case worked out another way: the core's
loss for a waveform against Steinmetz's law and the triangle's closed form; a layer's AC
resistance against Dowell's figures; litz against its formula by hand; the materials and the
cores against their own figures; a transformer against its flux and its copper by hand."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim import guard
from motionsim.power import magnetics as mag
from motionsim.power.magnetics import coreloss, winding
from motionsim.power.magnetics import transformers as transformer
from motionsim.power.magnetics.cores import C_CORES, PLANAR_CORES, TOROIDS


@pytest.mark.parametrize("material", list(mag.MATERIALS.values()), ids=list(mag.MATERIALS))
def test_a_sine_by_its_samples_loses_what_steinmetz_says(material) -> None:
    # The equation is built to give Steinmetz's law back for a sine: here the sine is given by its samples.
    theta = 2 * np.pi * (np.arange(20000) + 0.5) / 20000
    by_samples = coreloss.wave(material, 80e3, 0.12 * np.sin(theta))
    assert by_samples == pytest.approx(material.k * 80e3**material.alpha * 0.12**material.beta, rel=1e-4)


def test_a_triangle_is_the_closed_form_and_a_square_wave_s_flux() -> None:
    m = mag.FERRITE
    # k_i ΔB^β f^α (D^(1−α) + (1−D)^(1−α)), with k_i from the integral of |cos|^α done by a sum.
    theta = 2 * np.pi * (np.arange(200000) + 0.5) / 200000
    integral = float((np.abs(np.cos(theta)) ** m.alpha).mean()) * 2 * np.pi
    ki = m.k / ((2 * np.pi) ** (m.alpha - 1) * integral * 2 ** (m.beta - m.alpha))
    for duty in (0.5, 0.2, 0.9):
        by_hand = ki * 0.2**m.beta * 1e5**m.alpha * (duty ** (1 - m.alpha) + (1 - duty) ** (1 - m.alpha))
        assert coreloss.triangle(m, 1e5, 0.2, duty) == pytest.approx(by_hand, rel=1e-5)
    # A lopsided triangle loses more than an even one: its fast side moves the flux faster.
    assert coreloss.triangle(m, 1e5, 0.2, 0.1) > coreloss.triangle(m, 1e5, 0.2, 0.5)
    # A flux that rests for half the period and moves in the other half (a bridge at half its duty).
    resting = coreloss.pieces(m, 1e5, 0.2, (0.25, 0.25))
    assert resting == pytest.approx(coreloss.triangle(m, 2e5, 0.2) / 2, rel=1e-9)


def test_dowell_s_figures() -> None:
    # One layer a skin depth thick: (sinh 2 + sin 2) / (cosh 2 − cos 2) = 4.5362 / 4.1783 = 1.0857.
    assert winding.dowell(1.0, 1) == pytest.approx(1.0857, rel=1e-4)
    # Two such layers add 2 (4 − 1)/3 × (sinh 1 − sin 1) / (cosh 1 + cos 1) = 2 × 0.16018: 1.4060.
    assert winding.dowell(1.0, 2) == pytest.approx(1.4060, rel=1e-4)
    # Thin layers: 1 + (5 m² − 1)/45 Δ⁴, here and across the place the closed form is left for the series.
    assert winding.dowell(0.2, 10) == pytest.approx(1 + 499 / 45 * 0.2**4, rel=2e-3)
    assert winding.dowell(0.0499, 30) == pytest.approx(winding.dowell(0.0501, 30), rel=1e-3)
    # A thick single layer carries its current in one skin depth: the ratio itself.
    assert winding.dowell(6.0, 1) == pytest.approx(6.0, rel=1e-4)
    # Copper's skin depth at 100 kHz and 100 °C: √(2.3e-8 / (π × 1e5 × 4πe-7)) = 0.241 mm.
    assert winding.skin(1e5) == pytest.approx(0.2414e-3, rel=1e-3)


def test_litz_by_hand_and_a_board_s_layers() -> None:
    # 20 turns of 400 strands of 0.1 mm across 20 mm at 200 kHz:
    # 1 + (π × 2π 2e5 × 4πe-7 × 20 × 400)² × 1e-24 / (768 × 5.29e-16 × 4e-4) = 1 + 1.5758e-15/1.6251e-16... by parts:
    w = 2 * math.pi * 2e5
    top = (math.pi * w * 4e-7 * math.pi * 20 * 400) ** 2 * (1e-4) ** 6
    assert winding.litz(2e5, 20, 400, 1e-4, 20e-3) == pytest.approx(1 + top / (768 * (2.3e-8) ** 2 * (20e-3) ** 2))
    # A planar E32's window is 9.3 mm by 3.2 mm: 11 board layers of 70 µm fit (0.27 mm each). Six turns go
    # one a layer, 8.7 mm wide (9.3 less two 0.3 mm edges), and the window does not hold them twice over.
    e32 = next(c for c in PLANAR_CORES if "E32" in c.name)
    six = winding.wind("board", 6, winding.Room(e32, 0.25, 1e5))
    assert (six.layers, six.fits) == (6, True)
    assert six.r_dc == pytest.approx(2.3e-8 * 6 * e32.mlt / (8.7e-3 * 70e-6), rel=1e-6)
    # Three turns go one a layer, and three layers in parallel on each: a third of the resistance a turn.
    three = winding.wind("board", 3, winding.Room(e32, 0.25, 1e5))
    assert three.layers == 9 and three.r_dc == pytest.approx(six.r_dc / 6, rel=1e-6)
    # Sixty turns want six a layer, 1.2 mm tracks; six hundred do not fit.
    assert winding.wind("board", 60, winding.Room(e32, 0.25, 1e5)).fits
    assert not winding.wind("board", 600, winding.Room(e32, 0.25, 1e5)).fits


def test_a_triangle_s_parts_carry_its_whole_square() -> None:
    for duty in (0.5, 0.15):
        parts = winding.triangle(2.0, duty, 1e5)
        assert sum(rms**2 for _, rms in parts) == pytest.approx(2.0**2 / 12, rel=1e-9)
        # The first is ripple × sin(πD) / (√2 π² D (1 − D)).
        first = 2.0 * math.sin(math.pi * duty) / (math.sqrt(2) * math.pi**2 * duty * (1 - duty))
        assert parts[0] == pytest.approx((1e5, first))
    # The same by its samples.
    n = 4096
    tri = np.array([abs(2 * (k + 0.5) / n - 1) for k in range(n)]) * 2.0
    steady_sq, parts = winding.sampled(tri, 1e5)
    assert steady_sq == pytest.approx(1.0, rel=1e-6)
    assert parts[0][1] == pytest.approx(winding.triangle(2.0, 0.5, 1e5)[0][1], rel=1e-4)


def test_the_materials_own_figures() -> None:
    # The 100 kHz ferrite: 2 × (1e5)^1.4 × 0.2^2.5 = 358 kW/m³ at 100 kHz and 200 mT, hot; half again at 30 °C.
    assert coreloss.sine(mag.FERRITE, 1e5, 0.2) == pytest.approx(358e3, rel=5e-3)
    assert mag.FERRITE.warmth(100) == 1.0 and mag.FERRITE.warmth(30) == pytest.approx(1.49)
    # The 500 kHz one: about 90 kW/m³ at 500 kHz and 50 mT.
    assert coreloss.sine(mag.FERRITE_HF, 5e5, 0.05) == pytest.approx(90e3, rel=0.1)
    # The powder: about 540 kW/m³ at 100 kHz and 100 mT; half its permeability at 7.56 kA/m, 80 % at 3 kA/m.
    assert coreloss.sine(mag.POWDER, 1e5, 0.1) == pytest.approx(540e3, rel=0.02)
    assert mag.POWDER.mu(7560) == pytest.approx(30.0) and mag.POWDER.mu(3000) == pytest.approx(48.0, rel=0.01)
    # The amorphous strip: 6.5 W/kg × f[kHz]^1.51 × B^1.74 at 7,180 kg/m³: 10.9 W/kg at 20 kHz and 100 mT.
    assert coreloss.sine(mag.AMORPHOUS, 2e4, 0.1) / 7180 == pytest.approx(6.5 * 20**1.51 * 0.1**1.74, rel=2e-3)
    # A material with no steady-flux figure or temperature figure is not moved by either.
    assert mag.AMORPHOUS.biased(1.0) == 1.0 and mag.POWDER.warmth(20) == 1.0
    assert mag.FERRITE.biased(0.195) == pytest.approx(2.0)


def test_the_cores_own_figures() -> None:
    # A ring 40 mm across with a 24 mm bore, 15 mm high: 15 × 8 = 120 mm²; a path of π × 16 / ln(40/24) = 98.4 mm.
    ring = next(c for c in TOROIDS if c.name == "T40/24/15")
    assert ring.ae == pytest.approx(120e-6) and ring.le == pytest.approx(98.4e-3, rel=1e-3)
    assert ring.wa == pytest.approx(math.pi * 24e-3**2 / 4) and ring.breadth == pytest.approx(math.pi * 24e-3)
    # A cut core with a 16 mm leg 25 mm deep, a 20 mm by 70 mm window: 16 × 25 × 0.82 = 328 mm²,
    # a path of 2 × 90 + π × 16 = 230.3 mm.
    cut = next(c for c in C_CORES if c.name == "C16/20/70/25")
    assert cut.ae == pytest.approx(328e-6) and cut.le == pytest.approx(230.27e-3, rel=1e-4)
    assert (cut.breadth, cut.height) == pytest.approx((70e-3, 20e-3))
    # Two side by side: twice the area and the volume, a turn longer by twice the depth, a box deeper by one.
    two = cut.stacked(2)
    assert (two.ae, two.ve, two.wa) == pytest.approx((2 * cut.ae, 2 * cut.ve, cut.wa))
    assert two.mlt == pytest.approx(cut.mlt + 50e-3)
    assert two.box == pytest.approx(cut.box * (65 + 25) / 65)
    # A planar E32 with its plate: a box 31.75... taken from its name as 32 × (20 + 2 × 9.3) × (2 × 6 − 3.2) mm.
    e32 = next(c for c in PLANAR_CORES if "E32" in c.name)
    assert e32.box == pytest.approx(32e-3 * 38.6e-3 * 8.8e-3) and e32.height == pytest.approx(3.2e-3)
    # Its surface is that box's: the two faces and the four sides.
    assert e32.surface == pytest.approx(2 * 32e-3 * 38.6e-3 + 2 * (32e-3 + 38.6e-3) * 8.8e-3, rel=1e-9)
    # In each series a larger size has more area product.
    for series in (mag.E_CORES, PLANAR_CORES, TOROIDS, C_CORES):
        products = [c.ae * c.wa for c in series]
        assert products == sorted(products)


E55 = next(c for c in mag.E_CORES if c.name == "E55/28/21")


def test_a_transformer_s_flux_copper_and_magnetising_by_hand() -> None:
    # 400 V square at 100 kHz on 20 turns of an E55/28/21 (353 mm², 124 mm, 43,700 mm³, a 280 mm² window,
    # 115 mm a turn), 20 to 10, 10 A and 20 A as sines.
    feed = transformer.Feed(400.0, 2.0, 100e3, 10.0, 20.0)
    d = transformer.wound(transformer.Build(E55, mag.FERRITE, mag.FAMILIES[0], 20, 10), feed)
    # Peak flux 400 / (4 × 1e5 × 20 × 353 mm²) = 141.6 mT.
    assert d.b_peak == pytest.approx(0.14164, rel=1e-4)
    # Each side has half the window: 0.35 × 140 mm² = 49 mm² of copper, 2.45 mm² a turn on side a
    # (311 strands of 0.1 mm) and 4.9 mm² on side b (623).
    r_a = 2.3e-8 * 20**2 * 0.115 / 49e-6
    r_b = 2.3e-8 * 10**2 * 0.115 / 49e-6
    breadth = math.sqrt(3.5 * 280e-6)
    f_a = winding.litz(1e5, 20, 311, 1e-4, breadth)
    f_b = winding.litz(1e5, 10, 623, 1e-4, breadth)
    assert d.p_copper == pytest.approx(10**2 * r_a * f_a + 20**2 * r_b * f_b, rel=1e-3)
    # The core: a triangle of 283.3 mT peak to peak at 100 kHz, at its own temperature.
    cold = coreloss.triangle(mag.FERRITE, 1e5, 0.28329) * 43700e-9
    assert d.p_core == pytest.approx(cold * (1 + 1e-4 * (40 + d.rise - 100) ** 2), rel=1e-3)
    # Magnetising, ungapped: µ0 × 2000 × 20² × 353 mm² / 124 mm = 2.862 mH.
    assert d.magnetising == pytest.approx(2.862e-3, rel=1e-3)
    assert d.volume == E55.box


def test_a_transformer_s_turns_are_whole_and_near_the_ratio() -> None:
    d = transformer.proposed(transformer.Feed(390.0, 0.926, 100e3, 22.4, 20.8))
    assert d.level == guard.Level.ok and abs(d.turns_a / d.turns_b / 0.926 - 1) <= 0.05
    assert d.b_peak <= d.material.b_max
    # Whole turns too far from the ratio are refused by name.
    off = transformer.wound(
        transformer.Build(E55, mag.FERRITE, mag.FAMILIES[0], 20, 10), transformer.Feed(400.0, 2.5, 1e5, 1.0, 2.5)
    )
    assert [c.topic for c in off.checks if c.level == guard.Level.fail] == ["turns"]


def test_a_matrix_shares_the_voltage_and_the_current() -> None:
    # 800 V to 14 V at 100 kHz, 2.16 A and 123.7 A: one turn on side b, however built.
    feed = transformer.Feed(800.0, 800 / 14, 100e3, 2.16, 123.7)
    ways = transformer.designs(feed)
    assert {d.count for d in ways} == {1, 2, 4} and ways[0].level == guard.Level.ok
    build = transformer.Build(E55, mag.FERRITE, mag.FAMILIES[0], 28, 2)
    one = transformer.wound(transformer.Build(E55, mag.FERRITE, mag.FAMILIES[0], 56, 1), feed)
    four = transformer.wound(transformer.Build(E55, mag.FERRITE, mag.FAMILIES[0], 14, 1), feed, 4)
    # Each of four takes a quarter of the voltage on a quarter of the turns: the same flux.
    assert four.b_peak == pytest.approx(one.b_peak) and four.volume == 4 * one.volume
    # A matrix's magnetising inductances stand in series.
    assert four.magnetising == pytest.approx(4 * 4e-7 * math.pi * 2000 * 14**2 * E55.ae / E55.le)
    # A feed with a small current on side b is not weighed as a matrix.
    assert {d.count for d in transformer.designs(transformer.Feed(390.0, 0.926, 100e3, 22.4, 20.8))} == {1}
    assert transformer.wound(build, feed, 2).count == 2


def test_a_transformer_on_another_feed_keeps_its_build() -> None:
    feed = transformer.Feed(390.0, 0.926, 100e3, 22.4, 20.8)
    d = transformer.proposed(feed)
    light = transformer.at(d, transformer.Feed(390.0, 0.926, 100e3, 5.0, 4.6))
    assert (light.core, light.turns_a, light.turns_b) == (d.core, d.turns_a, d.turns_b)
    assert light.p_copper < d.p_copper / 10 and light.b_peak == d.b_peak
