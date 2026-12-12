"""A transformer designed for the bridge it sits in: the core, the turns of each side, the
copper, and the losses and the rise they make, judged.

A bridge puts a square voltage on side a, so the core's flux is a triangle: its peak is the
voltage over four times the frequency, the turns and the core's area. For each way of building
one, smallest core first: the fewest turns on side a that keep that peak under the material's
limit, or up to three times as many where they lose less; side b's turns the whole number that
comes nearest the ratio asked; the window shared half and half. The core's loss is read from
the triangle (coreloss), the copper's from each part of the current at its own frequency
(winding), each side's layers building their own field (no interleaving, but in a board, whose
layers alternate). What the core takes to be magnetised is given, and is not added to the
windings' current.

Where side b carries a large current on a turn or two, the transformer may be a matrix: several
alike, side a's windings in series and side b's in parallel, each a fraction of the voltage and
of the current.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np

from motionsim import guard
from motionsim.power.magnetics import coreloss
from motionsim.power.magnetics.cores import FAMILIES, Core, Family
from motionsim.power.magnetics.inductors import TURNS_TRIED
from motionsim.power.magnetics.materials import Material
from motionsim.power.magnetics.thermal import Air, rise_check, settled
from motionsim.power.magnetics.winding import MU0, Room, Winding, sampled, wind

RATIO_OFF = 0.05  # how far whole turns may stand from the ratio asked
MATRIX = (1, 2, 4)  # how many alike a matrix may be
MATRIX_FROM = 60.0  # A rms on side b from which a matrix is weighed
STILL = Air()
WAYS = tuple(f for f in FAMILIES if f.gapped)  # a powder's spread gap is no use to a transformer


@dataclass(frozen=True)
class Feed:
    """What a transformer is wound for: the square voltage on side a, side a's turns over side
    b's, the frequency, each side's current, and side a's current over one period where its
    shape is known (left out: a sine)."""

    v_a: float  # V
    ratio: float
    f_sw: float  # Hz
    i_a: float  # A rms
    i_b: float  # A rms
    wave: tuple[float, ...] | None = None
    air: Air = STILL


@dataclass
class Design:
    core: Core
    material: Material
    family: Family
    turns_a: int
    turns_b: int
    count: int  # how many alike: over one, a matrix
    b_peak: float  # T
    p_core: float  # W, all of them
    p_copper: float  # W, all of them
    rise: float  # K over the air
    magnetising: float  # H seen from side a, all of them
    said: str
    checks: list[guard.Check] = field(default_factory=list)

    @property
    def loss(self) -> float:
        return self.p_core + self.p_copper

    @property
    def volume(self) -> float:
        return self.count * self.core.box

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)


def _copper(a: Winding, b: Winding, feed: Feed) -> float:
    if feed.wave is None:
        return a.loss(0.0, ((feed.f_sw, feed.i_a),)) + b.loss(0.0, ((feed.f_sw, feed.i_b),))
    steady_sq, parts = sampled(np.asarray(feed.wave), feed.f_sw)
    k = feed.i_b / max(feed.i_a, 1e-12)
    return a.loss(steady_sq, parts) + b.loss(steady_sq * k**2, tuple((f, rms * k) for f, rms in parts))


def _checks(d: Design, feed: Feed, windings: tuple[Winding, Winding]) -> list[guard.Check]:
    ok, fail, m = guard.Level.ok, guard.Level.fail, d.material
    got = d.turns_a / d.turns_b
    checks = [
        guard.Check(ok if d.b_peak <= m.b_max else fail, "flux",
                    f"{1e3 * d.b_peak:.0f} mT at the peak, against the {1e3 * m.b_max:.0f} mT the {m.name} is kept under",
                    "magnetics"),
        guard.Check(ok if abs(got / feed.ratio - 1) <= RATIO_OFF else fail, "turns",
                    f"{d.turns_a} turns to {d.turns_b} make {got:.3g} to one, against the {feed.ratio:.3g} asked",
                    "magnetics"),
    ]  # fmt: skip
    for w in windings:
        if not w.fits:
            checks.append(guard.Check(fail, "winding", f"{w.said} do not fit {d.core.name}'s window", "magnetics"))
    checks.append(rise_check(d.rise, feed.air))
    return checks


@dataclass(frozen=True)
class Build:
    """One way a transformer is built: the core, its material and family, and each side's turns."""

    core: Core
    material: Material
    family: Family
    turns_a: int
    turns_b: int


def wound(build: Build, feed: Feed, count: int = 1) -> Design:
    """`count` transformers alike, each built as `build` says, on a feed that is the whole
    matrix's: judged."""
    core, m, family, n_a, n_b = build.core, build.material, build.family, build.turns_a, build.turns_b
    one = replace(feed, v_a=feed.v_a / count, ratio=feed.ratio / count, i_b=feed.i_b / count)
    b_peak = one.v_a / (4 * one.f_sw * n_a * core.ae)
    board = family.winding == "board"
    a = wind(family.winding, n_a, Room(core, family.fill, one.f_sw, 0.5))
    b = wind(family.winding, n_b, Room(core, family.fill, one.f_sw, 0.5))
    if board:  # a board's layers alternate side a and side b: each layer sees its own field alone
        a, b = replace(a, layers=1.0), replace(b, layers=1.0)
    p_copper = _copper(a, b, one)
    cold = coreloss.triangle(m, one.f_sw, 2 * b_peak) * core.ve
    p_core, rise = settled(cold, p_copper, core, m, one.air)
    magnetising = count * MU0 * m.mu_r * n_a**2 * core.ae / core.le
    many = f"a matrix of {count}, each " if count > 1 else ""
    said = (f"{many}{core.name}, {a.said} to {b.said}: {count * p_core:.2f} W in the core, "
            f"{count * p_copper:.2f} W in the copper, {rise:.0f} K rise")  # fmt: skip
    d = Design(core, m, family, n_a, n_b, count, b_peak, count * p_core, count * p_copper, rise, magnetising, said)
    d.checks = _checks(d, one, (a, b))
    return d


def _turns(core: Core, material: Material, one: Feed) -> list[tuple[int, int]]:
    """Each side's turns worth trying: side b's whole, side a's the nearest to the ratio."""
    least = max(math.ceil(one.v_a / (4 * one.f_sw * material.b_max * core.ae)), 1)
    out = set()
    for k in TURNS_TRIED:
        n_b = max(math.ceil(least * k / one.ratio - 1e-9), 1)
        out.add((max(round(n_b * one.ratio), 1), n_b))
    return sorted(out)


def _on(family: Family, feed: Feed, count: int) -> Design:
    one = replace(feed, v_a=feed.v_a / count, ratio=feed.ratio / count, i_b=feed.i_b / count)
    sizes = sorted((core.stacked(n) for core in family.cores for n in family.stacks), key=lambda c: c.box)
    last = None
    for core in sizes:
        tried = [
            wound(Build(core, m, family, n_a, n_b), feed, count)
            for m in family.materials
            for n_a, n_b in _turns(core, m, one)
        ]
        passing = [d for d in tried if d.level == guard.Level.ok]
        if passing:
            return min(passing, key=lambda d: d.loss)
        last = min(tried, key=lambda d: (d.level, d.loss))
    assert last is not None
    return last


@lru_cache(maxsize=512)
def designs(feed: Feed) -> tuple[Design, ...]:
    """Each way of building this transformer, at its own proposal, the least room first among
    those that pass. A matrix is weighed where side b's current is large."""
    counts = MATRIX if feed.i_b >= MATRIX_FROM else (1,)
    each = [_on(family, feed, count) for family in WAYS for count in counts]
    return tuple(sorted(each, key=lambda d: (d.level != guard.Level.ok, d.volume, d.loss)))


def proposed(feed: Feed) -> Design:
    """The transformer proposed for a feed: of the ways that pass, the one that takes least room."""
    return designs(feed)[0]


def at(design: Design, feed: Feed) -> Design:
    """A design as it stands, on another feed: what it loses and reaches there."""
    build = Build(design.core, design.material, design.family, design.turns_a, design.turns_b)
    return wound(build, feed, design.count)
