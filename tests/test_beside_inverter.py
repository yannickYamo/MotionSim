"""The unit's inverter beside other ways of making its output: the same legs at other
frequencies and three-level legs, each on the parts that stand their place."""

from __future__ import annotations

import math
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from motionsim import page
from motionsim.power import system, three_level
from motionsim.power.passives import Built
from motionsim.power.system import capacitors
from motionsim.power.system.beside_inverter import inverter_beside
from motionsim.service import unit
from motionsim.service.unit.model import _Duty, _part

KEYS = {"name", "f_sw", "loss", "volume", "taken", "parts", "part", "said", "kind", "outer", "inner"}


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def home(ws):
    """The home battery unit giving 4 kW, and what its inverter's section mounts a part on."""
    built, merged = unit.unit_of({"application": "home_battery"}, ws)
    return built, system.run(built, 4e3, system.Case(0.95, 0.5, 25.0, 25.0)), merged["inverter"]


def parts(ws, home, *keys: str) -> list[system.Part]:
    built, _, section = home
    i_rated = math.sqrt(2) * built.rated_va / (math.sqrt(3) * built.output.v_ll)
    duty = _Duty(built.boost.v_bus, section["f_sw"], i_rated)
    return [_part(ws, section | {"device": key}, "inverter", duty) for key in keys]


def test_the_inverter_as_built_stands_beside_its_other_frequencies_and_three_levels(ws, home) -> None:
    built, r, _ = home
    points = inverter_beside(built, r, parts(ws, home, "example-sic-1200", "example-sic"))
    assert all(set(p) == KEYS for p in points)
    assert [(p["name"], p["f_sw"], p["taken"]) for p in points] == [
        ("two-level", 16e3, True), ("two-level", 8e3, False), ("two-level", 32e3, False),
        ("T-type", 16e3, False), ("NPC", 16e3, False),
    ]  # fmt: skip
    as_built, slow, fast, t_type, npc = points
    # The one taken is the run's own inverter: its switches and its filter's inductors.
    assert as_built["loss"] == pytest.approx(r.inverter.p_loss, rel=1e-12)
    filter_capacitors = capacitors._filter(built, r).volume
    assert as_built["volume"] == pytest.approx(r.inverter.wound[0].volume + filter_capacitors, rel=1e-12)
    # Six switches, three inductors, three capacitors; a T-type has six more switches, an NPC of
    # field-effect parts six more again for its clamps.
    assert [p["parts"] for p in points] == [12, 12, 12, 18, 24]
    # Half the frequency loses less in switching and takes a larger filter; twice, the other way.
    assert slow["loss"] < as_built["loss"] < fast["loss"]
    assert slow["volume"] > as_built["volume"] > fast["volume"]
    # Three levels at the same frequency: less lost, and a filter that takes less room.
    for point in (t_type, npc):
        assert point["loss"] < 0.7 * as_built["loss"] and point["volume"] < as_built["volume"]
        assert point["said"].endswith(".") and "each edge half the bus" in point["said"]
        # The bus as built is small for a neutral current: what it swings by is said, 26 V on 350 V.
        assert "swings each half of the bus as built by 26 V" in point["said"]
    # An NPC's current passes two switches at the top where a T-type's passes one.
    assert t_type["loss"] < npc["loss"]
    # On a 700 V bus the 650 V part stands half: it is taken inside the T-type, where it loses
    # less than the 1200 V part; throughout an NPC, on the gate resistors chosen for it, it loses more.
    assert t_type["part"] == "1200 V SiC MOSFET and 650 V SiC MOSFET" and npc["part"] == "1200 V SiC MOSFET"


def test_a_three_level_point_is_the_stage_solved_on_its_parts_behind_half_the_inductance(ws, home) -> None:
    built, r, _ = home
    (part,) = parts(ws, home, "example-sic-1200")
    t_type = next(p for p in inverter_beside(built, r, [part]) if p["name"] == "T-type")
    op = part.at_air(25.0)
    flt = three_level.sized_filter(built.output, built.rated_va, 700.0, 16e3)
    assert flt.henry == pytest.approx(r.inverter.filter.henry / 2, rel=1e-12)
    solved = three_level.solve_out(
        three_level.OutOp(
            three_level.Leg("t_type", part.device), built.output, 4e3, op, 700.0, 0.95, built.rated_va, 16e3, flt,
            Built(built.rated_va, 700.0, 2.0, True, t_now=25.0),
        )
    )  # fmt: skip
    assert t_type["loss"] == pytest.approx(solved.p_loss, rel=1e-9)
    assert t_type["part"] == "1200 V SiC MOSFET" and t_type["parts"] == 18


def test_a_part_is_taken_only_where_it_stands_its_place(ws, home) -> None:
    built, r, _ = home
    # A 650 V part cannot be a T-type's outer switch on 700 V: no T-type is made of it alone,
    # and an NPC is.
    names = [p["name"] for p in inverter_beside(built, r, parts(ws, home, "example-sic"))]
    assert names == ["two-level", "two-level", "two-level", "NPC"]
    # A 100 V part stands neither place, and with no candidate there are the two-level points alone.
    low = parts(ws, home, "example-mosfet")
    assert [p["name"] for p in inverter_beside(built, r, low)] == ["two-level"] * 3
    assert [p["name"] for p in inverter_beside(built, r, [])] == ["two-level"] * 3
    # A run whose inverter was not worked out has nothing to set beside.
    assert inverter_beside(built, replace(r, inverter=None), low) == []


def test_a_candidate_that_fails_its_checks_is_not_the_one_taken(ws, home) -> None:
    built, r, _ = home
    good, other = parts(ws, home, "example-sic-1200", "example-sic")
    # The same 650 V part on a heatsink that does next to nothing runs away or over its rating.
    hot = replace(other, op=replace(other.op, rth_sink=40.0))
    npc = next(p for p in inverter_beside(built, r, [hot, good]) if p["name"] == "NPC")
    assert npc["part"] == "1200 V SiC MOSFET"
    assert [p["name"] for p in inverter_beside(built, r, [hot])] == ["two-level"] * 3
