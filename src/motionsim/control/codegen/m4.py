"""The emulated Cortex-M4: C built for the core with the chip's toolchain and run under QEMU, where
both are on this machine (arm-none-eabi-gcc with newlib, qemu-system-arm).

The core is QEMU's machine with a Cortex-M4F (`MACHINE`), the same core and floating-point unit as
the G4-class chip of chips.py, so the C runs in single precision on its FPU as it would there. What
QEMU does not have is the chip's own peripherals (its advanced timer, its ADCs): a program run here
is the law, the link and the firmware's application layer, with c/m4.c for the core's reset and its
way to the host.

Bytes to and from the host go over the debug channel (semihosting) on the emulator's standard input
and output, so a running core is a `link.Process` like the board built for this machine; the live
link reads its own few bytes from the UART (c/m4.c says why).

What a step takes is counted in instructions, not timed: QEMU runs `-icount shift=SHIFT`, each
instruction 2^SHIFT ns of the core's own time, which its 25 MHz timer counts to PER_TICK
instructions. A Cortex-M4 takes at least a cycle for each, so the instructions over the chip's
clock are the least the step can take on it, not what it takes.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path

from motionsim.control.codegen.chips import M4F, PROFILES
from motionsim.errors import Refusal

CROSS = "arm-none-eabi-gcc"
QEMU = "qemu-system-arm"
MACHINE = "mps2-an386"  # QEMU's machine with a Cortex-M4F, its UART and timers
SHIFT = 3  # QEMU's -icount: 8 ns of the core's own time an instruction
PER_TICK = 40 >> SHIFT  # instructions in a count of its 25 MHz timer (40 ns)
CHIP_HZ = int(next(p for p in PROFILES if p.id == "stm32g4").clock_mhz * 1e6)
CORE = "cortex-m4"
CFLAGS = (*M4F, "-std=c99", "-O2", "-ffunction-sections", "-fdata-sections")
LDFLAGS = ("-T", "m4.ld", "-nostartfiles", "--specs=nano.specs", "--specs=nosys.specs", "-Wl,--gc-sections")
COMPILE_SECONDS = 120.0


def here() -> bool:
    """Whether the chip's toolchain and the emulator are both on this machine."""
    return shutil.which(CROSS) is not None and shutil.which(QEMU) is not None


def cross_built(sources: dict[str, str], units: Sequence[str], root: Path, defines: Sequence[str] = ()) -> Path:
    """`sources` written in `root` with c/m4.c and its link script, `units` and m4.c compiled for
    the core in single precision: the image's path, or a refusal naming the first error."""
    lib = files("motionsim.control.codegen") / "c"
    ours = {name: (lib / name).read_text(encoding="utf-8") for name in ("m4.c", "m4.h", "m4.ld")}
    for name, text in (sources | ours).items():
        (root / name).write_text(text, encoding="utf-8")
    command = [CROSS, *CFLAGS, f"-DM4_PER_TICK={PER_TICK}", f"-DM4_CHIP_HZ={CHIP_HZ}u", *defines, "-I", "."]
    command += [*units, "m4.c", *LDFLAGS, "-lm", "-o", "image.elf"]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=COMPILE_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise Refusal(
            f"building for the core took longer than {COMPILE_SECONDS:g} s", "simplify the C", "files"
        ) from None
    if done.returncode != 0:
        lines = [x.strip() for x in done.stderr.splitlines() if x.strip()]
        first = next((x for x in lines if "error" in x), lines[0] if lines else "")
        raise Refusal(f"the C did not build for the Cortex-M4: {first}", "fix that line", "files")
    return root / "image.elf"


def command(image: Path, uart: bool = False) -> tuple[Path, list[str]]:
    """The emulator and its arguments to run `image`: its debug channel on the standard input and
    output, the UART on them too where `uart` (the live link's way in), instructions counted."""
    qemu = shutil.which(QEMU)
    if qemu is None:
        raise Refusal("the Cortex-M4 emulator (qemu-system-arm) is not on this machine", "install it", "target")
    args = ["-machine", MACHINE, "-nodefaults", "-nic", "none", "-display", "none", "-monitor", "none"]
    args += ["-serial", "stdio" if uart else "none", "-semihosting-config", "enable=on,target=native"]
    args += ["-icount", f"shift={SHIFT}", "-kernel", str(image)]
    return Path(qemu), args


def array(name: str, values: Sequence[float]) -> str:
    """A C array of doubles, at least one long."""
    body = ", ".join(repr(float(x)) for x in values) or "0.0"
    return f"static const double {name}[] = {{{body}}};\n"
