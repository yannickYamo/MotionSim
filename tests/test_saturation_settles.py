"""A saturating motor's point is found over a fixed number of passes: where the last two agree
the answer is the one those passes give, figure for figure, and where they do not it is refused."""

from __future__ import annotations

import itertools

import pytest

from motionsim.engine.notes import Code
from motionsim.motor import Motor, Unreachable, operating_state, pmsm

POINTS = [
    # ld, lq, rpm, N·m, V peak
    (0.008, 0.008, 1000.0, 4.8, 1e4),
    (0.006, 0.015, 1000.0, 4.8, 1e4),
    (0.006, 0.015, 300.0, 1.0, 200.0),
    (0.008, 0.008, 100.0, 8.0, 1e6),
]


@pytest.mark.parametrize(("ld", "lq", "rpm", "torque", "v_max"), POINTS)
def test_a_point_that_settles_is_the_twelve_passes_own_answer(ld, lq, rpm, torque, v_max) -> None:
    motor = Motor(pole_pairs=4, flux_linkage=0.1, ld=ld, lq=lq, rs=1.0, i_sat=5.0)
    now = motor
    for _ in range(12):
        s = pmsm._state(now.model_copy(update={"i_max": None}), rpm, torque, v_max, None)
        fallen = pmsm.saturated(5.0, s.i_d, s.i_q)
        now = motor.model_copy(update={"ld": ld / fallen, "lq": lq / fallen})
    assert operating_state(motor, rpm, torque, v_max) == pmsm._state(now, rpm, torque, v_max, None)


def test_a_point_whose_passes_do_not_agree_is_refused_in_plain_words(monkeypatch) -> None:
    motor = Motor(pole_pairs=4, flux_linkage=0.1, ld=0.006, lq=0.015, rs=1.0, i_sat=5.0)
    swinging = itertools.cycle([1.2, 1.5])
    monkeypatch.setattr(pmsm, "saturated", lambda *_: next(swinging))
    with pytest.raises(Unreachable, match=r"saturated point did not settle at 4\.8 N·m and 1000 rpm") as refused:
        operating_state(motor, 1000.0, 4.8, 1e4)
    assert refused.value.code is Code.reach_other
    # Within a millionth of each other the passes agree, and the point is answered.
    near = itertools.cycle([1.2, 1.2 * (1 + 5e-7)])
    monkeypatch.setattr(pmsm, "saturated", lambda *_: next(near))
    assert operating_state(motor, 1000.0, 4.8, 1e4).i_q > 0


def test_a_motor_that_does_not_saturate_is_never_asked_whether_it_settled(monkeypatch) -> None:
    motor = Motor(pole_pairs=4, flux_linkage=0.1, ld=0.006, lq=0.015, rs=1.0)
    monkeypatch.setattr(pmsm, "saturated", lambda *_: pytest.fail("no saturation to work out"))
    assert operating_state(motor, 1000.0, 4.8, 1e4) == pmsm._state(motor, 1000.0, 4.8, 1e4, None)


SLOW = [
    # pole pairs, Wb, ld, lq, Ω, i_sat, rpm, N·m, V peak: deep in field weakening, where twelve passes are too few
    (4, 0.012, 60e-6, 60e-6, 0.02, 50.904, 6531.0, 4.5135, 27.7128),
    (4, 0.05, 1.2e-3, 2.4e-3, 0.3, 21.21, 14453.0, 4.7016, 184.752),
    (5, 0.02, 100e-6, 180e-6, 0.03, 113.12, 4936.5, 0.8484, 27.7128),
]


@pytest.mark.parametrize(("pairs", "psi", "ld", "lq", "rs", "i_sat", "rpm", "torque", "v_max"), SLOW)
def test_a_point_slow_to_settle_is_found_and_its_inductances_belong_to_its_own_current(
    pairs, psi, ld, lq, rs, i_sat, rpm, torque, v_max
) -> None:
    motor = Motor(pole_pairs=pairs, flux_linkage=psi, ld=ld, lq=lq, rs=rs, i_sat=i_sat)
    now, fallen = motor, []
    for _ in range(12):
        s = pmsm._state(now, rpm, torque, v_max, None)
        fallen.append(pmsm.saturated(i_sat, s.i_d, s.i_q))
        now = motor.model_copy(update={"ld": ld / fallen[-1], "lq": lq / fallen[-1]})
    assert abs(fallen[-1] - fallen[-2]) > 1e-3 * fallen[-1]  # twelve passes leave it still moving
    s = operating_state(motor, rpm, torque, v_max)
    # The answer's own current gives the inductances it was found with: solved again with them, it is itself.
    by = pmsm.saturated(i_sat, s.i_d, s.i_q)
    again = pmsm._state(motor.model_copy(update={"ld": ld / by, "lq": lq / by}), rpm, torque, v_max, None)
    assert pmsm.saturated(i_sat, again.i_d, again.i_q) == pytest.approx(by, rel=2e-6)
    assert again.i_d == pytest.approx(s.i_d, rel=1e-4) and again.i_q == pytest.approx(s.i_q, rel=1e-4)
    w = pairs * 2 * 3.141592653589793 * rpm / 60
    assert 1.5 * pairs * (psi + (ld - lq) / by * s.i_d) * s.i_q == pytest.approx(torque, rel=1e-5)
    assert (s.v_d**2 + s.v_q**2) ** 0.5 <= v_max * (1 + 1e-6) and w > 0


def test_a_point_with_no_settled_value_is_still_refused() -> None:
    # Saturating, this motor's inductance is too small for the weakening the speed asks: every pass asks more.
    motor = Motor(pole_pairs=4, flux_linkage=0.05, ld=1.2e-3, lq=2.4e-3, rs=0.3, i_sat=21.21)
    with pytest.raises(Unreachable):
        operating_state(motor, 18456.8, 2.50985, 184.752)
