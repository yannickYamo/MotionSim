"""The gate drive a motion is judged with: chosen for the motion's own peak current, and
checked with the loop inductance it was chosen with."""

from __future__ import annotations

import yaml
from test_control_bench import posted, started, workspace

from motionsim.load import LOAD_TEMPLATE


def followed(l_loop: float | None, torque: float = 1.0, rg_off: float | None = None, peak: float = 120) -> dict:
    """A joint's quick move on the 100 V GaN part at 60 V: the motion peaks near 38 A, many
    times the design point's current."""
    ws = workspace()
    joint = started("example-mosfet", ws)
    conditions = {**joint["conditions"], "v_dc": 60, "rpm": 1500, "torque": torque}
    if l_loop is not None:
        conditions["l_loop"] = l_loop
    if rg_off is not None:
        conditions["rg_off"] = rg_off
    move = [(0.05, 0, peak), (0.3, peak, peak), (0.05, peak, 0)]
    profile = {
        "name": "move",
        "start_angle_deg": 0,
        "segments": [{"duration": d, "speed_start": a, "speed_end": b} for d, a, b in move],
    }
    asked = {"motor": joint["motor"], "conditions": conditions, "device": "example-gan"}
    return posted("/api/cycle", asked | {"load": yaml.safe_load(LOAD_TEMPLATE), "profile": profile}, ws)


def voltage(answer: dict) -> list[tuple[str, str]]:
    return [(c["level"], c["message"]) for c in answer["checks"] if c["topic"] == "voltage"]


def test_a_blank_loop_inductance_is_checked_as_the_one_the_resistor_was_chosen_with():
    blank, given = followed(None), followed(20e-9)
    assert max(blank["i_peak"]) > 30
    assert voltage(blank) == voltage(given)
    # With a turn-off resistor of the user's too small for that current, the check says so with
    # the loop inductance left blank as with the 20 nH typed: it is not passed over.
    fast_blank, fast_given = followed(None, rg_off=2.0), followed(20e-9, rg_off=2.0)
    assert voltage(fast_blank) == voltage(fast_given)
    assert any(level == "fail" and "overshoot" in said for level, said in voltage(fast_blank))


def test_a_motion_does_not_overshoot_the_rating_on_the_resistors_chosen_for_it():
    """The turn-off resistor holds the overshoot at the motion's peak current, not at the
    design point's: 40 V of room on this part, and the motion stays inside it."""
    assert all(level != "fail" for level, _ in voltage(followed(None)))


def test_the_design_torque_does_not_set_a_motions_gate_drive_below_its_peak():
    light, heavy = followed(None, torque=0.2), followed(None, torque=1.0)
    assert voltage(light) == voltage(heavy)


def test_a_motion_says_the_inductance_and_the_resistor_it_was_judged_with():
    """What the motion is judged with is said with it: the 20 nH taken for a blank loop
    inductance, and the turn-off resistor chosen for the motion's peak."""
    blank = followed(None)
    said = " ".join(str(line) for line in blank["taken"])
    assert "loop inductance taken as 20 nH" in said
    # The motion peaks far above the design point: the resistor to fit is the motion's, and both are said.
    assert "fit the turn-off resistor chosen for it" in said and "where the design point alone takes" in said
    calm = " ".join(str(line) for line in followed(None, torque=8.0, peak=5)["taken"])
    assert "fit the turn-off resistor" not in calm  # a motion under the design point changes nothing
    # A turn-off resistor typed is the user's, and is not said to be chosen; the 20 nH still is.
    typed = " ".join(str(line) for line in followed(None, rg_off=2.0)["taken"])
    assert "loop inductance taken as 20 nH" in typed and "fit the turn-off resistor" not in typed
    assert "loop inductance taken" not in " ".join(str(line) for line in followed(20e-9)["taken"])


def test_a_motion_just_under_the_design_point_is_not_said_to_be_above_it() -> None:
    """The motion's resistor is chosen with a twentieth of room over its most current: a motion
    whose most current is under the design point's says nothing of a resistor to fit."""
    near = " ".join(str(line) for line in followed(None, torque=4.0)["taken"])
    assert "fit the turn-off resistor" not in near
