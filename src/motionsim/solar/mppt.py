"""Two maximum power point trackers, each a pure step from one sample of the array's voltage
and current to the next voltage to ask for, and how much of a day's energy each harvests.

Perturb and observe moves the voltage by its step, and keeps the direction while the power
rises. Incremental conductance compares the curve's slope dI/dV with −I/V, which are equal at
the maximum, and steps toward it. Both end by stepping around the maximum: neither has a dead
band here.

The harvest is counted against the array's static curve: the array is at the voltage asked
at once, with no converter, no capacitor and no measurement noise. A tracker is stepped once a
period while there is light, and what it draws is set against the most the array could give.
"""

from __future__ import annotations

import hashlib
import math
import pickle
import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike

from motionsim.solar.array import Array
from motionsim.solar.module import Floats, current_at
from motionsim.solar.sky import Day

START_SHARE = 0.8  # of the open-circuit voltage, where a tracker starts


@dataclass(frozen=True)
class State:
    """What a tracker keeps between steps: the voltage it asks for and its last sample."""

    v_ref: float  # V
    v: float = math.nan  # V, the last sample; none before the first
    i: float = math.nan  # A


Rule = Callable[[State, float, float, float], State]


def perturb_observe(state: State, v: float, i: float, step: float) -> State:
    """One step of perturb and observe: on while the last move raised the power, back otherwise."""
    dv, dp = v - state.v, v * i - state.v * state.i
    if math.isnan(dv) or dv == 0.0:
        return State(state.v_ref + step, v, i)
    return State(state.v_ref + (step if dp * dv > 0.0 else -step), v, i)


def incremental_conductance(state: State, v: float, i: float, step: float) -> State:
    """One step of incremental conductance: up where I + V dI/dV, the power's slope, is positive,
    down where it is negative, still where it is zero."""
    dv, di = v - state.v, i - state.i
    if math.isnan(dv):
        return State(state.v_ref + step, v, i)
    slope = di if dv == 0.0 else i + v * di / dv
    if slope == 0.0:
        return State(state.v_ref, v, i)
    return State(state.v_ref + (step if slope > 0.0 else -step), v, i)


@dataclass(frozen=True)
class Tracker:
    """A rule and its step."""

    rule: Rule
    step: float  # V the voltage asked for moves each period


def track(tracker: Tracker, array: Array, light: tuple[ArrayLike, ArrayLike], v_start: float) -> tuple[Floats, Floats]:
    """The tracker stepped once for each (irradiance, cell temperature) in `light`, from
    `v_start`: the voltage the array was held at (V) and the power it gave (W) at each step."""
    irradiance, t_cell = np.broadcast_arrays(np.asarray(light[0], dtype=float), np.asarray(light[1], dtype=float))
    p = array.module.at(irradiance, t_cell)
    rows = zip(p.i_ph.tolist(), p.i_0.tolist(), p.a.tolist(), p.g_sh.tolist(), strict=True)
    v, power = np.empty(irradiance.size), np.empty(irradiance.size)
    state = State(v_start)
    for k, (i_ph, i_0, a, g_sh) in enumerate(rows):
        held = state.v_ref
        i = array.strings * current_at((i_ph, i_0, a, p.r_s, g_sh), held / array.series)
        v[k], power[k] = held, held * i
        state = tracker.rule(state, held, i, tracker.step)
    return v, power


# The tracker stepped through a day, by what it rests on: the same array under the same light
# whatever else in the unit is asked about (a way taken for another stage, a day worked again).
_TRACKED: dict[str, float] = {}
_MOST_TRACKED = 64
_tracked_lock = threading.Lock()


def tracking_efficiency(tracker: Tracker, array: Array, day: Day, period: float = 1.0) -> float:
    """The energy the tracker harvests over the day, of what the array could give: stepped
    every `period` seconds while there is light, from 80 % of the open-circuit voltage at first
    light. Not a number on a day with no light. Worked out once for what it rests on."""
    light = (day.time, day.irradiance, day.t_cell)
    key = hashlib.sha1(pickle.dumps((tracker, array, light, period)), usedforsecurity=False).hexdigest()
    with _tracked_lock:
        found = _TRACKED.get(key)
    if found is None:
        found = _tracked(tracker, array, day, period)
        with _tracked_lock:
            while len(_TRACKED) >= _MOST_TRACKED:
                _TRACKED.pop(next(iter(_TRACKED)))
            _TRACKED[key] = found
    return found


def _tracked(tracker: Tracker, array: Array, day: Day, period: float) -> float:
    time = np.arange(day.time[0], day.time[-1], period)
    irradiance, t_cell = np.interp(time, day.time, day.irradiance), np.interp(time, day.time, day.t_cell)
    lit = irradiance > 0.0
    if not lit.any():
        return math.nan
    irradiance, t_cell = irradiance[lit], t_cell[lit]
    start = START_SHARE * array.v_oc(float(irradiance[0]), float(t_cell[0]))
    _, power = track(tracker, array, (irradiance, t_cell), start)
    return float(power.sum() / array.power_available(irradiance, t_cell).sum())
