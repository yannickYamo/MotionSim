"""The engine's curve lookup, asked in fewer steps, gives the figures of its plain form to the
bit: the plain form is written out here and both are asked the same, on made-up curves at their
edges and on every made-up part's own curves."""

from __future__ import annotations

import random
import tempfile
from pathlib import Path

import numpy as np
import pytest

from motionsim.device.schema import Curve
from motionsim.engine import lookup
from motionsim.service.workspace import Workspace


def _plain_curve(curve: Curve, current: np.ndarray) -> np.ndarray:
    x = np.asarray(curve.current)
    y = np.asarray(curve.value)
    out = np.interp(current, x, y)
    low = current < x[0]
    high = current > x[-1]
    if low.any():
        slope = (y[1] - y[0]) / (x[1] - x[0])
        out[low] = y[0] + slope * (current[low] - x[0])
    if high.any():
        slope = (y[-1] - y[-2]) / (x[-1] - x[-2])
        out[high] = y[-1] + slope * (current[high] - x[-1])
    return out


def _plain(curves: list[Curve], current, tj) -> np.ndarray:
    """The lookup as first written: a step for each thing it does."""
    current = np.asarray(current, dtype=float)
    if len(curves) == 1:
        return _plain_curve(curves[0], current)
    temps = np.array([c.tj for c in curves])
    if np.ndim(tj) == 0:
        hi = int(np.clip(np.searchsorted(temps, tj), 1, len(curves) - 1))
        lo = hi - 1
        y_lo = _plain_curve(curves[lo], current)
        y_hi = _plain_curve(curves[hi], current)
        w = (tj - temps[lo]) / (temps[hi] - temps[lo])
        return y_lo + w * (y_hi - y_lo)
    tj = np.broadcast_to(np.asarray(tj, dtype=float), current.shape)
    above = np.clip(np.searchsorted(temps, tj), 1, len(curves) - 1)
    below = above - 1
    values = np.stack([_plain_curve(c, current) for c in curves])
    at = np.arange(current.size)
    y_lo, y_hi = values[below, at], values[above, at]
    w = (tj - temps[below]) / (temps[above] - temps[below])
    return y_lo + w * (y_hi - y_lo)


def _same(curves: list[Curve], current, tj) -> None:
    want, got = _plain(curves, current, tj), lookup.evaluate(curves, current, tj)
    assert np.shape(got) == np.shape(want)
    assert np.asarray(got, dtype=float).tobytes() == np.asarray(want, dtype=float).tobytes()


def _family(rnd: random.Random, rows: int) -> list[Curve]:
    points = rnd.randint(2, 8)
    x = sorted(rnd.uniform(0.0, 200.0) for _ in range(points))
    x = [a + 1e-3 * k for k, a in enumerate(x)]  # strictly increasing
    temps = sorted(rnd.uniform(-40.0, 200.0) for _ in range(rows))
    temps = [t + 1e-3 * k for k, t in enumerate(temps)]
    return [Curve(tj=t, current=x, value=[rnd.uniform(0.0, 5.0) for _ in x]) for t in temps]


@pytest.mark.parametrize("rows", [1, 2, 3, 4])
@pytest.mark.parametrize("seed", range(5))
def test_it_gives_the_plain_forms_figures_to_the_bit_inside_and_past_every_edge(rows, seed) -> None:
    rnd = random.Random(1000 * rows + seed)
    curves = _family(rnd, rows)
    first, last = curves[0].current[0], curves[0].current[-1]
    spans = {
        "inside": (first, last),
        "below": (first - 50.0, first),
        "above": (last, last + 50.0),
        "both": (first - 50.0, last + 50.0),
    }
    for low, high in spans.values():
        for size in (1, 7, 360):
            current = np.array([rnd.uniform(low, high) for _ in range(size)])
            for t in (-60.0, curves[0].tj, 25.0, 137.5, curves[-1].tj, 260.0):
                _same(curves, current, t)
                _same(curves, current, np.float64(t))
            _same(curves, current, np.array([rnd.uniform(-60.0, 260.0) for _ in range(size)]))
    # The ends themselves, an empty ask, and a current that is not a number.
    _same(curves, np.array([first, last]), 80.0)
    _same(curves, np.array([]), 80.0)
    _same(curves, np.array([]), np.array([]))
    with np.errstate(invalid="ignore"):
        _same(curves, np.array([first - 1.0, float("nan"), last + 1.0]), 80.0)
        _same(curves, np.array([first - 1.0, float("nan"), last + 1.0]), np.array([10.0, 80.0, float("nan")]))


def _families(model, found: list) -> list:
    for name in type(model).model_fields:
        value = getattr(model, name)
        if hasattr(value, "curves"):
            found.append(value.curves)
        elif hasattr(type(value), "model_fields"):
            _families(value, found)
    return found


def test_every_made_up_parts_own_curves_read_the_same() -> None:
    ws = Workspace(Path(tempfile.mkdtemp()))
    rnd = random.Random(7)
    asked = 0
    for key in sorted(ws.paths()):
        for curves in _families(ws.device(key), []):
            top = curves[0].current[-1]
            current = np.array([rnd.uniform(-0.2 * top, 1.4 * top) for _ in range(1440)])
            _same(curves, current, 96.3)
            _same(curves, current, np.array([rnd.uniform(-40.0, 220.0) for _ in range(1440)]))
            _same(curves, current[:1], 25.0)
            asked += 1
    assert asked >= 10
