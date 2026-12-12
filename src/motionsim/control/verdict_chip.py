"""The control step against the chip's period: whether the law, as exported in C and run in
single precision on a G4-class Cortex-M4F (chips.py's `stm32g4`, 170 MHz), takes less than its
sampling period, and where it does not, the switching frequency it fits at.

The time is the least a step can take: the instructions the law's own step runs on the emulated
core (QEMU's Cortex-M4F board counting instructions, codegen/m4.py), at one a cycle at the chip's
clock. A chip takes a cycle or more for each, so a step judged not to fit does not, and one judged
to fit may still be slower on the board (flash wait states, the divider's 14 cycles).

The counts are a table measured on the emulated core (STEPS, with the date and the toolchain in
MEASURED): this machine needs neither the chip's toolchain nor its emulator to be judged, and the
browser's engine judges the same. tests/test_chip_step.py measures them again where both are on
the machine and holds the table to them. A step's count depends on the scheme's blocks, which
choice of current reference it makes and whether the motor's magnets are buried (a salient motor
takes the current reference's solver at every point the scheme asks); not on its gains. A
scheme whose blocks are not those measured is not judged, and says so.

A step fits where it takes no more than SHARE of its period: the rest is the interrupt's entry,
the converters' reading and what else the chip runs. Where it does not fit, the lever is the
design's switching frequency, set to the most at which it does; a faster chip is said in words.

Single precision does not hold every law to the lab's run. Where the motor's magnets are buried,
each scheme with a speed loop parts from the lab's double run by more than the 1e-4 of full scale
the float build is held to (FLOAT), measured in the loop on the emulated core through the hold:
not the C (the lab's own blocks, stepped on reads rounded to single precision, part the same
way), but the law's gains on its reads' rounding. The servo's speed loop, for one, takes 4,985 N·m
per rad/s of speed error; a float resolves 471 rad/s to 3.05e-5 rad/s, so its torque to 0.152 N·m,
3.7e-4 of its torque limit, and the current reference turns that into the solver's exact answer
where the lab still reads its grid. Built in double the law holds the run (DOUBLE, its
instructions), but its solver then runs in software: said beside the float step, and judged.
"""

from __future__ import annotations

import hashlib
import math

from motionsim.control import mcu
from motionsim.control.verdict_finding import GOOD, IMPROVE, NOTE, Advice, Grade, _finding, _n, _num

CLOCK_HZ = 170e6  # chips.py's stm32g4: the chip the firmware template is written for
SHARE = 0.8  # of the period a step may take: the rest for the interrupt, the converters, the rest
MEASURED = (
    "measured 2026-12-06 on QEMU 8.2.2's Cortex-M4F board counting instructions, the law built by "
    "arm-none-eabi-gcc 13.2.1 at -O2 in single precision, through the hold and a step test on the made-up "
    "MOSFET's drive (magnets on the surface) and the made-up SiC module's (buried)"
)

FLOAT_AGREE = 1e-4  # replay.TOLERANCE["float"]: what the float build is held to

# Where single precision parts from the lab's run past FLOAT_AGREE, by scheme and motor: the
# largest share of full scale through the hold, in the loop on the emulated core.
FLOAT: dict[tuple[str, str], float] = {
    ("foc_servo", "salient"): 1.5e-3,
    ("foc_high_speed", "salient"): 7.5e-4,
    ("servo_joint", "salient"): 1.5e-3,
    ("servo_adrc", "salient"): 4.2e-4,
    ("compressor_smooth", "salient"): 7.3e-4,
    ("servo_notch", "salient"): 1.5e-3,
    ("servo_shaped", "salient"): 1.5e-3,
    ("discrete_high_speed", "salient"): 6.0e-4,
    ("sensorless_emf", "salient"): 3.3e-4,
}
# The same law built in double on the emulated core (MOTIONSIM_CTRL_DOUBLE), where FLOAT has it:
# (median through the hold, the most through the hold and its step test), in instructions.
DOUBLE: dict[tuple[str, str], tuple[int, int]] = {
    ("foc_servo", "salient"): (537982, 739045),
    ("foc_high_speed", "salient"): (315867, 737160),
    ("servo_joint", "salient"): (538055, 739175),
    ("servo_adrc", "salient"): (538075, 740320),
    ("compressor_smooth", "salient"): (858745, 1059630),
    ("servo_notch", "salient"): (538300, 739420),
    ("servo_shaped", "salient"): (538060, 739180),
    ("discrete_high_speed", "salient"): (609677, 1031380),
    ("sensorless_emf", "salient"): (630937, 1055000),
}

# Instructions of the law's own step, by scheme as tuned and motor: (median through the hold, the
# most through the hold and its step test), and the fingerprint of the blocks measured.
STEPS: dict[str, dict] = {
    "foc_servo": {"blocks": "d7b2899d0e10", "surface": (735, 1665), "salient": (745, 17070)},
    "foc_torque": {"blocks": "9f4d95b18f3a", "surface": (695, 825), "salient": (705, 4535)},
    "foc_high_speed": {"blocks": "d7b2899d0e10", "surface": (735, 1865), "salient": (745, 17060)},
    "servo_joint": {"blocks": "d7b2899d0e10", "surface": (745, 1645), "salient": (750, 18110)},
    "servo_adrc": {"blocks": "ecce13d2d1c9", "surface": (755, 900), "salient": (780, 10205)},
    "torque_fw_feedback": {"blocks": "d210e214f769", "surface": (782, 910), "salient": (790, 4625)},
    "compressor_smooth": {"blocks": "a9eeb1a43529", "surface": (2400, 2695), "salient": (1775, 13480)},
    "servo_notch": {"blocks": "ee7f12a00067", "surface": (760, 1665), "salient": (770, 18130)},
    "servo_shaped": {"blocks": "68bdea606fc9", "surface": (745, 1650), "salient": (755, 18115)},
    "traction_dpwm": {"blocks": "9f4d95b18f3a", "surface": (830, 955), "salient": (845, 4675)},
    "discrete_high_speed": {"blocks": "4d11bb5943d0", "surface": (880, 2005), "salient": (785, 19345)},
    "discrete_torque": {"blocks": "32fdc57b9fcb", "surface": (720, 850), "salient": (745, 6535)},
    "sensorless_emf": {"blocks": "e44e2faa6117", "surface": (1525, 1675), "salient": (1420, 13135)},
}


def fingerprint(blocks: list[dict]) -> str:
    """The blocks a step's count depends on: their kinds in order, and the current reference's choice."""
    parts = []
    for b in blocks:
        kind = str(b.get("kind"))
        if kind == "current_reference":
            kind += ":" + str((b.get("params") or {}).get("strategy", "mtpa_fw"))
        parts.append(kind)
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:12]


def _fits_at(least: float, q: dict) -> float | None:
    """Hz, the most switching frequency at which a step of `least` seconds takes SHARE of its
    sampling period, to three figures rounded down: the period keeps its ratio to the carrier's."""
    f_sw, f_control = _num(q.get("f_sw")), _num(q.get("f_control"))
    if not f_sw or not f_control:
        return None
    f = SHARE * (f_sw / f_control) / least
    step = 10.0 ** (math.floor(math.log10(f)) - 2)
    return math.floor(f / step) * step


def _not_judged(said: str) -> list[dict]:
    return [_finding("chip_step", "timing", Grade(NOTE, 0), said, head="the control step is not judged on the chip")]


def in_float(scheme: str, blocks: list[dict], salient: bool) -> dict | None:
    """Where single precision parts from the lab's run past FLOAT_AGREE (scheme as measured, motor),
    and what the law built in double takes: None where it holds, or the scheme is not as measured."""
    row, motor = STEPS.get(scheme), "salient" if salient else "surface"
    parts = FLOAT.get((scheme, motor))
    if row is None or parts is None or fingerprint(blocks) != row["blocks"]:
        return None
    median, worst = DOUBLE[(scheme, motor)]
    return {"parts": parts, "double_median": median, "double_worst": worst}


def float_words(parted: dict, period: float, chip: mcu.Chip | None = None, worst: float = 0.0) -> str:
    """Single precision's parting and the double step's cost, said beside the float step: on a
    chip other than the measured one (`chip`, its float step `worst` instructions), estimated."""
    if chip is not None and not chip.measured:
        return _float_estimated(parted, period, chip, worst)
    least = parted["double_worst"] / CLOCK_HZ
    fits = "fits" if least <= SHARE * period else "does not fit"
    agree = f"{FLOAT_AGREE:.0e}".replace("e-0", "e-")
    return (
        f"in single precision the law parts from the lab's run by up to {_n(parted['parts'])} of full scale, past "
        f"the {agree} it is held to (its gains on its reads' rounding: the lab's own blocks part alike on "
        f"single-precision reads); built in double it holds the run and takes at least {_n(least * 1e6)} µs a "
        f"step, {_n(100 * least / period, 3)} % of its period, which {fits}"
    )


def _parting(parted: dict) -> str:
    agree = f"{FLOAT_AGREE:.0e}".replace("e-0", "e-")
    return (
        f"in single precision the law parts from the lab's run by up to {_n(parted['parts'])} of full scale, past "
        f"the {agree} it is held to (its gains on its reads' rounding: the lab's own blocks part alike on "
        f"single-precision reads)"
    )


def _float_estimated(parted: dict, period: float, chip: mcu.Chip, worst: float) -> str:
    e = mcu.double_time(parted, worst, chip)
    stands = mcu.judged_share(e, period, SHARE)
    word = {"fits": "is estimated to fit", "does not fit": "is estimated not to fit"}.get(
        stands, "is close to the limit: estimated, check on the chip"
    )
    return (
        f"{_parting(parted)}; built in double it holds the run, and on {chip.name} its step is estimated at "
        f"{_n(e.low * 1e6)} to {_n(e.high * 1e6)} µs, {_n(100 * e.low / period, 3)} to {_n(100 * e.high / period, 3)} % "
        f"of its period, which {word}"
    )


def _chip_of(q: dict) -> mcu.Chip | None:
    """The controller a quality carries, where it is not the one the step was measured on."""
    controller = q.get("controller")
    if controller is None:
        return None
    chip = mcu.resolved(controller)
    return None if chip.measured else chip


def _chip_step(q: dict) -> list[dict]:
    """The law's step on the chip against its sampling period: fails where it takes more than SHARE of it.
    On a controller other than the measured one, the estimate (`_estimated`)."""
    scheme = (q.get("scheme") or {}).get("id")
    row = STEPS.get(str(scheme))
    f_control = _num(q.get("f_control"))
    if row is None or not f_control:
        return []
    blocks = q.get("blocks") or []
    if fingerprint(blocks) != row["blocks"]:
        return _not_judged(
            "the control step is not judged against the chip's period: its blocks are not those of the scheme as "
            "measured on the emulated chip"
        )
    chip = _chip_of(q)
    if chip is not None:
        return [_estimated(q, row, chip)]
    median, worst = row["salient" if q.get("salient") else "surface"]
    least, period = worst / CLOCK_HZ, 1.0 / f_control
    share = least / period
    on = f"on a G4-class Cortex-M4F at {_n(CLOCK_HZ / 1e6)} MHz, the least its {worst} instructions take"
    parted = in_float(str(scheme), blocks, bool(q.get("salient")))
    also = f"; {float_words(parted, period)}" if parted else ""
    if share <= SHARE:
        return [_fits(least, period, f"{on}; {median} at the median", also, parted)]
    f_sw = _fits_at(least, q)
    clock = least * CLOCK_HZ / (SHARE * period)  # Hz the same instructions would need
    said = (
        f"the control step does not fit the chip's period: at least {_n(least * 1e6)} µs against "
        f"{_n(period * 1e6)} µs ({on}; a step is to take no more than {_n(100 * SHARE)} % of its period, the rest "
        f"for the interrupt, the converters and the rest of the firmware){also}"
    )
    other = (
        f"or keep the switching frequency and take a chip that runs these instructions at {_n(clock / 1e6)} MHz or more"
    )
    if f_sw is None:
        return [
            _finding("chip_step", "timing", Grade(IMPROVE, 3), said, Advice(None, other), head="the step does not fit")
        ]
    expect = f"at {_n(f_sw / 1000)} kHz or less the step takes {_n(100 * SHARE)} % of its period or less; {other}"
    lever = {"kind": "design", "param": "f_sw", "to": f_sw}
    return [
        _finding(
            "chip_step",
            "timing",
            Grade(IMPROVE, 3),
            said,
            Advice(lever, expect),
            head="the control step does not fit the chip's period",
        )
    ]


def _fits(least: float, period: float, on: str, also: str, parted: dict | None) -> dict:
    """A step that fits: good where single precision holds the lab's run, a design action where it parts,
    the double step's cost beside it."""
    share = least / period
    said = (
        f"the control step fits the chip's period: at least {_n(least * 1e6)} µs of its {_n(period * 1e6)} µs, "
        f"{_n(100 * share, 2)} % ({on}){also}"
    )
    head = f"the control step takes {_n(100 * share, 2)} % of the chip's period"
    if parted is None:
        return _finding("chip_step", "timing", Grade(GOOD, 0), said, head=head)
    double = parted["double_worst"] / CLOCK_HZ
    expect = (
        "keep single precision, its step in the period and its parting from the lab's run, or build it in double "
        f"(MOTIONSIM_CTRL_DOUBLE) on a chip that runs its {parted['double_worst']} instructions at "
        f"{_n(double * CLOCK_HZ / (SHARE * period) / 1e6)} MHz or more"
    )
    return _finding(
        "chip_step", "timing", Grade(IMPROVE, 1), said, Advice(None, expect), head=f"{head}, in single precision"
    )


def _scaled_from(worst: int, chip: mcu.Chip, e: mcu.Estimate, period: float) -> str:
    """Where an estimate comes from, and its band, in words."""
    pc = lambda t: _n(100 * t / period, 3)  # noqa: E731
    return (
        f"estimated on {chip.on()}: the {worst} instructions measured on a Cortex-M4F at {_n(CLOCK_HZ / 1e6)} MHz, "
        f"scaled by its clock and core, between {_n(e.low * 1e6)} and {_n(e.high * 1e6)} µs, {pc(e.low)} to "
        f"{pc(e.high)} % of its period"
    )


def _estimated(q: dict, row: dict, chip: mcu.Chip) -> dict:
    """The step on a controller it was not measured on: its time scaled from the measured count,
    said as an estimate with its band. A fit or a misfit is said only where the whole band is on
    one side of SHARE; where it reaches across, "estimated, check on the chip"."""
    salient = bool(q.get("salient"))
    worst = row["salient" if salient else "surface"][1]
    period = 1.0 / float(q["f_control"])
    e = mcu.step_time(worst, chip)
    stands = mcu.judged_share(e, period, SHARE)
    scaled = _scaled_from(worst, chip, e, period)
    parted = in_float(str((q.get("scheme") or {}).get("id")), q.get("blocks") or [], salient)
    also = f"; {float_words(parted, period, chip, worst)}" if parted else ""
    about = f"about {_n(e.least * 1e6)} µs of its {_n(period * 1e6)} µs, {_n(100 * e.least / period, 3)} %"
    f_sw = _fits_at(e.high, q)
    lower = (
        f"at {_n(f_sw / 1000)} kHz or less even the top of the band takes {_n(100 * SHARE)} % of the period; "
        if f_sw
        else ""
    )
    clock = e.high * chip.clock_mhz / (SHARE * period)
    faster = f"or a controller that runs them at {_n(clock)} MHz or more on this core"
    if stands == "fits":
        head = f"the control step is estimated to take {_n(100 * e.least / period, 3)} % of the chip's period"
        said = f"estimated: the control step fits the chip's period, {about} ({scaled}){also}; check it on the chip"
        if parted is None:
            return _finding("chip_step", "timing", Grade(GOOD, 0), said, head=head)
        expect = (
            "keep single precision, its step in the period and its parting from the lab's run, or build it in double"
        )
        return _finding(
            "chip_step", "timing", Grade(IMPROVE, 1), said, Advice(None, expect), head=f"{head}, in single precision"
        )
    if stands == "close":
        said = (
            f"estimated, check on the chip: the control step takes {about}, and the band of the estimate reaches "
            f"across the {_n(100 * SHARE)} % a step may take ({scaled}){also}"
        )
        expect = f"measure the step on the chip; {lower}{faster}"
        return _finding(
            "chip_step",
            "timing",
            Grade(NOTE, 2),
            said,
            Advice(None, expect),
            head="the control step is close to the chip's period: estimated, check on the chip",
        )
    said = (
        f"estimated: the control step does not fit the chip's period, {about} ({scaled}; a step is to take no more "
        f"than {_n(100 * SHARE)} % of its period){also}"
    )
    lever = {"kind": "design", "param": "f_sw", "to": f_sw} if f_sw else None
    return _finding(
        "chip_step", "timing", Grade(IMPROVE, 3), said, Advice(lever, f"{lower}{faster}"),
        head="the control step is estimated not to fit the chip's period",
    )  # fmt: skip
