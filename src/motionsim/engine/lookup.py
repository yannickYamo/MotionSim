"""Evaluate a family of y(current) curves at a current and junction temperature."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from motionsim.device.schema import Curve


def _eval_curve(curve: Curve, current: np.ndarray, least: float, most: float) -> np.ndarray:
    """Linear interpolation, with linear extrapolation from the end segments. `least` and `most`
    are the smallest and the largest of the currents: an end is looked at only where a current
    may lie past it (one that is not a number counts as may)."""
    x, y = curve.current, curve.value
    out = np.interp(current, x, y)
    if not least >= x[0]:
        low = current < x[0]
        if low.any():
            slope = (y[1] - y[0]) / (x[1] - x[0])
            out[low] = y[0] + slope * (current[low] - x[0])
    if not most <= x[-1]:
        high = current > x[-1]
        if high.any():
            slope = (y[-1] - y[-2]) / (x[-1] - x[-2])
            out[high] = y[-1] + slope * (current[high] - x[-1])
    return out


def evaluate(curves: list[Curve], current: np.ndarray, tj: float | np.ndarray) -> np.ndarray:
    """Value at each current for junction temperature tj: one temperature for all the
    currents, or one for each.

    Between temperatures the result is linear in tj, and it stays linear
    outside the characterised temperatures. A single curve has no temperature
    dependence.

    This is the engine's most asked question (thousands of times an answer), so it is asked in
    as few steps as give the same figures to the bit: tests/test_lookup_exact.py holds it to the
    plain form it was first written in.
    """
    current = np.asarray(current, dtype=float)
    least, most = (current.min(), current.max()) if current.size else (0.0, 0.0)
    if len(curves) == 1:
        return _eval_curve(curves[0], current, least, most)
    if len(curves) == 2:
        # Two temperatures: every current lies between the same two curves, whatever tj is.
        y_lo = _eval_curve(curves[0], current, least, most)
        y_hi = _eval_curve(curves[1], current, least, most)
        if np.ndim(tj) != 0:
            tj = np.broadcast_to(np.asarray(tj, dtype=float), current.shape)
        w = (tj - curves[0].tj) / (curves[1].tj - curves[0].tj)
        return y_lo + w * (y_hi - y_lo)
    temps = np.array([c.tj for c in curves])
    if np.ndim(tj) == 0:
        hi = int(np.clip(np.searchsorted(temps, tj), 1, len(curves) - 1))
        lo = hi - 1
        y_lo = _eval_curve(curves[lo], current, least, most)
        y_hi = _eval_curve(curves[hi], current, least, most)
        w = (tj - temps[lo]) / (temps[hi] - temps[lo])
        return y_lo + w * (y_hi - y_lo)
    tj = np.broadcast_to(np.asarray(tj, dtype=float), current.shape)
    above = np.clip(np.searchsorted(temps, tj), 1, len(curves) - 1)
    below = above - 1
    values = np.stack([_eval_curve(c, current, least, most) for c in curves])
    at = np.arange(current.size)
    y_lo, y_hi = values[below, at], values[above, at]
    w = (tj - temps[below]) / (temps[above] - temps[below])
    return y_lo + w * (y_hi - y_lo)


def current_range(curves: list[Curve]) -> tuple[float, float]:
    """Current span that every curve in the family has data for.

    A leading (0, 0) point on a curve of three or more points is an anchor at
    the origin, not a measurement, so the span starts at the point after it.
    """

    def first(c: Curve) -> float:
        anchored = len(c.current) > 2 and c.current[0] == 0 and c.value[0] == 0
        return c.current[1] if anchored else c.current[0]

    return max(first(c) for c in curves), min(c.current[-1] for c in curves)


def temperature_range(curves: list[Curve]) -> tuple[float, float]:
    return curves[0].tj, curves[-1].tj


def rows(curves: Sequence[Curve]) -> int:
    """How many points above zero current the fullest curve holds."""
    return max(sum(1 for i in c.current if i > 0) for c in curves)
