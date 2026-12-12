"""What the stage's switching does to the DC link and to the motor current.

Within one PWM period the legs are switched in a fixed order. With centred
PWM the leg with the longest on-time turns on first and off last, so the
stage steps through a known sequence of states, and in each state the current
drawn from the link and the voltage across each motor phase are known. From
that sequence come two things a design needs and the averaged loss model does
not give:

- the ripple current the DC-link capacitor has to carry, which is what heats
  it and what its ripple-current rating is for;
- the ripple on the motor current at the switching frequency, which a
  low-inductance motor shows a great deal of.
"""

from __future__ import annotations

import numpy as np

from motionsim.engine.modulation import Role


def legs_of(roles: list[Role]) -> list[tuple[np.ndarray, np.ndarray]] | None:
    """Each leg's high-side on-time and the current flowing out of the leg, over the period.

    None for a stage whose legs cannot be told from its roles (a stepper's two bridges).
    """

    def top(role: Role) -> tuple[np.ndarray, np.ndarray]:
        duty = role.d_switch + role.d_reverse
        return duty, np.where(role.d_reverse > 0, -role.current, role.current)

    named = sorted({r.leg for r in roles if r.leg is not None})
    if named:
        out = []
        for leg in named:
            highs = [r for r in roles if r.leg == leg and "high" in r.name]
            if len(highs) != 1:
                return None
            out.append(top(highs[0]))
        return out
    count = sum(r.count for r in roles) // 2
    if count != 3:
        return None
    high = next((r for r in roles if "high" in r.name), roles[0])
    duty, current = top(high)
    n = duty.size
    return [(np.roll(duty, k * n // 3), np.roll(current, k * n // 3)) for k in range(3)]


def _sequence(legs: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """On-times and currents with the legs put in switching order at every instant: the
    longest on-time first."""
    duty = np.stack([d for d, _ in legs])
    current = np.stack([i for _, i in legs])
    order = np.argsort(-duty, axis=0, kind="stable")
    return np.take_along_axis(duty, order, axis=0), np.take_along_axis(current, order, axis=0), order


def capacitor_ripple(roles: list[Role]) -> tuple[float, float] | None:
    """RMS ripple current in the DC-link capacitor and the mean current drawn from the link,
    in A. The capacitor carries everything except the mean."""
    legs = legs_of(roles)
    if legs is None:
        return None
    duty, current, _ = _sequence(legs)
    # In the state where the first j legs are on, the link gives the sum of their currents.
    drawn = np.cumsum(current, axis=0)
    weight = duty - np.vstack([duty[1:], np.zeros_like(duty[:1])])
    mean = float((weight * drawn).sum(axis=0).mean())
    mean_square = float((weight * drawn**2).sum(axis=0).mean())
    return float(np.sqrt(max(mean_square - mean**2, 0.0))), mean


def phase_ripple(
    roles: list[Role], v_dc: float, f_sw: float, l_phase: float, axes: tuple[float, float, float] | None = None
) -> np.ndarray | None:
    """Peak-to-peak ripple on the current of the first leg at the switching frequency, in A,
    at each instant of the period. l_phase is the inductance of one phase to the star point;
    axes, where a rotor's two axes differ, its d- and q-axis inductances and the angle of the
    stage's voltage from its d axis (see _salient_ripple)."""
    legs = legs_of(roles)
    if legs is None or l_phase <= 0 or f_sw <= 0:
        return None
    if axes is not None and len(legs) == 3:
        return _salient_ripple(legs, v_dc, f_sw, axes)
    duty, _, order = _sequence(legs)
    count = duty.shape[0]
    # Half a PWM period, in order: no leg on, then one more leg at each step, then all on.
    spans = np.vstack([1 - duty[:1], duty[:-1] - duty[1:], duty[-1:]]) / 2
    place = np.argmax(order == 0, axis=0)  # where the first leg sits in the switching order
    reference = legs[0][0] - np.mean([d for d, _ in legs], axis=0)  # what the phase gets on average
    flux = np.zeros_like(reference)
    low = np.zeros_like(reference)
    high = np.zeros_like(reference)
    for state in range(count + 1):
        on = (place < state).astype(float)
        volts = on - state / count  # of v_dc, across the phase to the star point
        flux = flux + (volts - reference) * spans[state]
        low, high = np.minimum(low, flux), np.maximum(high, flux)
    # The second half of the period is the first played backwards, so the current's
    # departure from its mean there is the first half's with the sign turned: the whole
    # swing is twice the largest departure.
    return 2 * np.maximum(high, -low) * v_dc / (l_phase * f_sw)


def _salient_ripple(
    legs: list[tuple[np.ndarray, np.ndarray]], v_dc: float, f_sw: float, axes: tuple[float, float, float]
) -> np.ndarray:
    """The first leg's ripple for a rotor whose axes differ. Each leg's volt-seconds about its
    mean are followed through half a PWM period, as phase_ripple does for one, and the three
    make a vector of flux in the stator's frame. The rotor holds still through a period: turned
    into its frame, the flux gives the current through Ld on one axis and Lq on the other, and
    back in the stator's frame the first phase's current is
    ψα·(cos²θ/Ld + sin²θ/Lq) + ψβ·sinθ·cosθ·(1/Ld − 1/Lq), θ the d axis's angle there: the
    voltage's own angle less its angle from the d axis. With Ld = Lq it is ψα/L, as for one."""
    ld, lq, from_d = axes
    duty, _, order = _sequence(legs)
    count = duty.shape[0]
    spans = np.vstack([1 - duty[:1], duty[:-1] - duty[1:], duty[-1:]]) / 2
    places = [np.argmax(order == j, axis=0) for j in range(3)]
    centre = np.mean([d for d, _ in legs], axis=0)
    reference = [d - centre for d, _ in legs]
    alpha = (2 * reference[0] - reference[1] - reference[2]) / 3
    beta = (reference[1] - reference[2]) / np.sqrt(3)
    theta = np.arctan2(beta, alpha) - from_d
    c, s = np.cos(theta), np.sin(theta)
    along, across = c**2 / ld + s**2 / lq, s * c * (1 / ld - 1 / lq)
    flux = [np.zeros_like(alpha) for _ in range(3)]
    low = np.zeros_like(alpha)
    high = np.zeros_like(alpha)
    for state in range(count + 1):
        for j in range(3):
            flux[j] = flux[j] + ((places[j] < state).astype(float) - state / count - reference[j]) * spans[state]
        f_alpha = (2 * flux[0] - flux[1] - flux[2]) / 3
        f_beta = (flux[1] - flux[2]) / np.sqrt(3)
        current = f_alpha * along + f_beta * across
        low, high = np.minimum(low, current), np.maximum(high, current)
    return 2 * np.maximum(high, -low) * v_dc / f_sw


def states_capacitor(states: list[tuple[float, float, float]]) -> tuple[float, float]:
    """capacitor_ripple for a stage given as its states over one PWM period."""
    mean = sum(share * drawn for share, drawn, _ in states)
    mean_square = sum(share * drawn**2 for share, drawn, _ in states)
    return float(np.sqrt(max(mean_square - mean**2, 0.0))), float(mean)


def states_ripple(states: list[tuple[float, float, float]], v_dc: float, f_sw: float, l_winding: float) -> float:
    """Peak-to-peak ripple on the winding current, in A, for a stage given as its states
    over one PWM period. l_winding is the inductance the states' voltage is across."""
    mean = sum(share * volts for share, _, volts in states)
    flux = low = high = 0.0
    for share, _, volts in states:
        flux += (volts - mean) * share
        low, high = min(low, flux), max(high, flux)
    return (high - low) * v_dc / (l_winding * f_sw)
