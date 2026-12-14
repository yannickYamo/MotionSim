"""A unit's sources judged apart from its answer: every kind of cell and every module is a
whole set of figures the model reads, the usual units pass on theirs with nothing to put right,
and a kind put in the place of another is judged with the same counts."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
import pytest

from motionsim import page
from motionsim.errors import Refusal
from motionsim.pack import CHEMISTRIES, SOC
from motionsim.service import routes
from motionsim.service.unit import sources
from motionsim.service.unit.defaults import APPLICATIONS
from motionsim.service.unit.kinds import CELLS, MODULES, kinds
from motionsim.solar.modules import DATASHEETS, NAMED_W, example


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.mark.parametrize("key", sorted(CHEMISTRIES))
def test_each_kind_of_cell_is_a_whole_curve_inside_its_limits(key: str) -> None:
    c = CHEMISTRIES[key]
    assert len(c.ocv) == len(SOC) and np.all(np.diff(c.ocv) > 0)
    assert c.v_cut <= c.ocv[0] < c.v_nominal < c.v_full < c.v_over
    assert c.r_ah > 0 and c.cycles >= 1000 and c.t_freeze < c.t_full_charge


def test_the_kinds_asked_for_are_there_under_generic_names() -> None:
    assert {"lfp", "nmc", "nca", "lto", "na-ion"} <= set(CHEMISTRIES)
    assert set(CELLS) == set(CHEMISTRIES) and set(MODULES) == set(DATASHEETS) == set(NAMED_W)
    assert len(DATASHEETS) >= 8
    listed = kinds()
    assert [c["id"] for c in listed["cells"]] == list(CELLS) and [m["id"] for m in listed["modules"]] == list(MODULES)
    assert all(c["v"] == CHEMISTRIES[c["id"]].v_nominal for c in listed["cells"])
    assert all(m["w"] == NAMED_W[m["id"]] and m["v_oc"] == DATASHEETS[m["id"]].v_oc for m in listed["modules"])


def test_the_page_s_setup_holds_the_kinds(ws) -> None:
    from motionsim.service import presets

    assert presets.setup(ws)["unit_kinds"] == kinds()


@pytest.mark.parametrize("key", sorted(DATASHEETS))
def test_each_module_is_fitted_through_its_own_figures(key: str) -> None:
    sheet, module = DATASHEETS[key], example(key)
    v, _, p = module.mpp()
    assert p == pytest.approx(sheet.p_max, rel=5e-3) and v == pytest.approx(sheet.v_mp, rel=1e-2)
    assert NAMED_W[key] == pytest.approx(sheet.p_max, rel=0.01)
    assert sheet.beta_voc < 0 and sheet.gamma_pmax < 0 < sheet.alpha_isc


@pytest.mark.parametrize("application", sorted(APPLICATIONS))
def test_the_usual_units_pass_on_their_own_sources(application: str, ws) -> None:
    found = sources({"application": application}, ws)
    assert found["pack"]["level"] == "ok", found["pack"]["checks"]
    assert all(x["level"] == "ok" for x in found["pack"]["checks"])
    usual = APPLICATIONS[application]
    if usual.get("solar"):
        assert found["solar"]["level"] == "ok", found["solar"]["checks"]
        assert found["solar"]["figures"]["modules"] == usual["solar"]["series"] * usual["solar"]["strings"]
    else:
        assert found["solar"] is None


def test_each_kind_is_judged_in_the_pack_s_place_with_the_same_cells(ws) -> None:
    found = sources({"application": "home_battery"}, ws)
    by = {o["id"]: o for o in found["pack"]["options"]}
    assert set(by) == set(CHEMISTRIES)
    for key, option in by.items():
        assert option["v"] == pytest.approx(64 * CHEMISTRIES[key].v_nominal)
    assert by["lfp"]["kwh"] == pytest.approx(found["pack"]["figures"]["kwh"])
    assert by["lto"]["kwh"] < by["lfp"]["kwh"] < by["nmc"]["kwh"]


def test_a_kind_of_cell_taken_changes_the_pack_s_figures_and_its_checks(ws) -> None:
    home = sources({"application": "home_battery"}, ws)["pack"]
    titanate = sources({"application": "home_battery", "pack": {"chemistry": "lto"}}, ws)["pack"]
    assert titanate["figures"]["v_nominal"] == pytest.approx(64 * 2.3)
    assert titanate["figures"]["v_nominal"] < home["figures"]["v_nominal"]
    assert titanate["figures"]["cycles"] > home["figures"]["cycles"]
    cold = {x["topic"]: x["message"] for x in titanate["checks"]}
    assert "take no charge" in {x["topic"]: x["message"] for x in home["checks"]}["charging"]
    assert "take no charge" not in cold["charging"]


def test_a_pack_that_stands_above_its_boost_s_bus_is_ruled_out_with_the_most_cells_that_fit(ws) -> None:
    found = sources({"application": "home_battery", "pack": {"series": 200}}, ws)["pack"]
    assert found["level"] == "fail"
    assert found["checks"][0]["topic"] == "bus" and "191 at most" in found["checks"][0]["message"]


def test_each_module_is_judged_in_the_string_s_place(ws) -> None:
    found = sources({"application": "home_battery"}, ws)["solar"]
    by = {o["id"]: o for o in found["options"]}
    assert set(by) == set(DATASHEETS)
    assert by["roof_400"]["level"] == "ok" and by["roof_400"]["kw"] == pytest.approx(6.0)
    # Fifteen thin-film modules in series stand far above the stage's switches: said, with the fix.
    assert by["thin_film_450"]["level"] == "fail" and "fewer modules in series" in by["thin_film_450"]["why"]


def test_a_module_taken_with_a_string_that_suits_it_passes(ws) -> None:
    asked = {"application": "home_battery", "solar": {"module": "thin_film_450", "series": 2, "strings": 6}}
    found = sources(asked, ws)["solar"]
    assert found["level"] == "ok", found["checks"]
    assert found["figures"]["kw"] == pytest.approx(12 * 0.4495, rel=1e-2)


def test_a_kind_the_engine_has_not_is_refused_at_its_box(ws) -> None:
    with pytest.raises(Refusal) as refused:
        sources({"pack": {"chemistry": "lead"}}, ws)
    assert refused.value.field == "pack.chemistry"


def test_the_route_answers_and_the_answer_reads_the_kind_s_own_cycle_life(ws) -> None:
    status, body = routes.dispatch("/api/unit/sources", {"application": "power_station"}, ws)
    assert status == 200 and body["solar"]["figures"]["modules"] == 4
    assert CHEMISTRIES["lfp"].cycles == 6000.0


def test_the_pages_fixture_holds_the_kinds_as_served() -> None:
    fixture = Path(__file__).parent.parent / "web" / "tests" / "fixtures" / "setup.json"
    assert json.loads(fixture.read_text())["unit_kinds"] == kinds()
