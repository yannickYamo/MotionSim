"""An inverter leg's duty cycle and current over one fundamental period."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np


class Pwm(str, Enum):
    """How the three phase references are shifted together (the zero-sequence signal)."""

    sine = "sine"  # none
    third_harmonic = "third-harmonic"  # one sixth third-harmonic injection
    space_vector = "space-vector"  # centred: equal to conventional space-vector PWM
    discontinuous = "discontinuous"  # each leg held for 60 degrees around its voltage peaks
    discontinuous_high = "discontinuous-high"  # one leg always held to the positive rail
    discontinuous_low = "discontinuous-low"  # one leg always held to the negative rail

    @property
    def max_modulation_index(self) -> float:
        return 1.0 if self is Pwm.sine else 2 / np.sqrt(3)

    @property
    def max_written(self) -> float:
        """The limit as it is written everywhere, to three decimals: 1, or 1.155 for 2/√3."""
        return round(self.max_modulation_index, 3)

    def within_reach(self, m: float) -> float | None:
        """A modulation index the scheme reaches, or None for one past it. One typed as the
        limit is written, 1.155, is a hair past 2/√3 and is taken as the limit itself."""
        if m > self.max_written + 1e-9:
            return None
        return min(m, self.max_modulation_index)


@dataclass(frozen=True)
class PhaseWaveform:
    """One phase over one fundamental period, sampled uniformly.

    duty is the high-side on fraction. Positive current flows out of the leg.
    """

    theta: np.ndarray
    duty: np.ndarray
    current: np.ndarray


def _zero_sequence(pwm: Pwm, m: float, theta: np.ndarray, phases: np.ndarray) -> np.ndarray:
    high, low = phases.max(axis=0), phases.min(axis=0)
    if pwm is Pwm.sine:
        return np.zeros_like(theta)
    if pwm is Pwm.third_harmonic:
        return m / 6 * np.sin(3 * theta)
    if pwm is Pwm.space_vector:
        return -(high + low) / 2
    if pwm is Pwm.discontinuous_high:
        return 1 - high
    if pwm is Pwm.discontinuous_low:
        return -1 - low
    return np.where(np.abs(high) > np.abs(low), 1 - high, -1 - low)


def waveform(
    i_rms: float,
    modulation_index: float,
    power_factor: float,
    n_steps: int,
    pwm: Pwm = Pwm.sine,
) -> PhaseWaveform:
    """Duty cycle and current of phase A with a sinusoidal phase current.

    modulation_index is the peak phase voltage over half the DC-link voltage.
    The current lags the voltage by acos(power_factor).
    """
    theta = 2 * np.pi * (np.arange(n_steps) + 0.5) / n_steps
    phi = np.arccos(np.clip(power_factor, -1.0, 1.0))
    shifts = np.array([0.0, -2 * np.pi / 3, 2 * np.pi / 3])
    phases = modulation_index * np.sin(theta[None, :] + shifts[:, None])
    reference = phases[0] + _zero_sequence(pwm, modulation_index, theta, phases)
    duty = np.clip(0.5 * (1 + reference), 0.0, 1.0)
    current = np.sqrt(2) * i_rms * np.sin(theta - phi)
    return PhaseWaveform(theta=theta, duty=duty, current=current)


@dataclass(frozen=True)
class Role:
    """What one kind of switch position does over a period.

    A power stage is a set of positions, each a switch with its reverse path
    (an antiparallel diode, or the same transistor conducting backwards). In a
    three-phase inverter all six behave alike; in an H-bridge driving a DC
    motor the chopping switch, the freewheeling position and the steering
    switch each do something different.

    Arrays are uniform samples over one period. Fractions are of each PWM
    period.
    """

    name: str
    count: int  # positions in the power stage that behave this way
    current: np.ndarray  # A, magnitude
    d_switch: np.ndarray  # fraction for which the switch carries the current forwards
    d_reverse: np.ndarray  # fraction for which the reverse path carries it
    switch_events: np.ndarray  # 1 where the switch hard-switches the current each PWM period
    reverse_events: np.ndarray  # 1 where the reverse path commutates each PWM period
    # The leg this position belongs to, where the legs of the stage do different work.
    # Left out, every leg is taken to carry an equal part of what these positions lose.
    leg: str | None = None
    # The current at the instants the switch turns on and off, where ripple at the switching
    # frequency makes them differ from the mean: on at the bottom of the ripple, off at the
    # top. Left out, both are the current above.
    current_on: np.ndarray | None = None
    current_off: np.ndarray | None = None
    # The share of the switch's turn-ons that find it at nought volts, its output capacitance
    # already emptied by the current (a soft turn-on, as in a dual active bridge): they lose
    # nothing. Left out, every turn-on is hard.
    soft_on: np.ndarray | None = None
    # The currents the switch turns on and off at, where they are not the ripple's bottom and
    # top (a dual active bridge's turn-on and turn-off, set by the phase shift): used for the
    # switching energies alone. Left out, those are current_on and current_off.
    i_turn_on: np.ndarray | None = None
    i_turn_off: np.ndarray | None = None
    # The share of the switch's turn-offs that the leg's own output capacitance eases: with
    # nothing else to take the current at once (a bridge whose other switch then turns on
    # soft), it goes into that capacitance and the voltage rises only as fast as it charges.
    # Worked out for a part modelled by its charges; a tabulated turn-off energy stays as it is.
    eased_off: np.ndarray | None = None
    # The mean the ripple rides on, the middle of its triangle, where whoever wrote the role
    # knows it: the root mean square and the top alone fit two triangles. Used for the
    # conduction loss. Left out, the middle is taken from those two.
    current_mid: np.ndarray | None = None

    def __eq__(self, other: object) -> bool:
        """Alike where every waveform is alike: arrays do not compare as one truth."""
        if not isinstance(other, Role):
            return NotImplemented
        mine, theirs = vars(self), vars(other)
        return all(
            np.array_equal(mine[k], theirs[k]) if isinstance(mine[k], np.ndarray) else mine[k] == theirs[k]
            for k in mine
        )

    __hash__ = None  # type: ignore[assignment]


def bridge_role(w: PhaseWaveform, count: int = 6, name: str = "inverter bridge") -> Role:
    """The role every position plays under sinusoidal operation.

    Seen from the high side: positive current flows through the switch for the
    duty cycle, negative current through the reverse path for the duty cycle.
    """
    forward = w.current > 0
    backward = w.current < 0
    if not w.current.any():
        # No current at all: the legs switch all the same, and what that costs with nothing
        # flowing (charging the output capacitance) is what it costs as the current vanishes.
        forward = np.arange(w.current.size) < w.current.size / 2
        backward = ~forward
    switching = (w.duty > 0) & (w.duty < 1)
    return Role(
        name=name,
        count=count,
        current=np.abs(w.current),
        d_switch=np.where(forward, w.duty, 0.0),
        d_reverse=np.where(backward, w.duty, 0.0),
        switch_events=(forward & switching).astype(float),
        reverse_events=(backward & switching).astype(float),
    )


def low_side_role(w: PhaseWaveform, count: int, name: str = "low-side position") -> Role:
    """The low side of a leg: it carries current flowing into the leg while the high side is off."""
    inward = w.current < 0
    outward = w.current > 0
    switching = (w.duty > 0) & (w.duty < 1)
    return Role(
        name=name,
        count=count,
        current=np.abs(w.current),
        d_switch=np.where(inward, 1 - w.duty, 0.0),
        d_reverse=np.where(outward, 1 - w.duty, 0.0),
        switch_events=(inward & switching).astype(float),
        reverse_events=(outward & switching).astype(float),
    )


def bridge_roles(w: PhaseWaveform, count: int, pwm: Pwm) -> list[Role]:
    """The roles of a stage of identical legs carrying sinusoidal current.

    Under most schemes the low side of a leg does, half a period later, exactly
    what the high side does, so one role stands for every position. The two
    schemes that clamp a leg to one rail only break that symmetry: the clamped
    side rests near its current peak and the other side never rests. They are
    solved as two roles.
    """
    if pwm in (Pwm.discontinuous_high, Pwm.discontinuous_low):
        return [bridge_role(w, count // 2, "high-side position"), low_side_role(w, count // 2)]
    return [bridge_role(w, count)]
