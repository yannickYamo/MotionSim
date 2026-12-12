"""The control step on the chip: the law's float C on the emulated Cortex-M4F still steps as the lab
does on every covered scheme, now within its period (the sensorless law, a speed step's current
reference), and the lab's answer judges every exported scheme's step against the chip's period,
from a table the emulated core measures again where it is on this machine."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from test_control_bench import started, workspace

from motionsim.control import verdict_chip
from motionsim.control.codegen import m4, pil, replay
from motionsim.control.codegen.support import SCHEMES
from motionsim.service.routes import dispatch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import chip_steps

on_chip = pytest.mark.skipif(
    replay.compiler() is None or not m4.here(), reason="no arm-none-eabi-gcc and qemu-system-arm on this machine"
)
TORQUE_SCHEMES = ("foc_torque", "torque_fw_feedback", "traction_dpwm", "discrete_torque")
# The share of a measured count past which the table no longer holds it: the emulator counts the same
# instructions run after run; another compiler's version schedules them otherwise.
BAND = 0.10


def request(scheme: str, kind: str = "hold", key: str = "example-mosfet") -> tuple[dict, object]:
    ws = workspace()
    return started(key, ws) | {"scheme": scheme, "scenario": {"kind": kind}}, ws


def pil_answer(scheme: str, kind: str) -> dict:
    data, ws = request(scheme, kind)
    status, body = dispatch("/api/control/pil", data | {"core": m4.CORE}, ws)
    assert status == 200, body
    return body


@on_chip
@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_covered_law_in_float_on_the_cortex_m4_holds_as_the_lab_does(scheme) -> None:
    body = pil_answer(scheme, "hold")
    assert body["first_difference"] is None and body["agree"] == pil.FLOAT_AGREE == 1e-4, body["first_difference"]
    assert body["ours"]["level"] == body["theirs"]["level"]
    assert body["ours"]["verdict"]["key"] == body["theirs"]["verdict"]["key"]


@on_chip
@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_covered_law_in_float_on_the_cortex_m4_steps_to_the_lab_verdict(scheme) -> None:
    # A step parts at its instant by one sample (D347: the lab's plant time under float duties lands a
    # hair short of the step); the run is judged alike.
    body = pil_answer(scheme, "torque_step" if scheme in TORQUE_SCHEMES else "speed_step")
    assert body["ours"]["level"] == body["theirs"]["level"]


@on_chip
def test_the_sensorless_law_fits_its_period_on_the_chip() -> None:
    took = pil_answer("sensorless_emf", "hold")["step_time"]
    # Was about 10,140 at the median and 16,950 at the most (D347), over its 25 µs: at least 60 µs.
    assert took["period_us"] == 25.0
    assert took["instructions_worst"] < 2_000 and took["worst_us"] < verdict_chip.SHARE * 25.0
    assert took["share_worst"] < 0.5


@on_chip
def test_a_speed_steps_current_reference_fits_its_period_on_the_chip() -> None:
    took = pil_answer("foc_servo", "speed_step")["step_time"]
    # Was about 458,000 at the most (2.7 ms, 54 periods): the double solver run in software.
    assert took["period_us"] == 50.0
    assert took["instructions_worst"] < 2_000 and took["worst_us"] < 0.25 * 50.0


def finding(body: dict) -> dict:
    return next(f for f in body["verdict"]["findings"] if f["id"] == "chip_step")


def test_the_lab_judges_the_step_against_the_period_and_its_fix_taken_passes(monkeypatch) -> None:
    # A seeded slow law: ten times the instructions the table holds for the servo's step.
    median, worst = verdict_chip.STEPS["foc_servo"]["surface"]
    row = verdict_chip.STEPS["foc_servo"] | {"surface": (10 * median, 10 * worst)}
    monkeypatch.setitem(verdict_chip.STEPS, "foc_servo", row)
    data, ws = request("foc_servo")
    status, body = dispatch("/api/control/run", data, ws)
    assert status == 200, body
    failed = finding(body)
    least = 10 * worst / verdict_chip.CLOCK_HZ * 1e6
    assert failed["tag"] == "improve" and failed["severity"] == 3
    assert failed["said"].startswith(
        f"the control step does not fit the chip's period: at least {verdict_chip._n(least)} µs against 50 µs"
    )
    lever = failed["lever"]
    assert lever["kind"] == "design" and lever["param"] == "f_sw" and lever["to"] < 20_000
    assert "80 %" in failed["said"] and "MHz or more" in failed["expect"]
    data["conditions"] = data["conditions"] | {"f_sw": lever["to"]}
    status, body = dispatch("/api/control/run", data, ws)
    assert status == 200, body
    passed = finding(body)
    assert passed["tag"] == "good" and passed["said"].startswith("the control step fits the chip's period")
    share = least / (1e6 / lever["to"])
    assert 0.79 < share <= verdict_chip.SHARE


def quality(scheme: str, f_sw: float, f_control: float, salient: bool = False) -> dict:
    blocks = chip_steps.blocks_of(scheme)
    return {"scheme": {"id": scheme}, "blocks": blocks, "f_sw": f_sw, "f_control": f_control, "salient": salient}


def test_a_switching_frequency_too_fast_for_the_step_fails_and_the_one_it_offers_fits() -> None:
    _, worst = verdict_chip.STEPS["sensorless_emf"]["surface"]
    least = worst / verdict_chip.CLOCK_HZ
    fast = 1.0 / least  # sampled twice a period: the period is half the step
    [failed] = verdict_chip._chip_step(quality("sensorless_emf", fast, 2 * fast))
    assert failed["tag"] == "improve" and failed["lever"]["param"] == "f_sw"
    to = failed["lever"]["to"]
    assert to < fast and to == pytest.approx(verdict_chip.SHARE * fast / 2, rel=1e-2)
    [passed] = verdict_chip._chip_step(quality("sensorless_emf", to, 2 * to))
    assert passed["tag"] == "good" and "% (on a G4-class Cortex-M4F at 170 MHz" in passed["said"]


def test_a_scheme_whose_blocks_were_not_measured_is_not_judged_and_says_so() -> None:
    q = quality("foc_servo", 20e3, 20e3)
    q["blocks"] = q["blocks"][:-1]
    [note] = verdict_chip._chip_step(q)
    assert note["tag"] == "note" and "is not judged" in note["said"]
    assert verdict_chip._chip_step(q | {"scheme": {"id": "fcs_mpc"}}) == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_table_holds_every_covered_scheme_by_the_blocks_measured(scheme) -> None:
    row = verdict_chip.STEPS[scheme]
    assert row["blocks"] == verdict_chip.fingerprint(chip_steps.blocks_of(scheme))
    for motor in ("surface", "salient"):
        median, worst = row[motor]
        assert 0 < median <= worst


@on_chip
@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf"])
def test_the_table_is_what_the_emulated_core_measures_again(scheme) -> None:
    median, worst = chip_steps.measured(scheme, "surface")
    kept_median, kept_worst = verdict_chip.STEPS[scheme]["surface"]
    assert median == pytest.approx(kept_median, rel=BAND) and worst == pytest.approx(kept_worst, rel=BAND)


# Buried magnets: single precision parts from the lab's run on every scheme with a speed loop (D348).
SIC = "example-sic-module"


def test_the_float_table_is_the_replays_bound_and_each_parting_has_its_double_cost() -> None:
    assert replay.TOLERANCE["float"] == verdict_chip.FLOAT_AGREE
    assert set(verdict_chip.FLOAT) == set(verdict_chip.DOUBLE)
    for (scheme, motor), parts in verdict_chip.FLOAT.items():
        assert scheme in verdict_chip.STEPS and motor == "salient" and parts > verdict_chip.FLOAT_AGREE
        median, worst = verdict_chip.DOUBLE[(scheme, motor)]
        assert 0 < median <= worst


def test_with_buried_magnets_the_lab_says_the_float_law_parts_and_what_double_costs() -> None:
    data, ws = request("foc_servo", key=SIC)
    status, body = dispatch("/api/control/run", data, ws)
    assert status == 200, body
    failed = finding(body)
    # A speed step's new nodes do not fit 50 µs; single precision parts from the lab's run besides.
    parts = "in single precision the law parts from the lab's run by up to 0.0015 of full scale"
    assert failed["severity"] == 3 and failed["lever"]["param"] == "f_sw" and parts in failed["said"]
    data["conditions"] = data["conditions"] | {"f_sw": failed["lever"]["to"]}
    status, body = dispatch("/api/control/run", data, ws)
    assert status == 200, body
    said = finding(body)
    # Its fix taken, the float step fits; single precision still parts, and double does not fit.
    assert said["tag"] == "improve" and said["severity"] == 1 and said["lever"] is None
    assert said["said"].startswith("the control step fits the chip's period") and parts in said["said"]
    assert said["said"].endswith("which does not fit") and "MOTIONSIM_CTRL_DOUBLE" in said["expect"]


def test_the_exports_replay_says_the_law_fails_in_float_where_it_parts_and_only_there() -> None:
    from motionsim.service.control.export_c import bundle

    data, ws = request("foc_servo", key=SIC)
    parted = bundle(data, ws, run_replay=False)["replay"]
    assert parted["law_in_float"]["passed"] is False and parted["law_in_float"]["parts"] == 1.5e-3
    assert "; the law in single precision: FAILED, in single precision the law parts" in parted["said"]
    data, ws = request("foc_torque", key=SIC)
    assert "law_in_float" not in bundle(data, ws, run_replay=False)["replay"]
    data, ws = request("foc_servo")
    assert "law_in_float" not in bundle(data, ws, run_replay=False)["replay"]


@on_chip
def test_the_float_law_parts_with_buried_magnets_as_the_labs_own_blocks_do_on_float_reads(monkeypatch) -> None:
    data, ws = request("foc_servo", key=SIC)
    _, body = dispatch("/api/control/pil", data | {"core": m4.CORE}, ws)
    first = body["first_difference"]
    # The second sample: the speed's float rounding (3.05e-5 rad/s at 471 rad/s) times the speed loop's
    # 4,985 N·m per rad/s, and the current reference then solving where the lab reads its grid.
    assert first["t"] == pytest.approx(50e-6) and verdict_chip.FLOAT_AGREE < first["share"] < 2e-4
    assert body["ours"]["level"] == body["theirs"]["level"]

    from motionsim.control import kernel

    def on_float_reads(self, t: float) -> None:
        bus = self.bus
        for step, reads, at, count in self.program:
            bus[at : at + count] = step(t, *[float(np.float32(bus[i])) for i in reads])

    monkeypatch.setattr(kernel.Kernel, "_blocks", on_float_reads)
    data, ws = request("foc_servo", key=SIC)
    _status, body = dispatch("/api/control/pil", data | {"core": m4.CORE}, ws)
    first = body["first_difference"]
    assert first is None or first["t"] > 100 * 50e-6
