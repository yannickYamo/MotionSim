"""The bus boost and the grid-forming inverter through time, held to figures worked by hand,
and their C replayed against them."""

from __future__ import annotations

import math

import numpy as np
import pytest

from motionsim import pack
from motionsim.control import power_loops as pl
from motionsim.control.codegen import power_loops as cg
from motionsim.control.codegen.replay import compiler
from motionsim.errors import Refusal

LI = pack.CHEMISTRIES["li-ion"]
F_SW = 20e3
C_BUS = 2e-3
V_BUS = 750.0


def _pack(**given) -> pack.Pack:
    # 96 cells of 200 Ah: 345 V named, 0.0288 Ω at 25 °C.
    return pack.Pack(LI, **({"series": 96, "capacity": 200.0, "i_discharge": 400.0, "i_charge": 100.0} | given))


def _boost(p: pack.Pack, soc: float, time, power, *, v_clamp: float = 850.0, record: int = 0):
    inductance = pl.boost_inductance(p.ocv(0.5), V_BUS, 80e3, F_SW, 2)
    stage, battery = pl.BoostStage(inductance, 2, C_BUS), pl.Battery(p, soc)
    g = pl.boost_tuned(stage, battery, F_SW, V_BUS, i_converter=450.0)
    return g, pl.bus_through(
        g, stage, battery, pl.Draw(np.asarray(time, float), np.asarray(power, float)),
        v_clamp=v_clamp, record=record,
    )  # fmt: skip


def test_the_boost_holds_its_bus_through_a_full_load_step() -> None:
    _, bus = _boost(_pack(), 0.5, [0.0, 0.01, 0.06], [0.0, 80e3, 80e3])
    assert not bus.collapsed and not bus.limited.any()
    assert bus.v_min > 0.97 * V_BUS and bus.v_max < 1.01 * V_BUS
    assert bus.settle is not None and bus.settle < 0.01
    # Settled, the pack gives the load's power at its terminals: i·(ocv − R·i) = 80 kW.
    e, r = _pack().ocv(0.5), _pack().r(0.5)
    i = (e - math.sqrt(e * e - 4 * 80e3 * r)) / (2 * r)
    assert bus.i_pack[-1] == pytest.approx(i, rel=2e-3)


def test_a_nearly_empty_cold_pack_meets_its_limit_and_the_bus_sags() -> None:
    cold = _pack(temperature=-10.0, i_discharge=250.0)
    # At its BMS's 250 A, the pack nearly empty and at −10 °C gives at most 250·(ocv − 250·R).
    e, r = cold.ocv(0.1), cold.r(0.1)
    assert 250.0 * (e - 250.0 * r) < 85e3
    _, bus = _boost(cold, 0.1, [0.0, 0.01, 0.06], [0.0, 85e3, 85e3])
    assert bus.limited.any()
    assert bus.v_min < 0.9 * V_BUS  # sagged by more than a tenth
    assert bus.i_peak >= 0.98 * 250.0
    # The same load, the pack half charged and warm: held.
    _, warm = _boost(_pack(), 0.5, [0.0, 0.01, 0.06], [0.0, 85e3, 85e3])
    assert warm.v_min > 0.97 * V_BUS and not warm.limited.any()


@pytest.mark.parametrize("temperature", [25.0, -5.0])
def test_power_coming_back_past_what_the_pack_takes_goes_to_the_clamp(temperature: float) -> None:
    p = _pack(temperature=temperature)
    taken = p.accepts(1.0)
    assert taken == (100.0 if temperature > 0 else 0.0)
    _, bus = _boost(p, 1.0, [0.0, 0.01, 0.11, 0.15], [0.0, -60e3, 0.0, 0.0], v_clamp=800.0)
    assert bus.returned_over and bus.v_max == pytest.approx(800.0)
    # 60 kW for 0.1 s, less what the pack takes at its terminals and what lifts the bus to the clamp.
    v_pack = p.ocv(1.0) + p.r(1.0) * taken
    lifted = 0.5 * C_BUS * (800.0**2 - V_BUS**2)
    assert bus.dumped == pytest.approx((60e3 - taken * v_pack) * 0.1 - lifted, rel=0.01)
    assert bus.clamp_peak == pytest.approx(60e3 - taken * v_pack, rel=0.05)


def test_power_the_pack_takes_is_not_sent_to_the_clamp() -> None:
    # 30 kW back into a half-charged warm pack: 30 kW / 372 V is under its 100 A.
    _, bus = _boost(_pack(), 0.5, [0.0, 0.01, 0.06], [0.0, -30e3, -30e3])
    assert not bus.returned_over and bus.dumped == 0.0 and bus.v_max < 1.01 * V_BUS


def test_a_boost_is_refused_a_bus_under_its_pack() -> None:
    with pytest.raises(Refusal):
        pl.boost_tuned(pl.BoostStage(1e-4, 2, C_BUS), pl.Battery(_pack(), 0.5), F_SW, 300.0, i_converter=450.0)
    with pytest.raises(Refusal):
        pl.boost_tuned(pl.BoostStage(1e-4, 5, C_BUS), pl.Battery(_pack(), 0.5), F_SW, V_BUS, i_converter=450.0)


# The grid-forming inverter: 100 kVA at 400 V, 50 Hz, on an 800 V bus, twice its rated current at most.
KVA, V_LL, F = 100.0, 400.0, 50.0
I_RATED = math.sqrt(2) * KVA * 1e3 / (math.sqrt(3) * V_LL)


def _forming():
    return pl.forming_tuned(V_LL, F, *pl.forming_filter(KVA, V_LL, F), 16e3, 2.0 * I_RATED)


def test_a_resistive_load_step_recovers_within_a_cycle() -> None:
    run = pl.forming_through(_forming(), 800.0, 0.15, pl.Connected(loads=(pl.LinearLoad(40.0, 1.0, at=0.02),)))
    assert run.recover is not None and run.recover < 1.0 / F
    assert run.v_rms[-1] == pytest.approx(V_LL, rel=0.01)
    # Settled, the bus gives the load's 40 kW (the filter takes nothing but its reactive power).
    assert run.p_bus[-1] == pytest.approx(40e3, rel=0.02)
    assert not run.limited.any()


def test_a_motor_of_a_third_of_the_rating_starts() -> None:
    run = pl.forming_through(_forming(), 800.0, 1.6, pl.Connected(motors=(pl.motor_for(33.0, 4, V_LL, F, at=0.05),)))
    assert run.started and run.start_time is not None and run.start_time < 1.5
    # It draws about six times its current on the line: more than the limit, so the voltage gives way.
    assert run.limited.any() and run.dip > 0.2
    assert run.i_peak < 1.2 * run.i_limit
    assert run.v_rms[-1] == pytest.approx(V_LL, rel=0.01)


def test_a_motor_past_what_the_limit_starts_stalls_and_the_voltage_collapses() -> None:
    run = pl.forming_through(_forming(), 800.0, 1.0, pl.Connected(motors=(pl.motor_for(110.0, 4, V_LL, F, at=0.05),)))
    assert run.started is False and run.start_time is None
    assert run.dip > 0.6 and run.recover is None
    assert run.limited[-100:].all()


def test_power_coming_back_is_given_to_the_bus() -> None:
    run = pl.forming_through(_forming(), 800.0, 0.2, pl.Connected(returned=(pl.Returned(20.0, at=0.05),)))
    assert run.e_back == pytest.approx(20e3 * 0.15, rel=0.02)
    assert run.v_rms[-1] == pytest.approx(V_LL, rel=0.01)


def test_a_motor_is_made_with_about_six_times_its_current_locked() -> None:
    m = pl.motor_for(25.0, 4, V_LL, F)
    w = 2 * math.pi * F
    locked = (V_LL / math.sqrt(3)) / math.hypot(m.rs + m.rr, w * (m.lls + m.llr))
    rated = 25e3 / (0.85 * 0.92) / (math.sqrt(3) * V_LL)
    assert 5.5 < locked / rated < 7.0


@pytest.mark.skipif(compiler() is None, reason="no C compiler")
def test_the_c_of_both_controllers_steps_as_the_simulation() -> None:
    g, bus = _boost(
        _pack(temperature=-10.0, i_discharge=250.0), 0.1, [0.0, 0.01, 0.04], [0.0, 85e3, 85e3], record=10**6
    )
    files = cg.boost_files(g, bus.recorded, ["a bus boost on a cold pack"])
    gf = _forming()
    run = pl.forming_through(
        gf, 800.0, 0.3, pl.Connected(motors=(pl.motor_for(25.0, 4, V_LL, F, at=0.02),)), record=10**6
    )
    files |= cg.forming_files(gf, run.recorded, ["a motor started across the line"])
    done = cg.replay(files)
    assert done["passed"], done["said"]
    for found in done["controllers"].values():
        assert found["double"]["worst"] <= 1e-9
