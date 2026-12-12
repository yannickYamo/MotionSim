"""What every family of the verdict is made with: a finding and its parts, a figure said in
words, and the way to a scheme's blocks, its levers and the rate it switches at."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from motionsim.control.blocks import SPEED_REGULATORS
from motionsim.text import said as said_number

GOOD, IMPROVE, NOTE = "good", "improve", "note"

NO_OVERSHOOT = 5e-4  # of the step: below this an overshoot is not one

# The tests in which a wider phase-locked loop was seen to bring the observer's error down
# (×0.5 and ×2 on every observer, start and speed step); at a steady hold it does not move it.
# They are also the tests that move the drive, costed over the whole run.
TRANSIENT_TESTS = ("start", "speed_step", "load_step", "torque_step")


@dataclass(frozen=True)
class Grade:
    """How a finding is judged: good, to improve or a note, and how much it matters (0 to 3
    in a run's own findings; the DC link's go to 5). The findings are ranked by it."""

    tag: str
    severity: int


@dataclass(frozen=True)
class Advice:
    """What to do about a finding: the lever that moves it, where the scheme has one, and what
    moving it does, in words. Either may be left out: a way a figure moves with no setting to
    move it by, or a setting that needs no more said."""

    lever: dict | None = None
    expect: str | None = None


def _n(x: float, digits: int = 3) -> str:
    return said_number(x, digits)


def _hz(f: float) -> str:
    return f"{_n(f / 1000.0)} kHz" if abs(f) >= 1000.0 else f"{_n(f)} Hz"


def _pc(share: float) -> str:
    if abs(share) < NO_OVERSHOOT:
        return "0%"
    return f"{_n(100.0 * share, 2 if abs(share) < 0.1 else 3)} %"


def _ms(t: float) -> str:
    return f"{_n(1000.0 * t)} ms" if t < 1.0 else f"{_n(t)} s"


def _rpm(w: float) -> str:
    return f"{_n(w * 30.0 / math.pi)} rpm"


def _num(x: Any) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _finding(
    ident: str, topic: str, grade: Grade, said: str, advice: Advice | None = None, head: str | None = None
) -> dict:
    """A finding as plain data, in the shape the module's own words give (verdict.py). What it
    changed against is filled in later, where a figure of its kind moved."""
    advice = advice or Advice()
    return {
        "id": ident,
        "topic": topic,
        "tag": grade.tag,
        "severity": grade.severity,
        "said": said,
        "head": head,
        "lever": advice.lever,
        "expect": advice.expect,
        "change": None,
    }


def _block(q: dict, *, kind: str | None = None, loop: str | None = None, prefix: str | None = None) -> dict | None:
    for b in q.get("blocks") or []:
        if kind and b.get("kind") == kind:
            return b
        if loop and b.get("loop") == loop:
            return b
        if prefix and str(b.get("kind", "")).startswith(prefix):
            return b
    return None


def _lever(block: dict | None, param: str, direction: str, to: Any = None) -> dict | None:
    if block is None or param not in (block.get("params") or {}):
        return None
    return {"kind": "block", "block": block["name"], "param": param, "direction": direction, "to": to}


def _by_speed(q: dict) -> bool:
    """Whether the scheme closes a speed loop (and is given speed tests), or takes a torque."""
    return any(_block(q, kind=k) is not None for k in SPEED_REGULATORS)


def _without_carrier(q: dict) -> bool:
    """A scheme that drives the legs' states itself: no modulator, no carrier."""
    return (q.get("scheme") or {}).get("actuation") == "states" or _block(q, kind="modulator") is None


def _switching_rate(q: dict) -> tuple[float | None, bool]:
    """Hz the stage really switches at, and whether that is the run's own measure (a scheme
    with no carrier, or one that sets its own period) rather than the design's figure."""
    fsw, f_mean = _num(q.get("f_sw")), _num(q.get("f_switch_mean"))
    own = _without_carrier(q) or _block(q, kind="variable_frequency") is not None
    if own and f_mean:
        return f_mean, True
    return fsw, False


def _per_khz(switching: float | None, q: dict) -> str:
    f, measured = _switching_rate(q)
    if not switching or not f:
        return ""
    rate = f" of its measured {_hz(f)}" if measured else " of switching frequency"
    return f"{_n(switching / f * 1000.0, 2)} W per kHz{rate}"
