"""What moved: every figure of a run set beside the scheme as tuned (the linear ones, where
the scheme is edited) or beside the run before, said with the way it went, and the finding
that says what an edit did on balance."""

from __future__ import annotations

from typing import Any

from motionsim.control.verdict_finding import GOOD, IMPROVE, Advice, Grade, _finding, _hz, _ms, _n, _num
from motionsim.control.verdict_loops import PHASE_LOW, _current_loop, _speed_loop
from motionsim.text import written

# Which way a figure is better, for a change against the scheme as tuned or the run before.
LOWER_IS_BETTER = (
    "loss",
    "switching",
    "conduction",
    "tj_peak",
    "tj_swing",
    "thd",
    "ripple_pp",
    "torque_ripple",
    "overshoot",
    "settling",
    "angle_error",
)
# The least a figure has to move by to be said to have moved, by its unit, and never less
# than a fifth of a percent of it: a run-to-run difference under these is the numerics'.
RESOLUTION = {"°": 0.1, "K": 0.05, "W": 0.01, "%": 0.05, "Hz": 0.5, "s": 1e-6, "A": 1e-3}
RELATIVE = 2e-3


def _change(key: str, was: float | None, now: float | None, unit: str, against: str) -> dict | None:
    if was is None or now is None:
        return None
    gap = now - was
    if abs(gap) < max(RESOLUTION.get(unit, 0.0), RELATIVE * max(abs(was), abs(now))) or written(was) == written(now):
        return None
    if key in ("phase_current", "phase_speed"):
        # Above 45° more margin is no better, only slower; below it, more is.
        short_was, short_now = max(PHASE_LOW - was, 0.0), max(PHASE_LOW - now, 0.0)
        better = None if short_was == short_now else short_now < short_was
    elif key in LOWER_IS_BETTER:
        better = now < was
    else:
        better = None
    if unit in ("%",):
        said = f"{_n(was)} % → {_n(now)} %"
    elif unit in ("°",):
        said = f"{_n(was)}°→{_n(now)}°"
    elif unit in ("Hz",):
        said = f"{_hz(was)}→{_hz(now)}"
    elif unit in ("K", "W"):
        said = f"{'+' if gap > 0 else '−'}{_n(abs(gap), 2)} {unit}"
    else:
        said = f"{_n(was)}→{_n(now)} {unit}".strip()
    return {"was": was, "now": now, "unit": unit, "against": against, "better": better, "said": said}


# Figures set beside the scheme as tuned or the run before: key, label, how found, unit.
def _figures(q: dict) -> dict[str, tuple[str, float | None, str]]:
    loops = q.get("loops") or {}
    current, speed = loops.get("current") or {}, loops.get("speed") or {}
    loss, tj, ripple, step = q.get("loss") or {}, q.get("tj") or {}, q.get("ripple") or {}, q.get("step") or {}
    torque = _num(ripple.get("torque_mean"))
    torque_pp = _num(ripple.get("torque_pp"))
    return {
        "phase_current": ("current-loop phase margin", _num(current.get("phase_deg")), "°"),
        "crossover_current": ("current-loop crossover", _num(current.get("crossover_hz")), "Hz"),
        "phase_speed": ("speed-loop phase margin", _num(speed.get("phase_deg")), "°"),
        "crossover_speed": ("speed-loop crossover", _num(speed.get("crossover_hz")), "Hz"),
        "loss": ("device loss", _num(loss.get("total")), "W"),
        "switching": ("switching loss", _num(loss.get("switching")), "W"),
        "conduction": ("conduction loss", _num(loss.get("conduction")), "W"),
        "tj_peak": ("junction peak", _num(tj.get("peak")), "K"),
        "tj_swing": ("junction swing", _num(tj.get("swing")), "K"),
        "thd": ("current THD", None if _num(ripple.get("thd")) is None else 100.0 * ripple["thd"], "%"),
        "ripple_pp": ("current ripple", _num(ripple.get("pp")), "A"),
        "torque_ripple": (
            "torque ripple",
            None if torque_pp is None or not torque else 100.0 * torque_pp / abs(torque),
            "%",
        ),
        "overshoot": ("overshoot", None if _num(step.get("overshoot")) is None else 100.0 * step["overshoot"], "%"),
        "settling": ("settling", _num(step.get("settling_time")), "s"),
    }


LINEAR = ("phase_current", "crossover_current", "phase_speed", "crossover_speed")


def changes(q: dict, before: dict | None) -> list[dict]:
    """Every figure that moved: the linear ones against the scheme as tuned (where the scheme
    is edited), the run's against the run before (where one is given, of the same test)."""
    out = []
    now = _figures(q)
    tuned = q.get("tuned") or {}
    if tuned.get("edits") and tuned.get("loops"):
        was = _figures({"loops": tuned["loops"]})
        for key in LINEAR:
            label, value, unit = now[key]
            found = _change(key, was[key][1], value, unit, "tuned")
            if found:
                out.append({"key": key, "label": label, **found})
    if before and before.get("test") == q.get("test"):
        was = _figures(before)
        for key, (label, value, unit) in now.items():
            if key in LINEAR and any(c["key"] == key for c in out):
                continue
            found = _change(key, was[key][1], value, unit, "before")
            if found:
                if unit == "s":
                    found["said"] = f"{_ms(found['was'])}→{_ms(found['now'])}"
                out.append({"key": key, "label": label, **found})
    return out


def _edit_said(edit: dict) -> str:
    """An edit in words, never by a block's or a parameter's code name: "Kp of the speed regulator ×2"."""
    tuned, now = edit.get("tuned"), edit.get("now")
    what = edit.get("words") or f"{str(edit['param']).replace('_', ' ')} of {str(edit['block']).replace('_', ' ')}"
    if edit.get("said"):
        return str(edit["said"])
    if isinstance(tuned, (int, float)) and isinstance(now, (int, float)) and not isinstance(tuned, bool):
        if tuned:
            return f"{what} ×{_n(now / tuned)}"
        return f"{what} {_n(tuned)}→{_n(now)}"

    def plain(v: Any) -> str:
        return ("on" if v else "off") if isinstance(v, bool) else str(v).replace("_", " ")

    return f"{what} {plain(tuned)}→{plain(now)}"


def _introduced(q: dict) -> list[dict]:
    """The loops' findings to improve that the edit brought: there now, not on the scheme as tuned."""
    tuned = q.get("tuned") or {}
    if not tuned.get("edits") or not tuned.get("loops"):
        return []
    was_q = {**q, "loops": tuned["loops"]}
    was = {f["id"] for f in _current_loop(was_q) + _speed_loop(was_q) if f["tag"] == IMPROVE}
    return [f for f in _current_loop(q) + _speed_loop(q) if f["tag"] == IMPROVE and f["id"] not in was]


def _edits_finding(q: dict, moved: list[dict]) -> dict | None:
    """What the edit did against the scheme as tuned, or what changed since the run before."""
    edits = (q.get("tuned") or {}).get("edits") or []
    if not moved:
        return None
    brought = _introduced(q)
    better = sum(1 for c in moved if c["better"] is True)
    worse = sum(1 for c in moved if c["better"] is False) + len(brought)
    # What got better or worse is said; a figure that moved either way within its good band
    # only where nothing else did.
    judged = [c for c in moved if c["better"] is not None]
    shown = sorted(judged or moved, key=lambda c: (c["better"] is not False, c["key"] not in LINEAR))[:3]
    parts = ", ".join(f"{c['label']} {c['said']}" for c in shown)
    if brought:
        parts += f"; it brings the {brought[0]['topic']} past its mark ({brought[0]['said']})"
    against = "as tuned" if any(c["against"] == "tuned" for c in moved) else "the run before"
    head = f"against {against}" + (f" ({'; '.join(_edit_said(e) for e in edits[:2])})" if edits else "")
    if worse > better:
        return _finding(
            "edit",
            "edit",
            Grade(IMPROVE, 2),
            f"{head}: {parts}, worse on balance",
            Advice({"kind": "tuned"}, "going back to the scheme as tuned undoes it"),
        )
    return _finding(
        "edit", "edit", Grade(GOOD, 1 if better else 0), f"{head}: {parts}" + (", better on balance" if better else "")
    )
