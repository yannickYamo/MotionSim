"""The bus the unit's stages share: the boost's admittance against what the stages draw (T25)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from motionsim import pack as packs
from motionsim.control import power_loops as loops
from motionsim.power.system import capacitors, stability
from motionsim.service.unit.model import unit_of


@pytest.fixture(scope="module")
def usual(tmp_path_factory):
    from motionsim import page

    return unit_of({}, page.Workspace(tmp_path_factory.mktemp("ws")))[0]


def _boost(unit, c_share: float):
    pack, v_bus = unit.pack, unit.boost.v_bus
    v_pack, f = pack.ocv(packs.LOW), unit.boost.part.f_sw
    henry = loops.boost_inductance(v_pack, v_bus, unit.rated_va, f, unit.boost.phases)
    c = capacitors.bus_capacitance(unit)
    tuned = loops.BoostStage(henry, unit.boost.phases, c)
    g = loops.boost_tuned(tuned, loops.Battery(pack, packs.LOW), f, v_bus, i_converter=1.5 * unit.rated_va / v_pack)
    return g, replace(tuned, capacitance=c * c_share), v_pack, v_bus, f


def _both(unit, c_share: float, kw: float):
    """The margin and the time run on a bus of c_share of its bank, kw drawn at a constant power."""
    g, stage, v_pack, v_bus, f = _boost(unit, c_share)
    draws = (stability.Draw("load", kw, 2 * np.pi * f * 5),)
    holding = stability.Holding(g, stage, v_pack, v_bus, kw, unit.pack.r(packs.LOW))
    m = stability.margin(holding, stability.drawn(draws, v_bus), f / 2, draws)
    draw = loops.Draw(np.array([0.0, 0.01, 0.06]), np.array([0.0, kw, kw]))
    run = loops.bus_through(g, stage, loops.Battery(unit.pack, packs.LOW), draw, v_clamp=1.1 * v_bus)
    return m, run


def test_the_usual_unit_bus_holds_still_with_room(usual) -> None:
    m = stability.bus_margin(usual, 80e3)
    assert m is not None and m.stable and m.vector >= stability.ENOUGH
    assert m.level.name == "ok"
    # A heavier constant-power draw takes room from it.
    light = stability.bus_margin(usual, 8e3)
    assert light is not None and light.vector > m.vector


@pytest.mark.parametrize(("share", "holds"), [(0.3, True), (0.1, False)])
def test_the_margin_says_what_the_bus_does_through_time(usual, share: float, holds: bool) -> None:
    """Where the margin says the bus holds, the run through a step to full load settles; where it
    says the bus swings, the run does not settle."""
    m, run = _both(usual, share, 80e3)
    assert m.stable is holds
    assert (run.settle is not None) is holds


def test_the_rational_form_follows_the_exact_delay_where_the_loops_act(usual) -> None:
    g, stage, v_pack, v_bus, _ = _boost(usual, 1.0)
    holding = stability.Holding(g, stage, v_pack, v_bus, 80e3, 0.01)
    s = 1j * 2 * np.pi * np.logspace(1, 3.5, 40)
    num, den = holding.rational()
    rational = np.polyval(num, s) / np.polyval(den, s)
    assert np.allclose(rational, holding.at(s), rtol=0.01)


def test_with_no_boost_nothing_holds_the_bus_by_a_loop(usual) -> None:
    assert stability.bus_margin(replace(usual, boost=None), 80e3) is None
    assert stability.bus_margin(replace(usual, boost=replace(usual.boost, kind="dab")), 80e3) is None
