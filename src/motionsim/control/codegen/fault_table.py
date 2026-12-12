"""The table of faults the firmware is run against in the twin, and the verdict on each: the safe
state it must reach, the limit it must reach it within, and whether it did.

A drive's faults, each at the design point, the speed held by the shaft's inertia through the
milliseconds that matter (the lab's trip test, scenario._trip, with the lab's own trip taken out):

- an open switch: leg a's high switch fails open (faults.py); the firmware's check of the phase
  currents' means over a turn trips it, the safe state chosen by speed;
- an encoder loss: the encoder freezes (faults.py); the firmware's plausibility check of the
  active flux against it trips it, coasting (gates off) under the speed where the magnet's
  voltage passes the link, shorted (braked) above it;
- an overcurrent: leg a's gate held on from the instant, as a driver stuck on: the current runs
  up past the trip level; every gate off within two PWM periods of the current crossing it;
- braking into a full pack: the motor brakes at its design torque and the pack takes no charge:
  the link is its capacitor alone above the pack's voltage; the three low switches on within two
  periods of the link crossing the overvoltage level, the link's peak under the switch's rating;
- a load step (the lab's own test): no trip, the safe state being to go on running.

A unit's faults (the pack's cut-off, the grid's loss, a step of the sun, a load step) are judged on
the unit's own run (unit_faults.py); where a fault does not apply it is left out, with why.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from motionsim.control.codegen.faults_firmware import CAUSES, GATES, SWITCHING, Injected
from motionsim.control.codegen.fw_project import Level
from motionsim.control.faults import AGREE, RUNNING
from motionsim.control.kernel import SoFar
from motionsim.control.presets import Design
from motionsim.control.safestate import bridge_speed
from motionsim.control.scenario import _encoded
from motionsim.control.scheme import Scheme

DRIVE = ("open_switch", "encoder", "overcurrent", "full_pack", "load_step")
UNIT = ("pack_cutoff", "grid_loss", "pv_step", "unit_load_step")
TITLES = {
    "open_switch": "an open switch",
    "encoder": "an encoder loss",
    "overcurrent": "an overcurrent",
    "full_pack": "braking into a full pack",
    "load_step": "a load step",
    "pack_cutoff": "the pack's cut-off",
    "grid_loss": "the grid's loss",
    "pv_step": "a step of the sun",
    "unit_load_step": "a load step",
}
PERIODS = 2  # PWM periods within which a trip on a level puts the gates where they must be
LINK_RIPPLE = 0.01  # of the supply: the link's switching ripple a bank is sized to hold at the design current


def link_capacitance(design: Design) -> float:
    """F, the link's capacitance taken: the bank that holds the switching ripple within LINK_RIPPLE
    of the supply at the design current, i/(8 f v)."""
    return design.i_design / (8.0 * design.f_sw * LINK_RIPPLE * design.v_dc)


@dataclass(frozen=True)
class Planned:
    """One fault as it is run: the lab's test asked, and what the twin does."""

    id: str
    scenario: dict
    kind: str  # Injected's


def planned(fault: str, design: Design) -> Planned:
    """The lab's test each drive fault is run in, at the design point."""
    held = {"kind": "trip", "rpm": design.rpm, "torque": design.torque, "shaft": "held", "safe": "hybrid"}
    if fault == "open_switch":
        return Planned(fault, held | {"cause": "open_switch"}, "open_switch")
    if fault == "encoder":
        return Planned(fault, held | {"cause": "encoder"}, "encoder")
    if fault == "overcurrent":
        return Planned(fault, held | {"cause": "protection"}, "stuck_gate")
    if fault == "full_pack":
        return Planned(fault, held | {"cause": "protection", "torque": -design.torque}, "full_pack")
    return Planned(fault, {"kind": "load_step"}, "load_step")


def left_out(fault: str, scheme: Scheme, design: Design) -> str | None:
    """Why a drive fault does not apply, or None where it does."""
    if fault == "encoder" and not _encoded(scheme):
        return "the scheme reads no encoder: there is none to lose"
    if fault == "load_step" and not scheme.reads("cmd.speed"):
        return "the scheme takes a torque, not a speed: the load's step is the speed loop's to hold"
    if fault in ("open_switch", "encoder", "overcurrent", "full_pack") and design.rpm == 0:
        return "the design point stands still: the fault is judged at speed"
    return None


def injected(plan: Planned, asked: dict, design: Design) -> Injected:
    at = float(asked.get("t_trip", asked.get("t_step", math.inf)))
    if plan.kind == "full_pack":
        return Injected(plan.kind, at, link_capacitance(design), design.v_dc)
    return Injected(plan.kind, at)


def _expected(fault: str, design: Design) -> str:
    """The gates the fault must end in."""
    if fault == "overcurrent":
        return "off"
    if fault == "full_pack":
        return "short"
    if fault == "load_step":
        return "switching"
    w_e = abs(design.rpm) * math.pi / 30.0 * design.pole_pairs
    return "short" if w_e > bridge_speed(design.psi, design.v_dc, design.v_drop) else "off"


CAUSED = {"open_switch": "open phase", "encoder": "encoder", "overcurrent": "overcurrent", "full_pack": "overvoltage"}


def _limit(fault: str, design: Design, ts: float) -> tuple[float, str]:
    """s after its reference instant within which the safe state is to be reached, in words."""
    w_e = max(abs(design.rpm) * math.pi / 30.0 * design.pole_pairs, 1e-9)
    if fault == "overcurrent":
        return PERIODS * ts, f"every gate off within {PERIODS} PWM periods of the current crossing the trip level"
    if fault == "full_pack":
        return PERIODS * ts, f"the low switches on within {PERIODS} PWM periods of the link crossing the trip level"
    if fault == "encoder":
        limit = 2.0 * AGREE / w_e + (RUNNING + 2) * ts
        return limit, "tripped within the time the rotor turns twice the check's 30 degrees, and its periods running"
    if fault == "open_switch":
        turns = 3.0
        return turns * 2.0 * math.pi / w_e, (
            "tripped within three electrical turns of the fault: one for the check to read, one for it to hold "
            "through (a step of the current passes in one), one of room"
        )
    return math.inf, "no trip through the step, every phase current under the trip level"


def _crossing(seen: SoFar, corners: np.ndarray, level: float, at: float) -> float | None:
    """s, the first instant from `at` a phase current passes the level: between samples where the
    run kept its edges, else at a sample."""
    if corners.size:
        after = corners[corners[:, 0] >= at - 1e-12]
        past = np.nonzero(np.max(np.abs(after[:, 1:4]), axis=1) > level)[0]
        if past.size:
            return float(after[past[0], 0])
    i = np.max(np.abs(np.column_stack([seen.wire(f"plant.i_{x}") for x in "abc"])), axis=1)
    past = np.nonzero((seen.time >= at - 1e-12) & (i > level))[0]
    return float(seen.time[past[0]]) if past.size else None


def _reference(fault: str, seen: SoFar, corners: np.ndarray, at: float, levels: dict[str, Level]) -> float | None:
    """s, what the limit is counted from: the fault's instant, or the crossing of a level."""
    if fault == "overcurrent":
        return _crossing(seen, corners, levels["FW_I_TRIP"].value, at)
    if fault == "full_pack":
        v = seen.wire("plant.v_dc")
        past = np.nonzero((seen.time >= at - 1e-12) & (v > levels["FW_V_OVER"].value))[0]
        return float(seen.time[past[0]]) if past.size else None
    return at


@dataclass(frozen=True)
class Ran:
    """A fault's run: what was seen, the edges kept, and why the twin stopped it, if it did."""

    seen: SoFar
    corners: np.ndarray
    stopped: str | None
    at: float
    v_max: float  # V, the switch's rating


def judged(fault: str, run: Ran, design: Design, levels: dict[str, Level], ts: float) -> dict:
    """The verdict on one fault: reached or not, when, against what limit, and why not."""
    seen = run.seen
    gates, cause = seen.wire("firmware.gates"), seen.wire("firmware.cause")
    tripped = np.nonzero(gates != SWITCHING)[0]
    t_trip = float(seen.time[tripped[0]]) if tripped.size else None
    expected, (limit, limit_said) = _expected(fault, design), _limit(fault, design, ts)
    out = {
        "fault": fault,
        "title": TITLES[fault],
        "at": run.at,
        "expected": expected,
        "limit": limit if math.isfinite(limit) else None,
        "limit_said": limit_said,
        "tripped": t_trip,
        "cause": CAUSES[int(cause[tripped[0]])] if tripped.size else None,
        "gates": GATES[int(gates[-1])] if gates.size else None,
    }
    if fault == "load_step":
        peak = float(np.max(np.abs(np.column_stack([seen.wire(f"plant.i_{x}") for x in "abc"]))))
        ok = t_trip is None and run.stopped is None and peak < levels["FW_I_TRIP"].value
        why = None if ok else (run.stopped or f"tripped at {t_trip} s on {out['cause']}")
        return out | {"reference": None, "after": None, "peak": peak, "reached": ok, "why": why}
    ref = _reference(fault, seen, run.corners, run.at, levels)
    after = None if t_trip is None or ref is None else t_trip - ref
    peak_v = float(np.max(seen.wire("plant.v_dc")))
    reasons = _missed(fault, out, after, limit, run, peak_v)
    return out | {"reference": ref, "after": after, "peak_v": peak_v, "reached": not reasons, "why": reasons or None}


def _missed(fault: str, out: dict, after: float | None, limit: float, run: Ran, peak_v: float) -> list[str]:
    """Each way the safe state was missed, in words."""
    reasons = []
    if run.stopped is not None:
        reasons.append(f"the twin stopped the run: {run.stopped}")
    if out["tripped"] is None:
        reasons.append("the firmware never tripped")
    elif after is None or after > limit + 1e-12 or after < -1e-12:
        reasons.append(f"tripped {after if after is None else f'{after * 1e3:.4g} ms'} after, the limit "
                       f"{limit * 1e3:.4g} ms")  # fmt: skip
    if out["cause"] is not None and out["cause"] != CAUSED[fault]:
        reasons.append(f"tripped on {out['cause']}, not on {CAUSED[fault]}")
    if out["gates"] is not None and out["tripped"] is not None and out["gates"] != out["expected"]:
        reasons.append(f"the gates ended {out['gates']}, not {out['expected']}")
    if fault == "full_pack" and peak_v >= run.v_max:
        reasons.append(f"the link reached {peak_v:.4g} V, past the switch's {run.v_max:.4g} V")
    return reasons
