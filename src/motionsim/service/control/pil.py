"""Processor in the loop: the scheme's control law on a target, stepped across the link through
the lab's own test, judged as the lab's run is, beside it (control/codegen/pil.py).

`route` answers POST /api/control/pil: the request a lab run takes, with `target` ("emulated",
the default), `core` ("cortex-m4" or "host"; by default the Cortex-M4 where its toolchain and
emulator are here) and, optionally, `files`: the user's own C keeping the exported interface.
Without files the target runs the C exported for the scheme. The answer is own_loop's comparison
(both runs, their verdicts, where they first part) with what each step took on the target.

Answered only where the engine runs on the user's machine; the browser's engine refuses it.
"""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from motionsim.control import report
from motionsim.control.codegen import check, generate, pil
from motionsim.control.codegen.own_loop import Broke, first_difference, kernel_for, shared, sources
from motionsim.control.codegen.writer import Generated
from motionsim.control.kernel import Kernel
from motionsim.errors import Refusal
from motionsim.service.control.export_c import _design_lines, _without_handback
from motionsim.service.control.own import POINTS, _answered, _local, _ours, _side
from motionsim.service.control.running import Ready, prepared, run_steps
from motionsim.service.workspace import Workspace


def _on_target(
    data: dict, workspace: Workspace, ready: Ready, given: dict[str, str], generated: Generated, core: str
) -> tuple[dict, list[Kernel], dict]:
    """The lab's run with the law on the target: its answer (or its refusal where the loop ran
    away under it), its kernel as far as it got, and the target's step times."""
    made: list[Kernel] = []
    with tempfile.TemporaryDirectory(prefix="motionsim-pil-") as where:
        board = pil.built(core, given, generated, (ready.ctx.ts0, ready.ctx.delay), Path(where))
        link = pil.PilLink(board.started())
        try:
            hello = pil.checked_hello(link.target, generated, board.names)
            try:
                again = replace(prepared(data, workspace), kernel=kernel_for(link, generated, made))
                answer = _answered(run_steps(data, workspace, again))
            except Broke:
                raise
            except Refusal as refused:
                answer = {"refused": {"refused": refused.reason, "fix": refused.fix, "field": refused.field}}
        finally:
            link.close()
    times = pil.step_times(link.ticks, hello.tick_hz, ready.ctx.ts0, core)
    return answer, made, times | {"real_bytes": hello.real, "retried": link.target.retried}


def _took(times: dict) -> str:
    """What a step took on the target, said as what it is: instructions on the emulated core (the
    least time at the chip's clock), the host's own time on this machine's."""
    if times.get("measured") == "instructions":
        return (
            f"a step ran {times['instructions_median']} instructions on the emulated Cortex-M4 "
            f"({times['instructions_worst']} at the most, counted to {times['instructions_within']}; the emulator "
            f"counts instructions, not cycles): at least {times['median_us']:.3g} µs at the chip's "
            f"{times['tick_hz'] / 1e6:g} MHz, {times['share_median']:.1%} of the period"
        )
    return (
        f"a step took {times['median_us']:.3g} µs on the target ({times['share_median']:.1%} of the period), "
        f"{times['worst_us']:.3g} µs at the most ({times['share_worst']:.1%})"
    )


def _said(first: dict | None, ours: dict, theirs: dict, times: dict, agree: float) -> str:
    if "refused" in theirs:
        return f"The run on the target was refused: {theirs['refused']['refused']}."
    took = _took(times)
    levels = f"the lab's run is judged {ours['level']}, the target's {theirs['level']}"
    if first is None:
        single = times.get("measured") == "instructions"
        within = f"within {agree:g} of full scale" + (" (in single precision, the lab in double)" if single else "")
        return f"The law on the target steps as the lab's control does throughout, {within}; {levels}; {took}."
    if first["wire"] is None:
        return f"The target's run ended at {first['t']:.6g} s, before the lab's; {levels}; {took}."
    return (
        f"The runs first part at t = {first['t']:.6g} s on {first['wire']}: {first['ours']:.6g} in the lab's run, "
        f"{first['theirs']:.6g} on the target, {first['share']:.3g} of its full scale; {levels}; {took}."
    )


def route(data: dict, workspace: Workspace) -> dict:
    """POST /api/control/pil: the lab's run and the run with the law on the target, judged
    alike, their first difference, and what each step took on the target."""
    _local()
    target = pil.target_of(data)
    core = pil.core_of(data)
    agree = pil.agree_for(core)
    request = {k: v for k, v in data.items() if k not in ("files", "target", "core")}
    ready = prepared(request, workspace)
    check(ready.compiled)
    _without_handback(ready.compiled)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    files = data.get("files") or {"motionsim_ctrl.c": generated.source}
    given = sources(files, generated)
    wires = shared(generated)
    ours_answer, ours_kernel = _ours(request, workspace, ready)
    theirs_answer, made, times = _on_target(request, workspace, ready, given, generated, core)
    first = None
    theirs: dict[str, Any]
    if "refused" in theirs_answer:
        theirs = dict(theirs_answer)
        if made:
            theirs["series"] = report.series(made[0].so_far(), POINTS)
            first = first_difference(ours_kernel.so_far(), made[0].so_far(), wires, ready.design, agree)
    else:
        theirs = _side(theirs_answer)
        first = first_difference(ours_kernel.so_far(), made[0].so_far(), wires, ready.design, agree)
    ours = _side(ours_answer)
    return {
        "scheme": ready.scheme.id,
        "label": ready.scheme.label,
        "test": ready.kind,
        "target": {"kind": target, "core": core, **{k: times.pop(k) for k in ("real_bytes", "retried")}},
        "ours": ours,
        "theirs": theirs,
        "first_difference": first,
        "agree": agree,
        "compared": [name for name, _ in wires],
        "step_time": times,
        "said": _said(first, ours, theirs, times, agree),
        "taken": ours_answer.get("taken", []),
    }
