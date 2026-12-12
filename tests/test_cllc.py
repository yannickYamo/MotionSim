"""A CLLC resonant stage against its first harmonic worked out here: at resonance its series
parts cancel, so it gives the turns' ratio whatever the load, its output current is the
load's and its input current that plus the magnetising current, a quarter period behind."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import pytest

from motionsim import page
from motionsim.errors import Refusal
from motionsim.power import cllc, dcdc
from motionsim.recommend import choose_gate_drive
from motionsim.service.validate import conditions


@pytest.fixture(scope="module")
def side():
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    sic = ws.device("example-sic-1200")
    cooled = {"cooling": "heatsink", "t_ambient": 40, "rth_sink": 0.3, "rth_case_sink": 0.3}
    return dcdc.Side(sic, choose_gate_drive(sic, conditions({"v_dc": 800, "f_sw": 100e3} | cooled), 30).op, 2)


def _gain(tank: cllc.Tank, f: float, r: float) -> float:
    """The first harmonic's gain, worked out apart: the series branch, then the magnetising
    inductance across the other side's series branch and the load."""
    w = 2 * math.pi * f
    z_series = complex(0, w * tank.henry - 1 / (w * tank.farad))
    z_m = complex(0, w * tank.magnetising)
    z_back = z_series + r
    z_across = z_m * z_back / (z_m + z_back)
    return abs(z_across / (z_series + z_across) * r / z_back)


def test_at_resonance_it_gives_one_whatever_the_load_and_its_currents_are_the_load_s_and_the_magnetising() -> None:
    tank = cllc.proposed(400.0, 10e3, 100e3)
    assert tank.f_res == pytest.approx(100e3, rel=1e-12)
    w = 2 * math.pi * 100e3
    for power in (1e3, 10e3, 30e3):
        r = 8 * 400.0**2 / (math.pi**2 * power)  # the rectifier and its load: 8/π² of the output's
        p = cllc.at(tank, 100e3, 400.0, r)
        assert p.gain == pytest.approx(1.0, rel=1e-12)
        fundamental = 4 * 400.0 / math.pi
        assert p.i_out == pytest.approx(complex(fundamental / r, 0.0), abs=1e-9)
        # The magnetising inductance sees the whole input fundamental, a quarter period behind.
        assert p.i_in == pytest.approx(complex(fundamental / r, -fundamental / (w * tank.magnetising)), rel=1e-12)
        assert p.lagging  # so the driving bridge turns on with its current flowing backwards: soft
        # The output fundamental's power is the power asked.
        assert abs(p.i_out) ** 2 * r / 2 == pytest.approx(power, rel=1e-12)


def test_off_resonance_it_finds_the_frequency_whose_gain_is_the_voltages_ratio() -> None:
    tank = cllc.proposed(400.0, 10e3, 100e3)
    for v_out, under in ((430.0, True), (390.0, False)):
        p = cllc.frequency(tank, (400.0, v_out), 10e3)
        assert (p.f < tank.f_res) is under  # under resonance it lifts, over it lowers
        assert p.gain == pytest.approx(v_out / 400.0, rel=1e-9)
        assert _gain(tank, p.f, 8 * v_out**2 / (math.pi**2 * 10e3)) == pytest.approx(v_out / 400.0, rel=1e-9)
        # The rectified output current is 2/π of the fundamental's peak: P / V_out.
        assert 2 * abs(p.i_out) / math.pi == pytest.approx(10e3 / v_out, rel=1e-9)


def test_a_gain_the_tank_cannot_give_is_refused_with_what_it_can() -> None:
    tank = cllc.proposed(400.0, 10e3, 100e3)
    # 600 V from 400 V at four times the power it is built for: the load damps the tank, and
    # no frequency it may be switched at lifts that far.
    r = 8 * 600.0**2 / (math.pi**2 * 40e3)
    assert max(_gain(tank, tank.f_res * (0.4 + 1.6 * k / 400), r) for k in range(401)) < 1.5
    with pytest.raises(Refusal, match="resonant tank makes between"):
        cllc.frequency(tank, (400.0, 600.0), 40e3)


def test_a_stage_whose_turns_match_its_voltages_switches_at_resonance_and_carries_its_closed_form_currents(
    side,
) -> None:
    for power in (5e3, -5e3):
        s = dcdc.solve(dcdc.DcDcOp("cllc", 400, 200, power, side, side, f_sw=100e3, turns=2.0))
        assert s.topology == "cllc" and s.tank is not None
        assert s.f_sw == pytest.approx(100e3, rel=1e-9)  # the turns' ratio, corrected, is a gain of one
        assert all(b.soft for b in s.bridges)
        rectifying = s.bridges[1 if power > 0 else 0]
        through = abs(power) + rectifying.stage.p_inverter + s.p_wound  # what the tank passes
        out = math.pi * through / (2 * 400)  # A peak into the rectifier, seen from side a
        magnetising = 4 * 400 / (math.pi * 2 * math.pi * 100e3 * s.tank.magnetising)
        if power > 0:
            assert s.magnetic.i_rms_b == pytest.approx(2.0 * out / math.sqrt(2), rel=1e-6)
            assert s.magnetic.i_rms == pytest.approx(math.hypot(out, magnetising) / math.sqrt(2), rel=1e-6)
        else:  # side b drives and carries the magnetising current; side a rectifies the load's alone
            assert s.magnetic.i_rms == pytest.approx(out / math.sqrt(2), rel=1e-6)
            assert s.magnetic.i_rms_b == pytest.approx(2.0 * math.hypot(out, magnetising) / math.sqrt(2), rel=1e-6)
        assert s.p_in == pytest.approx(abs(power) + s.p_switches + s.p_wound)
        ids = {w.id for w in s.wound}
        assert ids == {"transformer", "series_inductor", "series_inductor_b", "resonant_capacitor",
                       "resonant_capacitor_b"}  # fmt: skip
        # Built for the way each side carries more, so that either way every wound part passes.
        assert all(c.level.name == "ok" for w in s.wound for c in w.checks), [w.said for w in s.wound]


def test_over_resonance_the_rectifier_s_current_is_cut_and_that_is_said(side) -> None:
    s = dcdc.solve(dcdc.DcDcOp("cllc", 400, 190, 5e3, side, side, f_sw=100e3, turns=2.0, built=dcdc.Built(5.5e3)))
    assert s.f_sw > 100e3 and not s.bridges[1].soft
    assert any("cut off before it has come to nought" in n for n in s.notes)
    lifted = dcdc.solve(dcdc.DcDcOp("cllc", 400, 220, 5e3, side, side, f_sw=100e3, turns=2.0, built=dcdc.Built(5.5e3)))
    assert lifted.f_sw < 100e3 and all(b.soft for b in lifted.bridges)


def test_a_stage_whose_voltages_its_tank_cannot_bridge_is_refused(side) -> None:
    with pytest.raises(Refusal, match="resonant tank makes between"):
        dcdc.solve(dcdc.DcDcOp("cllc", 400, 400, 5e3, side, side, f_sw=100e3, turns=0.5))


def test_the_frequencies_it_moves_between_follow_its_input() -> None:
    tank = cllc.proposed(400.0, 10e3, 100e3)
    # Seen from side a the output is held at 400 V: a lower input asks more gain, so a lower frequency.
    low = cllc.frequency(tank, (380.0, 400.0), 10e3).f
    high = cllc.frequency(tank, (420.0, 400.0), 10e3).f
    assert low < 100e3 < high
