"""What a board holds, block by block (board/blocks.py): the made-up whole drives of
tests/fixtures/boards (a 48 V drive in KiCad, a mains drive in IPC-2581) read for each block, the
controller matched to its family, the thermal path and the drawing, and the route's answer."""

from __future__ import annotations

from pathlib import Path

import pytest

from motionsim import board
from motionsim.board.blocks import family_of, recognised
from motionsim.control.mcu_library import FAMILIES, MADE_UP
from motionsim.service.board import board as board_route

BOARDS = Path(__file__).parent / "fixtures" / "boards"


@pytest.fixture(scope="module")
def dc() -> dict:
    b = board.load(BOARDS / "drive_48v.kicad_pcb")
    return recognised(b, board.describe(b))


@pytest.fixture(scope="module")
def mains() -> dict:
    b = board.load(BOARDS / "drive_mains.xml")
    return recognised(b, board.describe(b))


def test_each_block_is_found_on_a_dc_drive(dc) -> None:
    blocks = dc["blocks"]
    assert blocks["switch"]["refs"] == ["Q1", "Q3", "Q5", "Q2", "Q4", "Q6"]
    assert (blocks["switch"]["legs"], blocks["switch"]["drivers"]) == (3, ["U1", "U2", "U3"])
    assert blocks["switch"]["shunts"] == ["R10", "R11", "R12"]
    assert blocks["budget"]["c_link_uf"] == pytest.approx(226.0)  # 6 × 1 µF at the legs and the 220 µF bulk
    assert blocks["controller"]["refs"] == ["U4"] and blocks["controller"]["family"] == MADE_UP
    assert set(blocks["supply"]["refs"]) == {"U5", "U6", "L1"}
    assert not blocks["front_end"]["found"]
    assert dc["v_class"] == 100.0
    assert dc["proposed"] == ["motor", "control"]


def test_the_mains_front_end_is_found_on_an_ipc_2581_drive(mains) -> None:
    fe = mains["blocks"]["front_end"]
    assert fe["found"] and fe["refs"] == ["BR1", "J1"] and fe["circuit"] == "rectifier"
    assert mains["v_class"] == 650.0
    assert mains["blocks"]["budget"]["v_rating"] == 450.0


def test_the_thermal_path_and_the_drawing(dc) -> None:
    th, drawn = dc["thermal"], dc["drawing"]
    w, d = drawn["outline"]["w"], drawn["outline"]["d"]
    assert th["board_cm2"] == pytest.approx(w * d / 100, rel=1e-3)
    # The least copper under a switch: the low side's switch-node pour, larger than its tab alone.
    assert 0.8 < th["copper_cm2"] < 3.0
    lit = {p["ref"]: p["block"] for p in drawn["parts"]}
    assert lit["Q1"] == lit["U1"] == lit["R10"] == "switch"
    assert (lit["C7"], lit["U4"], lit["L1"], lit["Y1"]) == ("budget", "controller", "supply", "")
    for p in drawn["parts"]:
        assert p["x"] >= 0 and p["x"] + p["w"] <= w and p["y"] >= 0 and p["y"] + p["d"] <= d
    assert drawn["tracks"] and drawn["pours"]


def test_a_controller_is_matched_by_its_family_s_own_name() -> None:
    for family in FAMILIES:
        if family.id in ("made_up", "made_up_fast"):
            continue
        # A part named as its family is, with digits after it, as a part's value would be.
        first = family.name.split("/")[0].split("(")[0].strip().replace("x", "1")
        assert family_of(f"{first}42 in a 64-pin case") == family.id, family.name
    assert family_of("made-up controller") == MADE_UP
    assert family_of("a 3.3 V regulator") is None


def test_the_route_answers_with_what_the_board_holds(tmp_path) -> None:
    text = (BOARDS / "drive_48v.kicad_pcb").read_text(encoding="utf-8")
    answer = board_route({"name": "drive_48v.kicad_pcb", "text": text}, None)  # type: ignore[arg-type]
    assert answer["recognised"]["blocks"]["controller"]["refs"] == ["U4"]
    assert answer["figures"]["l_loop_nh"]["value"] > 0
