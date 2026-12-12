"""A unit's solar input: what the array gives reaches the bus less the stage's own loss, and the
array is refused where the stage or the bus cannot take it, each figure by hand."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from solar_home import V_BUS, solar

from motionsim import guard, page
from motionsim.power.system.solar import (
    USUAL_TRACKING,
    Extremes,
    Light,
    checks,
    harvest,
    string_current,
    string_voltage,
    tracking,
    window,
)
from motionsim.solar.sky import Site, clear_day, own_day

FAIL, CAUTION, OK = guard.Level.fail, guard.Level.caution, guard.Level.ok


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def roof(ws):
    return solar(ws)


def test_in_full_light_the_array_s_maximum_power_reaches_the_bus_less_the_stage_s_loss(roof) -> None:
    h = harvest(V_BUS, roof, Light(1000.0, 25.0, t_cell=25.0, tracking=1.0))
    # 15 modules of 31.0 V and 12.91 A: 465 V, 12.91 A, 15 × 400.2 W = 6003 W.
    assert h.v_mpp == pytest.approx(465.0, rel=2e-3) and h.i_mpp == pytest.approx(12.91, rel=2e-3)
    assert h.p_mpp == pytest.approx(6003.0, rel=1e-3)
    assert h.stage is not None and h.bridge is not None
    # What the stage draws is what the array gives, and what it passes is that less its loss.
    assert h.stage.p_in == pytest.approx(h.p_array, rel=1e-4)
    assert h.p_bus == pytest.approx(h.p_array - h.stage.p_switches - h.stage.p_wound, rel=1e-4)
    assert h.p_loss == pytest.approx(h.stage.p_switches + h.stage.p_wound, rel=1e-3)
    assert 0.96 < h.p_bus / h.p_array < 0.995
    # A boost from 465 V to 700 V: the array's current is the inductor's mean.
    assert h.stage.v_a == h.v_mpp and h.stage.v_b == V_BUS
    assert h.stage.magnetic.i_rms == pytest.approx(h.p_array / h.v_mpp, rel=0.02)
    assert [w.id for w in h.wound] == ["inductor"]
    assert {x.topic for x in h.limits} >= {"voltage", "temperature"} and h.first is None


def test_the_tracker_s_share_is_taken_off_what_the_array_gives(roof, ws) -> None:
    whole = harvest(V_BUS, roof, Light(600.0, 20.0, tracking=1.0))
    part = harvest(V_BUS, roof, Light(600.0, 20.0, tracking=0.9))
    assert part.p_mpp == whole.p_mpp and part.p_array == pytest.approx(0.9 * whole.p_mpp)
    assert part.p_bus < 0.9 * whole.p_mpp
    # Its source: the figure given, else the usual one, else the tracker stepped through a day.
    assert harvest(V_BUS, solar(ws, tracking=0.97), Light(600.0, 20.0)).tracking == 0.97
    assert harvest(V_BUS, roof, Light(600.0, 20.0)).tracking == USUAL_TRACKING
    day = clear_day(Site(50.0, 35.0), 172, step=300.0)
    assert 0.99 < tracking(roof, day, period=10.0) < 1.0
    assert tracking(solar(ws, tracker="incremental_conductance"), day, period=10.0) > 0.99
    assert tracking(roof, own_day([0.0, 3600.0], 0.0, 10.0)) == USUAL_TRACKING


def test_the_cells_run_over_the_air_by_the_noct_and_cost_voltage(roof) -> None:
    # NOCT 45 °C: (45 − 20)/800 × 1000 = 31.25 K over 20 °C air in full light.
    h = harvest(V_BUS, roof, Light(1000.0, 20.0))
    assert h.t_cell == pytest.approx(51.25)
    assert h.v_mpp < harvest(V_BUS, roof, Light(1000.0, 20.0, t_cell=25.0)).v_mpp


def test_in_the_dark_nothing_is_harvested_and_nothing_is_judged(roof) -> None:
    h = harvest(V_BUS, roof, Light(0.0, 10.0))
    assert (h.p_mpp, h.p_array, h.p_bus, h.p_loss) == (0.0, 0.0, 0.0, 0.0)
    assert h.stage is None and h.bridge is None and h.wound == [] and h.limits == []


def test_one_module_too_many_stands_over_the_bus_on_the_coldest_morning(ws) -> None:
    # A module's open circuit at −10 °C: 37.1 V × (1 − 0.0027 × (−10 − 25)) = 37.1 × 1.0945 = 40.61 V.
    # 17 in series: 690.3 V, under the 700 V bus. 18: 730.9 V, over it.
    rating, bus = string_voltage(V_BUS, solar(ws, series=18), -10.0)
    assert bus.level is FAIL and "700 V bus" in bus.words
    assert float(bus.words.split("stands at ")[1].split(" V")[0]) == pytest.approx(730.9, abs=1.0)
    assert "ewer modules in series, 17 at most" in bus.words and "cannot hold" in bus.words
    assert rating.level is OK  # 731 V of 1200 V is 61 %
    rating, bus = string_voltage(V_BUS, solar(ws, series=17), -10.0)
    assert bus.level is OK and rating.level is OK
    assert float(bus.words.split("stands at ")[1].split(" V")[0]) == pytest.approx(690.3, abs=1.0)
    # A milder morning lets the longer string by: 37.1 × (1 − 0.0027 × (10 − 25)) × 18 = 694.8 V.
    assert string_voltage(V_BUS, solar(ws, series=18), 10.0)[1].level is OK


def test_the_string_is_held_to_the_switches_rating_with_the_unit_s_margin(ws) -> None:
    # Against a 1200 V switch on a 1300 V bus: 80 % is 960 V. 23 × 40.61 = 934 V passes, 24 = 975 V is
    # a caution (23 at most), 30 = 1218 V is over the rating itself (29 at most).
    assert string_voltage(1300.0, solar(ws, series=23), -10.0)[0].level is OK
    caution = string_voltage(1300.0, solar(ws, series=24), -10.0)[0]
    assert caution.level is CAUTION and "81%" in caution.words and "23 at most" in caution.words
    over = string_voltage(1300.0, solar(ws, series=30), -10.0)[0]
    assert over.level is FAIL and "above the switches' 1200 V rating" in over.words and "29 at most" in over.words


def test_an_array_standing_over_what_the_boost_steps_from_passes_nothing_and_says_so(ws, roof) -> None:
    # 17 modules at 25 °C stand at 17 × 31.0 = 527 V; a boost onto a 500 V bus steps from under 475 V.
    h = harvest(500.0, solar(ws, series=17), Light(1000.0, 25.0, t_cell=25.0))
    assert h.p_mpp > 6500 and h.p_bus == 0.0 and h.stage is None
    assert h.first is not None and h.first.topic == "bus"
    assert "527 V" in h.first.words and "475 V" in h.first.words and "Fewer modules in series" in h.first.words
    # Three fewer, at 14 × 31.0 = 434 V, pass.
    assert harvest(500.0, solar(ws, series=14), Light(1000.0, 25.0, t_cell=25.0)).p_bus > 5000


def test_strings_in_parallel_are_held_to_what_the_stage_s_switches_carry(ws) -> None:
    # Hottest cells: 40 °C air + 31.25 K = 71.25 °C. A string's short circuit there:
    # 13.75 A × (1 + 0.0005 × 46.25) = 14.07 A. Two 20 A switches in parallel carry 40 A:
    # two strings (28.1 A) pass, three (42.2 A) do not.
    two = string_current(solar(ws, series=8, strings=2), 71.25)
    assert two.level is OK and "28.1 A" in two.words and "40 A" in two.words
    three = string_current(solar(ws, series=8, strings=3), 71.25)
    assert three.level is FAIL and "42.2 A" in three.words and "fewer strings in parallel (2 at most)" in three.words


def test_the_maximum_power_voltage_through_a_day_is_held_to_the_boost_s_window(ws, roof) -> None:
    day = clear_day(Site(50.0, 35.0), 172, t_ambient=25.0, step=300.0)
    # The window on a 700 V bus: from 700/6 = 117 V to 95 % of 700 = 665 V.
    fits = window(V_BUS, roof, day)
    assert fits.level is OK and "from 117 to 665 V" in fits.words and "5%" in fits.words
    # Hot cells take the 465 V of 25 °C down, never up: the day's range lies under it.
    low, high = (float(x) for x in fits.words.split("runs from ")[1].split(" V")[0].split(" to "))
    assert 0.85 * 465 < low < high < 465
    # Three modules stand near 3 × 31 = 93 V, under 117 V: more in series.
    short = window(V_BUS, solar(ws, series=3, strings=2), day)
    assert short.level is CAUTION and "more modules in series" in short.words
    # In full light with the cells at 25 °C (air at −6.25 °C, 31.25 K under them) a module stands at
    # its datasheet's 31.0 V: 21 in series at 651 V fit under 665 V, 22 at 682 V do not.
    cool = own_day([0.0, 3600.0], 1000.0, -6.25)
    assert window(V_BUS, solar(ws, series=21), cool).level is OK
    long = window(V_BUS, solar(ws, series=22), cool)
    assert long.level is FAIL and "fewer modules in series" in long.words and "to 682 V" in long.words
    assert window(V_BUS, roof, own_day([0.0, 3600.0], 0.0, 10.0)).level is OK


def test_the_checks_put_the_worst_first_and_judge_the_junction_on_the_hottest_day(ws, roof) -> None:
    day = clear_day(Site(50.0, 35.0), 172, t_ambient=25.0, step=300.0)
    good = checks(V_BUS, roof, Extremes(), day)
    assert {x.topic for x in good} >= {"voltage", "bus", "current", "window", "temperature"}
    assert all(x.stage == "solar" for x in good) and all(x.level is not FAIL for x in good)
    junction = next(x for x in good if x.topic == "temperature" and "junction" in x.words)
    assert "175 °C" in junction.words
    # A string too long fails first, and the stage is not then solved on it.
    bad = checks(V_BUS, solar(ws, series=18))
    assert bad[0].level is FAIL and bad[0].topic == "bus"
    assert not any("junction" in x.words for x in bad)
    # A stage on a heatsink far too small for it fails on its junction, and that is said first.
    hot = checks(V_BUS, solar(ws, sink=8.0))
    assert hot[0].level is FAIL and hot[0].topic == "temperature"
