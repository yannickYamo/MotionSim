"""Each motor type against what its power stage must dissipate, in closed form."""

from __future__ import annotations

import math

import numpy as np
import pytest
from conftest import V_REF, line, linear_device
from test_mosfet import R_ON, fet
from test_mosfet import op as fet_op

from motionsim.drivers import Asking, at_speed_and_torque
from motionsim.engine import OperatingPoint, Pwm, solve
from motionsim.motor import Bldc, BrushedDc, Induction, Stepper, Unreachable, load_machine

V0, R, VF0, RF = 0.9, 0.03, 1.0, 0.025
K_ON, K_OFF, K_RR = 20e-6, 15e-6, 5e-6
F_SW = 8000.0


def igbt():
    return linear_device(
        sw_curves=[line(25.0, V0, R)],
        d_curves=[line(25.0, VF0, RF)],
        k_on=K_ON,
        k_off=K_OFF,
        k_rr=K_RR,
        rth_sw=0.01,
        rth_d=0.01,
    )


BASE = OperatingPoint(v_dc=V_REF, i_rms=0.0, modulation_index=0.0, power_factor=1.0, f_sw=F_SW, t_sink=25.0)


def by_name(result):
    return {r.name: r for r in result.roles}


def test_brushed_dc_h_bridge_with_igbts() -> None:
    motor = BrushedDc(type="dc", kt=0.5, r=2.0)
    rpm, torque = 2000.0, 5.0
    current = torque / 0.5
    duty = (0.5 * 2 * math.pi * rpm / 60 + 2.0 * current) / V_REF
    point = at_speed_and_torque(igbt(), motor, rpm, torque, BASE)
    roles = by_name(point.result)

    chop = roles["leg A high side"]
    assert chop.switch.conduction == pytest.approx(duty * current * (V0 + R * current))
    assert chop.switch.turn_on == pytest.approx(F_SW * K_ON * current)
    assert chop.diode.total == 0.0
    free = roles["leg A low side"]
    assert free.diode.conduction == pytest.approx((1 - duty) * current * (VF0 + RF * current))
    assert free.diode.recovery == pytest.approx(F_SW * K_RR * current)
    assert free.switch.total == 0.0
    steer = roles["leg B low side"]
    assert steer.switch.conduction == pytest.approx(current * (V0 + R * current))
    assert steer.switch.turn_on == 0.0
    assert roles["leg B high side"].switch.total == 0.0

    assert point.result.p_inverter == pytest.approx(sum(r.switch.total + r.diode.total for r in point.result.roles))
    assert point.stage.p_electrical == pytest.approx(point.stage.p_shaft + point.stage.p_motor_loss)
    assert point.result.tj_switch_peak == max(r.hottest for r in point.result.roles)


def test_brushed_dc_h_bridge_with_mosfets_loses_two_i_squared_r() -> None:
    """Chopping plus synchronous freewheeling is one R; the steering switch is the other."""
    motor = BrushedDc(type="dc", kt=0.5, r=1.0)
    current = 3.0 / 0.5
    point = at_speed_and_torque(fet(), motor, 1500.0, 3.0, fet_op(f_sw=1e-9))
    conduction = sum(r.switch.conduction for r in point.result.roles)
    assert conduction == pytest.approx(2 * R_ON * current**2, rel=1e-6)


def test_brushless_dc_block_commutation() -> None:
    motor = Bldc(type="bldc", pole_pairs=4, kt=0.4, r=1.5)
    rpm, torque = 3000.0, 4.0
    current = torque / 0.4
    duty = (0.4 * 2 * math.pi * rpm / 60 + 1.5 * current) / V_REF
    point = at_speed_and_torque(igbt(), motor, rpm, torque, BASE)
    roles = by_name(point.result)

    high = roles["high-side position"]
    assert high.switch.conduction == pytest.approx(duty * current * (V0 + R * current) / 3)
    assert high.switch.turn_on == pytest.approx(F_SW * K_ON * current / 3)
    low = roles["low-side position"]
    assert low.switch.conduction == pytest.approx(current * (V0 + R * current) / 3)
    assert low.switch.turn_on == 0.0
    assert low.diode.conduction == pytest.approx((1 - duty) * current * (VF0 + RF * current) / 3)
    assert low.diode.recovery == pytest.approx(F_SW * K_RR * current / 3)
    assert point.result.p_inverter == pytest.approx(3 * (high.switch.total + low.switch.total + low.diode.total))
    assert point.stage.p_electrical == pytest.approx(point.stage.p_shaft + point.stage.p_motor_loss)


def test_voltage_limits_are_refused() -> None:
    with pytest.raises(Unreachable, match="more than the DC link"):
        at_speed_and_torque(igbt(), BrushedDc(type="dc", kt=0.5, r=2.0), 9000.0, 5.0, BASE)
    with pytest.raises(Unreachable, match="more than the DC link"):
        at_speed_and_torque(igbt(), Bldc(type="bldc", pole_pairs=4, kt=0.4, r=1.5), 9000.0, 4.0, BASE)


IM = Induction(type="induction", pole_pairs=2, rs=1.2, rr=0.9, lm=0.12, lls=0.006, llr=0.006, i_magnetising=3.0)


def test_induction_motor_power_balance_and_slip() -> None:
    stage = IM.stage(1400.0, 5.0, 560.0, Pwm.space_vector)
    assert stage.p_electrical == pytest.approx(stage.p_shaft + stage.p_motor_loss, rel=1e-9)
    lr = 0.126
    i_q = 5.0 / (1.5 * 2 * 0.12**2 / lr * 3.0)
    slip_hz = dict((label, value) for label, value, _ in stage.summary)["slip frequency"]
    assert slip_hz == pytest.approx(0.9 / lr * i_q / 3.0 / (2 * math.pi))
    assert stage.roles[0].count == 6


def test_induction_motor_weakens_flux_at_the_voltage_limit() -> None:
    free = IM.stage(3000.0, 2.0, 2000.0, Pwm.space_vector)
    limited = IM.stage(3000.0, 2.0, 300.0, Pwm.space_vector)
    v = {label: value for label, value, _ in limited.summary}
    assert v["field weakening"] == 1.0
    # At 95% of what the stage gives: the share a drive keeps to in field weakening.
    assert v["phase voltage"] * math.sqrt(2) == pytest.approx(0.95 * 2 / math.sqrt(3) * 150.0, rel=1e-6)
    assert limited.p_electrical == pytest.approx(limited.p_shaft + limited.p_motor_loss, rel=1e-9)
    assert limited.i_peak > free.i_peak * 0.5  # less flux, more torque current


STEP = Stepper(type="stepper", i_phase=2.0, r=1.5, l=0.003, holding_torque=0.5)


def test_stepper_is_two_h_bridges_of_sinusoidal_legs() -> None:
    rpm = 300.0
    w = 50 * 2 * math.pi * rpm / 60
    back_emf = 0.5 / (50 * 2.0) * w
    working = 0.2 / 0.5  # the share of the back-EMF in phase with the current
    resistive = 1.5 * 2.0 + back_emf * working
    v_peak = math.hypot(resistive, w * 0.003 * 2.0 + back_emf * math.sqrt(1 - working**2))
    point = at_speed_and_torque(igbt(), STEP, rpm, 0.2, BASE)
    assert point.stage.roles[0].count == 8
    same_leg = solve(
        igbt(),
        OperatingPoint(
            v_dc=V_REF,
            i_rms=2.0 / math.sqrt(2),
            modulation_index=v_peak / V_REF,
            power_factor=resistive / v_peak,
            f_sw=F_SW,
            t_sink=25.0,
            n_steps=1440,
        ),
    )
    assert point.result.p_inverter == pytest.approx(same_leg.p_inverter * 8 / 6, rel=1e-9)
    assert point.stage.p_electrical == pytest.approx(
        2 * (v_peak / math.sqrt(2)) * (2.0 / math.sqrt(2)) * resistive / v_peak
    )


def test_stepper_limits() -> None:
    with pytest.raises(Unreachable, match="holding torque"):
        STEP.stage(100.0, 0.6, V_REF, Pwm.sine)
    with pytest.raises(Unreachable, match="the current, and the torque, fall"):
        STEP.stage(60000.0, 0.1, 24.0, Pwm.sine)
    held = at_speed_and_torque(igbt(), STEP, 0.0, 0.4, BASE)
    assert np.isfinite(held.result.tj_switch_peak)


def test_motor_file_selects_the_type(tmp_path) -> None:
    path = tmp_path / "m.yaml"
    path.write_text("type: dc\nkt: 0.1\nr: 0.5\n", encoding="utf-8")
    assert isinstance(load_machine(path), BrushedDc)
    path.write_text("pole_pairs: 4\nflux_linkage: 0.1\nld: 0.008\nlq: 0.008\nrs: 1.0\n", encoding="utf-8")
    assert load_machine(path).type == "pmsm"


def test_brushed_dc_braking_returns_energy_through_the_other_leg() -> None:
    """Forward rotation, braking torque: the current reverses, so it runs from leg B to
    leg A. Leg B's low side carries it in reverse; leg A chops and its high-side diode
    returns the energy."""
    motor = BrushedDc(type="dc", kt=0.5, r=2.0)
    rpm, torque = 2000.0, -5.0
    current = 5.0 / 0.5
    back_emf = 0.5 * 2 * math.pi * rpm / 60
    duty = (back_emf - 2.0 * current) / V_REF
    point = at_speed_and_torque(igbt(), motor, rpm, torque, BASE)
    roles = by_name(point.result)

    assert roles["leg B low side"].diode.conduction == pytest.approx(current * (VF0 + RF * current))
    assert roles["leg B low side"].diode.recovery == 0.0
    back = roles["leg A high side"]
    assert back.diode.conduction == pytest.approx(duty * current * (VF0 + RF * current))
    assert back.diode.recovery == pytest.approx(F_SW * K_RR * current)
    chop = roles["leg A low side"]
    assert chop.switch.conduction == pytest.approx((1 - duty) * current * (V0 + R * current))
    assert chop.switch.turn_on == pytest.approx(F_SW * K_ON * current)
    assert roles["leg B high side"].switch.total + roles["leg B high side"].diode.total == 0.0

    stage = point.stage
    assert stage.p_shaft < 0 and stage.p_electrical < 0
    assert stage.p_electrical == pytest.approx(stage.p_shaft + stage.p_motor_loss)
    assert any("returns energy" in n for n in point.result.notes)


def test_brushed_dc_runs_backwards_as_the_mirror_image() -> None:
    motor = BrushedDc(type="dc", kt=0.5, r=2.0)
    forward = by_name(at_speed_and_torque(igbt(), motor, 2000.0, 5.0, BASE).result)
    backward = by_name(at_speed_and_torque(igbt(), motor, -2000.0, -5.0, BASE).result)
    for side in ("high side", "low side"):
        assert backward[f"leg B {side}"].switch == forward[f"leg A {side}"].switch
        assert backward[f"leg A {side}"].diode == forward[f"leg B {side}"].diode


def test_brushed_dc_braking_near_standstill_takes_power_from_the_supply() -> None:
    motor = BrushedDc(type="dc", kt=0.5, r=2.0)
    point = at_speed_and_torque(igbt(), motor, 100.0, -5.0, BASE)
    assert point.stage.p_shaft < 0 < point.stage.p_electrical
    assert any("takes power from the supply" in n for n in point.result.notes)


def test_brushless_dc_braking() -> None:
    motor = Bldc(type="bldc", pole_pairs=4, kt=0.4, r=1.5)
    rpm, torque = 3000.0, -4.0
    current = 4.0 / 0.4
    duty = (0.4 * 2 * math.pi * rpm / 60 - 1.5 * current) / V_REF
    point = at_speed_and_torque(igbt(), motor, rpm, torque, BASE)
    roles = by_name(point.result)
    high, low = roles["high-side position"], roles["low-side position"]
    assert high.switch.total == 0.0
    assert high.diode.conduction == pytest.approx(duty * current * (VF0 + RF * current) / 3)
    assert high.diode.recovery == pytest.approx(F_SW * K_RR * current / 3)
    assert low.switch.conduction == pytest.approx((1 - duty) * current * (V0 + R * current) / 3)
    assert low.switch.turn_on == pytest.approx(F_SW * K_ON * current / 3)
    assert low.diode.conduction == pytest.approx(current * (VF0 + RF * current) / 3)
    assert low.diode.recovery == 0.0
    stage = point.stage
    assert stage.p_electrical < 0
    assert stage.p_electrical == pytest.approx(stage.p_shaft + stage.p_motor_loss)


def test_each_motor_type_has_its_usual_modulation() -> None:
    from motionsim.engine.modulation import Pwm
    from motionsim.motor import Induction, Pmsm, Stepper

    pmsm = Pmsm(pole_pairs=4, flux_linkage=0.1, l=0.008, rs=1.0)
    assert pmsm.default_pwm is Pwm.space_vector and pmsm.scheme(Pwm.space_vector) == "space-vector PWM"
    induction = Induction(
        type="induction", pole_pairs=2, rs=4, rr=3.5, lm=0.32, lls=0.015, llr=0.015, i_magnetising=2.4
    )
    assert induction.default_pwm is Pwm.space_vector
    assert "trapezoidal" in Bldc(type="bldc", pole_pairs=4, kt=0.4, r=1.5).scheme(Pwm.sine)
    assert "H-bridge" in BrushedDc(type="dc", kt=0.5, r=2.0).scheme(Pwm.sine)
    stepper = Stepper(type="stepper", i_phase=2, r=1, l=0.002, holding_torque=1)
    assert "microstepping" in stepper.scheme(Pwm.sine)


def test_bipolar_h_bridge_switches_all_four_positions() -> None:
    """Diagonal pair on for (1 + v/Vdc)/2 of each period, the other pair's diodes for the rest."""
    motor = BrushedDc(type="dc", kt=0.5, r=2.0, drive="bipolar")
    rpm, torque = 2000.0, 5.0
    current = torque / 0.5
    voltage = 0.5 * 2 * math.pi * rpm / 60 + 2.0 * current
    share = (1 + voltage / V_REF) / 2
    point = at_speed_and_torque(igbt(), motor, rpm, torque, BASE)
    roles = by_name(point.result)
    for name in ("leg A high side", "leg B low side"):
        assert roles[name].switch.conduction == pytest.approx(share * current * (V0 + R * current))
        assert roles[name].switch.turn_on == pytest.approx(F_SW * K_ON * current)
    for name in ("leg A low side", "leg B high side"):
        assert roles[name].diode.conduction == pytest.approx((1 - share) * current * (VF0 + RF * current))
        assert roles[name].diode.recovery == pytest.approx(F_SW * K_RR * current)
    unipolar = at_speed_and_torque(igbt(), BrushedDc(type="dc", kt=0.5, r=2.0), rpm, torque, BASE)

    def switching(result) -> float:
        return sum(x.switch.turn_on + x.switch.turn_off + x.diode.recovery for x in result.roles)

    assert switching(point.result) == pytest.approx(2 * switching(unipolar.result))
    assert point.stage.p_electrical == pytest.approx(point.stage.p_shaft + point.stage.p_motor_loss)


def test_modulation_recommendation_names_the_saving() -> None:
    from motionsim.recommend import modulation

    r = modulation({"space-vector": 30.0, "sine": 30.0, "discontinuous": 24.0}, "space-vector")
    assert r.value["saving"] == pytest.approx(6.0)
    assert any("20%" in text for text in r.lines) and any("noise" in text for text in r.lines)
    assert modulation({"space-vector": 30.0, "sine": 29.8}, "space-vector").value["saving"] == 0.0
    assert modulation({}, "sine").value == {}


@pytest.mark.parametrize(
    "values",
    [
        dict(pole_pairs="abc", kv=100),
        dict(pole_pairs=None, kv=100),
        dict(pole_pairs=7, kv=0),
        dict(pole_pairs=7, kv="fast"),
        dict(pole_pairs=0, ke=10),
    ],
)
def test_bad_catalogue_values_are_refused_cleanly(values) -> None:
    from pydantic import ValidationError

    from motionsim.motor import Pmsm

    with pytest.raises(ValidationError):
        Pmsm(l=0.0001, rs=0.05, **values)


def test_stepper_power_balance_in_every_quadrant() -> None:
    """Electrical power is winding loss plus shaft power, whichever way it turns."""
    from motionsim.engine.modulation import Pwm
    from motionsim.motor import Stepper

    motor = Stepper(type="stepper", i_phase=2.8, r=0.9, l=0.0025, holding_torque=1.2)
    for rpm, torque in ((300, 0.8), (-300, -0.8), (300, -0.8), (-300, 0.8), (300, 0.0), (0, 0.8)):
        stage = motor.stage(rpm, torque, 48.0, Pwm.sine)
        shaft = torque * 2 * math.pi * rpm / 60
        assert stage.p_shaft == pytest.approx(shaft)
        assert stage.p_electrical == pytest.approx(0.9 * 2.8**2 + shaft, rel=1e-6)
    with pytest.raises(Unreachable, match="holding torque"):
        motor.stage(300, -5.0, 48.0, Pwm.sine)


def test_running_backwards_is_not_standing_still() -> None:
    """The output period follows the size of the speed, not its sign."""
    from motionsim.engine.modulation import Pwm
    from motionsim.motor import Induction, Pmsm

    pmsm = Pmsm(pole_pairs=4, flux_linkage=0.1, l=0.008, rs=1.0)
    assert pmsm.stage(-2000, -2.0, V_REF, Pwm.sine).period == pytest.approx(
        pmsm.stage(2000, 2.0, V_REF, Pwm.sine).period
    )
    induction = Induction(
        type="induction", pole_pairs=2, rs=4, rr=3.5, lm=0.32, lls=0.015, llr=0.015, i_magnetising=2.4
    )
    assert induction.stage(-1400, -6.0, 540, Pwm.sine).period == pytest.approx(
        induction.stage(1400, 6.0, 540, Pwm.sine).period
    )


def test_an_idle_induction_motor_with_no_stator_resistance_stays_finite() -> None:
    from motionsim.motor import Induction

    motor = Induction(type="induction", pole_pairs=2, rs=0, rr=3.5, lm=0.32, lls=0.015, llr=0.015, i_magnetising=2.4)
    point = at_speed_and_torque(igbt(), motor, 0.0, 0.0, BASE)
    assert math.isfinite(point.result.p_inverter) and math.isfinite(point.stage.p_electrical)


def test_reluctance_motor_uses_least_current_then_trades_it_for_voltage() -> None:
    """T = 1.5 p (Ld - Lq) id iq. Least current has id = iq; short of voltage, id falls."""
    from motionsim.engine.modulation import Pwm
    from motionsim.motor import SynRm

    motor = SynRm(type="synrm", pole_pairs=2, ld=0.22, lq=0.045, rs=2.2)
    torque = 5.0
    i_axis = math.sqrt(torque / (1.5 * 2 * (0.22 - 0.045)))
    easy = motor.stage(1500, torque, 540, Pwm.space_vector)
    assert easy.i_peak == pytest.approx(math.sqrt(2) * i_axis, rel=1e-4)
    weak = motor.stage(3000, 3.0, 540, Pwm.space_vector)
    assert dict((a, b) for a, b, _ in weak.summary)["field weakening"] == 1.0
    assert weak.i_peak > math.sqrt(2) * math.sqrt(3.0 / (1.5 * 2 * (0.22 - 0.045)))
    for stage in (
        easy,
        weak,
        motor.stage(1500, -torque, 540, Pwm.space_vector),
        motor.stage(0, torque, 540, Pwm.space_vector),
    ):
        assert stage.p_electrical == pytest.approx(stage.p_shaft + stage.p_motor_loss, abs=1e-6)
    with pytest.raises(Unreachable, match="any current angle"):
        motor.stage(9000, 5.0, 540, Pwm.space_vector)
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="easy-axis inductance has to be larger"):
        SynRm(type="synrm", pole_pairs=2, ld=0.04, lq=0.2, rs=1)


def test_series_wound_dc_torque_goes_with_current_squared() -> None:
    from motionsim.engine.modulation import Pwm
    from motionsim.motor import SeriesDc

    motor = SeriesDc(type="dc_series", k=0.004, r=0.25)
    one = motor.stage(3000, 1.0, 24.0, Pwm.sine)
    four = motor.stage(1000, 4.0, 24.0, Pwm.sine)
    assert four.i_peak == pytest.approx(2 * one.i_peak, rel=1e-4)
    current = math.sqrt(1.0 / 0.004)
    volts = 0.004 * current * 2 * math.pi * 3000 / 60 + 0.25 * current
    assert one.p_electrical == pytest.approx(volts * current)
    assert one.p_electrical == pytest.approx(one.p_shaft + one.p_motor_loss)
    with pytest.raises(Unreachable, match="cannot brake"):
        motor.stage(3000, -1.0, 24.0, Pwm.sine)


def test_inset_magnets_allow_a_little_saliency_and_surface_magnets_none() -> None:
    from pydantic import ValidationError

    from motionsim.motor import Pmsm

    assert Pmsm(pole_pairs=4, flux_linkage=0.1, ld=0.008, lq=0.009, rs=1, magnets="inset").lq > 0.008
    with pytest.raises(ValidationError, match="inset or interior"):
        Pmsm(pole_pairs=4, flux_linkage=0.1, ld=0.008, lq=0.009, rs=1, magnets="surface")


def test_an_induction_motor_respects_its_current_limit() -> None:
    values = {
        "type": "induction",
        "pole_pairs": 2,
        "rs": 1.2,
        "rr": 1.0,
        "lm": 0.14,
        "lls": 0.006,
        "llr": 0.006,
        "i_magnetising": 3.0,
    }
    free = load_machine_from(values).stage(1400, 6.0, 540.0, Pwm.space_vector)
    asked = free.i_peak / math.sqrt(2)
    with pytest.raises(Unreachable, match="above the"):
        load_machine_from({**values, "i_max": 0.8 * asked}).stage(1400, 6.0, 540.0, Pwm.space_vector)
    load_machine_from({**values, "i_max": 1.2 * asked}).stage(1400, 6.0, 540.0, Pwm.space_vector)


def load_machine_from(values: dict):
    from pydantic import TypeAdapter

    from motionsim.motor.machines import Induction

    return TypeAdapter(Induction).validate_python(values)


def test_a_hot_motor_needs_more_current_and_loses_more_in_its_windings() -> None:
    from motionsim.motor import Pmsm
    from motionsim.motor.machines import COPPER, MAGNET, at_temperature

    cold = Pmsm(type="pmsm", pole_pairs=4, kv=40, l=0.002, rs=0.2)
    hot = at_temperature(cold, 100.0)
    assert hot.rs == pytest.approx(cold.rs * (1 + COPPER * 75))
    assert hot.flux_linkage == pytest.approx(cold.flux_linkage * (1 + MAGNET * 75))
    a = cold.stage(1000, 2.0, 300.0, Pwm.space_vector)
    b = hot.stage(1000, 2.0, 300.0, Pwm.space_vector)
    assert b.i_peak == pytest.approx(a.i_peak / (1 + MAGNET * 75), rel=1e-6)  # less flux, more current
    assert b.p_motor_loss == pytest.approx(a.p_motor_loss * (1 + COPPER * 75) / (1 + MAGNET * 75) ** 2, rel=1e-6)
    assert "motor taken at 100 °C" in hot.temperature_note
    # An induction motor has no magnets to weaken.
    from motionsim.motor.machines import Induction

    plain = Induction(type="induction", pole_pairs=2, rs=1.0, rr=1.0, lm=0.1, lls=0.01, llr=0.01, i_magnetising=2.0)
    assert "magnet" not in at_temperature(plain, 100.0).temperature_note


def test_iron_loss_is_supplied_through_the_windings_and_grows_with_speed() -> None:
    from motionsim.drivers import at_speed_and_torque
    from motionsim.motor import Pmsm

    plain = Pmsm(type="pmsm", pole_pairs=4, kv=40, l=0.002, rs=0.2)
    lossy = plain.model_copy(update={"p_iron": 30.0, "n_iron": 3000.0})
    assert lossy.iron_loss(3000) == pytest.approx(30.0) and lossy.iron_loss(1500) == pytest.approx(
        30.0 * (0.25 + 0.125)
    )
    a = at_speed_and_torque(igbt(), plain, 3000, 2.0, BASE)
    b = at_speed_and_torque(igbt(), lossy, 3000, 2.0, BASE)
    assert b.stage.p_shaft == pytest.approx(a.stage.p_shaft)  # the shaft gives the same
    # The iron loss itself, and a little more copper loss for the current that supplies it.
    assert 30.0 < b.stage.p_motor_loss - a.stage.p_motor_loss < 40.0
    assert b.stage.i_peak > a.stage.i_peak and b.system_efficiency < a.system_efficiency
    assert any("iron loss" in n for n in b.result.notes)


def test_saturation_takes_torque_from_a_reluctance_motor_and_inductance_from_a_magnet_one() -> None:
    from motionsim.motor import Pmsm
    from motionsim.motor.machines import SynRm

    hard = SynRm(type="synrm", pole_pairs=2, ld=0.22, lq=0.045, rs=2.2)
    soft = hard.model_copy(update={"i_sat": 4.0})
    a = hard.stage(1000, 4.0, 540.0, Pwm.space_vector)
    b = soft.stage(1000, 4.0, 540.0, Pwm.space_vector)
    assert b.i_peak > 1.05 * a.i_peak  # the same torque takes more current once the steel saturates
    assert any("saturating about 4 A" in n for n in b.notes)
    # Far below saturation nothing changes.
    assert hard.model_copy(update={"i_sat": 1e6}).stage(1000, 4.0, 540.0, Pwm.space_vector).i_peak == pytest.approx(
        a.i_peak, rel=1e-6
    )
    magnet = Pmsm(type="pmsm", magnets="interior", pole_pairs=4, kv=40, ld=0.002, lq=0.004, rs=0.2)
    assert (
        magnet.model_copy(update={"i_sat": 5.0}).stage(1000, 6.0, 300.0, Pwm.space_vector).i_peak
        > magnet.stage(1000, 6.0, 300.0, Pwm.space_vector).i_peak
    )


def test_a_buried_magnet_motor_reaches_further_into_field_weakening_than_full_opposition() -> None:
    """Past the speed where opposing the magnet fully is not enough, a motor with reluctance
    torque still has a region of its own: more negative id, less voltage for the same torque."""
    from motionsim.motor import pmsm

    motor = pmsm.Motor(pole_pairs=4, flux_linkage=0.05, ld=0.001, lq=0.004, rs=0.02)
    v_max, torque = 100.0, 4.0
    w_at = lambda rpm: 4 * 2 * math.pi * rpm / 60
    # The voltage at full opposition of the magnet, and whether a point beyond it is found.
    reached = None
    for rpm in range(2000, 40000, 500):
        i_q = pmsm._iq_for(motor, torque, -0.999 * motor.flux_linkage / motor.ld)
        at_floor = math.hypot(*pmsm._voltages(motor, w_at(rpm), -0.999 * motor.flux_linkage / motor.ld, i_q))
        if at_floor > v_max:
            try:
                reached = pmsm.operating_state(motor, rpm, torque, v_max)
            except Exception:
                reached = None
            break
    assert reached is not None and reached.i_d < -motor.flux_linkage / motor.ld
    assert reached.v_peak <= v_max * 1.0001


def test_a_held_d_axis_current_keeps_the_torque_and_is_refused_where_the_voltage_runs_out() -> None:
    from motionsim.motor import pmsm

    motor = pmsm.Motor(pole_pairs=4, flux_linkage=0.05, ld=1e-3, lq=1e-3, rs=0.1)
    rpm, torque = 1500.0, 3.0
    free = pmsm.operating_state(motor, rpm, torque, 200.0)
    assert free.i_d == 0.0  # magnets on the rotor face: least current has none
    held = pmsm.operating_state(motor, rpm, torque, 200.0, i_d=-10.0)
    # The torque of a non-salient motor is the q-axis current's alone, so that does not move.
    assert held.i_d == -10.0 and held.i_q == pytest.approx(free.i_q)
    assert held.p_shaft == pytest.approx(free.p_shaft)
    assert held.p_copper == pytest.approx(1.5 * 0.1 * (10.0**2 + free.i_q**2))
    # Less flux, so less voltage: the back-EMF term falls by w * Ld * 10 A.
    w = 4 * 2 * math.pi * rpm / 60
    assert free.v_q - held.v_q == pytest.approx(w * 1e-3 * 10.0)
    with pytest.raises(Unreachable, match="held at"):
        pmsm.operating_state(motor, rpm, torque, 0.8 * free.v_peak, i_d=0.0)
    with pytest.raises(Unreachable, match="oppose the magnet"):
        pmsm.operating_state(motor, rpm, torque, 200.0, i_d=-60.0)  # past -psi / Ld = -50 A


def test_the_d_axis_current_that_loses_least_is_found_and_said_only_where_it_saves() -> None:
    from motionsim import recommend

    # Copper rises with the square of the current and iron falls as the field is weakened:
    # 2 x^2 + 50 (1 + x / 20)^2 + 100, whose slope 4 x + 5 (1 + x / 20) is zero at x = -5 / 4.25.
    loss = lambda x: 2.0 * x**2 + 50.0 * (1 + x / 20.0) ** 2 + 100.0
    best = -5.0 / 4.25
    found = recommend.d_axis_current(loss, 0.0, -20.0)
    assert found.value["i_d"] == pytest.approx(best, abs=1e-3)
    assert found.value["saving"] == pytest.approx(loss(0.0) - loss(best), rel=1e-4)
    assert any("W less" in line for line in found.lines)
    # Nothing to gain: copper alone, least at least current.
    flat = recommend.d_axis_current(lambda x: 100.0 + 2.0 * x**2, 0.0, -20.0)
    assert flat.value == {"saving": 0.0, "i_d": 0.0} and "keep the least current" in flat.lines[-1]
    # Where the motor cannot run with the field weakened, those values are not chosen.
    walled = recommend.d_axis_current(lambda x: loss(x) if x > -0.5 else None, 0.0, -20.0)
    assert walled.value["i_d"] == pytest.approx(-0.5, abs=0.02)  # against the wall, short of -5 / 4.25
    # Found against the end of the search, it is said to be where the search stopped.
    falling = recommend.d_axis_current(loss, 0.0, -0.8)
    assert falling.value["stopped"] == 1.0 and "as far as was tried" in falling.lines[1]
    assert found.value["stopped"] == 0.0 and "as far as was tried" not in found.lines[1]


def test_the_d_axis_advice_appears_for_a_motor_with_iron_loss_and_not_without() -> None:
    from motionsim import recommend
    from motionsim.motor.machines import Pmsm

    device = igbt()
    op = OperatingPoint(v_dc=V_REF, i_rms=0.0, modulation_index=0.0, power_factor=1.0, f_sw=8000.0, t_sink=60.0)
    figures = dict(type="pmsm", pole_pairs=4, flux_linkage=0.2, ld=5e-3, lq=5e-3, rs=0.3)
    plain = Pmsm(**figures)
    assert recommend.least_loss_d_axis(device, plain, 1500.0, 3.0, op) is None

    def together(motor: Pmsm, i_d: float) -> float:
        held = motor.model_copy(update={"i_d_held": i_d})
        least = motor.flux_share(motor.state(1500.0, 3.0, op.v_dc, op.pwm))
        share = held.flux_share(held.state(1500.0, 3.0, op.v_dc, op.pwm)) / least
        weighed = held.model_copy(update={"p_iron": motor.p_iron * share**2})
        point = at_speed_and_torque(device, weighed, 1500.0, 3.0, op, Asking(spread=False))
        return point.stage.p_motor_loss + point.result.p_inverter

    # A little iron loss: the least is inside the range tried, and a little either side loses more.
    mild = Pmsm(**figures, p_iron=40.0, n_iron=1500.0)
    found = recommend.least_loss_d_axis(device, mild, 1500.0, 3.0, op)
    assert found is not None and found.value["i_d"] < 0 and found.value["stopped"] == 0.0
    at = found.value["i_d"]
    assert together(mild, at) < together(mild, at - 0.3) and together(mild, at) < together(mild, at + 0.3)
    assert together(mild, 0.0) - together(mild, at) == pytest.approx(found.value["saving"], rel=1e-3)
    # At least current the loss it starts from is the one the results show, to the watt.
    shown = at_speed_and_torque(device, mild, 1500.0, 3.0, op, Asking(spread=False))
    assert together(mild, 0.0) == pytest.approx(shown.stage.p_motor_loss + shown.result.p_inverter, rel=1e-6)
    assert f"{shown.stage.p_motor_loss + shown.result.p_inverter:.3g}"[:3] in found.lines[0]
    # What it saves cannot be more than the iron loss the weaker field takes away: the flux
    # falls from that of magnet and q-axis current together to the same with the magnet opposed.
    state = mild.model_copy(update={"i_d_held": at}).state(1500.0, 3.0, op.v_dc, op.pwm)
    before, after = math.hypot(0.2, 5e-3 * state.i_q), math.hypot(0.2 + 5e-3 * at, 5e-3 * state.i_q)
    assert 0 < found.value["saving"] < 40.0 * (1 - (after / before) ** 2)
    # A motor whose iron saturates is weighed with the inductances its point was solved with.
    soft = Pmsm(**figures, i_sat=5.0)
    point = soft.state(1500.0, 3.0, op.v_dc, op.pwm)
    ld = lq = 5e-3 / math.sqrt(1 + (point.i_d**2 + point.i_q**2) / 5.0**2)
    assert lq < 0.9 * 5e-3  # the q-axis is well into saturation at this torque
    assert soft.flux_share(point) == pytest.approx(math.hypot(0.2 + ld * point.i_d, lq * point.i_q) / 0.2, rel=1e-6)
    # A great deal of it: the loss is still falling where the search ends, at half as much
    # current again as the torque needs, and the advice says that is where it stopped.
    lossy = Pmsm(**figures, p_iron=150.0, n_iron=1500.0)
    far = recommend.least_loss_d_axis(device, lossy, 1500.0, 3.0, op)
    i_q = lossy.state(1500.0, 3.0, op.v_dc, op.pwm).i_q
    assert far.value["stopped"] == 1.0
    assert math.hypot(far.value["i_d"], i_q) == pytest.approx(1.5 * i_q, rel=0.01)
    # With the motor's own limit given, the search stays inside it: the current held there,
    # with what the iron loss adds to the torque, is one the motor is allowed.
    limited = recommend.least_loss_d_axis(device, lossy.model_copy(update={"i_max": 3.0}), 1500.0, 3.0, op)
    assert limited is not None and limited.value["i_d"] < 0
    assert math.hypot(limited.value["i_d"], i_q) <= 3.0 * math.sqrt(2)
    # In field weakening the voltage decides the d-axis current, and nothing is advised.
    fast = lossy.state(6000.0, 1.0, op.v_dc, op.pwm)
    assert fast.field_weakening and recommend.least_loss_d_axis(device, lossy, 6000.0, 1.0, op) is None
    # At standstill, and for a motor with no d-axis to choose, nothing is said.
    assert recommend.least_loss_d_axis(device, lossy, 0.0, 3.0, op) is None
