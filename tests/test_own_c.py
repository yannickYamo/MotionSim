"""The user's own control law, in C, run closed loop against the design beside the lab's own:
our C given back unchanged agrees throughout, a changed gain is found where it first shows,
and a C that does not build, crashes, loops or reaches out is refused in words."""

from __future__ import annotations

import re
import sys

import pytest
from test_control_bench import started, workspace

from motionsim.control.codegen import generate, own_loop, replay
from motionsim.service.control.export_c import _design_lines
from motionsim.service.control.running import prepared
from motionsim.service.routes import dispatch

pytestmark = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
STEP = "void motionsim_ctrl_step(motionsim_ctrl_state *s, const motionsim_ctrl_in *in, motionsim_ctrl_out *out) {"


def request(scheme: str = "foc_servo", kind: str | None = None) -> tuple[dict, str, object]:
    """A lab request for a made-up part, and the C exported for it."""
    ws = workspace()
    data = started("example-mosfet", ws) | {"scheme": scheme}
    if kind is not None:
        data["scenario"] = {"kind": kind}
    ready = prepared(data, ws)
    return data, generate(ready.compiled, ready.ctx, _design_lines(ready.design)).source, ws


def own(data: dict, files: dict, ws) -> tuple[int, dict]:
    return dispatch("/api/control/own", data | {"files": files}, ws)


@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf", "compressor_smooth"])
def test_our_own_c_given_back_steps_as_the_lab_does_throughout(scheme) -> None:
    data, source, ws = request(scheme)
    status, body = own(data, {"motionsim_ctrl.c": source}, ws)
    assert status == 200, body
    assert body["first_difference"] is None, body["first_difference"]
    assert body["ours"]["level"] == body["theirs"]["level"]
    assert body["ours"]["verdict"]["key"] == body["theirs"]["verdict"]["key"]
    assert body["ours"]["timing"]["steps"] == body["theirs"]["timing"]["steps"] > 100
    assert "plant.i_a" in body["compared"] and set(body["theirs"]["series"]["wires"]) == set(
        body["ours"]["series"]["wires"]
    )
    assert "steps as the lab's control does" in body["said"]


def test_a_halved_gain_of_the_current_loop_is_found_where_it_first_shows() -> None:
    data, source, ws = request("foc_servo", "speed_step")
    kp = re.search(r"CURRENT_KP_Q = MS_C\(([0-9.e+-]+)\)", source)
    assert kp is not None
    halved = source.replace(kp[0], f"CURRENT_KP_Q = MS_C({float(kp[1]) / 2!r})")
    status, body = own(data, {"motionsim_ctrl.c": halved}, ws)
    assert status == 200, body
    first = body["first_difference"]
    assert first is not None and first["unit"] in ("A", "V"), first
    assert first["wire"].startswith(("current.", "plant.i_")), first
    # The speed step asks at once: the regulator's voltage parts within the first few instants.
    assert 0.0 < first["t"] < 20 * 5e-5 and first["share"] > own_loop.AGREE
    assert first["ours"] != first["theirs"]
    assert body["theirs"]["verdict"]["findings"] is not None and body["theirs"]["level"]
    assert first["wire"] in body["said"]


def test_a_c_that_does_not_compile_is_refused_with_the_compilers_first_error() -> None:
    data, source, ws = request()
    status, body = own(data, {"motionsim_ctrl.c": source.replace(STEP, STEP + "\n    this is not C;", 1)}, ws)
    assert status == 422, body
    assert body["refused"].startswith("the C did not compile: motionsim_ctrl.c:"), body
    assert "error" in body["refused"] and "Traceback" not in body["refused"] and body["field"] == "files"


def test_a_c_without_a_function_of_the_interface_is_refused_by_its_name() -> None:
    data, source, ws = request()
    cut = re.sub(r"void motionsim_ctrl_warm\(.*?\n}\n", "", source, count=1, flags=re.DOTALL)
    status, body = own(data, {"motionsim_ctrl.c": cut}, ws)
    assert status == 422 and "motionsim_ctrl_warm" in body["refused"], body


@pytest.mark.parametrize(
    ("fault", "said"),
    [
        ("{ static int n = 0; if (++n > 10) { volatile int *p = 0; *p = 1; } }", "crashed at t = "),
        ("{ static int n = 0; volatile int spin = 1; if (++n > 10) while (spin) {} }", "did not answer within"),
    ],
)
def test_a_c_that_crashes_or_loops_is_refused_in_time_and_the_server_goes_on(fault, said) -> None:
    data, source, ws = request()
    status, body = own(data, {"motionsim_ctrl.c": source.replace(STEP, f"{STEP}\n    {fault}", 1)}, ws)
    assert status == 422, body
    assert said in body["refused"] and body["field"] == "files", body
    status, body = own(data, {"motionsim_ctrl.c": source}, ws)
    assert status == 200 and body["first_difference"] is None


def test_a_c_that_reaches_past_its_files_is_refused_before_it_is_built() -> None:
    data, source, ws = request()
    status, body = own(data, {"motionsim_ctrl.c": "#include <sys/socket.h>\n" + source}, ws)
    assert status == 422 and "sys/socket.h" in body["refused"], body
    status, body = own(data, {"../x.c": source, "y.txt": ""}, ws)
    assert status == 422 and body["field"] == "files", body
    status, body = own(data, {}, ws)
    assert status == 422, body


def test_the_engine_in_the_browser_refuses_it_in_words(monkeypatch) -> None:
    data, source, ws = request()
    monkeypatch.setattr(sys, "platform", "emscripten")
    status, body = own(data, {"motionsim_ctrl.c": source}, ws)
    assert status == 422 and "needs the app on your machine" in body["refused"], body


def test_the_terminal_runs_your_c_from_files_and_says_where_it_parts(capsys, tmp_path) -> None:
    import json

    import yaml

    from motionsim import cli
    from motionsim.design import starting_setup

    design = tmp_path / "design.yaml"
    design.write_text(yaml.safe_dump(starting_setup("example-mosfet", workspace())), encoding="utf-8")
    _, source, _ = request()
    law = tmp_path / "motionsim_ctrl.c"
    law.write_text(source, encoding="utf-8")
    capsys.readouterr()
    status = cli.main(["control", "own-c", str(design), "--scheme", "foc_servo", "--c", str(law), "--json"])
    answer = json.loads(capsys.readouterr().out)
    assert status == 0 and answer["first_difference"] is None, answer["said"]
    law.write_text(source.replace(STEP, STEP + "\n    nope;", 1), encoding="utf-8")
    status = cli.main(["control", "own-c", str(design), "--scheme", "foc_servo", "--c", str(law)])
    assert status != 0 and "did not compile" in capsys.readouterr().err


def encoded(kind: str | None = None) -> tuple[dict, str, object]:
    """A lab request whose position is read through an encoder of 4096 counts, and its C."""
    from test_control_bench import posted

    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(s for s in posted("/api/control/presets", base, ws)["schemes"] if s["id"] == "foc_servo")
    position = next(b for b in scheme["blocks"] if b["name"] == "position")
    position["params"] = {**position["params"], "sensor": "encoder", "counts": 4096.0}
    data = base | {"scheme": scheme} | ({"scenario": {"kind": kind}} if kind else {})
    return data, exported(data, ws).source, ws


def exported(data: dict, ws):
    ready = prepared(data, ws)
    return generate(ready.compiled, ready.ctx, _design_lines(ready.design))


def turned(body: dict) -> float:
    """The most the plant's own electrical angle reached through the run, rad."""
    series = body["ours"]["series"]
    return max(abs(x) for x in series["wires"]["plant.theta_e"] if x is not None)


def test_the_c_is_handed_the_angle_as_a_sensor_gives_it_within_half_a_turn() -> None:
    data, source, ws = request("foc_servo")
    seen = "if (!(in->theta_e >= -3.141592653589793 && in->theta_e <= 3.141592653589793)) abort();"
    law = "#include <stdlib.h>\n" + source.replace(STEP, f"{STEP}\n    {seen}", 1)
    status, body = own(data, {"motionsim_ctrl.c": law}, ws)
    assert status == 200 and body["first_difference"] is None, body
    assert turned(body) > 4 * 3.141592653589793  # the plant's angle went round; the C's stayed within half a turn


def test_through_an_encoder_the_c_is_handed_its_count_and_steps_as_the_lab_does() -> None:
    data, source, ws = encoded()
    assert "unsigned long encoder_count;" in exported(data, ws).header and "in->encoder_count" in source
    seen = "if (in->encoder_count >= 4096ul) abort();"
    law = "#include <stdlib.h>\n" + source.replace(STEP, f"{STEP}\n    {seen}", 1)
    status, body = own(data, {"motionsim_ctrl.c": law}, ws)
    assert status == 200 and body["first_difference"] is None, body
    assert body["ours"]["level"] == body["theirs"]["level"]


def test_a_c_that_takes_the_counts_wrap_the_wrong_way_is_found_at_the_wrap() -> None:
    """The count wraps at each turn of the shaft, as an encoder's timer does: a law that adds the
    turn it should take out reads a speed that jumps there. Handed the plant's angle unwrapped,
    the count never wrapped and the fault stayed hidden."""
    data, source, ws = encoded()
    taken_out = "b->turns -= (unsigned)(int)MS_FLOOR("
    assert source.count(taken_out) == 1
    wrong = source.replace(taken_out, "b->turns += (unsigned)(int)MS_FLOOR(")
    status, body = own(data, {"motionsim_ctrl.c": wrong}, ws)
    assert status == 200, body
    first = body["first_difference"]
    assert first is not None and first["wire"] == "position.omega_m", first
    # Not at the start: where the shaft first turns past the count's wrap, by more than its speed.
    assert first["t"] > 0.0 and first["share"] > 1.0, first
    assert "position.omega_m" in body["said"]
