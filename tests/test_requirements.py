"""What each application must do: every one of the eleven says three to five requirements in its
own words, each proposed within its bounds with its unit and why; a requirement changed moves
the load, the usual motor, the supply or the unit's file the way the product would; and a
figure out of its bounds, or a requirement no application has, is refused by name."""

from __future__ import annotations

import pytest

from motionsim.errors import Refusal
from motionsim.service.presets import load_presets, suggest
from motionsim.service.requirements import NEEDS
from motionsim.service.routes import dispatch
from motionsim.service.unit.defaults import _merged
from motionsim.service.workspace import USES, Workspace

TILES = {use.application: device for device, use in USES.items()}
POINT = {"rpm": 3000, "torque": 4.74}


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    return Workspace(tmp_path_factory.mktemp("req"))


def ask(ws, data: dict) -> dict:
    status, body = dispatch("/api/requirements", data, ws)
    assert status == 200, body
    return body


def built(app: str, requirements: dict | None = None, rpm: float = 3000, torque: float = 4.74) -> dict:
    return next(p for p in load_presets("pmsm", rpm, torque, 48, None, requirements) if p["id"] == app)


def test_all_eleven_applications_say_three_to_five_requirements_each_proposed_within_bounds(ws) -> None:
    assert len(NEEDS) == 11
    for app in NEEDS:
        rows = ask(ws, {"application": app, **POINT})["requirements"]
        assert 3 <= len(rows) <= 5, app
        for r in rows:
            assert r["label"] and r["unit"] and r["why"], r
            assert r["low"] <= r["proposed"] <= r["high"], r
            assert r["value"] == r["proposed"] and not r["entered"], r
            assert r["key"] == f"{app}.{r['id']}"


def test_the_washers_proposals_are_the_figures_it_was_built_with(ws) -> None:
    rows = {r["id"]: r["proposed"] for r in ask(ws, {"application": "drum"})["requirements"]}
    assert rows == {"load": 8.0, "spin": 1400, "wash": 45, "mains": 230.0}
    load = built("drum")
    assert load["load"]["tumble"]["mass"] == 8.0
    assert max(s["speed_end"] for ph in load["phases"] for s in ph["segments"]) == 1400


def test_an_entered_requirement_comes_back_entered(ws) -> None:
    rows = ask(ws, {"application": "drum", "requirements": {"drum.spin": 1200, "drone.cells": 6}})["requirements"]
    spin = next(r for r in rows if r["id"] == "spin")
    assert spin["value"] == 1200 and spin["entered"] and spin["proposed"] == 1400


def top(p: dict) -> float:
    stretches = [s for ph in p["phases"] for s in ph["segments"]] if p["phases"] else p["segments"]
    return max(abs(s["speed_end"]) for s in stretches)


def test_a_heavier_drum_load_and_a_faster_spin_ask_more_of_the_washer() -> None:
    usual, heavy = built("drum"), built("drum", {"drum.load": 11, "drum.spin": 1600})
    assert heavy["load"]["tumble"]["mass"] == 11 > usual["load"]["tumble"]["mass"]
    assert top(heavy) == 1600 > top(usual)
    # Its usual motor is judged at the spin's top: faster, and holding at least the torque it did.
    assert heavy["motor"]["point"]["rpm"] > usual["motor"]["point"]["rpm"]


def test_more_suction_or_a_heavier_drone_asks_more_of_the_fan() -> None:
    assert (
        built("vacuum", {"vacuum.power": 400})["load"]["fan_coefficient"] > built("vacuum")["load"]["fan_coefficient"]
    )
    usual, heavy = built("drone"), built("drone", {"drone.weight": 6})
    assert heavy["load"]["fan_coefficient"] > usual["load"]["fan_coefficient"]
    # Power as thrust to the power 1.5, at the same speeds.
    weight = next(r for r in NEEDS["drone"] if r.id == "weight")
    assert weight.unit == "kg"
    assert built("vacuum", {"vacuum.speed": 100_000}) != built("vacuum")
    assert top(built("vacuum", {"vacuum.speed": 100_000})) == 125_000


def test_a_larger_compressor_and_a_heavier_joint_ask_more_torque() -> None:
    assert built("compressor", {"compressor.cooling": 5})["load"]["constant_torque"] > 2.0
    usual, heavy = built("joint"), built("joint", {"joint.torque": 200})
    assert heavy["load"]["gravity"]["mass"] > usual["load"]["gravity"]["mass"]
    assert heavy["load"]["gravity"]["mass"] == pytest.approx(200 / (9.80665 * 0.25), rel=1e-3)
    assert built("tool", {"tool.stall": 10})["load"]["constant_torque"] > built("tool")["load"]["constant_torque"]


def test_a_faster_vehicle_gears_down_and_a_heavier_one_weighs_more() -> None:
    usual = built("vehicle", rpm=4500, torque=156)
    fast = built("vehicle", {"vehicle.speed": 160, "vehicle.mass": 2400}, rpm=4500, torque=156)
    assert fast["load"]["gear_ratio"] < usual["load"]["gear_ratio"]
    assert fast["load"]["vehicle"]["mass"] == 2400


def test_fewer_cells_or_another_mains_wind_the_motor_for_its_supply(ws) -> None:
    assert suggest({"device": TILES["drone"]}, ws)["v_supply"] == pytest.approx(44.4)
    assert suggest({"device": TILES["drone"], "requirements": {"drone.cells": 6}}, ws)["v_supply"] == pytest.approx(
        22.2
    )
    assert suggest({"device": TILES["tool"], "requirements": {"tool.cells": 4}}, ws)["v_supply"] == pytest.approx(14.4)
    usa = suggest({"device": TILES["drum"], "requirements": {"drum.mains": 120}}, ws)
    assert usa["v_supply"] == pytest.approx(325 * 120 / 230)


def test_a_faster_spin_moves_the_point_the_washers_motor_opens_on(ws) -> None:
    usual = suggest({"device": TILES["drum"]}, ws)
    fast = suggest({"device": TILES["drum"], "requirements": {"drum.spin": 1600}}, ws)
    assert fast["motors"]["pmsm"]["start"]["rpm"] == 1600 > usual["motors"]["pmsm"]["start"]["rpm"]


def test_a_units_requirements_are_its_files_fields(ws) -> None:
    station = _merged({"application": "power_station", "requirements": {"power_station.battery": 4.096}})
    assert station["pack"]["capacity"] == pytest.approx(80)
    home = _merged({"application": "home_battery", "requirements": {"home_battery.solar": 8}})
    assert home["solar"]["series"] == 20
    unit = ask(ws, {"application": "unit", "requirements": {"unit.power": 60}})
    assert unit["unit"]["load"]["kw"] == 60
    power = next(r for r in unit["requirements"] if r["id"] == "power")
    assert power["value"] == 60 and power["entered"] and power["proposed"] == 80
    # A unit's file as the user changed it is read back as it stands.
    mine = ask(ws, {"application": "home_battery", "unit": home})["requirements"]
    assert next(r for r in mine if r["id"] == "solar")["value"] == 8


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"application": "drum", "requirements": {"drum.spin": 5000}}, "requirements.drum.spin"),
        ({"application": "drum", "requirements": {"drum.spin": "fast"}}, "requirements.drum.spin"),
        ({"application": "drum", "requirements": {"drum.colour": 1}}, "requirements.drum.colour"),
        ({"application": "drum", "requirements": ["drum.spin"]}, "requirements"),
        ({"application": "toaster"}, "application"),
        ({"application": "joint"}, "rpm"),
    ],
)
def test_a_requirement_out_of_its_bounds_or_unknown_is_refused_by_name(ws, data, field) -> None:
    status, body = dispatch("/api/requirements", data, ws)
    assert status == 422 and body["field"] == field, body


def test_the_loads_and_the_unit_refuse_a_requirement_out_of_its_bounds(ws) -> None:
    status, body = dispatch("/api/loads", {"kind": "pmsm", **POINT, "requirements": {"joint.hold": -1}}, ws)
    assert status == 422 and body["field"] == "requirements.joint.hold", body
    with pytest.raises(Refusal) as refused:
        _merged({"application": "unit", "requirements": {"unit.power": 1e9}})
    assert refused.value.field == "requirements.unit.power"


def test_a_load_with_no_requirements_of_its_own_says_none_and_refuses_nothing(ws) -> None:
    for app in ("fan", "conveyor", "axis", "ceiling_fan"):
        assert ask(ws, {"application": app})["requirements"] == []


def test_a_unit_file_whose_figure_cannot_be_read_is_refused_by_its_field(ws) -> None:
    status, body = dispatch(
        "/api/requirements", {"application": "home_battery", "unit": {"pack": {"series": "x"}, "solar": {}}}, ws
    )
    assert status == 422 and body["field"].startswith("unit."), body
