"""How the drive knew its rotor and its currents: an observer's angle error and a hand-over
missed or lost, what an injection at standstill could not tell or reads off under load, and
the periods in which the shunts could not read a phase."""

from __future__ import annotations

from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    TRANSIENT_TESTS,
    Advice,
    Grade,
    _block,
    _finding,
    _lever,
    _n,
    _num,
    _pc,
)

# An observer's angle: the torque goes as the cosine of the error, so 3° rms costs 0.1% of it;
# past 10° the decoupling and the field weakening are off as well.
ANGLE_GOOD, ANGLE_POOR = 3.0, 10.0  # °
LOST = 90.0  # °: past a quarter turn off the rotor the torque has the wrong sign, and a pole is slipped


def _sensing(q: dict) -> list[dict]:
    sensing = q.get("sensing") or {}
    error = _num(sensing.get("angle_error_rms"))
    start = _block(q, kind="if_startup")
    if error is None:
        # Only a start that came to its hand-over speed and waited there: one the run ended
        # before, or a reading of the rotor's polarity alone, is no hand-over missed.
        if start is None or q.get("test") != "start" or not sensing.get("waited"):
            return []
        # The open-loop start never handed over: the observer did not come to agree with it.
        return [
            _finding(
                "handover",
                "sensing",
                Grade(IMPROVE, 3),
                "the observer never took the angle over: through the run it did not agree with the open-loop "
                "start, as it does once the rotor follows it",
                Advice(
                    _lever(start, "current", "raise"),
                    "a larger starting current holds the rotor to the imposed angle against the load; a slower ramp "
                    "does too",
                ),
                head="the start never handed over to the observer",
            )
        ]
    peak = _num(sensing.get("angle_error_peak"))
    if start is not None and peak is not None and peak > LOST:
        return [
            _finding(
                "angle",
                "sensing",
                Grade(IMPROVE, 3),
                f"the observer's angle was up to {_n(peak, 2)}° off the rotor's after the hand-over: past a "
                "quarter turn the torque turns against the motion and the rotor slips a pole",
                Advice(
                    _lever(start, "handover", "raise"),
                    "a higher hand-over speed gives the observer more back-EMF to hold the rotor by",
                ),
                head="the observer lost the rotor after the hand-over",
            )
        ]
    # Where the angle is injected for, the angle in use is the injection's, blended to the observer's.
    injected = _block(q, kind="hf_injection")
    observer = injected or _block(q, prefix="observer_")
    started = start is not None or injected is not None
    who = "the angle in use" if injected else "the observer's angle"
    said = f"{'angle' if injected else 'observer angle'} error {_n(error, 2)}° rms" + (
        " once it has the rotor" if started else ""
    )
    head = f"{who} is {_n(error, 2)}° rms off the rotor's"
    if error <= ANGLE_GOOD:
        return [_finding("angle", "sensing", Grade(GOOD, 0), said, head=head)]
    lever, expect = None, None
    # The injection's loop is kept far under the current loop's, whose changes it would read as the
    # angle's: it is not widened (control/sensorless.py, INJECTION_BELOW).
    if q.get("test") in TRANSIENT_TESTS and not injected:
        lever = _lever(observer, "pll_bandwidth", "raise")
        if lever:
            expect = "a wider phase-locked loop follows the rotor more closely through the change, and lets more noise through"
    return [
        _finding(
            "angle", "sensing", Grade(IMPROVE, 2 if error > ANGLE_POOR else 1), said, Advice(lever, expect), head=head
        )
    ]


def _injection(q: dict) -> list[dict]:
    """What a drive that injects at standstill could not tell, or reads off under load: the
    magnet's side, and the angle the iron's coupling of the axes turns."""
    injection = q.get("injection") or {}
    block = _block(q, kind="hf_injection")
    if not injection or block is None:
        return []
    params = block.get("params") or {}
    out = []
    if injection.get("polarity") == 0.0 and q.get("test") == "start":
        if params.get("polarity") == "none":
            said = "the injection did not tell the magnet's side from its opposite: half the time the drive starts the wrong way"
            lever = _lever(block, "polarity", "set", "pulses")
            expect = "pulses either way on the axis tell the side where the iron saturates"
        else:
            said = "the injection could not tell the magnet's side from its opposite, so torque was held off and the drive did not start"
            lever = None
            expect = (
                "the iron as simulated steps alike either way; set it to saturate on the motor's inspector, as a real "
                "motor's does, and the pulses tell the side"
            )
        out.append(
            _finding(
                "polarity",
                "sensing",
                Grade(IMPROVE, 2),
                said,
                Advice(lever, expect),
                head="the magnet's side was not told",
            )
        )
    mean = _num((q.get("sensing") or {}).get("angle_error_mean"))
    rate = _num(injection.get("rate"))
    # Read where a speed is held with the side told: in a start the mean holds the run-up's lag too.
    held = q.get("test") in ("hold", "speed_step", "load_step") and injection.get("polarity") != 0.0
    if held and mean is not None and abs(mean) > ANGLE_GOOD and rate and not params.get("cross"):
        said = f"the angle injected for sits {_n(mean, 2)}° off the rotor's on average"
        expect = (
            "under load the iron couples the two axes and turns what the injection reads; the motor's saturation "
            "map takes it back"
        )
        out.append(
            _finding(
                "coupling",
                "sensing",
                Grade(IMPROVE, 2 if abs(mean) > ANGLE_POOR else 1),
                said,
                Advice(_lever(block, "cross", "set", float(f"{rate:.3g}")), expect),
                head=f"the iron's coupling turns the angle by {_n(abs(mean), 2)}°",
            )
        )
    return out


UNREAD_GOOD = 0.02  # of the periods: a phase kept from before this seldom is no harm


def _shunt(q: dict) -> list[dict]:
    """How a drive that senses through shunts read its currents: the periods it could not, and
    how far the current as read is off the true one."""
    shunt = q.get("shunt") or {}
    unread, misread = _num(shunt.get("unread")), _num(shunt.get("misread"))
    block = _block(q, kind="shunt_sampling")
    if unread is None or block is None:
        return []
    params = block.get("params") or {}
    said = f"a phase could not be read in {_pc(unread)} of the periods" + (
        "" if misread is None else f"; the current as read is {_n(misread, 2)} A rms off the true one"
    )
    if unread <= UNREAD_GOOD:
        head = "the shunts read the currents" + ("" if unread == 0 else f" in all but {_pc(unread)} of the periods")
        return [_finding("shunt_unread", "sensing", Grade(GOOD, 0), said, head=head)]
    head = f"the shunts miss the current in {_pc(unread)} of the periods"
    if params.get("fix") == "none":
        lever = _lever(block, "fix", "set", "shift")
        expect = "with the timer shifting its edges where a window would be too short, nearly every period is read"
    else:
        lever = _lever(block, "window", "lower")
        expect = (
            "a faster amplifier and converter need a shorter window, and the shift then moves the edges less; "
            "three shunts under the low switches read two phases wherever the modulation leaves room"
        )
    return [
        _finding(
            "shunt_unread",
            "sensing",
            Grade(IMPROVE, 2 if unread > 5 * UNREAD_GOOD else 1),
            said,
            Advice(lever, expect),
            head=head,
        )
    ]
