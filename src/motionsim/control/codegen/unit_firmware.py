"""The unit's supervising firmware against the twin of its stages on their one bus, faults injected.

The application layer (templates/stm32g4/fw_unit.c) decides whether the output (the inverter) and
the bus stage may switch, from the bus, the pack's terminals and the output's current. Here it is
compiled for this machine with its chip layer replaced by a shim (c/fw_unit_shim.c) and stepped
over own_loop's pipe once per sample of the output's controller, beside the shared bus's own
stepping (shared_bus.py): its stages tuned and stepped as the unit's own run steps them. The
stages' laws stay the twin's: this layer is the supervisor alone, so there is no law of its own
to match against the lab's; with no fault it is judged by never tripping.

Where the firmware holds a stage off, the twin's stage gives the bus nothing: the output draws
none, the bus stage feeds none.
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path

import numpy as np

from motionsim.control import shared_bus as sb
from motionsim.control.codegen import m4, own_loop
from motionsim.control.codegen.faults_firmware import Shim, shim_io
from motionsim.control.codegen.fw_project import Level
from motionsim.control.codegen.replay import compiler
from motionsim.errors import Refusal
from motionsim.power.system.model import Unit

STATES = ("INIT", "READY", "RUN", "FAULT")
CAUSES = ("none", "bus over", "bus under", "pack under", "output over")
UNIT = ("pack_cutoff", "grid_loss", "pv_step", "unit_load_step")
TITLES = {
    "pack_cutoff": "the pack's protection opening under load",
    "grid_loss": "the grid lost",
    "pv_step": "a step of the sun on the solar stage",
    "unit_load_step": "the output's load steps (half its load, then its motor started)",
}
BUS_OVER = 1.05  # of the bus stage's clamp (or the pack's full voltage): past it, the clamp has not held
OUTPUT_OVER = 1.25  # of the output's current limit, as the drive's overcurrent
PERIODS = 2  # samples of the output's controller a trip is given from its level's crossing
CUT_AT = 0.05  # s: the pack opens with half the load on (from 20 ms)
RUN = 0.06  # s, the pack's run: 10 ms past its opening
STEP_RUN = 0.15  # s, the load's run: through both its steps (20 ms and 100 ms)


def levels(unit: Unit) -> list[Level]:
    """The unit's trip levels, each from the unit's own figures."""
    v_bus = sb.bus_voltage(unit)
    over = BUS_OVER * (sb.CLAMP * v_bus if unit.boost is not None else unit.pack.v_full)
    over_from = "the bus stage's clamp" if unit.boost is not None else "the pack's full voltage"
    i_limit = sb.forming_stage(unit).i_limit if unit.legs == "two" else sb._i_limit(unit)
    return [
        Level("FW_U_BUS_OVER", over, "V", f"{BUS_OVER:g} x {over_from}: past it, nothing has held the bus"),
        Level(
            "FW_U_BUS_UNDER",
            math.sqrt(2) * unit.output.v_ll,
            "V",
            f"the output's {unit.output.v_ll:g} V line voltage at its peak: under it the legs cannot form it",
        ),
        Level("FW_U_PACK_UNDER", unit.pack.v_cut, "V", "the pack's cut-off voltage (its cells' least)"),
        Level(
            "FW_U_OUTPUT_OVER",
            OUTPUT_OVER * i_limit,
            "A",
            f"{OUTPUT_OVER:g} x the output's current limit ({i_limit:.4g} A peak)",
        ),
    ]


def config(found: list[Level]) -> str:
    """fw_unit_config.h for these levels."""
    lines = [f"#define {x.name} {x.value!r} /* {x.unit}: {x.source} */" for x in found]
    return "\n".join(["#ifndef FW_UNIT_CONFIG_H", "#define FW_UNIT_CONFIG_H", *lines, "#endif", ""])


def project(found: list[Level]) -> dict[str, str]:
    """The supervisor's files: its layer from the template, its config written for the unit."""
    template = files("motionsim.control.codegen") / "templates" / "stm32g4"
    out = {name: (template / name).read_text(encoding="utf-8") for name in ("fw_unit.h", "fw_unit.c")}
    return out | {"fw_unit_config.h": config(found)}


def built(sources: dict[str, str], root: Path, core: str = "host") -> Shim:
    """The supervisor and its shim built in `root`: for the emulated Cortex-M4 (m4.py), or for this
    machine."""
    shim = (files("motionsim.control.codegen") / "c" / "fw_unit_shim.c").read_text(encoding="utf-8")
    sources = sources | {"fw_unit_shim.c": shim} | shim_io()
    if core == m4.CORE:
        image = m4.cross_built(sources, ["fw_unit.c", "fw_unit_shim.c"], root, ["-DMS_M4"])
        qemu, args = m4.command(image)
        return Shim(qemu, tuple(args), core)
    cc = compiler()
    if cc is None:
        raise Refusal("no C compiler on this machine (cc, gcc or clang, or $CC)", "install one", "firmware")
    for name, text in sources.items():
        (root / name).write_text(text, encoding="utf-8")
    flags = ["-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-I", "."]
    done = subprocess.run(
        [*cc.split(), *flags, "-o", "fw_unit", "fw_unit.c", "fw_unit_shim.c"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=own_loop.COMPILE_SECONDS,
        check=False,
    )
    if done.returncode != 0:
        first = next((x for x in done.stderr.splitlines() if "error" in x), done.stderr.strip()[:300])
        raise Refusal(f"the unit's firmware did not compile on this machine: {first}", "fix that line", "firmware")
    return Shim(root / "fw_unit")


@dataclass
class Supervised:
    """A run of the unit under its firmware: at each of the output's samples, the time, the bus,
    the pack's terminals, the output's current (A peak), and the firmware's state, cause and
    whether each stage may switch."""

    rows: dict[str, list[float]] = field(
        default_factory=lambda: {k: [] for k in ("t", "bus", "pack", "i_out", "state", "cause", "inverter", "stage")}
    )
    notes: list[str] = field(default_factory=list)

    def array(self, key: str) -> np.ndarray:
        return np.array(self.rows[key])


def _measured(parts: sb._Parts, off: bool) -> tuple[float, float, float]:
    """What the chip layer's ADC reads: the bus, the pack's terminals, the output's current."""
    hold, pack = parts.hold, parts.pack
    if isinstance(hold, sb._PackHold):
        v_pack = pack.e if off else parts.bus.v
    else:
        v_pack = pack.v(0.0 if off else hold.i_out)
    return parts.bus.v, v_pack, math.hypot(parts.output.ac.id, parts.output.ac.iq)


def supervised(unit: Unit, u: dict, shim: Shim, fault: str, seconds: float) -> Supervised:
    """The unit's stages on their bus through `seconds`, the firmware stepped at each of the
    output's samples and obeyed; `fault` injected (pack_cutoff: the pack's side of the bus stage
    opened at CUT_AT)."""
    parts = sb._parts(unit, u, sb.events_of(unit, u, charging=False), 1.0, 0)
    clock = sb._clock(parts, seconds)
    every = max(1, round(float(parts.output.ts or clock.h) / clock.h))
    link = own_loop.Link(shim.program, 4, 4, args=shim.args)
    out, status = Supervised(), np.array([0.0, 0.0, 0.0, 0.0])
    link.start(None)
    try:
        for k in range(clock.n):
            t = k * clock.h
            opened = fault == "pack_cutoff" and t >= CUT_AT
            if k % every == 0:
                measured = _measured(parts, opened)
                status = link.step([*measured, 1.0], t)
                for key, value in zip(out.rows, (t, *measured, *status), strict=True):
                    out.rows[key].append(float(value))
            _stepped_once(parts, clock, k, status, opened)
            if not math.isfinite(parts.bus.v) or parts.bus.v <= 0.0:
                out.notes.append(f"the bus fell to nothing at {t * 1e3:.1f} ms: the run stops")
                break
    finally:
        link.close()
    return out


def _stepped_once(parts: sb._Parts, clock: sb._Clock, k: int, status: np.ndarray, opened: bool) -> None:
    """One step of the fine grid, as shared_bus steps it, with the firmware's stages held off."""
    sb._sample(parts, clock, k, sum(s.i_bus for s in parts.drawn()) * parts.bus.v)
    sb._advance(parts, clock, k)
    if status[2] == 0.0:
        parts.output.i_bus = 0.0
    fed = status[3] != 0.0 and not opened
    i_src, g_src = (parts.hold.i_src, parts.hold.g_src) if fed else (0.0, 0.0)
    parts.bus.step(i_src, g_src, sum(s.i_bus for s in parts.drawn()), clock.h)


def left_out(fault: str, u: dict) -> str | None:
    """Why a unit fault does not apply here, or None where it does."""
    if fault == "grid_loss":
        if not u.get("grid"):
            return "the unit has no grid: there is none to lose"
        return "the unit's grid side is not on the shared bus's twin yet: its loss is run by the grid's own loops"
    if fault == "pv_step":
        if not u.get("solar"):
            return "the unit has no solar stage: there is no sun to step"
        return "the unit's solar stage is not on the shared bus's twin yet: its step is run by its own loops"
    return None
