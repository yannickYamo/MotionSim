"""What a stage asks of its board (board/requirements.py, POST /api/board/requirements), the
files a board designer is handed (board/deliverables.py), and a layout judged against them
(POST /api/board with a stage's requirements)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from makers import NAMED
from test_path import opened

from motionsim import cli, page
from motionsim.board import standards
from motionsim.board.deliverables import bundle, files
from motionsim.board.requirements import PINS
from motionsim.board.sexpr import child, children, numbers, parse, words
from motionsim.service import routes
from motionsim.service.board_needs import requirements_of

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "board_half_bridge.kicad_pcb"


@pytest.fixture(scope="module")
def ws(tmp_path_factory) -> page.Workspace:
    return page.Workspace(tmp_path_factory.mktemp("board-needs"))


@pytest.fixture(scope="module")
def drive(ws) -> dict:
    return requirements_of(opened("example-mosfet", ws), ws)


@pytest.fixture(scope="module")
def unit(ws) -> dict:
    return requirements_of({"unit": {}}, ws)


def _figures(stage: dict):
    """Every figure of a stage, wherever it stands in it."""

    def walk(node):
        if isinstance(node, dict):
            if {"value", "unit", "bound", "source"} <= set(node):
                yield node
            else:
                for v in node.values():
                    yield from walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v)

    return list(walk(stage))


def test_the_power_loop_is_the_rating_with_its_margin_less_the_bus_over_di_dt(drive) -> None:
    (stage,) = drive["stages"]
    at, loop = stage["at"], stage["power_loop"]
    di_dt = loop["di_dt"]["value"]  # A/ns
    # The part is a 100 V one: 80 % of it is where the engine cautions, all of it where it fails.
    assert loop["l_loop_nh"]["value"] == pytest.approx((0.8 * 100 - at["v_top"]) / di_dt, rel=2e-3)
    assert loop["l_loop_fail_nh"]["value"] == pytest.approx((100 - at["v_top"]) / di_dt, rel=2e-3)
    # The current turned off is the firmware's trip: 1.25 × the motor's limit.
    assert "1.25" in at["i_off_from"] and at["i_off"] == pytest.approx(112, rel=0.01)
    assert loop["l_loop_nh"]["bound"] == "at most"


def test_every_figure_says_where_it_is_from(drive, unit) -> None:
    for stage in drive["stages"] + unit["stages"]:
        figures = _figures(stage)
        assert len(figures) >= 10, stage["id"]
        for f in figures:
            assert f["source"].strip() and f["bound"] in ("at most", "at least", "is"), (stage["id"], f)


def test_the_unit_takes_its_top_from_its_firmware_and_its_barriers_are_reinforced(unit) -> None:
    by = {s["id"]: s for s in unit["stages"]}
    assert {"boost", "inverter", "charger_bridge"} <= set(by)
    # The bus's trip: 1.05 × the clamp, 1.1 × the bus.
    assert by["inverter"]["at"]["v_top"] == pytest.approx(924, rel=1e-3)
    barrier = [i for i in by["charger_bridge"]["insulation"] if i["role"] == "barrier"]
    assert barrier and all(i["kind"] == "reinforced" for i in barrier)
    # Reinforced: the clearance one impulse step up, the creepage twice the basic.
    assert all(i["creepage_mm"]["value"] >= i["clearance_mm"]["value"] for s in unit["stages"]
               for i in s["insulation"])  # fmt: skip


@pytest.mark.parametrize(
    "v, category, kind, clearance",
    [
        (230, 3, "basic", 3.0),  # 4000 V impulse, inhomogeneous field
        (230, 3, "reinforced", 5.5),  # one step up: 6000 V
        (230, 2, "basic", 1.5),  # 2500 V
        (48, 1, "functional", 0.2),  # the least clearance at pollution degree 2
    ],
)
def test_clearances_are_the_tables_own(v, category, kind, clearance) -> None:
    assert standards.spacing(v, category, kind).clearance == pytest.approx(clearance)


def test_a_track_carries_what_the_closed_form_gives() -> None:
    # 10 A, 20 K rise, 1 oz outer: A = (10 / (0.048 · 20^0.44))^(1/0.725) mil², over 1.378 mil.
    area = (10 / (0.048 * 20**0.44)) ** (1 / 0.725)
    expected = area / (0.035 / 0.0254) * 0.0254
    assert standards.track_width(10, 20, 0.035) == pytest.approx(expected, rel=1e-3)
    assert standards.track_current(expected, 20, 0.035) == pytest.approx(10, rel=1e-3)


def test_the_pins_are_the_firmware_templates() -> None:
    chip = (ROOT / "src/motionsim/control/codegen/templates/stm32g4/fw_chip.c").read_text()
    project = (ROOT / "src/motionsim/control/codegen/fw_project.py").read_text()
    for pin, function, _ in PINS:
        port, number = pin[1], pin[2:]
        if function.startswith("ADC1_IN"):
            assert re.search(rf'_defined\("FW_ADC_CH_\w+", {function[7:]},', project), function
        else:
            assert re.search(rf"pin_af\(FW_GPIO{port}, {number}, FW_AF_{function.split('_')[0]}", chip), pin


def _sheet_connected(text: str) -> tuple[list, dict[str, int]]:
    """What the electrical rules check would find: pins on no wire, and each label's count."""
    root = parse(text, "sheet.kicad_sch")
    library = {words(s)[0]: s for s in children(child(root, "lib_symbols") or [], "symbol")}
    ends = {tuple(numbers(xy, "xy", "end")) for w in children(root, "wire")
            for xy in children(child(w, "pts") or [], "xy")}  # fmt: skip
    loose = []
    for sym in children(root, "symbol"):
        x, y = numbers(child(sym, "at"), "at", "place")[:2]
        lib = library[words(child(sym, "lib_id"))[0]]
        for unit_ in children(lib, "symbol"):
            for pin in children(unit_, "pin"):
                px, py = numbers(child(pin, "at"), "at", "pin")[:2]
                if (round(x + px, 3), round(y - py, 3)) not in {(round(a, 3), round(b, 3)) for a, b in ends}:
                    loose.append((words(child(sym, "property"))[1], words(child(pin, "number"))[0]))
    labels: dict[str, int] = {}
    for label in children(root, "label"):
        labels[words(label)[0]] = labels.get(words(label)[0], 0) + 1
    return loose, labels


def test_each_sheet_has_every_pin_wired_and_every_label_used_twice(drive, unit) -> None:
    for needs in (drive, unit):
        sheets = {p: t for p, t in files(needs).items() if p.endswith(".kicad_sch")}
        assert sheets
        for path, text in sheets.items():
            loose, labels = _sheet_connected(text)
            assert not loose, (path, loose)
            assert labels and min(labels.values()) >= 2, (path, labels)
            # Every net the sheet names is in a net class of the project, and the rules name the classes.
            project = json.loads(files(needs)[path.replace(".kicad_sch", ".kicad_pro")])
            patterns = project["net_settings"]["netclass_patterns"]
            assert {p["pattern"] for p in patterns} >= {"DC_P", "DC_N", "SW"}
            rules = files(needs)[path.replace(".kicad_sch", ".kicad_dru")]
            assert rules.startswith("(version 1)") and rules.count("(rule ") >= 3


def _kicad(group: str, check: str) -> str | None:
    """kicad-cli, where it is at hand and has this check (ERC and DRC came with KiCad 8)."""
    found = shutil.which("kicad-cli")
    if not found:
        return None
    helped = subprocess.run([found, group, "--help"], capture_output=True, text=True, timeout=20)
    return found if f" {check}" in helped.stdout + helped.stderr else None


NO_KICAD = "no kicad-cli with `{0} {1}` (KiCad 8 or later): the structural check above stands"


def _written(needs: dict, folder: Path) -> list[Path]:
    """The bundle's files on disk; its sheets."""
    for path, text in files(needs).items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8")
    return sorted(folder.rglob("*.kicad_sch"))


@pytest.mark.skipif(_kicad("sch", "erc") is None, reason=NO_KICAD.format("sch", "erc"))
def test_kicads_own_check_finds_nothing_on_any_stages_sheet(drive, unit, tmp_path) -> None:
    sheets = _written(drive, tmp_path / "drive") + _written(unit, tmp_path / "unit")
    assert len(sheets) == len(drive["stages"]) + len(unit["stages"])
    for sheet in sheets:
        report = sheet.with_suffix(".json")
        ran = subprocess.run([_kicad("sch", "erc"), "sch", "erc", "--exit-code-violations", "--severity-all",
                              "--format", "json", "-o", str(report), str(sheet)], capture_output=True, timeout=60)  # fmt: skip
        found = [v["description"] for s in json.loads(report.read_text())["sheets"] for v in s["violations"]]
        assert (ran.returncode, found) == (0, []), sheet.name


BOARD = """(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0")
  (general (thickness 1.6)) (paper "A4")
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
  (net 0 "") (net 1 "DC_P") (net 2 "DC_N")
  (gr_rect (start 0 0) (end 80 60) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts"))
  (segment (start 10 20) (end 70 20) (width 2) (layer "F.Cu") (net 1))
  (segment (start 10 24) (end 70 24) (width 2) (layer "F.Cu") (net 2))
)
"""


@pytest.mark.skipif(_kicad("pcb", "drc") is None, reason=NO_KICAD.format("pcb", "drc"))
def test_kicads_design_rules_check_holds_the_stages_rules(unit, tmp_path) -> None:
    """Two 2 mm power tracks 2 mm apart on the boost's board: its rules ask 5 mm between power
    nets on the surface and far wider copper, and KiCad's own check says so by the rule's name.
    Without the rules file, the clearance is within KiCad's own default and nothing is said."""
    _written(unit, tmp_path)
    folder = tmp_path / "board" / "kicad" / "boost"
    asked = next(i for i in next(s for s in unit["stages"] if s["id"] == "boost")["insulation"] if i["role"] == "power")
    assert asked["creepage_mm"]["value"] > 2

    def violations() -> list[dict]:
        (folder / "boost.kicad_pcb").write_text(BOARD, encoding="utf-8")
        subprocess.run([_kicad("pcb", "drc"), "pcb", "drc", "--severity-all", "--format", "json", "-o",
                        str(folder / "drc.json"), str(folder / "boost.kicad_pcb")], capture_output=True, timeout=60)  # fmt: skip
        return json.loads((folder / "drc.json").read_text())["violations"]

    found = violations()
    assert any(v["type"] == "clearance" and "'power: surface'" in v["description"] for v in found)
    assert any(v["type"] == "track_width" and "actual 2.0000 mm" in v["description"] for v in found)
    (folder / "boost.kicad_dru").unlink()
    assert not [v for v in violations() if v["type"] in ("clearance", "track_width")]


def test_the_bundle_is_the_same_bytes_for_the_same_design_and_names_no_maker(drive, unit) -> None:
    name, raw, paths = bundle(drive)
    assert bundle(drive)[1] == raw and name == "board_drive.zip"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert sorted(z.namelist()) == paths
        assert {"board/requirements.json", "board/requirements.schema.json", "board/REQUIREMENTS.md",
                "board/prompt.txt", "board/motionsim_board.ato"} <= set(paths)  # fmt: skip
        for path in paths:
            assert not NAMED.search(z.read(path).decode()), path
    ato = files(unit)["board/motionsim_board.ato"]
    assert "component PowerSwitch:" in ato and ato.count("module ") == len(unit["stages"])
    assert "assert c_hf.capacitance >=" in ato


def _judged(drive: dict, ws, text: str) -> dict:
    request = {"name": "leg.kicad_pcb", "text": text, "requirements": drive["stages"][0]}
    return routes.run("/api/board", request, ws)["judged"]


def test_a_layout_is_judged_against_its_stage_and_widening_the_copper_mends_it(drive, ws) -> None:
    text = EXAMPLE.read_text()
    j = _judged(drive, ws, text)
    rows = {r["requirement"]: r for r in j["rows"]}
    assert j["level"] == "fail"
    loop = rows["SW: power loop"]
    assert loop["level"] == "fail" and loop["measured"] > loop["limit"] and "capacitors" in loop["fix"]
    assert rows["SW: capacitance at the switch"]["level"] == "ok"
    width = rows["DC_P (VBUS): copper for 36.6 A rms"]
    assert width["level"] == "fail" and "widen VBUS" in width["fix"]
    # The power current's tracks widened to what the fix says: the widths pass.
    wide = re.sub(r"\(width 2\)", "(width 30)", text)
    rows = {r["requirement"]: r for r in _judged(drive, ws, wide)["rows"]}
    assert rows["DC_P (VBUS): copper for 36.6 A rms"]["level"] == "ok"


def test_requirements_that_are_not_a_stages_are_refused(ws) -> None:
    status, body = routes.dispatch("/api/board", {"name": "b.kicad_pcb", "text": EXAMPLE.read_text(),
                                                  "requirements": {"power_loop": 1}}, ws)  # fmt: skip
    assert status == 422 and body["field"] == "requirements"


def test_the_command_line_writes_the_requirements_and_checks_a_layout(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["design", "init", "--device", "example-mosfet", "-o", "d.yaml"]) == 0
    capsys.readouterr()
    assert cli.main(["board", "requirements", "d.yaml", "--json"]) == 0
    Path("req.json").write_text(capsys.readouterr().out, encoding="utf-8")
    assert cli.main(["board", "check", str(EXAMPLE), "req.json"]) == 3
    assert "fail      SW: power loop" in capsys.readouterr().out
    assert cli.main(["board", "deliverables", "d.yaml", "-o", "b.zip"]) == 0
    assert zipfile.is_zipfile("b.zip")
