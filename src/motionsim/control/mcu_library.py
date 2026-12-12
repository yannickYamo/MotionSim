"""The controller's context library: the made-up controller a design is proposed with, and the
microcontroller families most used in motor drives and in general products, each with what it
means for a design here.

Each family says its core, its floating-point unit, its clock, its PWM timers and whether they
insert the dead time, its converters and how they are started from the PWM, the schemes it can
run, the toolchain that builds for it and what the C export targets on it. The facts are the
families' public ones, written here in our own words; a part of a family can differ (a slower
clock, fewer converters). The twelve families the port is written for are taken from its
curated profiles (codegen/chips.py), so that the two never disagree; the others are written
here. The control step's time on each is scaled from the step measured on the made-up
controller (mcu.py): an estimate, said as one.
"""

from __future__ import annotations

from dataclasses import dataclass

from motionsim.control.codegen.chips import BY_ID as PROFILES

MADE_UP = "made_up"
# The made-up controller's faster class, proposed where the measured class's step leaves no margin
# in its period (mcu.proposed): its step is scaled from the measured one, an estimate said as one.
MADE_UP_FAST = "made_up_fast"
MADE = (MADE_UP, MADE_UP_FAST)
OWN = "own"


@dataclass(frozen=True)
class Family:
    id: str
    name: str
    core: str  # the core's class, a key of mcu.CORES: what the step's time is scaled by
    core_said: str
    fpu: str  # "single", "double" or "none"
    clock_mhz: float
    pwm: str
    dead_time: bool  # the PWM timer inserts the dead time itself
    adc: str
    adc_bits: int
    adc_msps: float
    adc_sync: str  # how a conversion is started at the PWM's chosen instant
    runs: str  # the schemes it can run here, in words
    toolchain: str
    target: str  # the C export's target: a chips.py entry the port is written for, or "" for the law alone
    rate_khz: tuple[float, float]  # the control rate a drive on it usually runs at
    implication: str  # what it means for a design here, in one line
    pwm_ns: float = 0.0  # the PWM's finest step, where it is finer than one clock (a high-resolution timer)

    def step_ns(self) -> float:
        """ns, the PWM's finest step: its high-resolution timer's, else one clock of the core."""
        return self.pwm_ns or 1000.0 / self.clock_mhz


def _curated(pid: str, **rest) -> Family:
    """A family the port is written for: its core, FPU, clock, converters, timers, toolchain and
    control rate as the port's own profile has them."""
    p = PROFILES[pid]
    return Family(
        id=pid, name=p.name, core_said=p.core, fpu=p.fpu, clock_mhz=p.clock_mhz, pwm=p.pwm, adc=p.adc,
        toolchain=p.compiler + ("" if p.toolchain else " (source only here)"), target=pid,
        rate_khz=p.rate_khz, **rest,
    )  # fmt: skip


SURFACE_FOC = "field-oriented control with a sensor or sensorless, with a speed loop"
FIXED = "the law in fixed point or software floating point: no FPU"

FAMILIES: tuple[Family, ...] = (
    Family(
        id=MADE_UP,
        name="Made-up controller",
        core="m4",
        core_said="32-bit Arm Cortex-M4 class with a single-precision FPU",
        fpu="single",
        clock_mhz=170,
        dead_time=True,
        pwm="two advanced timers, three complementary pairs each, centre-aligned, dead time and a break input in hardware",
        adc="three 12-bit converters at 4 Msps, two phase currents and the link voltage sampled together",
        adc_bits=12,
        adc_msps=4.0,
        adc_sync="conversions started by the PWM timer at the carrier's peak",
        runs=f"every scheme of the lab: {SURFACE_FOC}, six-step, direct control",
        toolchain="arm-none-eabi-gcc",
        target="stm32g4",
        rate_khz=(10, 40),
        implication="the control step is measured on it: the CPU load is a measurement, not an estimate",
    ),
    Family(
        id=MADE_UP_FAST,
        name="Made-up controller, fast class",
        core="m7",
        core_said="32-bit Arm Cortex-M7 class with a double-precision FPU and caches",
        fpu="double",
        clock_mhz=600,
        dead_time=True,
        pwm="two advanced timers, three complementary pairs each, centre-aligned, dead time and a break input in hardware",
        adc="three 16-bit converters at 3.6 Msps, two phase currents and the link voltage sampled together",
        adc_bits=16,
        adc_msps=3.6,
        adc_sync="conversions started by the PWM timer at the carrier's peak",
        runs=f"every scheme of the lab: {SURFACE_FOC}, six-step, direct control",
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(10, 80),
        implication="proposed where the measured class's step leaves no margin: the CPU load is an estimate, check on "
        "the chip",
    ),
    _curated(
        "stm32g4",
        core="m4",
        dead_time=True,
        adc_bits=12,
        adc_msps=4.0,
        pwm_ns=0.184,
        adc_sync="injected conversions started by the advanced timer",
        runs=f"every scheme of the lab: {SURFACE_FOC}",
        implication="the made-up controller's class: its maths accelerators take the trigonometry off the core",
    ),
    _curated(
        "stm32f4",
        core="m4",
        dead_time=True,
        adc_bits=12,
        adc_msps=2.4,
        adc_sync="injected group started by the advanced timer",
        runs=SURFACE_FOC,
        implication="the made-up controller's core at a little more clock; slower converters, no maths accelerator",
    ),
    Family(
        id="stm32h7",
        name="STM32H7",
        core="m7",
        core_said="Arm Cortex-M7 with a double-precision FPU and caches",
        fpu="double",
        clock_mhz=480,
        dead_time=True,
        pwm_ns=0.184,
        pwm="advanced timers with dead time and break inputs; a high-resolution timer on some parts",
        adc="three 16-bit converters at up to 3.6 Msps",
        adc_bits=16,
        adc_msps=3.6,
        adc_sync="injected conversions started by the advanced timer",
        runs=f"every scheme, double precision included: {SURFACE_FOC}",
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(20, 100),
        implication="room for the law in double precision and a fast loop; the caches make the step's time vary: place the law in tightly coupled memory",
    ),
    Family(
        id="stm32g0",
        name="STM32G0 / F0",
        core="m0p",
        core_said="Arm Cortex-M0+, no FPU",
        fpu="none",
        clock_mhz=64,
        dead_time=True,
        pwm="one advanced timer with complementary outputs and dead time",
        adc="one 12-bit converter at up to 2.5 Msps",
        adc_bits=12,
        adc_msps=2.5,
        adc_sync="a conversion started by the timer's trigger output",
        runs="six-step, or sensored field-oriented control at a low rate",
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(5, 16),
        implication=FIXED,
    ),
    _curated(
        "c2000-f28004x",
        core="c28",
        dead_time=True,
        adc_bits=12,
        adc_msps=3.45,
        pwm_ns=0.150,
        adc_sync="start-of-conversion pulses from the PWM modules",
        runs=f"every scheme of the lab: {SURFACE_FOC}",
        implication="a control DSP: the trigonometry unit and the control co-processor take the law off the main core",
    ),
    _curated(
        "c2000-f2837x",
        core="c28",
        dead_time=True,
        adc_bits=16,
        adc_msps=1.1,
        pwm_ns=0.150,
        adc_sync="start-of-conversion pulses from the PWM modules",
        runs=f"every scheme, two drives on one chip: {SURFACE_FOC}",
        implication="two cores and two co-processors: room for a second drive or the front end's control beside it",
    ),
    _curated(
        "dspic33ck",
        core="dsc16",
        dead_time=True,
        adc_bits=12,
        adc_msps=3.5,
        pwm_ns=0.250,
        adc_sync="conversions started by a PWM generator's trigger",
        runs="field-oriented control in fixed point (Q15)",
        implication=f"{FIXED}; its DSP engine does fixed-point multiply-accumulate in one cycle",
    ),
    _curated(
        "mcx-a",
        core="m33",
        dead_time=True,
        adc_bits=16,
        adc_msps=3.2,
        adc_sync="the PWM's trigger routed to the converter through the input multiplexer",
        runs="six-step, or field-oriented control in fixed point at a low rate",
        implication=FIXED,
    ),
    _curated(
        "mcx-n",
        core="m33",
        dead_time=True,
        adc_bits=16,
        adc_msps=3.2,
        adc_sync="the PWM's trigger routed to the converters through the input multiplexer",
        runs=SURFACE_FOC,
        implication="a second core for the application beside the drive",
    ),
    _curated(
        "imxrt1170",
        core="m7",
        dead_time=True,
        adc_bits=12,
        adc_msps=2.0,
        adc_sync="the PWM's trigger through the crossbar to the converters' sequencer",
        runs=f"every scheme, double precision included, several drives: {SURFACE_FOC}",
        implication="far more core than one drive needs: several axes, or the law in double precision, with time to spare",
    ),
    _curated(
        "same70",
        core="m7",
        dead_time=True,
        adc_bits=12,
        adc_msps=2.0,
        adc_sync="the PWM's event lines start the analog front ends",
        runs=f"every scheme, double precision included: {SURFACE_FOC}",
        implication="room for the law in double precision; caches: keep the law in tightly coupled memory",
    ),
    Family(
        id="same5x",
        name="SAM E5x",
        core="m4",
        core_said="Arm Cortex-M4 with a single-precision FPU",
        fpu="single",
        clock_mhz=120,
        dead_time=True,
        pwm="timer/counters for control, with dead-time insertion and fault inputs",
        adc="two 12-bit converters at 1 Msps",
        adc_bits=12,
        adc_msps=1.0,
        adc_sync="the event system starts a conversion from the timer",
        runs=SURFACE_FOC,
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(10, 20),
        implication="the made-up controller's core at a lower clock; its timers' event system ties the converters to the PWM",
    ),
    _curated(
        "ra6t2",
        core="m33",
        dead_time=True,
        adc_bits=16,
        adc_msps=4.0,
        adc_sync="A/D conversion requests from the general PWM timer",
        runs=f"every scheme of the lab: {SURFACE_FOC}",
        implication="its trigonometric unit takes the sine and cosine off the core",
    ),
    _curated(
        "esp32s3",
        core="lx7",
        dead_time=True,
        adc_bits=12,
        adc_msps=0.1,
        adc_sync="no start from the PWM: the sample's instant jitters",
        runs="field-oriented control at a modest rate, six-step",
        implication="no hardware start of conversion from the PWM: sampling jitters, so phase-current reads are less exact",
    ),
    Family(
        id="esp32c3",
        name="ESP32-C3",
        core="rv32",
        core_said="single 32-bit RISC-V core, no FPU",
        fpu="none",
        clock_mhz=160,
        dead_time=False,
        pwm="a general-purpose PWM for lighting: no complementary outputs, no dead time",
        adc="one 12-bit converter, read from software",
        adc_bits=12,
        adc_msps=0.1,
        adc_sync="none from the PWM",
        runs="six-step through a gate driver that sets its own dead time",
        toolchain="riscv32-esp-elf-gcc",
        target="",
        rate_khz=(2, 10),
        implication=f"{FIXED}; no dead time from the timer: a gate driver with its own dead time is needed",
    ),
    Family(
        id="rp2040",
        name="RP2040",
        core="m0p",
        core_said="dual Arm Cortex-M0+, no FPU (fast float routines in ROM)",
        fpu="none",
        clock_mhz=133,
        dead_time=False,
        pwm="eight PWM slices, phase-correct mode; no dead-time generator (offset channels, or the gate driver's)",
        adc="one 12-bit converter at 500 ksps",
        adc_bits=12,
        adc_msps=0.5,
        adc_sync="started from software, or free-running round robin",
        runs="six-step, or field-oriented control at a low rate on the second core",
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(5, 10),
        implication=f"{FIXED}; dead time from offset channels or the gate driver",
    ),
    _curated(
        "rp2350",
        core="m33",
        dead_time=False,
        adc_bits=12,
        adc_msps=0.5,
        adc_sync="started from software, or free-running round robin",
        runs=SURFACE_FOC,
        implication="an FPU now, but still no dead-time generator: the gate driver's, or two channels offset",
    ),
    Family(
        id="nrf52",
        name="nRF52",
        core="m4",
        core_said="Arm Cortex-M4 with a single-precision FPU, and a radio",
        fpu="single",
        clock_mhz=64,
        dead_time=False,
        pwm="four PWM units with a sequence player; no dead-time insertion",
        adc="one 12-bit converter at 200 ksps",
        adc_bits=12,
        adc_msps=0.2,
        adc_sync="a PWM event linked to the converter's start through the event router",
        runs="six-step, or field-oriented control at a low rate",
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(5, 10),
        implication="a radio product's controller: a low clock and no dead time from the timer: a gate driver with its own",
    ),
    Family(
        id="kinetis-kv",
        name="Kinetis KV3x",
        core="m4",
        core_said="Arm Cortex-M4 with a single-precision FPU",
        fpu="single",
        clock_mhz=120,
        dead_time=True,
        pwm="FlexTimers with complementary pairs, dead-time insertion and fault inputs",
        adc="two 16-bit converters",
        adc_bits=16,
        adc_msps=1.2,
        adc_sync="a programmable delay block starts the converters from the PWM",
        runs=SURFACE_FOC,
        toolchain="arm-none-eabi-gcc",
        target="",
        rate_khz=(10, 20),
        implication="the made-up controller's core at a lower clock; the delay block times the samples to the carrier",
    ),
    Family(
        id="avr",
        name="AVR (8-bit)",
        core="avr8",
        core_said="8-bit AVR, no FPU",
        fpu="none",
        clock_mhz=20,
        dead_time=False,
        pwm="a 16-bit timer with PWM outputs; no complementary outputs or dead time on the common parts",
        adc="one 10-bit converter, about 15 ksps at full resolution",
        adc_bits=10,
        adc_msps=0.015,
        adc_sync="started by a timer's compare, at a low rate",
        runs="six-step with Hall sensors only",
        toolchain="avr-gcc",
        target="",
        rate_khz=(1, 4),
        implication="far too slow for field-oriented control here: six-step only, the dead time from the gate driver",
    ),
)

BY_ID: dict[str, Family] = {f.id: f for f in FAMILIES}
