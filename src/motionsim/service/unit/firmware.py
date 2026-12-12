"""POST /api/unit/firmware/faults, the unit's counterpart of /api/control/firmware/faults (the
unit's request as its own routes take it): its supervising firmware (control/codegen/unit_firmware.py) against the twin of
its stages on their one bus, each fault of the unit's table injected and judged."""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np

from motionsim.control.codegen import fw_project, m4, pil
from motionsim.control.codegen import unit_firmware as uf
from motionsim.control.codegen.faults_firmware import Shim
from motionsim.power.system.model import Unit
from motionsim.service.control.own import _local
from motionsim.service.unit.model import unit_of
from motionsim.service.workspace import Workspace


def _crossing(t: np.ndarray, v: np.ndarray, level: float, at: float) -> float | None:
    """The first sample at or after `at` with v under `level`."""
    under = np.flatnonzero((t >= at) & (v < level))
    return float(t[under[0]]) if under.size else None


def _tripped(run: uf.Supervised) -> tuple[float | None, str | None, int]:
    t, state = run.array("t"), run.array("state")
    fault = np.flatnonzero(state == 3.0)
    if not fault.size:
        return None, None, -1
    k = int(fault[0])
    return float(t[k]), uf.CAUSES[int(run.rows["cause"][k])], k


def _pack_cutoff(run: uf.Supervised, found: dict[str, fw_project.Level], ts: float) -> dict:
    t = run.array("t")
    tripped, cause, k = _tripped(run)
    level = found["FW_U_BUS_UNDER"].value
    crossed = _crossing(t, run.array("bus"), level, uf.CUT_AT)
    limit = uf.PERIODS * ts
    after = None if tripped is None or crossed is None else tripped - crossed
    held_off = k >= 0 and all(run.rows["inverter"][j] == 0.0 and run.rows["stage"][j] == 0.0 for j in range(k, len(t)))
    why = []
    if tripped is None:
        why.append("the firmware never tripped")
    elif cause != "bus under":
        why.append(f"tripped on {cause}, not on bus under")
    if after is not None and not 0.0 <= after <= limit:
        why.append(f"tripped {after * 1e3:.4g} ms after the bus crossed {level:.4g} V, the limit {limit * 1e3:.4g} ms")
    if k >= 0 and not held_off:
        why.append("a stage switched again after the trip")
    return {
        "at": uf.CUT_AT, "expected": "both stages off", "limit": limit,
        "limit_said": f"both stages off within {uf.PERIODS} of the output's samples of the bus falling under {level:.4g} V",
        "tripped": tripped, "cause": cause, "reference": crossed, "after": after,
        "least_bus": float(run.array("bus").min()), "reached": not why, "why": why or None,
    }  # fmt: skip


def _load_step(run: uf.Supervised, found: dict[str, fw_project.Level]) -> dict:
    tripped, cause, _ = _tripped(run)
    peak = float(run.array("i_out").max())
    over = found["FW_U_OUTPUT_OVER"].value
    why = None if tripped is None else f"tripped at {tripped:.4g} s on {cause}"
    return {
        "at": 0.02, "expected": "switching", "limit": None,
        "limit_said": f"no trip through both steps, the output's current under {over:.4g} A",
        "tripped": tripped, "cause": cause, "peak": peak, "least_bus": float(run.array("bus").min()),
        "reached": tripped is None and peak < over, "why": why,
    }  # fmt: skip


def _fault(fault: str, unit: Unit, u: dict, program: Shim, found: dict) -> dict:
    head = {"fault": fault, "title": uf.TITLES[fault]}
    why = uf.left_out(fault, u)
    if why is not None:
        return head | {"applies": False, "why": why}
    seconds = uf.RUN if fault == "pack_cutoff" else uf.STEP_RUN
    run = uf.supervised(unit, u, program, fault, seconds)
    ts = float(run.rows["t"][1] - run.rows["t"][0])
    judged = _pack_cutoff(run, found, ts) if fault == "pack_cutoff" else _load_step(run, found)
    every = max(1, len(run.rows["t"]) // 400)
    series = {k: v[::every] for k, v in run.rows.items()}
    return head | {"applies": True, **judged, "notes": run.notes, "series": series}


def _ran_on(core: str) -> str:
    if core == m4.CORE:
        return "The supervisor ran on an emulated Cortex-M4, its chip layer the shim's."
    return "The supervisor ran on this machine, through a shim."


def route(data: dict, ws: Workspace) -> dict:
    """The unit's supervising firmware against the twin of its stages, its fault table."""
    _local()
    core = pil.core_of(data)
    unit, u = unit_of({k: v for k, v in data.items() if k != "core"}, ws)
    levels = uf.levels(unit)
    found = {x.name: x for x in levels}
    with tempfile.TemporaryDirectory(prefix="motionsim-fw-unit-") as where:
        program = uf.built(uf.project(levels), Path(where), core)
        rows = [_fault(f, unit, u, program, found) for f in uf.UNIT]
    run = [r for r in rows if r["applies"]]
    missed = [r["title"] for r in run if not r["reached"]]
    said = f"{len(run) - len(missed)} of {len(run)} faults reach their safe state within their limit"
    return {
        "kind": "unit",
        "chip": {
            "id": fw_project.CHIP,
            "kind": fw_project.KIND,
            "files": sorted(f"firmware/{fw_project.CHIP}/{name}" for name in uf.project(levels)),
            "built": False,
        },
        "target": {"kind": "emulated", "core": core, "said": _ran_on(core)},
        "levels": [{"name": x.name, "value": x.value, "unit": x.unit, "source": x.source} for x in levels],
        "matched": {
            "first_difference": None,
            "said": "the stages' own laws are the twin's here: the supervisor has no law of its own to match, "
            "and is judged with no fault by never tripping through the load's steps",
        },
        "faults": rows,
        "said": said + (f"; missed: {', '.join(missed)}" if missed else "") + ". " + _ran_on(core),
    }
