"""The control law exported as C: generated for every covered scheme, refused by name for what
is not covered, and replayed, on the host's compiler, through every made-up part's default
test, every wire beside the simulation's."""

from __future__ import annotations

import base64
import io
import json
import re
import zipfile
from dataclasses import replace
from functools import cache

import makers
import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from test_control_bench import posted, started, workspace

from motionsim import cli
from motionsim.control.codegen import SCHEMES, check, generate, replay
from motionsim.control.presets import BUILDERS
from motionsim.design import starting_setup
from motionsim.errors import Refusal
from motionsim.service.control.export_c import bundle, export_c
from motionsim.service.control.running import prepared
from motionsim.service.routes import dispatch

PARTS = (
    "example",
    "example-mosfet",
    "example-mosfet-40v",
    "example-mosfet-80v",
    "example-gan",
    "example-sic",
    "example-sic-module",
)
# The least-loss scheme is exported where the motor has no iron loss to weigh: it is then the
# plain current reference, and so is its C.
# Injection is not exported; its refusal is in test_control_injection.py.
REFUSED = sorted(set(BUILDERS) - set(SCHEMES) - {"least_loss_torque", "sensorless_hfi"})
# What a maker's name would show as: the repository's own list, and the makers of controllers,
# which exported C names by the chip's family alone.
MAKERS = makers.IN_EXPORT
INNER_LOOP_SCHEMES = {"torque_fw_feedback", "compressor_smooth", "sensorless_emf"}
needs_compiler = pytest.mark.skipif(replay.compiler() is None, reason="no C compiler on this machine")


@cache
def made(key: str, scheme: str) -> dict:
    ws = workspace()
    return bundle(started(key, ws) | {"scheme": scheme}, ws)


def unzipped(raw: bytes) -> dict[str, str]:
    z = zipfile.ZipFile(io.BytesIO(raw))
    return {name.removeprefix("motionsim_ctrl/"): z.read(name).decode() for name in z.namelist()}


@pytest.mark.parametrize("scheme", [*SCHEMES, "least_loss_torque"])
def test_every_covered_scheme_is_generated_with_its_constants_said(scheme) -> None:
    ws = workspace()
    ready = prepared(started("example-mosfet", ws) | {"scheme": scheme}, ws)
    check(ready.compiled)
    g = generate(ready.compiled, ready.ctx, ["a made-up design"])
    for api in ("void motionsim_ctrl_init(", "void motionsim_ctrl_warm(", "void motionsim_ctrl_step("):
        assert api in g.header and api in g.source
    assert "MOTIONSIM_CTRL_DOUBLE" in g.header and "#ifdef __cplusplus" in g.header
    for name in ("d_a", "d_b", "d_c"):
        assert f"ms_real {name};" in g.header
    # Every tuned constant is named, with its unit and where it came from.
    constants = [line for line in g.source.splitlines() if line.startswith("static const ms_real")]
    assert constants and all(re.search(r"/\* .+ \*/$", c) for c in constants), constants[:3]
    assert "CTX_TS" in g.source
    # Every block's every output is a wire, each written once in the step.
    for w in g.wires:
        assert g.source.count(f"s->wires.{w.member} = ") == 1, w.name


@pytest.mark.parametrize("scheme", REFUSED)
def test_what_is_not_covered_is_refused_by_name_with_what_is(scheme) -> None:
    ws = workspace()
    ready = prepared(started("example-mosfet", ws) | {"scheme": scheme}, ws)
    with pytest.raises(Refusal) as refused:
        check(ready.compiled)
    said = str(refused.value.reason)
    assert "not exported yet" in said or "least total loss" in said
    assert all(s in said for s in SCHEMES)


def test_a_refusal_answers_the_route_in_words() -> None:
    ws = workspace()
    status, body = dispatch("/api/control/export_c", started("example-mosfet", ws) | {"scheme": "mpc_torque"}, ws)
    assert status == 422 and "predictive control (MPC)" in body["refused"]
    assert body["field"] == "scheme"


def test_a_noisy_sensor_is_refused_at_its_field() -> None:
    ws = workspace()
    data = started("example-mosfet", ws) | {"scheme": "foc_torque"}
    scheme = posted("/api/control/presets", data, ws)["schemes"]
    tuned = next(s for s in scheme if s["id"] == "foc_torque")
    for block in tuned["blocks"]:
        if block["kind"] == "current_sampling":
            block["params"]["noise"] = 0.05
            name = block["name"]
    status, body = dispatch("/api/control/export_c", data | {"scheme": tuned}, ws)
    assert status == 422 and body["field"] == f"scheme.blocks.{name}.noise"


@needs_compiler
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("key", PARTS)
def test_the_c_steps_as_the_simulation_does_on_every_made_up_part(key, scheme) -> None:
    out = made(key, scheme)
    r = out["replay"]
    assert r["ran"] and r["passed"], r["said"]
    for precision, tolerance in (("float", 1e-4), ("double", 1e-9)):
        found = r["precisions"][precision]
        assert found["compiled"] and found["warnings"] == "", found.get("warnings")
        assert found["samples"] == out["samples"] > 200
        assert found["worst"]["max_rel"] <= tolerance
        # Anchored in single precision always; in double only where the scheme closes a loop
        # inside the controller, which a free replay with no motor would amplify.
        assert found["anchored"] is (precision == "float" or scheme in INNER_LOOP_SCHEMES)
        assert {o["wire"] for o in found["outputs"]} >= {"modulator.d_a", "modulator.d_b", "modulator.d_c"}
    if r["cpp"]["checked"]:
        assert r["cpp"]["compiles"], r["cpp"]["said"]


@needs_compiler
def test_the_bundle_holds_the_law_its_replay_and_a_readme_that_says_what_was_shown() -> None:
    out = made("example-mosfet", "foc_servo")
    files = unzipped(out["zip"])
    assert (
        sorted(files)
        == sorted(out["files"])
        == [
            "README.md",
            "core/motionsim_ctrl.c",
            "core/motionsim_ctrl.h",
            "design.json",
            *[f"firmware/stm32g4/{name}" for name in ("Makefile", "fw_app.c", "fw_app.h", "fw_chip.c", "fw_config.h")],
            *[f"firmware/stm32g4/{name}" for name in ("fw_regs.h", "link.ld", "startup.c")],
            "link/Makefile",
            "link/board.c",
            "link/board_motor.h",
            "link/motionsim_ctrl.c",
            "link/motionsim_ctrl_link.c",
            "link/motionsim_link.c",
            "link/motionsim_link.h",
            "scheme.json",
            "test/CMakeLists.txt",
            "test/Makefile",
            "test/replay.c",
            "test/replay_data.txt",
            "test/replay_data_float.txt",
        ]
    )
    readme = files["README.md"]
    for said in ("## What was verified", "## What was not verified", "No hardware", "## Conventions", "ADC", "PWM",
                 "## The firmware project (firmware/stm32g4/)", "layer is built and linked there, not run"):  # fmt: skip
        assert said in readme
    assert "passed" in readme and "Free-running against the run itself" in readme
    assert json.loads(files["scheme.json"])["id"] == "foc_servo"
    assert "device" not in json.loads(files["design.json"])
    for name, text in files.items():
        assert not MAKERS.search(text), (name, MAKERS.search(text))
    assert files["test/replay_data_float.txt"].splitlines()[4] == "anchored"


@needs_compiler
def test_a_salient_motor_takes_the_solver_and_still_steps_as_the_simulation() -> None:
    ws = workspace()
    data = started("example-sic-module", ws)  # the car's motor: buried magnets, Lq 2.5 times Ld
    assert data["motor"]["lq"] > data["motor"]["ld"]
    out = bundle(data | {"scheme": "foc_high_speed"}, ws)
    assert "ms_fminbound" in unzipped(out["zip"])["core/motionsim_ctrl.c"]
    assert out["replay"]["passed"], out["replay"]["said"]


def test_with_no_compiler_the_bundle_is_made_and_says_it_was_not_checked(monkeypatch) -> None:
    monkeypatch.setattr(replay, "compiler", lambda: None)
    ws = workspace()
    out = bundle(started("example-gan", ws) | {"scheme": "foc_torque"}, ws)
    assert out["replay"] == {
        "ran": False,
        "passed": None,
        "said": "no C compiler on this machine (cc, gcc or clang, or $CC): the replay was not run. "
        "Run `make check` in test/ where there is one.",
    }
    assert "**Not run here.**" in unzipped(out["zip"])["README.md"]


@needs_compiler
def test_the_route_answers_the_bundle_in_base64_beside_the_replay() -> None:
    ws = workspace()
    body = posted("/api/control/export_c", started("example-mosfet-40v", ws) | {"scheme": "foc_torque"}, ws)
    raw = base64.b64decode(body["bundle"]["base64"])
    assert body["bundle"]["size"] == len(raw) and body["bundle"]["name"] == "motionsim_ctrl_foc_torque.zip"
    assert "core/motionsim_ctrl.h" in unzipped(raw)
    assert body["replay"]["passed"] and body["covered"] == list(SCHEMES)


def test_the_python_function_gives_bytes_or_a_path(tmp_path) -> None:
    ws = workspace()
    request = started("example-sic", ws)
    raw = export_c(request, "discrete_torque", replay=False)
    assert raw["bytes"][:2] == b"PK" and raw["replay"]["ran"] is False
    design = tmp_path / "design.yaml"
    design.write_text(yaml.safe_dump(starting_setup("example-sic", ws)), encoding="utf-8")
    written = export_c(design, "discrete_torque", out=tmp_path / "law.zip", replay=False)
    assert written["path"] == str(tmp_path / "law.zip") and (tmp_path / "law.zip").read_bytes()[:2] == b"PK"


@pytest.fixture
def setup_file(tmp_path) -> str:
    file = tmp_path / "design.yaml"
    file.write_text(yaml.safe_dump(starting_setup("example-mosfet", workspace())), encoding="utf-8")
    return str(file)


@needs_compiler
def test_the_terminal_writes_the_zip_and_says_the_replay(capsys, setup_file, tmp_path) -> None:
    out = tmp_path / "out.zip"
    capsys.readouterr()
    status = cli.main(["control", "export-c", "--design", setup_file, "--scheme", "foc_servo", "-o", str(out)])
    text = capsys.readouterr().out
    assert status == 0, text
    assert f"(foc_servo): {out}, 25 files" in text and "float: passed" in text
    assert zipfile.ZipFile(out).namelist()


def test_the_terminal_answers_json_and_refuses_in_words(capsys, setup_file, tmp_path) -> None:
    out = tmp_path / "out.zip"
    capsys.readouterr()
    status = cli.main(["control", "export-c", setup_file, "--scheme", "foc_torque", "--no-replay", "-o", str(out)])
    assert status == 0
    capsys.readouterr()
    status = cli.main(["control", "export-c", setup_file, "--no-replay", "-o", str(out), "--json"])
    answer = json.loads(capsys.readouterr().out)
    assert status == 0 and answer["path"] == str(out) and answer["replay"]["ran"] is False
    status = cli.main(["control", "export-c", setup_file, "--scheme", "dtc_torque", "-o", str(out)])
    assert status != 0 and "direct torque control" in capsys.readouterr().err
    status = cli.main(["control", "export-c", "-o", str(out)])
    assert status != 0 and "no design file was given" in capsys.readouterr().err


def test_only_a_scheme_that_closes_a_loop_inside_the_controller_is_anchored_in_double() -> None:
    from motionsim.control.codegen.replay import closes_inner_loop

    ws = workspace()
    data = started("example-mosfet", ws)
    found = {s for s in SCHEMES if closes_inner_loop(prepared(data | {"scheme": s}, ws).scheme)}
    assert found == INNER_LOOP_SCHEMES


@needs_compiler
def test_a_scheme_read_through_an_encoder_is_exported_and_steps_as_the_simulation() -> None:
    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(s for s in posted("/api/control/presets", base, ws)["schemes"] if s["id"] == "foc_servo")
    position = next(b for b in scheme["blocks"] if b["name"] == "position")
    position["params"] = {**position["params"], "sensor": "encoder", "counts": 4096.0}
    out = bundle(base | {"scheme": scheme}, ws)
    r = out["replay"]
    assert r["ran"] and r["passed"], r["said"]
    source = unzipped(out["zip"])["core/motionsim_ctrl.c"]
    assert "sensor = encoder" in source and "b->turns" in source


@needs_compiler
@pytest.mark.parametrize("shunts", ["three", "two", "single"])
@pytest.mark.parametrize("key", ["example-mosfet", "example-gan"])
def test_currents_read_through_shunts_are_exported_and_step_as_the_simulation(key, shunts) -> None:
    ws = workspace()
    base = started(key, ws)
    scheme = next(s for s in posted("/api/control/presets", base, ws)["schemes"] if s["id"] == "foc_servo")
    sample = next(b for b in scheme["blocks"] if b["name"] == "sample")
    sample["kind"] = "shunt_sampling"
    for k in ("window_a", "window_b", "window_c", "i_dc_1", "vector_1", "span_1", "i_dc_2", "vector_2", "span_2"):
        sample["inputs"][k] = f"inverter.{k}"
    sample["params"] = {"shunts": shunts, "bits": 12, "full_scale": 200.0}
    out = bundle(base | {"scheme": scheme}, ws)
    r = out["replay"]
    assert r["ran"] and r["passed"], r["said"]
    assert {o["wire"] for o in r["precisions"]["double"]["outputs"]} >= {"sample.held", "sample.i_a"}
    assert "shunts = " + shunts in unzipped(out["zip"])["core/motionsim_ctrl.c"]


@pytest.mark.parametrize(
    ("timing", "said"),
    [
        ({"update": "single"}, "sampled at the carrier's peak."),
        ({"update": "multi", "per_carrier": 4}, "4 times each carrier period, evenly from its peak"),
        ({"update": "every", "carriers": 3}, "once every 3 carrier periods"),
    ],
)
def test_the_readme_says_when_the_currents_are_sampled_for_every_update(timing, said) -> None:
    from motionsim.control.codegen.bundle import sampled_words

    assert said.rstrip(".").split("sampled ")[-1] in sampled_words(timing)
    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(s for s in posted("/api/control/presets", base, ws)["schemes"] if s["id"] == "foc_torque")
    scheme["timing"] = {**scheme["timing"], **timing}
    out = bundle(base | {"scheme": scheme}, ws)
    assert said in unzipped(out["zip"])["README.md"]


def test_no_name_of_a_scheme_reaches_the_c_as_code():
    """A scheme's label is written into comments of the C, its blocks' names into its names and
    a table of strings, and the replay compiles all of it on this machine. A label that would end
    the comment, join a line or read as a trigraph stays words inside it; a block's name or a
    scheme's id that is not a plain name is refused."""
    from motionsim.control.codegen.firmware import outside, uncommented

    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(x for x in posted("/api/control/presets", base, ws)["schemes"] if x["id"] == "foc_torque")
    for hostile in ("Is this better?? */ int injected(void); /* \\", "x *\\ int injected(void); \\* y"):
        ready = prepared(base | {"scheme": scheme | {"label": hostile}}, ws)
        check(ready.compiled)
        g = generate(ready.compiled, ready.ctx, [hostile])
        assert "injected" in g.source and "injected" in g.header  # the words are there, as words
        for written in (g.header, g.source):
            assert "injected(" not in uncommented(written) and outside(written) is None
    for name in ('x"}; int injected(void) { return 7; } static const char *const Q[] = {"y', "x */ y", "asm", "9x", ""):
        text = (
            json.dumps(scheme)
            .replace('"position"', json.dumps(name))
            .replace('"position.', json.dumps(name)[:-1] + ".")
        )
        status, body = dispatch("/api/control/export_c", base | {"scheme": json.loads(text)}, ws)
        assert status == 422 and "cannot name a block" in body["refused"], name
    status, body = dispatch(
        "/api/control/export_c", base | {"scheme": scheme | {"id": "x). */\nint injected(void);\n/* ("}}, ws
    )
    assert status == 422 and "cannot be a scheme's id" in body["refused"]


def test_the_replay_compiles_nothing_that_reaches_past_the_export(tmp_path):
    (tmp_path / "core").mkdir()
    (tmp_path / "test").mkdir()
    (tmp_path / "core" / "motionsim_ctrl.c").write_text('#include "/etc/passwd"\n', encoding="utf-8")
    (tmp_path / "test" / "replay.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    built, why = replay._compiled("cc", tmp_path, "double")
    assert built is None and "reaches outside" in why


LONG_RUN = r"""
#include <math.h>
#include <stdio.h>
#include "motionsim_ctrl.h"
int main(void) {
    static motionsim_ctrl_state s;
    motionsim_ctrl_in in = {0};
    motionsim_ctrl_out out;
    const double speed = 314.159265, ts = TS, two_pi = 6.283185307179586;
    double angle = 0.0, early = 0.0, late = 0.0;
    long k, steps = STEPS;
    motionsim_ctrl_init(&s);
    in.v_dc = 48.0f;
    for (k = 0; k < steps; k++) {
        angle += speed * ts;
        if (angle >= two_pi) angle -= two_pi; /* the shaft within a turn */
        in.encoder_count = (unsigned long)floor(angle / (two_pi / 4096.0)) % 4096ul; /* as an encoder gives it */
        in.omega_m = (ms_real)speed;
        motionsim_ctrl_step(&s, &in, &out);
        if (k >= 100 && k < 20100 && fabs(out.omega_m - speed) > early) early = fabs(out.omega_m - speed);
        if (k >= steps - 20000 && fabs(out.omega_m - speed) > late) late = fabs(out.omega_m - speed);
    }
    printf("%.9g %.9g\n", early / speed, late / speed);
    return 0;
}
"""


@needs_compiler
def test_an_encoder_reads_the_speed_as_well_after_minutes_in_single_precision(tmp_path):
    """The exported C in single precision, an encoder at 3000 rpm for two minutes of samples:
    the speed it reads is no further off at the end than in the first second. A sum of turns
    that grows with the run loses the angle's digits and fails this."""
    import subprocess

    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(x for x in posted("/api/control/presets", base, ws)["schemes"] if x["id"] == "foc_torque")
    for block in scheme["blocks"]:
        if block["kind"] == "position_sensing":
            block["params"]["sensor"] = "encoder"
    ready = prepared(base | {"scheme": scheme}, ws)
    g = generate(ready.compiled, ready.ctx, ["a made-up design"])
    (tmp_path / "motionsim_ctrl.h").write_text(g.header, encoding="utf-8")
    (tmp_path / "motionsim_ctrl.c").write_text(g.source, encoding="utf-8")
    run = LONG_RUN.replace("TS", repr(ready.ctx.ts))
    (tmp_path / "long.c").write_text(run.replace("STEPS", "2400000"), encoding="utf-8")
    out = tmp_path / "long"
    built = subprocess.run(
        [*replay.compiler().split(), "-std=c99", "-O2", "-o", str(out), "motionsim_ctrl.c", "long.c", "-lm"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr
    early, late = map(float, subprocess.run([str(out)], capture_output=True, text=True, check=True).stdout.split())
    assert early < 0.03, early  # a count of 4096 over the eight samples the speed is taken on
    assert late <= 1.2 * early, (early, late)


@needs_compiler
def test_a_replay_that_parts_from_the_run_says_where_it_first_did() -> None:
    from motionsim.control.codegen.replay import replay_in

    files = unzipped(made("example-mosfet", "foc_servo")["zip"])
    lines = files["test/replay_data.txt"].split("\n")
    first_row = next(n for n, line in enumerate(lines) if line.startswith("samples ")) + 1
    # One instant's recorded wires made wrong: the replay fails there, and says it was there.
    row = lines[first_row + 150].split()
    lines[first_row + 150] = " ".join(row[:-1] + [repr(float(row[-1]) + 1e3)])
    r = replay_in(files | {"test/replay_data.txt": "\n".join(lines)})
    assert r["ran"] and not r["passed"]
    assert "double: FAILED" in r["said"] and ", first past it at sample 150 on " in r["said"], r["said"]
    assert "float: passed" in r["said"] and "first past it" not in r["said"].split(";")[0]


# Text a person could type as a scheme's label, worst first: what ends a comment, a string or
# a line, joins lines, reads as a trigraph, turns the text around or is no word at all.
HOSTILE = (
    ".incbin",
    ".include",
    "#include <x>",
    "\n",
    "\r\n",
    "\r",
    "*/",
    "/*",
    '"',
    "'",
    "\\",
    "\x00",
    " ",
    " ",
    "\x85",
    "??/",
    "‮",
    "\t",
)
labels = st.lists(
    st.one_of(st.sampled_from(HOSTILE), st.text(st.characters(exclude_categories=()), max_size=12)),
    max_size=12,
).map("".join)


@cache
def plain_law() -> tuple:
    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(x for x in posted("/api/control/presets", base, ws)["schemes"] if x["id"] == "foc_torque")
    ready = prepared(base | {"scheme": scheme}, ws)
    check(ready.compiled)
    return ready, generate(ready.compiled, ready.ctx, ["a made-up design"])


@settings(max_examples=100, deadline=None)
@given(label=labels)
def test_any_label_reaches_every_file_as_one_line_of_words(label) -> None:
    """Whatever a scheme's label holds, the C it is written into is the same code with other
    words in its comments, and the replay's data file keeps its lines: a label never breaks a
    file or reaches its code."""
    from motionsim.control.codegen.firmware import outside, uncommented
    from motionsim.control.codegen.replay import Recording, data_text

    ready, plain = plain_law()
    compiled = replace(ready.compiled, scheme=replace(ready.compiled.scheme, label=label))
    g = generate(compiled, ready.ctx, [label])
    for written, before in ((g.header, plain.header), (g.source, plain.source)):
        assert uncommented(written) == uncommented(before)
        assert outside(written) is None
        written.encode("utf-8")
    text = data_text(g, Recording(np.zeros((2, len(g.inputs))), np.zeros((2, len(g.wires))), None), label)
    text.encode("utf-8")
    lines = text.split("\n")
    assert lines[0] == "motionsim-replay 1" and lines[1].startswith("# ") and lines[2].startswith("# columns: ")
    assert lines[3].startswith("warm 0 ") and lines[4] == "samples 2"
    assert len(text.splitlines()) == len(lines) - 1 == 7


@needs_compiler
def test_an_export_whose_label_is_any_text_answers_and_its_replay_passes() -> None:
    """The export asked over the service with a label of every hostile kind, and with one
    longer than any line the replay reads at once: answered, the C compiled and replayed."""
    ws = workspace()
    base = started("example-mosfet", ws)
    scheme = next(x for x in posted("/api/control/presets", base, ws)["schemes"] if x["id"] == "foc_torque")
    for label in ("".join(HOSTILE) + "\ud800 é 漢字", "x\n" * 6000):
        status, body = dispatch("/api/control/export_c", base | {"scheme": scheme | {"label": label}}, ws)
        assert status == 200, body
        assert body["replay"]["passed"], body["replay"]["said"]
        assert body["label"] == label
        files = unzipped(base64.b64decode(body["bundle"]["base64"]))
        assert json.loads(files["scheme.json"])["label"] == label  # the scheme as given, to load again
        for data in ("test/replay_data.txt", "test/replay_data_float.txt"):
            assert files[data].split("\n")[2].startswith("# columns: ")
        assert "FAILED" not in files["README.md"] and "did not compile" not in files["README.md"]


def test_a_replay_that_could_not_read_its_data_is_said_in_the_readme() -> None:
    """A precision that compiled but whose replay refused its data file is said as failed, in
    the words the replay gave, never a fault."""
    from motionsim.control.codegen.bundle import _verified

    found = {"compiled": True, "passed": False, "said": "a line before the samples cannot be read"}
    lines = _verified({"ran": True, "precisions": {"double": found}, "compiler": "cc"})
    assert "**FAILED**" in lines[0] and "a line before the samples cannot be read" in lines[0]
