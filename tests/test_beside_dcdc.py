"""A unit's DC-DC stages beside other ways of making them: the battery's stage as a dual active
bridge and as a CLLC, each on a part of its own that stands the bus and passes, and a charger's
isolated stage as built, at half and twice its frequency, and as a CLLC."""

from __future__ import annotations

import math
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from motionsim import guard, page
from motionsim.pack import LOW
from motionsim.power import dcdc, system
from motionsim.power.system import beside_dcdc
from motionsim.recommend import choose_gate_drive
from motionsim.service.unit.answer import worst_duty
from motionsim.service.unit.defaults import starting_unit
from motionsim.service.unit.model import unit_of
from motionsim.service.validate import conditions

KEYS = {"name", "f_sw", "loss", "volume", "taken", "parts", "part", "said", "kind"}
# What a point also carries to be taken: a boost its phases, bridges their count, a charger's the frequency asked.
TAKE = {"phases", "bridges", "at"}


@pytest.fixture(scope="module")
def usual():
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    unit, u = unit_of(starting_unit("unit"), ws)
    kw, pf, air, *_ = worst_duty(u)
    r = system.run(unit, kw, system.Case(pf, 0.5, 25.0, air))  # the usual case, as the unit's answer runs it
    sink = {"cooling": "heatsink", "t_ambient": 40, "rth_sink": 0.05, "rth_case_sink": 0.02}
    parts = []
    for listed in ws.listing():
        if listed["example"] and listed["id"].startswith("example-"):
            device = ws.device(listed["id"])
            op = choose_gate_drive(device, conditions({"v_dc": 800, "f_sw": 100e3} | sink), 100.0).op
            parts.append(system.Part(device, op, 100e3, 1))
    return unit, r, parts, air


def _solved_again(stage: beside_dcdc._Stage, point: dict, parts: list[system.Part]) -> dcdc.DcDc:
    topology = "dab" if point["name"] == "dual active bridge" else "cllc"
    part = next(p for p in parts if p.device.part_number == point["part"])
    count = point["parts"] // beside_dcdc.PARTS[topology]
    found = dcdc.solve(beside_dcdc._asked(stage, topology, part, count, point.get("asked")))
    assert count * (found.p_switches + found.p_wound) == pytest.approx(point["loss"], rel=1e-12)
    return found


def test_the_battery_stage_is_shown_as_a_bridge_and_a_cllc_each_on_a_part_that_stands_the_bus_and_passes(
    usual,
) -> None:
    unit, r, parts, _ = usual
    assert {p.device.ratings.v_max for p in parts} & {40, 100}  # parts too low for the bus are offered too
    points = system.bus_stage_beside(unit, r, parts)
    assert [p["name"] for p in points] == ["boost"] * 3 + ["dual active bridge", "CLLC"]
    assert [p["taken"] for p in points] == [True] + [False] * 4
    assert all(KEYS <= set(p) <= KEYS | TAKE for p in points)
    assert points[0]["part"] == unit.boost.part.device.part_number and points[0]["said"].startswith("As built")
    pack = unit.pack
    low = pack.ocv(LOW)
    stage = beside_dcdc._Stage(r.v_pack, r.boost.v_b, r.boost.power, unit.rated_va, low, math.sqrt(low * pack.v_full),
                               r.t_air)  # fmt: skip
    for point in points[3:]:
        part = next(p for p in parts if p.device.part_number == point["part"])
        assert 0.8 * float(part.device.ratings.v_max) >= r.boost.v_b  # a part rated for the bus
        assert point["part"] in point["said"]
        assert 0 < point["loss"] < 0.05 * r.boost.power and 0 < point["volume"] < 0.05
        # The bridges are asked at the stage's own frequency: the way they are taken.
        found = _solved_again(stage, point | {"asked": unit.boost.part.f_sw}, parts)
        assert beside_dcdc._passes(found)  # its switches and every wound part and capacitor pass
        limits: list[system.Limit] = []
        for bridge in found.bridges:
            system.stage_checks("stage", bridge.device, bridge.op, bridge.stage, limits)
        assert all(x.level is not guard.Level.fail for x in limits)
    bridge, resonant = points[3], points[4]
    assert bridge["f_sw"] == unit.boost.part.f_sw and "phase shift" in bridge["said"]
    assert (
        0.5 * unit.boost.part.f_sw < resonant["f_sw"] < 2 * unit.boost.part.f_sw
        and "kHz over the pack's voltages" in resonant["said"]
    )


def test_left_without_candidates_the_ways_are_tried_on_the_boost_s_own_part(usual) -> None:
    unit, r, _, _ = usual
    points = system.bus_stage_beside(unit, r)
    own = unit.boost.part.device.part_number
    assert {p["part"] for p in points} == {own}
    assert {p["name"] for p in points} == {"boost", "dual active bridge", "CLLC"}


def test_a_way_no_part_offered_can_stand_is_left_out(usual) -> None:
    unit, r, parts, _ = usual
    low = [p for p in parts if float(p.device.ratings.v_max) < r.boost.v_b]
    assert low and beside_dcdc.bus_stages(unit, r, low) == []


def test_a_charger_s_isolated_stage_is_shown_as_built_at_half_and_twice_its_frequency_and_as_a_cllc(usual) -> None:
    unit, _, _, air = usual
    charging = system.charge_ac(unit, 25.0, air)
    assert charging is not None and charging.bridge is not None
    built = charging.bridge
    points = system.chargers_beside(unit, charging, air)
    assert [p["name"] for p in points] == ["dual active bridge"] * 3 + ["CLLC"]
    assert [p["taken"] for p in points] == [True, False, False, False]
    assert all(KEYS <= set(p) <= KEYS | TAKE for p in points)
    assert [p["f_sw"] for p in points[:3]] == [built.f_sw, 0.5 * built.f_sw, 2 * built.f_sw]
    # The one taken is the charger's own bridge, as the unit's answer has it.
    assert points[0]["loss"] == pytest.approx(built.p_switches + built.p_wound, rel=1e-12)
    assert points[0]["volume"] == pytest.approx(sum(w.volume for w in built.wound), rel=1e-12)
    # Its turns match the link to the pack as it charges now, so the CLLC switches at its resonance.
    assert points[3]["f_sw"] == pytest.approx(built.f_sw, rel=1e-6)
    assert points[3]["parts"] == 13 and "as the pack fills" in points[3]["said"]
    assert {p["part"] for p in points} == {unit.chargers.bridge.device.part_number}


def test_a_unit_without_chargers_has_none_to_show(usual) -> None:
    unit, _, _, air = usual
    assert system.chargers_beside(replace(unit, chargers=None), None, air) == []
