"""The so-what of a run: a short ranked list of findings on the design's quality, each a fact
with its number, said to be good or to be improved, with the lever that moves it and the way
it moves; and a one- or two-sentence summary made from the first good and the first to
improve. Everything here is worked out from figures the run and the linear analysis already
give (`quality`, below), deterministically: nothing is simulated and nothing is guessed.

Every claim is made for the scheme and the test it is about. A lever is only ever a setting the
scheme has (a predictive controller has no Kp,q, direct torque control no carrier), and the
way it is said to move a figure is the way it was seen to move it on this tool's own runs (the
tests that hold it are in tests/test_control_verdict_truth.py). A test that did not reach its
target in the run is said to be so, and is not judged as if it were over.

`quality` is plain data, so that a run kept on the page can be judged again, and set beside
another, with no design at hand:

    {"scheme": {"id", "label", "update", "actuation", "pwm"}, "test": kind, "fidelity",
     "f_control", "f_sw", "f_out", "carrier_ratio",            at the highest speed the run reached
     "loops": {"current": loop | null, "speed": loop | null},   loop = {"phase_deg", "gain_db",
              "crossover_hz", "bandwidth_hz", "stable"}         (the q axis for the current)
     "tuned": {"id", "loops": {...}, "edits": [{"block", "param", "tuned", "now"}]} | null,
     "loss": {"total", "conduction", "switching"}, "f_switch_mean",
     "tj": {"peak", "high", "max", "swing"},          high: the top of the thermal assumptions' range
     "ripple": {"thd", "pp", "fundamental", "torque_pp", "torque_mean"} | null,   a hold only
     "step": the run's `step` | null,       read on its switching-period mean (metrics.step_response)
     "limited": [{"block", "kind", "share", "at"?}], "anti_windup": {block: bool},
     "sensing": {"angle_error_rms", "from", ...} | null,     once the scheme is on its observer
     "checks": [{"level", "topic", "message", "field"}],       those that are not ok
     "stability": {"linear_stable", "loop", "said"},
     "blocks": [{"name", "kind", "title", "loop", "params": {name: value}}],
     "pulsed": {"held", "rating", "overshoot", "measured", ...} | null,  the run's `pulsed`
     "floor": {"rpm", "hardware_rpm", "design_rpm", "handback_rpm", "motion", ...} | null,
                                                    the run's `floor`, a scheme with an observer
     "window": the run's `window` | null,             a window of a motion
     "trip": the run's `trip` | null,                 a trip at speed
     "salient": bool}                                 the motor's magnets buried (Ld != Lq)

The thresholds are those of established practice, each cited where it is set. A finding:

    {"id", "topic", "tag": "good" | "improve" | "note", "severity": 0..3, "said", "head",
     "lever": {"kind": "block", "block", "param", "direction": "raise" | "lower" | "set",
               "to": value | null}
              | {"kind": "scheme", "to": preset id} | {"kind": "test", "param"}
              | {"kind": "design", "param": "f_sw"} | {"kind": "tuned"} (back to the scheme as tuned)
              | null,
     "expect": what moving the lever does, in words | null,
     "change": {"was", "now", "unit", "against": "tuned" | "before", "better": bool | null,
                "said"} | null}

A note is a caveat on the figures (a datasheet scaled past its own data), not a change to the
design: it is listed after the rest and never makes the summary. `head` is the finding said in
a clause for the summary, so that the summary does not repeat the row below it word for word.

The work is shared out by what a finding is about, one module a family: verdict_loops.py the
loops' margins and the carrier, verdict_step.py a step and a motion followed, verdict_ripple.py
the ripple, verdict_loss.py the device loss, verdict_junction.py the junction and the pulsed
rating, verdict_limited.py a limit held, verdict_sensing.py the angle and the shunts,
verdict_floor.py an observer's floor, verdict_trip.py a trip at speed, verdict_checks.py the
run's own checks, verdict_link.py the DC link, verdict_chip.py the control step on the chip;
verdict_change.py has what moved, and verdict_summary.py the summary's words. verdict_finding.py is what they all are made with. Here
they are put together, ranked, and every name is to be had from here.
"""

from __future__ import annotations

import hashlib
import json

from motionsim.control.verdict_change import _change, _edit_said, _edits_finding, changes
from motionsim.control.verdict_checks import _checks
from motionsim.control.verdict_chip import _chip_step
from motionsim.control.verdict_finding import GOOD, IMPROVE, NOTE
from motionsim.control.verdict_floor import _floor
from motionsim.control.verdict_junction import _junction, _pulsed
from motionsim.control.verdict_limited import _limited
from motionsim.control.verdict_link import link_findings
from motionsim.control.verdict_loops import _carrier, _current_loop, _speed_loop, _stability
from motionsim.control.verdict_loss import _loss, _predictive
from motionsim.control.verdict_ripple import _ripple
from motionsim.control.verdict_sensing import _injection, _sensing, _shunt
from motionsim.control.verdict_step import _disturbance, _step, _window
from motionsim.control.verdict_summary import summary
from motionsim.control.verdict_trip import TRIP_TOPICS, _trip, _trip_fall

# What is had from here: the verdict's own functions and its tags, and the few steps the tests
# call by name.
__all__ = [
    "GOOD",
    "IMPROVE",
    "NOTE",
    "_change",
    "_disturbance",
    "_edit_said",
    "_ripple",
    "_speed_loop",
    "_trip_fall",
    "changes",
    "findings",
    "judge",
    "key_of",
    "summary",
]

MOST_FINDINGS = 8
MOST_NOTES = 2


FINDERS = (
    _stability,
    _checks,
    _current_loop,
    _speed_loop,
    _step,
    _limited,
    _ripple,
    _loss,
    _junction,
    _carrier,
    _sensing,
    _injection,
    _shunt,
    _predictive,
    _floor,
    _window,
    _pulsed,
    _trip,
    link_findings,
    _chip_step,
)


def findings(q: dict, before: dict | None = None) -> tuple[list[dict], list[dict]]:
    """The ranked findings, and every figure that moved."""
    found: list[dict] = []
    for finder in FINDERS:
        found += finder(q)
    if q.get("test") == "trip":
        # A trip's run is the stage in its safe state: the loops, the carrier and the limits the
        # controller hit after it say nothing; what the devices and the motor carried does.
        found = [f for f in found if f["topic"] in TRIP_TOPICS or f["id"].startswith("check_")]
    if any(f["id"] == "unstable" for f in found):
        # Nothing of an unstable run is good: its margins, its step and its losses are those of
        # a loop that runs away, held only by its limits.
        found = [f for f in found if f["tag"] != GOOD]
    moved = changes(q, before)
    by_key = {
        "phase_current": "current_",
        "crossover_current": "current_",
        "phase_speed": "speed_",
        "crossover_speed": "speed_",
        "loss": "loss_split",
        "switching": "loss_split",
        "tj_peak": "junction",
        "tj_swing": "junction",
        "thd": "thd",
        "ripple_pp": "thd",
        "torque_ripple": "torque_ripple",
        "overshoot": "overshoot",
    }
    for c in moved:
        mark = by_key.get(c["key"])
        target = next((f for f in found if mark and f["id"].startswith(mark) and f["change"] is None), None)
        if target is not None:
            target["change"] = {k: c[k] for k in ("was", "now", "unit", "against", "better", "said")}
    lead = _edits_finding(q, moved)
    order = sorted(
        enumerate(found),
        key=lambda kf: (kf[1]["tag"] != IMPROVE, -kf[1]["severity"], kf[0]),
    )
    ranked = [f for _, f in order]
    # The list is short: the worst to improve, then what is good, the good never crowded out;
    # the notes on the figures last.
    improve = [f for f in ranked if f["tag"] == IMPROVE][:5]
    notes = [f for f in ranked if f["tag"] == NOTE][:MOST_NOTES]
    room = MOST_FINDINGS - len(improve) - (1 if lead else 0)
    good = [f for f in ranked if f["tag"] == GOOD][: max(room - len(notes), 1)]
    return ([lead] if lead else []) + improve + good + notes, moved


def key_of(ranked: list[dict]) -> str:
    """What names a verdict: the same findings have the same key, on any machine."""
    text = json.dumps(ranked, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:40]


def judge(q: dict, before: dict | None = None) -> dict:
    """The verdict on a run: its findings, ranked; what moved; and the summary in words."""
    ranked, moved = findings(q, before)
    tuned = q.get("tuned") or {}
    against = "tuned" if tuned.get("edits") else ("before" if before and before.get("test") == q.get("test") else None)
    return {
        "findings": ranked,
        "changes": moved,
        "edits": tuned.get("edits") or [],
        "edited": bool(tuned.get("edits")),
        "against": against,
        "summary": summary(ranked, moved, q.get("test")),
        "by": "template",
        "key": key_of(ranked),
    }
