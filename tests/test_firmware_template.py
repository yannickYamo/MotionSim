"""The firmware project from its fixed template: written for a drive design, its files pass the host
compiler's syntax check with the register header as their stub, every trip level in fw_config.h is
the design's own limit, and the dead time is the design's, rounded up to the timer's clock."""

from __future__ import annotations

import re
import shutil
from dataclasses import replace
from importlib.resources import files

import pytest
from test_control_bench import started, workspace

from motionsim.control.codegen import fw_project, generate, m4, replay
from motionsim.labplan import CASE_UNDER
from motionsim.service.control.export_c import _design_lines, firmware_of
from motionsim.service.control.running import prepared

needs_compiler = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
DEFINED = re.compile(r"^#define (FW_\w+) (-?[0-9.e+-]+) /\*", re.MULTILINE)


def made(scheme: str = "foc_servo"):
    ws = workspace()
    ready = prepared(started("example-mosfet", ws) | {"scheme": scheme}, ws)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    return ready, generated, firmware_of(ready, generated)


def test_the_project_is_the_template_with_its_config_written_for_the_design() -> None:
    _, _, project = made()
    assert sorted(project.files) == sorted([*fw_project.TEMPLATE, "fw_config.h"])
    for name in fw_project.TEMPLATE:
        template = files("motionsim.control.codegen") / "templates" / "stm32g4" / name
        assert project.files[name] == template.read_text(encoding="utf-8")
    config = project.files["fw_config.h"]
    for mode in ("pwm_test", "current", "full"):
        assert mode in config
    assert "#define FW_FILL_IN(in, adc, speed, torque, t)" in config and "(in)->cmd_speed" in config
    assert "FW_HAS_ENCODER 1" in config


def test_the_trip_levels_are_the_designs_limits_each_with_its_source() -> None:
    ready, _, project = made()
    found = {name: float(value) for name, value in DEFINED.findall(project.files["fw_config.h"])}
    design, ratings = ready.design, ready.rest["device"].ratings
    # The made-up MOSFET's design: a 89.6 A peak limit, a 48 V supply, a 100 V and 175 degC switch.
    assert design.limit == pytest.approx(89.6045713119593) and ratings.v_max == 100.0 and ratings.tj_max == 175.0
    assert found["FW_I_TRIP"] == pytest.approx(1.25 * 89.6045713119593, rel=1e-12)
    assert found["FW_V_OVER"] == pytest.approx(80.0, rel=1e-12)
    assert found["FW_V_UNDER"] == pytest.approx(0.6 * 48.0, rel=1e-12)
    assert found["FW_T_OVER"] == pytest.approx(175.0 - CASE_UNDER, rel=1e-12)
    assert found["FW_I_LIMIT"] == pytest.approx(89.6045713119593, rel=1e-12)
    assert found["FW_TS"] == pytest.approx(1.0 / 20000.0) and found["FW_ARR"] == 4250.0
    config = project.files["fw_config.h"]
    for level in project.levels:
        line = next(x for x in config.splitlines() if x.startswith(f"#define {level.name} "))
        assert level.source.split(",")[0] in line


def test_the_dead_time_is_the_designs_rounded_up_to_the_timers_clock() -> None:
    ready, _, project = made()
    code, clocks, seconds, _ = project.dead
    # 330 ns at 170 MHz is 56.1 clocks: 57, in the field's first range.
    assert ready.design.t_dead == pytest.approx(330e-9) and (code, clocks) == (57, 57)
    assert seconds == pytest.approx(57 / 170e6) and seconds >= ready.design.t_dead
    # 1 us is 170 clocks: the second range, (64 + 21) x 2.
    long_dead = fw_project.dead_time(replace(ready.design, t_dead=1e-6), 170e6)
    assert long_dead[:2] == (0x80 | 21, 170)


@needs_compiler
@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf", "foc_torque"])
def test_the_project_passes_the_host_compilers_syntax_check_with_its_stub_registers(scheme) -> None:
    _, generated, project = made(scheme)
    checked = fw_project.syntax(project, generated)
    assert checked["ran"] and checked["passed"], checked["said"]
    assert "for syntax" in checked["said"]


@pytest.mark.skipif(shutil.which(m4.CROSS) is None or shutil.which("make") is None, reason="no arm-none-eabi-gcc")
@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf", "compressor_smooth"])
def test_make_builds_the_firmware_for_the_chip_with_no_warning_and_it_fits_the_smallest_part(scheme) -> None:
    _, generated, project = made(scheme)
    build = fw_project.chip_built(project, generated)
    assert build["built"] and build["warnings"] == [], build
    size = build["size"]
    assert (size["flash_budget"], size["ram_budget"]) == (128 * 1024, 32 * 1024) and build["fits"]
    assert 8 * 1024 < size["flash"] == size["text"] + size["data"] < 0.5 * 128 * 1024
    assert size["ram"] == size["data"] + size["bss"] < 0.75 * 32 * 1024
    assert "kB of flash" in build["said"] and "the family's smallest part" in build["said"]


def test_a_firmware_that_does_not_build_for_the_chip_is_said_so() -> None:
    if shutil.which(m4.CROSS) is None or shutil.which("make") is None:
        pytest.skip("no arm-none-eabi-gcc")
    _, generated, project = made()
    broken = replace(project, files={**project.files, "fw_app.c": project.files["fw_app.c"] + "\nnot c;\n"})
    build = fw_project.chip_built(broken, generated)
    assert not build["built"] and "did not build for the chip" in build["said"] and "fw_app.c" in build["said"]


@needs_compiler
def test_a_project_that_does_not_compile_is_said_so() -> None:
    _, generated, project = made()
    broken = replace(project, files={**project.files, "fw_app.c": project.files["fw_app.c"] + "\nnot c;\n"})
    checked = fw_project.syntax(broken, generated)
    assert checked["ran"] and checked["passed"] is False and "fw_app.c" in checked["said"]


def test_the_bring_up_modes_follow_the_bench_plans_order() -> None:
    from motionsim.labplan import ORDER

    served = [test for _, _, tests in fw_project.MODES for test in tests]
    assert served == list(ORDER)
    assert [m for m, _, _ in fw_project.MODES] == ["pwm_test", "current", "full"]
