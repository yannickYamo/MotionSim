"""Processor in the loop: the lab's closed loop with the control law on a target, stepped
across the link one sampling instant at a time (link.py).

The kernel is own_loop's: at each instant what the plant did goes down the link (STEP), and what
the law put out comes back onto the bus in place of the engine's blocks. The plant, the test
and the verdict are the lab's own. The target says how long each step took on it (the port's
cycle counter: ns on the emulated board, cycles on a chip), which is set against the sampling
period: the share of the period the law takes.

A target is named in the request: "emulated", on one of two cores. Where the chip's toolchain and
QEMU are on this machine, the law and the link are built for a Cortex-M4F and run on it emulated
(m4.py), in single precision as the chip runs them, each step's instructions counted; otherwise on
the board built for this machine (c/board.c), in double, its steps timed by the host's clock. The
request's `core` asks for one. A board on a serial port is a `Serial` transport with the same files
built for its chip.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from motionsim.control.codegen import m4
from motionsim.control.codegen.link import Hello, Process, Target, built_board, built_m4, names_crc
from motionsim.control.codegen.own_loop import AGREE, SETTLED, Broke
from motionsim.control.codegen.replay import TOLERANCE
from motionsim.control.codegen.writer import Generated
from motionsim.errors import Refusal

TARGETS = ("emulated",)
CORES = (m4.CORE, "host")
# The share of full scale past which the run on the emulated Cortex-M4 parts from the lab's: the
# core runs the law in single precision, the lab in double, so they part by its rounding. The
# replay's own float bound (replay.TOLERANCE), held here closed loop by measurement: over every
# covered scheme's default test on the made-up MOSFET's drive the largest difference of any shared
# wire is 5.6e-5 of full scale (the smooth compressor's duty cycle after 0.55 s), 2.1e-6 on the
# usual servo's; a halved current-loop gain passes it within four samples (D347).
FLOAT_AGREE = TOLERANCE["float"]


def core_of(data: dict) -> str:
    """The core asked for (`core`), or the Cortex-M4 where it can be run here, else this machine's."""
    asked = data.get("core")
    if asked is None:
        return m4.CORE if m4.here() else "host"
    if asked not in CORES:
        raise Refusal(f"there is no core called {asked!s}", f"one of {', '.join(CORES)}", "core")
    if asked == m4.CORE and not m4.here():
        raise Refusal(
            "the Cortex-M4 is emulated with arm-none-eabi-gcc and qemu-system-arm, and they are not on this machine",
            "install both, or run on this machine's core (core: host)",
            "core",
        )
    return str(asked)


def agree_for(core: str) -> float:
    """The share of full scale past which a run on the core parts from the lab's."""
    return FLOAT_AGREE if core == m4.CORE else AGREE


@dataclass(frozen=True)
class Board:
    """A target built: on which core, its program, and the names of the figures it lets be set."""

    core: str
    program: Path
    names: list[str]

    def started(self, args: list[str] | None = None, answer_seconds: float | None = None) -> Target:
        """The target running: in the loop, or with the board's figures (`args`) to run free."""
        if self.core != m4.CORE:
            return emulated(self.program, args, answer_seconds)
        qemu, argv = m4.command(self.program, uart=args is not None)
        target = Target(Process(qemu, argv))
        if answer_seconds is not None:
            target.answer_seconds = answer_seconds
        return target


def built(
    core: str, given: dict[str, str], generated: Generated, timing: tuple[float, bool], root: Path,
    figures: list[str] | None = None,
) -> Board:  # fmt: skip
    """The target built on the core: in the loop, or running free against `figures` (the live link)."""
    ts, delay = timing
    if core == m4.CORE:
        image, names = built_m4(given, generated, ts, delay, root, figures)
        return Board(core, image, names)
    program, names = built_board(given, generated, ts, delay, root)
    return Board(core, program, names)


def target_of(data: dict) -> str:
    named = data.get("target", "emulated")
    if named not in TARGETS:
        raise Refusal(
            f"there is no target called {named!s}",
            "run on the emulated board for now: a board on a serial port comes with its first proof",
            "target",
        )
    return str(named)


def emulated(program: Path, args: list[str] | None = None, answer_seconds: float | None = None) -> Target:
    """The emulated board started: its program on a pipe pair, as a UART would carry it."""
    target = Target(Process(program, args if args is not None else ["0"] * 17 + ["0"]))
    if answer_seconds is not None:
        target.answer_seconds = answer_seconds
    return target


def checked_hello(target: Target, generated: Generated, names: list[str]) -> Hello:
    """The target's hello, held to the law it was built from: as many inputs and outputs, the
    same settable figures by name."""
    hello = target.hello()
    n_back = len(generated.outputs) + len(generated.wires)
    if hello.inputs != len(generated.inputs) or hello.back != n_back or hello.names != names_crc(names):
        raise Broke(
            f"the target runs another law: it takes {hello.inputs} inputs and gives {hello.back} back, where this "
            f"scheme's takes {len(generated.inputs)} and gives {n_back}",
            "build the target from this scheme's C",
            "target",
        )
    return hello


@dataclass
class PilLink:
    """The law on a target, stepped as own_loop's kernel steps a link: what each step took kept."""

    target: Target
    ticks: list[int] = field(default_factory=list)
    t: float = 0.0

    def start(self, settled: dict | None) -> None:
        self.target.warm(None if settled is None else [float(settled.get(k, 0.0)) for k in SETTLED])

    def step(self, values: list[float], t: float) -> np.ndarray:
        self.t = t
        try:
            ticks, back = self.target.step(values)
        except Broke as broke:
            raise Broke(f"{broke.reason} (at t = {t:.6g} s)", broke.fix, broke.field) from None
        self.ticks.append(ticks)
        return back

    def close(self) -> None:
        self.target.close()


def step_times(ticks: list[int], tick_hz: int, ts: float, core: str = "host") -> dict:
    """What a step took on the target: median and worst, in µs and as a share of the period. On
    the emulated Cortex-M4 the ticks are instructions (`measured` says which), and the µs are the
    least the step takes at the chip's clock, one instruction a cycle."""
    if not ticks:
        return {"steps": 0, "median_us": None, "worst_us": None, "share_median": None, "share_worst": None}
    us = np.asarray(ticks, dtype=float) / tick_hz * 1e6
    median, worst = float(np.median(us)), float(np.max(us))
    counted: dict = {"measured": "host time"}
    if core == m4.CORE:
        counted = {
            "measured": "instructions",
            "instructions_median": int(np.median(ticks)),
            "instructions_worst": int(np.max(ticks)),
            "instructions_within": m4.PER_TICK,
        }
    return counted | {
        "steps": len(ticks),
        "median_us": median,
        "worst_us": worst,
        "period_us": ts * 1e6,
        "share_median": median / (ts * 1e6),
        "share_worst": worst / (ts * 1e6),
        "tick_hz": tick_hz,
    }


def board(given: dict[str, str], generated: Generated, ts: float, delay: bool, root: Path) -> tuple[Path, list[str]]:
    """The emulated board built from the law given (link.built_board)."""
    return built_board(given, generated, ts, delay, root)
