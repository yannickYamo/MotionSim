"""What the devices are rated for: the junction's peak against its rating and its swing, with
what takes the heat down on the test at hand, and the pulsed current rating the run kept to."""

from __future__ import annotations

import math

from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    TRANSIENT_TESTS,
    Advice,
    Grade,
    _by_speed,
    _finding,
    _n,
    _num,
    _pc,
)
from motionsim.text import written

# Junction temperature: 25 K below the rating is the usual design margin for the
# uncertainty of the thermal path; under 10 K there is none. A swing of 40 K per cycle is the
# usual ceiling for a long power-cycling life: cycles to failure fall as about the fifth
# power of the swing (the LESIT study: Held et al., "Fast power cycling test of IGBT modules
# in traction application", PEDS 1997).
TJ_MARGIN, TJ_TIGHT = 25.0, 10.0  # K
TJ_SWING = 40.0  # K


def _junction_said(q: dict, peak: float, top: float, limit: float) -> str:
    """The junction's peak in words: against its rating, across the thermal assumptions where
    their top is higher, and its swing. `top` is what the margin is counted from."""
    tj = q.get("tj") or {}
    swing = _num(tj.get("swing"))
    margin = limit - top
    said = f"junction peaks at {_n(peak)} °C" + (" in the transient" if q.get("test") in TRANSIENT_TESTS else "")
    if _num(tj.get("high")) is not None and written(top, 2) != written(peak, 2):
        said += f" (up to {_n(top)} °C across the thermal assumptions)"
    said += (
        f", {_n(margin)} K below its {_n(limit)} °C rating"
        if margin >= 0
        else f", {_n(-margin)} K past its {_n(limit)} °C rating"
    )
    if swing is not None:
        said += f", swinging {_n(swing, 2)} K"
    return said


def _cooler(q: dict) -> Advice:
    """What takes the junction down on this test: after a trip the safe state, on a speed test
    f_sw, and on a torque scheme active thermal control where it is not already the scheme."""
    own = (q.get("scheme") or {}).get("id")
    trip = q.get("trip") or {}
    if trip:
        # Tripped, nothing switches: what heats the devices is the current the safe state leaves them.
        below = abs(_num(trip.get("rpm")) or 0.0) < (_num(trip.get("bridge_rpm")) or math.inf)
        guard: dict | None = (
            {"kind": "test", "param": "safe"} if below and "short" in (trip.get("states") or []) else None
        )
        why = "shorted, the low switches carry the whole short-circuit current for as long as the short lasts; " + (
            "switched off at this speed, they carry none"
            if guard
            else "at this speed only the short keeps the link from being charged, so the devices are rated for it "
            "or the short is kept brief"
        )
        return Advice(guard, why)
    if _by_speed(q):
        # Active thermal control is a torque scheme: a speed test cannot be run on it.
        return Advice(
            {"kind": "design", "param": "f_sw"}, "a lower f_sw or a better heatsink takes the heat itself down"
        )
    return Advice(
        {"kind": "scheme", "to": "thermal_guard"} if own != "thermal_guard" else None,
        "active thermal control derates before the limit; a lower f_sw or a better heatsink takes the heat itself down",
    )


def _junction(q: dict) -> list[dict]:
    tj = q.get("tj") or {}
    peak, limit, swing = _num(tj.get("peak")), _num(tj.get("max")), _num(tj.get("swing"))
    high = _num(tj.get("high"))
    if peak is None or limit is None:
        return []
    # The margin is counted from the top of the thermal assumptions' range, as the run's own
    # check counts it, where that range is known.
    top = max(high, peak) if high is not None else peak
    margin = limit - top
    said = _junction_said(q, peak, top, limit)
    cooler = _cooler(q)
    if margin < TJ_MARGIN:
        head = (
            f"the junction comes within {_n(margin)} K of its rating"
            if margin >= 0
            else f"the junction passes its rating by {_n(-margin)} K"
        )
        return [_finding("junction", "thermal", Grade(IMPROVE, 3 if margin < TJ_TIGHT else 2), said, cooler, head=head)]
    if swing is not None and swing > TJ_SWING:
        expect = "power-cycling life falls about as the fifth power of the swing: keep it under 40 K"
        head = f"the junction swings {_n(swing, 2)} K"
        return [_finding("swing", "thermal", Grade(IMPROVE, 2), said, Advice(cooler.lever, expect), head=head)]
    head = f"the junction stays {_n(margin)} K below its rating"
    return [_finding("junction", "thermal", Grade(GOOD, 0), said, head=head)]


def _pulsed(q: dict) -> list[dict]:
    """The pulsed rating, where the device has one and the run's own check passed it: what the
    current was held to, and whether the overshoot in it is this run's or the fixed allowance.
    A pulsed rating passed, or passed with too little room, is the run's check (a caution or a
    fail), said there."""
    p = q.get("pulsed") or {}
    held, rating, over = _num(p.get("held")), _num(p.get("rating")), _num(p.get("overshoot"))
    if held is None or rating is None or over is None or held > rating:
        return []
    if p.get("measured"):
        said = f"pulsed rating: {_n(held)} A at the peak, with this torque step's {_pc(over)} overshoot, against {_n(rating)} A"
    else:
        said = (
            f"pulsed rating: {_n(held)} A with {_pc(over)} allowed for overshoot, against {_n(rating)} A; "
            "a torque step gives this scheme's own"
        )
    return [
        _finding(
            "pulsed",
            "current",
            Grade(GOOD, 0),
            said,
            head=f"the peak current stays {_n(rating - held)} A under the pulsed rating",
        )
    ]
