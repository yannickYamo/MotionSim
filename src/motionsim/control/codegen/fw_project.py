"""A firmware project for a design, from a fixed template: the first chip is the G4-class Cortex-M4F
of chips.py (entry `stm32g4`).

The template (templates/stm32g4/) is two layers. The application layer (fw_app.c) is plain C over
the law's real and the same on every chip: the state machine INIT -> READY -> RUN with its FAULT
safe states, the trips, the bring-up modes, and the control law generated for the scheme. The chip
layer (fw_chip.c, fw_regs.h, startup.c, link.ld) owns the registers: the clock, the advanced timer
counting up and down at the switching frequency with its dead time and break input, the ADC's
injected conversions triggered at the PWM centre, the encoder, and the interrupt. Only fw_config.h
is written per design: every figure the design decides, each with where it came from.

Where arm-none-eabi-gcc is on this machine the project is built for the chip as its Makefile builds
it (`chip_built`: firmware.elf, its size against the smallest part's memory); its chip layer is
built and linked, not run: no emulator here has the chip's timer and ADCs. The application layer
runs against the twin with the chip layer replaced by a shim (c/fw_shim.c, faults_firmware.py): on
the emulated Cortex-M4 (m4.py) where it can be, else compiled for this machine. Everywhere the
project is checked by the host's compiler for syntax (`syntax`).
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, replace
from importlib.resources import files
from pathlib import Path

from motionsim.control import faults
from motionsim.control.codegen import m4
from motionsim.control.codegen.chips import PROFILES
from motionsim.control.codegen.replay import compiler
from motionsim.control.codegen.unit import said
from motionsim.control.codegen.writer import Generated
from motionsim.control.presets import Design
from motionsim.control.safestate import BAND, bridge_speed
from motionsim.errors import Refusal
from motionsim.labplan import CASE_UNDER, ORDER

CHIP = "stm32g4"
PROFILE = next(p for p in PROFILES if p.id == CHIP)
TEMPLATE = ("fw_app.h", "fw_app.c", "fw_chip.c", "fw_regs.h", "startup.c", "link.ld", "Makefile")
FLASH, RAM = 128 * 1024, 32 * 1024  # bytes: link.ld's, the family's smallest part
# The levels the trips sit at, as shares of the design's own limits.
OVERCURRENT = 1.25  # of the motor's current limit, A peak: room for the current loop's own overshoot
OVERVOLTAGE = 0.8  # of the switch's voltage rating: a fifth kept for the turn-off overshoot
NO_SWITCH_OVER = 1.25  # of the supply, where no switch is chosen to rate the link
KIND = f"a 32-bit {PROFILE.core} motor-control MCU at {PROFILE.clock_mhz:g} MHz (chips.py, {CHIP})"
TJ_TAKEN = 150.0  # degC, a junction limit taken where no switch is chosen
UNDERVOLTAGE = 0.6  # of the supply: under it the design's speed is out of the stage's reach
DEAD_TAKEN = 100e-9  # s, where the design gives no dead time
ENCODER_COUNTS = 4096  # a 12-bit encoder, as the lab's trip verdict reads one (verdict_trip.HELD_DEG)
# The share of the magnet's flux the encoder check's flux may stand from it (with the saliency's own
# reach at the current limit) and still be judged: one integrated on a voltage other than the one
# applied is not the encoder's to judge. This tool's choice.
FLUX_BAND = 0.3
ENC_SPEED = 0.25  # of the flux's speed: an encoder reading under it has stopped or lost its counts
LEG_RING = 1024  # samples the legs' check keeps: turns of up to 1024 PWM periods are judged
BENCH_TORQUE = 0.1  # of the design's torque: what the current-loop bring-up asks
TIMER_BITS = 255  # DTG's widest code
# The bring-up modes, each with the bench plan's tests it serves (labplan.ORDER): the PWM test
# with no current asked, then the current loop, then the full scheme at power.
MODES = (
    ("pwm_test", "every leg at half duty, the law not stepped: edges, dead time and gates probed", ORDER[:4]),
    ("current", "the law with its speed command held at the measured speed: the current loop alone", ORDER[4:6]),
    ("full", "the scheme as generated", ORDER[6:]),
)


@dataclass(frozen=True)
class Level:
    name: str  # as fw_config.h names it
    value: float
    unit: str
    source: str  # where it came from, in words


def levels(design: Design, v_max: float | None, tj_max: float | None, i_pulsed: float | None) -> list[Level]:
    """The trips' levels from the design's limits and the switch's ratings, each with its source;
    where no switch is chosen, from the supply and a junction limit taken."""
    i_trip = OVERCURRENT * design.limit
    i_said = f"{OVERCURRENT:g} x the motor's current limit, {design.limit:.4g} A peak"
    if i_pulsed is not None and i_pulsed < i_trip:
        i_trip, i_said = i_pulsed, f"the switch's pulsed rating, {i_pulsed:.4g} A, under {i_said}"
    if v_max is None:
        v_over, v_said = (
            NO_SWITCH_OVER * design.v_dc,
            f"{NO_SWITCH_OVER:g} x the {design.v_dc:.4g} V supply: no switch chosen",
        )
    else:
        v_over = max(OVERVOLTAGE * v_max, 1.1 * design.v_dc)
        v_said = f"{OVERVOLTAGE:g} x the switch's {v_max:.4g} V rating, a fifth kept for the turn-off overshoot"
        if v_over > OVERVOLTAGE * v_max:
            v_said = f"1.1 x the {design.v_dc:.4g} V supply: the switch's {v_max:.4g} V rating leaves less room"
    tj, tj_from = (TJ_TAKEN, "no switch chosen: a") if tj_max is None else (tj_max, "the switch's")
    return [
        Level("FW_I_TRIP", i_trip, "A", i_said),
        Level("FW_V_OVER", v_over, "V", v_said),
        Level("FW_V_UNDER", UNDERVOLTAGE * design.v_dc, "V", f"{UNDERVOLTAGE:g} x the {design.v_dc:.4g} V supply"),
        Level(
            "FW_T_OVER",
            tj - CASE_UNDER,
            "degC",
            f"{tj_from} {tj:.4g} degC junction limit less the {CASE_UNDER:g} K the bench plan stops a case at",
        ),
    ]


def dead_time(design: Design, clock_hz: float) -> tuple[int, int, float, str]:
    """The dead time as the timer's DTG field: (field, timer clocks, seconds as programmed, source).
    Rounded up, never shorter than the design's."""
    t = design.t_dead if design.t_dead > 0 else DEAD_TAKEN
    source = "the design's dead time" if design.t_dead > 0 else f"{DEAD_TAKEN * 1e9:g} ns taken: the design gives none"
    steps = max(1, math.ceil(t * clock_hz - 1e-9))
    # The field's four ranges: (base + n) x unit clocks, n within its width, the range's code above.
    for base, unit, code, width in ((0, 1, 0x00, 127), (64, 2, 0x80, 63), (32, 8, 0xC0, 31), (32, 16, 0xE0, 31)):
        n = max(math.ceil(steps / unit) - base, 0)
        if n <= width:
            clocks = (base + n) * unit
            return code | n, clocks, clocks / clock_hz, source
    return TIMER_BITS, (32 + 31) * 16, (32 + 31) * 16 / clock_hz, source + " (past the field's widest: held there)"


FILLED = {
    "plant.i_a": "(adc)->i_a",
    "plant.i_b": "(adc)->i_b",
    "plant.i_c": "(adc)->i_c",
    "plant.theta_e": "(adc)->theta_e",
    "plant.omega_m": "(adc)->omega_m",
    "plant.v_dc": "(adc)->v_dc",
    "cmd.speed": "(ms_real)(speed)",
    "cmd.torque": "(ms_real)(torque)",
    "time.t": "(t)",
}


def _filled(generated: Generated) -> list[str]:
    """FW_FILL_IN: the law's inputs from what the chip layer measured and the bench commands. What a
    board cannot measure (the simulation's own figures) is nought: the law reads it only to judge
    its own estimate against it."""
    lines = ["#define FW_FILL_IN(in, adc, speed, torque, t) do { \\"]
    for wire, member, _ in generated.inputs:
        lines.append(f"    (in)->{member} = {FILLED.get(wire, '(ms_real)0')}; \\")
    lines.append("    (void)(adc); (void)(speed); (void)(torque); (void)(t); \\")
    lines.append("} while (0)")
    members = {member for _, member, _ in generated.inputs}
    held = ["(in)->cmd_speed = (adc)->omega_m;"] if "cmd_speed" in members else []
    held += ["(in)->cmd_torque = (ms_real)FW_BENCH_TORQUE;"] if "cmd_torque" in members else []
    lines.append(f"#define FW_CURRENT_MODE(in, adc) do {{ {' '.join(held)} (void)(in); (void)(adc); }} while (0)")
    return lines


def _defined(name: str, value: float | int, comment: str) -> str:
    text = f"{value:d}" if isinstance(value, int) and not isinstance(value, bool) else repr(float(value))
    return f"#define {name} {text} /* {said(comment)} */"


def _figures(design: Design, timing: tuple[float, bool], encoder: bool, speed_out: bool) -> list[str]:
    """The motor, the timing, the checks' figures (control/faults.py) and the safe state's speed."""
    floor = faults.FLOOR * design.v_dc / math.sqrt(3.0)
    ts, delay = timing
    samples = max(1, round(1.0 / (design.f_sw * ts)))
    rcr = 0 if samples >= 2 else 2 * max(1, round(ts * design.f_sw)) - 1
    w_bridge = bridge_speed(design.psi, design.v_dc, design.v_drop)
    band = FLUX_BAND * design.psi + abs(design.ld - design.lq) * design.limit
    return [
        _defined("FW_TS", ts, "s: the sampling period, one step of the law in each"),
        _defined("FW_F_SW", design.f_sw, "Hz: the design's switching frequency"),
        _defined("FW_SAMPLES", samples, "steps of the law a PWM period: at its centre, and at its ends where 2"),
        _defined(
            "FW_RCR", rcr, "the timer's repetitions: an update, and a step of the law, every RCR + 1 half periods"
        ),
        _defined("FW_DELAY", int(delay), "1: what the law asks at one instant is applied from the next"),
        _defined("FW_RS", design.rs, "ohm: the motor's phase resistance"),
        _defined("FW_LD", design.ld, "H: d-axis inductance"),
        _defined("FW_LQ", design.lq, "H: q-axis inductance"),
        _defined("FW_PSI", design.psi, "Wb: the magnet's flux linkage, peak"),
        _defined("FW_PP", design.pole_pairs, "the motor's pole pairs"),
        _defined("FW_W_BRIDGE", w_bridge, "rad/s electrical: the magnet's line voltage reaches the link here"),
        _defined("FW_BAND", BAND, "of FW_W_BRIDGE: a short is left only under this share of it"),
        _defined("FW_HAS_ENCODER", int(encoder), "1: the scheme turns its frames by an encoder's angle"),
        _defined("FW_SPEED_OUT", int(speed_out), "1: the law gives back the speed it goes by"),
        _defined("FW_I_LIMIT", design.limit, "A peak: the drive's current limit, past which the encoder is not judged"),
        _defined("FW_ENC_AGREE", faults.AGREE, "rad: the active flux this far from the encoder's angle is flagged"),
        _defined("FW_ENC_RUNNING", faults.RUNNING, "periods running past it"),
        _defined("FW_ENC_FLOOR", floor, "V: the back-EMF judged only above this share of the phase voltage"),
        _defined("FW_ENC_LEAK", faults.LEAK * floor / max(design.psi, 1e-12), "1/s: the flux integral's corner"),
        _defined("FW_ENC_FLUX_BAND", band, "Wb: the flux found judged only this near the magnet's own"),
        _defined("FW_ENC_SPEED", ENC_SPEED, "of the flux's speed: an encoder reading under it has stopped"),
        _defined(
            "FW_LEG_MOVED",
            16 if encoder else 4,
            "a new window where the turn moves by 1/this: the encoder's speed is clean, an estimate is not",
        ),
        _defined("FW_SPEED_PERIODS", faults.SPEED_PERIODS, "periods the active flux's speed is read through"),
        _defined("FW_LEG_SHARE", faults.LEG_SHARE, "of the amplitude: a phase meaning past it is a leg open"),
        _defined("FW_LEG_LEAST", faults.LEAST_CURRENT * design.limit, "A: under it the legs are not judged"),
        _defined("FW_LEG_RING", LEG_RING, "samples: the longest turn judged, the ring's length"),
        _defined("FW_BENCH_TORQUE", BENCH_TORQUE * design.torque, "N.m: the current-loop bring-up's torque"),
    ]


def _chip(design: Design, dtg: tuple[int, int, float, str], i_trip: float, v_max: float) -> list[str]:
    """The chip layer's figures: the timer, the ADC's scales, and what a board decides (taken)."""
    clock = int(PROFILE.clock_mhz * 1e6)
    code, clocks, seconds, source = dtg
    return [
        _defined("FW_CLOCK_HZ", clock, "the timer's clock, the core's (chips.py)"),
        _defined("FW_ARR", round(clock / (2.0 * design.f_sw)), "counts: up and down once a PWM period"),
        _defined("FW_DTG", code, f"the dead time, {clocks} clocks = {seconds * 1e9:.4g} ns: {source} rounded up"),
        _defined("FW_A_PER_COUNT", 2.5 * i_trip / 4096, "A per count: the current's span 1.25 x the trip either way"),
        _defined("FW_V_PER_COUNT", 1.25 * v_max / 4095, "V per count: the switch's rating within the span"),
        _defined("FW_T_TAKEN", 25.0, "degC: the stage's sensor is the board's; taken until it is wired"),
        _defined("FW_ENCODER_COUNTS", ENCODER_COUNTS, "counts a turn: a 12-bit encoder taken"),
        "/* A board decides these: check them against yours (taken). */",
        _defined("FW_AF_TIM1", 6, "alternate function of the timer's outputs on PA8-10, PB13-15"),
        _defined("FW_AF_TIM1_BKIN", 6, "alternate function of the break input on PA6"),
        _defined("FW_AF_TIM3", 2, "alternate function of the encoder's timer on PB4-5"),
        _defined("FW_ADC_CH_IA", 1, "ADC channel of phase a's current"),
        _defined("FW_ADC_CH_IB", 2, "ADC channel of phase b's current"),
        _defined("FW_ADC_CH_IC", 3, "ADC channel of phase c's current"),
        _defined("FW_ADC_CH_VDC", 4, "ADC channel of the link's divider"),
    ]


@dataclass(frozen=True)
class Made:
    """The project's files by their path under firmware/stm32g4/, and its levels as written."""

    files: dict[str, str]
    levels: list[Level]
    dead: tuple[int, int, float, str]
    f_sw: float


def project(generated: Generated, design: Design, timing: tuple[float, bool], encoder: bool, ratings: tuple) -> Made:
    """The project for a design: the fixed template, and fw_config.h written for it. `timing` is the
    law's (sampling period, one-sample delay); `ratings` the switch's (v_max, tj_max, i_pulsed)."""
    v_max, tj_max, i_pulsed = ratings
    found = levels(design, v_max, tj_max, i_pulsed)
    dtg = dead_time(design, PROFILE.clock_mhz * 1e6)
    speed_out = any(member == "omega_m" for member, _, _ in generated.outputs)
    lines = [
        "/* fw_config.h: written by MotionSim for this design; the rest of the project is the fixed template.",
        " * Every level the firmware trips at says its figure and where it came from. */",
        "#ifndef FW_CONFIG_H",
        "#define FW_CONFIG_H",
        "",
        "/* The trips, from the design's limits. */",
        *[_defined(x.name, x.value, f"{x.unit}: {x.source}") for x in found],
        "",
        *_figures(design, timing, encoder, speed_out),
        "",
        f'#define FW_MODES "{", ".join(m for m, _, _ in MODES)}" /* the bring-up modes, in the bench plan\'s order */',
        "",
        *_chip(design, dtg, found[0].value, found[1].value / OVERVOLTAGE if v_max is None else v_max),
        "",
        *_filled(generated),
        "",
        "#endif /* FW_CONFIG_H */",
        "",
    ]
    here = files("motionsim.control.codegen") / "templates" / CHIP
    out = {name: (here / name).read_text(encoding="utf-8") for name in TEMPLATE}
    out["fw_config.h"] = "\n".join(lines)
    return Made(out, found, dtg, design.f_sw)


# Bugs seeded in the firmware, each a documented mutation of the template the fault table is to
# catch: the line as written, the line as mutated, and what it does.
SEEDED = {
    "overcurrent_one_sign": (
        "#define FW_OVER(i) ((i) > (ms_real)FW_I_TRIP || (i) < -(ms_real)FW_I_TRIP)",
        "#define FW_OVER(i) ((i) < -(ms_real)FW_I_TRIP)",
        "the overcurrent trip compares each phase current on one sign only: a current past the level into the "
        "motor is not seen",
    ),
}


def seeded(made: Made, name: str) -> Made:
    """The project with a seeded bug in its application layer (SEEDED)."""
    if name not in SEEDED:
        raise Refusal(f"there is no seeded bug called {name}", f"name one of {', '.join(SEEDED)}", "seeded")
    old, new, _ = SEEDED[name]
    text = made.files["fw_app.c"]
    assert old in text, "the template no longer has the line the bug is seeded in"
    return replace(made, files={**made.files, "fw_app.c": text.replace(old, new, 1)})


def chip_said(made: Made, generated: Generated) -> dict:
    """The chip the project is for, by its kind, the dead time as programmed, and the build's state."""
    _, clocks, seconds, source = made.dead
    build = chip_built(made, generated)
    said = (
        f"the firmware is built for the chip: {build['said']}"
        if build["built"]
        else "the firmware is checked by this machine's compiler for syntax and run here against the twin "
        f"through a shim; it is not built for the chip: {build['said']}"
    )
    return {
        "id": CHIP,
        "kind": KIND,
        "pwm": f"centre-aligned at {made.f_sw:g} Hz, {clocks} timer clocks of dead time ({seconds * 1e9:.4g} ns, "
        f"{source})",
        "adc": "injected conversions of the three phase currents and the link, triggered at the PWM centre",
        "files": sorted(f"firmware/{CHIP}/{name}" for name in made.files),
        "built": build["built"],
        "build": build,
        "syntax": syntax(made, generated),
        "said": said,
    }


def chip_built(made: Made, generated: Generated) -> dict:
    """firmware.elf built as the bundle builds it (`make` in firmware/stm32g4/, the law in ../../core)
    with arm-none-eabi-gcc, and its size against the smallest part's memory (link.ld's FLASH and RAM):
    {"built", "said", and where built "size" and "warnings"}."""
    if shutil.which(m4.CROSS) is None or shutil.which("make") is None:
        return {"built": False, "said": "arm-none-eabi-gcc and make are not both on this machine"}
    with tempfile.TemporaryDirectory(prefix="motionsim-fw-elf-") as where:
        root = Path(where)
        (root / "core").mkdir()
        (root / "core" / "motionsim_ctrl.c").write_text(generated.source, encoding="utf-8")
        (root / "core" / "motionsim_ctrl.h").write_text(generated.header, encoding="utf-8")
        here = root / "firmware" / CHIP
        here.mkdir(parents=True)
        for name, text in made.files.items():
            (here / name).write_text(text, encoding="utf-8")
        done = subprocess.run(
            ["make", "-s", "firmware.bin"], cwd=here, capture_output=True, text=True, timeout=120, check=False
        )
        if done.returncode != 0 or not (here / "firmware.elf").exists():
            first = next((x for x in done.stderr.splitlines() if "error" in x), done.stderr.strip()[:300])
            return {"built": False, "said": f"the firmware did not build for the chip: {first}"}
        size = elf_size(here / "firmware.elf")
    warnings = [x.strip() for x in done.stderr.splitlines() if "warning:" in x]
    flash, ram = size["text"] + size["data"], size["data"] + size["bss"]
    said = (
        f"firmware.elf takes {flash / 1024:.1f} kB of flash ({flash / FLASH:.0%} of {FLASH // 1024} kB) and "
        f"{ram / 1024:.1f} kB of RAM ({ram / RAM:.0%} of {RAM // 1024} kB), the family's smallest part (link.ld)"
    )
    sizes = size | {"flash": flash, "ram": ram, "flash_budget": FLASH, "ram_budget": RAM}
    return {"built": True, "said": said, "size": sizes, "fits": flash <= FLASH and ram <= RAM, "warnings": warnings}


def elf_size(elf: Path) -> dict[str, int]:
    """The ELF's text, data and bss in bytes, as arm-none-eabi-size gives them."""
    done = subprocess.run(["arm-none-eabi-size", str(elf)], capture_output=True, text=True, timeout=30, check=True)
    text, data, bss = (int(x) for x in done.stdout.splitlines()[-1].split()[:3])
    return {"text": text, "data": data, "bss": bss}


def readme(made: Made) -> list[str]:
    """The bundle README's section on the firmware project."""
    _, clocks, seconds, source = made.dead
    return [
        f"## The firmware project (firmware/{CHIP}/)",
        "",
        f"A firmware for {PROFILE.core} motor-control MCUs of chips.py's `{CHIP}` entry ({PROFILE.clock_mhz:g} MHz), "
        "from a fixed template: only `fw_config.h` is written for this design.",
        "",
        "- `fw_app.c`, `fw_app.h`: the application layer, the same on every chip: the state machine INIT, READY, "
        "RUN and its FAULT safe states, the trips, the bring-up modes, and the law of `core/` stepped once a period.",
        "- `fw_chip.c`, `fw_regs.h`, `startup.c`, `link.ld`: the chip layer: the clock, the advanced timer "
        f"centre-aligned at {made.f_sw:g} Hz with {clocks} clocks of dead time ({seconds * 1e9:.4g} ns, {source}), "
        "its break input, the ADC's injected conversions at the PWM centre, the encoder and the interrupt. The "
        "registers are written in `fw_regs.h` by hand: no vendor file is needed.",
        "- `fw_config.h`: every figure the design decides, each with where it came from. The pins, the ADC's "
        "channels and the sensors' gains a board decides are marked as taken: check them against yours.",
        "",
        "The trips, from the design's limits:",
        "",
        *[f"- `{x.name}` {x.value:.4g} {x.unit}: {x.source}" for x in made.levels],
        "",
        "Bring-up, in the order of the bench plan, set in `fw_bench.mode`: "
        + "; ".join(f"{k + 1}. {m} ({what})" for k, (m, what, _) in enumerate(MODES))
        + ".",
        "",
        "`make` builds `firmware.elf` with arm-none-eabi-gcc; `make check-syntax` checks the two layers with the "
        "host's compiler alone. `motionsim control firmware-faults` builds it so, says its flash and RAM against "
        f"the smallest part's {FLASH // 1024} kB and {RAM // 1024} kB, and runs its application layer and law "
        "against the twin, faults injected: on an emulated Cortex-M4 where QEMU is on the machine. The chip "
        "layer is built and linked there, not run: no emulator has this chip's timer and ADCs.",
        "",
    ]


def syntax(made: Made, generated: Generated) -> dict:
    """The project checked by the host's compiler, for syntax alone (the chip's own build is
    `chip_built`): fw_regs.h is its own stub there. {"ran", "passed", "said"}."""
    cc = compiler()
    if cc is None:
        return {"ran": False, "passed": None, "said": "no C compiler on this machine: the project was not checked"}
    with tempfile.TemporaryDirectory(prefix="motionsim-fw-") as where:
        root = Path(where)
        for name, text in {**made.files, "motionsim_ctrl.h": generated.header}.items():
            (root / name).write_text(text, encoding="utf-8")
        command = [*cc.split(), "-std=c99", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", "-I", "."]
        done = subprocess.run(
            [*command, "fw_chip.c", "fw_app.c", "startup.c"], cwd=root, capture_output=True, text=True, check=False
        )
    if done.returncode != 0:
        first = next((x for x in done.stderr.splitlines() if "error" in x), done.stderr.strip()[:300])
        return {"ran": True, "passed": False, "said": f"the project does not compile on the host: {first}"}
    return {
        "ran": True,
        "passed": True,
        "said": "checked by the host's compiler for syntax, with -Wall -Wextra",
    }
