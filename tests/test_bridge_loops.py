"""A dual active bridge and a CLLC holding a voltage through time: their tuning held to the
closed forms it is made by, their runs to figures worked by hand, and their C replayed against
them."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim import pack
from motionsim.control import bridge_loops as bl
from motionsim.control.codegen import bridge_loops as cg
from motionsim.control.codegen.replay import compiler
from motionsim.control.power_loops import VOLTAGE_LOOP, Draw
from motionsim.errors import Refusal
from motionsim.power import cllc, dcdc

LI = pack.CHEMISTRIES["li-ion"]
V_BUS, C_BUS, F_SW = 800.0, 500e-6, 50e3
ETA = 0.98
ALL = 10**6


def _pack(**given) -> pack.Pack:
    # 96 cells of 200 Ah: 345 V named.
    return pack.Pack(LI, **({"series": 96, "capacity": 200.0, "i_discharge": 400.0, "i_charge": 100.0} | given))


def _bus_link(p: pack.Pack) -> bl.DabLink:
    """Two bridges alike for 100 kW, wound for the middle of the pack's voltages."""
    turns = math.sqrt(p.ocv(0.1) * p.v_full) / V_BUS
    return bl.DabLink(dcdc.solve_leakage(p.ocv(0.1), turns * V_BUS, 50e3, F_SW), turns, F_SW, 2, ETA)


def _bus(p: pack.Pack, soc: float, power: tuple[float, float], record: int = 0) -> tuple[bl.DabGains, bl.Held]:
    link = _bus_link(p)
    ends = bl.Ends(p.ocv(soc), p.r(soc), C_BUS)
    limits = bl.Limits(min(450.0, p.i_discharge or 450.0), min(450.0, p.accepts(soc)), "a")
    g = bl.dab_tuned(link, ends, V_BUS, limits)
    draw = Draw(np.array([0.0, 0.01, 0.06]), np.array([power[0], power[1], power[1]]))
    return g, bl.dab_through(g, link, ends, draw, measured="a", record=record)


def test_a_bridge_s_current_is_the_engine_s_power_and_its_loops_cross_over_where_asked() -> None:
    p = _pack()
    link = _bus_link(p)
    v_a, phi = p.ocv(0.5), 0.4
    # side a's current g·v_b·φ(π − φ), times v_a, is the engine's power through both bridges' leakage
    passed = 2 * dcdc._passed(v_a, link.turns * V_BUS, phi, F_SW, link.henry)
    assert v_a * link.g * V_BUS * phi * (math.pi - phi) == pytest.approx(passed, rel=1e-12)
    ends = bl.Ends(v_a, p.r(0.5), C_BUS)
    g = bl.dab_tuned(link, ends, V_BUS, bl.Limits(400.0, 100.0))
    w_i = F_SW / 4  # a quarter of its error a sample
    w_v = VOLTAGE_LOOP * w_i
    # The scheduled integrator moves the shift by k·error/slope a sample: it crosses over at k/ts.
    assert g.k_phi / g.ts == pytest.approx(w_i, rel=1e-12)
    # The bus sees the pack's current scaled by v_a / v_bus.
    assert g.kp_v == pytest.approx(w_v * C_BUS * V_BUS / v_a, rel=1e-12)
    assert g.ki_v == pytest.approx(g.kp_v * (w_v / 4) * g.ts, rel=1e-12)
    # On a pack, the voltage loop is an integrator crossing over through the pack's resistance.
    on_pack = bl.Ends(390.0, 0.0, 20e-6, p.ocv(0.5), p.r(0.5))
    gc = bl.dab_tuned(link, on_pack, p.v_full, bl.Limits(15.0, 0.0, "b"))
    assert gc.kp_v == 0.0 and gc.ki_v * p.r(0.5) / gc.ts == pytest.approx(w_v, rel=1e-12)


def test_the_bridge_holds_its_bus_through_a_full_load_step() -> None:
    p = _pack()
    _, run = _bus(p, 0.5, (0.0, 80e3))
    assert not run.collapsed and not run.limited.any()
    assert run.dip < 0.03 and run.v_max < 1.01 * V_BUS
    assert run.settle is not None and run.settle < 0.01
    # Settled, the pack gives the load's power over the stage's efficiency at its terminals.
    e, r = p.ocv(0.5), p.r(0.5)
    i = (e - math.sqrt(e * e - 4 * 80e3 / ETA * r)) / (2 * r)
    assert run.i_final == pytest.approx(i, rel=1e-3)


def test_a_nearly_empty_cold_pack_meets_its_limit_and_the_bus_sags() -> None:
    cold = _pack(temperature=-10.0, i_discharge=250.0)
    e, r = cold.ocv(0.1), cold.r(0.1)
    assert 250.0 * (e - 250.0 * r) * ETA < 85e3
    _, run = _bus(cold, 0.1, (0.0, 85e3))
    assert run.limited.any() and run.dip > 0.1
    assert run.i_peak == pytest.approx(250.0, rel=0.05)


def test_a_charger_holds_its_constant_current_and_then_its_constant_voltage() -> None:
    p = _pack()
    link_v, v = 390.0, p.ocv(0.5)
    link = bl.DabLink(dcdc.solve_leakage(link_v, link_v, 7.4e3, 100e3), link_v / v, 100e3, 1, ETA)
    i_cc, v_cv = 15.0, p.v_full
    draw = Draw(np.array([0.0, 0.03]), np.array([0.0, 0.0]))
    start = bl.Ends(link_v, 0.0, 20e-6, p.ocv(0.1), p.r(0.1))
    g = bl.dab_tuned(link, start, v_cv, bl.Limits(i_cc, 0.0, "b"))
    run = bl.dab_through(g, link, start, draw, measured="b")
    assert run.limited.any() and run.i_final == pytest.approx(i_cc, rel=1e-6)
    assert run.v_out[-1] == pytest.approx(p.ocv(0.1) + p.r(0.1) * i_cc, rel=1e-6) and run.v_max < v_cv
    assert run.i_settle is not None and run.i_settle < 0.005
    # Where the pack stands half its drop at the constant current under the constant voltage,
    # the voltage loop holds the cells there with half that current.
    e = v_cv - 0.5 * p.r(0.9) * i_cc
    full = bl.Ends(link_v, 0.0, 20e-6, e, p.r(0.9))
    run = bl.dab_through(bl.dab_tuned(link, full, v_cv, bl.Limits(i_cc, 0.0, "b")), link, full, draw, measured="b")
    assert run.v_out[-1] == pytest.approx(v_cv, rel=1e-6) and run.v_max < 1.001 * v_cv
    assert run.i_final == pytest.approx(0.5 * i_cc, rel=1e-4)


def _cllc_bus(p: pack.Pack) -> tuple[bl.CllcLink, bl.Ends]:
    turns = math.sqrt(p.ocv(0.1) * p.v_full) / V_BUS
    tank = cllc.proposed(turns * V_BUS, 55e3, 100e3)
    return bl.CllcLink(tank, turns, 100e3, 0.01 * V_BUS**2 / 100e3, 2), bl.Ends(p.ocv(0.5), p.r(0.5), C_BUS)


def test_a_cllc_at_resonance_is_its_series_resistance_alone_and_its_loop_crosses_over_where_asked() -> None:
    p = _pack()
    link, ends = _cllc_bus(p)
    v_a, v_b = 400.0, 0.98 * 400.0 / link.turns
    assert link.current(link.tank.f_res, (v_a, v_b)) == pytest.approx(
        (v_a / link.turns - v_b) / link.r_series, rel=1e-6
    )
    assert link.current(link.tank.f_res, (v_a, 1.02 * v_a / link.turns)) == 0.0  # nothing flows backwards
    g = bl.cllc_tuned(link, ends, V_BUS, bl.Limits(400.0, 0.0))
    low, *_ = cllc.reach(link.tank, ends.e_a, cllc.resistance(link.turns * V_BUS, 50e3))
    assert g.f_low <= low and g.f_high == pytest.approx(2 * link.tank.f_res)
    f = np.geomspace(g.f_low, g.f_high, bl.SLOPES)
    amps = np.array([link.current(float(x), (ends.e_a, V_BUS)) for x in f])
    steepest = float(np.min(np.diff(amps) / np.diff(f))) * V_BUS / ends.e_a
    assert g.ki_f * steepest == pytest.approx(0.25, rel=1e-12)


def test_the_cllc_holds_its_bus_through_a_full_load_step() -> None:
    p = _pack()
    link, ends = _cllc_bus(p)
    g = bl.cllc_tuned(link, ends, V_BUS, bl.Limits(400.0, 0.0))
    draw = Draw(np.array([0.0, 0.01, 0.06]), np.array([0.0, 80e3, 80e3]))
    run = bl.cllc_through(g, link, ends, draw)
    assert not run.collapsed and run.dip < 0.03 and run.v_max < 1.01 * V_BUS
    assert run.settle is not None and run.settle < 0.01
    # Settled, the pack gives the load's power and what the series resistance loses.
    i_b = 80e3 / V_BUS
    e, r = p.ocv(0.5), p.r(0.5)
    given = (V_BUS + link.r_series * i_b) * i_b
    assert run.i_final == pytest.approx((e - math.sqrt(e * e - 4 * given * r)) / (2 * r), rel=1e-3)
    assert g.f_low < run.u[-1] < g.f_high


def test_what_cannot_be_tuned_is_refused() -> None:
    p = _pack()
    with pytest.raises(Refusal):
        bl.dab_tuned(_bus_link(p), bl.Ends(400.0, 0.0, C_BUS), V_BUS, bl.Limits(400.0, 0.0, "c"))
    with pytest.raises(Refusal):
        bl.dab_tuned(_bus_link(p), bl.Ends(400.0, 0.0, C_BUS), V_BUS, bl.Limits(-1.0, 0.0))
    with pytest.raises(Refusal):
        cg.files("bus_cllc", _bus(p, 0.5, (0.0, 1e3), 10)[0], {}, [])


@pytest.mark.skipif(compiler() is None, reason="no C compiler")
def test_the_c_of_both_controllers_steps_as_the_simulation_to_the_last_bit() -> None:
    p = _pack(temperature=-10.0, i_discharge=250.0)
    g, run = _bus(p, 0.1, (0.0, 85e3), record=ALL)  # through its limit
    files = cg.files("bus_dab", g, run.recorded, ["a bridge on a cold pack"])
    link, ends = _cllc_bus(_pack())
    gc = bl.cllc_tuned(link, ends, V_BUS, bl.Limits(400.0, 0.0))
    draw = Draw(np.array([0.0, 0.01, 0.04]), np.array([0.0, 80e3, 80e3]))
    files |= cg.files("bus_cllc", gc, bl.cllc_through(gc, link, ends, draw, record=ALL).recorded, ["a CLLC"])
    done = cg.replay(files)
    assert done["passed"], done["said"]
    assert set(done["controllers"]) == {"bus_dab", "bus_cllc"}
    for found in done["controllers"].values():
        assert found["double"]["worst"] <= 1e-9 and found["float"]["worst"] <= 1e-3
        assert found["double"]["samples"] == found["float"]["samples"] > 1000
    # A C that steps otherwise fails its replay.
    name = f"bus_dab/{cg.names('bus_dab')[1]}"
    assert "(i_sat - i_m) / slope" in files[name]
    wrong = files | {name: files[name].replace("(i_sat - i_m) / slope", "(i_sat - i_m) / slope * 1.001")}
    assert not cg.replay(wrong)["passed"]
