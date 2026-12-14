"""The conduction loss averaged over a triangular ripple, against a fine numerical average of
current times drop along the same triangle, for a knee with a resistance."""

from __future__ import annotations

import numpy as np
import pytest

from motionsim.engine.losses import conducted
from motionsim.engine.modulation import Role


def drop(current: np.ndarray) -> np.ndarray:
    return 1.0 + 0.05 * current  # a 1 V knee and 50 mΩ


def role(bottom: float, top: float, middle: bool = False) -> Role:
    """A position whose current runs straight from bottom to top each switching period; with
    `middle`, the role carries the triangle's middle as well as its root mean square and top."""
    mid = (bottom + top) / 2
    one = np.ones(1)
    return Role(
        name="switch", count=1, current=one * np.sqrt(mid**2 + (top - mid) ** 2 / 3), d_switch=one, d_reverse=0 * one,
        switch_events=one, reverse_events=one, current_on=one * max(bottom, 0.0), current_off=one * top,
        current_mid=one * mid if middle else None,
    )  # fmt: skip


def fine(bottom: float, top: float) -> float:
    """W, the mean of |i|·drop(|i|) at 10 000 points along the triangle."""
    current = np.abs(np.linspace(bottom, top, 10_000))
    lost = current * drop(current)
    return float((lost[:-1] + lost[1:]).sum() / 2 / 9_999)  # the trapezoid rule, written out


@pytest.mark.parametrize(("bottom", "top"), [(6.0, 10.0), (1.0, 10.0), (0.0, 10.0), (9.9, 10.0)])
def test_a_ripple_that_stays_one_way_is_averaged_as_the_fine_sum_averages_it(bottom, top) -> None:
    assert conducted(drop, role(bottom, top))[0] == pytest.approx(fine(bottom, top), rel=1e-7)


@pytest.mark.parametrize(("bottom", "top"), [(-2.0, 10.0), (-4.0, 10.0), (-0.1, 10.0), (-5.0, 10.0)])
def test_a_ripple_that_turns_round_is_averaged_as_two_pieces_each_from_nought(bottom, top) -> None:
    assert conducted(drop, role(bottom, top))[0] == pytest.approx(fine(bottom, top), rel=1e-6)


@pytest.mark.parametrize("bottom", [-5.1, -6.0, -8.0, -9.9, -2.0, 6.0])
def test_a_role_that_carries_its_middle_is_averaged_along_its_own_triangle(bottom) -> None:
    assert conducted(drop, role(bottom, 10.0, middle=True))[0] == pytest.approx(fine(bottom, 10.0), rel=1e-6)


def test_without_its_middle_a_deep_ripple_is_taken_for_the_shallower_triangle_of_the_same_rms_and_top() -> None:
    # -8 A to 10 A and -2 A to 10 A have one top and one root mean square: the second is what is taken.
    assert conducted(drop, role(-8.0, 10.0))[0] == pytest.approx(fine(-2.0, 10.0), rel=1e-6)
    assert conducted(drop, role(-8.0, 10.0, middle=True))[0] == pytest.approx(5.9556, rel=1e-4)


def test_a_motor_stage_with_ripple_over_six_times_its_mean_loses_what_the_fine_average_says() -> None:
    from types import SimpleNamespace

    from motionsim.drivers import _with_ripple
    from motionsim.engine.modulation import Pwm
    from motionsim.motor.machines import Pmsm

    motor = Pmsm(pole_pairs=4, flux_linkage=0.02, ld=2e-5, lq=2e-5, rs=0.05)
    smooth = motor.stage(3000.0, 1.0, 48.0, Pwm.space_vector)
    rippled, largest = _with_ripple(smooth, SimpleNamespace(v_dc=48.0, f_sw=20000.0))
    assert largest is not None
    deep = 0
    for before, after in zip(smooth.roles, rippled.roles, strict=True):
        lost = conducted(drop, after)
        swing = 2 * (after.current_off - before.current)
        for k in np.flatnonzero(before.current > 0):
            mean = float(before.current[k])
            deep += swing[k] > 6 * mean
            assert lost[k] == pytest.approx(fine(mean - swing[k] / 2, mean + swing[k] / 2), rel=1e-6)
    assert deep > 10


def test_a_period_that_turns_round_beside_one_that_does_not_leaves_the_other_as_it_was() -> None:
    def both(bottoms: list[float]) -> Role:
        each = [role(b, 10.0) for b in bottoms]
        return Role(
            name="switch", count=1, current=np.concatenate([r.current for r in each]), d_switch=np.ones(len(each)),
            d_reverse=np.zeros(len(each)), switch_events=np.ones(len(each)), reverse_events=np.ones(len(each)),
            current_on=np.array(bottoms), current_off=np.full(len(each), 10.0),
        )  # fmt: skip

    mixed = conducted(drop, both([6.0, -2.0]))
    assert mixed[0] == conducted(drop, both([6.0]))[0]
    assert mixed[1] == pytest.approx(fine(-2.0, 10.0), rel=1e-6)


def test_no_ripple_is_the_current_times_its_drop() -> None:
    steady = Role(name="switch", count=1, current=np.array([8.0]), d_switch=np.ones(1), d_reverse=np.zeros(1),
                  switch_events=np.ones(1), reverse_events=np.ones(1))  # fmt: skip
    assert conducted(drop, steady)[0] == 8.0 * (1.0 + 0.05 * 8.0)
