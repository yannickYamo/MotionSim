"""Three-level legs: each position's currents held to the closed forms of the duty integrals,
the commutation to half the bus, the neutral current to its third harmonic, the heatsink to
the balance of what both kinds of part lose, and a part to what its position stands."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import motionsim
from motionsim.engine.modulation import Pwm, phase_leg_role, waveform
from motionsim.engine.point import OperatingPoint
from motionsim.engine.position import _position_losses
from motionsim.engine.solver import solve as solve_inverter
from motionsim.errors import Refusal
from motionsim.power import ac_out
from motionsim.power import three_level as tl
from motionsim.power.passives import Built

ROOT = Path(motionsim.__file__).parent
# A 700 V bus making 400 V line to line at 6 A a leg, on a heatsink of 1 K/W in air at 25 °C.
OP = OperatingPoint(
    v_dc=700, i_rms=6, modulation_index=0.93, power_factor=0.95, f_sw=16e3, t_sink=25, pwm=Pwm.space_vector,
    v_drive=18, rg_on=10, rg_off=10, t_dead=200e-9, rth_sink=1.0,
)  # fmt: skip


def device(name: str):
    from motionsim.device.io import load_device

    return load_device(ROOT / f"{name}.yaml")


@pytest.fixture(scope="module")
def sic1200():
    return device("example_sic_1200")


@pytest.fixture(scope="module")
def sic650():
    return device("example_sic")


@pytest.fixture(scope="module")
def igbt():
    return device("example_device")


def carried(role) -> tuple[float, float, float, float]:
    """A role's forward mean and mean square, and its reverse ones, counted sample by sample."""
    i = role.current
    return (
        float((role.d_switch * i).mean()), float((role.d_switch * i**2).mean()),
        float((role.d_reverse * i).mean()), float((role.d_reverse * i**2).mean()),
    )  # fmt: skip


def test_the_outer_switch_at_unity_power_factor_carries_the_closed_form() -> None:
    # The outer switch is on for M·sin θ of each period through the half period its current
    # flows: mean = (1/2π)·∫₀^π M·sin θ·Î·sin θ dθ = M·Î/4, and mean square = M·Î²·(4/3)/2π.
    m, i_rms = 0.8, 10.0
    peak = math.sqrt(2) * i_rms
    for kind in tl.KINDS:
        outer = tl.leg_roles(kind, waveform(i_rms, m, 1.0, 4096, Pwm.sine))[0]
        mean, square, back, back_square = carried(outer)
        assert mean == pytest.approx(m * peak / 4, rel=1e-6)
        assert square == pytest.approx(2 * m * peak**2 / (3 * math.pi), rel=1e-6)
        assert back == 0.0 and back_square == 0.0
        assert tl.position_currents(kind, i_rms, m, 1.0)[tl.OUTER] == pytest.approx(
            (m * peak / 4, math.sqrt(2 * m * peak**2 / (3 * math.pi)))
        )


@pytest.mark.parametrize("kind", list(tl.KINDS))
@pytest.mark.parametrize("power_factor", [1.0, 0.8, 0.0, -0.6, -1.0])
def test_every_path_s_closed_form_is_what_the_roles_carry(kind: str, power_factor: float) -> None:
    m, i_rms = 0.9, 10.0
    closed = tl.position_currents(kind, i_rms, m, power_factor)
    for role in tl.leg_roles(kind, waveform(i_rms, m, power_factor, 8192, Pwm.sine)):
        mean, square, back, back_square = carried(role)
        if role.name == tl.CLAMP:  # a diode: all it carries is in reverse
            assert (mean, square) == (0.0, 0.0)
            assert (back, math.sqrt(back_square)) == pytest.approx(closed[tl.CLAMP], abs=1e-3)
            continue
        assert (mean, math.sqrt(square)) == pytest.approx(closed[role.name], abs=1e-3)
        assert (back, math.sqrt(back_square)) == pytest.approx(closed[f"{role.name}, reverse"], abs=1e-3)


@pytest.mark.parametrize("pwm", [Pwm.sine, Pwm.space_vector])
@pytest.mark.parametrize("power_factor", [1.0, 0.7, -0.9])
def test_the_positions_together_carry_the_phase_current_once(pwm: Pwm, power_factor: float) -> None:
    # At every instant the phase current is in one outer position or in the path to the middle,
    # so over a period their mean squares add up to the phase current's: I².
    i_rms = 7.0
    wave = waveform(i_rms, 1.05 if pwm is Pwm.space_vector else 0.95, power_factor, 4096, pwm)

    def square(role) -> float:
        _, forward, _, reverse = carried(role)
        return forward + reverse

    outer, inner = tl.leg_roles("t_type", wave)
    # Two outer positions a leg; the middle's current passes both inner switches, counted once.
    assert 2 * square(outer) + square(inner) == pytest.approx(i_rms**2, rel=1e-9)
    outer, inner, clamp = tl.leg_roles("npc", wave)
    assert 2 * square(outer) + 2 * square(clamp) == pytest.approx(i_rms**2, rel=1e-9)
    # An NPC's two inner switches are in every path: between them they carry it all.
    assert 2 * square(inner) == pytest.approx(i_rms**2, rel=1e-9)


@pytest.mark.parametrize("kind", list(tl.KINDS))
def test_a_position_commutates_only_a_current_it_carries(kind: str) -> None:
    # A switch that turns a current off was carrying it, and a reverse path that recovers was too.
    for role in tl.leg_roles(kind, waveform(7.0, 1.05, 0.6, 4096, Pwm.space_vector)):
        assert (role.d_switch[role.switch_events > 0] > 0).all()
        assert (role.d_reverse[role.reverse_events > 0] > 0).all()
        assert role.count == 6 and ((role.d_switch + role.d_reverse) <= 1 + 1e-12).all()


def test_commutating_half_the_bus_halves_the_switching_energy_of_a_part_that_follows_voltage(igbt) -> None:
    # The made-up IGBT's energies have no curve against voltage: they follow it in proportion.
    # Every edge a two-level leg makes, a three-level leg makes once, at half the voltage.
    assert not igbt.switch.e_on.v_values
    wave = waveform(8.0, 0.9, 0.8, 2048, Pwm.sine)
    two = _position_losses(igbt, phase_leg_role(wave), replace(OP, v_dc=600, rth_sink=None), 100.0, 100.0)

    def switched(loss) -> float:
        return loss[0].turn_on + loss[0].turn_off + loss[1].recovery

    half = replace(OP, v_dc=300, rth_sink=None)
    for kind in tl.KINDS:
        roles = tl.leg_roles(kind, wave)
        three = sum(switched(_position_losses(igbt, role, half, 100.0, 100.0)) for role in roles)
        assert three == pytest.approx(switched(two) / 2, rel=1e-9)
        # The same edges at the whole bus would lose all of it: the half is the voltage's doing.
        whole = sum(switched(_position_losses(igbt, role, replace(half, v_dc=600), 100.0, 100.0)) for role in roles)
        assert whole == pytest.approx(switched(two), rel=1e-9)


def test_the_stage_is_solved_at_half_the_bus_and_held_to_what_each_position_stands(igbt, sic1200, sic650) -> None:
    op = replace(OP, v_dc=500, modulation_index=0.9)
    npc = tl.solve(tl.Leg("npc", igbt), op)
    assert [(at.v_dc, at.v_top) for _, at, _ in npc.stages] == [(250.0, 250.0)]
    mixed = tl.solve(tl.Leg("t_type", sic1200, sic650), OP)
    assert [(d.part_number, at.v_dc, at.v_top) for d, at, _ in mixed.stages] == [
        (sic1200.part_number, 350.0, 700.0),
        (sic650.part_number, 350.0, 350.0),
    ]
    assert [(p.name, p.count, p.part) for p in mixed.positions] == [
        (tl.OUTER, 6, sic1200.part_number),
        (tl.INNER, 6, sic650.part_number),
    ]
    assert [p.name for p in npc.positions] == [tl.OUTER, tl.INNER, tl.CLAMP]
    assert mixed.p_conduction + mixed.p_switching == pytest.approx(mixed.p_switches, rel=1e-9)


def test_a_t_type_loses_less_in_switching_than_two_levels_on_the_1200_v_part_at_16_khz(sic1200) -> None:
    two = solve_inverter(sic1200, OP)
    switched = 6 * (two.switch.turn_on + two.switch.turn_off + two.switch.recovery + two.diode.recovery)
    three = tl.solve(tl.Leg("t_type", sic1200), OP)
    # Under half: beside the overlap, which follows the voltage, a turn-on empties the output
    # charge through the voltage, and at half the bus there is less of both.
    assert 0.2 * switched < three.p_switching < 0.5 * switched
    # The middle's current passes two switches, so it conducts with more loss, and still loses less in all.
    conducted = two.p_inverter - switched
    assert three.p_conduction > conducted
    assert three.p_switches < two.p_inverter and three.tj_peak < two.tj_switch_peak


def test_the_hard_switching_moves_from_the_outer_to_the_inner_switches_as_power_turns_round(sic1200) -> None:
    # Giving power, the current leaves while the leg is above the middle: the outer switches
    # commutate it and the inner ones only carry it. Taking power, it is the other way round.
    giving = tl.solve(tl.Leg("t_type", sic1200), replace(OP, power_factor=1.0, pwm=Pwm.sine))
    taking = tl.solve(tl.Leg("t_type", sic1200), replace(OP, power_factor=-1.0, pwm=Pwm.sine))
    assert giving.positions[1].switching == 0.0 and giving.positions[0].switching > 1.0
    assert taking.positions[0].switching == 0.0 and taking.positions[1].switching > 1.0
    # An NPC's clamp carries the middle's current out and its inner switch never the middle's back.
    npc = tl.solve(tl.Leg("npc", sic1200), replace(OP, power_factor=1.0, pwm=Pwm.sine))
    outer, inner, clamp = npc.positions
    assert inner.switching == 0.0 and clamp.conduction > 0 and inner.conduction > outer.conduction


def test_two_kinds_of_part_on_one_heatsink_heat_each_other_through_it(sic1200, sic650) -> None:
    mixed = tl.solve(tl.Leg("t_type", sic1200, sic650), OP)
    # The heatsink stands over the air by its resistance times what all twelve positions lose.
    for _, _, result in mixed.stages:
        assert result.t_sink == pytest.approx(OP.t_sink + OP.rth_sink * mixed.p_switches, abs=2 * tl.SINK_SETTLED)
    # Each part alone on that heatsink would sit cooler: the other's loss is what lifts it.
    alone = tl.solve(tl.Leg("t_type", sic1200, sic650), replace(OP, rth_sink=None))
    assert all(result.t_sink == OP.t_sink for _, _, result in alone.stages)
    assert mixed.tj_peak > alone.tj_peak + 0.9 * OP.rth_sink * mixed.p_switches > alone.tj_peak + 10
    # One part throughout is one stage on the heatsink, by the engine's own account of it.
    same = tl.solve(tl.Leg("t_type", sic1200), OP)
    assert len(same.stages) == 1
    assert same.stages[0][2].t_sink == pytest.approx(OP.t_sink + OP.rth_sink * same.p_switches, abs=0.05)


def test_a_part_rated_under_what_its_position_stands_is_refused(sic1200, sic650) -> None:
    with pytest.raises(Refusal, match="outer switch stands the whole bus, 700 V, and this part is rated 650 V"):
        tl.solve(tl.Leg("t_type", sic650), OP)
    # Inside, the same part stands half the bus, and an NPC's parts stand half throughout.
    assert tl.solve(tl.Leg("t_type", sic1200, sic650), OP).p_switches > 0
    assert tl.solve(tl.Leg("npc", sic650), OP).p_switches > 0
    with pytest.raises(Refusal, match="inner switch stands half the bus, 350 V, and this part is rated 100 V"):
        tl.solve(tl.Leg("t_type", sic1200, device("example_mosfet")), OP)
    with pytest.raises(Refusal, match="NPC leg's part stands half the bus, 700 V"):
        tl.solve(tl.Leg("npc", sic650), replace(OP, v_dc=1400))
    # A bus that reaches higher than it runs at is what the parts stand.
    with pytest.raises(Refusal, match="stands half the bus, 675 V"):
        tl.solve(tl.Leg("npc", sic650), replace(OP, v_dc_peak=1350))
    with pytest.raises(Refusal, match="one of t_type, npc"):
        tl.solve(tl.Leg("flying", sic650), OP)


def test_the_neutral_current_is_nought_with_no_voltage_and_its_third_harmonic_is_the_closed_form() -> None:
    # With no voltage asked every leg sits at the middle all the time, and three currents that
    # add up to nought put nothing into it.
    assert np.abs(tl.neutral_current(10.0, 0.0, 0.8)).max() == pytest.approx(0.0, abs=1e-12)
    # At unity power factor and a sine reference its part at three times the output frequency
    # peaks at (8·√2/5π)·M·I: 6.482 A for M = 0.9 and 10 A.
    current = tl.neutral_current(10.0, 0.9, 1.0)
    harmonics = np.abs(np.fft.rfft(current)) * 2 / current.size
    assert harmonics[3] == pytest.approx(8 * math.sqrt(2) / (5 * math.pi) * 0.9 * 10.0, rel=1e-6)
    assert harmonics[3] == pytest.approx(6.482, abs=1e-3)
    assert tl.neutral_third(10.0, 0.9, 1.0) == pytest.approx(harmonics[3], rel=1e-6)
    # It has no mean (the halves do not drift) and nothing at the output frequency or twice it.
    assert max(harmonics[0], harmonics[1], harmonics[2]) < 1e-9
    # With the current a quarter period off the voltage it is half again as large: √(9/4).
    idle = np.abs(np.fft.rfft(tl.neutral_current(10.0, 0.9, 0.0))) * 2 / current.size
    assert idle[3] == pytest.approx(1.5 * harmonics[3], rel=1e-6)
    assert tl.neutral_third(10.0, 0.9, 0.0) == pytest.approx(idle[3], rel=1e-6)


def test_the_ripple_on_each_half_of_the_bus_is_the_neutral_current_s_charge_over_four_times_the_bus() -> None:
    # A sine of A at three times f moves 2·A/(3·2π·f) of charge peak to peak, into two halves
    # of 2·C side by side: A/(12π·f·C) volts.
    theta = 2 * np.pi * (np.arange(3072) + 0.5) / 3072
    assert tl.neutral_ripple(5.0 * np.sin(3 * theta), 50.0, 100e-6) == pytest.approx(
        5.0 / (12 * math.pi * 50.0 * 100e-6), rel=1e-5
    )
    # Twice the capacitance, half the ripple; the solved stage says it, and nothing with none given.
    assert tl.neutral_ripple(5.0 * np.sin(3 * theta), 50.0, 200e-6) == pytest.approx(
        5.0 / (12 * math.pi * 50.0 * 200e-6), rel=1e-5
    )
    sic = device("example_sic_1200")
    found = tl.solve(tl.Leg("t_type", sic), replace(OP, pwm=Pwm.sine), c_bus=100e-6).neutral
    third = tl.neutral_third(OP.i_rms, OP.modulation_index, OP.power_factor)
    assert found.i_third == pytest.approx(third, rel=1e-6)
    # The third harmonic alone would leave this; the harmonics over it add a little.
    assert found.v_ripple == pytest.approx(third / (12 * math.pi * 50.0 * 100e-6), rel=0.05)
    assert tl.solve(tl.Leg("t_type", sic), OP).neutral.v_ripple is None


def test_the_output_s_filter_is_half_the_inductance_and_its_power_balances(sic1200, sic650) -> None:
    output = ac_out.Output(400.0, 50.0)
    built = Built(5000.0, 700.0, 2.0, True)
    op = replace(OP, rth_sink=1.0)
    two = ac_out.solve(ac_out.AcOutOp(sic1200, output, 4000.0, op, 0.95, 700.0, 5000.0, 16e3, built=built))
    three = tl.solve_out(
        tl.OutOp(tl.Leg("t_type", sic1200, sic650), output, 4000.0, op, 700.0, 0.95, 5000.0, 16e3, built=built)
    )
    # The same ripple from half the step: half the inductance, and the resonance kept where it was.
    assert three.filter.henry == pytest.approx(two.filter.henry / 2, rel=1e-12)
    assert three.filter.henry * three.filter.farad == pytest.approx(two.filter.henry * two.filter.farad, rel=1e-12)
    assert 350.0 / (6 * 16e3 * three.filter.henry) == pytest.approx(700.0 / (6 * 16e3 * two.filter.henry))
    assert three.wound[0].volume < two.wound[0].volume and three.p_wound < two.p_wound
    # What the legs make behind a filter that loses nothing is what the loads take.
    v_leg = three.modulation_index * 700.0 / (2 * math.sqrt(2))
    assert 3 * v_leg * three.i_rms * three.power_factor == pytest.approx(4000.0, rel=1e-9)
    assert three.p_in == pytest.approx(4000.0 + three.stage.p_switches + three.wound[0].loss, rel=1e-12)
    assert three.stage.p_switches < two.stage.p_inverter
    # A bus too low for the output is refused as two levels' is.
    with pytest.raises(Refusal, match="a bus of 500 V makes at most"):
        tl.solve_out(tl.OutOp(tl.Leg("npc", sic650), output, 4000.0, op, 500.0))
