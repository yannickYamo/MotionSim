"""What a motor at one speed and torque asks of its power stage."""

from __future__ import annotations

from dataclasses import dataclass, field

from motionsim.engine.modulation import Role
from motionsim.engine.notes import Code


class Unreachable(ValueError):
    """The motor cannot run at this point from this DC voltage.

    code says which limit stops it (one of the reach codes), for whoever has to say what
    to change: the words are for the reader and may be reworded at any time.
    """

    def __init__(self, reason: str, code: Code) -> None:
        super().__init__(reason)
        self.code = code


@dataclass(frozen=True)
class Stage:
    roles: list[Role]
    period: float  # s, the time the role waveforms span
    p_electrical: float  # W delivered to the motor terminals
    p_shaft: float  # W
    p_motor_loss: float  # W of winding loss
    summary: list[tuple[str, float, str]]  # label, value, unit: what the motor asked for
    notes: list[str] = field(default_factory=list)
    # Inductance of one phase to the star point, H, where the motor's figures give it: what
    # sets the current ripple at the switching frequency.
    l_phase: float | None = None
    # A rotor whose two axes differ (buried magnets, reluctance): its d- and q-axis inductances,
    # H, and the angle of the stage's voltage from the d axis, rad. The ripple then follows the
    # inductance each phase sees as the rotor turns, which l_phase, their mean, does not.
    axes: tuple[float, float, float] | None = None
    stalled: bool = False  # the rotor is not turning: the period spans rotor positions, not time
    # Where the stage does not switch as legs with centred on-times do (two phases of a
    # block-commutated motor, an H-bridge driven bipolar): what it does over one PWM period,
    # as (share of the period, current drawn from the link in A, voltage across the winding
    # as a share of the DC voltage). The winding here is the two phases in series, twice l_phase.
    states: list[tuple[float, float, float]] | None = None

    @property
    def i_peak(self) -> float:
        return float(max(r.current.max() for r in self.roles))
