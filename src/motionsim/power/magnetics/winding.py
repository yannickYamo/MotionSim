"""A winding's copper and what it loses at each frequency it carries.

A current at a frequency crowds to a conductor's skin and is pushed aside by the field of the
layers beside it, so the copper's resistance there is its DC resistance times a factor:

- for layers of foil, of board copper or of solid wire, Dowell's (1966), from the layer's
  thickness over the skin depth and the number of layers the field builds across;
- for litz, Sullivan's (1999), from the strands' diameter, their number and the turns.

A winding's loss is its DC resistance times the sum, over what it carries, of each part's
square times its factor: the steady part and anything at the line's frequency at one.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from motionsim.power.magnetics.cores import Core


def _turns(n: int) -> str:
    return f"{n} turn{'s' if n != 1 else ''}"


MU0 = 4e-7 * math.pi
RHO_CU = 2.3e-8  # Ω·m, copper at 100 °C
BOARD_COPPER = 70e-6  # m, a board layer's copper (two ounces)
BOARD_PITCH = BOARD_COPPER + 0.2e-3  # a layer and the laminate over it
BOARD_GAP = 0.3e-3  # between tracks, and to the window's edges
TRACK_LEAST = 0.3e-3
BOARD_LAYERS = 12
HARMONICS = 24


def skin(f: float) -> float:
    """m, copper's skin depth at f, Hz."""
    return math.sqrt(RHO_CU / (math.pi * f * MU0))


def dowell(ratio: float, layers: float) -> float:
    """A layer's AC over DC resistance: its thickness over the skin depth (`ratio`, with the
    layer's copper share of the breadth under a root already in it), among `layers` the field
    builds across."""
    x = max(ratio, 1e-9)
    if x < 0.05:  # the series' first terms: the closed form loses its digits here
        return 1.0 + (5 * layers**2 - 1) / 45 * x**4
    if x > 20:  # far thicker than the skin: both ratios are one
        return x * (1 + 2 * (layers**2 - 1) / 3)
    own = (math.sinh(2 * x) + math.sin(2 * x)) / (math.cosh(2 * x) - math.cos(2 * x))
    beside = (math.sinh(x) - math.sin(x)) / (math.cosh(x) + math.cos(x))
    return x * (own + 2 * (layers**2 - 1) / 3 * beside)


def litz(f: float, turns: float, strands: float, d: float, breadth: float) -> float:
    """Litz's AC over DC resistance: 1 + π² ω² µ0² N² n² d⁶ / (768 ρ² b²)."""
    w = 2 * math.pi * f
    return 1.0 + (math.pi * w * MU0 * turns * strands) ** 2 * d**6 / (768 * RHO_CU**2 * breadth**2)


@dataclass(frozen=True)
class Winding:
    kind: str  # "litz", "board", "round" or "foil"
    turns: int
    r_dc: float  # Ω
    fits: bool
    said: str
    layers: float = 1.0  # the layers the field builds across
    thick: float = 0.0  # m, a layer's thickness (a strand's diameter, for litz)
    share: float = 1.0  # of the breadth that is copper
    strands: float = 1.0
    breadth: float = 1.0

    def fr(self, f: float) -> float:
        """Its AC over DC resistance at f, Hz."""
        return _fr(self, f)

    def loss(self, steady_sq: float, parts: Iterable[tuple[float, float]]) -> float:
        """W, for a steady (or slow) part of square `steady_sq`, A², and parts (Hz, A rms)."""
        return self.r_dc * (steady_sq + sum(rms**2 * self.fr(f) for f, rms in parts))


@lru_cache(maxsize=65536)
def _fr(winding: Winding, f: float) -> float:
    """A winding's AC over DC resistance at f: asked again at every load for the same harmonics."""
    if f <= 0:
        return 1.0
    if winding.kind == "litz":
        return litz(f, winding.turns, winding.strands, winding.thick, winding.breadth)
    return dowell(math.sqrt(winding.share) * winding.thick / skin(f), winding.layers)


@dataclass(frozen=True)
class Room:
    """Where a winding goes: the core, the share of its window this winding has, the share of
    that which is copper, and the frequency its strands are chosen for."""

    core: Core
    fill: float
    f: float
    part: float = 1.0  # of the window (a transformer's two windings share it)


def _litz(turns: int, room: Room) -> Winding:
    core = room.core
    d = 0.1e-3 if room.f < 200e3 else 0.071e-3 if room.f < 500e3 else 0.05e-3
    copper = room.fill * core.wa * room.part / turns
    strands = math.floor(copper / (math.pi * d**2 / 4))
    r = RHO_CU * turns * core.mlt / copper
    said = f"{_turns(turns)} of litz, {max(strands, 0):,} strands of {1e3 * d:g} mm"
    return Winding("litz", turns, r, strands >= 1, said, 1.0, d, 1.0, max(strands, 1), core.breadth)


def _foil(turns: int, room: Room) -> Winding:
    core = room.core
    thick = room.fill * core.height * room.part / turns
    r = RHO_CU * turns * core.mlt / (thick * core.breadth)
    said = f"{_turns(turns)} of {1e3 * thick:.2g} mm foil"
    return Winding("foil", turns, r, thick >= 0.05e-3, said, turns, thick, 1.0)


def _round(turns: int, room: Room) -> Winding:
    core = room.core
    copper = room.fill * core.wa * room.part / turns
    d = math.sqrt(4 * copper / math.pi)
    a_layer = max(math.floor(core.breadth / (1.1 * d)), 1)
    layers = math.ceil(turns / a_layer)
    side = d * math.sqrt(math.pi / 4)  # the square of the same copper
    share = min(min(turns, a_layer) * side / core.breadth, 1.0)
    r = RHO_CU * turns * core.mlt / copper
    said = f"{_turns(turns)} of {1e3 * d:.2g} mm wire in {layers} layer{'s' if layers > 1 else ''}"
    return Winding("round", turns, r, True, said, layers, side, share)


def _board(turns: int, room: Room) -> Winding:
    core = room.core
    most = min(max(math.floor(core.height * room.part / BOARD_PITCH), 1), BOARD_LAYERS)
    a_layer = math.ceil(turns / most)
    track = (core.breadth - (a_layer + 1) * BOARD_GAP) / a_layer
    layers = math.ceil(turns / a_layer)
    together = max(most // layers, 1)  # layers in parallel, where the window has more than the turns need
    fits = track >= TRACK_LEAST
    track = max(track, 1e-6)
    r = RHO_CU * turns * core.mlt / (track * BOARD_COPPER * together)
    said = (f"{_turns(turns)} on {layers * together} board layers, {a_layer} a layer"
            + (f", {together} in parallel" if together > 1 else "")
            + f", {1e3 * track:.2g} mm tracks")  # fmt: skip
    return Winding(
        "board", turns, r, fits, said, layers * together, BOARD_COPPER, min(a_layer * track / core.breadth, 1.0)
    )


_WAYS = {"litz": _litz, "foil": _foil, "round": _round, "board": _board}


def wind(kind: str, turns: int, room: Room) -> Winding:
    """`turns` in a core's window, wound the way `kind` says."""
    return _WAYS[kind](turns, room)


def triangle(ripple: float, duty: float, f: float) -> tuple[tuple[float, float], ...]:
    """A triangle's parts, (Hz, A rms): peak to peak `ripple`, rising for `duty` of the period.
    The n-th is ripple |sin nπD| / (√2 n² π² D (1 − D)); what lies past the last is put on it."""
    duty = min(max(duty, 1e-6), 1 - 1e-6)
    parts = [
        (n * f, ripple * abs(math.sin(n * math.pi * duty)) / (math.sqrt(2) * (n * math.pi) ** 2 * duty * (1 - duty)))
        for n in range(1, HARMONICS + 1)
    ]
    rest = max(ripple**2 / 12 - sum(rms**2 for _, rms in parts), 0.0)
    f_last, rms_last = parts[-1]
    parts[-1] = (f_last, math.sqrt(rms_last**2 + rest))
    return tuple(parts)


def triangles(shapes: Sequence[tuple[float, float]]) -> np.ndarray:
    """The squares of each triangle's parts, A², one row a shape (its ripple peak to peak and
    the share of the period it rises for), one column a multiple of the switching frequency:
    `triangle`, for many at once."""
    ripple = np.array([r for r, _ in shapes], dtype=float)[:, None]
    duty = np.clip(np.array([d for _, d in shapes], dtype=float), 1e-6, 1 - 1e-6)[:, None]
    n = np.arange(1, HARMONICS + 1)[None, :]
    squares = (ripple * np.abs(np.sin(n * np.pi * duty)) / (math.sqrt(2) * (n * np.pi) ** 2 * duty * (1 - duty))) ** 2
    squares[:, -1] += np.maximum(ripple[:, 0] ** 2 / 12 - squares.sum(axis=1), 0.0)
    return squares


def sampled(wave: np.ndarray, f: float) -> tuple[float, tuple[tuple[float, float], ...]]:
    """A current's steady part squared, A², and its parts (Hz, A rms), from its samples over one
    period at f. What lies past the last part kept is put on it."""
    spectrum = np.fft.rfft(wave) / len(wave)
    rms = np.abs(spectrum[1:]) * math.sqrt(2)
    kept = [(float((n + 1) * f), float(rms[n])) for n in range(min(HARMONICS, len(rms)))]
    rest = max(float((rms[HARMONICS:] ** 2).sum()), 0.0)
    f_last, rms_last = kept[-1]
    kept[-1] = (f_last, math.sqrt(rms_last**2 + rest))
    return float(spectrum[0].real ** 2), tuple(kept)
