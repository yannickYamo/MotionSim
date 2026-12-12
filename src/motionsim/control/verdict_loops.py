"""The loops' findings: the current loop's margins and its crossover against the sampling rate,
the speed loop's margin and how far under the current loop it crosses over, a loop the linear
analysis finds unstable, and the carrier ratio the current regulator has to keep its margins at."""

from __future__ import annotations

from motionsim.control.presets import carrier_meets, carrier_need, carrier_scheme
from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    Advice,
    Grade,
    _block,
    _by_speed,
    _finding,
    _hz,
    _lever,
    _n,
    _num,
    _without_carrier,
)

# Loop margins. Classical loop shaping keeps a phase margin of 45 to 70° (Franklin, Powell and
# Emami-Naeini, Feedback Control of Dynamic Systems, §6.4: a margin of about 60° answers a
# step with some 10% overshoot, and the damping ratio is near PM/100 below 70°) and a gain
# margin of at least 6 dB (Ogata, Modern Control Engineering, §7-6). More than 70° is no
# fault, only a slower loop, so only the floor is judged.
PHASE_LOW = 45.0  # °
PHASE_POOR = 30.0  # °: a damping ratio near 0.3, a closed loop that rings
GAIN_LOW, GAIN_POOR = 6.0, 3.0  # dB

# The current loop against the sampling rate. With one sampling period of computation and the
# voltage held, the loop crosses over at about a twentieth of the sampling rate and seldom
# past a tenth (Harnefors and Nee, "Model-based current control of AC machines using the
# internal model control method", IEEE TIA 1998; Holmes, McGrath and Parker, "Current
# regulation strategies for vector-controlled induction motor drives", IEEE TIE 2012). The
# presets aim at fs/20 (presets.bandwidth). Past fs/8 the delay eats the margin; below fs/40
# the loop is slower than the hardware allows.
CURRENT_FAST, CURRENT_SLOW = 1 / 8, 1 / 40

# The speed loop a decade below the current loop (Leonhard, Control of Electrical Drives,
# §7: the cascade is designed loop by loop, each outer loop several times slower, the presets
# a decade); closer than a factor of 5 the two loops no longer act one after the other.
SEPARATION_LOW = 5.0


# The gain that sets a current regulator's bandwidth, by its kind, and its name in words.
GAIN_WORDS = {"kp_q": "Kp,q", "gain": "loop gain K"}
CURRENT_GAIN = {"current_pi_dq": "kp_q", "current_discrete_dq": "gain", "deadbeat_dq": "gain"}


def _gain_lever(q: dict, direction: str) -> tuple[dict | None, str]:
    """The gain that sets the current regulator's bandwidth, moved one way, where the scheme
    has it, and that gain's name in words."""
    block = _block(q, loop="current")
    gain = CURRENT_GAIN.get(str(block.get("kind")) if block else "", "kp_q")
    return _lever(block, gain, direction), GAIN_WORDS.get(gain, gain)


def _margin_short(said: str, pm: float, gm: float | None, lever: dict | None, gain_word: str) -> dict:
    """The current loop with too little phase or gain margin, and the gain to lower for it."""
    sev = 3 if pm < PHASE_POOR or (gm is not None and gm < GAIN_POOR) else 2
    expect = f"a lower {gain_word} brings the crossover down and gives back phase margin (aim 45–70°)"
    return _finding(
        "current_margin",
        "current loop",
        Grade(IMPROVE, sev),
        said,
        Advice(lever, expect if lever else None),
        head=f"the current loop has {_n(pm)}° of phase margin",
    )


def _current_loop(q: dict) -> list[dict]:
    loop = (q.get("loops") or {}).get("current")
    fs = _num(q.get("f_control"))
    if not loop or not fs:
        return []
    pm, gm, fc = _num(loop.get("phase_deg")), _num(loop.get("gain_db")), _num(loop.get("crossover_hz"))
    if pm is None or fc is None or fc <= 0:
        return []
    (lever_lower, gain_word), (lever_raise, _) = _gain_lever(q, "lower"), _gain_lever(q, "raise")
    said = f"current loop: phase margin {_n(pm)}°" + (f", gain margin {_n(gm)} dB" if gm is not None else "")
    said += f", crossover {_hz(fc)} (fs/{_n(fs / fc, 2)})"
    if pm < PHASE_LOW or (gm is not None and gm < GAIN_LOW):
        return [_margin_short(said, pm, gm, lever_lower, gain_word)]
    if fc > CURRENT_FAST * fs:
        expect = "past fs/8 the loop's delay eats its margin and the sampled noise is amplified: aim near fs/20"
        head = f"the current loop crosses over at fs/{_n(fs / fc, 2)}"
        return [
            _finding("current_fast", "current loop", Grade(IMPROVE, 2), said, Advice(lever_lower, expect), head=head)
        ]
    if fc < CURRENT_SLOW * fs:
        expect = f"a higher {gain_word} answers faster, up to about fs/20, as long as the phase margin stays above 45°"
        return [
            _finding(
                "current_slow",
                "current loop",
                Grade(IMPROVE, 1),
                said,
                Advice(lever_raise, expect if lever_raise else None),
                head=f"the current loop crosses over at only fs/{_n(fs / fc, 2)}",
            )
        ]
    head = f"the current loop keeps {_n(pm)}° of phase margin, crossing over at fs/{_n(fs / fc, 2)}"
    return [_finding("current_margin", "current loop", Grade(GOOD, 0), said, head=head)]


def _speed_loop(q: dict) -> list[dict]:
    loops = q.get("loops") or {}
    speed, current = loops.get("speed"), loops.get("current") or {}
    if not speed:
        return []
    pm, fc = _num(speed.get("phase_deg")), _num(speed.get("crossover_hz"))
    inner = _num(current.get("crossover_hz"))
    if pm is None or fc is None or fc <= 0:
        return []
    block = _block(q, loop="speed")
    separation = inner / fc if inner else None
    said = f"speed loop: phase margin {_n(pm)}°, crossover {_hz(fc)}"
    # Which side of the current loop it crosses over on, said as it is: never "0.41 times below".
    apart = None
    if separation:
        apart = f"{_n(separation, 2)} times below" if separation >= 1.0 else f"{_n(1.0 / separation, 2)} times above"
        said += f", {apart} the current loop"
    if separation is not None and separation < SEPARATION_LOW:
        lever = _lever(block, "kp", "lower")
        return [
            _finding(
                "speed_separation",
                "speed loop",
                Grade(IMPROVE, 2),
                said,
                Advice(
                    lever,
                    "a lower Kp brings the speed loop a decade under the current loop, so the two act one after the other"
                    if lever
                    else None,
                ),
                head=f"the speed loop is only {apart} the current loop"
                if separation >= 1.0
                else f"the speed loop crosses over {apart} the current loop",
            )
        ]
    if pm < PHASE_LOW:
        lever = _lever(block, "ki", "lower")
        return [
            _finding(
                "speed_margin",
                "speed loop",
                Grade(IMPROVE, 3 if pm < PHASE_POOR else 2),
                said,
                Advice(
                    lever, "a lower Ki moves the integral's zero down and gives back phase margin" if lever else None
                ),
                head=f"the speed loop has {_n(pm)}° of phase margin",
            )
        ]
    return [
        _finding(
            "speed_margin",
            "speed loop",
            Grade(GOOD, 0),
            said,
            head=f"the speed loop keeps {_n(pm)}° of phase margin"
            + (", a decade under the current loop" if separation and separation >= 9.5 else ""),
        )
    ]


def _stability(q: dict) -> list[dict]:
    held = q.get("stability") or {}
    if held.get("linear_stable", True):
        return []
    loop = str(held.get("loop") or "")
    block = _block(q, loop="speed" if loop == "speed" else "current")
    param = "kp" if loop == "speed" else CURRENT_GAIN.get(str(block.get("kind")) if block else "", "kp_q")
    said = str(held.get("said") or "a closed loop is unstable by its linear analysis").split(". The run")[0]
    lever = _lever(block, param, "lower")
    if lever is None and (q.get("tuned") or {}).get("edits"):
        lever = {"kind": "tuned"}
    which = "speed" if loop == "speed" else "current"
    return [
        _finding(
            "unstable",
            "stability",
            Grade(IMPROVE, 3),
            said,
            Advice(lever, "lower gains bring the poles back inside the unit circle"),
            head=f"the {which} loop is unstable with these gains",
        )
    ]


def _carrier(q: dict) -> list[dict]:
    """The carrier ratio at the highest speed the run reached, against what presets.chosen asks
    of a scheme there (one rule for both), with a scheme of the family the test needs."""
    ratio = _num(q.get("carrier_ratio"))
    if ratio is None or _without_carrier(q):
        return []
    scheme = q.get("scheme") or {}
    double = scheme.get("update") == "double"
    regulators = [str(b.get("kind")) for b in q.get("blocks") or [] if b.get("loop") == "current"]
    f_out = _num(q.get("f_out"))
    said = f"carrier ratio {_n(ratio)} switching periods a turn" + (
        f", at the {_hz(f_out)} output the run reached" if f_out else ""
    )
    need = carrier_need(ratio)
    if need is not None and not carrier_meets(need, scheme.get("update"), regulators):
        to = carrier_scheme(ratio, by_torque=not _by_speed(q))
        expect = (
            "a current regulator designed at the sampling rate on the exact model of the winding and the delay keeps "
            "its margins below 12 switching periods a turn"
            if need == "discrete" or to == "discrete_torque"
            else "sampled twice a period with the angle advanced, the loop keeps its margins at a low ratio"
        )
        return [
            _finding(
                "carrier",
                "timing",
                Grade(IMPROVE, 2),
                said,
                Advice({"kind": "scheme", "to": to} if to and to != scheme.get("id") else None, expect),
                head=f"the carrier switches only {_n(ratio)} times a turn",
            )
        ]
    return [
        _finding(
            "carrier",
            "timing",
            Grade(GOOD, 0),
            said + (", sampled twice a period" if double else ""),
            head=f"the carrier switches {_n(ratio)} times a turn",
        )
    ]
