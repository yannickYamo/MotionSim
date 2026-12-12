"""The controller a design runs on: the made-up one proposed, a family of the library
(mcu_library.py), or the user's own figures; and the control step's time on it.

The made-up controller is the chip the step is measured on (verdict_chip.py: a Cortex-M4F at
170 MHz, its instructions counted on the emulated core). On it the step's time is a measurement,
and nothing here changes what the verdict says of it. On any other controller the time is
scaled from the same count, by the clock and by the core: how many cycles the core is reckoned
to take for the work one instruction of the measured core does (CORES). That reckoning is ours,
from what such cores are publicly known to do, so the time on them is an ESTIMATE: it is always
said as one, with its band (`margin`), and where the band reaches across the share of the period
a step may take, no fit or misfit is said, only "estimated, check on the chip".

Without an FPU the law runs in software floating point (the port keeps the law as it was proved
and writes only its boundary in integer arithmetic, codegen/port.py), which is what `soft`
reckons; the design's implication is said: fixed point, or a slower rate.

A controller as a request carries it: absent or {"family": "made_up"} is the made-up one (today's
answer exactly); {"family": "<id>"} a family of the library; {"family": "own", "own": {...}} the
user's figures (`core`, `clock_mhz`, `fpu`, and where known `pwm_ns`, `adc_bits`, `adc_msps`,
`name`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from motionsim.control.mcu_library import BY_ID, MADE, MADE_UP, MADE_UP_FAST, OWN, Family
from motionsim.errors import Refusal

MEASURED_CORE, MEASURED_MHZ = "m4", 170.0  # verdict_chip.CLOCK_HZ's chip


@dataclass(frozen=True)
class Core:
    """A class of core, as the step's time is scaled to it. `hard`: cycles it is reckoned to take
    for one instruction of the measured core's step, with a single-precision FPU (None where the
    class has none); `soft`: the same with the law in software floating point; `base`: the same
    for integer work alone (the measured core's software double runs on it); `margin`: the
    estimate's band, the time lying within its value divided and multiplied by 1 + margin."""

    id: str
    said: str
    hard: float | None
    soft: float
    base: float
    margin: float


CORES: dict[str, Core] = {
    c.id: c
    for c in (
        Core("m4", "Arm Cortex-M4", 1.0, 8.0, 1.0, 0.2),
        Core("m33", "Arm Cortex-M33", 1.05, 8.0, 1.05, 0.3),
        Core("m7", "Arm Cortex-M7", 0.65, 6.0, 0.65, 0.35),
        Core("m0p", "Arm Cortex-M0 / M0+", None, 14.0, 1.8, 0.5),
        Core("rv32", "32-bit RISC-V", 1.1, 9.0, 1.1, 0.5),
        Core("lx7", "Xtensa LX7", 1.4, 9.0, 1.2, 0.45),
        Core("c28", "C28x control DSP", 1.1, 10.0, 1.3, 0.45),
        Core("dsc16", "16-bit DSC", None, 25.0, 4.0, 0.6),
        Core("avr8", "8-bit AVR", None, 90.0, 12.0, 0.6),
    )
}
FPUS = ("single", "double", "none")
MOST_MHZ = 5000.0


@dataclass(frozen=True)
class Chip:
    """The controller as the step is judged on it."""

    id: str  # a family's id, or "own"
    name: str
    core: str
    fpu: str
    clock_mhz: float
    pwm_ns: float
    adc_bits: int | None
    adc_msps: float | None
    family: Family | None  # the library's entry, None for the user's own figures

    @property
    def measured(self) -> bool:
        """Whether the step was measured on this very controller: the made-up one's core at its clock."""
        return self.core == MEASURED_CORE and self.fpu == "single" and self.clock_mhz == MEASURED_MHZ

    def factor(self) -> float:
        """Cycles a measured instruction is reckoned to take on this chip, its law in single precision."""
        core = CORES[self.core]
        return core.hard if (core.hard is not None and self.fpu != "none") else core.soft

    def on(self) -> str:
        """The chip in words, as a finding names it."""
        return f"{self.name} ({CORES[self.core].said}, {_mhz(self.clock_mhz)} MHz, {_fpu(self.fpu)})"


def _mhz(x: float) -> str:
    return f"{x:.4g}"


def _fpu(fpu: str) -> str:
    return "no FPU" if fpu == "none" else f"{fpu}-precision FPU"


def _of_family(f: Family) -> Chip:
    return Chip(f.id, f.name, f.core, f.fpu, f.clock_mhz, f.step_ns(), f.adc_bits, f.adc_msps, f)


def _figure(own: dict, key: str, low: float, high: float, required: bool) -> float | None:
    value = own.get(key)
    if value is None or value == "":
        if required:
            raise Refusal(f"the controller's {key} is not given", f"give {key}", f"controller.own.{key}")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Refusal(f"the controller's {key} is not a number", f"give {key} as a number", f"controller.own.{key}")
    if not low <= value <= high:
        raise Refusal(
            f"the controller's {key} of {value:g} is outside {low:g} to {high:g}",
            f"give {key} between {low:g} and {high:g}",
            f"controller.own.{key}",
        )
    return float(value)


def _own(own: object) -> Chip:
    """The user's own figures, held to what a controller can be."""
    if not isinstance(own, dict):
        raise Refusal("the controller's own figures are not given", "give core, clock_mhz and fpu", "controller.own")
    core, fpu = own.get("core"), own.get("fpu", "single")
    if core not in CORES:
        raise Refusal(
            f"the controller's core {str(core)[:40]!r} is not one this tool scales to",
            f"give core as one of {', '.join(CORES)}",
            "controller.own.core",
        )
    if fpu not in FPUS:
        raise Refusal("the controller's FPU is not single, double or none", "give fpu: single, double or none", "fpu")
    clock = _figure(own, "clock_mhz", 1.0, MOST_MHZ, True) or MEASURED_MHZ
    pwm_ns = _figure(own, "pwm_ns", 0.001, 1000.0, False) or 1000.0 / clock
    bits = _figure(own, "adc_bits", 6, 24, False)
    msps = _figure(own, "adc_msps", 0.001, 1000.0, False)
    name = " ".join("".join(c for c in str(own.get("name") or "") if c.isprintable()).split())[:64]
    fpu = "none" if CORES[str(core)].hard is None else str(fpu)
    return Chip(
        OWN, name or "Your controller", str(core), fpu, clock, pwm_ns, None if bits is None else int(bits), msps, None
    )


def resolved(controller: object) -> Chip:
    """The controller a request carries, held to the library and to what a controller can be:
    the made-up one where none is carried."""
    if controller is None:
        return _of_family(BY_ID[MADE_UP])
    if not isinstance(controller, dict):
        raise Refusal("the controller is not a set of names and values", 'give {"family": "<id>"}', "controller")
    family = controller.get("family", MADE_UP)
    if family == OWN:
        return _own(controller.get("own"))
    if not isinstance(family, str) or family not in BY_ID:
        raise Refusal(
            f"there is no controller family called {str(family)[:40]!r}",
            f"one of {', '.join(BY_ID)}, or own",
            "controller.family",
        )
    return _of_family(BY_ID[family])


PROPOSED_SHARE = 0.6  # of its period a proposed design's step takes at most: margin under the judged share


def kept(controller: object) -> bool:
    """Whether a request keeps the made-up controller proposed for its design: none carried, or the made-up one."""
    return controller is None or (isinstance(controller, dict) and controller.get("family", MADE_UP) in MADE)


def proposed(worst: float | None, period: float | None) -> Chip:
    """The made-up controller a design is proposed with: the measured class, where its step of `worst`
    measured instructions takes at most PROPOSED_SHARE of the period; else its faster class."""
    if worst and period and worst / (MEASURED_MHZ * 1e6) > PROPOSED_SHARE * period:
        return _of_family(BY_ID[MADE_UP_FAST])
    return _of_family(BY_ID[MADE_UP])


def carried(controller: object) -> dict | None:
    """The controller as a run's quality carries it to the verdict: None for the made-up one (so
    that its verdict is today's, to the word), else its family, and the user's figures held."""
    chip = resolved(controller)
    if chip.id == MADE_UP:
        return None
    if chip.id != OWN:
        return {"family": chip.id}
    own = {"name": chip.name, "core": chip.core, "fpu": chip.fpu, "clock_mhz": chip.clock_mhz, "pwm_ns": chip.pwm_ns}
    own |= {k: v for k, v in (("adc_bits", chip.adc_bits), ("adc_msps", chip.adc_msps)) if v is not None}
    return {"family": OWN, "own": own}


@dataclass(frozen=True)
class Estimate:
    """The step's time on a chip: its value and band in seconds, and whether it was measured."""

    least: float
    low: float
    high: float
    measured: bool


def step_time(instructions: float, chip: Chip, rate: float | None = None) -> Estimate:
    """s, the step of so many measured instructions on a chip: on the measured chip one a cycle
    at its clock; on another scaled by its core (`rate` cycles an instruction, else the chip's
    own for a single-precision law) and clock, with the band of its estimate."""
    if chip.measured and rate is None:
        least = instructions / (MEASURED_MHZ * 1e6)
        return Estimate(least, least, least, True)
    least = instructions * (chip.factor() if rate is None else rate) / (chip.clock_mhz * 1e6)
    m = CORES[chip.core].margin
    return Estimate(least, least / (1.0 + m), least * (1.0 + m), False)


DOUBLE_ON_FPU = 1.2  # a double-precision FPU's step against its single's: its divide and square root are slower


def double_time(parted: dict, float_worst: float, chip: Chip) -> Estimate:
    """s, the law built in double on a chip other than the measured one. The measured double
    build is the measured core's software double, integer work: on a core with a double FPU the
    same law is reckoned at the float step's count, a little slower; on any other, the software
    double's count at the core's integer rate."""
    core = CORES[chip.core]
    if chip.fpu == "double" and core.hard is not None:
        return step_time(float_worst * DOUBLE_ON_FPU, chip, core.hard)
    return step_time(parted["double_worst"], chip, core.base)


def judged_share(e: Estimate, period: float, share: float) -> str:
    """How a step's time stands against the share of its period it may take: "fits" or "does not
    fit" where measured, or where the whole band is on one side; "close" where an estimate's band
    reaches across it."""
    if e.measured:
        return "fits" if e.least <= share * period else "does not fit"
    if e.high <= share * period:
        return "fits"
    if e.low > share * period:
        return "does not fit"
    return "close"


def pwm_bits(chip: Chip, f_sw: float) -> float:
    """The PWM's resolution at a switching frequency, in bits: a centre-aligned carrier counts up
    and down, so one period holds 1 / (2 f_sw) of the timer's finest step."""
    return math.log2(1.0 / (2.0 * f_sw * chip.pwm_ns * 1e-9))
