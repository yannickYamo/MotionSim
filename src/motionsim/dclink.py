"""What braking does to the DC link.

A motor that brakes pushes energy back through the power stage. A battery
takes it. A supply that only delivers (a rectifier, most bench and plug-in
supplies) does not, and the energy then charges the DC-link capacitor:

    0.5 * C * (V_end^2 - V_start^2) = energy returned

The voltage reached is checked against the device rating, the same way the
supply voltage is. The figures here assume nothing else absorbs the energy
(no braking resistor, no other load on the link), which is the worst case.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from motionsim import guard
from motionsim.cycle import Cycle
from motionsim.text import scaled, written


@dataclass(frozen=True)
class Returned:
    energy: float  # J returned over the whole motion
    burst_energy: float  # J in the largest unbroken stretch of braking
    burst_time: float  # s that stretch lasts
    peak_power: float  # W, the highest rate of return
    v_peak: float | None  # V the link reaches over the largest burst, for the given capacitance
    capacitance_needed: float | None  # F that keeps the link at the limit; None if no room at all
    v_limit: float  # V the link should stay under


def returned(
    cycle: Cycle,
    v_dc: float,
    v_rated: float,
    *,
    capacitance: float | None = None,
    voltage_share: float = 0.8,
) -> Returned:
    """Energy a motion sends back to the DC link, and where it takes the link voltage."""
    # The link capacitor is a bucket that fills above the supply's level while the motor
    # brakes and is emptied only by what the motor then draws. A short stretch of motoring
    # between two brakings does not empty it: it takes out what it uses and no more. Taking
    # all of that from the capacitor, and none from the supply, is the cautious reading.
    total = burst = stored = longest = stretch = 0.0
    peak = 0.0
    for step, power in zip(cycle.solved, cycle.dc_power, strict=True):
        dt = step.sample.duration
        if power < 0:
            total += -power * dt
            peak = max(peak, -power)
        stored = max(0.0, stored - power * dt)
        stretch = stretch + dt if stored > 0 else 0.0
        if stored > burst:
            burst, longest = stored, stretch
    v_limit = voltage_share * v_rated
    v_peak = None if capacitance is None else float(np.sqrt(v_dc**2 + 2 * burst / capacitance))
    room = v_limit**2 - v_dc**2
    needed = 2 * burst / room if room > 0 and burst > 0 else None
    return Returned(total, burst, longest, peak, v_peak, needed, v_limit)


# F; less than the smallest film capacitor a drive's link carries: braking that needs no more
# than this is held by any link, and is not a caution.
NEGLIGIBLE_F = 1e-6


def _came_back(r: Returned) -> str:
    """What braking returns to the link, in words: how much, in how long a stretch, how fast."""
    whole = written(r.burst_energy, 3) == written(r.energy, 3)
    burst = "all of it" if whole else f"{scaled(r.burst_energy, 'J')} of it"
    return (
        f"braking returns {scaled(r.energy, 'J')} to the DC link, {burst} in one "
        f"stretch of {written(r.burst_time, 2)} s, at up to {scaled(r.peak_power, 'W')}"
    )


def _taken_back(came_back: str, r: Returned, v_dc: float, supply: str) -> guard.Check:
    """The verdict where the supply takes the energy back: a front end or a battery."""
    if supply == "front-end":
        return guard.Check(
            guard.Level.ok,
            "braking",
            f"{came_back}; the front end gives it back to the mains, at up to {scaled(r.peak_power, 'W')}, "
            "which it has to be sized for",
        )
    return guard.Check(
        guard.Level.ok,
        "braking",
        f"{came_back}; a battery takes it back, as up to {written(r.peak_power / v_dc, 3)} A of "
        "charging current, which its own limit must allow",
    )


def _unheld(came_back: str, r: Returned) -> guard.Check:
    """The verdict where no link capacitance was given: what the link would need to hold it."""
    if r.capacitance_needed is None:
        advice = (
            f"the supply is already at or above {r.v_limit:.0f} V, the most the device "
            "rating leaves room for, so the energy needs a braking resistor or a battery"
        )
    elif r.capacitance_needed < NEGLIGIBLE_F:
        return guard.Check(guard.Level.ok, "braking", f"{came_back}; any link capacitor holds that much")
    else:
        advice = (
            f"a supply that cannot take it back needs at least "
            f"{scaled(r.capacitance_needed, 'F')} on the link to stay under {r.v_limit:.0f} V, "
            f"or a braking resistor able to take {scaled(r.peak_power, 'W')}"
        )
    return guard.Check(guard.Level.caution, "braking", f"{came_back}; {advice}")


def _lifted(came_back: str, v_peak: float, v_limit: float, v_dc: float, v_rated: float) -> guard.Check:
    """The verdict where the link's capacitor takes it: how far the link is lifted, against the
    device rating."""
    reach = f"{came_back}; with nowhere else to go it lifts the link from {v_dc:g} V to {v_peak:.0f} V"
    if v_peak > v_rated:
        return guard.Check(guard.Level.fail, "braking", f"{reach}, above the {v_rated:g} V device rating")
    if v_peak > v_limit:
        return guard.Check(
            guard.Level.caution, "braking", f"{reach}, {v_peak / v_rated:.0%} of the {v_rated:g} V device rating"
        )
    return guard.Check(
        guard.Level.ok,
        "braking",
        f"{reach}, within the device rating; the link capacitor has to be rated for it too: "
        f"{capacitor_class(v_peak):g} V or more",
    )


def check(r: Returned, v_dc: float, v_rated: float, *, supply: str) -> list[guard.Check]:
    """Plain-language verdict. supply: "battery" takes energy back, as "front-end" does (a mains
    stage that returns it); "one-way" does not."""
    if r.energy <= 0:
        return []
    came_back = _came_back(r)
    if supply in ("front-end", "battery"):
        return [_taken_back(came_back, r, v_dc, supply)]
    if r.v_peak is None:
        return [_unheld(came_back, r)]
    return [_lifted(came_back, r.v_peak, r.v_limit, v_dc, v_rated)]


# V: the voltage ratings link capacitors are sold in, film and electrolytic.
CAPACITOR_CLASSES = (16, 25, 35, 50, 63, 80, 100, 160, 200, 250, 350, 400, 450, 500, 600, 800, 900, 1100, 1200, 1500)


def capacitor_class(v: float) -> float:
    """V, the least voltage rating a link capacitor is sold in that stands v."""
    return next((c for c in CAPACITOR_CLASSES if c >= v), math.ceil(v / 100) * 100)
