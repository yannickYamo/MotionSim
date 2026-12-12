"""Each charted way judged as the whole unit it makes, before it is offered (judged.py)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from motionsim import pack as packs
from motionsim import page
from motionsim.power import system
from motionsim.service import unit
from motionsim.service.unit.judged import _judge, taken

# A unit judged through its whole day takes a minute a time on a small machine.
pytestmark = pytest.mark.timeout(1800)


@pytest.fixture(scope="module")
def ws():
    return page.Workspace(Path(tempfile.mkdtemp()))


@pytest.fixture(scope="module")
def charts(ws):
    return unit.beside({}, ws)


@pytest.mark.parametrize(("stage", "index"), [("boost", 1), ("boost", 2), ("inverter", 1)])
def test_a_way_judged_is_the_level_the_press_that_takes_it_gives(ws, charts, stage: str, index: int) -> None:
    take = charts[stage][index]["take"]
    judged = _judge(({}, ws), take)
    # A way offered with its bank (D344) is the level the press that takes both gives.
    whole = unit.answer(taken(taken({}, take), (judged.get("fix") or {}).get("take", {})), ws)
    assert judged["level"] == whole["level"]
    assert bool(judged["why"]) is (whole["level"] in ("fail", "undecided"))


def test_the_usual_unit_s_ways_that_fail_it_are_said_with_their_reason(ws) -> None:
    found = unit.judged({}, ws)
    assert found["boost"][0] is None  # the way taken
    failing = [v for v in found["inverter"] if v and v["level"] == "fail"]
    assert failing and all(v["why"] for v in failing)
    assert {len(v) for v in found.values()} == {len(p) for p in unit.beside({}, ws).values()}


def test_a_way_taken_is_merged_as_the_page_merges_it() -> None:
    asked = {"boost": {"phases": 3, "v_bus": 800}, "load": {"kw": 50}}
    assert taken(asked, {"boost": {"kind": "dab", "bridges": 2}}) == {
        "boost": {"phases": 3, "v_bus": 800, "kind": "dab", "bridges": 2}, "load": {"kw": 50},
    }  # fmt: skip
    assert asked["boost"] == {"phases": 3, "v_bus": 800}


@pytest.mark.parametrize("share", [0.5, 0.97, 1.0, 1.03, 1.6])
def test_holding_a_figure_is_on_the_side_the_search_finds(ws, share: float) -> None:
    from motionsim.service.unit.answer import worst_duty
    from motionsim.service.unit.model import unit_of

    made, u = unit_of({}, ws)
    _, pf, _, hot_air, cold = worst_duty(u)
    hot = system.Case(pf, packs.LOW, cold, hot_air)
    most, _ = system.held(made, hot)
    p = share * most
    at, limit = system.held_at_least(made, hot, p)
    assert (limit is None) is (most >= p)
    assert (at >= p) is (limit is None)


def test_the_ways_are_judged_a_batch_at_a_time_and_say_how_far_it_has_gone(ws) -> None:
    from motionsim.service.unit.judged import judged_steps

    steps = judged_steps({}, ws)
    seen = []
    while True:
        try:
            seen.append(next(steps))
        except StopIteration as done:
            final = done.value
            break
    assert seen and all(0 < s["done"] < s["of"] for s in seen)
    # What a batch says stays as the whole says it.
    for stage, verdicts in seen[0]["judged"].items():
        assert all(v is None or v == final[stage][i] for i, v in enumerate(verdicts))


def test_a_bus_way_failed_only_on_the_bus_is_offered_with_the_bank_that_holds_it(ws) -> None:
    v = _judge(({}, ws), {"boost": {"kind": "dab", "bridges": 2}})
    assert v["level"] in ("ok", "caution") and v["fix"]["take"]["inverter"]["bus_bank"] > 1
    assert "µF" in v["fix"]["said"]
