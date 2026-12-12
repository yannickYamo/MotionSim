"""Three-level legs through time: the unit's output and a drive's T-type front end, each holding
what its two-level loops hold while the bus's two halves are kept within their band, and their
C replayed against them to the last bit."""

from __future__ import annotations

import cmath
import math
import sys
from dataclasses import replace

import numpy as np
import pytest

from motionsim import front_end as fe
from motionsim.control import front_end as fc
from motionsim.control import power_loops as pl
from motionsim.control import three_level_loops as tl
from motionsim.control.codegen import three_level_loops as cg
from motionsim.control.codegen.replay import compiler
from motionsim.engine.modulation import Pwm
from motionsim.errors import Refusal
from motionsim.power import ac_out, three_level

# To the last bit on the system the figures are made on; elsewhere the maths library may round the last one otherwise.
LAST_BIT = 0.0 if sys.platform == "linux" else 1e-12

# The output: 100 kVA at 400 V, 50 Hz, on an 800 V bus of 2 mF (two halves of 4 mF), its filter
# sized for three levels at 16 kHz, twice its rated current at most.
KVA, V_LL, F, V_BUS, C_BUS, F_S = 100.0, 400.0, 50.0, 800.0, 2e-3, 16e3
OUTPUT = ac_out.Output(V_LL, F)
FILTER = three_level.sized_filter(OUTPUT, KVA * 1e3, V_BUS, F_S)
I_RATED = math.sqrt(2) * KVA * 1e3 / (math.sqrt(3) * V_LL)


def _forming() -> tl.Forming3Gains:
    base = pl.forming_tuned(V_LL, F, FILTER.henry, FILTER.farad, F_S, 2.0 * I_RATED)
    return tl.forming3_tuned(base, 2 * C_BUS, V_BUS)


def test_a_load_step_recovers_as_on_two_levels_and_the_halves_swing_by_their_neutral_current() -> None:
    run = tl.forming3_through(
        _forming(), tl.Halves(V_BUS, 2 * C_BUS), 0.3, pl.Connected(loads=(pl.LinearLoad(80.0, 1.0, at=0.02),))
    )
    assert run.ac.recover is not None and run.ac.recover < 1.0 / F
    assert run.ac.v_rms[-1] == pytest.approx(V_LL, rel=0.01)
    assert not run.ac.limited.any()
    # Settled, the bus gives the load's 80 kW over a period of the output.
    assert run.ac.p_bus[run.ac.t >= 0.3 - 1.0 / F].mean() == pytest.approx(80e3, rel=0.01)
    # What each half swings by is what the steady three-level stage says its neutral current
    # leaves on the halves at this load: the balance does not fight the ripple at three times
    # the output's frequency, it holds the mean.
    u, i = ac_out.behind_filter(OUTPUT, 80e3, 0.0, FILTER)
    current = three_level.neutral_current(
        abs(i) / math.sqrt(2), 2 * abs(u) / V_BUS, math.cos(cmath.phase(u) - cmath.phase(i)), Pwm.space_vector
    )
    assert run.neutral.swing == pytest.approx(three_level.neutral_ripple(current, F, C_BUS), rel=0.25)
    assert run.balanced and run.neutral.back == 0.0
    assert run.neutral.most < 0.2 * run.neutral.band == pytest.approx(0.2 * tl.NP_BAND * V_BUS / 2)


def test_a_motor_starts_and_the_halves_are_held_through_it() -> None:
    run = tl.forming3_through(
        _forming(), tl.Halves(V_BUS, 2 * C_BUS), 1.6, pl.Connected(motors=(pl.motor_for(33.0, 4, V_LL, F, at=0.05),))
    )
    assert run.ac.started and run.ac.start_time is not None and run.ac.start_time < 1.5
    assert run.ac.limited.any() and run.ac.dip > 0.2
    assert run.ac.v_rms[-1] == pytest.approx(V_LL, rel=0.01)
    # At the current limit and a low power factor the neutral current is at its largest: each
    # half's mean over a period is held within its band all through, its instants not far past.
    assert run.balanced and run.neutral.back == 0.0
    assert run.neutral.most < run.neutral.band
    assert run.neutral.peak < 3.0 * run.neutral.band


def test_halves_started_apart_with_a_mismatch_are_pulled_together_and_without_the_balance_are_not() -> None:
    g = _forming()
    # 60 V each half off its share, and 2 A drawn from the upper half alone.
    bus = tl.Halves(V_BUS, 2 * C_BUS, offset=120.0, bleed=2.0)
    for kw in (60.0, 5.0):
        connected = pl.Connected(loads=(pl.LinearLoad(kw, 1.0),))
        run = tl.forming3_through(g, bus, 0.3, connected)
        assert run.neutral.peak > 0.95 * 60.0 and run.neutral.back is not None and run.neutral.back < 0.1
        last = run.ac.t >= 0.3 - 1.0 / F
        assert abs(run.neutral.v_up[last] - run.neutral.v_low[last]).mean() / 2 < 0.1 * run.neutral.band
        assert run.ac.v_rms[-1] == pytest.approx(V_LL, rel=0.01)
        # Without the balance the mismatch keeps them apart.
        alone = tl.forming3_through(replace(g, kp_np=0.0), bus, 0.3, connected)
        assert abs(alone.neutral.v_up[last] - alone.neutral.v_low[last]).mean() / 2 > 0.5 * alone.neutral.band


# The front end: 30 kW from a 400 V, 50 Hz mains onto a 700 V link of 1 mF (two halves of 2 mF).
LINE = fe.Mains(400.0, 50.0, 3)
P_RATED, V_DC, C_LINK = 30e3, 700.0, 1e-3
DRAW = fc.Draw(np.array([0.0, 0.02, 0.1, 0.12, 0.2]), np.array([6e3, 30e3, 30e3, -15e3, -15e3]))


def _t_type() -> tl.TGains:
    return tl.t_type_tuned(fc.tuned(LINE, fc.Stage(P_RATED, 1e-3, C_LINK, True), V_DC, 20e3), 2 * C_LINK)


def test_the_t_type_front_end_holds_its_link_and_its_halves_through_a_step_and_braking() -> None:
    run = tl.t_type_through(LINE, _t_type(), tl.Halves(V_DC, 2 * C_LINK), DRAW)
    link = run.link
    assert not link.collapsed
    assert link.v_min > 0.98 * V_DC and link.v_max < 1.02 * V_DC
    assert link.thd is not None and link.thd < 0.01
    # Braking at 15 kW: the mains takes it back, 15 kW less what the stage loses, which is nought here.
    assert link.p_in[-1] == pytest.approx(-15e3, rel=0.03)
    assert run.balanced and run.neutral.most < 0.1 * run.neutral.band
    # Its link is held as the two-level active front end's is on the same loops.
    two = fc.link_through(LINE, True, fc.tuned(LINE, fc.Stage(P_RATED, 1e-3, C_LINK, True), V_DC, 20e3),
                          fc.DcLink(C_LINK, V_DC), DRAW)  # fmt: skip
    assert link.v_min == pytest.approx(two.v_min, abs=2.0) and link.v_max == pytest.approx(two.v_max, abs=2.0)


def test_the_t_type_front_ends_halves_with_a_mismatch_are_held_only_by_its_balance() -> None:
    bus = tl.Halves(V_DC, 2 * C_LINK, offset=100.0, bleed=1.0)
    run = tl.t_type_through(LINE, _t_type(), bus, DRAW)
    assert run.balanced and run.neutral.most < 0.2 * run.neutral.band
    alone = tl.t_type_through(LINE, replace(_t_type(), kp_np=0.0), bus, DRAW)
    assert not alone.balanced and alone.neutral.most > 10.0 * run.neutral.most


def test_a_t_type_front_end_is_three_phases() -> None:
    with pytest.raises(Refusal):
        tl.t_type_tuned(fc.tuned(fe.Mains(230.0, 50.0, 1), fc.Stage(3e3, 1e-3, 1e-3, True), 400.0, 40e3), 1e-3)


@pytest.mark.skipif(compiler() is None, reason="no C compiler")
def test_the_c_of_both_controllers_steps_as_the_simulation_to_the_last_bit() -> None:
    g = _forming()
    run = tl.forming3_through(
        g, tl.Halves(V_BUS, 2 * C_BUS, offset=40.0, bleed=0.5), 0.3,
        pl.Connected(motors=(pl.motor_for(25.0, 4, V_LL, F, at=0.02),)), record=10**6,
    )  # fmt: skip
    files = cg.forming3_files(g, run.ac.recorded, ["a motor started on three levels"])
    gt = _t_type()
    ran = tl.t_type_through(LINE, gt, tl.Halves(V_DC, 2 * C_LINK, offset=50.0, bleed=0.3), DRAW, record=10**6)
    files |= cg.t_type_files(gt, math.sqrt(2) * LINE.v_phase, ran.link.recorded, (V_DC, 6e3), ["a T-type front end"])
    done = cg.replay(files)
    assert done["passed"], done["said"]
    assert set(done["controllers"]) == {"forming3", "t_type"}
    for found in done["controllers"].values():
        assert found["double"]["worst"] <= LAST_BIT and found["double"]["samples"] > 4000
