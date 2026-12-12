"""A dual active bridge's phase shifts: the one between its bridges, and the one inside each.

With one phase shift each bridge puts a square voltage on the leakage. A bridge whose two legs
are shifted against each other stands at nought volts for that inner shift, each half period:
a wave of three levels. One inner shift is the extended phase shift, the same on both bridges
the dual, one of its own on each the triple. Away from a voltage ratio of one they carry the
same power on less current, and keep turn-ons soft at loads where one phase shift loses them.

The leakage's current is worked out as in the bridge itself (dcdc): exact at every angle, from
the two waves. The power and the root-mean-square current are summed over the waves' odd
harmonics, to HARMONICS. The modulation taken at a point is looked for on a grid of the two
inner shifts (STEP apart, up to INNER_MOST): no closed-form optimum is used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from motionsim.errors import Refusal

SAMPLES = 720
HARMONICS = 199
SEARCHED = 59  # the harmonics the current is summed over while the shifts are looked for
STEP = 5.0  # degrees between the inner shifts tried
INNER_MOST = 120.0  # degrees: the largest inner shift tried
OUTER_STEP = 0.5  # degrees between the outer shifts the power is first read at
# One phase shift is kept where no other carries the power on this much less current.
WORTH = 0.005
NAMES = {
    "sps": "one phase shift",
    "eps": "extended phase shift",
    "dps": "dual phase shift",
    "tps": "triple phase shift",
}
MODULATIONS = (*NAMES, "best")


@dataclass(frozen=True)
class Shifts:
    """The three shifts, rad: side b's wave behind side a's, centre to centre, and the angle
    each bridge stands at nought volts for, each half period."""

    outer: float
    inner_a: float = 0.0
    inner_b: float = 0.0

    @property
    def kind(self) -> str:
        if self.inner_a == 0.0 and self.inner_b == 0.0:
            return "sps"
        if self.inner_a == 0.0 or self.inner_b == 0.0:
            return "eps"
        return "dps" if self.inner_a == self.inner_b else "tps"


def _ramp(x: np.ndarray) -> np.ndarray:
    """The integral of a unit square wave from nought to x: a triangle."""
    x = np.mod(x, 2 * np.pi)
    return np.where(x < np.pi, x, 2 * np.pi - x)


def wave(theta: np.ndarray, centre: float, inner: float) -> np.ndarray:
    """A bridge's voltage over its own, at each angle: +1, nought for the inner shift, −1."""

    def square(x: np.ndarray) -> np.ndarray:
        return np.where(np.mod(x, 2 * np.pi) < np.pi, 1.0, -1.0)

    return (square(theta - centre + inner / 2) + square(theta - centre - inner / 2)) / 2


def _raw(theta: np.ndarray, v: tuple[float, float], s: tuple, x: float) -> np.ndarray:
    """The leakage's current at each angle, A, less a constant: s is (outer, inner a, inner b),
    each a figure or an array."""
    outer, a, b = s
    mine = _ramp(theta + a / 2) + _ramp(theta - a / 2)
    theirs = _ramp(theta - outer + b / 2) + _ramp(theta - outer - b / 2)
    return (v[0] * mine - v[1] * theirs) / (2 * x)


def current_at(theta: np.ndarray, v: tuple[float, float], s: tuple, x: float) -> np.ndarray:
    """The leakage's current seen from side a at given angles, A. `v` is side a's voltage and
    side b's seen from side a; `x` the leakage's reactance at the switching frequency, Ω. Each
    half period mirrors the last, which fixes the constant."""
    return (_raw(theta, v, s, x) - _raw(theta + np.pi, v, s, x)) / 2


def current(v: tuple[float, float], shifts: Shifts, x: float) -> tuple[np.ndarray, np.ndarray]:
    """The angles of one period and the leakage's current at each, A."""
    theta = 2 * np.pi * (np.arange(SAMPLES) + 0.5) / SAMPLES
    return theta, current_at(theta, v, (shifts.outer, shifts.inner_a, shifts.inner_b), x)


def passed(v: tuple[float, float], shifts: Shifts, x: float) -> float:
    """The power from side a to side b, W: each odd harmonic n of the two waves passes
    8·V·V'·cos(n·a/2)·cos(n·b/2)·sin(n·φ) / (π²·n³·X)."""
    n = np.arange(1, HARMONICS + 1, 2)
    each = np.cos(n * shifts.inner_a / 2) * np.cos(n * shifts.inner_b / 2) * np.sin(n * shifts.outer) / n**3
    return float(8 * v[0] * v[1] / (math.pi**2 * x) * each.sum())


def rms(v: tuple[float, float], shifts: Shifts, x: float) -> float:
    """The leakage's root-mean-square current, A, from the same harmonics."""
    return float(_rms(v, (np.array(shifts.outer), np.array(shifts.inner_a), np.array(shifts.inner_b)), x))


def _rms(v: tuple[float, float], s: tuple[np.ndarray, np.ndarray, np.ndarray], x: float) -> np.ndarray:
    n = np.arange(1, HARMONICS + 1, 2)
    outer, a, b = (k[..., None] for k in s)
    mine = 4 * v[0] * np.cos(n * a / 2) / (n * math.pi)
    theirs = 4 * v[1] * np.cos(n * b / 2) / (n * math.pi)
    squared = (mine**2 + theirs**2 - 2 * mine * theirs * np.cos(n * outer)) / (2 * (n * x) ** 2)
    return np.sqrt(squared.sum(axis=-1))


@lru_cache(maxsize=1)
def _grid() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The inner shifts tried, the outer shifts read, the power each three pass, over V·V'/X,
    and each inner shift's share of each harmonic: worked out once."""
    inner = np.radians(np.arange(0.0, INNER_MOST + STEP / 2, STEP))
    outer = np.radians(np.arange(0.0, 90.0 + OUTER_STEP / 2, OUTER_STEP))
    n = np.arange(1, HARMONICS + 1, 2)
    held = np.cos(np.outer(inner, n) / 2)
    turned = np.sin(np.outer(outer, n)) * 8 / (math.pi**2 * n**3)
    return inner, outer, np.einsum("in,jn,kn->ijk", held, held, turned), held


def _rms_tried(v: tuple[float, float], outer: np.ndarray, x: float) -> np.ndarray:
    """The leakage's current, A rms, for each pair of inner shifts tried at its own outer
    shift, from the first SEARCHED harmonics: what is left out is under a part in a million."""
    held = _grid()[3][:, : SEARCHED // 2 + 1]
    n = np.arange(1, SEARCHED + 1, 2)
    mine = 4 * v[0] * held[:, None, :] / (n * math.pi)
    theirs = 4 * v[1] * held[None, :, :] / (n * math.pi)
    squared = (mine**2 + theirs**2 - 2 * mine * theirs * np.cos(n * outer[..., None])) / (2 * (n * x) ** 2)
    return np.sqrt(squared.sum(axis=-1))


def outer_for(power: float, v: tuple[float, float], inner: tuple[float, float], x: float) -> float | None:
    """The least outer shift that passes a power with these inner shifts, rad, signed as the
    power; None where no shift up to a quarter period does."""
    outer = _grid()[1]
    asked = abs(power)
    n = np.arange(1, HARMONICS + 1, 2)
    held = np.cos(n * inner[0] / 2) * np.cos(n * inner[1] / 2) / n**3
    read = 8 * v[0] * v[1] / (math.pi**2 * x) * (np.sin(np.outer(outer, n)) @ held)
    over = np.nonzero(read >= asked)[0]
    if over.size == 0:
        return None
    k = int(over[0])
    low, high = (0.0, 0.0) if k == 0 else (float(outer[k - 1]), float(outer[k]))
    for _ in range(40):
        mid = (low + high) / 2
        if passed(v, Shifts(mid, *inner), x) < asked:
            low = mid
        else:
            high = mid
    return math.copysign(high, power)


@dataclass(frozen=True)
class Choice:
    """The shifts taken for a point: how many of the four legs turn on soft there and the
    leakage's current, A rms; and the same two figures with one phase shift (None where one
    phase shift does not pass the power)."""

    shifts: Shifts
    soft: int
    rms: float
    single: tuple[int, float] | None

    @property
    def said(self) -> str:
        legs = "every turn-on soft" if self.soft == 4 else f"{self.soft} of the 4 legs turning on soft"
        name = NAMES[self.shifts.kind]
        if self.single is None:
            return f"Run with {name}, {legs} at {self.rms:.3g} A rms: one phase shift does not pass this power."
        soft, amps = self.single
        if self.shifts.kind == "sps":
            return f"Run with one phase shift, {legs} at {amps:.3g} A rms: no other does better here."
        was = "soft throughout too" if soft == 4 else f"{soft} of 4 legs soft"
        return f"Run with {name}, {legs} at {self.rms:.3g} A rms, against {amps:.3g} A rms and {was} with one."


def _allowed(mode: str, count: int) -> np.ndarray:
    """Which pairs of inner shifts a modulation may take."""
    i, j = np.indices((count, count))
    if mode == "sps":
        return (i == 0) & (j == 0)
    if mode == "eps":
        return (i == 0) | (j == 0)
    return i == j if mode == "dps" else np.ones((count, count), dtype=bool)


def _outers(asked: float, power: np.ndarray, outer: np.ndarray) -> np.ndarray:
    """For each pair of inner shifts, the least outer shift that passes the power asked (over
    V·V'/X), read between the grid's; not a number where none does."""
    over = power >= asked
    k = np.argmax(over, axis=-1)
    below = np.take_along_axis(power, np.maximum(k - 1, 0)[..., None], axis=-1)[..., 0]
    above = np.take_along_axis(power, k[..., None], axis=-1)[..., 0]
    share = np.where(above > below, (asked - below) / np.where(above > below, above - below, 1.0), 0.0)
    found = np.where(k > 0, outer[np.maximum(k - 1, 0)] + share * (outer[k] - outer[np.maximum(k - 1, 0)]), 0.0)
    return np.where(over.any(axis=-1), found, np.nan)


def best(power: float, v: tuple[float, float], x: float, least: tuple[float, float], mode: str = "best") -> Choice:
    """The shifts that pass a power, of those a modulation may take: first those that turn the
    most legs on soft, then the least current. `least` is the current that empties a leg of
    side a and of side b at its turn-on, both seen from side a. A leg turns on soft where the
    leakage's current then flows backwards through it by that much; legs that turn over apart
    are held to the same least current as two that turn over together, which is the safe side.
    Refused where none it may take passes the power."""
    inner, outer, unit, _ = _grid()
    sign = 1.0 if power >= 0 else -1.0
    phi = sign * _outers(abs(power) * x / (v[0] * v[1]), unit, outer)
    a, b = inner[:, None] + 0 * phi, inner[None, :] + 0 * phi
    ok = _allowed(mode, inner.size) & np.isfinite(phi)
    if not ok.any():
        raise Refusal(
            f"no {NAMES.get(mode, 'modulation')} passes {abs(power) / 1e3:.3g} kW through this leakage",
            "less leakage, or the power shared over more bridges",
        )
    phi = np.where(ok, phi, 0.0)
    s = (phi, a, b)
    legs = (
        (-a / 2, 1.0, least[0]), (a / 2, 1.0, least[0]),
        (phi - b / 2, -1.0, least[1]), (phi + b / 2, -1.0, least[1]),
    )  # fmt: skip
    soft = np.sum([side * current_at(at, v, s, x) < -need for at, side, need in legs], axis=0)
    amps = _rms_tried(v, phi, x)
    soft_ok = np.where(ok, soft, -1)
    most = int(soft_ok.max())
    among = ok & (soft_ok == most)
    i, j = (int(k) for k in np.unravel_index(int(np.argmin(np.where(among, amps, np.inf))), amps.shape))
    single = (int(soft[0, 0]), float(amps[0, 0])) if ok[0, 0] else None
    if single is not None and single[0] == most and single[1] <= (1 + WORTH) * float(amps[i, j]):
        i, j = 0, 0
    taken = Shifts(float(phi[i, j]), float(inner[i]), float(inner[j]))
    return Choice(taken, int(soft[i, j]), float(amps[i, j]), single)
