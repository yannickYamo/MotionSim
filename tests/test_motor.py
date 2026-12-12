from __future__ import annotations

import json
import math
from dataclasses import replace

import numpy as np
import pytest
from conftest import V_REF, line, linear_device
from test_mosfet import fet
from test_mosfet import op as fet_op

from motionsim.drivers import Asking, at_speed_and_torque, speed_torque_map
from motionsim.engine import OperatingPoint, solve
from motionsim.measured import DoublePulse, apply_double_pulse
from motionsim.motor import Motor, Pmsm, Unreachable, operating_state

SPM = Motor(pole_pairs=4, flux_linkage=0.1, ld=0.008, lq=0.008, rs=1.0)
IPM = Motor(pole_pairs=4, flux_linkage=0.1, ld=0.006, lq=0.015, rs=0.5)
SPM_MACHINE = Pmsm(pole_pairs=4, flux_linkage=0.1, ld=0.008, lq=0.008, rs=1.0)


def torque_of(m: Motor, i_d: float, i_q: float) -> float:
    return 1.5 * m.pole_pairs * (m.flux_linkage * i_q + (m.ld - m.lq) * i_d * i_q)


def test_surface_magnet_motor_uses_only_torque_current() -> None:
    s = operating_state(SPM, rpm=3000, torque=2.0, v_max=150.0)
    assert s.i_d == 0.0
    assert s.i_q == pytest.approx(2.0 / (1.5 * 4 * 0.1))
    w = 4 * 2 * math.pi * 3000 / 60
    assert s.v_q == pytest.approx(1.0 * s.i_q + w * 0.1)
    assert s.v_d == pytest.approx(-w * 0.008 * s.i_q)
    assert s.f_out == pytest.approx(200.0)
    assert not s.field_weakening


@pytest.mark.parametrize("motor", [SPM, IPM])
def test_electrical_power_equals_shaft_power_plus_copper_loss(motor: Motor) -> None:
    s = operating_state(motor, rpm=2000, torque=3.0, v_max=400.0)
    electrical = 3 * (s.v_peak / math.sqrt(2)) * s.i_rms * s.power_factor
    assert electrical == pytest.approx(s.p_shaft + s.p_copper, rel=1e-9)
    assert s.p_shaft == pytest.approx(3.0 * 2 * math.pi * 2000 / 60)


def test_salient_motor_takes_the_least_current_for_the_torque() -> None:
    s = operating_state(IPM, rpm=500, torque=4.0, v_max=400.0)
    assert s.i_d < 0  # reluctance torque is used
    assert torque_of(IPM, s.i_d, s.i_q) == pytest.approx(4.0, rel=1e-6)
    amplitude = math.hypot(s.i_d, s.i_q)
    for delta in (-0.3, 0.3):
        i_d = s.i_d + delta
        i_q = 4.0 / (1.5 * 4 * (0.1 + (0.006 - 0.015) * i_d))
        assert math.hypot(i_d, i_q) > amplitude


def test_field_weakening_holds_voltage_at_the_limit_and_keeps_the_torque() -> None:
    free = operating_state(SPM, rpm=6000, torque=1.0, v_max=1000.0)
    limited = operating_state(SPM, rpm=6000, torque=1.0, v_max=150.0)
    assert free.v_peak > 150.0 and limited.field_weakening
    assert limited.v_peak == pytest.approx(150.0, rel=1e-6)
    assert limited.i_d < 0
    assert torque_of(SPM, limited.i_d, limited.i_q) == pytest.approx(1.0, rel=1e-6)
    assert limited.i_rms > free.i_rms


def test_unreachable_points_are_refused() -> None:
    with pytest.raises(Unreachable, match="more voltage"):
        operating_state(SPM, rpm=30000, torque=1.0, v_max=150.0)
    capped = SPM.model_copy(update={"i_max": 2.0})
    with pytest.raises(Unreachable, match="above the motor's"):
        operating_state(capped, rpm=1000, torque=5.0, v_max=150.0)
    # A hair over the limit is not written as the limit itself. This motor takes 1.17851 A rms
    # for each N·m, so 0.9966 N·m needs 1.1745 A: against a 1.174 A limit, three figures would
    # read "needs 1.17 A rms, above the motor's 1.174 A limit".
    close = SPM.model_copy(update={"i_max": 1.174})
    with pytest.raises(Unreachable) as told:
        operating_state(close, rpm=1000, torque=0.9966, v_max=150.0)
    said = float(str(told.value).split("needs ")[1].split(" A rms")[0])
    assert 1.174 < said == pytest.approx(1.1745, abs=6e-4)


def igbt():
    return linear_device(
        sw_curves=[line(25.0, 0.9, 0.03)],
        d_curves=[line(25.0, 1.0, 0.025)],
        k_on=20e-6,
        k_off=15e-6,
        k_rr=5e-6,
    )


BASE = OperatingPoint(v_dc=V_REF, i_rms=0.0, modulation_index=0.0, power_factor=1.0, f_sw=8000.0, t_sink=60.0)


def test_motor_point_equals_the_engine_at_the_same_electrical_point() -> None:
    # The fundamental alone: the ripple at the switching frequency is tested on its own.
    point = at_speed_and_torque(igbt(), SPM_MACHINE, 3000, 2.0, BASE, Asking(ripple=False))
    state = operating_state(SPM, 3000, 2.0, 150.0)
    direct = solve(
        igbt(),
        OperatingPoint(
            v_dc=V_REF,
            i_rms=state.i_rms,
            modulation_index=state.modulation_index(V_REF),
            power_factor=state.power_factor,
            f_sw=8000.0,
            t_sink=60.0,
            f_out=state.f_out,
            n_steps=1440,
        ),
    )
    assert point.result.p_inverter == pytest.approx(direct.p_inverter, rel=1e-9)
    assert point.result.tj_switch_peak == pytest.approx(direct.tj_switch_peak, rel=1e-9)
    assert point.stage.p_electrical == pytest.approx(state.p_shaft + state.p_copper, rel=1e-9)
    assert 0 < point.system_efficiency < 1


def test_map_marks_what_the_motor_cannot_reach() -> None:
    m = speed_torque_map(igbt(), SPM_MACHINE, np.array([1000.0, 3000.0, 40000.0]), np.array([1.0, 3.0]), BASE)
    assert m.p_inverter.shape == (2, 3)
    assert np.isnan(m.p_inverter[:, 2]).all() and m.reason[0][2] == "motor"
    assert m.p_inverter[1, 0] > m.p_inverter[0, 0]  # more torque, more loss
    assert m.tj_peak[1, 1] > 60.0


def test_double_pulse_data_replaces_the_charge_estimate() -> None:
    data = DoublePulse.model_validate(
        json.loads(
            '{"v_dc": 300, "energy_unit": "uJ", "rg_on": 2.0, "points": ['
            '{"tj": 25, "current": 10, "e_on": 200, "e_off": 100},'
            '{"tj": 25, "current": 30, "e_on": 600, "e_off": 300}]}'
        )
    )
    device = apply_double_pulse(fet(), data, "dpt.json")
    assert device.switch.e_on.source.kind.value == "measured"
    assert device.switch.e_on.curves[0].current == [0.0, 10.0, 30.0]
    r = solve(device, fet_op(v_drive=None, rg_on=None, rg_off=None))
    i_pk = math.sqrt(2) * 20.0
    assert r.switch.turn_on == pytest.approx(50_000 * 20e-6 * i_pk / math.pi, rel=0.01)
    assert not any("gate and output charge" in n for n in r.notes)


def test_recovery_energy_goes_to_the_diode_and_is_refused_for_a_mosfet() -> None:
    data = DoublePulse.model_validate(
        {"v_dc": 300, "points": [{"tj": 25, "current": 10, "e_on": 2e-4, "e_off": 1e-4, "e_rr": 5e-5}]}
    )
    assert apply_double_pulse(igbt(), data).diode.e_rr.curves[0].value == [0.0, 5e-5]
    with pytest.raises(ValueError, match="part of its measured turn-on energy"):
        apply_double_pulse(fet(), data)


def test_ripple_at_the_switching_frequency_adds_to_conduction_and_dead_time_takes_voltage() -> None:
    from dataclasses import replace

    plain = at_speed_and_torque(igbt(), SPM_MACHINE, 3000, 2.0, BASE, Asking(ripple=False))
    rippled = at_speed_and_torque(igbt(), SPM_MACHINE, 3000, 2.0, BASE)
    assert rippled.ripple_pp > 0 and rippled.capacitor_rms > 0
    assert rippled.stage.i_peak == plain.stage.i_peak  # the stage reported is the fundamental
    assert rippled.result.switch.conduction > plain.result.switch.conduction
    # A switch turns on at the bottom of the ripple and off at the top: one falls, the other rises.
    assert rippled.result.switch.turn_on < plain.result.switch.turn_on
    assert rippled.result.switch.turn_off > plain.result.switch.turn_off
    # A lower switching frequency doubles the ripple.
    slow = at_speed_and_torque(igbt(), SPM_MACHINE, 3000, 2.0, replace(BASE, f_sw=BASE.f_sw / 2))
    assert slow.ripple_pp == pytest.approx(2 * rippled.ripple_pp, rel=1e-6)
    # Dead time leaves less voltage: a point just inside the motor's reach falls outside it.
    edge = 3000.0
    while True:
        try:
            at_speed_and_torque(igbt(), SPM_MACHINE.model_copy(update={"i_max": 1e9}), edge, 0.2, BASE)
        except Exception:
            break
        edge *= 1.05
        if edge > 1e6:
            break
    with_dead = replace(BASE, t_dead=4e-6)
    reached = at_speed_and_torque(igbt(), SPM_MACHINE, 3000, 2.0, with_dead)
    assert any("of the ideal output voltage" in n for n in reached.result.notes)
    # The devices' own drop takes voltage too, with no dead time at all.
    assert any("of the ideal output voltage" in n for n in rippled.result.notes)


def _rated(v_max: float, i_nominal: float, i_pulsed: float | None = None):
    """A part as the trip check reads it: its voltage and current ratings."""
    from types import SimpleNamespace

    return SimpleNamespace(ratings=SimpleNamespace(v_max=v_max, i_nominal=i_nominal, i_pulsed=i_pulsed))


def _trip_at(v_dc: float, short: bool = False) -> OperatingPoint:
    return replace(BASE, v_dc=v_dc, trip_short=short)


def test_a_trip_at_speed_is_checked_against_the_supply_and_the_rating() -> None:
    from motionsim import guard

    motor = SPM_MACHINE
    w = lambda rpm: rpm * math.pi / 30
    volts = lambda rpm: math.sqrt(3) * motor.pole_pairs * w(rpm) * motor.flux_linkage
    part = _rated(600.0, 20.0)
    slow = guard.trip_check(motor, 100.0, _trip_at(300.0), part)
    assert slow.level is guard.Level.ok
    above_supply = next(r for r in range(100, 200000, 100) if volts(r) > 300.0)
    # Unless the user says the trip shorts the motor, the diodes charge the link: a caution at
    # the box that says so, never a pass taken on trust.
    open_trip = guard.trip_check(motor, above_supply, _trip_at(300.0), part)
    assert open_trip.level is guard.Level.caution and open_trip.field == "trip_short"
    above_rating = next(r for r in range(100, 400000, 100) if volts(r) > 600.0)
    found = guard.trip_check(motor, above_rating, _trip_at(300.0, short=True), part)
    assert found.level is guard.Level.fail and f"{volts(above_rating):.0f} V" in found.message
    from motionsim.motor import Induction

    induction = Induction(type="induction", pole_pairs=2, rs=1, rr=1, lm=0.1, lls=0.01, llr=0.01, i_magnetising=2)
    assert guard.trip_check(induction, 3000, _trip_at(300.0), part) is None


def test_a_short_swings_to_twice_its_settled_current_and_past_it_by_what_it_carried() -> None:
    """With no resistance and one inductance, a short from rest turns the current round a
    circle about -ψ/L of radius ψ/L: its peak is 2ψ/L. From a current i0 it turns about the
    same centre through i0, so its peak is ψ/L + |i0 + ψ/L|, 2ψ/L + |i0| at the worst angle."""
    from motionsim.motor.short import from_size, settled, short_peak

    lossless = SPM_MACHINE.model_copy(update={"rs": 0.0})
    w_e = 2 * math.pi * 200
    centre = lossless.flux_linkage / lossless.ld  # 12.5 A
    peak, steady = short_peak(lossless, w_e, 0.0, 0.0)
    assert peak == pytest.approx(2 * centre, rel=2e-3)
    assert steady == pytest.approx(centre, rel=1e-9)
    worst, _ = short_peak(lossless, w_e, *from_size(5.0))
    assert worst == pytest.approx(2 * centre + 5.0, rel=2e-3)
    # With resistance the current settles where the steady equations put it.
    lossy = SPM_MACHINE
    rs, ld, psi = lossy.rs, lossy.ld, lossy.flux_linkage
    slow = 2 * math.pi * 5
    den = rs**2 + slow**2 * ld * ld
    assert settled(lossy, slow) == pytest.approx(math.hypot(psi * ld * slow**2 / den, psi * slow * rs / den))
    # Saturating iron that the short's flux would drive past what it holds gives no current to trust.
    saturating = lossless.model_copy(update={"i_sat": 5.0})
    assert short_peak(saturating, w_e, 0.0, 0.0)[0] == math.inf


def test_a_trip_that_shorts_the_motor_is_held_to_the_swing_not_the_settled_current() -> None:
    """The short settles at about ψ/Ld, but swings past it as it begins: the motor's limit and
    the part's rating are held to the swing, from the current the motor carried at that speed."""
    from motionsim import guard
    from motionsim.motor.short import short_peak

    motor = SPM_MACHINE.model_copy(update={"i_max": 20.0})  # 28.3 A peak
    volts = lambda rpm: math.sqrt(3) * motor.pole_pairs * rpm * math.pi / 30 * motor.flux_linkage
    rpm = next(r for r in range(100, 200000, 100) if volts(r) > 300.0)
    w_e = rpm * math.pi / 30 * motor.pole_pairs
    swing, steady = short_peak(motor, w_e, 0.0, 0.0)
    assert swing > 1.5 * steady  # the settled current alone would understate it
    short = _trip_at(300.0, short=True)
    shorted = guard.trip_check(motor, rpm, short, _rated(600.0, 40.0), [(rpm, 0.0)])
    assert shorted.level is guard.Level.ok, shorted.message
    assert f"{rpm * 300.0 / volts(rpm):.0f} rpm" in shorted.message
    # A part rated under the swing, though above the settled current, is a caution.
    between = 0.5 * (swing + steady)
    under = guard.trip_check(motor, rpm, short, _rated(600.0, between), [(rpm, 0.0)])
    assert under.level is guard.Level.caution and "rating" in under.message
    # A pulsed rating, where the part gives one, is what a swing of a few periods is held to.
    pulsed = guard.trip_check(motor, rpm, short, _rated(600.0, between, 4 * swing), [(rpm, 0.0)])
    assert pulsed.level is guard.Level.ok
    # Carrying current as it trips, the swing grows: past the motor's limit here.
    loaded = guard.trip_check(motor, rpm, short, _rated(600.0, 400.0), [(rpm, 25.0)])
    assert loaded.level is guard.Level.caution and "motor" in loaded.message
    # Only the currents at speeds the short is entered at count.
    slow = guard.trip_check(motor, rpm, short, _rated(600.0, 400.0), [(rpm, 0.0), (rpm / 10, 25.0)])
    assert slow.level is guard.Level.ok


def test_a_trip_is_judged_with_the_magnets_cold() -> None:
    """A motor taken at a working temperature has weaker magnets; the trip is judged with them at
    the catalogue's temperature, where they drive the most voltage."""
    from motionsim import guard
    from motionsim.motor.machines import at_temperature

    hot = at_temperature(SPM_MACHINE, 120.0)
    assert hot.flux_linkage < SPM_MACHINE.flux_linkage
    volts = math.sqrt(3) * 4 * 3000 * math.pi / 30 * SPM_MACHINE.flux_linkage
    found = guard.trip_check(hot, 3000, _trip_at(100.0), _rated(600.0, 20.0))
    assert f"{volts:.0f} V" in found.message


def test_the_ripple_does_not_jump_where_the_two_axes_part_on_saturating_iron() -> None:
    """Both ripples take the inductances the point saturates them to: a motor whose axes differ
    by a part in a billion ripples as the one whose axes are alike, saturation or none."""
    from motionsim.engine.link import phase_ripple
    from motionsim.engine.modulation import Pwm

    pwm = Pwm.space_vector
    for i_sat in (None, 20.0):
        alike = Pmsm(pole_pairs=4, flux_linkage=0.02, ld=2e-4, lq=2e-4, rs=0.05, i_sat=i_sat)
        apart = alike.model_copy(update={"lq": 2e-4 * (1 + 1e-9)})
        ripples = []
        for m in (alike, apart):
            stage = m.stage(3000.0, 1.0, 48.0, pwm)
            ripples.append(float(phase_ripple(stage.roles, 48.0, 20000.0, stage.l_phase, stage.axes).max()))
        assert ripples[1] == pytest.approx(ripples[0], rel=1e-6), i_sat
