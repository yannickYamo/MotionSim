"""A unit with a solar input through a day: every watt accounted for at every step, and the
day's figures against hand arithmetic on cells whose voltage does not move (64 × 3.3 V =
211.2 V, 50 Ah: 10.56 kWh full, 211.2 Wh for each ampere-hour)."""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from solar_home import V_BUS, V_FLAT, flat, home, solar

from motionsim import page
from motionsim.errors import Refusal
from motionsim.power.system import Case, run
from motionsim.power.system.day import (
    LFP_CYCLES,
    Outage,
    Policy,
    a_day,
    backup,
    cycles_a_year,
    household,
    own_load,
    seasons,
    sun_table,
    tables,
)
from motionsim.power.system.solar import Light, harvest
from motionsim.solar.sky import Site, clear_day, day_length, own_day

AIR = 25.0
CASE = Case(1.0, 0.5, 25.0, AIR)
SITE = Site(50.0, 35.0)
WH = 3600.0  # J


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def unit(ws):
    return flat(home(ws))


@pytest.fixture(scope="module")
def roof(ws):
    return solar(ws, tracking=0.99)


@pytest.fixture(scope="module")
def summer():
    return clear_day(SITE, 172, t_ambient=AIR, step=300.0)


@pytest.fixture(scope="module")
def dark():
    return own_day([0.0, 43200.0], 0.0, AIR)


def _residual(tr) -> np.ndarray:
    """What comes in less what goes out at each step, W."""
    came = tr.pv + np.maximum(tr.grid, 0.0) + np.maximum(tr.battery, 0.0)
    went = (tr.load - tr.unserved) + np.maximum(-tr.grid, 0.0) + np.maximum(-tr.battery, 0.0) + tr.curtailed
    return came - went - sum(tr.losses.values())


def _idle(unit) -> float:
    """W the unit's bus gives with nothing at its outlets: what the pack gives, less the boost's loss."""
    r = run(unit, 0.0, CASE)
    return r.p_pack - (r.boost.p_in - r.boost.power)


def test_a_home_s_day_holds_its_energy_and_its_shape() -> None:
    evening = household("evening", 12.0)
    # 12 kWh over 24 h is 500 W on average.
    assert evening.energy == pytest.approx(12e3 * WH, rel=1e-12)
    assert evening.power.mean() == pytest.approx(500.0)
    assert 18 <= int(np.argmax(evening.power)) <= 21 and evening.power.max() > 2 * 500.0
    assert evening.power[2] < 0.5 * 500.0
    assert np.array_equal(household("flat", 12.0).power, np.full(24, 500.0))
    # Each power is held until the next time.
    own = own_load([0.0, 3600.0], [100.0, 300.0])
    assert own.at(np.array([0.0, 3599.0, 3600.0, 80000.0])).tolist() == [100.0, 100.0, 300.0, 300.0]
    assert own.energy == pytest.approx(100.0 * 3600 + 300.0 * 23 * 3600)
    with pytest.raises(Refusal, match="evening, flat"):
        household("weekend", 12.0)


POLICIES = [Policy(), Policy(grid=False), Policy(export_most=1000.0), Policy(soc_start=0.1)]


def test_energy_balances_at_every_step(unit, roof, summer) -> None:
    for policy in POLICIES:
        _balances(a_day(unit, roof, summer, household("evening", 12.0), policy), policy)


def _balances(done, policy) -> None:
    tr, e = done.traces, done.energy
    assert tr.time.size == 288 and done.limits == []
    assert np.abs(_residual(tr)).max() < 1e-6
    assert tr.soc.min() >= policy.reserve - 1e-9 and tr.soc.max() <= policy.soc_most + 1e-9
    assert all((x >= -1e-9).all() for x in (*tr.losses.values(), tr.curtailed, tr.unserved, tr.pv))
    # Over the day: the sun and the grid against the home, the export, the losses and what the pack kept.
    kept = -float(tr.battery.sum()) * tr.step
    assert e.sun + e.imported == pytest.approx(e.load + e.exported + e.lost + kept, rel=1e-9)
    if policy.grid:
        # The grid takes the rest up to the export limit and the inverter's 5 kW; only past them is any curtailed.
        assert not tr.unserved.any() and (-tr.grid).max() <= min(policy.export_most, 5000.0) + 1e-6
        assert (e.curtailed > 0.0) == (policy.export_most < 5000.0)
        assert not tr.curtailed[-tr.grid < min(policy.export_most, 5000.0) - tr.load - 1e-3].any()
    else:
        assert e.imported == 0.0 and e.exported == 0.0 and e.curtailed > 0.0


def test_a_dark_day_is_carried_by_the_pack_to_its_reserve_and_then_by_the_grid(unit, dark) -> None:
    done = a_day(unit, None, dark, household("flat", 24.0), Policy(soc_start=0.5))
    tr, e = done.traces, done.energy
    # From 50 % to the 10 % reserve the pack gives 0.4 × 50 Ah = 20 Ah at 211.2 V: 4224 Wh. A
    # steady 1 kW at the outlets draws what the full solve says from it, so it lasts 4224 Wh over that.
    p_pack = run(unit, 1000.0, CASE).p_pack
    hours = 20.0 * V_FLAT / p_pack
    assert 3.5 < hours < 4.2
    given = float(np.maximum(tr.battery, 0.0).sum()) * tr.step
    assert given == pytest.approx(20.0 * V_FLAT * WH, rel=1e-3)
    first = int(np.flatnonzero(tr.grid > 0.0)[0])
    assert tr.time[first] / 3600.0 == pytest.approx(hours, abs=300.0 / 3600.0)
    assert not tr.pv.any() and e.sun == 0.0 and e.exported == 0.0 and e.curtailed == 0.0
    assert not tr.battery[first + 1 :].any() and tr.soc[-1] == pytest.approx(0.1, abs=1e-6)
    # After that the grid carries the home's 1 kW and the idle unit's own needs.
    assert tr.grid[first + 1 :] == pytest.approx(1000.0 + _idle(unit), rel=1e-6)
    assert e.imported == pytest.approx((24.0 - hours) * (1000.0 + _idle(unit)) * WH, rel=2e-3)
    assert e.self_sufficiency == pytest.approx(1.0 - e.imported / (24e3 * WH)) and e.self_consumption is None
    # 20 Ah out and none in, over twice the 50 Ah: a fifth of a cycle. Nothing came back to the bus.
    assert e.cycles == pytest.approx(0.2, rel=1e-6) and e.round_trip is None


def test_a_day_with_no_load_fills_the_pack_and_then_exports_or_curtails(unit, roof, summer) -> None:
    nothing = own_load([0.0], [0.0])
    done = a_day(unit, roof, summer, nothing, Policy(soc_start=0.8))
    tr, e = done.traces, done.energy
    assert tr.grid.max() <= 1e-9 and e.imported == 0.0 and e.load == 0.0
    assert tr.soc.max() == pytest.approx(1.0, abs=1e-9)
    # Nothing goes out while the pack still takes it: 30 A at 211.2 V is 6.3 kW, more than the array gives.
    filling = (tr.pv > 0.0) & (tr.soc < 0.99)
    assert filling.any() and not tr.grid[filling].any() and not tr.curtailed[filling].any()
    assert e.exported > 20e3 * WH and e.curtailed == 0.0
    kept = -float(tr.battery.sum()) * tr.step
    assert e.sun == pytest.approx(e.exported + e.lost + kept, rel=1e-9)
    assert e.self_consumption == pytest.approx((e.sun - e.exported) / e.sun)
    # With no grid the rest is left on the roof: what is harvested is what the pack kept and the losses.
    alone = a_day(unit, roof, summer, nothing, Policy(soc_start=0.8, grid=False))
    assert alone.energy.exported == 0.0 and alone.energy.curtailed > 20e3 * WH
    kept = -float(alone.traces.battery.sum()) * alone.traces.step
    assert alone.energy.sun == pytest.approx(alone.energy.lost + kept, rel=1e-9)
    assert alone.energy.sun + alone.energy.curtailed == pytest.approx(float(tr.pv.sum()) * tr.step, rel=1e-9)
    assert alone.energy.self_consumption == 1.0


def test_the_sun_s_energy_is_the_array_s_through_the_day(unit, roof, summer) -> None:
    done = a_day(unit, roof, summer, household("evening", 12.0))
    # The array's maximum power at each step's light and cell temperature, 99 % of it tracked.
    time = np.arange(0.0, 86400.0, 300.0)
    light, t_cell = np.interp(time, summer.time, summer.irradiance), np.interp(time, summer.time, summer.t_cell)
    by_hand = 0.99 * float(roof.array.power_available(light, t_cell).sum()) * 300.0
    assert done.energy.sun == pytest.approx(by_hand, rel=1e-12)
    # A clear midsummer day gives a 6 kWp roof some 7 kWh for each kWp.
    assert 36e3 * WH < done.energy.sun < 50e3 * WH
    assert 0.0 < done.energy.self_consumption < 1.0 and done.energy.self_sufficiency == pytest.approx(1.0)
    assert 0.8 < done.energy.round_trip < 0.95


def test_the_tables_are_within_a_hundredth_of_the_full_solve_between_their_points(unit, roof, summer) -> None:
    t = tables(unit, CASE)
    assert t.ac_most == 5000.0 and t.held_by == "the inverter's rating"
    again = tables(unit, CASE)  # the same unit in the same case: the tables solved before
    assert np.array_equal(again.need.y, t.need.y) and np.array_equal(again.back.x, t.back.x)
    for p in (1500.0, 3000.0, 4500.0):  # running a load: the pack's power for it
        full = run(unit, p, CASE).p_pack
        read = t.out.y_at(t.need.y_at(p))
        assert read == pytest.approx(full, rel=1e-3) and read - p == pytest.approx(full - p, rel=0.01)
    for p in (1500.0, 3000.0, 4500.0):  # power coming back: what reaches the pack through the battery stage
        boost = run(unit, -p, CASE).boost
        read = t.back.y_at(boost.p_in)
        assert read == pytest.approx(-boost.power, rel=1e-3)
        assert boost.p_in - read == pytest.approx(boost.p_in + boost.power, rel=0.01)
    sun, limits = sun_table(V_BUS, roof, summer, 0.99)
    assert limits == []
    for light in (300.0, 600.0, 900.0):  # the solar stage: what it passes of the array's power
        full = harvest(V_BUS, roof, Light(light, AIR, tracking=0.99))
        read = sun.y_at(full.p_array)
        assert read == pytest.approx(full.p_bus, rel=1e-3)
        assert full.p_array - read == pytest.approx(full.p_loss, rel=0.01)
    # At the low power where the boost's loss has its kink the table rounds it: what is passed holds
    # to a five-hundredth part, the loss to a fortieth.
    full = run(unit, 850.0, CASE).p_pack
    read = t.out.y_at(t.need.y_at(850.0))
    assert read == pytest.approx(full, rel=2e-3) and read - 850.0 == pytest.approx(full - 850.0, rel=0.025)
    # Read at its own points, a table gives them back, both ways.
    assert t.need.y_at(float(t.need.x[3])) == pytest.approx(float(t.need.y[3]), rel=1e-12)
    assert t.out.x_at(float(t.out.y[5])) == pytest.approx(float(t.out.x[5]), rel=1e-12)


def test_an_outage_ends_at_the_reserve_at_the_hour_hand_arithmetic_gives(unit, dark) -> None:
    quiet, policy = own_load([0.0], [150.0]), Policy(soc_start=0.9)
    evening = Outage(18.0, 5.0, own_load([0.0], [2000.0]))
    b = backup(unit, None, dark, quiet, evening, policy)
    # The charge as the grid goes is the day's at 18:00, step 216 of 288.
    day = a_day(unit, None, dark, quiet, policy)
    assert b.soc_start == day.traces.soc[216] and 0.4 < b.soc_start < 0.7
    # From there to the 10 % reserve at 211.2 V, drawn at what 2 kW at the outlets takes from the pack.
    p_pack = run(unit, 2000.0, CASE).p_pack
    hours = (b.soc_start - 0.1) * 50.0 * V_FLAT / p_pack
    assert 1.0 < hours < 4.0
    assert not b.carried and "reserve, 10%" in b.stopped_by
    assert b.stopped_at == pytest.approx(18.0 + hours, abs=0.01)
    assert b.soc_end == pytest.approx(0.1, abs=1e-6)
    assert b.served == pytest.approx(2000.0 * hours * WH, rel=2e-3) and b.asked == 2000.0 * 5.0 * WH
    assert np.abs(_residual(b.traces)).max() < 1e-6
    # An hour of it is carried through, and the pack is left with the rest.
    short = backup(unit, None, dark, quiet, Outage(18.0, 1.0, evening.loads), policy)
    assert short.carried and short.stopped_by is None and short.stopped_at is None
    assert short.soc_end == pytest.approx(b.soc_start - p_pack / V_FLAT / 50.0, rel=1e-3)
    assert short.served == short.asked == 2000.0 * WH


def test_an_outage_ends_at_once_on_a_load_the_outlets_or_the_pack_cannot_give(unit, dark) -> None:
    quiet, policy = own_load([0.0], [150.0]), Policy(soc_start=0.9)
    over = backup(unit, None, dark, quiet, Outage(18.0, 2.0, own_load([0.0], [6000.0])), policy)
    assert not over.carried and over.stopped_at == 18.0 and over.served == 0.0
    assert "5 kW" in over.stopped_by and "the inverter's rating" in over.stopped_by
    # A pack whose BMS lets 8 A out gives 8 × 211.2 = 1.69 kW: 2 kW at the outlets is past it.
    weak = replace(unit, pack=replace(unit.pack, i_discharge=8.0))
    held = backup(weak, None, dark, quiet, Outage(18.0, 2.0, own_load([0.0], [2000.0])), policy)
    assert not held.carried and held.stopped_at == 18.0
    assert "8 A its BMS allows" in held.stopped_by
    with pytest.raises(Refusal, match="within the day"):
        backup(unit, None, dark, quiet, Outage(25.0, 1.0), policy)


def test_the_sun_carries_an_outage_the_pack_alone_would_not(unit, roof, summer, dark) -> None:
    home, policy = household("flat", 24.0), Policy(soc_start=0.2)
    midday = Outage(9.0, 6.0)
    assert not backup(unit, None, dark, home, midday, policy).carried
    lit = backup(unit, roof, summer, home, midday, policy)
    assert lit.carried and lit.soc_end > lit.soc_start


def test_a_year_s_cycles_are_the_days_weighted_and_the_life_the_cycle_life_over_them(unit, roof, summer, dark) -> None:
    home = household("evening", 12.0)
    life = cycles_a_year(unit, roof, [(summer, 1.0), (summer, 3.0)], home)
    # The day's cycles by hand: the ampere-hours through the terminals at 211.2 V, in and out, over
    # twice 50 Ah, on the day run from the charge the day before left.
    first = a_day(unit, roof, summer, home)
    settled = a_day(unit, roof, summer, home, Policy(soc_start=first.traces.soc_end))
    amp_hours = float(np.abs(settled.traces.battery).sum()) * 300.0 / 3600.0 / V_FLAT
    assert life.days == pytest.approx((amp_hours / 100.0,) * 2, rel=1e-3)
    assert 0.3 < life.days[0] < 1.0
    # Two days alike: the year is 365 of them whatever their weights.
    assert life.cycles == pytest.approx(365.0 * life.days[0]) and life.cycle_life == LFP_CYCLES == 6000.0
    assert life.years == pytest.approx(6000.0 / life.cycles)
    assert cycles_a_year(unit, roof, [(summer, 1.0)], home, cycle_life=3000.0).years == pytest.approx(life.years / 2)
    # With a dark day for three quarters of the year (its pack left at the reserve, never cycled): a quarter.
    mixed = cycles_a_year(unit, roof, [(summer, 0.25), (dark, 0.75)], home)
    assert mixed.days[1] == 0.0 and mixed.cycles == pytest.approx(life.cycles / 4)
    never = cycles_a_year(unit, None, [(dark, 1.0)], home)
    assert never.cycles == 0.0 and never.years is None


def test_the_seasons_are_four_days_a_quarter_each() -> None:
    days = seasons(SITE)
    assert [w for _, w in days] == [0.25] * 4
    sums = [float(d.irradiance.sum()) for d, _ in days]
    # June's day is the longest and December's the shortest, as the sun's own hours are.
    assert day_length(50.0, 172) > day_length(50.0, 80) > day_length(50.0, 355)
    assert [(d.irradiance > 0).sum() for d, _ in days][1] == max((d.irradiance > 0).sum() for d, _ in days)
    assert sums[3] == min(sums) and [float(d.t_ambient[0]) for d, _ in days] == [10.0, 22.0, 12.0, 2.0]
    half = seasons(SITE, cloud=0.5)
    assert float(half[1][0].irradiance.sum()) == pytest.approx(0.5 * sums[1])


def test_an_array_the_stage_cannot_pass_gives_nothing_and_the_day_says_why(unit, ws, summer) -> None:
    long = solar(ws, series=24, tracking=0.99)  # 24 × 31 V = 744 V, over the 700 V bus
    done = a_day(unit, long, summer, household("flat", 12.0))
    assert not done.traces.pv.any() and done.energy.sun == 0.0
    assert [x.topic for x in done.limits] == ["bus"] and "Fewer modules in series" in done.limits[0].words
    assert np.abs(_residual(done.traces)).max() < 1e-6
