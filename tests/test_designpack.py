"""The Design Pack: every application of the catalogue packed and verified; the same bytes for
the same design; each section where it is said to be; a pack changed in any way caught by its
own verify; KiCad's ERC on its sheets; the route, the command line and its exit statuses."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

from motionsim import cli, designpack
from motionsim.designpack import schemas
from motionsim.designpack.build import zipped
from motionsim.designpack.verify import _erc, compared, kicad, read
from motionsim.service.routes import dispatch
from motionsim.service.workspace import Workspace

# A representative set: two drives on the quickest bench plans and the quickest unit. The rest
# (a drive's bench plan runs the control lab through every test, 8 to 36 s for the larger
# machines) are packed and verified with the whole catalogue by tools/pack_catalogue.py.
UNIT = "power_station"
HELD = ["joint", "tool", UNIT]


@pytest.fixture
def ws(tmp_path) -> Workspace:
    return Workspace(tmp_path / "devices")


class _Packs(dict):
    """Each pack built the first time a test of this process reads it, then kept."""

    def __init__(self, ws: Workspace) -> None:
        super().__init__()
        self.ws = ws

    def __missing__(self, name: str) -> designpack.Pack:
        self[name] = designpack.build(designpack.design_of({"application": name}, self.ws), self.ws)
        return self[name]


@pytest.fixture(scope="module")
def packs(tmp_path_factory) -> _Packs:
    """The packs the tests read, built once per process and only those read."""
    return _Packs(Workspace(tmp_path_factory.mktemp("devices")))


def test_the_catalogue_is_the_first_screens_every_drive_and_every_unit() -> None:
    of = {a["id"]: a["of"] for a in designpack.catalogue()}
    assert [k for k, v in of.items() if v == "drive"] == ["joint", "drum", "tool", "vacuum", "drone", "compressor",
                                                            "vehicle"]  # fmt: skip
    assert [k for k, v in of.items() if v == "unit"] == ["unit", "home_battery", "string_inverter", "power_station"]


def _whole(found: dict) -> str:
    """The level a pack with no failed check has: incomplete where the machine could not run one."""
    return "incomplete" if any(c["level"] == "not run" for c in found["checks"]) else "pass"


def test_a_pack_with_a_check_not_run_is_incomplete_and_says_which_and_why(packs, monkeypatch, capsys, tmp_path) -> None:
    verifying = sys.modules["motionsim.designpack.verify"]

    monkeypatch.setattr(verifying, "kicad", lambda: None)
    monkeypatch.setattr(verifying, "CHECKS", (("manifest", verifying._manifest), ("KiCad ERC", verifying._erc)))
    found = designpack.verify(packs["joint"].raw)
    assert [c["level"] for c in found["checks"]] == ["pass", "not run"]
    assert found["level"] == "incomplete"
    assert "1 of 2 checks did not run" in found["said"] and "KiCad ERC (kicad-cli" in found["said"]
    out = tmp_path / "joint.zip"
    out.write_bytes(packs["joint"].raw)
    assert cli.main(["pack", "verify", str(out)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == found["said"]
    monkeypatch.setattr(verifying, "CHECKS", (("manifest", verifying._manifest),))
    assert designpack.verify(packs["joint"].raw)["level"] == "pass"
    assert verifying.overall([{"check": "a", "level": "fail", "said": ""}, {"check": "b", "level": "not run",
                              "said": "why"}])[0] == "fail"  # fmt: skip


@pytest.mark.parametrize("application", HELD)
def test_every_application_is_packed_and_its_pack_verifies(packs, application) -> None:
    pack = packs[application]
    assert pack.solved.outcome.startswith("passes")
    found = designpack.verify(pack.raw)
    checks = {c["check"]: c for c in found["checks"]}
    assert found["level"] == _whole(found), found
    assert (
        checks["manifest"]["level"] == checks["solved again"]["level"] == checks["bench plan again"]["level"] == "pass"
    )
    for name in ("C replayed", "KiCad ERC"):  # not run only where the machine has no compiler or no KiCad
        assert checks[name]["level"] in ("pass", "not run") and checks[name]["said"]
    assert all(c["seconds"] >= 0 for c in found["checks"])


def test_the_same_design_gives_the_same_bytes(ws, packs) -> None:
    again = designpack.build(designpack.design_of({"application": "joint"}, ws), ws)
    assert again.raw == packs["joint"].raw and again.name == "design_pack_joint.zip"


def _files(pack: designpack.Pack) -> dict[str, str]:
    return read(pack.raw)


@pytest.mark.parametrize("name", ["joint", UNIT])
def test_each_section_is_where_the_readme_says_and_the_manifest_lists_every_file(packs, name) -> None:
    files = _files(packs[name])
    inputs = "design.json" if name == "joint" else "unit.json"
    for path in ("README.md", "DATASHEET.md", "datasheet/corners.json", "PARTS.md", "MAGNETICS.md", "magnetics.json",
                 "control/replay.json", "board/requirements.json", "board/REQUIREMENTS.md", "board/prompt.txt",
                 "bench/BENCH.md", "bench/plan.json", "bench/request.json", "bench/bench_run.py", "provenance.json", "figures.json", "answer.json", inputs,
                 "schemas/pack-manifest.schema.json", "schemas/board-requirements.schema.json"):  # fmt: skip
        assert path in files, path
    assert any(p.endswith(".kicad_sch") for p in files) and any(p.endswith(".c") for p in files)
    manifest = json.loads(files["manifest.json"])
    assert {f["path"] for f in manifest["files"]} == set(files) - {"manifest.json"}
    for f in manifest["files"]:
        assert hashlib.sha256(files[f["path"]].encode()).hexdigest() == f["sha256"]
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(manifest, schemas.MANIFEST)
    jsonschema.validate(json.loads(files["figures.json"]), schemas.FIGURES)
    jsonschema.validate(json.loads(files["provenance.json"]), schemas.PROVENANCE)
    jsonschema.validate(json.loads(files["board/requirements.json"]), schemas.every()["board-requirements"])


def test_the_datasheet_gives_each_figure_least_typical_and_most_with_the_corner_that_sets_it(packs) -> None:
    for pack in (packs["joint"], packs[UNIT]):
        rows = json.loads(_files(pack)["datasheet/corners.json"])["figures"]
        assert rows
        for r in rows:
            if r["typ"] is not None:
                assert r["min"] <= r["typ"] * (1 + 1e-12) + 1e-12 and r["typ"] <= r["max"] * (1 + 1e-12) + 1e-12, r
                assert r["min_at"] and r["max_at"]
    drive = _files(packs["joint"])["DATASHEET.md"]
    assert "| hottest junction |" in drive and "Most at" in drive and "supply low" in drive
    # The hottest junction's most is at a corner past the typical: the air or the supply moves it.
    tj = next(r for r in json.loads(_files(packs["joint"])["datasheet/corners.json"])["figures"]
              if r["figure"] == "tj_peak")  # fmt: skip
    assert tj["max"] > tj["typ"] > tj["min"] and tj["max_at"] != "typical"


def test_parts_magnetics_control_and_provenance_say_what_the_answer_decided(packs) -> None:
    unit, drive = _files(packs[UNIT]), _files(packs["joint"])
    wound = json.loads(unit["magnetics.json"])
    assert {w["stage"] for w in wound} >= {"boost", "inverter"} and all(
        w.get("turns") or w.get("turns_a") for w in wound
    )
    assert "No wound part" in drive["MAGNETICS.md"]  # a battery drive's link is capacitors alone
    assert "gate resistors" in drive["PARTS.md"].lower() and "Dead time" in drive["PARTS.md"]
    said = json.loads(drive["control/replay.json"])
    assert said["chip_step"] and said["chip_step"][0]["id"] == "chip_step"
    assert "control/firmware/stm32g4/fw_config.h" in drive
    provenance = json.loads(unit["provenance.json"])
    assert provenance["assumed"] and all(a["assumed"] is True for a in provenance["assumed"])
    assert provenance["sources"]["parts"] and all(p["made_up"] for p in provenance["sources"]["parts"])
    assert provenance["motionsim"] and "git_sha" in provenance


def _repacked(files: dict[str, str], changed: dict[str, str], listed: bool) -> bytes:
    """The pack with files changed: its manifest made again to hide it, or left as it was."""
    files = {**files, **changed}
    if listed:
        manifest = json.loads(files["manifest.json"])
        for f in manifest["files"]:
            body = files[f["path"]].encode()
            f["sha256"], f["bytes"] = hashlib.sha256(body).hexdigest(), len(body)
        files["manifest.json"] = json.dumps(manifest)
    return zipped(files)


def test_a_file_changed_after_the_pack_was_made_fails_the_manifest(packs) -> None:
    files = _files(packs["joint"])
    raw = _repacked(files, {"DATASHEET.md": files["DATASHEET.md"].replace("passes", "fails")}, listed=False)
    found = designpack.verify(raw)
    manifest = next(c for c in found["checks"] if c["check"] == "manifest")
    assert found["level"] == "fail" and manifest["level"] == "fail" and "DATASHEET.md differs" in manifest["said"]


def test_a_figure_changed_with_its_hash_is_caught_by_the_design_solved_again(packs) -> None:
    files = _files(packs["joint"])
    figures = json.loads(files["figures.json"])
    figures["figures"]["loss"] *= 1.01  # past the 1e-3 the figures are held to
    figures["levels"]["outcome"] = "does not pass"
    raw = _repacked(files, {"figures.json": json.dumps(figures)}, listed=True)
    found = {c["check"]: c for c in designpack.verify(raw)["checks"]}
    assert found["manifest"]["level"] == "pass" and found["solved again"]["level"] == "fail"
    assert "loss:" in found["solved again"]["said"] and "outcome: does not pass" in found["solved again"]["said"]


def test_the_bench_is_the_twins_plan_and_a_verdict_changed_is_caught_by_the_plan_made_again(packs) -> None:
    files = _files(packs["joint"])
    plan = json.loads(files["bench/plan.json"])
    bench = files["bench/BENCH.md"]
    assert plan["equipment"] and plan["tests"] and "## Equipment" in bench and "Stops:" in bench
    assert all(f"Fix: {f['fix']}" in bench for f in plan["fails"])
    assert "Trace:" in bench and "its band from" in bench
    script = files["bench/bench_run.py"]
    assert script.startswith("#!/usr/bin/env python3") and "--dry-run" in script
    assert plan["fails"], "the joint's bench as planned has a failure to move"
    passing = next(t for t in plan["tests"] if not t["fails"] and not t.get("untwinned"))
    passing["fails"] = [{**plan["fails"][0], "test": passing["id"]}]
    plan["fails"] = [f for t in plan["tests"] for f in t["fails"]]
    raw = _repacked(files, {"bench/plan.json": json.dumps(plan)}, listed=True)
    found = {c["check"]: c for c in designpack.verify(raw)["checks"]}
    assert found["manifest"]["level"] == "pass" and found["bench plan again"]["level"] == "fail"
    assert f"{passing['id']}: fails in the pack, passes again" in found["bench plan again"]["said"]


def test_figures_are_compared_within_their_tolerance_and_levels_exactly() -> None:
    kept = {"levels": {"a": "ok"}, "figures": {"x": 100.0, "y": 0.0, "z": None},
            "tolerance": {"relative": 1e-3, "absolute": 1e-6}}  # fmt: skip
    assert compared(kept, {"levels": {"a": "ok"}, "figures": {"x": 100.05, "y": 5e-7, "z": None}}) == []
    apart = compared(kept, {"levels": {"a": "caution"}, "figures": {"x": 100.2, "y": 0.0, "z": 1.0}})
    assert [line.split(":")[0] for line in apart] == ["a", "x", "z"]


def test_the_c_changed_with_its_hash_fails_its_replay(packs) -> None:
    files = _files(packs["joint"])
    source = "control/core/motionsim_ctrl.c"
    seeded = files[source].replace("+", "-", 40)  # a law whose sums are now differences
    raw = _repacked(files, {source: seeded}, listed=True)
    replayed = next(c for c in designpack.verify(raw)["checks"] if c["check"] == "C replayed")
    assert replayed["level"] in ("fail", "not run")
    if "no C compiler" not in replayed["said"]:
        assert replayed["level"] == "fail"


@pytest.mark.skipif(kicad() is None, reason="kicad-cli with ERC (KiCad 8 or later) is not on this machine")
def test_a_sheet_opens_and_passes_kicads_erc_and_a_wire_taken_away_fails_it(packs) -> None:
    files = _files(packs[UNIT])
    sheets = [p for p in files if p.endswith(".kicad_sch")]
    assert len(sheets) == 2  # the boost and the inverter
    assert _erc(files) == ("pass", "2 sheets, no violation at any severity")
    sheet = sheets[0]
    text = files[sheet]
    start = text.index("(wire")
    end = text.index("(wire", start + 1)
    level, said = _erc({**files, sheet: text[:start] + text[end:]})
    assert level == "fail" and sheet in said and ("not connected" in said or "dangling" in said), said


def test_the_route_answers_the_pack_and_its_verify_route_holds_one(ws, packs) -> None:
    status, made = dispatch("/api/pack", {"application": "tool"}, ws)
    assert status == 200 and made["name"] == "design_pack_tool.zip" and made["size"] > 0
    raw = base64.b64decode(made["base64"])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert "manifest.json" in z.namelist() and made["manifest"]["application"] == "tool"
    status, found = dispatch("/api/pack/verify", {"base64": base64.b64encode(packs["joint"].raw).decode()}, ws)
    assert status == 200 and found["level"] == _whole(found)


@pytest.mark.parametrize(
    ("route", "request_", "field"),
    [
        ("/api/pack", {"application": "rocket"}, "application"),
        ("/api/pack", {"unit": "many"}, "unit"),
        ("/api/pack", {"motor": {}, "conditions": {}}, "devices"),
        ("/api/pack", {}, "motor"),
        ("/api/pack/verify", {}, "base64"),
        ("/api/pack/verify", {"base64": "not base64!"}, "base64"),
        ("/api/pack/verify", {"base64": base64.b64encode(b"not a zip").decode()}, "pack"),
        ("/api/pack/verify", {"base64": base64.b64encode(zipped({"a.txt": "a"})).decode()}, "pack"),
    ],
)
def test_what_is_not_a_design_or_a_pack_is_refused_by_its_field(ws, route, request_, field) -> None:
    status, said = dispatch(route, request_, ws)
    assert status == 422 and said["field"] == field and said["refused"] and said["fix"]


def test_a_design_file_and_a_unit_file_are_packed_as_the_application_is(ws, tmp_path) -> None:
    from motionsim.design.setup_file import starting_setup

    drive = tmp_path / "design.yaml"
    drive.write_text(yaml.safe_dump(starting_setup("example-gan", ws)))
    design = designpack.from_path(str(drive), ws)
    assert design.of == "drive" and design.application == "vacuum"
    unit = tmp_path / "unit.yaml"
    unit.write_text(yaml.safe_dump({"application": "power_station", "load": {"kw": 1.0}}))
    design = designpack.from_path(str(unit), ws)
    assert design.of == "unit" and design.inputs["load"] == {"kw": 1.0}


def _cli(capsys, *argv: str) -> tuple[int, dict]:
    status = cli.main([*argv, "--json"])
    return status, json.loads(capsys.readouterr().out)


def test_the_command_line_builds_and_verifies_with_the_contracts_exit_statuses(capsys, tmp_path, packs) -> None:
    out = tmp_path / "pack.zip"
    status, built = _cli(capsys, "pack", "build", "tool", "-o", str(out))
    assert status == 0 and built["path"] == str(out) and out.is_file() and built["outcome"] == "passes"
    status, found = _cli(capsys, "pack", "verify", str(out))
    assert status == 0 and found["level"] == _whole(found)
    files = _files(packs["joint"])
    broken = tmp_path / "broken.zip"
    broken.write_bytes(_repacked(files, {"PARTS.md": "nothing\n"}, listed=False))
    status, found = _cli(capsys, "pack", "verify", str(broken))
    assert status == 3 and found["level"] == "fail"
    status, refused = _cli(capsys, "pack", "build", "rocket")
    assert status == 2 and refused["outcome"] == "refused" and refused["field"] == "target"
    status, refused = _cli(capsys, "pack", "verify", str(tmp_path / "none.zip"))
    assert status == 2 and refused["field"] == "pack"
    assert not Path("design_pack_rocket.zip").exists()
