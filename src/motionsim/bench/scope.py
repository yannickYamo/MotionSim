"""A predicted waveform as the bench's scope will show it.

The ideal trace (the twin's) is taken through the measurement chain: the probe and the scope
each a first-order pole at its bandwidth (two in cascade: a second-order chain), the probe's
delay left after deskew, the scope's sampling at the rate its record length allows over the
window, and its vertical quantisation (its bits over the screen the trace is set to fill).
A scope samples at points, with no filter before it: a peak between two samples is lost.

What the bench must see is then judged on the two side by side: the share of an overshoot the
chain hides, the peak it shows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Instants the filter is stepped over at the most: past this the step is the span's share.
GRID = 200_000
# Points a trace is drawn with at the most: past this each bucket keeps its lowest and highest
# sample, as a scope's peak-detect display does, so no peak is lost to the drawing.
DRAWN = 2000
# The screen's room over the trace's own span: a trace is set to fill 80% of it.
ROOM = 0.125
# Of an overshoot (the excursion past the settled value), the share the chain may hide before
# the test is judged to need a faster chain.
HIDDEN = 0.10


@dataclass(frozen=True)
class Chain:
    """The measurement chain of one channel."""

    probe_bw: float  # Hz
    scope_bw: float  # Hz
    delay: float  # s left between this channel and the others after deskew
    rate: float  # Sa/s, the most the scope samples at
    record: float  # points the scope keeps
    bits: int  # of its converter


def _poles(x: np.ndarray, dt: float, bandwidths: tuple[float, ...]) -> np.ndarray:
    """x through first-order poles at each bandwidth, each stepped exactly at dt with its input
    held through the step, from rest at the first value."""
    from scipy.signal import lfilter

    y = x.copy()
    for bw in bandwidths:
        a = math.exp(-2.0 * math.pi * bw * dt)
        # y[k] = a·y[k-1] + (1 - a)·x[k], its state the first value's, as if it had stood there.
        y, _ = lfilter([1.0 - a], [1.0, -a], y, zi=[a * y[0]])
    return np.asarray(y)


def _filtered(t: np.ndarray, y: np.ndarray, chain: Chain) -> tuple[np.ndarray, np.ndarray]:
    """The ideal on a uniform grid, through the probe's and the scope's bandwidths."""
    span = float(t[-1] - t[0])
    tau = 1.0 / (2.0 * math.pi * min(chain.probe_bw, chain.scope_bw))
    steps = np.diff(t)
    finest = float(np.median(steps[steps > 0])) if np.any(steps > 0) else span
    dt = max(span / GRID, min(finest, tau / 5.0))
    grid = t[0] + dt * np.arange(int(span / dt) + 1)
    x = np.interp(grid, t, y)
    if tau < dt / 50.0:
        return grid, x  # the chain is far faster than the trace changes: it passes it whole
    return grid, _poles(x, dt, (chain.probe_bw, chain.scope_bw))


def _sampled(grid: np.ndarray, y: np.ndarray, chain: Chain) -> tuple[np.ndarray, np.ndarray]:
    """Points at the rate the record length allows over the window, as the scope takes them."""
    span = float(grid[-1] - grid[0]) or 1e-12
    rate = min(chain.rate, chain.record / span)
    n = max(int(span * rate) + 1, 2)
    at = grid[0] + np.arange(n) / rate
    return at, np.interp(at, grid, y)


def _quantised(y: np.ndarray, low: float, high: float, bits: int) -> np.ndarray:
    span = (high - low) or max(abs(high), 1.0)
    screen = span * (1.0 + 2.0 * ROOM)
    q = screen / 2**bits
    bottom = low - ROOM * span
    return bottom + np.round((y - bottom) / q) * q


def _drawn(t: np.ndarray, y: np.ndarray) -> tuple[list[float], list[float]]:
    """At most DRAWN points: each bucket's lowest and highest, in their order."""
    if t.size <= DRAWN:
        return t.tolist(), y.tolist()
    edges = np.linspace(0, t.size, DRAWN // 2 + 1).astype(int)
    ts, ys = [], []
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        if b <= a:
            continue
        lo, hi = a + int(np.argmin(y[a:b])), a + int(np.argmax(y[a:b]))
        for k in sorted({lo, hi}):
            ts.append(float(t[k]))
            ys.append(float(y[k]))
    return ts, ys


def seen(t: list[float], y: list[float], chain: Chain) -> tuple[list[float], list[float]]:
    """The ideal trace (t, y) as the scope shows it: filtered, delayed, sampled, quantised."""
    ta, ya = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    grid, filtered = _filtered(ta, ya, chain)
    at, sampled = _sampled(grid, filtered, chain)
    shown = _quantised(sampled, float(ya.min()), float(ya.max()), chain.bits)
    return _drawn(at + chain.delay, shown)


def thinned(t: list[float], y: list[float]) -> tuple[list[float], list[float]]:
    """An ideal or a band kept to the points the page draws, its peaks kept."""
    return _drawn(np.asarray(t, dtype=float), np.asarray(y, dtype=float))


def hidden_share(ideal: list[float], scope: list[float], settled: float) -> float:
    """Of the ideal's overshoot past `settled` (the excursion above it: a turn-off's voltage
    starts from the on-state's, far under it), the share the scope's trace does not show: 0
    where it shows it whole."""
    excursion, shown = max(ideal) - settled, max(scope) - settled
    if excursion <= 0:
        return 0.0
    return max(0.0, min(1.0, (excursion - shown) / excursion))
