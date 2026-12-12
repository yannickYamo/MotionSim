"""Processor in the loop: the exported law on the emulated target, stepped across the link
through the lab's test, steps as the lab's control does, with what each step took on the
target; the link's frames survive damage on the way, and a target that stops answering is
refused in words within its budget."""

from __future__ import annotations

import json
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pytest
from test_control_bench import started, workspace

from motionsim.control.codegen import generate, link, m4, own_loop, pil, replay
from motionsim.service.control.export_c import _design_lines
from motionsim.service.control.running import prepared
from motionsim.service.routes import dispatch

pytestmark = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")
on_chip = pytest.mark.skipif(not m4.here(), reason="no arm-none-eabi-gcc and qemu-system-arm on this machine")
STEP = "void motionsim_ctrl_step(motionsim_ctrl_state *s, const motionsim_ctrl_in *in, motionsim_ctrl_out *out) {"


def request(scheme: str = "foc_servo", kind: str | None = None) -> tuple[dict, object]:
    ws = workspace()
    data = started("example-mosfet", ws) | {"scheme": scheme}
    if kind is not None:
        data["scenario"] = {"kind": kind}
    return data, ws


@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf"])
def test_our_c_on_the_emulated_target_steps_as_the_lab_does_with_its_step_times(scheme) -> None:
    data, ws = request(scheme)
    status, body = dispatch("/api/control/pil", data | {"core": "host"}, ws)
    assert status == 200, body
    assert body["first_difference"] is None, body["first_difference"]
    assert body["agree"] == own_loop.AGREE
    assert body["ours"]["level"] == body["theirs"]["level"]
    assert body["ours"]["verdict"]["key"] == body["theirs"]["verdict"]["key"]
    assert body["target"] == {"kind": "emulated", "core": "host", "real_bytes": 8, "retried": 0}
    took = body["step_time"]
    assert took["steps"] == body["theirs"]["timing"]["steps"] > 100 and took["measured"] == "host time"
    assert 0 < took["median_us"] <= took["worst_us"] and 0 < took["share_median"] <= took["share_worst"]
    assert took["period_us"] == pytest.approx(1e6 * body["ours"]["timing"]["ts"])
    assert "steps as the lab's control does" in body["said"] and "µs on the target" in body["said"]


@on_chip
@pytest.mark.parametrize("scheme", ["foc_servo", "sensorless_emf"])
def test_our_c_on_the_emulated_cortex_m4_steps_as_the_lab_does_in_single_precision(scheme) -> None:
    data, ws = request(scheme)
    status, body = dispatch("/api/control/pil", data, ws)  # the Cortex-M4 where it can be run
    assert status == 200, body
    assert body["target"] == {"kind": "emulated", "core": "cortex-m4", "real_bytes": 4, "retried": 0}
    assert body["first_difference"] is None and body["agree"] == pil.FLOAT_AGREE == 1e-4, body["first_difference"]
    assert body["ours"]["level"] == body["theirs"]["level"]
    assert body["ours"]["verdict"]["key"] == body["theirs"]["verdict"]["key"]
    took = body["step_time"]
    # Instructions counted, not time: the least the step takes at the chip's 170 MHz, one a cycle.
    assert took["measured"] == "instructions" and took["tick_hz"] == 170_000_000
    # The law's own step, in float throughout (D348): some hundreds to a few thousand.
    assert 300 < took["instructions_median"] <= took["instructions_worst"] < 3_000
    assert took["median_us"] == pytest.approx(took["instructions_median"] / 170.0, abs=0.1)
    assert "single precision" in body["said"] and "instructions on the emulated Cortex-M4" in body["said"]
    assert "counts instructions, not cycles" in body["said"] and "at least" in body["said"]


@on_chip
def test_a_halved_current_gain_on_the_cortex_m4_is_found_past_the_float_tolerance() -> None:
    data, ws = request("foc_servo", "speed_step")
    ready = prepared(data, ws)
    source = generate(ready.compiled, ready.ctx, _design_lines(ready.design)).source
    kp = re.search(r"CURRENT_KP_Q = MS_C\(([0-9.e+-]+)\)", source)
    assert kp is not None
    halved = source.replace(kp[0], f"CURRENT_KP_Q = MS_C({float(kp[1]) / 2!r})")
    status, body = dispatch("/api/control/pil", data | {"files": {"motionsim_ctrl.c": halved}}, ws)
    assert status == 200, body
    first = body["first_difference"]
    assert first is not None and first["wire"] in ("modulator.m", "current.v_q", "park.q"), first
    assert 0.0 < first["t"] < 10 * 5e-5 and first["share"] > pil.FLOAT_AGREE


def test_a_halved_current_gain_on_the_target_is_found_where_it_first_shows() -> None:
    data, ws = request("foc_servo", "speed_step")
    ready = prepared(data, ws)
    source = generate(ready.compiled, ready.ctx, _design_lines(ready.design)).source
    kp = re.search(r"CURRENT_KP_Q = MS_C\(([0-9.e+-]+)\)", source)
    assert kp is not None
    halved = source.replace(kp[0], f"CURRENT_KP_Q = MS_C({float(kp[1]) / 2!r})")
    status, body = dispatch("/api/control/pil", data | {"files": {"motionsim_ctrl.c": halved}, "core": "host"}, ws)
    assert status == 200, body
    first = body["first_difference"]
    assert first is not None and first["wire"].startswith(("current.", "plant.i_")), first
    assert 0.0 < first["t"] < 20 * 5e-5 and first["share"] > own_loop.AGREE


@pytest.mark.parametrize("core", ["host", pytest.param("cortex-m4", marks=on_chip)])
def test_a_law_that_crashes_on_the_target_is_refused_in_words(core) -> None:
    data, ws = request()
    ready = prepared(data, ws)
    source = generate(ready.compiled, ready.ctx, _design_lines(ready.design)).source
    crash = "{ static int n = 0; if (++n > 10) { volatile int *p = 0; *p = 1; } }"
    files = {"motionsim_ctrl.c": source.replace(STEP, f"{STEP}\n    {crash}", 1)}
    status, body = dispatch("/api/control/pil", data | {"files": files, "core": core}, ws)
    assert status == 422 and "the target crashed" in body["refused"] and "at t = " in body["refused"], body
    assert "memory it does not own" in body["refused"]


def test_the_browser_engine_and_an_unknown_target_are_refused_in_words(monkeypatch) -> None:
    data, ws = request()
    status, body = dispatch("/api/control/pil", data | {"target": "the moon"}, ws)
    assert status == 422 and "no target called the moon" in body["refused"], body
    monkeypatch.setattr(sys, "platform", "emscripten")
    status, body = dispatch("/api/control/pil", data, ws)
    assert status == 422 and "needs the app on your machine" in body["refused"], body


def test_the_crc_is_ccitt_false_and_a_frame_reads_back() -> None:
    assert link.crc16(b"123456789") == 0x29B1  # the standard check value
    raw = link.frame("S", 7, b"\x01\x02\x03")
    got = link.Decoder().feed(b"\x00\xa5junk" + raw[:5])
    assert got == []
    decoder = link.Decoder()
    frames = decoder.feed(b"\x00\xa5junk" + raw)
    assert [(f.cmd, f.seq, f.payload, f.good) for f in frames] == [("S", 7, b"\x01\x02\x03", True)]
    bad = bytearray(raw)
    bad[7] ^= 0x40
    frames = decoder.feed(bytes(bad) + raw)
    assert [f.good for f in frames] == [False, True] and decoder.damaged == 1


class Damaging:
    """A transport that damages chosen writes (host to target) and reads (target to host)."""

    def __init__(self, inner, writes=(), reads=()) -> None:
        self.inner, self.writes, self.reads = inner, set(writes), set(reads)
        self.n_write = self.n_read = 0

    def write(self, data: bytes) -> None:
        self.n_write += 1
        if self.n_write in self.writes or "all" in self.writes:
            data = data[:6] + bytes([data[6] ^ 0xFF]) + data[7:]
        self.inner.write(data)

    def read(self, timeout: float) -> bytes:
        got = self.inner.read(timeout)
        if got:
            self.n_read += 1
            if self.n_read in self.reads:
                got = got[:6] + bytes([got[6] ^ 0xFF]) + got[7:]
        return got

    def close(self) -> None:
        self.inner.close()


def board(where: Path) -> tuple[Path, list[str], object, object]:
    data, ws = request()
    ready = prepared(data, ws)
    generated = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
    program, names = pil.board({"motionsim_ctrl.c": generated.source}, generated, ready.ctx.ts0, True, where)
    return program, names, generated, ready


def test_a_damaged_frame_either_way_is_rejected_by_its_crc_and_asked_again_without_stepping_twice() -> None:
    with tempfile.TemporaryDirectory() as where:
        program, names, generated, _ = board(Path(where))
        clean = pil.emulated(program)
        values = np.linspace(0.1, 1.0, len(generated.inputs))
        try:
            pil.checked_hello(clean, generated, names)
            clean.warm(None)
            want = [clean.step(values)[1] for _ in range(3)]
        finally:
            clean.close()
        # The 3rd write (the first step) is damaged on the way out; the 5th read (the third
        # step's answer) on the way back: the target must not step the law again for it.
        target = pil.emulated(program)
        target.transport = Damaging(target.transport, writes={3}, reads={5})
        try:
            pil.checked_hello(target, generated, names)
            target.warm(None)
            got = [target.step(values)[1] for _ in range(3)]
            assert target.retried >= 2 and target.decoder.damaged >= 1
            assert target.timing()["steps"] == 3
        finally:
            target.close()
    for a, b in zip(want, got, strict=True):
        assert np.array_equal(a, b)


def test_a_link_that_damages_every_frame_is_refused_in_words() -> None:
    with tempfile.TemporaryDirectory() as where:
        program, _, _, _ = board(Path(where))
        target = pil.emulated(program, answer_seconds=0.2)
        target.transport = Damaging(target.transport, writes={"all"})
        try:
            with pytest.raises(own_loop.Broke, match=r"did not answer hello within 0\.2 s, asked 4 times"):
                target.hello()
        finally:
            target.close()


def test_a_target_that_stops_answering_is_refused_within_its_budget() -> None:
    with tempfile.TemporaryDirectory() as where:
        program, names, generated, _ = board(Path(where))
        target = pil.emulated(program, answer_seconds=0.25)
        try:
            pil.checked_hello(target, generated, names)
            target.warm(None)
            process = target.transport.process  # type: ignore[attr-defined]
            os.kill(process.pid, signal.SIGSTOP)
            began = time.monotonic()
            with pytest.raises(own_loop.Broke, match=r"did not answer a step within 0\.25 s"):
                target.step(np.zeros(len(generated.inputs)))
            taken = time.monotonic() - began
            assert 4 * 0.25 <= taken < 4 * 0.25 + 1.0
        finally:
            target.close()


def test_a_target_built_from_another_law_is_refused_by_its_hello() -> None:
    with tempfile.TemporaryDirectory() as where:
        program, names, _, _ = board(Path(where))
        data, ws = request("sensorless_emf")
        ready = prepared(data, ws)
        other = generate(ready.compiled, ready.ctx, _design_lines(ready.design))
        target = pil.emulated(program)
        try:
            with pytest.raises(own_loop.Broke, match="the target runs another law"):
                pil.checked_hello(target, other, names)
            with pytest.raises(own_loop.Refusal, match="no figure of that name"):
                target.set("NOT_A_GAIN", 1.0)
        finally:
            target.close()


def test_the_terminal_runs_the_law_on_the_target(capsys, tmp_path) -> None:
    import yaml

    from motionsim import cli
    from motionsim.design import starting_setup

    design = tmp_path / "design.yaml"
    design.write_text(yaml.safe_dump(starting_setup("example-mosfet", workspace())), encoding="utf-8")
    capsys.readouterr()
    status = cli.main(["control", "pil", str(design), "--scheme", "foc_servo", "--json"])
    answer = json.loads(capsys.readouterr().out)
    assert status == 0 and answer["first_difference"] is None, answer["said"]
    assert answer["step_time"]["median_us"] > 0


def test_the_c_export_carries_the_link_and_its_board_builds_from_the_bundle(tmp_path) -> None:
    import io
    import shutil
    import subprocess
    import zipfile

    from motionsim.service.control.export_c import bundle

    if shutil.which("make") is None:
        pytest.skip("no make on this machine")
    data, ws = request()
    made = bundle(data, ws, run_replay=False)
    assert {"link/motionsim_link.c", "link/motionsim_link.h", "link/motionsim_ctrl_link.c", "link/Makefile"} <= set(
        made["files"]
    )
    with zipfile.ZipFile(io.BytesIO(made["zip"])) as z:
        z.extractall(tmp_path)
    (root,) = [p for p in tmp_path.iterdir() if p.is_dir()]
    done = subprocess.run(["make", "-s", "-C", str(root / "link")], capture_output=True, text=True, check=False)
    assert done.returncode == 0 and (root / "link" / "board").exists(), done.stderr
    law = (root / "link" / "motionsim_ctrl.c").read_text(encoding="utf-8")
    assert "ms_real MS_MAYBE_UNUSED CURRENT_KP_Q =" in law and "static const ms_real MS_MAYBE_UNUSED CTX_TS" in law
