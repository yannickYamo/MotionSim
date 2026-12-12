"""Parts for every stage: the class such a stage is built with, worked out by hand from its bus and
its current; each of the battery unit's stages ranked on its own duty, a part of its class
proposed and passing; a stage's own made-up part kept apart from the applications."""

from __future__ import annotations

from pathlib import Path

import pytest

from motionsim import pack as packs
from motionsim.device import load_device
from motionsim.errors import Refusal
from motionsim.power import system
from motionsim.service import stageclass, unit
from motionsim.service.workspace import EXAMPLES, MADE_UP, STAGE_EXAMPLES, USES, Workspace


@pytest.mark.parametrize(
    ("v_bus", "i_peak", "said"),
    [
        # 800 V needs 1000 V at 0.8 of the rating: the 1200 V class; 204 A at a position is a module.
        (800, 204, "1200 V modules"),
        # The same bus at 5.6 A is built with discrete parts.
        (800, 5.6, "1200 V discrete parts"),
        # 14 V needs 17.5 V: the 40 V class; at low voltage a large current is carried by parts in
        # parallel, never a module.
        (14, 150, "40 V discrete parts"),
        # A 390 V link needs 487.5 V: the 600/650 V class.
        (390, 64, "650 V discrete parts"),
        # A 54.6 V pack (13 cells full) needs 68.25 V: the 80 V class, not 60 V.
        (54.6, 40, "80 V discrete parts"),
    ],
)
def test_a_stage_s_class_is_the_rating_that_holds_its_bus_and_the_way_its_current_is_carried(
    v_bus, i_peak, said
) -> None:
    assert stageclass.of(v_bus, i_peak).said() == said


def test_a_part_outside_the_class_is_said_beside_it_and_one_of_it_is_not() -> None:
    discrete_1200 = load_device(MADE_UP["example-sic-1200"])
    module_1200 = load_device(MADE_UP["example-sic-module"])
    sic_650 = load_device(MADE_UP["example-sic"])
    igbt_600 = load_device(MADE_UP["example"])
    small = stageclass.of(800, 5.6)
    assert small.note(discrete_1200) is None and small.holds(discrete_1200)
    assert small.note(module_1200) == "a module, where such a stage uses discrete parts"
    assert small.note(sic_650) == "a 650 V part, under the 1200 V such a stage is built with"
    # A 600 V IGBT and a 650 V MOSFET serve the same buses: the made-up IGBT is a six-pack
    # module, so only that is said of it on a link built with discrete parts.
    link = stageclass.of(390, 64)
    assert link.note(sic_650) is None
    assert link.note(igbt_600) == "a module, where such a stage uses discrete parts"
    assert link.note(discrete_1200) == "a 1200 V part, above the 650 V such a stage is built with"


@pytest.fixture(scope="module")
def ws(tmp_path_factory) -> Workspace:
    return Workspace(tmp_path_factory.mktemp("ws"))


# Each stage of the usual unit and the part of its class it is proposed: the class worked out
# from the figures `unit_of` sizes it on.
PROPOSED = {
    # 800 V bus; 100 kVA at 400 V is √2·100e3/(√3·400) = 204 A at a position: a module.
    "inverter": ("1200 V modules", "example-sic-module"),
    # Sized at the rating from a nearly empty pack: 1.2 · 100e3 W / ~380 V / 2 phases, over 100 A.
    "boost": ("1200 V modules", "example-sic-module"),
    # The 12 V supply's bus side: 3 · 1500 W / 800 V = 5.6 A on 800 V.
    "aux": ("1200 V discrete parts", "example-sic-1200"),
    # Its 12 V side: 1500 W / 10 = 150 A on 14 V, carried by parts in parallel.
    "aux_low": ("40 V discrete parts", "example-mosfet-40v"),
    # The chargers: the pack's 128 LFP cells full at 3.65 V is 467 V, the higher of it and the
    # PFC's link; 2 · 7.4 kW / 230 V = 64 A.
    "charger": ("650 V discrete parts", "example-sic"),
}


@pytest.mark.parametrize("stage", list(PROPOSED))
def test_each_unit_stage_proposes_a_part_of_its_class_that_passes_on_its_own_duty(stage, ws) -> None:
    out = unit.parts({"stage": stage}, ws)
    said, proposed = PROPOSED[stage]
    assert out["class"] == said and out["proposed"] == proposed
    first = out["parts"][0]
    # The proposal leads: it passes, with nothing to put right, and is of the class.
    assert first["id"] == proposed and first["level"] == "ok" and first["note"] is None
    assert all(c["level"] == "ok" for c in first["checks"])
    # Ranked by level, then the class, then the loss.
    order = {"ok": 0, "caution": 1, "undecided": 2, "fail": 3}
    keys = [(order[r["level"]], "refused" in r, r["note"] is not None, r.get("loss") or 0.0) for r in out["parts"]]
    assert keys == sorted(keys)
    # The part the unit has now is marked, wherever it ranks.
    section, key, _ = unit.STAGE_PARTS[stage]
    assert [r["id"] for r in out["parts"] if r["current"]] == [unit.USUAL[section][key]]


def test_a_part_that_cannot_hold_the_stage_fails_and_a_refusal_is_said(ws) -> None:
    out = unit.parts({"stage": "inverter", "devices": ["example-sic-module", "example-mosfet-40v", "example-sic"]}, ws)
    rows = {r["id"]: r for r in out["parts"]}
    assert rows["example-sic-module"]["level"] == "ok"
    # A 40 V part on an 800 V bus cannot be put there: refused before it is worked out.
    assert rows["example-mosfet-40v"]["level"] == "fail"
    assert rows["example-mosfet-40v"]["refused"] == "Rated 40 V, under the 800 V this stage switches"
    # A 650 V part is under the bus too: said so, not left to run away.
    assert rows["example-sic"]["refused"] == "Rated 650 V, under the 800 V this stage switches"


def test_at_most_five_parts_are_ranked_and_a_stage_must_be_one_the_unit_has(ws) -> None:
    six = ["example-sic-module", "example-sic", "example-sic-1200", "example", "example-gan", "example-mosfet"]
    assert len(unit.parts({"stage": "inverter", "devices": six}, ws)["parts"]) == unit.MOST_PARTS == 5
    with pytest.raises(Refusal) as found:
        unit.parts({"stage": "dab"}, ws)
    assert found.value.field == "stage"
    with pytest.raises(Refusal) as found:
        unit.parts({"stage": "boost", "boost": None}, ws)
    assert found.value.field == "boost"


def test_a_stage_part_swapped_is_the_part_the_answer_then_judges(ws) -> None:
    """Ranked on the duty the answer judges at: the 12 V supply's bus side with the module put
    in loses what the answer's worst case gives that side's bridge once the module is in."""
    ranked = {r["id"]: r for r in unit.parts({"stage": "aux"}, ws)["parts"]}
    taken = {"aux": unit.USUAL["aux"] | {"device": "example-sic-module"}}
    u, merged = unit.unit_of(taken, ws)
    kw, pf, _, hot, cold = unit.worst_duty(merged)
    worst = system.run(u, kw, system.Case(pf, packs.LOW, cold, hot))
    assert worst.aux is not None
    bus_side = worst.aux.bridges[0].stage
    assert ranked["example-sic-module"]["loss"] == pytest.approx(bus_side.p_inverter, rel=1e-9)
    assert ranked["example-sic-module"]["tj_peak"] == pytest.approx(bus_side.tj_switch_peak, rel=1e-9)
    # Each side is its own: the bus side's figures are not the whole supply's.
    assert ranked["example-sic-module"]["loss"] < worst.aux.p_switches


def test_the_12_v_supply_is_named_as_itself_when_it_stops() -> None:
    assert system.AUX == "12 V supply"


def test_a_stage_s_own_made_up_part_is_no_application_and_ships_with_the_examples(tmp_path) -> None:
    assert set(STAGE_EXAMPLES).isdisjoint(EXAMPLES) and set(STAGE_EXAMPLES).isdisjoint(USES)
    device = load_device(STAGE_EXAMPLES["example-sic-1200"])
    assert device.vendor == "made-up" and float(device.ratings.v_max) == 1200.0
    assert device.package.topology == "discrete"
    listed = {d["id"]: d for d in Workspace(tmp_path / "ws").listing()}
    assert listed["example-sic-1200"]["stage_part"] and listed["example-sic-1200"]["example"]
    assert not any(d["stage_part"] for k, d in listed.items() if k in EXAMPLES)
    shipped = Path(__file__).parent.parent / "examples" / "synthetic_sic_1200v_20a.yaml"
    assert shipped.read_text(encoding="utf-8") == STAGE_EXAMPLES["example-sic-1200"].read_text(encoding="utf-8")


def test_a_part_not_held_anywhere_in_the_unit_does_not_stop_a_stage_being_given_another(ws) -> None:
    """The chargers' part was not brought back (a setup opened elsewhere): the chargers can still be
    ranked and given a part, the usual part standing in; an unknown part asked for is said, not a fault."""
    out = unit.parts({"stage": "charger", "chargers": {"device": "gone"}, "devices": ["example-sic", "gone"]}, ws)
    rows = {r["id"]: r for r in out["parts"]}
    assert rows["example-sic"]["level"] == "ok" and out["proposed"] == "example-sic"
    assert rows["gone"]["refused"] == "No part called gone is here"
    # Another stage's unknown part stands in as the usual one while this stage is ranked.
    other = unit.parts({"stage": "aux", "inverter": {"device": "gone"}}, ws)
    assert other["proposed"] == "example-sic-1200"
