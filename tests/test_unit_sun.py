"""A unit with the sun: the three solar applications pass on made-up parts with nothing to put
right, a day's energy adds up, the grid side is judged, and its controllers replay as C."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from motionsim import pack as packs
from motionsim import page
from motionsim.control.codegen.replay import compiler
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.power.system import spells
from motionsim.service import unit

SOLAR = ("home_battery", "string_inverter", "power_station")


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


class _Answers(dict):
    """Each application's answer, worked out when first asked."""

    def __init__(self, ws) -> None:
        super().__init__()
        self.ws = ws

    def __missing__(self, app: str) -> dict:
        self[app] = unit.answer({"application": app}, self.ws)
        return self[app]


@pytest.fixture(scope="module")
def answers(ws):
    return _Answers(ws)


@pytest.mark.parametrize("app", SOLAR)
def test_a_solar_application_passes_on_made_up_parts_with_nothing_to_put_right(answers, app) -> None:
    a = answers[app]
    assert a["outcome"] == "passes"
    assert {s["id"]: s["level"] for s in a["stages"]}["solar"] == "ok"
    assert [s["level"] for s in a["stages"]] == ["ok"] * len(a["stages"])
    assert [x["level"] for x in a["interactions"]] == ["ok"] * len(a["interactions"])
    assert [c["level"] for c in a["cases"]] == ["ok", "ok"]
    assert a["sun"]["limits"] == []
    for s in a["stages"]:
        assert all(c["level"] == "ok" for c in s["checks"]), s["id"]


@pytest.mark.parametrize("app", SOLAR)
def test_a_days_energy_adds_up(answers, app) -> None:
    d = answers[app]["sun"]["day"]
    # What comes in over the day is what goes out, to within what the pack holds: its whole
    # capacity bounds the difference.
    u = answers[app]["unit"]
    kwh = u["pack"]["series"] * 3.2 * u["pack"]["capacity"] / 1e3
    came, went = d["sun_kwh"] + d["imported_kwh"], d["load_kwh"] + d["exported_kwh"] + d["lost_kwh"]
    assert abs(came - went) <= kwh
    assert d["self_sufficiency"] == pytest.approx(1 - d["imported_kwh"] / d["load_kwh"], abs=1e-6)
    assert 0 < d["lost_kwh"] < 0.4 * d["sun_kwh"]
    assert len(d["traces"]["hours"]) == len(d["traces"]["pv"]) <= 100
    assert max(d["traces"]["pv"]) > 0 and d["traces"]["pv"][0] == 0  # dark at midnight, lit at noon


def test_on_the_grid_the_current_and_the_switch_to_backup_are_judged(answers) -> None:
    found = {x["id"]: x for x in answers["home_battery"]["interactions"]}
    assert {"backup", "grid_current", "switch_over"} <= set(found)
    assert 0 < found["grid_current"]["figure"]["total"] < 0.05
    assert 0.005 < found["switch_over"]["figure"]["switch_over"] < 0.03
    assert "not a certification" in found["grid_current"]["said"]
    # With no grid there is nothing to give a current to and nothing to switch over from.
    off = {x["id"] for x in answers["power_station"]["interactions"]}
    assert not off & {"backup", "grid_current", "switch_over"}
    assert answers["power_station"]["sun"]["day"]["exported_kwh"] == 0


def test_the_year_gives_the_batterys_cycles_and_the_years_they_last(answers) -> None:
    life = answers["home_battery"]["sun"]["life"]
    assert 100 < life["cycles"] < 365 and life["years"] == pytest.approx(life["cycle_life"] / life["cycles"])


def test_an_evening_the_pack_cannot_carry_does_not_pass(ws) -> None:
    a = unit.answer({"application": "home_battery", "grid": {"backup_kw": 4.5, "outage_hours": 6}}, ws)
    found = {x["id"]: x for x in a["interactions"]}
    assert found["backup"]["level"] == "fail" and "stop at" in found["backup"]["said"]
    assert a["outcome"] == "does not pass"


def test_a_unit_without_an_array_says_nothing_of_the_sun(ws) -> None:
    a = unit.answer({"application": "home_battery", "solar": None, "home": None, "grid": None}, ws)
    assert "sun" not in a and "solar" not in {s["id"] for s in a["stages"]}


def test_each_application_opens_with_its_own_unit_and_an_unknown_one_is_refused(ws) -> None:
    assert unit.usual({"application": "string_inverter"}, ws)["unit"]["output"]["rated_kva"] == 10
    assert "solar" not in unit.usual({}, ws)["unit"]
    with pytest.raises(Refusal, match="application"):
        unit.usual({"application": "toaster"}, ws)
    with pytest.raises(Refusal, match="modules"):
        unit.answer({"application": "home_battery", "solar": {"module": "other"}}, ws)


def test_a_load_whose_boost_runs_away_is_not_held_for_a_spell(ws) -> None:
    station = unit.unit_of({"application": "power_station"}, ws)[0]
    hot = system.Case(1.0, packs.LOW, 0.0, 40.0)
    r = system.run(station, 4500.0, hot)
    assert r.first is not None and "run away" in r.first.words and r.boost is None
    stopped = spells._spell(station, system.run(station, 1500.0, hot), r, 10.0, 300.0)
    assert stopped is not None and stopped.stage == "boost"


@pytest.mark.skipif(compiler() is None, reason="no C compiler")
def test_the_grid_sides_controllers_are_exported_and_replay_as_the_simulation(ws) -> None:
    made = unit.bundle({"application": "home_battery"}, ws)
    folders = {name.split("/")[0] for name in made["files"]}
    assert folders == {"bus_boost", "forming", "pll_three", "following_three", "link", "mppt_po"}
    assert made["replay"]["passed"] and set(made["replay"]["controllers"]) == folders
    # The power unit has no grid: its boost, its inverter, its 12 V supply and its chargers' two stages.
    usual = unit.bundle({}, ws)
    stages = {"bus_boost", "forming", "aux_dab", "charger_pfc", "charger_dab"}
    assert {n.split("/")[0] for n in usual["files"]} == stages
    assert usual["replay"]["passed"] and set(usual["replay"]["controllers"]) == stages
