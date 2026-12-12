"""An open-loop start hands over only to an observer that has the rotor, a start that never
hands over or loses the rotor is said to need a change, and a start whose open-loop run-up
outlasts a run is given the time to be seen whole."""

from __future__ import annotations

import math

import numpy as np
import pytest
from test_control_bench import posted, started, workspace
from test_control_verdict import quality

from motionsim import page
from motionsim.control import metrics, scenario, verdict
from motionsim.control.blocks import Context
from motionsim.control.startup import IfStartup
from motionsim.errors import Refusal
from motionsim.service.control.running import prepared

TS = 1e-4
CTX = Context(ts=TS, f_carrier=1e4, v_dc=48.0, rs=0.03, ld=8e-5, lq=8e-5, psi=0.01, pole_pairs=7)
# 0.02 s to align, 1000 rad/s² to 100 rad/s: the imposed speed is there 0.12 s in.
PARAMS = {"current": 10.0, "align": 0.02, "ramp": 1000.0, "handover": 100.0, "blend": 0.02, "handback": 0.0}


def run(seen, seconds: float = 0.5, target=lambda t: 1.0, **params) -> list[tuple[float, float, float]]:
    """(time, imposed-or-blended speed, share handed over) through a start, the observer's
    angle and speed given by `seen(t, imposed angle, imposed speed)`."""
    block = IfStartup("position", PARAMS | params, CTX)
    block.reset()
    out, angle, speed = [], 0.0, 0.0
    for k in range(round(seconds / TS)):
        t = k * TS
        theta, omega = seen(t, angle, speed)
        _, _, speed_out, _, share, _ = block.step(t, theta, omega, target(t))
        angle, speed = block._angle, block._speed
        out.append((t, speed_out, share))
    return out


def test_an_observer_that_follows_the_start_is_handed_to_at_the_hand_over_speed() -> None:
    """The rotor 30° behind the imposed angle and turning with it: the observer agrees from
    the first instant, the hand-over begins once the imposed speed is at 100 rad/s (0.12 s)
    and is over a blend (0.02 s) later."""
    out = run(lambda t, angle, speed: (angle - math.radians(30.0), speed))
    began = next(t for t, _, share in out if share > 0.0)
    done = next(t for t, _, share in out if share >= 1.0)
    assert began == pytest.approx(0.12, abs=2 * TS)
    assert done == pytest.approx(0.14, abs=3 * TS)


@pytest.mark.parametrize(
    "seen",
    [
        lambda t, angle, speed: (angle - math.radians(30.0), 0.1 * speed),  # hardly turning: no rotor that follows
        lambda t, angle, speed: (angle - math.radians(30.0), -speed),  # turning the other way
        lambda t, angle, speed: (angle + math.radians(120.0), speed),  # ahead of the current: no rotor is
    ],
)
def test_an_observer_that_does_not_agree_with_the_start_is_not_handed_to(seen) -> None:
    out = run(seen)
    assert all(share == 0.0 for _, _, share in out)
    # The imposed speed waits at the hand-over speed: it does not run on open loop.
    assert out[-1][1] == pytest.approx(100.0, rel=0.02)


def test_the_share_turned_over_stands_still_while_the_observer_does_not_agree() -> None:
    """Agreeing from 0.2 s to 0.21 s, half the 0.02 s blend, then not until 0.3 s: the share is
    a half and stays there, and the rest is turned over from 0.3 s, done at 0.31 s."""

    def seen(t, angle, speed):
        agrees = 0.2 <= t < 0.21 or t >= 0.3
        return (angle - math.radians(30.0) if agrees else angle + math.radians(120.0), 100.0)

    out = run(seen)
    assert next(t for t, _, share in out if share > 0.0) == pytest.approx(0.2, abs=2 * TS)
    assert {round(share, 2) for t, _, share in out if 0.22 < t < 0.29} == {0.5}
    assert next(t for t, _, share in out if share >= 1.0) == pytest.approx(0.31, abs=3 * TS)


def test_a_rotor_that_swings_about_the_imposed_angle_is_handed_to_at_the_speed_the_observer_sees() -> None:
    """A truthful observer sees a rotor that swings 40° about a 30° lag at half and at twice the
    imposed speed in turn. Its angle stays where a rotor that follows lies, so it is handed to."""

    def seen(t, angle, speed):
        swing = math.radians(40.0) * math.sin(2.0 * math.pi * 30.0 * t)
        return (angle - math.radians(30.0) + swing, speed * (2.0 if swing > 0 else 0.5))

    out = run(seen)
    assert next(t for t, _, share in out if share > 0.0) == pytest.approx(0.12, abs=2 * TS)
    assert next(t for t, _, share in out if share >= 1.0) == pytest.approx(0.14, abs=3 * TS)


def test_an_observer_that_agrees_for_an_instant_does_not_let_the_imposed_speed_run_on() -> None:
    """One sample of agreement 0.2 s in and none after: a two-hundredth of the angle is turned
    over, and the imposed speed is taken on for that one sample alone (1000 rad/s² · 0.1 ms)."""
    out = run(lambda t, a, w: (a - math.radians(30.0) if abs(t - 0.2) < TS / 2 else a + math.radians(120.0), w), 3.0)
    assert out[-1][2] == pytest.approx(TS / 0.02)
    assert out[-1][1] < 101.0


def test_with_no_hand_over_speed_the_angle_is_the_observer_s_from_the_start() -> None:
    """A hand-over speed of nought asks for no open-loop run: nothing to agree with, and the angle
    is turned over once the rotor is aligned (0.02 s), over the blend (0.02 s)."""
    out = run(lambda t, angle, speed: (2.0, 0.0), handover=0.0)
    assert next(t for t, _, share in out if share >= 1.0) == pytest.approx(0.02, abs=3 * TS)


def test_a_command_reversed_while_the_start_waits_turns_the_imposed_speed_about() -> None:
    """Held at 100 rad/s with no agreement, the command reversed 0.2 s in: the imposed speed
    comes down the ramp through nought and is held at 100 rad/s the other way, 0.2 s later."""
    way = lambda t: 1.0 if t < 0.2 else -1.0
    out = run(lambda t, a, w: (a + way(t) * math.radians(120.0), w), target=way)  # ahead, either way
    assert out[-1][1] == pytest.approx(-100.0, rel=0.02) and out[-1][2] == 0.0
    assert next(t for t, speed, _ in out if speed <= -100.0) == pytest.approx(0.4, abs=3 * TS)


def start_quality(**sensing) -> dict:
    q = quality(test="start")
    q["blocks"].append({"name": "position", "kind": "if_startup", "loop": "", "params": dict(PARAMS)})
    q["blocks"].append({"name": "observer", "kind": "observer_emf_pll", "loop": "", "params": {"pll_bandwidth": 50.0}})
    q["sensing"] = sensing or None
    return q


def test_a_start_that_never_hands_over_needs_a_change() -> None:
    judged = verdict.judge(start_quality(observer="observer", waited=True))
    found = next(f for f in judged["findings"] if f["id"] == "handover")
    assert found["severity"] == 3 and found["lever"]["param"] == "current"
    assert judged["summary"].startswith("Needs a change: the start never handed over to the observer")
    # A run that ended before the hand-over speed has missed no hand-over.
    assert not [f for f in verdict.judge(start_quality())["findings"] if f["id"] == "handover"]


def test_a_start_cut_short_of_its_hand_over_speed_is_not_said_to_have_waited() -> None:
    """The 325 V part's open-loop run-up takes 2.16 s: a start of 1 s ends before the hand-over
    speed, and says nothing of the observer; the whole start hands over and is read on it."""
    ws = workspace()
    base = started("example", ws) | {"scheme": "sensorless_emf", "fidelity": "averaged"}
    short = posted("/api/control/run", base | {"scenario": {"kind": "start", "duration": 1.0}}, ws)
    assert short["sensing"] is None
    assert not [f for f in short["verdict"]["findings"] if f["id"] == "handover"]


def test_an_observer_a_quarter_turn_off_the_rotor_has_lost_it() -> None:
    lost = verdict.judge(start_quality(angle_error_rms=40.0, angle_error_peak=179.0))
    assert lost["summary"].startswith("Needs a change: the observer lost the rotor after the hand-over")
    kept = verdict.judge(start_quality(angle_error_rms=0.4, angle_error_peak=1.5))
    assert not kept["summary"].startswith("Needs a change")


def test_a_target_come_to_late_in_a_run_is_reached_by_what_follows_it() -> None:
    """A ramp to the target over the first nine tenths of the run, held after: the last
    quarter holds some of the ramp, and the run's end is what follows the arrival."""
    t = np.linspace(0.0, 10.0, 10001)
    y = np.minimum(t / 9.0, 1.0)
    got = metrics.step_response(t, y, metrics.Step(0.0, 0.0, 1.0))
    assert got["reached"] and got["reach_time"] == pytest.approx(0.98 * 9.0, rel=1e-3)
    # One that only touches the band as the run ends is not there yet.
    assert not metrics.step_response(t, np.minimum(t / 10.15, 1.0), metrics.Step(0.0, 0.0, 1.0))["reached"]


def test_a_ceiling_fan_opens_in_the_lab_and_its_start_is_given_its_open_loop_run_up() -> None:
    """The ceiling fan's own motor on its blades: the open-loop run-up to the hand-over takes
    longer than the 5 s of a run, and the start is sized past it."""
    ws = workspace()
    bench = started("example", ws)
    fan = next(x for x in page.load_presets("pmsm", 1400, 1, 325) if x["id"] == "ceiling_fan")
    motor = fan["motor"]
    asked = {
        "motor": dict(motor["values"]),
        "conditions": {**bench["conditions"], "v_dc": motor["v_dc"], **motor["point"]},
        "device": "example",
        "load": fan["load"],
        "application": "ceiling_fan",
    }
    presets = posted("/api/control/presets", asked, ws)
    assert presets["chosen"] == "sensorless_emf"
    chosen = next(s for s in presets["schemes"] if s["id"] == presets["chosen"])
    params = next(b for b in chosen["blocks"] if b["kind"] == "if_startup")["params"]
    open_loop = params["align"] + params["handover"] / params["ramp"] + params["blend"]
    assert open_loop > scenario.MOST_DURATION
    ready = prepared(asked | {"scheme": "sensorless_emf", "scenario": {"kind": "start"}}, ws)
    sized = ready.planned.test.duration
    assert open_loop < sized <= scenario.MOST_START
    # The same length typed is taken as it is; one past what a run may have is refused with that most.
    start = {"kind": "start", "duration": sized}
    assert prepared(asked | {"scheme": "sensorless_emf", "scenario": start}, ws).planned.test.duration == sized
    with pytest.raises(Refusal, match=f"{scenario.most_start(ready.design, ready.scheme):.3g} s is the most"):
        prepared(asked | {"scheme": "sensorless_emf", "scenario": start | {"duration": 29.0}}, ws)
    # Switched faster, the same start is held by its sampling instants to under the 5 s of a run:
    # it is still the long start, and its reckoned time is not refused (running.execute). As proposed,
    # its step is given the whole period there (control/paced.py, D364): sampled once a period at
    # 100 kHz, more often than twice at 48 kHz.
    fast = prepared(
        asked
        | {
            "conditions": asked["conditions"] | {"f_sw": 100000},
            "scheme": "sensorless_emf",
            "scenario": {"kind": "start"},
        },
        ws,
    )
    assert fast.planned.test.duration < scenario.MOST_DURATION
    assert scenario.open_loop_time(fast.scheme) >= scenario.longest(fast.design, fast.scheme)


def test_a_start_can_begin_with_the_shaft_already_turning() -> None:
    """A fan in a draught, a wheel rolling, a spindle running down: the start test takes the
    speed the shaft has as it begins. The shaft is there at the first instant, the step is
    read from that speed, and a shaft turning against the start is given the time to stop."""
    ws = workspace()
    base = started("example-mosfet", ws) | {"scheme": "sensorless_emf", "fidelity": "averaged"}
    rest = prepared(base | {"scenario": {"kind": "start"}}, ws)
    rpm = rest.design.rpm
    with_it = prepared(base | {"scenario": {"kind": "start", "from_rpm": 0.3 * rpm}}, ws)
    assert with_it.planned.test.initial["omega_m"] == pytest.approx(0.3 * rpm * math.pi / 30.0)
    assert with_it.planned.tracked["from"] == pytest.approx(0.3 * rpm * math.pi / 30.0)
    assert with_it.planned.test.duration == rest.planned.test.duration and "omega_m" not in rest.planned.test.initial
    against = prepared(base | {"scenario": {"kind": "start", "from_rpm": -0.3 * rpm}}, ws)
    assert against.planned.test.duration > rest.planned.test.duration
    ran = posted("/api/control/run", base | {"scenario": {"kind": "start", "from_rpm": 0.3 * rpm}}, ws)
    assert ran["step"]["reached"] and ran["sensing"]["angle_error_peak"] < 10.0


def test_a_shaft_already_at_the_starts_speed_is_not_a_start() -> None:
    ws = workspace()
    base = started("example-mosfet", ws) | {"scheme": "sensorless_emf", "fidelity": "averaged"}
    rpm = prepared(base | {"scenario": {"kind": "start"}}, ws).planned.test.speed(0.0) * 30.0 / math.pi
    for turning in (rpm, 1.3 * rpm):
        with pytest.raises(Refusal, match="already turns"):
            prepared(base | {"scenario": {"kind": "start", "from_rpm": turning}}, ws)
