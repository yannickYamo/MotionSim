"""The C of an inverter's controllers on the grid, compiled with the host's compiler and
replayed on the samples of the simulation's own runs."""

from __future__ import annotations

import numpy as np
import pytest

from motionsim.control import grid_loops as gl
from motionsim.control.codegen import grid_loops as cg
from motionsim.control.codegen import power_loops as existing
from motionsim.control.codegen.replay import compiler
from motionsim.solar import mppt
from motionsim.solar.array import Array
from motionsim.solar.modules import example

ALL = 10**6
GRIDS = {1: gl.Grid(1, 230.0, 50.0, gl.DISTORTED), 3: gl.Grid(3, 400.0, 50.0, gl.DISTORTED)}
RATED = {1: 5.0, 3: 10.0}
pytestmark = pytest.mark.skipif(compiler() is None, reason="no C compiler")


def _held(done: dict, folders: set[str]) -> None:
    assert done["passed"], done["said"]
    assert set(done["controllers"]) == folders
    for found in done["controllers"].values():
        assert found["double"]["worst"] <= 1e-9 and found["float"]["worst"] <= 1e-3
        assert found["double"]["samples"] == found["float"]["samples"] > 100


def _pll_files(phases: int) -> dict[str, str]:
    """A loop through a jump, a step of the frequency and a dip, on a distorted grid."""
    grid = GRIDS[phases]
    g = gl.pll_tuned(grid, 16e3)
    events = (gl.Event(0.02, jump=0.5), gl.Event(0.05, f_step=1.0), gl.Event(0.08, dip=0.2))
    run = gl.pll_through(g, grid, events, 0.12, record=ALL)
    return cg.pll_files(g, phases, run.recorded, ["a jump, a step of the frequency and a dip"])


def _following_files(phases: int) -> dict[str, str]:
    """A current controller through steps of both powers, the last past its limit."""
    inv = gl.inverter_for(RATED[phases], GRIDS[phases])
    rated = inv.kva * 1e3
    asked = gl.Asked(
        np.array([0.0, 0.03, 0.06, 0.09]),
        np.array([0.2, 1.0, 2.0, 2.0]) * rated,
        np.array([0.0, 0.3, 0.3, 0.3]) * rated,
    )
    run = gl.following_through(inv, asked, record=ALL)
    assert run.limited.any() and not run.limited.all()
    return cg.following_files(gl.following_tuned(inv), phases, run.recorded, ["steps of both powers, to the limit"])


@pytest.mark.parametrize("phases", [1, 3])
def test_the_c_of_a_phase_locked_loop_steps_as_the_simulation(phases: int) -> None:
    _held(cg.replay(_pll_files(phases)), {"pll_three" if phases == 3 else "pll_one"})


@pytest.mark.parametrize("phases", [1, 3])
def test_the_c_of_a_current_controller_steps_as_the_simulation(phases: int) -> None:
    _held(cg.replay(_following_files(phases)), {"following_three" if phases == 3 else "following_one"})


def test_the_c_of_the_links_loop_steps_as_the_simulation() -> None:
    inv = gl.inverter_for(10.0, gl.Grid(3, 400.0, 50.0))
    capacitance = gl.usual_link(inv)
    g = gl.link_tuned(inv, capacitance, gl.Store(3e3, 3e3))
    # A cloud, the export limit down to nought (the battery at its limit, the array held), then
    # more asked of the battery than it gives with no array: the loop short.
    site = gl.Site(
        time=np.array([0.0, 0.03, 0.08, 0.13, 0.18]),
        p_pv=np.array([8e3, 3e3, 8e3, 0.0, 0.0]),
        p_load=np.array([1e3, 1e3, 1e3, 1e3, 1e3]),
        export=np.array([10e3, 10e3, 0.0, 0.0, 0.0]),
        p_batt=np.array([0.0, 0.0, 0.0, 2e3, 2e3]),
    )
    run = gl.link_through(g, capacitance, site, record=ALL)
    _held(cg.replay(cg.link_files(g, run.recorded, ["a cloud and a limit"])), {"link"})


@pytest.mark.parametrize("rule", [mppt.perturb_observe, mppt.incremental_conductance])
def test_the_c_of_a_tracker_steps_as_the_simulation(rule) -> None:
    tracker = mppt.Tracker(rule, 1.5)
    light = gl.Light(
        np.array([0.0, 0.2, 0.5, 0.7, 0.7001, 1.0]), np.array([400.0, 400.0, 1000.0, 1000.0, 500.0, 500.0])
    )
    run = gl.mppt_through(tracker, Array(example("roof_400"), 12), light, gl.PvStage(100e-6), record=ALL)
    files = cg.mppt_files(tracker, run.recorded, ["a ramp and a step of the light"])
    done = cg.replay(files)
    _held(done, {f"mppt_{cg.RULES[rule]}"})
    # The tracker moved both ways in the run: the replay saw each branch.
    moves = np.diff([row[0] for row in run.recorded["out"]])
    assert (moves > 0).any() and (moves < 0).any()


def test_a_c_that_steps_otherwise_fails_its_replay() -> None:
    files = _following_files(1)
    name = f"following_one/{cg.FOLLOWING_ONE[1]}"
    assert "s->y - a * s->z" in files[name]
    wrong = files | {name: files[name].replace("s->y - a * s->z", "s->y + a * s->z")}
    done = cg.replay(wrong)
    assert not done["passed"] and done["controllers"]["following_one"]["double"]["compiled"]
    short = _pll_files(3)
    data = f"pll_three/{cg.PLL_THREE[3]}"
    cut = short | {data: "\n".join(short[data].split("\n")[:-20]) + "\n"}
    assert not cg.replay(cut)["passed"]


def test_the_replay_of_the_power_units_controllers_is_called_as_before() -> None:
    assert [folder for folder, _, _ in existing.CONTROLLERS] == ["bus_boost", "forming"]
    assert all(len(names) == 4 for _, names, _ in existing.CONTROLLERS)
    # A bundle with none of a set's controllers is not passed by it.
    assert not existing.replay(_pll_files(3))["passed"]
    assert not cg.replay({})["passed"]
