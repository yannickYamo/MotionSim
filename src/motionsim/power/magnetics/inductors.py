"""An inductor designed for its duty: the material and the core, the turns and the gap, the
copper, and the losses and the rise they make, judged against the material and the air.

The way it is done by hand, for each way of building one (cores.FAMILIES), smallest core first:
the fewest turns that keep the peak flux under the material's limit, or up to three times as
many where they lose less (more turns, less flux swing and core loss, more copper); the window
filled; the gap that gives the inductance, or for a powder the turns that still give it at the
peak current, where its permeability has given way. The core's loss is read from the flux as it
really moves (coreloss), at the core's own temperature and on the steady flux under the swing;
the copper's from each part of the current at its own frequency (winding). The rise is from the
surface the core's area product gives (the usual empirical fit), or in moving air from that
surface at 40 W/m²K. On each way, the first size that holds the flux, fits its copper and rises
no more than allowed is that way's; of those, the one that takes the least room is proposed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from motionsim import guard
from motionsim.power.magnetics import coreloss
from motionsim.power.magnetics.cores import E_CORES, FAMILIES, MOULDED, SUPPLY_E, Core, Family
from motionsim.power.magnetics.materials import FERRITE, Material
from motionsim.power.magnetics.thermal import T_AIR, Air, rise_check, settled
from motionsim.power.magnetics.winding import MU0, Room, Winding, sampled, triangles, wind

TURNS_TRIED = (1.0, 1.25, 1.5, 2.0, 3.0)  # times the fewest turns that hold the flux
MOST_TURNS = 400
GAP_MOST = 0.1  # of the core's path: past it the gap's flux spreads beyond what the figures hold
E_FAMILY = FAMILIES[0]


@dataclass(frozen=True)
class Duty:
    """What an inductor is wound for: its inductance, the currents it carries, the frequency
    its ripple swings at and the air around it. Left out, the ripple is a triangle rising for
    `duty` of the period. `profile` is the ripple over a slow cycle it rides on (a line's half
    period), as pairs of its peak-to-peak and its duty, each for an equal time. `wave` is the
    current itself over one switching period, A, where it is no triangle on a steady current.
    `slow` is a line's current the ripple rides on: the core then also loses what that sine
    costs it, and the steady flux under the ripple is the sine's root mean square."""

    henry: float  # H
    i_peak: float  # A
    i_rms: float  # A
    ripple: float  # A peak to peak, at its largest
    f_sw: float  # Hz
    t_air: float = T_AIR  # °C
    duty: float = 0.5
    profile: tuple[tuple[float, float], ...] | None = None
    wave: tuple[float, ...] | None = None
    moving_air: bool = False
    slow: tuple[float, float] | None = None  # a line's current under the ripple: its frequency, Hz, and its peak, A


@dataclass
class Design:
    core: Core
    turns: int
    gap: float  # m, the whole gap
    b_peak: float  # T
    b_swing: float  # T, peak to peak at the largest ripple
    p_core: float
    p_copper: float
    rise: float  # K over the air
    said: str
    checks: list[guard.Check] = field(default_factory=list)
    material: Material = FERRITE
    family: Family = E_FAMILY
    winding: Winding | None = None

    @property
    def loss(self) -> float:
        return self.p_core + self.p_copper

    @property
    def volume(self) -> float:
        """m³, the box it takes up."""
        return self.core.box

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)


def _per_volume(material: Material, duty: Duty, per_amp: float) -> float:
    """W/m³ the core loses before its temperature and its steady flux are counted: `per_amp` is
    the flux a current of one ampere makes, T."""
    if duty.wave is not None:
        return coreloss.wave(material, duty.f_sw, np.asarray(duty.wave) * per_amp)
    if duty.profile:
        each = [coreloss.triangle(material, duty.f_sw, r * per_amp, d) for r, d in duty.profile]
        return sum(each) / len(each)
    return coreloss.triangle(material, duty.f_sw, duty.ripple * per_amp, duty.duty)


def _copper(winding: Winding, duty: Duty) -> float:
    if duty.wave is not None:
        steady_sq, parts = sampled(np.asarray(duty.wave), duty.f_sw)
        return winding.loss(steady_sq, parts)
    shapes = duty.profile or ((duty.ripple, duty.duty),)
    fast_sq = sum(r**2 for r, _ in shapes) / (12 * len(shapes))
    # Each shape's parts lie at the same frequencies: their squares are averaged, then weighed once.
    squares = triangles(shapes).mean(axis=0)
    fast = sum(float(sq) * winding.fr((n + 1) * duty.f_sw) for n, sq in enumerate(squares))
    return winding.r_dc * (max(duty.i_rms**2 - fast_sq, 0.0) + fast)


def _flux(core: Core, turns: int, duty: Duty, material: Material) -> tuple[float, float, float]:
    """The peak flux, T, the flux one ampere of ripple makes, T, and the gap, m."""
    if material.h_half is None:
        per_amp = duty.henry / (turns * core.ae)
        gap = MU0 * turns**2 * core.ae / duty.henry - core.le / material.mu_r
        return per_amp * duty.i_peak, per_amp, gap
    h = turns * duty.i_peak / core.le
    return material.flux(h), duty.henry / (turns * core.ae), 0.0


def _gap_check(d: Design, henry: float) -> guard.Check:
    core, turns, gap = d.core, d.turns, d.gap
    if gap <= 0:
        words = f"{turns} turns on {core.name} cannot make {1e6 * henry:.0f} µH even ungapped"
    elif gap > GAP_MOST * core.le:
        words = (f"{turns} turns on {core.name} would need {1e3 * gap:.1f} mm of gap for {1e6 * henry:.0f} µH, "
                 f"over a tenth of the core's {1e3 * core.le:.0f} mm path")  # fmt: skip
    else:
        return guard.Check(
            guard.Level.ok, "gap",
            f"{turns} turns on {core.name} make {1e6 * henry:.0f} µH with {1e3 * gap:.2f} mm of gap", "magnetics",
        )  # fmt: skip
    return guard.Check(guard.Level.fail, "gap", words, "magnetics")


def _checks(d: Design, duty: Duty, gapped: bool) -> list[guard.Check]:
    core, turns, henry, m = d.core, d.turns, duty.henry, d.material
    ok, fail = guard.Level.ok, guard.Level.fail
    checks = [
        guard.Check(ok if d.b_peak <= m.b_max else fail, "flux",
                    f"{1e3 * d.b_peak:.0f} mT at the peak current, against the {1e3 * m.b_max:.0f} mT the "
                    f"{m.name} is kept under", "magnetics"),
    ]  # fmt: skip
    if gapped:
        checks.append(_gap_check(d, henry))
    else:
        made = MU0 * m.mu(turns * duty.i_peak / core.le) * turns**2 * core.ae / core.le
        checks.append(guard.Check(
            ok if made >= henry * (1 - 1e-9) else fail, "inductance",
            f"{turns} turns on {core.name} still make {1e6 * made:.0f} µH at the peak current, against the "
            f"{1e6 * henry:.0f} µH asked", "magnetics"))  # fmt: skip
    assert d.winding is not None
    if not d.winding.fits:
        checks.append(guard.Check(fail, "winding", f"{d.winding.said} do not fit {core.name}'s window", "magnetics"))
    checks.append(rise_check(d.rise, Air(duty.t_air, duty.moving_air)))
    return checks


def _steady(duty: Duty, b_peak: float, per_amp: float) -> float:
    """T, the flux that stands under the ripple."""
    if duty.slow is not None:
        return per_amp * duty.slow[1] / math.sqrt(2)
    if duty.wave is not None:
        return per_amp * abs(float(np.mean(duty.wave)))
    return max(b_peak - per_amp * duty.ripple / 2, 0.0)


def wound(core: Core, turns: int, duty: Duty, material: Material = FERRITE, family: Family = E_FAMILY) -> Design:
    """One core wound with `turns` for the duty, judged. A gapped core is gapped to the duty's
    inductance; a powder's turns are whatever is given, and its inductance is checked."""
    b_peak, per_amp, gap = _flux(core, turns, duty, material)
    winding = wind(family.winding, turns, Room(core, family.fill, duty.f_sw))
    p_copper = _copper(winding, duty)
    cold = _per_volume(material, duty, per_amp) * core.ve * material.biased(_steady(duty, b_peak, per_amp))
    if duty.slow is not None:
        cold += coreloss.sine(material, duty.slow[0], per_amp * duty.slow[1]) * core.ve
    p_core, rise = settled(cold, p_copper, core, material, Air(duty.t_air, duty.moving_air))
    how = f"{1e3 * max(gap, 0):.2f} mm gap" if family.gapped else material.name
    said = (f"{core.name}, {winding.said}, {how}: {p_core:.2f} W in the core, "
            f"{p_copper:.2f} W in the copper, {rise:.0f} K rise")  # fmt: skip
    d = Design(
        core, turns, max(gap, 0.0), b_peak, per_amp * duty.ripple, p_core, p_copper, rise, said, [], material,
        family, winding,
    )  # fmt: skip
    d.checks = _checks(d, duty, family.gapped)
    return d


def _turns(core: Core, duty: Duty, material: Material) -> list[int]:
    """The turns worth trying on a core. Gapped: the fewest that hold the flux, and more. A
    powder: the fewest that still make the inductance at the peak current."""
    if material.h_half is None:
        least = max(math.ceil(duty.henry * duty.i_peak / (material.b_max * core.ae)), 1)
        return sorted({max(round(least * k), least) for k in TURNS_TRIED})
    n = max(math.ceil(math.sqrt(duty.henry * core.le / (MU0 * material.mu_r * core.ae))), 1)
    while n < MOST_TURNS:
        if MU0 * material.mu(n * duty.i_peak / core.le) * n**2 * core.ae / core.le >= duty.henry:
            break
        n += 1
    return [n]


def _on(family: Family, duty: Duty) -> Design:
    """A family's own proposal: its smallest core that passes, at the material and turns that
    lose least on it; or, where none passes, its largest, judged, so the reason shows."""
    sizes = sorted((core.stacked(n) for core in family.cores for n in family.stacks), key=lambda c: c.box)
    last = None
    for k, core in enumerate(sizes):
        ways = [(m, n) for m in family.materials for n in _turns(core, duty, m)]
        # What a core cannot hold or make whatever it loses is seen before its losses are worked out.
        tried = [wound(core, n, duty, m, family) for m, n in ways if _can(core, n, duty, (m, family))]
        passing = [d for d in tried if d.level == guard.Level.ok]
        if passing:
            return min(passing, key=lambda d: d.loss)
        if k == len(sizes) - 1:  # none passes: the largest, judged whole, so the reason shows
            last = min((wound(core, n, duty, m, family) for m, n in ways), key=lambda d: (d.level, d.loss))
    assert last is not None
    return last


def _can(core: Core, turns: int, duty: Duty, of: tuple[Material, Family]) -> bool:
    """Whether a core wound so passes every check but its rise: its flux, its gap or the
    inductance it makes, and its window."""
    material, family = of
    b_peak, per_amp, gap = _flux(core, turns, duty, material)
    winding = wind(family.winding, turns, Room(core, family.fill, duty.f_sw))
    bare = Design(
        core, turns, max(gap, 0.0), b_peak, per_amp * duty.ripple, 0.0, 0.0, 0.0, "", [], material, family, winding
    )
    return all(c.level == guard.Level.ok for c in _checks(bare, duty, family.gapped))


@lru_cache(maxsize=512)
def designs(duty: Duty) -> tuple[Design, ...]:
    """Each way of building this inductor, at its own proposal, the least room first among
    those that pass."""
    each = [_on(family, duty) for family in FAMILIES]
    return tuple(sorted(each, key=lambda d: (d.level != guard.Level.ok, d.volume, d.loss)))


@lru_cache(maxsize=256)
def small(duty: Duty, loss_most: float) -> Design:
    """The moulded inductor proposed for a small supply's duty: the smallest that passes and
    loses no more than `loss_most`, W; where none loses so little, the one that loses least;
    where none passes, the largest, judged."""
    return _within(MOULDED, duty, loss_most)


def _within(family: Family, duty: Duty, loss_most: float) -> Design:
    material = family.materials[0]
    each = [
        min((wound(core, n, duty, material, family) for n in _turns(core, duty, material)), key=lambda d: d.loss)
        for core in family.cores
    ]
    passing = [d for d in each if d.level == guard.Level.ok]
    if not passing:
        return each[-1]
    return next((d for d in passing if d.loss <= loss_most), min(passing, key=lambda d: d.loss))


@lru_cache(maxsize=256)
def coupled(duty: Duty, loss_most: float) -> Design:
    """The coupled inductor proposed for a small supply's transformer, by the current its
    windings carry in turn: the smallest that passes and loses no more than `loss_most`
    (see `small`)."""
    return _within(SUPPLY_E, duty, loss_most)


def proposed(duty: Duty) -> Design:
    """The inductor proposed for a duty: of the ways that pass, the one that takes least room."""
    return designs(duty)[0]


def at(design: Design, duty: Duty) -> Design:
    """A design as it stands, on another duty of the same inductance: what it loses and reaches there."""
    return wound(design.core, design.turns, duty, design.material, design.family)


def inductor(henry: float, i_peak: float, i_rms: float, ripple: float, f_sw: float, t_air: float = T_AIR) -> Design:
    """The inductor proposed for these figures (see `proposed`)."""
    return proposed(Duty(henry, i_peak, i_rms, ripple, f_sw, t_air))


__all__ = ["E_CORES", "Design", "Duty", "at", "coupled", "designs", "inductor", "proposed", "small", "wound"]
