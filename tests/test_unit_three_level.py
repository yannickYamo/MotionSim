"""A unit whose inverter is made on three-level legs: worked out through every stage as its
two-level inverter is, its parts' checks and its neutral point among the unit's limits, its loss
in the balance; and the usual unit and the home battery on T-type and NPC legs pass with nothing
to act on."""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from motionsim import guard, page
from motionsim.errors import Refusal
from motionsim.power import ac_out, system, three_level
from motionsim.power.system import capacitors
from motionsim.power.system.beside_inverter import inverter_beside
from motionsim.service.unit.model import unit_of


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module", params=[{}, {"application": "home_battery"}], ids=["usual", "home battery"])
def asked(request, ws):
    """A unit as the page asks it, the load it is asked to run and the case it runs in."""
    unit, u = unit_of(request.param, ws)
    load = u["load"]
    return unit, 1e3 * float(load["kw"]), system.Case(float(load["pf"]), 0.5, 25.0, 25.0)


def test_a_unit_is_made_on_two_level_legs_unless_asked_and_on_no_others() -> None:
    assert system.Unit.__dataclass_fields__["legs"].default == "two"
    with pytest.raises(Refusal):
        system.Unit(None, ac_out.Output(400.0), 1e3, None, legs="five")  # type: ignore[arg-type]


@pytest.mark.parametrize("legs", ["t_type", "npc"])
def test_the_unit_on_three_level_legs_runs_its_load_with_nothing_to_act_on(asked, legs: str) -> None:
    unit, kw, case = asked
    two = system.run(unit, kw, case)
    r = system.run(replace(unit, legs=legs), kw, case)
    assert two.inverter is not None and two.inverter.levels is None
    inv = r.inverter
    assert inv is not None and inv.levels is not None and inv.levels.kind == legs
    assert [x for x in r.limits if x.level is not guard.Level.ok] == []
    # Each of its parts checked where it stands, and its neutral point said.
    assert {x.topic for x in r.limits if x.stage == "inverter"} >= {"voltage", "temperature", "neutral point"}
    # Behind half the inductance, losing less in its switches and its filter: more of what the
    # cells give reaches the outlets, the bus's larger bank counted.
    assert inv.filter.henry == pytest.approx(two.inverter.filter.henry / 2, rel=1e-12)
    assert inv.p_loss < 0.9 * two.inverter.p_loss
    assert inv.stage.p_inverter == pytest.approx(inv.levels.p_switches, rel=1e-12)
    assert r.efficiency is not None and two.efficiency is not None and r.efficiency > two.efficiency
    # Its loss is in the balance: what the pack gives is the load and every stage's loss.
    assert inv.p_in == pytest.approx(kw + inv.levels.p_switches + inv.p_wound, rel=1e-12)


def test_the_bus_of_three_level_legs_is_built_for_their_neutral_current(asked) -> None:
    unit, kw, case = asked
    t_type = replace(unit, legs="t_type")
    assert capacitors.bus_capacitance(t_type) > capacitors.bus_capacitance(unit)
    # At the rated power and NEUTRAL_PF each half swings by NEUTRAL_SWING of itself, peak to peak.
    rated = replace(case, power_factor=capacitors.NEUTRAL_PF)
    r = system.run(t_type, unit.rated_va * capacitors.NEUTRAL_PF, rated)
    assert r.inverter is not None and r.inverter.levels is not None
    half = unit.boost.v_bus / 2
    assert r.inverter.levels.neutral.v_ripple == pytest.approx(capacitors.NEUTRAL_SWING * half, rel=0.02)
    # Under it, at the load asked, less.
    asked_run = system.run(t_type, kw, case)
    assert asked_run.inverter.levels.neutral.v_ripple < capacitors.NEUTRAL_SWING * half


def test_a_bus_too_small_for_the_neutral_current_is_said_to_be(asked) -> None:
    unit, kw, case = asked
    r = system.run(replace(unit, legs="t_type"), kw, case)
    stage = r.inverter.levels
    out: list[system.Limit] = []
    swung = replace(stage, neutral=replace(stage.neutral, v_ripple=0.3 * stage.op.v_dc / 2))
    system.steady.level_checks(swung, out)
    (said,) = [x for x in out if x.topic == "neutral point"]
    assert said.level is guard.Level.caution and "30% of the" in said.words and "a larger bus capacitance" in said.words


def test_a_t_type_with_a_part_inside_rated_for_half_the_bus(ws) -> None:
    # The home battery's bus is 700 V: a 650 V part stands half of it.
    unit, u = unit_of({"application": "home_battery"}, ws)
    kw, case = 1e3 * float(u["load"]["kw"]), system.Case(float(u["load"]["pf"]), 0.5, 25.0, 25.0)
    inner = replace(unit.inverter, device=ws.device("example-sic"))
    alone = system.run(replace(unit, legs="t_type"), kw, case)
    paired = system.run(replace(unit, legs="t_type", inner=inner), kw, case)
    assert [x for x in paired.limits if x.level is not guard.Level.ok] == []
    stages = paired.inverter.levels.stages
    assert [d.part_number for d, _, _ in stages] == [unit.inverter.device.part_number, inner.device.part_number]
    # The inner part stands half the bus; the outer the whole.
    assert stages[1][1].v_top == pytest.approx(stages[0][1].v_top / 2)
    assert paired.inverter.levels.p_switches < alone.inverter.levels.p_switches
    # An NPC has no inner part of its own: the one given is not used.
    npc = system.run(replace(unit, legs="npc", inner=inner), kw, case)
    assert [d.part_number for d, _, _ in npc.inverter.levels.stages] == [unit.inverter.device.part_number]


def test_heat_over_time_the_most_held_and_the_day_take_the_three_level_inverter(asked) -> None:
    unit, _kw, case = asked
    t_type = replace(unit, legs="t_type")
    most, limit = system.held(t_type, case)
    two_most, _ = system.held(unit, case)
    assert most >= 0.99 * two_most
    spells = system.over_time(t_type, case, steady=(most, limit))
    assert [s.p for s in spells] == sorted((s.p for s in spells), reverse=True)
    assert spells[-1].p == most
    tables, two_tables = system.day.tables(t_type, case), system.day.tables(unit, case)
    assert tables is not two_tables
    assert tables.inverter[-1] < two_tables.inverter[-1]


def test_the_three_level_unit_stands_beside_its_other_ways(ws, asked) -> None:
    unit, kw, case = asked
    t_type = replace(unit, legs="t_type")
    r = system.run(t_type, kw, case)
    points = inverter_beside(t_type, r, [unit.inverter])
    assert [(p["name"], p["taken"]) for p in points] == [
        ("T-type", True), ("T-type", False), ("T-type", False), ("two-level", False), ("NPC", False),
    ]  # fmt: skip
    as_built, _, _, two, npc = points
    assert as_built["loss"] == pytest.approx(r.inverter.p_loss, rel=1e-12)
    assert as_built["said"].startswith("The inverter as built: T-type legs")
    assert two["loss"] > as_built["loss"] and "against" in two["said"]
    assert npc["loss"] > as_built["loss"] and "on T-type legs" in npc["said"]
    assert three_level.KINDS["t_type"] in as_built["said"]


def test_the_answer_starts_the_motor_on_the_legs_the_unit_has(tmp_path) -> None:
    # Three-level legs have a filter of their own and a neutral point held while the motor runs up.
    from motionsim import page
    from motionsim.service import unit

    ws = page.Workspace(tmp_path)

    def start(legs: str) -> str:
        found = unit.answer({"inverter": {"legs": legs}}, ws)["interactions"]
        return next(i["said"] for i in found if i["id"] == "start")

    two, three = start("two"), start("t_type")
    assert "runs up" in two and "runs up" in three
    assert two != three
