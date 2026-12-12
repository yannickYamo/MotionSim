"""The firmware against the twin: the scheme's firmware project (control/codegen/fw_project.py),
its application layer compiled here with a shim for its chip layer, run with no fault beside the
lab's own run, then through the table of faults (control/codegen/fault_table.py), each judged by
whether it reached its safe state within its limit.

`route` answers POST /api/control/firmware/faults: the request a lab run takes (motor, conditions,
device, the scheme as tuned or edited); `seeded` names a mutation of the firmware to run instead
(fw_project.SEEDED), which the table is to catch. A unit (`unit` in the request) is answered by
service/unit/firmware.py.

Answered only where the engine runs on the user's machine: the firmware is compiled and run there.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np

from motionsim.control import report
from motionsim.control.codegen import check, fault_table, fw_project, generate, m4, pil
from motionsim.control.codegen import faults_firmware as fwf
from motionsim.control.codegen.own_loop import first_difference, shared
from motionsim.control.codegen.writer import Generated
from motionsim.control.kernel import Kernel
from motionsim.control.plant import Plant
from motionsim.service.control.export_c import _design_lines, _without_handback, firmware_of
from motionsim.service.control.own import _local
from motionsim.service.control.running import Ready, prepared
from motionsim.service.workspace import Workspace

POINTS = 400  # instants of each fault's traces in the answer, thinned as the lab's
SHOWN = ("plant.i_", "plant.v_dc", "plant.omega_m", "firmware.")
TAKEN = 25.0  # degC, the stage's temperature where the design gives no heatsink's


def _plant(ready: Ready) -> Plant:
    planned = ready.planned
    return Plant(ready.machine, planned.shaft.inertia, planned.shaft.load, planned.held, ready.inverter.r_on,
                 ready.coupling)  # fmt: skip


def _temperature(ready: Ready) -> float:
    stage = ready.design.stage
    return float(stage.t_sink) if stage is not None else TAKEN


def _firmware_run(ready: Ready, program: fwf.Shim, generated: Generated, injected: fwf.Injected):
    """The test with the firmware in place of the blocks: its kernel, and why the twin stopped it."""
    made: list[fwf.FirmwareKernel] = []
    link = fwf.link_for(program, generated)
    try:
        make = fwf.kernel_for(link, generated, injected, _temperature(ready), made)
        kernel = make(ready.compiled, ready.ctx, _plant(ready), ready.inverter, ready.planned.test)
        stopped = fwf.stepped(kernel)
    finally:
        link.close()
    return kernel, stopped


def _matched(request: dict, ws: Workspace, program: fwf.Shim, generated: Generated) -> dict:
    """With no fault, the firmware in RUN beside the lab's own run of the scheme's test."""
    ready = prepared(request, ws)
    ours = Kernel(ready.compiled, ready.ctx, _plant(ready), ready.inverter, ready.planned.test)
    fwf.stepped(ours)
    again = prepared(request, ws)
    theirs, stopped = _firmware_run(again, program, generated, fwf.Injected())
    wires = shared(generated)
    agree = pil.agree_for(program.core)
    first = first_difference(ours.so_far(), theirs.so_far(), wires, ready.design, agree)
    tripped = [k for k, g in enumerate(theirs.status.gates) if g != fwf.SWITCHING]
    if first is None:
        said = f"With no fault the firmware steps as the lab's control does throughout the {ready.kind} test, "
        said += f"within {agree:g} of full scale, and never leaves RUN."
    elif first["wire"] is None:
        said = f"The firmware's run ended at {first['t']:.6g} s, before the lab's" + (
            f": {stopped}." if stopped else "."
        )
    else:
        said = (
            f"The firmware first parts from the lab's run at t = {first['t']:.6g} s on {first['wire']}, "
            f"{first['share']:.3g} of its full scale"
            + (f"; it tripped on {fwf.CAUSES[int(theirs.status.cause[tripped[0]])]}." if tripped else ".")
        )
    return {"test": ready.kind, "first_difference": first, "agree": agree, "compared": [n for n, _ in wires],
            "said": said}  # fmt: skip


def _fault(fault: str, request: dict, ws: Workspace, program: fwf.Shim, generated: Generated, levels: dict) -> dict:
    """One fault of the drive's table, run and judged."""
    design = prepared(request, ws).design
    plan = fault_table.planned(fault, design)
    ready = prepared(request | {"scenario": plan.scenario}, ws)
    injected = fault_table.injected(plan, ready.asked, design)
    kernel, stopped = _firmware_run(ready, program, generated, injected)
    seen = kernel.seen()
    corners = np.array(kernel.corners, dtype=float).reshape(-1, 9)
    device = ready.rest.get("device")
    v_max = math.inf if device is None else float(device.ratings.v_max)  # no switch chosen: none to pass
    run = fault_table.Ran(seen, corners, stopped, injected.at, v_max)
    out = fault_table.judged(fault, run, design, levels, ready.ctx.ts0)
    return {"applies": True, **out, "test": ready.kind, "series": report.series(seen, POINTS, SHOWN)}


def _said(rows: list[dict], matched: dict, core: str) -> str:
    run = [r for r in rows if r["applies"]]
    missed = [r["title"] for r in run if not r["reached"]]
    head = f"{len(run) - len(missed)} of {len(run)} faults reach their safe state within their limit"
    tail = f"; missed: {', '.join(missed)}" if missed else ""
    return f"{head}{tail}. {matched['said']} {ran_on(core)}"


def ran_on(core: str) -> str:
    """Where the firmware ran, in a sentence."""
    if core == m4.CORE:
        return (
            "The application layer and the law ran on an emulated Cortex-M4 in single precision; the chip layer "
            "(fw_chip.c) is built and linked, not run: the emulator has not the chip's timer and ADCs."
        )
    return "The application layer and the law ran on this machine in double precision, through a shim."


def _levels(made: fw_project.Made) -> list[dict]:
    return [{"name": x.name, "value": x.value, "unit": x.unit, "source": x.source} for x in made.levels]


def drive(data: dict, ws: Workspace) -> dict:
    """The drive's firmware: its project, its match with the lab, and its fault table."""
    request = {k: v for k, v in data.items() if k not in ("seeded", "core")}
    core = pil.core_of(data)
    ready = prepared(request, ws)
    check(ready.compiled)
    _without_handback(ready.compiled)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    made = firmware_of(ready, generated)
    seeded = data.get("seeded")
    if seeded is not None:
        made = fw_project.seeded(made, str(seeded))
    levels = {x.name: x for x in made.levels}
    rows: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="motionsim-fw-") as where:
        program = fwf.built(made, generated, generated.source, Path(where), core)
        matched = _matched(request, ws, program, generated)
        for fault in fault_table.DRIVE:
            why = fault_table.left_out(fault, ready.scheme, ready.design)
            if why is not None:
                rows.append({"fault": fault, "title": fault_table.TITLES[fault], "applies": False, "why": why})
                continue
            rows.append(_fault(fault, request, ws, program, generated, levels))
    return {
        "kind": "drive",
        "scheme": ready.scheme.id,
        "label": ready.scheme.label,
        "chip": fw_project.chip_said(made, generated),
        "seeded": seeded,
        "target": {"kind": "emulated", "core": core, "said": ran_on(core)},
        "levels": _levels(made),
        "modes": [{"mode": m, "what": what, "bench": list(bench)} for m, what, bench in fw_project.MODES],
        "matched": matched,
        "faults": rows,
        "said": _said(rows, matched, core),
    }


def route(data: dict, ws: Workspace) -> dict:
    """POST /api/control/firmware/faults: the drive's firmware and its fault table (a unit's is
    POST /api/unit/firmware/faults, service/unit/firmware.py)."""
    _local()
    return drive(data, ws)
