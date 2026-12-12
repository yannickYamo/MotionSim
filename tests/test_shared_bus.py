"""The whole unit on one shared bus at once (control/shared_bus.py): every stage with its own
loops, run together on the one bus capacitor."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from motionsim import pack as packs
from motionsim.control import power_loops as loops
from motionsim.control import shared_bus as sb
from motionsim.control import unit_bridges
from motionsim.errors import Refusal
from motionsim.power.system import stability
from motionsim.service.unit.model import unit_of

# A bank a thousand times the unit's: the bus cannot move, and the coupling adds nothing.
STIFF = 1000.0


@pytest.fixture(scope="module")
def usual(tmp_path_factory):
    from motionsim import page

    return unit_of({}, page.Workspace(tmp_path_factory.mktemp("ws")))


@pytest.fixture(scope="module")
def started(usual):
    """The usual unit's own runs at once (half the load at 20 ms, the motor at 100 ms, the 12 V
    side's step at 5 ms) through the motor's first instants: on its own bank, and on a stiff one."""
    unit, u = usual
    events = sb.events_of(unit, u, charging=False)
    return events, sb.run_together(unit, u, 0.2, events), sb.run_together(unit, u, 0.2, events, bank=STIFF)


def test_on_a_stiff_bus_the_output_runs_as_its_own_run(usual, started) -> None:
    """The output's figures together match forming_through's on a fixed bus: the same controller
    and plant, its legs on a bus that does not move. Its plant takes a finer step together (the
    fastest controller's sub-step, 1.25 µs against 7.8 µs) and its traces are read at the start
    of each sample rather than the end, so a sample's time and a few volts are allowed."""
    unit, _ = usual
    events, _, stiff = started
    alone = loops.forming_through(sb.forming_stage(unit), sb.bus_voltage(unit), 0.2, events.connected)
    ran = stiff.output
    assert ran.dip == pytest.approx(alone.dip, abs=0.005)
    assert ran.recover is not None and alone.recover is not None
    assert abs(ran.recover - alone.recover) <= 2 * float(alone.t[1])
    assert ran.i_peak == pytest.approx(alone.i_peak, rel=0.01)
    assert stiff.dip < 1e-3 and stiff.overshoot < 1e-3


def test_on_a_stiff_bus_the_twelve_volt_supply_runs_as_its_own_run(usual, started) -> None:
    """The 12 V supply's side and its current from the bus together match aux_run's: within 0.2 %
    of the 12 V side's least and 1 % of the current's peak (its bus moves by under 0.03 %)."""
    unit, _ = usual
    _, alone = unit_bridges.aux_run(unit)
    stiff = started[2]
    first = stiff.t <= float(alone.t[-1])
    assert stiff.v_twelve is not None
    assert float(stiff.v_twelve[first].min()) == pytest.approx(alone.v_min, rel=2e-3)
    assert float(stiff.currents["12 V supply"][first].max()) == pytest.approx(float(alone.i_a.max()), rel=0.01)


def test_on_a_stiff_bus_the_boost_runs_as_its_own_run(usual, started) -> None:
    """The boost together and its own run (bus_through) through the same draw, the power the
    stages drew together: the pack's current within 3 % of its peak at every instant (2 % at the
    motor's start, where the draw moves fastest) and 0.5 % over the run, and the bus as still.
    Its own run is given the draw at its samples and steps its plant on its own grid, where the
    run together feeds the draw measured a step before: that is the difference left."""
    unit, u = usual
    stiff = started[2]
    g, stage, battery = sb.boost_stage(unit, float(u.get("cells_cold") or 0))
    power = (stiff.currents["inverter"] + stiff.currents["12 V supply"]) * stiff.v_bus
    draw = loops.Draw(stiff.t, power)
    big = replace(stage, capacitance=STIFF * stage.capacitance)
    alone = loops.bus_through(g, big, battery, draw, v_clamp=sb.CLAMP * g.v_ref)
    # Its own run keeps each sample's state at the sample's end, under the sample's start.
    together = np.interp(alone.t + g.ts, stiff.t, stiff.currents["pack current"])
    off = together - alone.i_pack
    assert np.max(np.abs(off)) <= 0.03 * alone.i_peak
    assert np.sqrt(np.mean(off * off)) <= 0.005 * alone.i_peak
    assert stiff.v_min == pytest.approx(alone.v_min, rel=1e-3)


@pytest.mark.parametrize("held", ["boost", "pack", "dab"])
def test_the_energy_balances(usual, held: str) -> None:
    """What the cells give is what the pack and the bus stage lose, the clamp takes, the output
    and the 12 V supply draw and the bus and the boost's inductors hold, within 1 %: through
    the motor's start, on a bus held by a boost, by bridges, and by the pack itself."""
    unit, u = usual
    if held == "pack":
        unit = replace(unit, boost=None)
    elif held == "dab":
        unit = replace(unit, boost=replace(unit.boost, kind="dab"))
    ran = sb.run_together(unit, u, 0.13, sb.events_of(unit, u, charging=False))
    e = ran.energy
    assert ran.held_by == held
    assert e["cells"] > 1e3 and e["drawn"] > 0.9 * e["cells"]
    assert abs(e["residual"]) <= 0.01 * e["cells"]


def _margin(unit, share: float, kw: float) -> stability.Margin:
    """The small-signal margin of the boost on share of its bank, against what the unit's
    stages draw at kw: the inverter and the 12 V supply, each to its own loop's reach."""
    g, stage, battery = sb.boost_stage(unit)
    cut = replace(stage, capacitance=share * stage.capacitance)
    draws = stability._draws(unit, kw, 0.0)
    v_pack, r = battery.pack.ocv(packs.LOW), battery.pack.r(packs.LOW)
    holding = stability.Holding(g, cut, v_pack, g.v_ref, sum(d.power for d in draws), r)
    return stability.margin(holding, stability.drawn(draws, g.v_ref), (unit.boost.part.f_sw or 50e3) / 2, draws)


@pytest.mark.parametrize(("share", "holds"), [(0.3, True), (0.07, False)])
def test_the_margin_says_what_the_bus_does_together(usual, share: float, holds: bool) -> None:
    """Where the margin says the bus holds, the run together through a step to the full load
    settles; where it says the bus swings, it swings and does not settle. At a tenth of the
    bank (tests/test_bus_stability.py's cut) the run together is at its edge and settles,
    slowly: the inverter's filter, its legs made from the bus as it stands, damps the bus at the
    3.5 kHz the margin's constant-power inverter leaves undamped. At 7 % both say it swings."""
    unit, u = usual
    m = _margin(unit, share, 80e3)
    events = sb.Events(loops.Connected((loops.LinearLoad(80.0, 1.0, at=0.01),)))
    ran = sb.run_together(unit, u, 0.06, events, bank=share)
    assert m.stable is holds
    assert (ran.settle is not None) is holds
    if not holds:
        late = ran.t > 0.04
        assert np.ptp(ran.v_bus[late]) > 0.1 * ran.v_ref


def test_a_motor_start_pulls_the_bus_together(usual, started) -> None:
    """The motor started on the output dips the bus it shares: far deeper than on a stiff bank,
    and than the boost's own run through a step to the full load at a constant power, its least
    at the motor's first instants, where the output dips too; the inverter, drawing the same
    power from a lower bus, draws more current. (The output's own dip is not made deeper here:
    the bus stays above what the output needs but for an instant, and the sag cuts short the
    power the inverter pulls at the start, after which its deepest fall comes.)"""
    unit, u = usual
    _, together, stiff = started
    g, stage, battery = sb.boost_stage(unit, float(u.get("cells_cold") or 0))
    full = 1e3 * float(u["load"]["kw"])
    own = loops.bus_through(g, stage, battery, loops.Draw(np.array([0.0, 0.01, 0.06]), np.array([0.0, full, full])),
                            v_clamp=sb.CLAMP * g.v_ref)  # fmt: skip
    assert together.dip > 0.1
    assert together.dip > 10 * stiff.dip and together.dip > 5 * (1.0 - own.v_min / g.v_ref)
    least = float(together.t[np.argmin(together.v_bus)])
    assert 0.1 <= least <= 0.11
    out = together.output
    assert 0.1 <= float(out.t[np.argmin(out.v_rms)]) <= 0.11 and out.dip > 0.2
    assert together.least["inverter"] < stiff.least["inverter"] - 100.0
    assert together.currents["inverter"].max() > stiff.currents["inverter"].max()


@pytest.mark.parametrize("data", [{}, {"application": "home_battery"}])
def test_the_unit_runs_together_and_passes(tmp_path, data: dict) -> None:
    """The usual unit and a home battery through their own runs at once: every stage within its
    limits, the bus settled after the last change, the least bus each stage saw kept."""
    from motionsim import page

    unit, u = unit_of(data, page.Workspace(tmp_path))
    ran = sb.run_together(unit, u, 0.3, sb.events_of(unit, u))
    assert ran.ok, (ran.within, ran.notes)
    assert ran.settle is not None and ran.settle < 0.05
    assert set(ran.least) >= {"bus stage", "inverter"}
    assert all(v > 0.5 * ran.v_ref for v in ran.least.values())
    traces = ran.traces()
    assert {"t", "bus", "output", "bus stage", "inverter"} <= set(traces)
    assert traces["output"].shape == ran.t.shape


def test_three_level_legs_run_together_with_their_halves(usual) -> None:
    """On three-level legs the two halves together are the shared bus: the middle is held."""
    unit, u = usual
    unit = replace(unit, legs="t_type")
    ran = sb.run_together(unit, u, 0.13, sb.events_of(unit, u, charging=False))
    assert ran.neutral is not None and ran.neutral.back is not None
    assert ran.ok and abs(ran.energy["residual"]) <= 0.01 * ran.energy["cells"]


def test_a_charger_feeds_the_pack_under_the_bus_stage(usual) -> None:
    """A charger at its constant current, with the cells warm enough to take it, gives the pack
    what its own run gives; with the cells at freezing, the run goes on without it and says so."""
    unit, u = usual
    _, alone = unit_bridges.charger_run(unit)
    warm = sb.run_together(unit, u, 0.03, sb.Events(charging=True, t_cells=25.0))
    assert float(warm.currents["charger"][-1]) == pytest.approx(alone.i_final, rel=0.01)
    assert warm.energy["charged"] > 0 and abs(warm.energy["residual"]) <= 0.01 * abs(warm.energy["cells"]) + 1.0
    cold = sb.run_together(unit, u, 0.01, sb.Events(charging=True, t_cells=0.0))
    assert "charger" not in cold.within and any("charger" in n for n in cold.notes)


def test_figures_out_of_reach_are_refused(usual) -> None:
    unit, u = usual
    with pytest.raises(Refusal):
        sb.run_together(unit, u, 0.0, sb.Events())
    with pytest.raises(Refusal):
        sb.run_together(unit, u, 0.01, sb.Events(), bank=0.0)


def test_the_output_does_not_wind_up_while_a_bridge_held_bus_sags(tmp_path) -> None:
    """A motor start pulls a CLLC-held bus far down; the output's voltage loop holds while its
    legs are out of voltage, so it recovers with the bus instead of overshooting for long (D339)."""
    from motionsim import page
    from motionsim.service.unit.model import unit_of

    unit, u = unit_of({"boost": {"kind": "cllc", "bridges": 2}}, page.Workspace(tmp_path))
    t = sb.run_together(unit, u, 0.25, sb.events_of(unit, u))
    assert t.dip > 0.5  # the bus does sag: the case is the one meant
    assert t.output.recover is not None and t.output.recover < 0.15
