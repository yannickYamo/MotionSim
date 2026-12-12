"""The user's own control law, in C, run closed loop against the design beside the lab's own.

`route` answers POST /api/control/own: the request a run takes (motor, conditions, device, the
scheme as tuned or edited, the test), with `files`, the user's C by name. The C keeps the
interface of the C exported for that scheme (`motionsim_ctrl.h`; it is added where the files
leave it out). Both runs step from the same start through the same test, against the same
plant, and are judged by the same verdict; the answer sets them side by side and names the
first place they part (control/codegen/own_loop.py).

Answered only where the engine runs on the user's machine: the C is compiled and run there.
The engine in the browser refuses it, in words.
"""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

from motionsim.control import report
from motionsim.control.codegen import check, generate
from motionsim.control.codegen.own_loop import AGREE, Broke, Link, built, first_difference, kernel_for, shared, sources
from motionsim.control.codegen.writer import Generated
from motionsim.control.kernel import Kernel
from motionsim.errors import Refusal
from motionsim.service.control.export_c import _design_lines, _without_handback
from motionsim.service.control.running import Ready, prepared, run_steps
from motionsim.service.workspace import Workspace

POINTS = 500  # instants of each run's traces in the answer, thinned as the lab's


def _local() -> None:
    """Refuse where the C cannot be compiled and run: the engine in the browser, or a machine
    whose pipes the run cannot wait on."""
    if sys.platform == "emscripten":
        raise Refusal(
            "running your own C needs the app on your machine", "start MotionSim with `motionsim app`", "files"
        )
    if sys.platform.startswith("win"):
        raise Refusal("running your own C needs a Linux or macOS machine for now", "run it there", "files")


def _answered(steps: Generator[dict, None, dict]) -> dict:
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def _side(answer: dict) -> dict:
    """One run as the comparison shows it: its level, its verdict and checks, its traces."""
    return {
        "level": answer["level"],
        "verdict": answer["verdict"],
        "checks": answer["checks"],
        "series": answer["series"],
        "timing": answer["timing"],
    }


def _ours(data: dict, workspace: Workspace, ready: Ready) -> tuple[dict, Kernel]:
    """The lab's own run, its kernel kept for the comparison."""
    made: list[Kernel] = []

    def keep(*args) -> Kernel:
        made.append(Kernel(*args))
        return made[-1]

    return _answered(run_steps(data, workspace, replace(ready, kernel=keep))), made[0]


def _theirs(data: dict, workspace: Workspace, given: dict[str, str], generated: Generated) -> tuple[dict, list[Kernel]]:
    """The same run with the user's law in place of the blocks: its answer, or its refusal
    where the loop ran away under it, with its kernel as far as it got."""
    made: list[Kernel] = []
    with tempfile.TemporaryDirectory(prefix="motionsim-own-") as where:
        program = built(given, generated, Path(where))
        n_back = len(generated.outputs) + len(generated.wires)
        link = Link(program, len(generated.inputs), n_back)
        try:
            again = replace(prepared(data, workspace), kernel=kernel_for(link, generated, made))
            answer = _answered(run_steps(data, workspace, again))
        except Broke:
            raise
        except Refusal as refused:
            answer = {"refused": {"refused": refused.reason, "fix": refused.fix, "field": refused.field}}
        finally:
            link.close()
    return answer, made


def _said(first: dict | None, ours: dict, theirs: dict) -> str:
    if "refused" in theirs:
        return f"Your C's run was refused: {theirs['refused']['refused']}."
    levels = f"the lab's run is judged {ours['level']}, yours {theirs['level']}"
    if first is None:
        return f"Your C steps as the lab's control does throughout, within {AGREE:g} of full scale; {levels}."
    if first["wire"] is None:
        return f"Your C's run ended at {first['t']:.6g} s, before the lab's; {levels}."
    return (
        f"The runs first part at t = {first['t']:.6g} s on {first['wire']}: {first['ours']:.6g} in the lab's run, "
        f"{first['theirs']:.6g} in yours, {first['share']:.3g} of its full scale; {levels}."
    )


def route(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/own: both runs side by side, judged alike, and their first difference."""
    _local()
    files = data.get("files")
    request = {k: v for k, v in data.items() if k != "files"}
    ready = prepared(request, workspace)
    check(ready.compiled)
    _without_handback(ready.compiled)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    given = sources(files, generated)
    wires = shared(generated)
    ours_answer, ours_kernel = _ours(request, workspace, ready)
    theirs_answer, made = _theirs(request, workspace, given, generated)
    first = None
    theirs: dict[str, Any]
    if "refused" in theirs_answer:
        theirs = dict(theirs_answer)
        if made:
            so_far = made[0].so_far()
            theirs["series"] = report.series(so_far, POINTS)
            first = first_difference(ours_kernel.so_far(), so_far, wires, ready.design)
    else:
        theirs = _side(theirs_answer)
        first = first_difference(ours_kernel.so_far(), made[0].so_far(), wires, ready.design)
    ours = _side(ours_answer)
    return {
        "scheme": ready.scheme.id,
        "label": ready.scheme.label,
        "test": ready.kind,
        "ours": ours,
        "theirs": theirs,
        "first_difference": first,
        "agree": AGREE,
        "compared": [name for name, _ in wires],
        "said": _said(first, ours, theirs),
        "taken": ours_answer.get("taken", []),
    }
