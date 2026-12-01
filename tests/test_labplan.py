"""The lab plan: the bench tests a verdict asks for, in the order a board is brought up,
each inside the part's ratings, and never a word that a test can be left out."""

from __future__ import annotations

import re

import pytest
from test_control_bench import started, workspace

from motionsim import labplan, page
from motionsim.service.workspace import EXAMPLES

FACTS = {"v_dc": 48.0, "f_sw": 20000.0, "i_peak": 40.0, "v_max": 100.0, "tj_max": 175.0, "point": "3000 rpm, 4 N·m"}


def candidate(level: str = "ok", checks=(), codes=(), assumptions=(), lead: str | None = None) -> dict:
    return {
        "name": "a part",
        "level": level,
        "margin": 80.0,
        "checks": list(checks),
        "gate": {"kind": "chosen"},
        "result": {
            "loss": 20.0,
            "switching": 5.0,
            "conduction": 15.0,
            "tj_peak": 95.0,
            "tj_range": (90.0, 104.0),
            "range_lead": lead,
            "t_case": 70.0,
            "codes": list(codes),
            "assumptions": list(assumptions),
        },
    }


def asked(key: str, ws, **conditions) -> dict:
    start = started(key, ws)
    body = {"motor": start["motor"], "conditions": {**start["conditions"], **conditions}, "device": key}
    status, plan = page.dispatch("/api/lab-plan", body, ws)
    assert status == 200, plan
    return plan


@pytest.mark.parametrize("key", list(EXAMPLES))
def test_every_made_up_part_gets_a_plan_inside_its_ratings(key) -> None:
    ws = workspace()
    plan = asked(key, ws)
    device = ws.device(key)
    ids = [t["id"] for t in plan["tests"]]
    # A bring-up: the power run is after every pulsed and unpowered test, and overshoot is always on it
    # where the board's loop inductance was not given.
    assert ids == [t for t in labplan.ORDER if t in ids] and "overshoot" in ids
    assert ids.index("temperature") == len([t for t in ids if t != "braking"]) - 1
    assert plan["most"] is None or plan["most"] in ids
    text = "\n".join(labplan.markdown(plan))
    # Nothing in a plan says a test is settled or can be skipped, except to say that it does not.
    assert "settled" not in text and text.count("skipped") == 1 and "does not say" in text
    for test in plan["tests"]:
        assert test["why"] and test["removes"] and test["points"] and test["instrument"] and test["then"]
        # Every test that heats or stresses the part has a figure to stop at.
        assert test["id"] == "dead_time" or any(re.search(r"\d", line) for line in test["stop"]), test["id"]
        for line in test["points"] + test["stop"]:
            for volts in re.findall(r"(\d+(?:\.\d+)?) V\b", line):
                assert float(volts) <= device.ratings.v_max, (test["id"], line)


def test_the_order_is_a_bring_ups_and_the_lead_names_what_the_verdict_leans_on_most() -> None:
    gate = {"level": "caution", "topic": "gate", "message": "the gate is lifted"}
    open_ = {"level": "undecided", "topic": "temperature", "message": "the loss is drawn beyond the data"}
    plan = labplan.plan(candidate("undecided", [gate, open_]), {}, FACTS)
    ids = [t["id"] for t in plan["tests"]]
    # The power run decides the verdict, and is still last: the pulsed tests make it safe to run.
    assert ids == ["dead_time", "overshoot", "gate", "temperature"]
    assert plan["most"] == "temperature" and "leans most on temperature at the design point" in plan["lead"]
    assert plan["tests"][-1]["rank"] == "decides the verdict" and plan["tests"][2]["rank"] == "design action"


def test_a_junction_with_no_margin_still_has_a_figure_to_stop_at() -> None:
    spent = candidate("undecided", [{"level": "undecided", "topic": "temperature", "message": "over at the top"}])
    spent["margin"] = -0.7
    hot = labplan.plan(spent, {}, FACTS)["tests"][-1]
    assert any("70 °C predicted" in line and "no margin" in line for line in hot["stop"])
    unknown = candidate()
    unknown["result"]["t_case"] = None
    cold = labplan.plan(unknown, {}, FACTS)["tests"][-1]
    assert any("125 °C" in line for line in cold["stop"]) and "not predicted" in cold["predicted"]


def test_a_link_near_the_rating_is_stopped_above_itself_and_under_the_rating() -> None:
    plan = labplan.plan(candidate(), {}, {**FACTS, "v_dc": 95.0})
    stop = next(t for t in plan["tests"] if t["id"] == "overshoot")["stop"][0]
    assert "97.5 V (98% of its rating)" in stop


def test_what_a_check_is_about_decides_its_test_and_nothing_else_is_blamed() -> None:
    trip = {"level": "caution", "topic": "trip", "message": "the back-EMF is above the supply"}
    rated = {"level": "caution", "topic": "current", "message": "peak above the rated current"}
    data = {"level": "undecided", "topic": "data", "message": "recovery charge left out"}
    dead = {"level": "caution", "topic": "dead time", "message": "a dead time of nought"}
    plan = labplan.plan(candidate("undecided", [trip, rated, data, dead]), {"t_dead": 0}, FACTS)
    by = {t["id"]: t for t in plan["tests"]}
    said = [line for t in plan["tests"] for line in t["removes"]]
    # A current above a rating is no measurement's to clear; a trip at speed is read on the link.
    assert rated["message"] not in said
    assert by["braking"]["removes"] == [trip["message"]] and any("trip at speed" in p for p in by["braking"]["points"])
    assert by["switching"]["removes"] == [data["message"]] and plan["most"] == "switching"
    assert dead["message"] in by["dead_time"]["removes"] and by["dead_time"]["rank"] == "design action"


def test_the_thermal_path_leads_only_a_range_worth_saying() -> None:
    note = {"code": "charge-estimate", "field": "switching loss", "text": "switching loss estimated"}
    mounting = "case-to-heatsink resistance computed for a generic package"
    plan = labplan.plan(candidate(codes=[note], assumptions=[mounting], lead="mounting"), {"l_loop": 2e-8}, FACTS)
    ids = [t["id"] for t in plan["tests"]]
    assert plan["most"] == "thermal_path" and ids.index("switching") < ids.index("thermal_path") < ids.index(
        "temperature"
    )
    assert "90 to 104 °C" in next(t for t in plan["tests"] if t["id"] == "thermal_path")["why"]
    # A range the verdict itself does not speak of leads nothing.
    narrow = candidate(codes=[note], assumptions=[mounting], lead="mounting")
    narrow["result"]["tj_range"] = (95.0, 98.0)
    assert labplan.plan(narrow, {"l_loop": 2e-8}, FACTS)["most"] != "thermal_path"
    # A loop inductance typed is not one measured: its test stays, to confirm the figure.
    given = next(t for t in plan["tests"] if t["id"] == "overshoot")
    assert given["rank"] == "confirms the rest" and "you gave" in given["why"] and "you gave" in given["removes"][0]
    left_open = next(t for t in labplan.plan(candidate(), {}, FACTS)["tests"] if t["id"] == "overshoot")
    assert left_open["rank"] == "estimated" and "not given" in left_open["removes"][0]


def test_devices_in_parallel_have_their_shares_read() -> None:
    plan = labplan.plan(candidate(), {"parallel": 2}, FACTS | {"parallel": 2})
    hot = next(t for t in plan["tests"] if t["id"] == "conduction")
    assert "2 devices share" in hot["removes"][0] and any("each device read on its own" in p for p in hot["points"])
    assert "conduction" not in [t["id"] for t in labplan.plan(candidate(), {}, FACTS)["tests"]]


def test_every_point_and_limit_of_a_test_is_inside_the_design_and_the_rating() -> None:
    plan = labplan.plan(candidate(codes=[{"code": "charge-estimate", "text": "estimated"}]), {}, FACTS)
    switching = next(t for t in plan["tests"] if t["id"] == "switching")
    assert switching["points"][0] == "link voltage in steps: 24 V, 36 V, 48 V"
    assert switching["points"][1] == "current at the second pulse in steps: 20 A, 30 A, 40 A"
    assert "90 V (90% of its rating)" in switching["stop"][0] and "never above 40 A" in switching["stop"][1]
    hot = next(t for t in plan["tests"] if t["id"] == "temperature")
    # Half the junction's 80 K of margin over the 70 °C case predicted.
    assert any("110 °C" in line for line in hot["stop"])
    assert any("turning shaft" in line for line in hot["hazards"])
    # Devices in parallel: the current is the switch's whole, and says so.
    shared = labplan.plan(candidate(codes=[{"code": "charge-estimate", "text": "e"}]), {}, {**FACTS, "parallel": 2})
    assert "through the 2 devices of the switch together" in shared["tests"][1]["points"][1]
    # The on-state test is pulsed: the peak is never held as direct current.
    hot_on = labplan.plan(candidate(codes=[{"code": "single-temperature", "text": "one"}]), {}, FACTS)
    assert "never held as direct current" in next(t for t in hot_on["tests"] if t["id"] == "conduction")["points"][0]


def test_with_nothing_flagged_no_test_is_named_above_the_others() -> None:
    plan = labplan.plan(candidate(), {}, FACTS)
    assert plan["most"] is None and "flags none of them above the others" in plan["lead"]


def test_a_part_ruled_out_has_nothing_to_take_to_the_bench() -> None:
    plan = labplan.plan(candidate("fail"), {}, FACTS)
    assert plan["tests"] == [] and "ruled out" in plan["lead"]
    assert labplan.plan({"name": "x", "level": "fail", "result": None}, {}, {})["tests"] == []


def test_a_motions_braking_caution_asks_for_the_link_through_braking() -> None:
    motion = {"checks": [{"level": "caution", "topic": "braking", "message": "the link rises to 61 V"}]}
    plan = labplan.plan(candidate(), {}, FACTS, motion)
    braking = plan["tests"][-1]
    assert braking["id"] == "braking" and braking["removes"] == ["the link rises to 61 V"]
    assert "design action" in braking["why"]
    assert "braking" not in [t["id"] for t in labplan.plan(candidate(), {}, FACTS)["tests"]]


def test_a_figure_the_user_gave_keeps_its_test_and_a_design_change_clears_its_own() -> None:
    ws = workspace()
    # Resistors typed by the user, the turn-off one large: no clamp is added to a drive of theirs.
    drive = {"v_drive": 10, "rg_on": 5, "rg_off": 47}
    open_ = asked("example-mosfet", ws, **drive)
    given = {t["id"]: t for t in asked("example-mosfet", ws, **drive, t_dead=2e-7, v_drive_off=-4)["tests"]}
    # A dead time typed is still to be read on the board; a gate held off below nought passes its check.
    assert given["dead_time"]["rank"] == "confirms the rest"
    assert open_["most"] == "gate" and "gate" not in given


def test_a_request_with_a_part_missing_is_refused_in_words() -> None:
    status, body = page.dispatch("/api/lab-plan", {}, workspace())
    assert status == 422 and body["field"] == "motor"


def test_a_subject_checked_at_the_point_and_over_the_motion_is_one_line_the_graver() -> None:
    at_point = {"level": "caution", "topic": "gate", "message": "the gate is lifted, at 47 Ω"}
    over = {"level": "caution", "topic": "gate", "message": "the gate is lifted, at 59 Ω"}
    plan = labplan.plan(candidate("caution", [at_point]), {}, FACTS, {"checks": [over]})
    gate = next(t for t in plan["tests"] if t["id"] == "gate")
    assert gate["removes"] == ["the gate is lifted, at 59 Ω"]  # alike in level: the motion's
    graver = {**at_point, "level": "fail"}
    plan = labplan.plan(candidate("caution", [graver]), {}, FACTS, {"checks": [over]})
    assert next(t for t in plan["tests"] if t["id"] == "gate")["removes"] == ["the gate is lifted, at 47 Ω"]
    # Two subjects of one test keep a line each.
    other = {"level": "caution", "topic": "braking", "message": "the link rises"}
    trip = {"level": "caution", "topic": "trip", "message": "a trip charges the link"}
    braking = labplan.plan(candidate(), {}, FACTS, {"checks": [other, trip]})["tests"][-1]
    assert braking["removes"] == ["the link rises", "a trip charges the link"]


def test_short_bench_time_is_given_the_two_tests_the_verdict_gains_most_from() -> None:
    gate = {"level": "caution", "topic": "gate", "message": "the gate is lifted"}
    open_ = {"level": "undecided", "topic": "temperature", "message": "the loss is drawn beyond the data"}
    lead = labplan.plan(candidate("undecided", [gate, open_]), {}, FACTS)["lead"]
    # Said in the order they are run, and the order before them still holds.
    assert "With bench time for two only, the verdict gains most from" in lead
    assert lead.index("the gate") < lead.rindex("temperature at the design point")
    assert "the tests before them in the order are what make them safe to run" in lead
    # Nothing flagged: no two stand above the rest, and none are named.
    assert "bench time" not in labplan.plan(candidate(), {}, FACTS)["lead"]
