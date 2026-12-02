"""A report's outcome on a drive that is still the starting one says so, as the page does."""

from __future__ import annotations

import json

import yaml

from motionsim import cli, design, page


def _report(tmp_path, edit=None) -> str:
    file, md = tmp_path / "design.yaml", tmp_path / "report.md"
    assert cli.main(["design", "init", "--device", "example-mosfet", "-o", str(file)]) == 0
    if edit is not None:
        setup = yaml.safe_load(file.read_text(encoding="utf-8"))
        edit(setup)
        file.write_text(yaml.safe_dump(setup), encoding="utf-8")
    assert cli.main(["design", "run", str(file), "--md", str(md)]) == 0
    return md.read_text(encoding="utf-8")


def test_a_started_design_marks_its_motor_and_load_as_assumed(tmp_path) -> None:
    setup = design.starting_setup("example-mosfet", page.Workspace(tmp_path))
    assert setup["assumed"] == ["motor", "load"]


def test_the_cli_report_of_a_started_design_says_it_is_an_example_on_an_assumed_drive(tmp_path, capsys) -> None:
    text = _report(tmp_path)
    assert "**Outcome: Example: Passes · on an assumed drive.**" in text
    # The line the command prints says the same.
    assert (
        capsys.readouterr().out.splitlines()[-1].startswith("Example: Passes · on an assumed drive: report written to")
    )


def test_taking_a_name_out_of_assumed_makes_that_part_the_users(tmp_path) -> None:
    def motor_mine(setup: dict) -> None:
        setup["assumed"] = ["load"]

    assert "**Outcome: Example: Passes · on an assumed load.**" in _report(tmp_path, motor_mine)

    def all_mine(setup: dict) -> None:
        del setup["assumed"]

    assert "**Outcome: Passes.**" in _report(tmp_path, all_mine)


def test_assumed_names_only_the_motor_and_the_load(tmp_path, capsys) -> None:
    def odd(setup: dict) -> None:
        setup["assumed"] = ["supply"]

    file = tmp_path / "design.yaml"
    assert cli.main(["design", "init", "--device", "example-mosfet", "-o", str(file)]) == 0
    setup = yaml.safe_load(file.read_text(encoding="utf-8"))
    odd(setup)
    file.write_text(yaml.safe_dump(setup), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["design", "run", str(file), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["field"] == "assumed"


def test_the_page_export_carries_what_the_page_says_is_assumed(tmp_path) -> None:
    ws = page.Workspace(tmp_path)
    setup = design.starting_setup("example-mosfet", ws)
    # The page sends what of the drive it says is assumed, as the page's request.
    for sent, said in ((["motor"], "on an assumed motor"), (["motor", "load"], "on an assumed drive")):
        answer = json.loads(page.call("/api/report", json.dumps({**setup, "assumed": sent}), ws))
        assert f"**Outcome: Example: Passes · {said}.**" in answer["body"]["markdown"]
    answer = json.loads(page.call("/api/report", json.dumps({**setup, "assumed": []}), ws))
    assert "**Outcome: Passes.**" in answer["body"]["markdown"]


def test_what_is_assumed_does_not_change_the_design_mark(tmp_path) -> None:
    ws = page.Workspace(tmp_path)
    setup = design.starting_setup("example-mosfet", ws)
    mine = {k: v for k, v in setup.items() if k != "assumed"}
    assert design.run(setup, ws)["marks"]["design"] == design.run(mine, ws)["marks"]["design"]
