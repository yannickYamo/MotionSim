"""How the drive followed what it was asked: a step of speed or torque (its overshoot, its
settling, the ripple left on it and what it ends short by), a load step taken, a test that did
not get there, the load on a shaft that twists, and a window of a motion."""

from __future__ import annotations

from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    NO_OVERSHOOT,
    NOTE,
    Advice,
    Grade,
    _block,
    _by_speed,
    _finding,
    _lever,
    _ms,
    _n,
    _num,
    _pc,
    _rpm,
)
from motionsim.control.verdict_loops import CURRENT_GAIN
from motionsim.control.verdict_ripple import _ripple_lever

# A step's overshoot: at most 10% for a servo is the usual specification (a phase margin of
# about 60°), and 20% is where it is plainly underdamped. The settling band is the 2% the
# step's own figures use (metrics.step_response), widened there by the ripple a scheme leaves.
OVERSHOOT_GOOD, OVERSHOOT_POOR = 0.10, 0.20
ERROR_SHARE = 0.02
# A ripple left on a step's switching-period mean of more than a tenth of the step, peak to
# peak, is a finding of its own: the step's figures are then read within a wide band.
STEP_RIPPLE = 0.05  # of the step, either side

# The setting that lowers a torque step's overshoot on each kind of current regulator, in words.
REGULATOR_WORDS = {
    "current_pi_dq": "Kp,q",
    "current_discrete_dq": "loop gain K",
    "deadbeat_dq": "deadbeat gain",
    "fcs_mpc": "weight on commutations",
}


def _edited_up(q: dict, block: dict | None, param: str) -> bool:
    """Whether the run's scheme has this setting raised above the scheme as tuned."""
    if block is None:
        return False
    for e in (q.get("tuned") or {}).get("edits") or []:
        if e.get("block") == block.get("name") and e.get("param") == param:
            was, now = _num(e.get("tuned")), _num(e.get("now"))
            return was is not None and now is not None and now > was
    return False


def _overshoot_lever(q: dict, speed: bool) -> tuple[dict | None, str | None]:
    """The setting that takes a step's overshoot out, of those the scheme has, and the way it
    does: each seen to on this tool's own runs."""
    if speed:
        regulator = _block(q, loop="speed")
        if _edited_up(q, regulator, "ki"):
            return {"kind": "tuned"}, "the overshoot came with the higher Ki: the Ki as tuned takes it out"
        lever = _lever(regulator, "ki", "lower")
        # An S-curve reference is not offered: on a regulator tuned by the symmetric optimum it
        # was seen to add overshoot (4% to 9% as tuned, 13% to 19% at five times the Ki).
        return lever, ("a lower Ki moves the regulator's zero down and takes the overshoot out" if lever else None)
    shaper = _block(q, kind="torque_shaper")
    if shaper and (shaper.get("params") or {}).get("shape") == "step":
        return (
            _lever(shaper, "shape", "set", "slew"),
            "a slewed torque reference takes the overshoot out, at a slower rise",
        )
    regulator = _block(q, loop="current")
    kind = str((regulator or {}).get("kind"))
    if kind in CURRENT_GAIN:
        lever = _lever(regulator, CURRENT_GAIN[kind], "lower")
        return lever, (f"a lower {REGULATOR_WORDS[kind]} answers with less overshoot, more slowly" if lever else None)
    if kind == "fcs_mpc" and regulator and (_num((regulator.get("params") or {}).get("weight")) or 0.0) > 0:
        return (
            _lever(regulator, "weight", "lower"),
            "a lower weight on commutations follows the reference more closely, at more switching",
        )
    return None, None


def _disturbance(q: dict, step: dict, what: str) -> list[dict]:
    deviation, held, back = _num(step.get("deviation")), _num(step.get("held")), _num(step.get("recovery_time"))
    if deviation is None or not held:
        return []
    share = abs(deviation) / abs(held)
    said = f"load step: the {what} dips {_pc(share)}" + (
        f" and is back in {_ms(back)}" if back is not None else ", and is not back within the run"
    )
    head = f"a load step dips the {what} {_pc(share)}"
    swing = _num(step.get("swing_before")) or 0.0
    if share > ERROR_SHARE and swing >= 0.5 * abs(deviation):
        # The load already moves the speed this much every turn: the step is lost in it, and no
        # gain of the speed loop, which crosses over far under the turn's rhythm, would show it.
        said = (
            f"load step: the {what} already swings {_pc(swing / abs(held))} with the load within a turn before "
            f"the step, and moves {_pc(share)} after it: the step's own dip cannot be told from the swing"
        )
        return [
            _finding(
                "disturbance",
                "step",
                Grade(NOTE, 0),
                said,
                Advice(
                    None,
                    "the speed's swing with the load is the load's and the inertia's; a larger step, or the "
                    "exploration of the load's inertia, shows what the loop does",
                ),
                head=f"the {what} swings {_pc(swing / abs(held))} with the load, step or no step",
            )
        ]
    if share <= ERROR_SHARE:
        return [_finding("disturbance", "step", Grade(GOOD, 0), said, head=head)]
    lever = _lever(_block(q, loop="speed"), "kp", "raise")
    expect = "a stiffer speed loop: the dip falls about as 1/Kp, while the phase margin holds" if lever else None
    return [_finding("disturbance", "step", Grade(IMPROVE, 1), said, Advice(lever, expect), head=head)]


def _unfinished(q: dict, step: dict, name: str, what: str, target: str) -> list[dict] | None:
    """A start a torque scheme runs up at its limit, said by the time it takes; a test that
    did not reach its target, said to be so. None for a step to be judged on its figures."""
    reached = step.get("reached")
    if q.get("test") == "start" and not _by_speed(q):
        # A scheme that only takes a torque runs up at its limit and is stopped at the speed:
        # there is no regulator to overshoot or settle, only the time it takes.
        if step.get("ended") == "speed":
            reach = _num(step.get("reach_time"))
            when = f" in {_ms(reach)}" if reach is not None else ""
            said = f"start: reaches {target}{when} at the torque limit, where the run ends"
            return [_finding("start", "step", Grade(GOOD, 0), said, head=f"the start reaches {target}{when}")]
        reached = False  # stopped by its time, short of the speed
    if reached is not False:
        return None
    start, to, error = _num(step.get("from")) or 0.0, _num(step.get("to")) or 0.0, _num(step.get("steady_state_error"))
    got = 1.0 - error / (to - start) if error is not None and to != start else None
    said = f"{name}: the test did not reach its target in the run" + (
        f": the {what} ends {_pc(got)} of the way to {target}" if got is not None else ""
    )
    return [
        _finding(
            "incomplete",
            "step",
            Grade(IMPROVE, 3),
            said,
            Advice(
                {"kind": "test", "param": "duration"},
                "a longer test shows the whole of it, or a smaller step one the drive can make in the time; its "
                "overshoot and settling are not those of a step that is over",
            ),
            head=f"the {name} did not reach {target} in the run",
        )
    ]


def _step_said(name: str, beyond: float, ripple: float, band: float, settle: float | None, rise: float | None) -> str:
    said = f"{name}: " + ("no overshoot" if beyond < NO_OVERSHOOT else f"{_pc(beyond)} overshoot")
    rippled = ripple > NO_OVERSHOOT
    if rippled:
        said += " beyond its ripple"
    if settle is None:
        said += ", not settled within the run"
    else:
        said += f", settles within ±{_pc(band)} in {_ms(settle)}" if rippled else f", settles in {_ms(settle)}"
    if rise is not None:
        said += f", rises in {_ms(rise)}"
    if rippled:
        said += f" (read on its mean over a switching period, which keeps a ripple of ±{_pc(ripple)} of the step)"
    return said


def _load_followed(load: dict | None, name: str, ripple: float, notched: bool) -> list[dict]:
    """What the load did on a shaft that twists: its own overshoot and settling, which the
    rotor's speed does not show. A load that rings is the shaft's resonance fed by the loop."""
    if not load or _num(load.get("overshoot")) is None:
        return []
    over, settle = max(load["overshoot"] - ripple, 0.0), _num(load.get("settling_time"))
    said = f"{name}, at the load: " + ("no overshoot" if over < NO_OVERSHOOT else f"{_pc(over)} overshoot")
    said += ", not settled within the run" if settle is None else f", settles in {_ms(settle)}"
    if over > OVERSHOOT_GOOD or settle is None:
        head = (
            f"the load overshoots {_pc(over)} on its twisting shaft"
            if over > OVERSHOOT_GOOD
            else "the load is still swinging at the end of the run"
        )
        expect = (
            "at gains near the rule's the speed loop damps the shaft itself, and the notch takes that away: the "
            "scheme without it rings less here. The notch pays where the gains are raised well above the rule's "
            "(the exploration on a stiffer servo)"
            if notched
            else "the loop feeds the shaft's resonance: a lower speed-loop gain rings it less. A notch at the "
            "resonance helps only where the gains are raised well above the rule's (the exploration on a stiffer servo)"
        )
        return [
            _finding(
                "load_overshoot",
                "step",
                Grade(IMPROVE, 2 if over > OVERSHOOT_POOR else 1),
                said,
                Advice(None, expect),
                head=head,
            )
        ]
    head = f"the load follows, settling in {_ms(settle)}" + (
        "" if over < NO_OVERSHOOT else f" with {_pc(over)} overshoot"
    )
    return [_finding("load_overshoot", "step", Grade(GOOD, 0), said, head=head)]


def _on_speed(step: dict) -> bool:
    """Whether the step is read on the speed, or on the torque."""
    return str(step.get("wire", "")).endswith("omega_m")


def _overshoot(q: dict, step: dict, name: str, said: str, beyond: float) -> dict:
    """The step as it was answered: an overshoot past the mark, with the setting that takes it
    out; a step not settled within the run; or one that settled."""
    settle = _num(step.get("settling_time"))
    if beyond > OVERSHOOT_GOOD:
        lever, expect = _overshoot_lever(q, _on_speed(step))
        grade = Grade(IMPROVE, 2 if beyond > OVERSHOOT_POOR else 1)
        head = f"the {name} overshoots {_pc(beyond)}"
        return _finding("overshoot", "step", grade, said, Advice(lever, expect), head=head)
    if settle is None:
        return _finding(
            "settling",
            "step",
            Grade(IMPROVE, 2),
            said,
            Advice({"kind": "test", "param": "duration"}, "a longer test shows whether it settles"),
            head=f"the {name} is not settled within the run",
        )
    head = f"the {name} settles in {_ms(settle)}" + (
        " with no overshoot" if beyond < NO_OVERSHOOT else f" with {_pc(beyond)} overshoot"
    )
    return _finding("overshoot", "step", Grade(GOOD, 0), said, head=head)


def _step_ripple(q: dict, name: str, what: str, ripple: float) -> list[dict]:
    """The ripple a scheme leaves on the step's mean, where it is wide enough to be said."""
    if not ripple > STEP_RIPPLE:
        return []
    lever, expect = _ripple_lever(q, what)
    return [
        _finding(
            "step_ripple",
            "ripple",
            Grade(IMPROVE, 1),
            f"{name}: the {what} ripples ±{_pc(ripple)} of the step about its mean, after the step",
            Advice(lever, expect),
            head=f"the {what} ripples ±{_pc(ripple)} of the step",
        )
    ]


def _short_of_target(q: dict, step: dict, name: str, ripple: float) -> list[dict]:
    """A step that settled short of its target by more than its band: the integral action that
    closes the gap, where the regulator has one."""
    speed = _on_speed(step)
    what = "speed" if speed else "torque"
    to = _num(step.get("to")) or 0.0
    size = abs(to - (_num(step.get("from")) or 0.0))
    error, settle = _num(step.get("steady_state_error")), _num(step.get("settling_time"))
    if not (error is not None and size and abs(error) / size > ERROR_SHARE + ripple and settle is not None):
        return []
    regulator = _block(q, loop="speed" if speed else "current")
    param = "ki" if speed else ("ki_q" if (regulator or {}).get("kind") == "current_pi_dq" else "")
    lever = _lever(regulator, param, "raise") if param else None
    expect = "a limit held at the end, or too little integral action: a higher Ki closes it" if lever else None
    return [
        _finding(
            "step_error",
            "step",
            Grade(IMPROVE, 2),
            f"{name}: the {what} ends {_pc(abs(error) / size)} of the step short of its target",
            Advice(lever, expect),
            head=f"the {name} ends {_pc(abs(error) / size)} short",
        )
    ]


def _step(q: dict) -> list[dict]:
    step = q.get("step")
    if not step:
        return []
    speed = _on_speed(step)
    what = "speed" if speed else "torque"
    name = {"start": "start", "torque_step": "torque step", "speed_step": "speed step"}.get(
        str(q.get("test")), f"{what} step"
    )
    if step.get("kind") == "disturbance":
        return _disturbance(q, step, what)
    over, settle, rise = _num(step.get("overshoot")), _num(step.get("settling_time")), _num(step.get("rise_time"))
    to = _num(step.get("to")) or 0.0
    band = _num(step.get("band")) or ERROR_SHARE
    target = _rpm(to) if speed else f"{_n(to)} N·m"
    if over is None:
        return []
    unfinished = _unfinished(q, step, name, what, target)
    if unfinished is not None:
        return unfinished
    ripple = max(band - ERROR_SHARE, 0.0)  # what the ripple widened the band by, either side
    beyond = max(over - ripple, 0.0)
    said = _step_said(name, beyond, ripple, band, settle, rise)
    out = [_overshoot(q, step, name, said, beyond)]
    out += _load_followed(step.get("load"), name, ripple, _block(q, kind="torque_notch") is not None)
    out += _step_ripple(q, name, what, ripple)
    out += _short_of_target(q, step, name, ripple)
    return out


# A motion's window followed: the error of what the scheme is commanded by, against the most
# the window asks of it. Within 2% of the window's top speed, or of its peak torque, at worst.
FOLLOW_SHARE = 0.02


def _window(q: dict) -> list[dict]:
    w = q.get("window") or {}
    by_speed = w.get("wire") == "plant.omega_m"
    error = (w.get("speed_error") if by_speed else w.get("torque_error")) or {}
    worst, rms = _num(error.get("peak")), _num(error.get("rms"))
    top = _num(w.get("top_rpm") if by_speed else w.get("peak_torque"))
    start, end = _num(w.get("from")), _num(w.get("to"))
    if worst is None or rms is None or not top or start is None or end is None:
        return []
    unit = "rpm" if by_speed else "N·m"
    what = "speed" if by_speed else "torque"
    said = (
        f"motion {_n(start)} to {_n(end)} s: {what} off by {_n(worst)} {unit} at worst, {_n(rms)} {unit} rms, "
        f"{_pc(worst / top)} of its most"
    )
    i_peak = _num(w.get("i_peak"))
    if i_peak is not None:
        said += f"; current up to {_n(i_peak)} A"
    head = f"the drive follows the motion's {what} within {_pc(worst / top)}"
    if worst <= FOLLOW_SHARE * top:
        return [_finding("motion", "motion", Grade(GOOD, 0), said, head=head)]
    lever, expect = None, None
    if by_speed:
        adrc = _block(q, kind="speed_adrc")
        lever = _lever(adrc, "bandwidth", "raise") if adrc else _lever(_block(q, kind="speed_pi"), "kp", "raise")
        expect = "a stiffer speed loop follows the motion more closely, at less phase margin" if lever else None
    return [
        _finding(
            "motion",
            "motion",
            Grade(IMPROVE, 1),
            said,
            Advice(lever, expect),
            head=f"the drive is {_pc(worst / top)} off the motion's {what}",
        )
    ]
