"""A dual active bridge's phase shifts against figures worked out here: with one phase shift
P = V₁·V₂'·φ(π − φ)/(2π²·f·L); a bridge that stands at nought volts for an inner angle is the
mean of two square bridges half that angle either side, so its power is the mean of their
powers; with no inner angle every modulation is the one phase shift; and each bridge turns on
soft past the shift its closed form gives."""

from __future__ import annotations

import math
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from motionsim import page
from motionsim.errors import Refusal
from motionsim.power import dcdc, shifts
from motionsim.recommend import choose_gate_drive
from motionsim.service.validate import conditions

V1, V2, F, L = 400.0, 350.0, 100e3, 20e-6
X = 2 * math.pi * F * L


def _sps(phi: float) -> float:
    """One phase shift's power, W, for a shift between −π and π."""
    return V1 * V2 * phi * (math.pi - abs(phi)) / (2 * math.pi**2 * F * L)


def _integrated(outer: float, a: float, b: float, n: int = 100000) -> tuple[float, float]:
    """The power and the current's rms, integrated from the two waves over a period, apart from the code."""
    theta = 2 * np.pi * (np.arange(n) + 0.5) / n

    def wave(centre: float, inner: float) -> np.ndarray:
        def square(x: np.ndarray) -> np.ndarray:
            return np.where(np.mod(x, 2 * np.pi) < np.pi, 1.0, -1.0)

        return (square(theta - centre + inner / 2) + square(theta - centre - inner / 2)) / 2

    va, vb = V1 * wave(0.0, a), V2 * wave(outer, b)
    i = np.cumsum(va - vb) * (2 * np.pi / n) / X
    i -= i.mean()
    return float((va * i).mean()), float(np.sqrt((i**2).mean()))


@pytest.fixture(scope="module")
def side():
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    sic = ws.device("example-sic-1200")
    cooled = {"cooling": "heatsink", "t_ambient": 40, "rth_sink": 0.3, "rth_case_sink": 0.3}
    return dcdc.Side(sic, choose_gate_drive(sic, conditions({"v_dc": 800, "f_sw": 100e3} | cooled), 30).op, 2)


def test_one_phase_shift_passes_its_closed_form() -> None:
    for phi in (0.2, 0.6, 1.2, -0.5):
        assert dcdc._passed(V1, V2, phi, F, L) == pytest.approx(_sps(phi), rel=1e-12)
        assert shifts.passed((V1, V2), shifts.Shifts(phi), X) == pytest.approx(_sps(phi), rel=1e-5)


@pytest.mark.parametrize(("outer", "a", "b"), [(0.5, 0.3, 0.0), (0.6, 0.2, 0.2), (0.9, 0.3, 0.5), (0.7, 0.0, 0.4)])
def test_extended_dual_and_triple_shifts_pass_the_mean_of_four_single_shifts(outer, a, b) -> None:
    """Each three-level wave is the mean of two square ones, ±half its inner angle about its
    centre: the power is the mean of the four single shifts' (each within ±π here)."""
    closed = sum(_sps(outer + sa * a / 2 + sb * b / 2) for sa in (-1, 1) for sb in (-1, 1)) / 4
    s = shifts.Shifts(outer, a, b)
    assert shifts.passed((V1, V2), s, X) == pytest.approx(closed, rel=1e-5)
    power, rms = _integrated(outer, a, b)
    assert power == pytest.approx(closed, rel=1e-4)
    assert shifts.rms((V1, V2), s, X) == pytest.approx(rms, rel=1e-4)
    assert s.kind == ("eps" if 0.0 in (a, b) else "dps" if a == b else "tps")


def test_with_no_inner_angle_every_modulation_is_the_one_phase_shift() -> None:
    for phi in (0.3, 0.9):
        theta, single = dcdc._current(V1, V2, phi, F, L)
        assert np.allclose(shifts.current_at(theta, (V1, V2), (phi, 0.0, 0.0), X), single, atol=1e-9)
        assert shifts.Shifts(phi).kind == "sps"
        # The inner angles at nought pass what one phase shift passes, at the same outer shift.
        assert shifts.outer_for(_sps(phi), (V1, V2), (0.0, 0.0), X) == pytest.approx(phi, rel=1e-5)


def test_a_bridge_turns_on_soft_past_the_shift_its_closed_form_gives() -> None:
    """With one phase shift i(0) = −(V₁π − V₂'(π − 2φ))/(2X) and i(φ) = (V₂'π − V₁(π − 2φ))/(2X):
    side a's legs turn on soft while i(0) < 0, side b's while i(φ) > 0. With 400 V and 240 V
    side b's are soft past φ = (π/2)(1 − 240/400) = 0.628 rad."""
    v = (400.0, 240.0)
    for phi in (0.3, 0.5, 0.8, 1.1):
        on_a = -(v[0] * math.pi - v[1] * (math.pi - 2 * phi)) / (2 * X)
        on_b = (v[1] * math.pi - v[0] * (math.pi - 2 * phi)) / (2 * X)
        found = shifts.current_at(np.array([0.0, phi]), v, (phi, 0.0, 0.0), X)
        assert found == pytest.approx([on_a, on_b], rel=1e-9)
        power = v[0] * v[1] * phi * (math.pi - phi) / (math.pi * X)
        chosen = shifts.best(power, v, X, (0.0, 0.0), "sps")
        assert chosen.shifts.outer == pytest.approx(phi, rel=2e-3)
        assert chosen.soft == 2 * (on_a < 0) + 2 * (on_b > 0)
        assert chosen.soft == (4 if phi > math.pi / 2 * (1 - 240 / 400) else 2)


def test_every_modulation_at_matched_voltages_keeps_the_one_phase_shift(side) -> None:
    single = dcdc.solve(dcdc.DcDcOp("dab", 400, 400, 5e3, side, side, f_sw=100e3))
    for mode in ("eps", "dps", "tps", "best"):
        s = dcdc.solve(dcdc.DcDcOp("dab", 400, 400, 5e3, side, side, f_sw=100e3, modulation=mode))
        assert s.modulation == "sps" and s.inner == (0.0, 0.0)
        assert s.p_switches + s.p_wound == pytest.approx(single.p_switches + single.p_wound, rel=1e-12)
        assert s.shift == pytest.approx(single.shift, rel=1e-12)
        assert "no other does better" in s.taken


def test_at_a_light_load_far_from_matched_another_modulation_carries_less_and_turns_on_soft(side) -> None:
    henry = dcdc.solve_leakage(400, 400, 10e3, 100e3)
    asked = dcdc.DcDcOp("dab", 400, 240, 2e3, side, side, f_sw=100e3, turns=1.0, inductance=henry)
    single = dcdc.solve(asked)
    best = dcdc.solve(replace(asked, modulation="best"))
    assert not all(b.soft for b in single.bridges)
    assert best.modulation != "sps" and all(b.soft for b in best.bridges)
    # The higher voltage's bridge is the one that stands at nought volts the longer.
    assert best.inner[0] > best.inner[1]
    assert best.magnetic.i_rms < 0.75 * single.magnetic.i_rms
    assert best.p_switches + best.p_wound < single.p_switches + single.p_wound
    # It passes what it is asked: the outer shift read back through the closed form of the mean.
    a, b = best.inner
    x = 2 * math.pi * 100e3 * henry
    closed = (
        sum(
            400 * 240 * (p := best.shift + sa * a / 2 + sb * b / 2) * (math.pi - abs(p)) / (math.pi * x)
            for sa in (-1, 1)
            for sb in (-1, 1)
        )
        / 4
    )
    assert closed == pytest.approx(best.p_in - best.bridges[0].stage.p_inverter, rel=1e-3)


def test_what_cannot_be_run_is_refused(side) -> None:
    with pytest.raises(Refusal, match="modulation is one of"):
        dcdc.solve(dcdc.DcDcOp("dab", 400, 400, 5e3, side, side, modulation="xps"))
    henry = dcdc.solve_leakage(400, 400, 5e3, 100e3)
    with pytest.raises(Refusal, match="passes at most"):
        dcdc.solve(dcdc.DcDcOp("dab", 400, 400, 50e3, side, side, f_sw=100e3, inductance=henry, modulation="best"))
    with pytest.raises(Refusal, match="no dual phase shift passes"):
        shifts.best(10 * _sps(math.pi / 2), (V1, V2), X, (0.0, 0.0), "dps")
