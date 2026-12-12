"""The firmware against the twin: with no fault, every covered scheme's firmware (its application
layer in RUN, its law) steps as the lab's control does; every fault of the drive's table reaches its
safe state within its limit on the usual drive; a seeded bug is caught by the fault it hides from;
and the route, the terminal and the agent's tool give the same table."""

from __future__ import annotations

import json
import shutil
import tempfile
from importlib.resources import files
from pathlib import Path

import pytest
from test_control_bench import started, workspace

from motionsim.control.codegen import (
    SCHEMES,
    fault_table,
    fw_project,
    generate,
    m4,
    own_loop,
    pil,
    replay,
    unit_firmware,
)
from motionsim.control.codegen import faults_firmware as fwf
from motionsim.service.control import firmware
from motionsim.service.control.export_c import _design_lines, firmware_of
from motionsim.service.control.running import prepared
from motionsim.service.routes import dispatch

pytestmark = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
on_chip = pytest.mark.skipif(not m4.here(), reason="no arm-none-eabi-gcc and qemu-system-arm on this machine")


def request(scheme: str = "foc_servo") -> tuple[dict, object]:
    ws = workspace()
    return started("example-mosfet", ws) | {"scheme": scheme}, ws


@pytest.mark.parametrize("scheme", SCHEMES)
def test_with_no_fault_every_covered_schemes_firmware_steps_as_the_lab_does(scheme) -> None:
    data, ws = request(scheme)
    ready = prepared(data, ws)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    with tempfile.TemporaryDirectory() as where:
        program = fwf.built(firmware_of(ready, generated), generated, generated.source, Path(where))
        matched = firmware._matched(data, ws, program, generated)
    assert matched["first_difference"] is None, matched["first_difference"]
    assert matched["agree"] == own_loop.AGREE == 1e-9
    assert {"plant.i_a", "plant.omega_m", "modulator.d_a"} <= set(matched["compared"])
    assert "never leaves RUN" in matched["said"]


@on_chip
@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf", "foc_torque", "discrete_high_speed"])
def test_with_no_fault_the_firmware_on_the_cortex_m4_steps_as_the_lab_does_within_the_float_bound(scheme) -> None:
    data, ws = request(scheme)
    ready = prepared(data, ws)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    with tempfile.TemporaryDirectory() as where:
        shim = fwf.built(firmware_of(ready, generated), generated, generated.source, Path(where), m4.CORE)
        matched = firmware._matched(data, ws, shim, generated)
    assert shim.core == m4.CORE and shim.args[-2:] == ("-kernel", str(Path(where) / "image.elf"))
    assert matched["first_difference"] is None, matched["first_difference"]
    assert matched["agree"] == pil.FLOAT_AGREE and "never leaves RUN" in matched["said"]


def _rows(answer: dict) -> dict[str, dict]:
    return {row["fault"]: row for row in answer["faults"]}


@pytest.mark.parametrize("core", ["host", pytest.param("cortex-m4", marks=on_chip)])
def test_every_fault_of_the_drives_table_reaches_its_safe_state_within_its_limit(core) -> None:
    data, ws = request()
    status, answer = dispatch("/api/control/firmware/faults", data | {"core": core}, ws)
    assert status == 200, answer
    assert answer["target"]["core"] == core
    rows = _rows(answer)
    assert list(rows) == list(fault_table.DRIVE)
    for fault, row in rows.items():
        assert row["applies"] and row["reached"], (fault, row["why"])
    # Every gate off on the overcurrent, within two PWM periods of the current crossing 112 A.
    assert rows["overcurrent"]["cause"] == "overcurrent" and rows["overcurrent"]["gates"] == "off"
    assert 0.0 <= rows["overcurrent"]["after"] <= 2 * 50e-6 == rows["overcurrent"]["limit"]
    # The low switches on as the link passes 80 V, braking into a full pack: it peaks under the 100 V switch.
    assert rows["full_pack"]["gates"] == "short" and 80.0 < rows["full_pack"]["peak_v"] < 100.0
    # 3000 rpm with 7 pole pairs is under the 3750 rpm where the magnet passes the 48 V link: it coasts.
    assert rows["encoder"]["gates"] == rows["open_switch"]["gates"] == "off"
    assert rows["encoder"]["cause"] == "encoder" and rows["open_switch"]["cause"] == "open phase"
    assert rows["encoder"]["after"] < rows["encoder"]["limit"] < 1e-3
    assert rows["open_switch"]["after"] < rows["open_switch"]["limit"] == pytest.approx(3 * 60 / (7 * 3000))
    assert rows["load_step"]["tripped"] is None and rows["load_step"]["peak"] < 112.0
    assert answer["matched"]["first_difference"] is None
    assert answer["matched"]["agree"] == (own_loop.AGREE if core == "host" else pil.FLOAT_AGREE)
    assert answer["said"].startswith("5 of 5 faults reach their safe state within their limit")
    assert answer["chip"]["syntax"]["passed"] and answer["chip"]["built"] is (shutil.which(m4.CROSS) is not None)
    if core == "cortex-m4":
        assert "ran on an emulated Cortex-M4 in single precision" in answer["said"]
        assert "(fw_chip.c) is built and linked, not run" in answer["said"]
    series = rows["overcurrent"]["series"]
    assert {"plant.i_a", "plant.v_dc", "firmware.state", "firmware.gates"} <= set(series["wires"])


def test_a_sensorless_scheme_leaves_the_encoder_out_and_a_torque_scheme_the_load_step() -> None:
    data, ws = request("sensorless_emf")
    design = prepared(data, ws)
    assert (
        fault_table.left_out("encoder", design.scheme, design.design)
        == "the scheme reads no encoder: there is none to lose"
    )
    torque = prepared(request("foc_torque")[0], ws)
    assert "takes a torque" in (fault_table.left_out("load_step", torque.scheme, torque.design) or "")
    assert fault_table.left_out("open_switch", torque.scheme, torque.design) is None


@pytest.mark.parametrize("core", ["host", pytest.param("cortex-m4", marks=on_chip)])
def test_a_seeded_bug_is_caught_and_named_by_the_fault_it_hides_from(core) -> None:
    data, ws = request()
    name = "overcurrent_one_sign"
    template = files("motionsim.control.codegen") / "templates" / "stm32g4" / "fw_app.c"
    assert fw_project.SEEDED[name][0] in template.read_text(encoding="utf-8")
    status, answer = dispatch("/api/control/firmware/faults", data | {"seeded": name, "core": core}, ws)
    assert status == 200, answer
    assert answer["target"]["core"] == core
    rows = _rows(answer)
    caught = rows["overcurrent"]
    assert not caught["reached"] and caught["after"] > caught["limit"], caught
    assert any("after, the limit" in why for why in caught["why"])
    assert "missed: an overcurrent" in answer["said"] and answer["seeded"] == name
    assert all(rows[f]["reached"] for f in ("open_switch", "encoder", "full_pack", "load_step"))


def test_an_unknown_seeded_bug_is_refused_by_its_name() -> None:
    data, ws = request()
    status, answer = dispatch("/api/control/firmware/faults", data | {"seeded": "nothing"}, ws)
    assert status == 422 and "no seeded bug called nothing" in answer["refused"], answer


def test_the_terminal_gives_the_table_and_fails_on_a_missed_fault(capsys, tmp_path) -> None:
    import yaml

    from motionsim import cli
    from motionsim.design import starting_setup

    design = tmp_path / "design.yaml"
    design.write_text(yaml.safe_dump(starting_setup("example-mosfet", workspace())), encoding="utf-8")
    capsys.readouterr()
    status = cli.main(["control", "firmware-faults", str(design), "--scheme", "foc_servo", "--seeded",
                       "overcurrent_one_sign", "--json"])  # fmt: skip
    answer = json.loads(capsys.readouterr().out)
    assert status == 1 and not _rows(answer)["overcurrent"]["reached"]


@pytest.mark.parametrize("core", ["host", pytest.param("cortex-m4", marks=on_chip)])
def test_the_usual_units_supervisor_stops_both_stages_when_its_pack_opens_and_rides_its_load_steps(core) -> None:
    status, answer = dispatch("/api/unit/firmware/faults", {"core": core}, workspace())
    assert status == 200, answer
    assert answer["target"]["core"] == core
    rows = _rows(answer)
    assert list(rows) == list(unit_firmware.UNIT)
    found = {x["name"]: x["value"] for x in answer["levels"]}
    # The usual unit: an 800 V bus held by its boost, a 400 V output, a pack cut at 320 V.
    assert found["FW_U_BUS_UNDER"] == pytest.approx(400 * 2**0.5) and found["FW_U_PACK_UNDER"] == 320.0
    assert found["FW_U_BUS_OVER"] == pytest.approx(1.05 * 1.1 * 800)
    cut = rows["pack_cutoff"]
    assert cut["reached"] and cut["cause"] == "bus under", cut["why"]
    assert 0.0 <= cut["after"] <= cut["limit"] and cut["tripped"] > unit_firmware.CUT_AT
    assert cut["least_bus"] > 0.5 * found["FW_U_BUS_UNDER"]
    step = rows["unit_load_step"]
    assert step["reached"] and step["tripped"] is None and step["peak"] < found["FW_U_OUTPUT_OVER"]
    assert rows["grid_loss"]["why"] == "the unit has no grid: there is none to lose"
    assert rows["pv_step"]["why"] == "the unit has no solar stage: there is no sun to step"
    assert answer["said"].startswith("2 of 2 faults reach their safe state within their limit. The supervisor ran on")


def test_a_solar_homes_grid_and_sun_are_said_to_be_off_the_shared_bus_and_the_rest_reached() -> None:
    from motionsim.service.unit.defaults import HOME

    status, answer = dispatch("/api/unit/firmware/faults", HOME, workspace())
    assert status == 200, answer
    rows = _rows(answer)
    for fault in ("grid_loss", "pv_step"):
        assert not rows[fault]["applies"] and "not on the shared bus's twin yet" in rows[fault]["why"]
    assert rows["pack_cutoff"]["reached"] and rows["unit_load_step"]["reached"], answer["said"]
