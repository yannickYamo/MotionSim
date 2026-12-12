"""A unit whose bus stage is taken as a dual active bridge or a CLLC, and whose chargers' isolated
stage as a CLLC: each solved by the engine with its own parts and checks, its loss in the unit's
balance, its control through time and its C replayed to the last bit."""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from motionsim import guard, page
from motionsim.control import unit_bridges as ub
from motionsim.control.codegen import bridge_loops as cg
from motionsim.control.codegen.replay import compiler
from motionsim.power import system
from motionsim.power.system import beside_dcdc, charging, day, spells
from motionsim.service.unit.answer import worst_duty
from motionsim.service.unit.defaults import starting_unit
from motionsim.service.unit.model import unit_of

NAMES = {"dab": "dual active bridge", "cllc": "CLLC"}


@pytest.fixture(scope="module")
def usual():
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    unit, u = unit_of(starting_unit("unit"), ws)
    kw, pf, air, *_ = worst_duty(u)
    return unit, u, kw, system.Case(pf, 0.5, 25.0, air)


def _as(unit: system.Unit, kind: str) -> system.Unit:
    assert unit.boost is not None
    return replace(unit, boost=replace(unit.boost, kind=kind))


def test_a_unit_is_made_as_before_unless_another_way_is_taken(usual) -> None:
    unit, *_ = usual
    assert unit.boost.kind == "boost" and unit.boost.bridges is None and not unit.boost.bridged
    assert unit.chargers.kind == "dab" and unit.chargers.f_sw is None


@pytest.mark.parametrize("kind", ["dab", "cllc"])
def test_the_usual_unit_with_its_bus_stage_made_of_bridges_passes_with_nothing_to_act_on(usual, kind) -> None:
    unit, _, kw, case = usual
    made = _as(unit, kind)
    r = system.run(made, kw, case)
    assert [(x.stage, x.words) for x in r.limits if x.level is not guard.Level.ok] == []
    # Two bridges alike, each solved by the engine: the stage's loss is theirs, and the pack gives it.
    count = beside_dcdc.bridges_of(made)
    assert r.boost is not None and r.boost.phases == count == 2 and r.boost.topology == kind
    each = r.boost.p_switches + r.boost.p_wound
    assert r.boost.p_in - r.boost.power == pytest.approx(count * each, rel=1e-9)
    assert 0 < count * each < 0.02 * r.boost.power and r.p_pack > r.boost.p_in
    assert {"boost", "inverter", "12 V supply"} <= set(r.capacitors)
    # The chart shows it as taken, beside the boost and the other way of bridges.
    points = system.bus_stage_beside(made, r)
    assert [p["name"] for p in points] == [NAMES[kind], "boost", NAMES["cllc" if kind == "dab" else "dab"]]
    assert [p["taken"] for p in points] == [True, False, False]
    assert points[0]["loss"] == pytest.approx(count * each, rel=1e-9) and points[0]["said"].startswith("As built")


@pytest.mark.parametrize("kind", ["dab", "cllc"])
def test_its_day_and_its_spells_are_worked_with_the_stage_it_has(usual, kind) -> None:
    unit, _, kw, case = usual
    made = _as(unit, kind)
    tables = day.tables(made, case)
    assert tables.ac_most > 0.9 * unit.rated_va * case.power_factor
    held = spells.over_time(made, case, spells=(60.0, 3600.0))
    assert held[0].p >= held[1].p > kw


@pytest.mark.parametrize("kind", ["dab", "cllc"])
def test_the_bus_stage_holds_its_bus_through_a_full_load_step_from_a_nearly_empty_cold_pack(usual, kind) -> None:
    unit, u, *_ = usual
    full = 1e3 * float(u["load"]["kw"])
    _, run = ub.bus_run(_as(unit, kind), full, float(u.get("cells_cold") or 0))
    assert not run.collapsed and not run.limited.any()
    assert run.dip < 0.05 and run.v_max < 1.01 * run.v_ref
    assert run.settle is not None and run.settle < 0.01
    assert full / unit.pack.ocv(0.1) < run.i_final < run.i_peak < 1.2 * run.i_final


def test_a_boost_is_not_run_as_bridges(usual) -> None:
    unit, *_ = usual
    with pytest.raises(Exception, match="boost"):
        ub.bus_run(unit, 1e3)


def test_taken_is_the_part_and_the_number_the_beside_search_finds(usual) -> None:
    unit, _, kw, case = usual
    r = system.run(unit, kw, case)
    # The chart's bridges are at the stage's own frequency, as they are taken.
    taken = beside_dcdc.taken(unit, r, "dab", (unit.boost.part,), f_sw=unit.boost.part.f_sw)
    point = next(p for p in system.bus_stage_beside(unit, r) if p["name"] == NAMES["dab"])
    assert taken is not None and taken.kind == "dab" and taken.bridges == point["bridges"]
    assert taken.part.f_sw == point["f_sw"] and taken.part.device is unit.boost.part.device
    same = beside_dcdc.taken(unit, r, "dab", (unit.boost.part,), f_sw=unit.boost.part.f_sw)
    assert same is not None and same.bridges == beside_dcdc.bridges_of(_as(unit, "dab"))


@pytest.mark.parametrize("kind", ["dab", "cllc"])
def test_a_charger_made_either_way_charges_at_its_current_and_then_at_its_voltage(usual, kind) -> None:
    unit, _, _, case = usual
    made = replace(unit, chargers=replace(unit.chargers, kind=kind))
    found = charging.charge_ac(made, 25.0, case.t_air)
    assert found is not None and found.bridge is not None and found.bridge.topology == kind
    assert [x.words for x in found.limits if x.level is not guard.Level.ok] == []
    points = system.chargers_beside(made, found, case.t_air)
    assert points[0]["name"] == NAMES[kind] and points[0]["taken"] and not any(p["taken"] for p in points[1:])
    g, start = ub.charger_run(made)
    assert start.limited.any() and start.i_final == pytest.approx(g.i_give, rel=1e-6)
    assert start.v_max < g.v_ref and start.i_settle is not None and start.i_settle < 0.01
    _, near = ub.charger_run(made, near_full=True)
    assert near.v_out[-1] == pytest.approx(g.v_ref, rel=1e-6) and near.i_final < g.i_give


def test_the_12_v_supply_holds_its_side_through_a_step_of_its_load(usual) -> None:
    unit, *_ = usual
    g, run = ub.aux_run(unit)
    assert g.v_ref == system.TWELVE and not run.collapsed and not run.limited.any()
    assert run.dip < 0.05 and run.settle is not None and run.settle < 0.01
    assert run.i_final == pytest.approx(unit.aux.watts / g.v_ref, rel=1e-6)


@pytest.mark.skipif(compiler() is None, reason="no C compiler")
def test_the_c_of_every_stage_made_of_bridges_steps_as_its_run_to_the_last_bit(usual) -> None:
    unit, u, *_ = usual
    files: dict[str, str] = {}
    for kind in ("dab", "cllc"):
        g, run = ub.bus_run(_as(unit, kind), 1e3 * float(u["load"]["kw"]), record=4000)
        files |= cg.files(f"bus_{kind}", g, run.recorded, ["the bus stage"])
        made = replace(unit, chargers=replace(unit.chargers, kind=kind))
        g, run = ub.charger_run(made, record=4000)
        files |= cg.files(f"charger_{kind}", g, run.recorded, ["a charger"])
    g, run = ub.aux_run(unit, record=4000)
    files |= cg.files("aux_dab", g, run.recorded, ["the 12 V supply"])
    done = cg.replay(files)
    assert done["passed"], done["said"]
    assert set(done["controllers"]) == set(cg.STAGES)
    for found in done["controllers"].values():
        assert found["double"]["worst"] <= 1e-9 and found["float"]["worst"] <= 1e-3


@pytest.mark.parametrize(("kind", "n"), [("dab", 2), ("cllc", 2), ("dab", 4)])
def test_the_bus_stage_row_counts_every_bridge_as_its_chart_does(kind: str, n: int) -> None:
    # The run gives one bridge's switches and wound parts; the row is all of them.
    from motionsim.service import unit

    ws = page.Workspace(Path(tempfile.mkdtemp()))
    asked = {"boost": {"kind": kind, "bridges": n}}
    row = next(s for s in unit.answer(asked, ws)["stages"] if s["id"] == "boost")
    taken = next(p for p in unit.beside(asked, ws)["boost"] if p["taken"])
    assert row["loss"] == pytest.approx(taken["loss"], rel=0.01)
    assert {p["name"]: p["count"] for p in row["passives"]}["transformer"] == n
    assert row["said"].startswith(f"{n} × ")


def test_a_charger_that_does_not_hold_leaves_the_other_stages_and_their_c(monkeypatch) -> None:
    from motionsim.engine.point import ThermalRunaway
    from motionsim.service import unit
    from motionsim.service.unit import timeline

    def runs_away(*_a, **_k):
        raise ThermalRunaway("it runs away")

    monkeypatch.setattr(timeline.unit_bridges, "charger_run", runs_away)
    ws = page.Workspace(Path(tempfile.mkdtemp()))
    ran = unit.control({}, ws)
    assert ran["charger"] == {"refused": "it runs away"} and "figures" in ran["aux"] and "boost" in ran
    files = timeline.export_c({}, ws)
    assert "it runs away" in files["charger_dab/NOT_MADE.txt"]
    assert not any(n.startswith("charger_dab/") and n.endswith(".c") for n in files)
    assert any(n.startswith("aux_dab/") for n in files) and any(n.startswith("charger_pfc/") for n in files)


def test_the_charger_s_front_end_c_is_tuned_for_the_bank_it_is_built_with(usual) -> None:
    from motionsim.service.unit import charger_c

    unit = usual[0]
    found = charging.charge_ac(unit, charger_c.CELLS, system.capacitors.T_BUILT)
    assert found is not None
    built = sum(float(b.figures["farad"]) for b in found.capacitors)
    _, _, capacitance = charger_c._tuned(unit, unit.chargers)
    assert capacitance == pytest.approx(built)
