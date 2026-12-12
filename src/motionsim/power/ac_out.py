"""An inverter that makes its own AC, three-phase, for loads that are not its own motor: the
output of a battery power unit or a generator's replacement.

Worked out steady, over one period of the output, at a load's power and power factor: the
LC filter that smooths its output, the voltage and current its legs make behind that filter,
the bus voltage that takes, and each switch position's loss and junction temperature from the
same engine as a motor's inverter.

What is taken, and said in the result:
- the loads are balanced: a neutral's current and the voltage it unbalances are not counted;
- the filter's inductors are built for the rated output (`Built`, or a tenth over the load
  asked) on the usual cores and materials by their class figures, carrying their largest ripple
  all through the line's period, which errs on the lossy side; what its capacitors lose is not
  counted. The filter is sized for a ripple and a resonance well under
  the switching frequency where it is not given;
- the output voltage is held at its value by the control: how it holds it through a step or
  a motor's start is the control lab's (control/power_loops).
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from motionsim.device.schema import Device
from motionsim.engine.modulation import Pwm
from motionsim.engine.point import OperatingPoint, Result
from motionsim.engine.solver import solve as solve_inverter
from motionsim.errors import Refusal
from motionsim.package.materials import family
from motionsim.power import passives
from motionsim.power.magnetics import inductors
from motionsim.power.passives import Built, Wound
from motionsim.power.solved import fingerprint, remembered

if TYPE_CHECKING:
    from motionsim.power.three_level import ThreeLevel

# The filter inductor holds the current's ripple to this share of the rated peak, at its
# worst; its capacitor puts the filter's resonance at this share of the switching frequency.
RIPPLE = 0.25
RESONANCE = 0.1
# The bus is held this far over the least the output needs, for the control to have room.
ROOM = 1.05
PWM = Pwm.space_vector
# Left out of the asking, the filter's inductors are built for this much over the load asked.
BUILT_OVER = 1.1


def default_frequency(device: Device) -> float:
    """What such a stage is usually switched at, Hz."""
    return 10e3 if family(device.technology) == "igbt" else 20e3


@dataclass(frozen=True)
class Output:
    """v_ll is what a meter reads between two lines, V rms."""

    v_ll: float
    f: float = 60.0

    def __post_init__(self) -> None:
        if not (math.isfinite(self.v_ll) and 50.0 <= self.v_ll <= 1000.0):
            raise Refusal(f"an AC output lies between 50 and 1000 V line to line, and {self.v_ll:g} V was given")
        if self.f not in (50.0, 60.0) and not (math.isfinite(self.f) and 16.0 <= self.f <= 400.0):
            raise Refusal(f"an AC output's frequency lies between 16 and 400 Hz, and {self.f:g} Hz was given")

    @property
    def v_phase(self) -> float:
        return self.v_ll / math.sqrt(3)


@dataclass(frozen=True)
class Filter:
    henry: float  # each phase
    farad: float  # each phase, line to neutral
    sized: bool


def sized_filter(output: Output, rated_va: float, v_bus: float, f_sw: float) -> Filter:
    """The LC filter for an output of rated_va: an inductor that holds the ripple to RIPPLE of
    the rated peak (sized at a single leg's worst ripple, a bus over eight inductances and
    switching periods; a three-phase leg's worst is a bus over twelve, so the inductor carries
    half again as margin), and the capacitor that puts the resonance at RESONANCE of f_sw."""
    i_peak = math.sqrt(2) * rated_va / (3 * output.v_phase)
    henry = v_bus / (8 * f_sw * RIPPLE * max(i_peak, 1e-9))
    farad = 1 / ((2 * math.pi * RESONANCE * f_sw) ** 2 * henry)
    return Filter(henry, farad, True)


@dataclass(frozen=True)
class AcOut:
    output: Output
    p_load: float  # W into the loads; negative where they give power back
    q_load: float  # var, positive lagging
    v_bus: float
    v_bus_least: float  # V, the least bus that makes this output with the filter
    filter: Filter
    i_rms: float  # A, each leg
    power_factor: float  # at the legs, behind the filter
    modulation_index: float
    stage: Result
    op: OperatingPoint
    notes: list[str] = field(default_factory=list)
    wound: list[Wound] = field(default_factory=list)  # the filter's inductors, at this load
    # On three-level legs, the stage as solved: each kind of part with its conditions and result,
    # each kind of position, the neutral current. `stage` is then all of it in one: its loss the
    # stage's, its temperatures the hottest part's, its roles every part's.
    levels: ThreeLevel | None = None

    @property
    def p_wound(self) -> float:
        return sum(w.loss for w in self.wound)

    @property
    def p_loss(self) -> float:
        return self.stage.p_inverter + self.p_wound

    @property
    def p_in(self) -> float:
        """W drawn from the bus: the loads', the switches' and the filter's (given back, less what is lost)."""
        return self.p_load + self.p_loss

    @property
    def efficiency(self) -> float:
        if self.p_load >= 0:
            return self.p_load / self.p_in if self.p_in > 0 else 1.0
        return -self.p_in / -self.p_load if self.p_load < 0 else 1.0


def behind_filter(output: Output, p: float, q: float, flt: Filter) -> tuple[complex, complex]:
    """The legs' phase voltage and current (peak phasors, the output's voltage on the real
    axis) that put p and q into the loads through the filter."""
    w = 2 * math.pi * output.f
    v = math.sqrt(2) * output.v_phase
    i_load = (p - 1j * q) / (3 * output.v_phase) * math.sqrt(2)  # conj(S)/conj(V): lagging q, lagging current
    i_leg = i_load + 1j * w * flt.farad * v
    return v + 1j * w * flt.henry * i_leg, i_leg


def least_bus(output: Output, p: float, q: float, flt: Filter) -> float:
    """The least bus voltage the legs make this output from, V (space-vector modulation)."""
    u, _ = behind_filter(output, p, q, flt)
    return 2 * abs(u) / PWM.max_modulation_index


@dataclass(frozen=True)
class AcOutOp:
    """What the AC output is asked: p_load W at a power factor (lagging; a load that gives power
    back is a negative p_load), from a part in conditions op. rated_va sizes the filter where
    none is given (left out: this load's VA). v_bus is the bus it runs from; left out, the least
    that makes the output, with room. The cache knows it by `key()`, the part by its content."""

    device: Device
    output: Output
    p_load: float
    op: OperatingPoint
    power_factor: float = 1.0
    v_bus: float | None = None
    rated_va: float | None = None
    f_sw: float | None = None
    filt: Filter | None = None
    built: Built | None = None  # what the filter's inductors are built for: its power is the output's VA

    def key(self) -> tuple:
        return (
            fingerprint(self.device), self.output, self.p_load, self.op, self.power_factor, self.v_bus,
            self.rated_va, self.f_sw, self.filt, self.built,
        )  # fmt: skip


def filter_inductors(built: Built, output: Output, flt: Filter, run: tuple[float, float, float]) -> Wound:
    """The filter's three inductors, built for the VA the output holds for good and judged on
    the current a leg carries now. `run` is the bus, V, the switching frequency, Hz, and that
    current, A rms. The ripple is a three-phase leg's largest, a bus over six inductances and
    switching periods peak to peak, taken all through the line's period."""
    v_bus, f_sw, i_now = run

    def duty(i_rms: float, room: float, t_air: float, bus: float = v_bus) -> inductors.Duty:
        peak = math.sqrt(2) * i_rms
        ripple = bus / (6 * f_sw * flt.henry)
        return inductors.Duty(
            flt.henry, room * peak + ripple / 2, math.sqrt(i_rms**2 + ripple**2 / 12), ripple, f_sw, t_air,
            moving_air=built.moving_air, slow=(output.f, peak),
        )  # fmt: skip

    # Built on the bus it is built for (left out: this one), whatever the bus is now.
    made_for = duty(built.power / (3 * output.v_phase), built.room, built.t_air, built.v_a or v_bus)
    return passives.an_inductor(made_for, duty(i_now, 1.0, built.air_now.t), 3, ("filter_inductor", "filter inductors"))


@remembered
def solve(at: AcOutOp) -> AcOut:
    """The stage as asked (AcOutOp): the inverter's loss and temperatures behind its filter."""
    device, output, p_load, op, power_factor = at.device, at.output, at.p_load, at.op, at.power_factor
    v_bus, rated_va, f_sw = at.v_bus, at.rated_va, at.f_sw
    if not math.isfinite(p_load):
        raise Refusal("the AC output is worked out for a power its loads take, and that is not one")
    if not 0.05 <= power_factor <= 1.0:
        raise Refusal(f"a load's power factor lies between 0.05 and 1, and {power_factor:g} was given")
    q_load = abs(p_load) * math.tan(math.acos(power_factor))
    s = math.hypot(p_load, q_load)
    rated_va = s if rated_va is None else rated_va
    f_sw = default_frequency(device) if f_sw is None else f_sw
    flt = at.filt or sized_filter(output, max(rated_va, 1.0), v_bus or 1.5 * math.sqrt(2) * output.v_ll, f_sw)
    least = least_bus(output, p_load, q_load, flt)
    v_bus = ROOM * least if v_bus is None else v_bus
    if v_bus < least * (1 - 1e-9):
        raise Refusal(
            f"a bus of {v_bus:.0f} V makes at most {output.v_ll * v_bus / least:.0f} V line to line at this load, and "
            f"{output.v_ll:g} V needs {least:.0f} V: a boost stage between the battery and the inverter holds the bus "
            f"there, or a transformer after it",
            "a DC-DC stage holding the bus, or a lower output voltage",
            "v_bus",
        )
    u, i = behind_filter(output, p_load, q_load, flt)
    i_rms = abs(i) / math.sqrt(2)
    # The legs' power factor, with the sign of their real power: negative, power comes back.
    angle = cmath.phase(u) - cmath.phase(i)
    pf = math.cos(angle)
    m = 2 * abs(u) / v_bus
    where = replace(
        op, v_dc=v_bus, i_rms=max(i_rms, 1e-6), modulation_index=m, power_factor=pf, f_sw=f_sw, f_out=output.f,
        pwm=PWM,
    )  # fmt: skip
    stage = solve_inverter(device, where)
    built = at.built or Built(BUILT_OVER * max(rated_va, 1.0))
    coils = filter_inductors(built, output, flt, (v_bus, f_sw, i_rms))
    notes = [
        "The loads are taken as balanced: a neutral's current is not counted.",
        "The filter's inductors carry their largest ripple all through the line's period, which errs on the "
        "lossy side; what its capacitors lose is not counted.",
    ]
    if flt.sized:
        notes.append(
            f"The filter is sized for this output: {flt.henry * 1e6:.3g} µH and {flt.farad * 1e6:.3g} µF a phase."
        )
    return AcOut(output, p_load, q_load, v_bus, least, flt, i_rms, pf, m, stage, where, notes, [coils])
