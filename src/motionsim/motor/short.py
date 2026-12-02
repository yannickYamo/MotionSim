"""A permanent-magnet motor shorted on itself: the current through the three lower switches of a
drive whose trip turns them on (an active short circuit), from the instant it begins.

The rotor is taken to hold its speed through the transient, which lasts a few electrical
periods: the inertia of anything a drive turns makes that so, and a speed held is the worst
case, since a slowing rotor drives less. In the rotor's frame, with the winding's flux linkage
as the state,

    dλd/dt = −Rs·id + ωe·λq,    dλq/dt = −Rs·iq − ωe·λd,
    λd = Ld·id + ψ,              λq = Lq·iq,

and where the iron saturates both inductances fall as L0/√(1 + |i|²/i_sat²) (pmsm.saturated),
which still gives the current from the flux in closed form. The current settles at
(−ψ·Lq·ωe², −ψ·ωe·Rs)/(Rs² + ωe²·Ld·Lq), about ψ/Ld at speed; on the way it swings past that by
up to the current the motor carried when the short began, and more.
"""

from __future__ import annotations

import math

import numpy as np

STEPS = 128  # per electrical period
PERIODS = 4  # the peak of the swing comes within the first; the rest shows it is past
ANGLES = 24  # the angles a current of known size is tried at, when its angle is not known


def _currents(flux_d, flux_q, motor) -> tuple[np.ndarray, np.ndarray]:
    """A peak, the current that gives each flux linkage; inf where the saturating iron gives
    no current that reaches it."""
    a_d = (flux_d - motor.flux_linkage) / motor.ld
    a_q = flux_q / motor.lq
    if not motor.i_sat:
        return a_d, a_q
    # |i| = s·a with s = √(1 + |i|²/i_sat²): s = 1/√(1 − a²/i_sat²) while a < i_sat.
    left = 1.0 - (a_d**2 + a_q**2) / motor.i_sat**2
    s = np.where(left > 0, 1.0 / np.sqrt(np.maximum(left, 1e-300)), np.inf)
    return a_d * s, a_q * s


def short_peak(motor, w_e: float, i_d: np.ndarray | float, i_q: np.ndarray | float) -> tuple[float, float]:
    """A peak: the largest current of the short through its first periods, from each of the
    currents (i_d, i_q) it may begin at, and the current it settles at. inf where the iron's
    saturation, as the motor's figures give it, holds no current of the short."""
    i_d, i_q = np.atleast_1d(np.asarray(i_d, dtype=float)), np.atleast_1d(np.asarray(i_q, dtype=float))
    s0 = np.sqrt(1 + (i_d**2 + i_q**2) / motor.i_sat**2) if motor.i_sat else 1.0
    flux = np.array([motor.ld / s0 * i_d + motor.flux_linkage, motor.lq / s0 * i_q])
    w = abs(w_e)
    period = 2 * math.pi / w if w > 0 else math.inf
    tau = max(motor.ld, motor.lq) / motor.rs if motor.rs > 0 else math.inf
    # A slow rotor's current settles within a few of the winding's time constants, a fast one's
    # swing peaks within its first period.
    span = min(PERIODS * period, 5 * tau) if math.isfinite(tau) else PERIODS * period
    if not math.isfinite(span):
        return 0.0, 0.0
    steps = max(STEPS, int(STEPS * span / period) if math.isfinite(period) else STEPS)
    dt = span / steps

    def slope(x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        d, q = _currents(x[0], x[1], motor)
        if not (np.all(np.isfinite(d)) and np.all(np.isfinite(q))):
            raise _PastTheIron
        return np.array([-motor.rs * d + w * x[1], -motor.rs * q - w * x[0]]), d, q

    top = float(np.max(np.hypot(i_d, i_q)))
    try:
        for _ in range(steps):
            k1, d, q = slope(flux)
            top = max(top, float(np.max(np.hypot(d, q))))
            k2 = slope(flux + dt / 2 * k1)[0]
            k3 = slope(flux + dt / 2 * k2)[0]
            k4 = slope(flux + dt * k3)[0]
            flux = flux + dt / 6 * (k1 + 2 * k2 + 2 * k3 + k4)
        _, d, q = slope(flux)
    except _PastTheIron:
        return math.inf, math.inf
    top = max(top, float(np.max(np.hypot(d, q))))
    return top, settled(motor, w)


class _PastTheIron(ArithmeticError):
    """The flux of the short is past what the saturating iron holds: no current reaches it."""


def settled(motor, w_e: float) -> float:
    """A peak, the current a short settles at, with the inductances unsaturated: the steady
    solution of the equations above."""
    w, rs, ld, lq, psi = abs(w_e), motor.rs, motor.ld, motor.lq, motor.flux_linkage
    den = rs**2 + w**2 * ld * lq
    if den <= 0:
        return 0.0
    return math.hypot(-psi * lq * w**2 / den, -psi * w * rs / den)


def from_size(size: float) -> tuple[np.ndarray, np.ndarray]:
    """A current of a known peak at each angle round the rotor's frame, nought among them."""
    angles = np.linspace(0, 2 * math.pi, ANGLES, endpoint=False)
    return np.append(size * np.cos(angles), 0.0), np.append(size * np.sin(angles), 0.0)
