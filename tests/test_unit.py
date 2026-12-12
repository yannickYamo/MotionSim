"""A battery power unit as a whole: the usual one passes with nothing to put right, and each of
the places its stages meet fails where it should, said once, with what to do."""

from __future__ import annotations

import json
import tempfile
import zipfile
from pathlib import Path

import pytest

from motionsim import cli, page
from motionsim.control.codegen.replay import compiler
from motionsim.errors import Refusal
from motionsim.service import routes, unit


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def usual(ws):
    return unit.answer({}, ws)


def test_the_usual_unit_passes_with_nothing_to_put_right(usual) -> None:
    assert usual["outcome"] == "passes" and usual["level"] == "ok"
    assert [x["level"] for x in usual["interactions"]] == ["ok"] * 9
    assert {s["id"] for s in usual["stages"]} == {"pack", "boost", "inverter", "aux", "charger", "supplies"}
    assert all(s["level"] == "ok" for s in usual["stages"]), [s["checks"] for s in usual["stages"]]
    # What it meets first is said beyond what it is asked, with the load it is met at.
    assert usual["first"]["past"] > 1e3 * usual["figures"]["rated_kw"]


def test_its_run_time_is_the_pack_s_energy_over_what_the_load_draws_from_it(ws, usual) -> None:
    built, _ = unit.unit_of({}, ws)
    half = next(c for c in usual["cases"] if c["name"].startswith("half"))
    assert usual["figures"]["hours"] == pytest.approx(built.pack.energy / half["p_pack"] / 3600)
    # What the pack gives at its terminals is the load, the unit's own needs and every stage's loss.
    lost = sum(s["loss"] for s in usual["stages"] if s["id"] in ("boost", "inverter", "aux", "supplies"))
    assert built.aux is not None
    assert half["p_pack"] == pytest.approx(80e3 + built.aux.watts + lost, rel=1e-9)


def test_without_a_boost_400_v_is_not_made_and_that_is_said_once(ws) -> None:
    a = unit.answer({"boost": None}, ws)
    assert a["outcome"] == "does not pass"
    bus = [x for x in a["interactions"] if "boost stage" in x["said"]]
    assert len(bus) == 1 and bus[0]["level"] == "fail"
    assert {x["id"] for x in a["interactions"] if x["level"] == "undecided"} == {"back", "start", "heat", "unbalance"}
    assert a["first"]["stage"] == "battery"
    # 400 V line to line peaks at 400·√2 = 566 V: the bus needs at least that, and a little for drops.
    needs = float(a["first"]["words"].split("400 V needs ")[1].split(" V")[0])
    assert 566 <= needs <= 1.03 * 566


def test_without_a_boost_230_v_is_made_by_the_pack_alone(ws) -> None:
    a = unit.answer(
        {"boost": None, "output": {"v_ll": 230, "rated_kva": 80}, "load": {"kw": 64, "motor_kw": 10, "unbalance": 0}},
        ws,
    )
    assert a["outcome"] == "passes"
    assert any("pack alone" in x["said"] for x in a["interactions"])


def test_power_coming_back_into_frozen_cells_stops_the_unit_without_a_resistor(ws) -> None:
    a = unit.answer({"pack": {"absorber": "none"}}, ws)
    (back,) = [x for x in a["interactions"] if x["id"] == "back"]
    assert back["level"] == "fail" and "takes none" in back["said"] and "resistor" in back["said"]


def test_a_motor_too_large_for_the_inverter_does_not_start(ws) -> None:
    a = unit.answer({"load": {"motor_kw": 110}}, ws)
    (start,) = [x for x in a["interactions"] if x["id"] == "start"]
    assert start["level"] == "fail" and "does not start" in start["said"]


def test_a_figure_out_of_reach_is_refused_at_its_field(ws) -> None:
    with pytest.raises(Refusal) as refused:
        unit.unit_of({"pack": {"series": 1}}, ws)
    assert refused.value.field == "pack.series"
    with pytest.raises(Refusal) as refused:
        unit.unit_of({"pack": {"chemistry": "lead"}}, ws)
    assert refused.value.field == "pack.chemistry"


def test_the_page_asks_at_its_routes(ws) -> None:
    for route in ("/api/unit", "/api/unit/usual", "/api/unit/control", "/api/unit/export_c", "/api/unit/beside"):
        assert routes.known(route)
    assert routes.run("/api/unit/usual", {}, ws)["unit"]["output"]["v_ll"] == 400
    ran = routes.run("/api/unit/control", {}, ws)
    assert ran["boost"]["figures"]["v_min"] > 0.9 * 800 and ran["inverter"]["figures"]["started"]
    # Every stage is run through time on its own loops: the 12 V side held, a charger at its current.
    twelve, charger = ran["aux"]["figures"], ran["charger"]["figures"]
    assert twelve["dip"] < 0.05 and twelve["settle"] is not None and not twelve["collapsed"]
    assert charger["i_final"] > 0 and charger["i_settle"] is not None


def test_the_terminal_writes_runs_and_exports_a_unit(tmp_path, capsys) -> None:
    file = tmp_path / "unit.yaml"
    assert cli.main(["unit", "init", "-o", str(file)]) == 0
    assert cli.main(["unit", "run", str(file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out.split("\n", 1)[1])["outcome"] == "passes"
    file.write_text("boost: null\n")
    assert cli.main(["unit", "run", str(file)]) == 3
    zipped = tmp_path / "c.zip"
    assert cli.main(["unit", "export-c", "-o", str(zipped)]) == 0
    with zipfile.ZipFile(zipped) as z:
        assert "unit_c/forming/motionsim_forming.c" in z.namelist()


# --- Running while charging, heat over time, an unbalanced load ------------------------------


@pytest.fixture(scope="module")
def built(ws):
    from motionsim.service.unit import unit_of

    return unit_of({}, ws)[0]


def test_running_while_charging_takes_what_the_chargers_give_off_what_the_load_draws(built) -> None:
    from motionsim.power import system

    plug = system.plugged(built, 80e3, 0.8, 25.0, 40.0)
    ac = system.charge_ac(built, 25.0, 40.0)
    ran = system.run(built, 80e3, system.Case(0.8, 0.5, 25.0, 40.0))
    assert plug.p_into == pytest.approx(ac.p_pack, rel=1e-12)
    # One charge, from full to the last tenth, against what the pack loses net.
    assert plug.hours == pytest.approx(built.pack.energy / (ran.p_pack - ac.p_pack) / 3600, rel=1e-9)
    assert plug.hours > system.hours(built, ran)
    # At the load it runs without end, the pack gives what the chargers put in.
    at_edge = system.run(built, plug.endless, system.Case(0.8, 0.5, 25.0, 40.0))
    assert at_edge.p_pack == pytest.approx(ac.p_pack, rel=2e-3)


def test_each_spell_holds_no_more_than_a_shorter_one_and_an_hour_is_what_it_holds_for_good(built) -> None:
    from motionsim import pack as packs
    from motionsim.power import system

    case = system.Case(0.8, packs.LOW, 0.0, 50.0)
    steady = system.held(built, case)
    spells = system.over_time(built, case, steady=steady)
    watts = [s.p for s in spells]
    assert watts == sorted(watts, reverse=True)
    assert spells[-1].p == steady[0]
    # A short surge is held to what the pack's BMS gives, not to heat: 400 A from the sagged pack.
    assert spells[0].limit.stage == "battery" and spells[0].limit.topic == "current"
    surge = system.run(built, spells[0].p, case)
    assert surge.i_pack == pytest.approx(400.0, rel=1e-2)


def test_heatsinks_that_settle_at_once_hold_every_spell_to_the_steady_figure(built) -> None:
    from motionsim import pack as packs
    from motionsim.power import system

    case = system.Case(0.8, packs.LOW, 0.0, 50.0)
    steady = system.held(built, case)
    # The heatsinks' time constant far under every spell: they have settled before the shortest
    # ends, so only what is met at once can hold a spell above what the unit holds for good.
    spells = system.over_time(built, case, tau=0.01, steady=steady, spells=(600.0, 3600.0))
    assert [s.p for s in spells] == pytest.approx([steady[0]] * 2, rel=1e-2)


def test_the_heaviest_phase_heats_its_leg_over_a_heatsink_the_three_legs_share(built, ws) -> None:
    from motionsim.power import system
    from motionsim.service.unit import unit_of

    even = system.run(built, 60e3, system.Case(0.8, 0.5, 25.0, 40.0)).inverter.stage
    ub = [system.unbalanced(built, 60e3, 0.8, share, 40.0) for share in (0.0, 0.5, 1.0)]
    # Balanced, it is the inverter as it runs.
    assert ub[0].tj == pytest.approx(max(even.tj_switch_peak, even.tj_diode_peak), abs=0.2)
    assert ub[0].t_sink == pytest.approx(even.t_sink, abs=0.1)
    assert ub[0].tj < ub[1].tj < ub[2].tj
    # The heatsink takes the three legs' loss, which is less than three of the heaviest leg: it
    # warms less than it would under the heaviest phase's current in every leg.
    every = system.run(built, 2 * 60e3, system.Case(0.8, 0.5, 25.0, 40.0)).inverter.stage
    assert even.t_sink < ub[2].t_sink < every.t_sink
    # At 230 V an output carries 400/230 = 1.74 times the current it does at 400 V: twice the
    # average on one phase is past the part's rating, and the unit says so where the stages meet.
    low_v = unit_of({"boost": None, "output": {"v_ll": 230, "rated_kva": 80}}, ws)[0]
    assert system.unbalanced(low_v, 64e3, 0.8, 1.0, 40.0).limit is not None
    a = unit.answer({"boost": None, "output": {"v_ll": 230, "rated_kva": 80}, "load": {"kw": 64, "motor_kw": 10}}, ws)
    assert [x["id"] for x in a["interactions"] if x["level"] == "fail"] == ["unbalance"]


def test_a_caution_is_never_said_as_a_pass_and_the_assumptions_are_listed(ws, usual) -> None:
    # At 51 kW on a 60 kVA output at 230 V the heaviest phase's leg is 16 K under its rating.
    a = unit.answer({"boost": None, "output": {"v_ll": 230, "rated_kva": 60}, "load": {"kw": 51, "motor_kw": 10}}, ws)
    assert a["level"] == "caution" and a["outcome"] != "passes" and "caution" in a["outcome"]
    said = " ".join(usual["assumed"])
    for words in (
        "by their class figures",
        "thermal capacity",
        "5 minutes",
        "turn-off eased by the legs' own output capacitance",
    ):
        assert words in said
    told = unit.answer({"air": {"sink_minutes": 8}}, ws)
    assert not any("minutes" in x for x in told["assumed"])


def test_power_coming_back_reaches_the_cells_less_the_boost_s_loss(built) -> None:
    from motionsim.power import system

    r = system.run(built, -20e3, system.Case(1.0, 0.5, 25.0, 40.0))
    assert r.boost is not None and r.inverter is not None and r.p_pack < 0
    # What the bus has to give back is what the inverter and the 12 V supply leave of it; the
    # cells get that less the boost's own loss, never more than the bus had.
    p_bus = r.inverter.p_in + (r.aux.p_in if r.aux else 0.0)
    boost_loss = r.boost.p_in - abs(r.boost.power)
    assert boost_loss > 0
    assert -r.p_pack == pytest.approx(-p_bus - boost_loss, rel=1e-3)


def test_a_boost_that_runs_away_is_its_limit_not_a_crash(ws) -> None:
    from motionsim.power import system

    hot = unit.unit_of({"boost": {"rth_sink": 0.6}}, ws)[0]
    r = system.run(hot, 80e3, system.Case(0.8, 0.5, 25.0, 40.0))
    assert r.first is not None and (r.first.stage, r.first.topic) == ("boost", "temperature")
    assert unit.answer({"boost": {"rth_sink": 0.6}}, ws)["outcome"] == "does not pass"


def test_a_12_v_supply_that_runs_away_is_its_own_limit_and_not_the_boost_s(ws) -> None:
    from motionsim.power import system

    hot = unit.unit_of({"aux": {"rth_sink": 20.0}}, ws)[0]
    r = system.run(hot, 80e3, system.Case(0.8, 0.5, 25.0, 40.0))
    assert r.first is not None and (r.first.stage, r.first.topic) == (system.AUX, "temperature")
    assert "run away" in r.first.words and r.boost is None  # nothing behind it is worked out
    assert unit.answer({"aux": {"rth_sink": 20.0}}, ws)["outcome"] == "does not pass"


def test_running_without_end_is_never_claimed_past_what_the_unit_runs(ws) -> None:
    from motionsim.power import system

    small = unit.unit_of({"boost": None, "output": {"v_ll": 230, "rated_kva": 80}}, ws)[0]
    plug = system.plugged(small, 5e3, 0.8, 25.0, 40.0)
    assert plug is not None and plug.hours is None
    assert system.run(small, plug.endless, system.Case(0.8, 0.5, 25.0, 40.0)).first is None


def test_the_stage_that_holds_the_bus_stands_beside_itself_at_half_and_twice_its_frequency(usual, ws) -> None:
    boost = next(s for s in usual["stages"] if s["id"] == "boost")
    points = [p for p in unit.beside({}, ws)["boost"] if p["name"] == "boost"]
    taken = next(p for p in points if p["taken"])
    # The usual unit's boost switches at 50 kHz: beside it, 25 and 100 kHz, two switches and an
    # inductor a phase on two phases.
    assert sorted(p["f_sw"] for p in points) == [25e3, 50e3, 100e3] and {p["parts"] for p in points} == {6}
    # What switches twice as often loses more in its switches, with no more room in its inductors.
    by = {p["f_sw"]: p for p in points}
    assert by[25e3]["loss"] < by[50e3]["loss"] < by[100e3]["loss"]
    assert by[100e3]["volume"] <= by[50e3]["volume"] <= by[25e3]["volume"]
    # The point taken is the stage's own row, less its capacitors' loss.
    assert 0 <= boost["loss"] - taken["loss"] < 0.05 * boost["loss"]


def test_the_other_ways_are_asked_apart_from_the_answer_and_are_its_stages(ws) -> None:
    # The answer carries no chart: they are worked out on their own route, for the same case.
    a = unit.answer({}, ws)
    assert not any("beside" in s for s in a["stages"])
    found = routes.run("/api/unit/beside", {}, ws)
    assert set(found) == {"boost", "inverter", "charger"}
    rows = {s["id"]: s for s in a["stages"]}
    for stage in ("boost", "inverter", "charger"):
        taken = [p for p in found[stage] if p["taken"]]
        assert len(taken) == 1, stage
        # A charger's row is named by its front end's part; its point is its bridge's.
        assert stage == "charger" or taken[0]["part"] == rows[stage]["part"], stage
    # The boost and the inverter as built are the answer's own rows; the bus stage is also made
    # as a dual active bridge and a CLLC, the output on three levels, the charger as a CLLC.
    assert taken_loss(found["inverter"]) < rows["inverter"]["loss"]
    assert {"dual active bridge", "CLLC"} <= {p["name"] for p in found["boost"]}
    assert {"T-type", "NPC"} <= {p["name"] for p in found["inverter"]}
    assert "CLLC" in {p["name"] for p in found["charger"]}


def test_a_way_taken_from_the_chart_is_the_point_it_was_and_passes_or_says_its_fix(ws) -> None:
    found = unit.beside({}, ws)
    bridges = [p for p in found["boost"] if p.get("take") and p["kind"] != "boost"]
    assert {p["kind"] for p in bridges} == {"dab", "cllc"}
    for p in bridges:
        built = next(q for q in unit.beside(p["take"], ws)["boost"] if q["taken"])
        assert (built["kind"], built["bridges"]) == (p["kind"], p["bridges"])
        assert built["loss"] == pytest.approx(p["loss"], rel=1e-5)
        # On the usual unit, a motor start pulls a bus held by bridges below what the output
        # needs (D340): that alone fails it, and its bank is the fix.
        a = unit.answer(p["take"], ws)
        assert {x["id"] for x in a["interactions"] if x["level"] != "ok"} <= {"together"}
        assert all(s["level"] == "ok" for s in a["stages"])
    dab = next(p for p in bridges if p["kind"] == "dab")
    fix = unit.bank(dab["take"], ws)["fix"]
    assert unit.answer(dab["take"] | fix["take"], ws)["outcome"] == "passes"
    # The inverter's other legs, the same way; its C is the three-level output's.
    levels = [p for p in found["inverter"] if p.get("take") and p["kind"] != "two"]
    assert {p["kind"] for p in levels} == {"t_type", "npc"}
    for p in levels:
        built = next(q for q in unit.beside(p["take"], ws)["inverter"] if q["taken"])
        assert built["kind"] == p["kind"] and built["loss"] == pytest.approx(p["loss"], rel=1e-5)
        assert unit.answer(p["take"], ws)["outcome"] == "passes"
    if compiler() is not None:
        made = unit.bundle(levels[0]["take"], ws)
        assert "forming3" in made["replay"]["controllers"] and made["replay"]["passed"]
    # A charger's other ways are each taken by its kind and frequency.
    assert all(p.get("take", {}).get("chargers") for p in found["charger"] if not p["taken"])
    # Its C carries the stage as taken, replayed as the simulation.
    if compiler() is not None:
        made = unit.bundle(bridges[0]["take"], ws)
        assert f"bus_{bridges[0]['kind']}" in made["replay"]["controllers"] and made["replay"]["passed"]


def taken_loss(points: list[dict]) -> float:
    return next(p["loss"] for p in points if p["taken"])
