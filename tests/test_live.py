"""The live link: the law running free on the emulated board on its own time, streamed beside
the twin's run of the same test; a gain set while it runs shows on the streamed wires after the
sample it was set at; stopped, the gains as set come back as a design edit the lab's own run
takes."""

from __future__ import annotations

import sys
import time

import numpy as np
import pytest
from test_control_bench import started, workspace

from motionsim.control.codegen import m4, replay
from motionsim.service.control import live
from motionsim.service.routes import dispatch, stream

pytestmark = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
on_chip = pytest.mark.skipif(not m4.here(), reason="no arm-none-eabi-gcc and qemu-system-arm on this machine")


@pytest.fixture
def lab():
    ws = workspace()
    data = started("example-mosfet", ws) | {"scheme": "foc_servo", "scenario": {"kind": "speed_step"}}
    yield data, ws
    if live._open is not None:
        live._close(live._open)


def until(ws, samples: int, since: int = 0, seconds: float = 10.0) -> dict:
    """What the board streams from frame `since` until it has passed `samples`."""
    ends = time.monotonic() + seconds
    while True:
        status, got = dispatch("/api/control/live/read", {"since": since}, ws)
        assert status == 200, got
        if (got["sample"] and got["sample"][-1] >= samples) or time.monotonic() > ends:
            return got
        time.sleep(0.05)


@pytest.mark.parametrize("core", ["host", pytest.param("cortex-m4", marks=on_chip)])
def test_a_gain_set_while_the_board_runs_shows_after_it_and_comes_back_as_a_design_edit(lab, core) -> None:
    data, ws = lab
    status, begun = dispatch("/api/control/live/start", data | {"core": core}, ws)
    assert status == 200, begun
    assert begun["core"] == core
    assert "current.v_q" in begun["wires"] and begun["every"] == 20 and begun["test"] == "speed_step"
    assert {"name": "CURRENT_KP_Q", "block": "current", "param": "kp_q"} in begun["settable"]
    first = until(ws, 4000)  # 0.2 s of the board's own time: past the speed step, settled
    assert first["running"] and first["sample"][:3] == [0, 20, 40]
    asked = 10 * 0.44428403307066855
    status, done = dispatch("/api/control/live/set", {"block": "current", "param": "kp_q", "value": asked}, ws)
    # The core holds the gain in the law's own real: single precision on the Cortex-M4.
    kp = asked if core == "host" else float(np.float32(asked))
    assert status == 200 and done["value"] == kp and done["was"] == pytest.approx(0.444284, rel=1e-5), done
    status, again = dispatch("/api/control/live/set", {"name": "CURRENT_KP_Q", "value": asked}, ws)
    assert status == 200 and again["was"] == kp, again  # read back by a get before it is set again
    after = until(ws, done["sample"] + 2000, first["next"])
    samples = np.array(first["sample"] + after["sample"])
    vq = np.array(first["wires"]["current.v_q"] + after["wires"]["current.v_q"])
    before, past = vq[(samples > 3000) & (samples <= done["sample"])], vq[samples > done["sample"] + 200]
    # Settled, the q-axis voltage stands still (to the rounding of single precision on the Cortex-M4,
    # a few parts in ten million of its 22 V); ten times the gain, a sample late, it rings.
    still = 1e-6 if core == "host" else 1e-4
    assert np.std(before) < still and np.std(past) > 1.0, (np.std(before), np.std(past))
    status, end = dispatch("/api/control/live/stop", {}, ws)
    assert status == 200, end
    assert end["samples"] >= done["sample"] + 2000 and live._open is None
    twin, board = end["twin"], end["live"]
    n = min(len(twin["sample"]), len(board["sample"]))
    assert n > 20 and twin["sample"][:n] == board["sample"][:n]
    speed = np.array(twin["wires"]["plant.omega_m"][:n]) - np.array(board["wires"]["plant.omega_m"][:n])
    assert np.max(np.abs(speed)) < 0.01 * np.max(np.abs(twin["wires"]["plant.omega_m"]))  # the board follows the twin
    edits = end["write_back"]["edits"]
    assert edits == [{"block": "current", "param": "kp_q", "value": kp, "was": done["was"]}]
    status, ran = dispatch("/api/control/run", data | {"scheme": end["write_back"]["scheme"]}, ws)
    assert status == 200, ran
    tuned = ran["quality"]["tuned"]["edits"]
    assert [(e["block"], e["param"], e["now"]) for e in tuned] == [("current", "kp_q", kp)]


def test_one_live_link_at_a_time_and_none_to_stop_once_stopped(lab) -> None:
    data, ws = lab
    status, _ = dispatch("/api/control/live/start", data | {"pace": 0.5}, ws)
    assert status == 200
    status, again = dispatch("/api/control/live/start", data, ws)
    assert status == 422 and "a live link is open already" in again["refused"]
    status, refused = dispatch("/api/control/live/set", {"name": "NOT_A_GAIN", "value": 1.0}, ws)
    assert status == 422 and "no settable figure NOT_A_GAIN" in refused["refused"]
    status, _ = dispatch("/api/control/live/stop", {}, ws)
    assert status == 200
    status, none = dispatch("/api/control/live/stop", {}, ws)
    assert status == 422 and "no live link is open" in none["refused"]


def test_a_streamed_read_let_go_of_closes_the_link(lab) -> None:
    data, ws = lab
    status, _ = dispatch("/api/control/live/start", data | {"wires": ["plant.omega_m", "current.v_q"]}, ws)
    assert status == 200
    lines = stream("/api/control/live/read", {"seconds": 5}, ws)
    probes = [next(lines) for _ in range(3)]
    assert all(set(p["probe"]["wires"]) == {"plant.omega_m", "current.v_q"} for p in probes)
    assert probes[-1]["probe"]["next"] > 0
    lines.close()
    assert live._open is None


def test_a_link_nobody_asks_of_is_closed_after_its_idle_budget(lab, monkeypatch) -> None:
    data, ws = lab
    monkeypatch.setattr(live, "IDLE_SECONDS", 0.3)
    status, _ = dispatch("/api/control/live/start", data, ws)
    assert status == 200
    ends = time.monotonic() + 5
    while live._open is not None and time.monotonic() < ends:
        time.sleep(0.1)
    assert live._open is None


def test_the_live_link_is_refused_on_the_browser_engine_and_for_a_wire_the_law_has_not(lab, monkeypatch) -> None:
    data, ws = lab
    status, body = dispatch("/api/control/live/start", data | {"wires": ["nowhere.x"]}, ws)
    assert status == 422 and "no wire nowhere.x" in body["refused"], body
    monkeypatch.setattr(sys, "platform", "emscripten")
    status, body = dispatch("/api/control/live/start", data, ws)
    assert status == 422 and "needs the app on your machine" in body["refused"], body
