"""A unit stage's controller of the user's own, in C, run closed loop beside ours in the stage's
run (and in every stage's run at once on the bus): our C given back steps as ours throughout
with the same figures, a changed gain is found where it first shows, and a C that does not
build, crashes or leaves out a function of its interface is refused in words."""

from __future__ import annotations

import json
import re
import sys
import tempfile
from functools import cache
from pathlib import Path

import pytest

from motionsim.control.codegen import replay
from motionsim.service.routes import dispatch
from motionsim.service.unit import export_c
from motionsim.service.workspace import Workspace

pytestmark = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
BRIDGED = {"boost": {"kind": "dab"}, "inverter": {"legs": "t_type"}, "chargers": {"kind": "cllc"}}
RESONANT = {"boost": {"kind": "cllc"}, "inverter": {"legs": "npc"}}
FOLDERS = {"bus": "bus_boost", "inverter": "forming", "aux": "aux_dab", "charger": "charger_dab"}


def workspace() -> Workspace:
    return Workspace(Path(tempfile.mkdtemp()))


@cache
def exported(unit: str) -> dict[str, str]:
    """The unit's C as /api/unit/export_c writes it (unit: the request, as JSON)."""
    return export_c(json.loads(unit), workspace())


def ours(unit: dict, folder: str) -> dict[str, str]:
    return {f"motionsim_{folder}.c": exported(json.dumps(unit, sort_keys=True))[f"{folder}/motionsim_{folder}.c"]}


def own(unit: dict, stage: str, files: dict, run: str = "stage") -> tuple[int, dict]:
    return dispatch("/api/unit/own", unit | {"stage": stage, "files": files, "run": run}, workspace())


def agrees(body: dict) -> None:
    assert body["first_difference"] is None, body["first_difference"]
    assert body["differ"] == []
    # The same to the last bit on the system the figures are made on; elsewhere the maths library
    # may round the last one otherwise, and the comparison above is the one held.
    if sys.platform == "linux":
        assert body["ours"]["figures"] == body["theirs"]["figures"]
        assert body["ours"]["traces"] == body["theirs"]["traces"]
    assert "as ours does throughout" in body["said"] and "its figures are the same" in body["said"]


@pytest.mark.parametrize("stage", ["bus", "inverter", "aux", "charger"])
def test_our_own_c_of_each_stage_given_back_steps_as_ours_throughout(stage) -> None:
    status, body = own({}, stage, ours({}, FOLDERS[stage]))
    assert status == 200, body
    agrees(body)
    assert body["c"] == FOLDERS[stage] and body["run"] == "stage"
    assert body["compared"][0] in ("v_bus", "v_out", "v_c_a") and len(body["compared"]) >= 5


@pytest.mark.parametrize(
    ("unit", "stage", "folder"),
    [
        (BRIDGED, "bus", "bus_dab"),
        (RESONANT, "bus", "bus_cllc"),
        (BRIDGED, "inverter", "forming3"),
        (BRIDGED, "charger", "charger_cllc"),
    ],
)
def test_our_own_c_steps_as_ours_on_the_bridges_and_on_three_level_legs(unit, stage, folder) -> None:
    status, body = own(unit, stage, ours(unit, folder))
    assert status == 200 and body["c"] == folder, body
    agrees(body)


def test_our_own_c_steps_as_ours_with_every_stage_at_once_on_the_bus() -> None:
    status, body = own({}, "aux", ours({}, "aux_dab"), run="together")
    assert status == 200, body
    agrees(body)
    assert body["run"] == "together" and "ok" in body["ours"]["figures"]


@pytest.mark.parametrize(
    ("stage", "gain"),
    [("bus", "BB_KP_I"), ("aux", "AUX_DAB_K_PHI")],
)
def test_a_halved_gain_in_a_stages_c_is_found_where_it_first_shows(stage, gain) -> None:
    files = ours({}, FOLDERS[stage])
    ((name, source),) = files.items()
    found = re.search(rf"#define {gain} \(\(\w+\)([0-9.e+-]+)\)", source)
    assert found is not None, gain
    halved = source.replace(found[0], found[0].replace(found[1], repr(float(found[1]) / 2)))
    status, body = own({}, stage, {name: halved})
    assert status == 200, body
    first = body["first_difference"]
    assert first is not None and first["figure"] in body["compared"], first
    assert first["share"] > body["agree"] and first["ours"] != first["theirs"] and first["t"] >= 0.0
    assert first["figure"] in body["said"] and "first part at t = " in body["said"]


def test_a_stages_c_that_does_not_compile_crashes_or_leaves_a_function_out_is_refused_in_words() -> None:
    ((name, source),) = ours({}, "bus_boost").items()
    step = "bb_real bb_step(bb_state *s, bb_real v_bus, bb_real i_l, bb_real v_pack, bb_real p_ff) {"
    assert step in source
    status, body = own({}, "bus", {name: source.replace(step, step + "\n  this is not C;", 1)})
    assert status == 422 and body["refused"].startswith("the C did not compile: "), body
    crash = "{ static int n = 0; if (++n > 10) { volatile int *p = 0; *p = 1; } }"
    status, body = own({}, "bus", {name: source.replace(step, f"{step}\n  {crash}", 1)})
    assert status == 422 and "crashed at t = " in body["refused"] and body["field"] == "files", body
    cut = re.sub(r"void bb_settle\(.*?\n}\n", "", source, count=1, flags=re.DOTALL)
    status, body = own({}, "bus", {name: cut})
    assert status == 422 and "the C has no bb_settle" in body["refused"], body


def test_a_stage_the_unit_has_not_or_names_not_is_refused() -> None:
    ((name, source),) = ours({}, "bus_boost").items()
    status, body = own({"boost": None}, "bus", {name: source})
    assert status == 422 and body["field"] == "stage" and "no bus stage" in body["refused"], body
    status, body = own({}, "motor", {name: source})
    assert status == 422 and body["field"] == "stage", body
    status, body = own({}, "bus", {name: source}, run="always")
    assert status == 422 and body["field"] == "run", body
    status, body = dispatch("/api/unit/own", {"stage": "bus"}, workspace())
    assert status == 422, body


def test_the_terminal_runs_a_stages_c_and_says_where_it_parts(capsys, tmp_path) -> None:
    from motionsim import cli

    law = tmp_path / "motionsim_aux_dab.c"
    ((_, source),) = ours({}, "aux_dab").items()
    law.write_text(source, encoding="utf-8")
    capsys.readouterr()
    status = cli.main(["unit", "own-c", "--stage", "aux", "--c", str(law), "--json"])
    answer = json.loads(capsys.readouterr().out)
    assert status == 0 and answer["first_difference"] is None, answer["said"]
    law.write_text(source.replace("aux_dab_real e = ", "aux_dab_real e = (aux_dab_real)0.5 * ", 1), encoding="utf-8")
    status = cli.main(["unit", "own-c", "--stage", "aux", "--c", str(law)])
    said = capsys.readouterr().out
    assert status == 1 and "first part at t = " in said, said
