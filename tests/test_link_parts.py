"""The DC link's parts, held to figures worked out by hand: an RC charge, the step the
contactor closes on, a fuse's ratings, a sensor's step."""

from __future__ import annotations

import math

import pytest

from motionsim import guard
from motionsim.errors import Refusal
from motionsim.power import link

# An 800 V pack of 0.1 Ω with 500 µF on its link, drawing 200 A for good and 500 A at the peak.
CAR = link.Source("battery", 800.0, 0.1, 200.0, 500.0)


def test_a_precharge_charges_to_95_percent_in_its_time_and_loses_what_the_link_stores() -> None:
    (pre, *_) = link.judged(CAR, 500e-6)
    # 0.3 s = ln 20 · (R + 0.1 Ω) · 500 µF, so R = 0.3 / (2.9957 · 5e-4) − 0.1 = 200.19 Ω.
    assert pre.figures["ohm"] == pytest.approx(0.3 / (math.log(20) * 500e-6) - 0.1, rel=1e-12)
    assert pre.figures["ohm"] == pytest.approx(200.19, abs=0.01)
    assert pre.figures["t95"] == pytest.approx(0.3, rel=1e-12)
    # Charging a capacitor through a resistor loses in it what the capacitor stores: ½·C·V² = 160 J.
    assert pre.figures["energy"] == pytest.approx(160.0, rel=1e-12)
    assert pre.figures["peak"] == pytest.approx(800 / 200.29, rel=1e-3)
    # The contactor closes on the last 5 %, 40 V, through the pack's 0.1 Ω and 1 mΩ of wiring.
    assert pre.figures["closing"] == pytest.approx(40 / 0.101, rel=1e-12)
    assert pre.level == guard.Level.ok and pre.assumed == ["the precharge's time"]


def test_without_a_precharge_the_contactor_is_asked_to_make_the_whole_inrush() -> None:
    (pre, switch, *_) = link.judged(CAR, 500e-6, link.Parts(precharge=False))
    assert pre.figures["inrush"] == pytest.approx(800 / 0.101, rel=1e-12)  # 7 921 A
    # The contactor is sized to half the 500 A peak, 250 A, and makes six times that, 1 500 A.
    assert switch.figures["rating"] == 250.0
    assert pre.level == guard.Level.fail and pre.checks[0].field == "link.precharge"


def test_the_contactor_and_the_fuse_are_the_class_s_next_ratings() -> None:
    blocks = {b.id: b for b in link.judged(CAR, 500e-6)}
    # 200 A for good, or half the 500 A peak: the next rating over 250 A is 250 A.
    assert blocks["contactor"].figures["rating"] == 250.0
    # A fuse carries 75 % of its rating for good and twice it for ten seconds:
    # 200 / 0.75 = 267 A and 500 / 2 = 250 A, so the next rating over 267 A, 315 A.
    assert blocks["fuse"].figures["rating"] == 315.0
    assert blocks["fuse"].figures["fault"] == pytest.approx(800 / 0.101)
    # 7 921 A is under the 20 kA a DC fuse of the class breaks.
    assert blocks["fuse"].level == guard.Level.ok
    # The peak is twice the contactor's rating, not past it.
    assert blocks["contactor"].level == guard.Level.ok
    # Sized to a pack's BMS limit where it is known: 500 A carried is a 500 A part.
    limited = link.Source("battery", 800.0, 0.1, 200.0, 500.0, 480.0)
    assert link.contactor(limited, link.Parts()).figures["rating"] == 500.0


def test_a_fuse_given_too_small_fails_where_it_is_given() -> None:
    (fuse,) = [b for b in link.judged(CAR, 500e-6, link.Parts(fuse_a=200)) if b.id == "fuse"]
    assert fuse.level == guard.Level.fail and {c.topic for c in fuse.checks if c.level} == {"current", "peak"}
    assert fuse.assumed == []


def test_a_short_on_a_stiff_pack_is_past_what_the_fuse_breaks() -> None:
    stiff = link.Source("battery", 800.0, 0.02, 200.0, 500.0)
    (fuse,) = [b for b in link.judged(stiff, 500e-6) if b.id == "fuse"]
    # 800 V over 21 mΩ is 38 kA.
    assert fuse.figures["fault"] == pytest.approx(800 / 0.021)
    assert fuse.level == guard.Level.caution


def test_the_sensor_reads_half_again_over_the_peak_and_resolves_its_step() -> None:
    (sense,) = [b for b in link.judged(CAR, 500e-6) if b.id == "sensing"]
    assert sense.figures["full_scale"] == 750.0
    assert sense.figures["step"] == pytest.approx(1500 / 4096)  # 0.366 A, 0.18 % of 200 A
    assert sense.level == guard.Level.ok


def test_a_link_without_capacitance_or_a_resistor_of_none_is_refused() -> None:
    with pytest.raises(Refusal):
        link.judged(CAR, 0.0)
    with pytest.raises(Refusal):
        link.judged(CAR, 500e-6, link.Parts(precharge_time=1e-6))


def test_a_mains_product_s_inrush_limiter_is_shorted_by_a_relay() -> None:
    washer = link.Source("mains", 1.1 * 230 * math.sqrt(2), 1.0, 3.0, 8.0)
    blocks = {b.id: b for b in link.judged(washer, 470e-6, link.Parts(sensing=False))}
    assert blocks["contactor"].name == "Relay" and blocks["contactor"].figures["rating"] == 5.0  # half of 8 A
    # The relay makes 6 × 5 A: half of it through 1.001 Ω is 15.0 V, under 5 % of 357.8 V, so it
    # closes at 1 − 15.0/357.8 = 95.8 %, ln(357.8/15.0) = 3.17 time constants in: the 0.5 s asked.
    pre = blocks["precharge"].figures
    step = 0.5 * 6 * 5.0 * 1.001
    assert pre["t_close"] == pytest.approx(0.5)
    assert pre["close_at"] == pytest.approx(1 - step / washer.v_max)
    assert pre["closing"] == pytest.approx(15.0) and blocks["precharge"].level == guard.Level.ok
    assert pre["t95"] == pytest.approx(0.5 * math.log(20) / math.log(washer.v_max / step))
    assert set(blocks) == {"precharge", "contactor", "fuse"}


def test_on_a_stiff_supply_the_precharge_waits_for_the_step_its_switch_makes() -> None:
    """A 325 V supply behind 50 mΩ: at 95 % its 2 A contactor would make 16 V / 51 mΩ = 319 A,
    against 12 A. Real products wait: it closes once half its make, 6 A × 51 mΩ = 0.306 V, is left."""
    stiff = link.Source("supply", 325.0, 0.05, 2.0, 4.0)
    pre = link.judged(stiff, 470e-6, link.Parts(sensing=False))[0]
    assert pre.id == "precharge" and pre.level == guard.Level.ok
    assert pre.figures["closing"] == pytest.approx(6.0)
    times = math.log(325.0 / (6.0 * 0.051))  # 6.97 time constants
    assert pre.figures["ohm"] == pytest.approx(0.3 / (times * 470e-6) - 0.05)
