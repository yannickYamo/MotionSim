"""An inverter on the grid through time: the loops that find its angle, the current it follows
the grid with, the link between the array, the battery and the grid, a tracker in its loop and
the loss of the grid, each held to a closed form or to figures worked by hand."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim.control import grid_loops as gl
from motionsim.errors import Refusal
from motionsim.solar import mppt
from motionsim.solar.array import Array
from motionsim.solar.modules import example

F_S = 16e3
ONE = gl.Grid(1, 230.0, 50.0)
THREE = gl.Grid(3, 400.0, 50.0)
# A 5 kW inverter on one phase and a 10 kW one on three: rated crests of 30.74 A and 20.41 A.
UNITS = {1: gl.inverter_for(5.0, ONE), 3: gl.inverter_for(10.0, THREE)}
WN = 2.0 * math.pi * 25.0  # the loops' natural frequency, rad/s
ZETA = 0.707


def _hold(p: float, q: float = 0.0, seconds: float = 0.06) -> gl.Asked:
    return gl.Asked(np.array([0.0, seconds]), np.array([p, p]), np.array([q, q]))


# ---------------------------------------------------------------------------------------------


def test_the_three_phase_loop_answers_a_small_jump_as_its_second_order_form() -> None:
    # Linearised, the angle's error after a jump of Δ is
    # −Δ e^(−ζωt) (cos ω_d t − ζ/√(1−ζ²) sin ω_d t).
    jump, at = 0.05, 0.01003
    run = gl.pll_through(gl.pll_tuned(THREE, F_S), THREE, (gl.Event(at, jump=jump),), 0.08)
    since = np.maximum(run.t - at, 0.0)
    wd = WN * math.sqrt(1.0 - ZETA**2)
    form = (
        -jump * np.exp(-ZETA * WN * since) * (np.cos(wd * since) - ZETA / math.sqrt(1.0 - ZETA**2) * np.sin(wd * since))
    )
    after = run.t > at + 1.0 / F_S
    assert np.max(np.abs(run.error[after] - form[after])) < 0.03 * jump
    assert np.max(np.abs(run.error[run.t < at])) < 1e-9


def test_a_loop_is_tuned_from_its_bandwidth() -> None:
    g = gl.pll_tuned(THREE, F_S, 30.0)
    wn = 2.0 * math.pi * 30.0
    assert g.kp == pytest.approx(2.0 * 0.707 * wn)
    assert g.ki * F_S == pytest.approx(wn * wn)
    assert g.v_nom == pytest.approx(400.0 * math.sqrt(2.0 / 3.0))
    assert gl.pll_tuned(ONE, F_S).v_nom == pytest.approx(230.0 * math.sqrt(2.0))
    with pytest.raises(Refusal):
        gl.pll_tuned(THREE, 1500.0)


def test_the_three_phase_loops_figures() -> None:
    found = gl.pll_figures(THREE, F_S)
    # The envelope of the form above, √2 e^(−ζωt) of 30°, is under 1° after ln(30 √2)/(ζω) = 34 ms.
    assert found.lock is not None and 0.015 < found.lock < 0.036
    assert found.steady < 1e-9
    # A loop with an integrator follows a step of the frequency with no error left.
    assert found.f_error < 1e-3
    # A fifth harmonic turns backwards: across the frame it is 5 % at six times the grid's
    # frequency, and the loop passes |k_p s + ω²| / |s² + k_p s + ω²| of it, 0.118 at s = j1885.
    s = 1j * 6.0 * 2.0 * math.pi * 50.0
    passed = abs((2.0 * ZETA * WN * s + WN**2) / (s * s + 2.0 * ZETA * WN * s + WN**2))
    assert passed == pytest.approx(0.118, abs=0.001)
    assert found.fifth == pytest.approx(0.05 * passed, rel=0.06)
    # A dip on every phase alike leaves nothing across the frame.
    assert found.dip < 1e-9


def test_the_quadrature_generator_stands_a_quarter_period_behind_at_its_frequency() -> None:
    g = gl.pll_tuned(ONE, F_S)
    pll = gl.SogiPll(g)
    worst_a = worst_b = 0.0
    for k in range(round(0.2 * F_S)):
        angle = 2.0 * math.pi * 50.0 * k / F_S
        pll.step(g.v_nom * math.cos(angle))
        if k >= round(0.18 * F_S):
            worst_a = max(worst_a, abs(pll.va - g.v_nom * math.cos(angle)))
            worst_b = max(worst_b, abs(pll.vb - g.v_nom * math.cos(angle - math.pi / 2.0)))
    assert worst_a < 1e-3 * g.v_nom and worst_b < 1e-3 * g.v_nom


def test_the_one_phase_loops_figures() -> None:
    found = gl.pll_figures(ONE, F_S)
    # The quadrature generator stands in the loop: it locks later than the three-phase one.
    assert found.lock is not None and 0.03 < found.lock < 0.12
    assert found.steady < 1e-3
    assert found.f_error < 0.02
    # The generator is a band pass around the grid's frequency: less of a fifth harmonic is left.
    assert found.fifth < gl.pll_figures(THREE, F_S).fifth
    assert found.dip < math.radians(3.0)


def test_the_one_phase_loop_follows_a_step_of_the_frequency() -> None:
    run = gl.pll_through(gl.pll_tuned(ONE, F_S), ONE, (gl.Event(0.02, f_step=1.0),), 0.3)
    assert run.f[-1] == pytest.approx(51.0, abs=0.01)
    assert abs(run.error[-1]) < 1e-3


# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("phases", [1, 3])
def test_the_inverter_gives_the_active_and_the_reactive_power_asked(phases: int) -> None:
    inv = UNITS[phases]
    rated = inv.kva * 1e3
    found = gl.distortion(inv, gl.following_through(inv, _hold(0.8 * rated, 0.6 * rated)))
    assert found.p == pytest.approx(0.8 * rated, rel=2e-3)
    assert found.q == pytest.approx(0.6 * rated, rel=2e-3)
    taken = gl.distortion(inv, gl.following_through(inv, _hold(0.5 * rated, -0.3 * rated)))
    assert taken.q == pytest.approx(-0.3 * rated, rel=5e-3)


def test_a_power_factor_is_a_reactive_power() -> None:
    # tan(acos 0.8) = 0.75.
    assert gl.reactive_for(8000.0, 0.8) == pytest.approx(6000.0)
    assert gl.reactive_for(8000.0, 0.8, absorbed=True) == pytest.approx(-6000.0)
    assert gl.reactive_for(8000.0, 1.0) == 0.0
    with pytest.raises(Refusal):
        gl.reactive_for(8000.0, 1.2)


@pytest.mark.parametrize("phases", [1, 3])
def test_a_step_of_the_power_settles_in_a_few_of_the_current_loops_time_constants(phases: int) -> None:
    inv = UNITS[phases]
    found = gl.following_figures(inv)
    # The loop crosses over at 16 kHz / 15: a time constant of 0.15 ms, and 80 % of the rated to
    # within 2 % takes ln 40 = 3.7 of them, 0.55 ms; the sample of delay and the zero add to it.
    assert found.settle is not None and 0.0003 < found.settle < 0.0025
    assert found.error < 1e-3
    assert found.clear


@pytest.mark.parametrize(("phases", "limit"), [(1, 36.89), (3, 24.49)])
def test_the_current_is_held_to_its_limit(phases: int, limit: float) -> None:
    # 1.2 times the rated crest: 1.2 √2 5000 / 230 = 36.89 A; 1.2 √2 10000 / (√3 400) = 24.49 A.
    inv = UNITS[phases]
    run = gl.following_through(inv, _hold(2.0 * inv.kva * 1e3))
    assert run.limited.all()
    assert float(np.max(np.abs(run.i[-320:]))) == pytest.approx(limit, rel=2e-3)
    assert gl.distortion(inv, run).p == pytest.approx(1.2 * inv.kva * 1e3, rel=2e-3)


def test_the_switching_ripple_is_the_closed_form() -> None:
    # One phase, the two legs switched one against the other, at 0.6 of a 400 V bus on 2 mH at
    # 16 kHz: 400 × 0.6 × 0.4 / (2 × 0.002 × 16000) = 1.5 A crest to crest, a triangle: 1.5²/12 A².
    assert gl.ripple_ms((0.8, 0.2), 400.0, 2e-3, 16e3) == pytest.approx(1.5**2 / 12.0)
    assert gl.ripple_ms((0.2, 0.8), 400.0, 2e-3, 16e3) == pytest.approx(1.5**2 / 12.0)
    # Three legs switched alike put nothing across the inductors.
    assert gl.ripple_ms((0.3, 0.3, 0.3), 700.0, 3e-3, 16e3) == pytest.approx(0.0, abs=1e-18)
    # Legs b and c alike and a apart by 0.4: the first inductor sees two thirds of what two legs switched
    # one against the other put across theirs, 2/3 × 700 × 0.4 × 0.6 / (2 × 0.003 × 16000) crest to crest.
    crest = 2.0 / 3.0 * 700.0 * 0.4 * 0.6 / (2.0 * 3e-3 * 16e3)
    assert gl.ripple_ms((0.7, 0.3, 0.3), 700.0, 3e-3, 16e3) == pytest.approx(crest**2 / 12.0)


def test_a_filter_rings_where_its_capacitor_meets_its_inductors() -> None:
    # √(3 mH / (2 mH × 1 mH × 10 µF)) = 12247 rad/s: 1949 Hz.
    filt = gl.Filter(2e-3, 1e-3, 10e-6)
    assert filt.resonance == pytest.approx(1949.2, rel=1e-4)
    assert filt.series == pytest.approx(3e-3)
    # At 16 kHz the capacitor leaves 1 / |1 − (2π 16000)² × 1 mH × 10 µF| = 1/100.06 for the grid.
    assert filt.passed(16e3) == pytest.approx(1.0 / 100.06, rel=1e-3)
    assert gl.Filter(2e-3).resonance is None and gl.Filter(2e-3).passed(16e3) == 1.0
    near = gl.Inverter(THREE, 10.0, 735.0, 16e3, gl.Filter(2e-3, 1e-3, 30e-6))  # rings at 1125 Hz
    clear, said = gl.resonance_said(near)
    assert not clear and "1125 Hz" in said and "1067 Hz" in said


def test_the_limits_are_the_table_commonly_cited() -> None:
    limits = gl.LIMITS
    assert limits.total == 0.05
    assert [limits.at(order) for order in (3, 5, 9, 11, 15, 17, 21, 23, 33, 35, 39)] == [
        0.04, 0.04, 0.04, 0.02, 0.02, 0.015, 0.015, 0.006, 0.006, 0.003, 0.003,
    ]  # fmt: skip
    # An even harmonic is given a quarter of the odd ones' share around it.
    assert limits.at(2) == pytest.approx(0.01) and limits.at(12) == pytest.approx(0.005)
    assert limits.at(40) == pytest.approx(0.00075)
    assert "not a certification" in (gl.Limits.__doc__ or "")


@pytest.mark.parametrize("phases", [1, 3])
def test_the_grids_distortion_is_held_out_of_the_current(phases: int) -> None:
    inv = UNITS[phases]
    found = gl.following_figures(inv)
    # A fifth harmonic of 3 % across the filter's 0.08 per unit alone would drive 0.03 / (5 × 0.08) of
    # the rated current: 7.5 %. Fed forward and with the loop around it, under a tenth of that is left.
    assert found.rated.harmonics[3] < 0.0075
    assert found.rated.within and found.fifth.within
    assert found.rated.over == () and found.rated.total < 0.02
    # At a fifth of the power the fundamental is a fifth: the same amperes are a larger share of it.
    assert found.fifth.thd == pytest.approx(5.0 * found.fifth.tdd, rel=0.02)
    assert found.rated.p == pytest.approx(inv.kva * 1e3, rel=2e-3)
    # The ripple the capacitor leaves for the grid is a small part of a percent.
    assert 0.0 < found.rated.ripple < 0.002


def test_a_clean_grid_leaves_the_current_clean_and_a_poor_filter_is_told() -> None:
    inv = UNITS[3]
    assert gl.distortion(inv, gl.following_through(inv, _hold(1e4))).tdd < 1e-4
    # An inductor alone of 1 % lets the ripple through: the total passes 5 % of the rated current.
    bare = gl.Inverter(THREE, 10.0, inv.v_bus, inv.f_sw, gl.Filter(0.01 * 16.0 / (2.0 * math.pi * 50.0)))
    found = gl.distortion(bare, gl.following_through(bare, _hold(1e4)))
    assert found.ripple > 0.05 and not found.within


# ---------------------------------------------------------------------------------------------


def _site() -> tuple[gl.LinkGains, float, gl.Site]:
    """A 10 kW site with a battery of 3 kW either way: a cloud at 0.05 s (8 kW to 3 kW, back at
    0.25 s), the export limit down to 5 kW at 0.45 s and to nought at 0.65 s, and the loads up
    from 1 kW to 3 kW at 0.85 s."""
    inv = UNITS[3]
    capacitance = gl.usual_link(inv)
    kw = 1e3
    site = gl.Site(
        time=np.array([0.0, 0.05, 0.25, 0.45, 0.65, 0.85, 1.05]),
        p_pv=np.array([8.0, 3.0, 8.0, 8.0, 8.0, 8.0, 8.0]) * kw,
        p_load=np.array([1.0, 1.0, 1.0, 1.0, 1.0, 3.0, 3.0]) * kw,
        export=np.array([10.0, 10.0, 10.0, 5.0, 0.0, 0.0, 0.0]) * kw,
        p_batt=np.zeros(7),
    )
    return gl.link_tuned(inv, capacitance, gl.Store(3e3, 3e3)), capacitance, site


def test_the_link_is_held_through_a_cloud_a_limit_and_a_load() -> None:
    g, capacitance, site = _site()
    assert capacitance == pytest.approx(500e-6)  # 50 µF for each of 10 kW
    run = gl.link_through(g, capacitance, site)
    # (inverter, battery, array) W as each stretch ends, by hand: what goes in goes out; the
    # inverter sends the export limit and the loads at the most; the battery takes the rest up to
    # 3 kW; past that the array is held.
    by_hand = {
        0.049: (8000.0, 0.0, 8000.0),
        0.249: (3000.0, 0.0, 3000.0),
        0.449: (8000.0, 0.0, 8000.0),
        0.649: (6000.0, -2000.0, 8000.0),  # 5 kW past the meter and 1 kW of loads
        0.849: (1000.0, -3000.0, 4000.0),  # the loads alone, the battery full on, the array held to 4 kW
        1.049: (3000.0, -3000.0, 6000.0),  # 2 kW more of loads is 2 kW more of the array
    }
    for at, (p_grid, p_batt, p_pv) in by_hand.items():
        k = round(at * F_S)
        assert run.p_grid[k] == pytest.approx(p_grid, abs=20.0), at
        assert run.p_batt[k] == pytest.approx(p_batt, abs=20.0), at
        assert run.p_pv[k] == pytest.approx(p_pv, abs=20.0), at
        assert run.v[k] == pytest.approx(g.v_ref, rel=1e-3), at
    assert run.broken == ()
    assert run.deviation < 0.03
    assert run.settle is not None and run.settle < 0.03
    # Held to 4 kW for 0.2 s and to 6 kW for 0.2 s of 8 kW: 800 J + 400 J, and the lags' part.
    assert run.curtailed == pytest.approx(1200.0, rel=0.03)


@pytest.mark.parametrize("phases", [1, 3])
def test_a_cloud_moves_the_link_by_what_the_grids_current_is_late(phases: int) -> None:
    inv = UNITS[phases]
    rated, capacitance = inv.kva * 1e3, gl.usual_link(inv)
    g = gl.link_tuned(inv, capacitance, gl.Store(0.5 * rated, 0.5 * rated))
    cloud = gl.Site(
        np.array([0.0, 0.05, 0.2]), np.array([1.0, 0.3, 0.3]) * rated, np.zeros(3), np.full(3, rated), np.zeros(3)
    )
    run = gl.link_through(g, capacitance, cloud)
    # The array's power is fed forward, so the inverter is late only by its current loop's lag, 149 µs,
    # and the link gives 0.7 of the rated power for that long: C v Δv = ΔP Δt. The loop takes a little back.
    by_hand = 0.7 * rated / (2.0 * math.pi * F_S / 15.0) / (capacitance * inv.v_bus**2)
    assert run.deviation == pytest.approx(by_hand, rel=0.15)
    assert run.broken == ()
    assert run.p_grid[-1] == pytest.approx(0.3 * rated, rel=1e-3)


def test_a_limit_that_cannot_be_met_is_named() -> None:
    inv = UNITS[3]
    capacitance = gl.usual_link(inv)
    g = gl.link_tuned(inv, capacitance, gl.Store(3e3, 3e3))
    # The inverter's current loop is taken as twenty times slower than it is: the export stands
    # over its limit for longer than the grace after the limit steps down.
    slow = gl.Lags(grid=20.0 / (2.0 * math.pi * F_S / 15.0))
    site = gl.Site(np.array([0.0, 0.05, 0.2]), np.full(3, 8e3), np.zeros(3), np.array([10e3, 2e3, 2e3]), np.zeros(3))
    assert gl.link_through(g, capacitance, site, lags=slow).broken == ("the export limit",)
    assert gl.link_through(g, capacitance, site).broken == ()
    with pytest.raises(Refusal):
        gl.link_tuned(inv, capacitance, gl.Store(-1.0, 3e3))


# ---------------------------------------------------------------------------------------------

ARRAY = Array(example("roof_400"), 12)  # 372 V and 4.8 kW at its maximum in full light
STAGE = gl.PvStage(100e-6)
RULES = [mppt.perturb_observe, mppt.incremental_conductance]


@pytest.mark.parametrize("rule", RULES)
def test_a_tracker_in_its_loop_stands_at_the_maximum_in_steady_light(rule) -> None:
    tracker = mppt.Tracker(rule, 1.5)
    run = gl.mppt_through(tracker, ARRAY, gl.Light(np.array([0.0, 0.6]), np.array([800.0, 800.0])), STAGE)
    # No array gives more than its maximum.
    assert np.all(run.p <= run.available * (1.0 + 1e-9))
    assert 0.999 < run.static <= 1.0
    assert math.isnan(run.dynamic)
    # It steps around the maximum over three voltages, a step apart: 3 V, and the loop's own overshoot.
    assert 2.0 * tracker.step <= run.ripple < 3.0 * tracker.step
    # The whole run, with the climb from 80 % of the open-circuit voltage, harvests what
    # solar/mppt.py counts on the static curve, to a part in a thousand.
    harvest = float(run.p.sum() / run.available.sum())
    assert harvest == pytest.approx(run.on_the_curve, abs=1e-3)


@pytest.mark.parametrize("rule", RULES)
def test_a_tracker_in_its_loop_follows_a_ramp_and_a_step_of_the_light(rule) -> None:
    tracker = mppt.Tracker(rule, 1.5)
    ramp = gl.Light(np.array([0.0, 0.3, 0.9, 1.2]), np.array([500.0, 500.0, 560.0, 560.0]))  # 100 W/m² a second
    step = gl.Light(np.array([0.0, 0.3, 0.3001, 0.7]), np.array([900.0, 900.0, 400.0, 400.0]))
    for light in (ramp, step):
        run = gl.mppt_through(tracker, ARRAY, light, STAGE)
        assert np.all(run.p <= run.available * (1.0 + 1e-9))
        assert 0.995 < run.dynamic <= run.static <= 1.0
        assert run.ripple < 3.0 * tracker.step


# ---------------------------------------------------------------------------------------------


def test_the_loss_of_the_grid_is_called_and_the_loads_are_picked_up() -> None:
    inv = UNITS[3]
    # 10 kW into loads of 4 kW: their voltage rises past the window at once.
    found = gl.backup_through(inv, 10e3, 4.0)
    assert found.detected and found.formed
    # The detection time, and what the loop's own filter takes to show the change.
    assert gl.DETECT_HOLD <= found.detect < gl.DETECT_HOLD + 0.004
    assert found.switch_over == pytest.approx(found.detect + 0.010)
    # While the relay opens the loads have no voltage: 10 ms under both thresholds, which the
    # two-point curve lets pass (20 ms under 70 %).
    assert found.dip == pytest.approx(1.0)
    assert found.under_deep == pytest.approx(0.010, abs=2.0 / F_S)
    assert found.under_shallow < 0.012
    assert found.rides is True
    # Picked up, the loads' voltage is back at the rated.
    assert found.v[-1] == pytest.approx(1.0, abs=0.01)


def test_a_slow_relay_or_a_weak_inverter_drops_the_loads() -> None:
    inv = UNITS[3]
    # 30 ms without voltage is more than the 20 ms the curve gives.
    slow = gl.backup_through(inv, 10e3, 4.0, relay=0.030)
    assert slow.rides is False and slow.under_deep == pytest.approx(0.030, abs=2.0 / F_S)
    # 2 kW into loads of 6 kW: the voltage falls to a third and under, and stays down until the
    # inverter forms it: the detection and the relay together, under 70 % throughout.
    weak = gl.backup_through(inv, 2e3, 6.0)
    assert weak.detected and weak.under_deep == pytest.approx(weak.switch_over, abs=4.0 / F_S)


def test_a_loss_into_loads_of_the_inverters_own_power_does_not_show() -> None:
    found = gl.backup_through(UNITS[3], 5e3, 5.0)
    assert not found.detected and found.detect is None and found.switch_over is None and found.rides is None
    assert found.dip < 0.01


def test_on_one_phase_the_loss_is_called_and_the_pick_up_is_not_run() -> None:
    found = gl.backup_through(UNITS[1], 5e3, 2.0)
    assert found.detected and not found.formed
    assert gl.DETECT_HOLD <= found.detect < gl.DETECT_HOLD + 0.006
    assert found.switch_over == pytest.approx(found.detect + 0.010)
    assert found.rides is True
