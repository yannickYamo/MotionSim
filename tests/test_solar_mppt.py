"""The two trackers, held to their rules by hand, to the array's maximum on a still curve and a
ramp, and to the energy of a clear day."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim.solar import mppt, sky
from motionsim.solar.array import Array
from motionsim.solar.modules import example

RULES = [mppt.perturb_observe, mppt.incremental_conductance]
STEP = 1.0  # V, on an array whose maximum is at 310 V


@pytest.fixture(scope="module")
def array() -> Array:
    return Array(example("roof_400"), series=10, strings=2)


@pytest.fixture(scope="module")
def day() -> sky.Day:
    return sky.clear_day(sky.Site(latitude=45.0, tilt=30.0), 172, t_ambient=20.0)


def test_perturb_and_observe_keeps_going_while_power_rises_and_turns_when_it_falls() -> None:
    last = mppt.State(v_ref=30.0, v=29.0, i=10.0)  # 290 W
    assert mppt.perturb_observe(last, 30.0, 9.9, 0.5).v_ref == 30.5  # 297 W: on, up
    assert mppt.perturb_observe(last, 30.0, 9.0, 0.5).v_ref == 29.5  # 270 W: back
    down = mppt.State(v_ref=28.0, v=29.0, i=10.0)
    assert mppt.perturb_observe(down, 28.0, 10.5, 0.5).v_ref == 27.5  # 294 W: on, down
    assert mppt.perturb_observe(down, 28.0, 10.2, 0.5).v_ref == 28.5  # 285.6 W: back
    first = mppt.perturb_observe(mppt.State(v_ref=30.0), 30.0, 9.0, 0.5)
    assert first == mppt.State(30.5, 30.0, 9.0)  # nothing to compare with yet: a step up


def test_incremental_conductance_steps_by_the_sign_of_the_powers_slope() -> None:
    last = mppt.State(v_ref=31.0, v=30.0, i=10.0)
    # dI/dV = −1 A/V: I + V dI/dV = 9 − 31 = −22, right of the maximum.
    assert mppt.incremental_conductance(last, 31.0, 9.0, 0.5).v_ref == 30.5
    # dI/dV = −0.1 A/V: 9.9 − 3.1 = 6.8, left of it.
    assert mppt.incremental_conductance(last, 31.0, 9.9, 0.5).v_ref == 31.5
    # dI/dV = −0.1 A/V and I/V = 2/20: at it, and it stays.
    assert mppt.incremental_conductance(mppt.State(20.0, 10.0, 3.0), 20.0, 2.0, 0.5).v_ref == 20.0
    # The voltage did not move: it follows the current, which rises as the light does.
    still = mppt.State(v_ref=30.0, v=30.0, i=10.0)
    assert mppt.incremental_conductance(still, 30.0, 10.0, 0.5).v_ref == 30.0
    assert mppt.incremental_conductance(still, 30.0, 10.4, 0.5).v_ref == 30.5
    assert mppt.incremental_conductance(still, 30.0, 9.6, 0.5).v_ref == 29.5


@pytest.mark.parametrize("rule", RULES)
@pytest.mark.parametrize("share", [0.5, 0.95])
def test_a_tracker_settles_at_the_maximum_of_a_still_curve(rule: mppt.Rule, share: float, array: Array) -> None:
    v_mp, _, p_mp = array.mpp()
    n = 400
    start = share * array.v_oc()  # from below the maximum and from above it
    v, p = mppt.track(mppt.Tracker(rule, STEP), array, (np.full(n, 1000.0), np.full(n, 25.0)), start)
    assert v[0] == start and abs(start - v_mp) > 40 * STEP
    settled = v[-60:]
    # It steps about the point of its grid nearest the maximum: the middle within one step of
    # it, the two sides one step further.
    assert abs(np.median(settled) - v_mp) <= STEP
    assert np.abs(settled - v_mp).max() <= 2 * STEP
    assert p[-60:].min() > 0.9995 * p_mp


def test_perturb_and_observe_steps_over_three_points_one_step_apart(array: Array) -> None:
    v, _ = mppt.track(mppt.Tracker(mppt.perturb_observe, STEP), array, (np.full(300, 1000.0), 25.0), 290.0)
    levels = np.unique(np.round(v[-60:], 9))
    assert levels.size == 3
    assert np.diff(levels) == pytest.approx([STEP, STEP])
    # Middle, up, middle, down: the swing either side of the middle is the step.
    assert (v[-60:].max() - v[-60:].min()) / 2 == pytest.approx(STEP)
    wide, _ = mppt.track(mppt.Tracker(mppt.perturb_observe, 4 * STEP), array, (np.full(300, 1000.0), 25.0), 290.0)
    assert (wide[-60:].max() - wide[-60:].min()) / 2 == pytest.approx(4 * STEP)


@pytest.mark.parametrize("rule", RULES)
def test_a_tracker_follows_a_ramp_of_light(rule: mppt.Rule, array: Array) -> None:
    # The light rises fivefold over 4000 steps and the cells warm with it, in 20 °C air.
    light = np.linspace(200.0, 1000.0, 4000)
    t_cell = sky.cell_temperature(20.0, light, noct=45.0)
    best = np.array([array.mpp(float(g), float(t))[0] for g, t in zip(light[::100], t_cell[::100], strict=True)])
    assert best[0] - best[-1] > 15 * STEP  # the maximum moves by many steps over the ramp
    v, p = mppt.track(mppt.Tracker(rule, STEP), array, (light, t_cell), float(best[0]))
    assert np.abs(v[::100] - best).max() <= 8 * STEP
    assert abs(v[-1] - array.mpp(1000.0, float(t_cell[-1]))[0]) <= 2 * STEP
    available = array.power_available(light, t_cell).sum()
    assert p.sum() > 0.999 * available
    # Held where it started, the array would have given 2 % less.
    held = (array.current(float(best[0]), light, t_cell) * best[0]).sum()
    assert held < 0.985 * available


@pytest.mark.parametrize("rule", RULES)
def test_a_small_step_harvests_nearly_all_of_a_clear_day_and_a_coarse_one_less(
    rule: mppt.Rule, array: Array, day: sky.Day
) -> None:
    small = mppt.tracking_efficiency(mppt.Tracker(rule, STEP), array, day, period=5.0)
    coarse = mppt.tracking_efficiency(mppt.Tracker(rule, 30 * STEP), array, day, period=5.0)
    assert 0.99 < small <= 1.0
    assert coarse < small - 0.03


def test_the_efficiency_is_harvest_over_what_was_there(array: Array) -> None:
    # Ten minutes of steady full light, sampled each minute, the tracker stepped each second.
    steady = sky.own_day(np.arange(0.0, 601.0, 60.0), 1000.0, -6.25, noct=45.0)
    assert steady.t_cell == pytest.approx(25.0)
    tracker = mppt.Tracker(mppt.perturb_observe, STEP)
    _, p = mppt.track(tracker, array, (np.full(600, 1000.0), 25.0), 0.8 * array.v_oc())
    by_hand = p.sum() / (600 * array.mpp()[2])
    assert mppt.tracking_efficiency(tracker, array, steady) == pytest.approx(by_hand)
    assert 0.99 < by_hand < 1.0
    # Dim light counts as light, and the dark half of a series does not: 300 W/m² for the first
    # five minutes only, the cells 9.375 K over the 20 °C air.
    half = sky.own_day([0.0, 300.0, 300.5, 600.0], [300.0, 300.0, 0.0, 0.0], 20.0, noct=45.0)
    _, dim = mppt.track(tracker, array, (np.full(300, 300.0), 29.375), 0.8 * array.v_oc(300.0, 29.375))
    by_hand = dim.sum() / (300 * array.mpp(300.0, 29.375)[2])
    assert mppt.tracking_efficiency(tracker, array, half) == pytest.approx(by_hand, rel=1e-3)


def test_a_day_with_no_light_has_no_efficiency(array: Array) -> None:
    dark = sky.own_day([0.0, 3600.0], [0.0, 0.0], 10.0)
    assert math.isnan(mppt.tracking_efficiency(mppt.Tracker(mppt.perturb_observe, STEP), array, dark))


def test_the_portable_panel_tracks_with_a_step_to_its_size(day: sky.Day) -> None:
    panel = Array(example("portable_100"), series=1)
    tracker = mppt.Tracker(mppt.incremental_conductance, 0.05)
    assert mppt.tracking_efficiency(tracker, panel, day, period=5.0) > 0.99
